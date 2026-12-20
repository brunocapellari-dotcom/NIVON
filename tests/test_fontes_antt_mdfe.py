"""ANTT painel MDF-e (consulta pública Power BI): decodificação DSR estrita, recorte e relatório.

Respostas sintéticas no formato DSR do Power BI (sem dado real versionado)."""
import json
import unittest
from datetime import date, datetime, timezone

from nivon.carga import edicao_boletim as e
from nivon.fontes import antt_mdfe as a
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
OUT = date(2026, 10, 1)
MS_OUT = int(datetime(2026, 10, 1, tzinfo=timezone.utc).timestamp() * 1000)
NOMES_CHEG = [s["Name"] for s in a.SELECT_CHEGADAS]
NOMES_SAI = [s["Name"] for s in a.SELECT_SAIDAS]
NOMES_FERT = [s["Name"] for s in a.SELECT_FERT]
NOMES_MI = [s["Name"] for s in a.SELECT_MI]


def resposta(nomes, linhas, *, completo=True, extra_ds=None):
    """Monta DSR v2 sem compressão (sem R/Ø), como o painel devolve para linhas distintas."""
    s = [{"N": f"G{i}", "T": 1} for i in range(len(nomes))]
    dm = [{"S": s, "C": linhas[0]}] + [{"C": x} for x in linhas[1:]] if linhas else []
    ds = {"N": "DS0", "PH": [{"DM0": dm}], "IC": completo, **(extra_ds or {})}
    return {"results": [{"result": {"data": {"descriptor": {"Select": [{"Name": n} for n in nomes]},
                                             "dsr": {"Version": 2, "DS": [ds]}}}}]}


def norm(tipo, corpo, m=OUT):
    p = a._pedido(tipo, m)
    return a.normalizar(p, json.dumps(corpo).encode(), AGORA)


CHEG = [[MS_OUT, 5107602, 5107925, "Sorriso", "MT", "1005", 154270, 3200],
        [MS_OUT, 5107602, 5106224, "Nova Mutum", "MT", "1005", 148444, 3100],
        [MS_OUT, 5107602, -1, "(N/I)", "MT", "1005", 50, 1],
        [MS_OUT, 5107602, 5107925, "Sorriso", "MT", "2304", 9000, 200],
        [MS_OUT, 1503606, 5107909, "Sinop", "MT", "1005", 104723, 2100],
        [MS_OUT, 3548500, 5107925, "Sorriso", "MT", "1201", 700, 20],         # Santos
        [MS_OUT, 3518701, 5107925, "Sorriso", "MT", "1201", 300, 10],         # Guarujá: mesmo hub
        [MS_OUT, 1301704, 5107909, "Sinop", "MT", "2207", 5000, 120]]         # Humaitá, etanol


class Dsr(unittest.TestCase):
    def test_repeticao_nulos_e_dicionario(self):
        resp = resposta(["x", "y", "z"], [])
        resp["results"][0]["result"]["data"]["dsr"]["DS"][0]["PH"][0]["DM0"] = [
            {"S": [{"N": "G0", "T": 1}, {"N": "G1", "T": 1, "DN": "D0"}, {"N": "M0", "T": 4}], "C": [1, 0, 10]},
            {"C": [20], "R": 3},          # repete as duas primeiras colunas
            {"C": [2], "Ø": 6}]           # colunas 1 e 2 nulas
        resp["results"][0]["result"]["data"]["dsr"]["DS"][0]["ValueDicts"] = {"D0": ["MT"]}
        self.assertEqual(a.linhas_dsr(resp, ["x", "y", "z"]), [[1, "MT", 10], [1, "MT", 20], [2, None, None]])

    def test_formato_mudou_ou_incompleto_recusa(self):
        for resp, nomes in ((resposta(["outra"], [[1]]), ["x"]),                     # colunas mudaram
                            (resposta(["x"], [[1]], completo=False), ["x"]),          # truncada
                            (resposta(["x"], [[1]], extra_ds={"RT": [["a"]]}), ["x"]),  # tem continuação
                            (resposta(["x"], [[1, 2]]), ["x"]),                       # linha longa
                            ({"erro": "x"}, ["x"])):                                  # fora do formato
            with self.assertRaises(ErroFonte):
                a.linhas_dsr(resp, nomes)


class CapacidadeEsgotada(unittest.TestCase):
    ERRO = {"results": [{"result": {"error": {"statusCode": 0, "errorCode": "CapacityLimitExceeded"}}}]}

    def test_capacidade_esgotada_e_erro_temporario(self):
        with self.assertRaises(ErroFonte) as ctx:
            a.linhas_dsr(self.ERRO, ["x"])
        self.assertEqual(ctx.exception.codigo, "TEMPORARIO")

    def test_coletor_espera_e_tenta_de_novo_ate_o_limite(self):
        from types import SimpleNamespace
        from nivon.carga import executar_fonte as ex
        from nivon.fontes.base import Pedido
        from tests.test_fontes_mercado import Abridor, Resp
        ok = json.dumps(resposta(["x"], [[1]])).encode()
        erro = json.dumps(self.ERRO).encode()

        class Sequencia(Abridor):  # cada URL devolve suas respostas em ordem
            def open(self, req, timeout=None):
                self.urls.append(req.full_url)
                return Resp(self.respostas[req.full_url].pop(0))

        def normalizar(p, raw, agora):
            a.linhas_dsr(json.loads(raw), ["x"])
            return []

        mod = SimpleNamespace(HOSTS=frozenset({"h.example"}), RETENTATIVAS=2, ESPERA_RETENTATIVA_S=40,
                              ORCAMENTO_RETENTATIVA_S=420,
                              pedidos=lambda agora, env: [Pedido("p1", "https://h.example/1", ("application/json",)),
                                                          Pedido("p2", "https://h.example/2", ("application/json",))],
                              normalizar=normalizar)
        esperas = []
        ab = Sequencia({"https://h.example/1": [erro, ok], "https://h.example/2": [erro, erro, erro]})
        c = ex.coletar(mod, agora=datetime(2026, 12, 11, tzinfo=timezone.utc), abridor=ab, espera=esperas.append)
        self.assertEqual(ab.urls.count("https://h.example/1"), 2)   # passou na 2ª tentativa
        self.assertEqual(ab.urls.count("https://h.example/2"), 3)   # 1 + 2 tentativas, depois falha
        self.assertEqual(list(c["falhas"]), ["p2"])
        self.assertIn("CapacityLimitExceeded", c["falhas"]["p2"])
        self.assertEqual(esperas, [40, 40, 40])
        # prazo esgotado: nenhum pedido novo começa; o que veio antes fica (PARCIAL)
        mod.PRAZO_S = -1
        ab = Sequencia({"https://h.example/1": [ok], "https://h.example/2": [ok]})
        c = ex.coletar(mod, agora=datetime(2026, 12, 11, tzinfo=timezone.utc), abridor=ab, espera=esperas.append)
        self.assertEqual(ab.urls, [])
        self.assertTrue(all("sem tempo" in v for v in c["falhas"].values()))
        del mod.PRAZO_S
        # orçamento esgotado: nenhuma nova tentativa (a execução não pode passar do teto do coletor)
        mod.ORCAMENTO_RETENTATIVA_S = 39
        ab = Sequencia({"https://h.example/1": [erro], "https://h.example/2": [ok]})
        c = ex.coletar(mod, agora=datetime(2026, 12, 11, tzinfo=timezone.utc), abridor=ab, espera=esperas.append)
        self.assertEqual(list(c["falhas"]), ["p1"])
        self.assertEqual(len(ab.urls), 2)


class Adaptador(unittest.TestCase):
    def test_chegadas_detalhe_agregado_rota_e_principais_origens(self):
        regs = norm("chegadas", resposta(NOMES_CHEG, CHEG))
        det = {r["identidade"]: r for r in regs if r["campos"]["serie"] == "antt_mdfe.chegada_origem_t"}
        self.assertIn("antt_mdfe.chegada_origem_t|5107602|1005|NI-MT|2026-10-01", det)
        agg = {r["campos"]["entidade"]: r for r in regs if r["campos"]["serie"] == "antt_mdfe.chegada_t"}
        rondo = agg["rondonopolis|1005"]
        self.assertEqual((rondo["valor"], rondo["natureza"], rondo["unidade"]), ("302764", "INFORMADO", "t"))
        c = rondo["campos"]
        self.assertEqual((c["nome"], c["produto"], c["mdfes"], c["origens"]), ("Rondonópolis (MT)", "Milho", 6301, 3))
        self.assertEqual([p["nome"] for p in c["principais"]],
                         ["Sorriso", "Nova Mutum", "(município não identificado, MT)"])
        self.assertEqual(agg["itaituba|1005"]["campos"]["nome"], "Itaituba (Miritituba) (PA)")
        self.assertEqual(agg["santos_guaruja|1201"]["valor"], "1000")          # Santos + Guarujá somados
        self.assertEqual((agg["humaita|2207"]["campos"]["nome"], agg["humaita|2207"]["campos"]["produto"]),
                         ("Humaitá (AM)", "Etanol"))
        rota = {r["campos"]["entidade"]: r for r in regs if r["campos"]["serie"] == "antt_mdfe.rota_t"}
        self.assertEqual(set(rota), {"sorriso|rondonopolis", "sinop|itaituba", "sorriso|santos_guaruja"})  # etanol fora
        self.assertEqual(rondo["campos"]["recorte"], a.RECORTE)  # Nova Mutum não é origem de rota
        self.assertEqual(rota["sorriso|rondonopolis"]["valor"], "163270")         # milho + farelo
        self.assertEqual({p["nome"] for p in rota["sorriso|rondonopolis"]["campos"]["principais"]},
                         {"Milho", "Farelo de soja"})

    def test_saidas_por_uf_de_origem_e_total(self):
        linhas = [[MS_OUT, "MT", "MT", "1005", 2821728, 60000], [MS_OUT, "MT", "PA", "1005", 1286656, 25000],
                  [MS_OUT, "MT", None, "1507", 10, 1]]
        regs = {r["campos"]["entidade"]: r for r in norm("saidas", resposta(NOMES_SAI, linhas))}
        self.assertEqual(regs["MT|1005"]["valor"], "4108384")
        self.assertEqual([p["nome"] for p in regs["MT|1005"]["campos"]["principais"]], ["MT", "PA"])
        self.assertEqual(regs["MT>PA|1005"]["campos"]["nome"], "MT → PA")
        self.assertIn("MT>NI|1507", regs)
        self.assertEqual(regs["MT|1507"]["campos"]["produto"], "Óleo de soja")

    def test_dado_fora_do_recorte_ou_incoerente_recusa(self):
        base = CHEG[0]
        ruins = [[MS_OUT - 86400000] + base[1:],                    # outro mês
                 [base[0], 3550308] + base[2:],                      # destino fora da lista (São Paulo)
                 base[:2] + [123] + base[3:],                        # município inválido
                 base[:4] + ["GO"] + base[5:],                       # origem fora de MT
                 base[:4] + ["RO"] + base[5:],                       # RO saiu do recorte (11/12/2026)
                 base[:2] + [9999999, "(N/I)", "EX"] + base[5:],     # exterior
                 base[:5] + ["1001"] + base[6:],                     # trigo: fora do recorte
                 base[:6] + [-5, 1],                                 # tonelada negativa
                 base[:6] + [1, 1.5],                                # contagem não inteira
                 base[:4] + ["Mato Grosso"] + base[5:]]              # UF inválida
        for linha in ruins:
            with self.assertRaises(ErroFonte, msg=str(linha)):
                norm("chegadas", resposta(NOMES_CHEG, [linha]))
        with self.assertRaises(ErroFonte):
            norm("chegadas", resposta(NOMES_CHEG, [base, base]))    # duplicada
        with self.assertRaises(ErroFonte):
            norm("saidas", resposta(NOMES_SAI, [[MS_OUT, "GO", "SP", "1201", 1, 1]]))
        with self.assertRaises(ErroFonte):
            norm("saidas", resposta(NOMES_SAI, [[MS_OUT, "PA", "SP", "1201", 1, 1]]))

    def test_consulta_filtra_recorte_no_painel(self):
        for tipo in ("chegadas", "saidas"):
            corpo = a._pedido(tipo, OUT).corpo.decode()
            self.assertIn("'MT'", corpo)
            for uf in ("'RO'", "'PA'"):
                self.assertNotIn(uf, corpo)
            for ncm in ("'1201'", "'1005'", "'2304'", "'1507'", "'2207'"):
                self.assertIn(ncm, corpo)
            self.assertNotIn("'3105'", corpo)
        self.assertIn("1301704L", a._pedido("chegadas", OUT).corpo.decode())   # Humaitá
        fert = a._pedido("fertilizantes", OUT).corpo.decode()
        for c in ("5107602L", "5107925L", "5107909L", "1503606L", "'3102'", "'3103'", "'3104'", "'3105'"):
            self.assertIn(c, fert)
        self.assertNotIn("SG_UFINI", fert)   # sem filtro de UF: Itaituba é PA
        self.assertNotIn("'1201'", fert)
        self.assertIn("3518701L", a._pedido("chegadas", OUT).corpo.decode())   # Guarujá

    def test_fertilizantes_por_origem_tipo_e_destino(self):
        linhas = [[MS_OUT, 1503606, 5107909, "Sinop", "MT", "3102", 19779, 400],
                  [MS_OUT, 1503606, 5105606, "Matupá", "MT", "3102", 7186, 151],
                  [MS_OUT, 1503606, -1, None, None, "3102", 30, 1],
                  [MS_OUT, 5107602, 9999999, "(N/I)", "EX", "3105", 40, 1],
                  [MS_OUT, 5107602, 5102637, "Campo Novo do Parecis", "MT", "3105", 8547, 182]]
        regs = norm("fertilizantes", resposta(NOMES_FERT, linhas))
        det = {r["campos"]["entidade"]: r for r in regs if r["campos"]["serie"] == "antt_mdfe.fertilizante_od_t"}
        self.assertEqual(set(det), {"1503606|3102|5107909", "1503606|3102|5105606", "1503606|3102|NI-NI",
                                    "5107602|3105|5102637", "5107602|3105|EX"})
        tot = {r["campos"]["entidade"]: r for r in regs if r["campos"]["serie"] == "antt_mdfe.fertilizante_t"}
        it = tot["1503606|3102"]
        self.assertEqual((it["valor"], it["natureza"]), ("26995", "INFORMADO"))
        c = it["campos"]
        self.assertEqual((c["nome"], c["produto"], c["mdfes"], c["destinos"]),
                         ("Itaituba (Miritituba)", "Nitrogenados", 552, 3))
        self.assertEqual([p["nome"] for p in c["principais"]][:2], ["Sinop", "Matupá"])
        self.assertEqual(tot["5107602|3105"]["campos"]["produto"], "Mistos (NPK)")
        for ruim in ([MS_OUT, 5103502, 5107909, "Sinop", "MT", "3102", 1, 1],     # origem fora das 4 cidades
                     [MS_OUT, 1503606, 5107909, "Sinop", "MT", "1201", 1, 1],     # soja não é fertilizante
                     [MS_OUT, 1503606, 123, "X", "MT", "3102", 1, 1]):            # município inválido
            with self.assertRaises(ErroFonte, msg=str(ruim)):
                norm("fertilizantes", resposta(NOMES_FERT, [ruim]))
        with self.assertRaises(ErroFonte):
            norm("fertilizantes", resposta(NOMES_FERT, [linhas[0], linhas[0]]))   # duplicada

    def test_mercado_interno_um_registro_por_destino_e_ncm8(self):
        linhas = [[MS_OUT, "MT", "SC", 4204202, "Chapecó", "1005", "10059010", 1178, 30],
                  [MS_OUT, "MT", "SC", 4204202, "Chapecó", "2304", "23040090", 500, 12],
                  [MS_OUT, "MT", "GO", 5218805, "Rio Verde", "2302", "23021000", 900, 20],
                  [MS_OUT, "MT", "PR", -1, None, "1005", None, 40, 1],                  # sem município e sem NCM8
                  [MS_OUT, "MT", "EX", 9999999, "(N/I)", "1201", "12019000", 70, 2]]
        regs = norm("mercado_interno", resposta(NOMES_MI, linhas))
        por = {r["campos"]["entidade"]: r for r in regs}
        self.assertEqual(set(por), {"MT>4204202|10059010", "MT>4204202|23040090", "MT>5218805|23021000",
                                    "MT>NI-PR|1005*", "MT>EX|12019000"})
        self.assertEqual({r["campos"]["serie"] for r in regs}, {"antt_mdfe.mi_destino_t"})
        c = por["MT>4204202|10059010"]["campos"]
        self.assertEqual((por["MT>4204202|10059010"]["valor"], c["uf_destino"], c["cod_ibge_destino"],
                          c["granularidade_geografica"], c["ncm4"], c["nivel_ncm"], c["mdfes"]),
                         ("1178", "SC", 4204202, "municipio", "1005", 8, 30))
        c = por["MT>NI-PR|1005*"]["campos"]
        self.assertEqual((c["cod_ibge_destino"], c["granularidade_geografica"], c["ncm8"], c["nivel_ncm"]),
                         (None, "uf_sem_municipio", None, 4))
        self.assertEqual(por["MT>5218805|23021000"]["campos"]["produto"],
                         "Farelos e resíduos de cereais (grupo NCM 2302)")
        for g in ("2302", "2303", "1515"):   # grupos amplos: nunca "DDGS" nem "óleo de milho"
            self.assertIn(f"grupo NCM {g}", a.MI_PRODUTOS[g])
            self.assertNotIn("DDG", a.MI_PRODUTOS[g])
            self.assertNotIn("milho", a.MI_PRODUTOS[g].lower())
        self.assertEqual(sum(int(r["valor"]) for r in regs), 1178 + 500 + 900 + 40 + 70)  # sem totais: soma = painel
        for ruim in ([MS_OUT, "PA", "SC", 4204202, "Chapecó", "1005", "10059010", 1, 1],   # origem fora de MT
                     [MS_OUT, "MT", "SC", 4204202, "Chapecó", "1005", "23040090", 1, 1],   # NCM8 de outro grupo
                     [MS_OUT, "MT", "SC", 4204202, "Chapecó", "2207", "22071000", 1, 1],   # fora do recorte
                     [MS_OUT, "MT", "SC", 4204202, "Chapecó", "1005", "10059010", -1, 1],   # tonelada negativa
                     [MS_OUT, "MT", "PR", 4204202, "Chapecó", "1005", "10059010", 1, 1]):   # UF ≠ código IBGE
            with self.assertRaises(ErroFonte, msg=str(ruim)):
                norm("mercado_interno", resposta(NOMES_MI, [ruim]))
        with self.assertRaises(ErroFonte):
            norm("mercado_interno", resposta(NOMES_MI, [linhas[0], linhas[0]]))   # duplicada
        corpo = a._pedido("mercado_interno", OUT).corpo.decode()
        self.assertIn("'MT'", corpo)
        self.assertNotIn("MUNCODORIGEM", corpo)   # origem fixa por UF, sem município de origem

    def test_boletim_ignora_chegadas_do_recorte_antigo(self):
        import types
        c = types.SimpleNamespace(sql=None)
        c.query = lambda sql, job_config=None: (setattr(c, "sql", sql), types.SimpleNamespace(result=lambda: []))[1]
        sdk = types.SimpleNamespace(ScalarQueryParameter=lambda *x: x, ArrayQueryParameter=lambda *x: x,
                                    QueryJobConfig=lambda **k: types.SimpleNamespace(**k))
        e.consultar_observacoes("p", "ds", date(2026, 12, 15), ["antt_mdfe.chegada_t"], cliente=c, sdk=sdk)
        self.assertIn("IFNULL(JSON_VALUE(campos, '$.recorte'), '') < '2026-12-11'", c.sql)
        self.assertIn("'antt_mdfe.chegada_t', 'antt_mdfe.chegada_origem_t'", c.sql)
        self.assertEqual(a.RECORTE, "2026-12-11")

    def test_mes_sem_dado_ainda_nao_e_falha(self):
        self.assertEqual(norm("chegadas", resposta(NOMES_CHEG, []), m=date(2026, 12, 1)), [])

    def test_pedidos_um_mes_por_consulta_e_so_chave_publica(self):
        ps = a.pedidos(AGORA, {})
        self.assertEqual([p.chave for p in ps], [f"{t}_{m}" for m in ("2026-09", "2026-10", "2026-11", "2026-12")
                                                 for t in ("chegadas", "saidas", "fertilizantes", "mercado_interno")])
        p = ps[0]
        self.assertEqual((p.metodo, p.url), ("POST", a.URL))
        self.assertEqual(set(p.cabecalhos), {"Content-Type", "X-PowerBI-ResourceKey"})
        corpo = json.loads(p.corpo)
        self.assertEqual(corpo["modelId"], a.MODELO)
        self.assertIn("datetime'2026-09-01T00:00:00'", p.corpo.decode())
        self.assertIn("datetime'2026-10-01T00:00:00'", p.corpo.decode())
        hist = a.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2024-07-01"})
        self.assertEqual(len(hist), 4 * 30)  # jul/24..dez/26


def o(serie, d, valor, entidade, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor,
            "natureza": "INFORMADO", "campos": campos}


class Relatorio(unittest.TestCase):
    D = date(2026, 12, 15)

    def test_saidas_por_uf_e_chegadas_por_destino_na_ordem_do_recorte(self):
        from nivon.terminal import boletim
        prin = [{"nome": "Sorriso", "uf": "MT", "t": "154270"}, {"nome": "Nova <b>Mutum</b>", "uf": "MT", "t": "148444"},
                {"nome": "Minúsculo", "uf": "MT", "t": "400"}]
        obs = [o("antt_mdfe.chegada_t", OUT, "1208871", "rondonopolis|1005", nome="Rondonópolis (MT)", produto="Milho",
                 principais=prin),
               o("antt_mdfe.chegada_t", date(2026, 9, 1), "1000000", "rondonopolis|1005", nome="Rondonópolis (MT)",
                 produto="Milho"),
               o("antt_mdfe.chegada_t", date(2025, 10, 1), "1100000", "rondonopolis|1005", nome="Rondonópolis (MT)",
                 produto="Milho"),
               o("antt_mdfe.chegada_t", OUT, "500", "rondonopolis|2304", nome="Rondonópolis (MT)", produto="Farelo de soja"),
               o("antt_mdfe.chegada_t", OUT, "90000", "porto_velho|1201", nome="Porto Velho (RO)", produto="Soja"),
               o("antt_mdfe.chegada_t", OUT, "518000", "dom_aquino|1005", nome="Dom Aquino (MT)", produto="Milho"),
               o("antt_mdfe.chegada_t", date(2025, 10, 1), "600", "dom_aquino|1005", nome="Dom Aquino (MT)",
                 produto="Milho"),
               o("antt_mdfe.saida_t", OUT, "5326037", "MT|1005", nome="Saídas de MT", produto="Milho",
                 principais=[{"nome": "MT", "t": "2821728"}, {"nome": "PA", "t": "1286656"}]),
               o("antt_mdfe.saida_t", OUT, "1286656", "MT>PA|1005", nome="MT → PA", produto="Milho"),
               o("antt_mdfe.fertilizante_t", OUT, "26995", "1503606|3102", nome="Itaituba (Miritituba)",
                 produto="Nitrogenados", principais=[{"nome": "Sinop", "uf": "MT", "t": "19779"},
                                                     {"nome": "Matupá", "uf": "MT", "t": "7186"}])]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"antt_mdfe"}, modo="interno", modulos=["fluxo_rodoviario"])
        html = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertIn("MDF-e · origem MT · outubro/26 · mil t", html)
        self.assertIn("Volume por produto — mil t", html)
        self.assertIn("Fertilizantes saindo de Itaituba (Miritituba) — outubro/26: 27 mil t", html)
        self.assertIn("Nitrogenados", html)
        self.assertIn("Sinop 20 · Matupá 7", html)
        self.assertIn("Maior volume com origem em MT: Milho (5.326 mil t).", html)
        self.assertIn("MT 2.822 · PA 1.287", html)
        self.assertIn("Rondonópolis (MT) — chegadas outubro/26: 1.209 mil t", html)
        self.assertLess(html.index("Rondonópolis (MT) — chegadas"), html.index("Porto Velho (RO) — chegadas"))
        self.assertIn("Sorriso 154 · Nova &lt;b&gt;Mutum&lt;/b&gt; 148</span>", html)   # escapado; < 1 mil t fora
        self.assertNotIn("Minúsculo", html)
        self.assertNotIn("Farelo", html)                                             # < 1 mil t no mês
        self.assertIn("+9,9%", html)    # contra out/25
        self.assertIn("+20,9%", html)   # contra set/26
        self.assertIn("base &lt;1", html)
        import re
        self.assertIsNone(re.search(r"<(?![a-zA-Z/!])", html))   # nenhum "<" sem escape na página          # Dom Aquino: base de 600 t não gera % absurdo
        self.assertNotIn("+86.233", html)
        self.assertNotIn("MT → PA", html)  # por UF fica no banco; relatório mostra o total com as UFs


if __name__ == "__main__":
    unittest.main()
