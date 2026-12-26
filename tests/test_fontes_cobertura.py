"""Cobertura do boletim (toda série ativa tem coletor) e adaptadores BCB, CEPEA, IMEA, Conab,
ANTT ferrovia e Argentina/MAGyP. Dados artificiais, nunca cópia de dado real."""
import importlib
import json
import unittest
from decimal import Decimal
from datetime import date, datetime, timezone

from nivon.carga import executar_fonte as ex
from nivon.carga.registro_fontes import FONTES
from nivon.fontes import antt_ferrovia, argentina, bcb, brent_eia, cepea, conab, imea
from nivon.fontes.base import ErroFonte, Pedido, obs
from nivon.nucleo import config

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
# coletores legados (fora de nivon.fontes) que gravam séries do catálogo
LEGADOS: dict = {"fretes_informados": "nivon.carga.fretes_informados",
                 "historico_informado": "nivon.carga.historico_informado"}


def por_id(regs):
    return {r["identidade"]: r for r in regs}


def series_do_coletor(nome):
    mod = ex.ADAPTADORES.get(nome) or LEGADOS.get(nome)
    return importlib.import_module(mod).SERIES if mod else frozenset()


class Cobertura(unittest.TestCase):
    d = config.carregar()

    def test_toda_serie_de_fonte_ativa_tem_coletor(self):
        faltando = []
        for fid, f in self.d["fontes"].items():
            if f["situacao"] != "ativa":
                continue
            produzidas = set().union(*(series_do_coletor(c) for c in f["coletor"] or []))
            faltando += [f"{fid}.{s}" for s in f["series"] if f"{fid}.{s}" not in produzidas]
        self.assertEqual(faltando, [])

    def test_itens_do_boletim_so_de_fontes_ativas_ou_pendencia_declarada(self):
        todas = config.series(self.d)
        for bloco in [*self.d["boletim"]["modulos"].values(), self.d["boletim"]["especial_mensal"]]:
            for sid in config.expandir(bloco["itens"], self.d):
                f = self.d["fontes"][todas[sid]["fonte"]]
                if f["situacao"] != "ativa":
                    self.assertTrue(f.get("nota"), f"{sid}: pendência sem nota explicando o caminho")

    def test_adaptador_so_declara_series_do_catalogo(self):
        catalogo = set(config.series(self.d))
        for nome in ex.ADAPTADORES:
            self.assertLessEqual(set(series_do_coletor(nome)), catalogo, nome)

    def test_coletores_do_catalogo_existem_no_job(self):
        usados = {c for f in self.d["fontes"].values() for c in f["coletor"] or []}
        self.assertEqual(usados, set(FONTES))

    def test_fretes_e_deral_descontinuados(self):  # Bruno, 04/12/2026: sem uso no boletim
        for n in ("fretes", "deral"):
            self.assertNotIn(n, self.d["fontes"])
            self.assertNotIn(n, FONTES)
            self.assertNotIn(n, ex.ADAPTADORES)

    def test_rodovias_retirado(self):
        self.assertNotIn("rodovias", self.d["fontes"])
        self.assertNotIn("rodovias", self.d["boletim"]["modulos"])


# 28 séries presentes no BigQuery e ausentes do catálogo até a auditoria de 15/12/2026 (ED/catálogo).
SERIES_BQ_FORA_DO_CATALOGO = frozenset({
    "b3.cafe_b3_curva", "b3.di_curva", "b3.etanol_curva", "b3.milho_b3_curva", "b3.soja_b3_curva",
    "cbot.milho_contrato", "cbot.soja_contrato", "cbot.trigo_contrato", "ice.acucar_contrato",
    "ice.algodao_contrato", "ice.cafe_contrato", "clima.chuva_15d", "clima.dias_secos_7d", "deral.colhida",
    "deral.cond_boa", "deral.cond_media", "deral.cond_ruim", "deral.fase_des_vegetativo", "deral.fase_floracao",
    "deral.fase_frutificacao", "deral.fase_germinacao", "deral.fase_maturacao", "deral.plantada",
    "fretes.pedagio_t", "fretes.piso_antt", "noticias.item", "secex.atualizacao", "usda.esr_divulgacao"})


def _emitidas_por_adaptadores():
    """Roda os adaptadores que gravam séries intermediárias com entradas ARTIFICIAIS e devolve
    {coletor: registros após consolidar}. Nenhum dado real."""
    from nivon.fontes import b3_ajustes, comexstat, mercado_yahoo, noticias_rss, usda
    out = {}
    regs = []
    for ativo in b3_ajustes.ATIVOS:
        raw = json.dumps({"BizSts": {"cd": "OK"}, "Msg": {"dtTm": "2026-12-03 10:00:00"},
                          "Scty": [{"mkt": {"cd": "FUT"}, "symb": f"{ativo}F27",
                                    "SctyQtn": {"prvsDayAdjstmntPric": "10.5"},
                                    "asset": {"AsstSummry": {"mtrtyCode": "2027-01-15", "opnCtrcts": 7}}}]}).encode()
        regs += b3_ajustes.normalizar(Pedido(ativo, "https://cotacao.b3.com.br/x", ("application/json",),
                                             contexto={"ativo": ativo}), raw, AGORA)
    out["b3"] = b3_ajustes.consolidar(regs, AGORA)
    ts = [int(datetime(2026, 12, d, 18, 0, tzinfo=timezone.utc).timestamp()) for d in (1, 2)]
    chart = json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/Chicago"}, "timestamp": ts,
                                              "indicators": {"quote": [{"close": [100.0, 101.0], "volume": [1, 2]}]}}]}})
    regs = [r for p in mercado_yahoo.pedidos(AGORA) if p.contexto["tipo"] == "contrato"
            for r in mercado_yahoo.normalizar(p, chart.encode(), AGORA)]
    out["mercado"] = mercado_yahoo.consolidar(regs, AGORA)
    raw = json.dumps({"success": True, "data": {"year": 2026, "monthNumber": 11, "updated": "2026-12-05"}}).encode()
    out["secex"] = comexstat.consolidar(comexstat.normalizar(
        Pedido("atualizacao", "https://x", ("application/json",), contexto={"tipo": "atualizacao"}), raw, AGORA), AGORA)
    raw = json.dumps([{"commodityCode": 801, "marketYear": 2026, "releaseTimeStamp": "2026-12-03T08:30:00"}]).encode()
    out["usda"] = usda.consolidar(usda.normalizar(
        Pedido("esr", "https://x", ("application/json",), contexto={"tipo": "esr_datas"}), raw, AGORA), AGORA)
    rss = (b"<rss><channel><item><title>Soja: exportacao recorde no porto</title>"
           b"<link>https://exemplo.invalid/a</link><pubDate>Thu, 03 Dec 2026 10:00:00 +0000</pubDate></item>"
           b"</channel></rss>")
    out["noticias"] = noticias_rss.consolidar(noticias_rss.normalizar(
        Pedido("canal_rural", "https://x", ("application/rss+xml",)), rss, AGORA), AGORA)
    return out


class SeriesForaDoBoletim(unittest.TestCase):
    """Séries do BigQuery fora do boletim: intermediárias (coletor ativo) ou descontinuadas (sem coletor)."""
    d = config.carregar()

    def test_as_28_series_do_bigquery_estao_catalogadas_uma_vez(self):
        inter, desc, ativas = (set(config.series_intermediarias(self.d)), set(config.series_descontinuadas(self.d)),
                               set(config.series(self.d)))
        self.assertEqual(inter & desc, set())
        self.assertLessEqual(SERIES_BQ_FORA_DO_CATALOGO, inter | desc)
        self.assertEqual(SERIES_BQ_FORA_DO_CATALOGO & ativas, set())

    def test_intermediarias_sao_gravadas_pelo_coletor_ativo_e_alimentam_as_series(self):
        inter = config.series_intermediarias(self.d)
        catalogo = set(config.series(self.d)) | set(inter)
        emitidas = _emitidas_por_adaptadores()
        vistas = set()
        for coletor, regs in emitidas.items():
            series_regs = {r["campos"]["serie"] for r in regs}
            self.assertLessEqual(series_regs, catalogo, coletor)        # nada fora do catálogo
            for sid in series_regs & set(inter):
                meta = inter[sid]
                self.assertIn(coletor, self.d["fontes"][meta["fonte"]]["coletor"], sid)
                self.assertEqual(self.d["fontes"][meta["fonte"]]["situacao"], "ativa", sid)
                unidades = {r["unidade"] for r in regs if r["campos"]["serie"] == sid}
                self.assertEqual(unidades, {meta["unidade"]}, sid)
            vistas |= series_regs & set(inter)
        self.assertEqual(vistas, set(inter))                              # toda intermediária tem produtor
        # curvas/contratos/itens derivam as séries do boletim declaradas em "alimenta"
        derivadas = {r["campos"]["serie"] for regs in emitidas.values() for r in regs}
        for sid, meta in inter.items():
            if meta["unidade"] != "evento":
                for alvo in meta["alimenta"]:
                    self.assertIn(f"{meta['fonte']}.{alvo}", derivadas, sid)

    def test_descontinuadas_nao_tem_coletor(self):
        produzidas = set().union(*(series_do_coletor(c) for c in FONTES))
        inter = set(config.series_intermediarias(self.d))
        for sid in config.series_descontinuadas(self.d):
            self.assertNotIn(sid, produzidas, sid)
            self.assertNotIn(sid, inter, sid)
            fonte, serie = sid.split(".")
            self.assertNotIn(serie, (self.d["fontes"].get(fonte) or {}).get("series", {}), sid)

    def test_boletim_nunca_expande_intermediaria_nem_descontinuada(self):
        expandidas = set(config.expandir(["cbot.*", "ice.*", "b3.*", "noticias.*", "secex.*", "usda.*", "clima.*"],
                                         self.d))
        self.assertEqual(expandidas & (set(config.series_intermediarias(self.d))
                                       | set(config.series_descontinuadas(self.d))), set())
        for sid in ("b3.di_curva", "cbot.soja_contrato", "deral.plantada"):
            ruim = json.loads(json.dumps(self.d))
            ruim["boletim"]["modulos"]["resumo_mercado"]["itens"].append(sid)
            with self.assertRaises(config.ErroCatalogo, msg=sid):
                config.validar(ruim)

    def test_validacao_recusa_intermediaria_ou_descontinuada_mal_formada(self):
        def com(mudar):
            ruim = json.loads(json.dumps(self.d))
            mudar(ruim)
            return ruim
        f = lambda d: d["fontes"]  # noqa: E731
        casos = [
            lambda d: f(d)["b3"]["series_intermediarias"]["di_curva"].update(alimenta=["nao_existe"]),
            lambda d: f(d)["b3"]["series_intermediarias"]["di_curva"].update(alimenta=[]),
            lambda d: f(d)["b3"]["series_intermediarias"].update(etanol={"unidade": "R$/m³", "rotulo": "x",
                                                                         "alimenta": ["etanol"]}),
            lambda d: f(d)["b3"]["series_intermediarias"]["di_curva"].pop("rotulo"),
            lambda d: d["series_descontinuadas"].update({"b3.etanol": {"unidade": "R$/m³", "rotulo": "x",
                                                                       "nota": "x", "desde": "2026-12-04"}}),
            lambda d: d["series_descontinuadas"].update({"b3.di_curva": {"unidade": "x", "rotulo": "x",
                                                                         "nota": "x", "desde": "2026-12-04"}}),
            lambda d: d["series_descontinuadas"]["deral.plantada"].pop("desde"),
            lambda d: d["series_descontinuadas"]["deral.plantada"].update(nota=""),
            lambda d: d["series_descontinuadas"].update({"semponto": {"unidade": "x", "rotulo": "x", "nota": "x",
                                                                      "desde": "2026-12-04"}}),
        ]
        for i, mudar in enumerate(casos):
            with self.assertRaises(config.ErroCatalogo, msg=str(i)):
                config.validar(com(mudar))


class Seguintes(unittest.TestCase):
    def test_executor_segue_links_e_limita(self):
        class Resp:
            headers = {"Content-Type": "text/html"}

            def read(self, n):
                return b"<a href='x'>x</a>"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Abridor:
            urls = []

            def open(self, req, timeout):
                self.urls.append(req.full_url)
                return Resp()

        class Mod:
            HOSTS = frozenset({"a.gov.br"})
            pedidos = staticmethod(lambda agora, env: [Pedido("i", "https://a.gov.br/i", ("text/html",))])
            normalizar = staticmethod(lambda p, raw, agora: [])
            seguintes = staticmethod(lambda p, raw, agora: [Pedido("f", "https://a.gov.br/f", ("text/html",))]
                                     if p.chave == "i" else [])

        ab = Abridor()
        c = ex.coletar(Mod, agora=AGORA, env={}, abridor=ab)
        self.assertEqual(ab.urls, ["https://a.gov.br/i", "https://a.gov.br/f"])
        self.assertEqual(c["pedidos"], 2)
        Mod.seguintes = staticmethod(lambda p, raw, agora: [Pedido(str(i), "https://a.gov.br/x", ("text/html",))
                                                            for i in range(ex.MAX_PEDIDOS)])
        c = ex.coletar(Mod, agora=AGORA, env={}, abridor=Abridor())
        self.assertIn("limite", c["falhas"]["i"])

    def test_link_derivado_fora_dos_hosts_e_recusado(self):
        class Mod:
            HOSTS = frozenset({"a.gov.br"})
            pedidos = staticmethod(lambda agora, env: [Pedido("i", "https://a.gov.br/i", ("text/html",))])
            normalizar = staticmethod(lambda p, raw, agora: [])
            seguintes = staticmethod(lambda p, raw, agora: [Pedido("f", "https://evil.example/f", ("text/html",))]
                                     if p.chave == "i" else [])

        class Abridor:
            def open(self, req, timeout):
                class R:
                    headers = {"Content-Type": "text/html"}

                    def read(self, n):
                        return b"ok"

                    def __enter__(self):
                        return self

                    def __exit__(self, *a):
                        return False
                return R()

        c = ex.coletar(Mod, agora=AGORA, env={}, abridor=Abridor())
        self.assertIn("fora da lista", c["falhas"]["f"])


class Bcb(unittest.TestCase):
    P = {p.chave: p for p in bcb.pedidos(AGORA)}

    def test_ptax_e_selic_sem_dia_futuro(self):
        ptax = {"value": [{"cotacaoCompra": 5.1, "cotacaoVenda": 5.2, "dataHoraCotacao": "2026-12-02 13:05:00.1"}]}
        r = bcb.normalizar(self.P["ptax"], json.dumps(ptax).encode(), AGORA)
        self.assertEqual((r[0]["identidade"], r[0]["valor"]), ("bcb.ptax_venda|USD|2026-12-02", "5.2"))
        selic = [{"data": "03/12/2026", "valor": "10.50"}, {"data": "04/12/2026", "valor": "10.50"}]
        r = bcb.normalizar(self.P["selic_meta"], json.dumps(selic).encode(), AGORA)
        self.assertEqual([x["referencia"] for x in r], ["2026-12-03"])

    def test_faixa(self):
        ptax = {"value": [{"cotacaoCompra": 52, "cotacaoVenda": 52, "dataHoraCotacao": "2026-12-02 13:05:00"}]}
        with self.assertRaises(ErroFonte):
            bcb.normalizar(self.P["ptax"], json.dumps(ptax).encode(), AGORA)


def pagina_cepea(titulo, linhas):
    corpo = "".join(f"<tr><td>{d}</td><td>{r}</td><td>0,1%</td><td>0,2%</td><td>{u}</td></tr>" for d, r, u in linhas)
    return (f"<html><body><h3>{titulo}</h3><table><tr><th></th><th>Valor R$*</th><th>Var./Dia</th>"
            f"<th>Var./Mês</th><th>Valor US$*</th></tr>{corpo}</table></body></html>").encode()


def chart(dias_precos):
    ts = [int(datetime(2026, 12, d, 20, tzinfo=timezone.utc).timestamp()) for d, _ in dias_precos]
    return json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/Chicago"}, "timestamp": ts,
                                             "indicators": {"quote": [{"close": [p for _, p in dias_precos]}]}}]}}).encode()


class Cepea(unittest.TestCase):
    P = {p.chave: p for p in cepea.pedidos(AGORA)}

    def test_indicadores_e_premio_implicito(self):
        soja = cepea.normalizar(self.P["soja"], pagina_cepea("Indicador da Soja CEPEA/ESALQ - Paranaguá",
                                                              [("02/12/2026", "150,00", "30,00")]), AGORA)
        cbot = cepea.normalizar(self.P["ZS=F"], chart([(2, 1200.0)]), AGORA)
        r = por_id(cepea.consolidar(soja + cbot, AGORA))
        self.assertEqual(r["cepea.soja_paranagua|paranagua|2026-12-02"]["valor"], "150.00")
        # 30 US$/sc60 -> 30*27.2155/60 = 13.60775 US$/bu = 1360.775 ¢/bu; - 1200 = 160.8
        p = r["cepea.premio_paranagua|paranagua|2026-12-02"]
        self.assertEqual((p["valor"], p["natureza"]), ("160.8", "INFERIDO"))

    def test_sem_cbot_no_dia_nao_inventa_premio(self):
        soja = cepea.normalizar(self.P["soja"], pagina_cepea("Indicador da Soja CEPEA/ESALQ - Paranaguá",
                                                              [("02/12/2026", "150,00", "30,00")]), AGORA)
        r = cepea.consolidar(soja + cepea.normalizar(self.P["ZS=F"], chart([(1, 1200.0)]), AGORA), AGORA)
        self.assertFalse(any(x["campos"]["serie"] == "cepea.premio_paranagua" for x in r))

    def test_acucar_e_layout_mudado(self):
        r = cepea.normalizar(self.P["acucar"], pagina_cepea(
            "Indicador do Açúcar Cristal Branco CEPEA/ESALQ - São Paulo", [("02/12/2026", "130,00", "24,00")]), AGORA)
        self.assertEqual(r[0]["unidade"], "R$/sc 50 kg")
        with self.assertRaises(ErroFonte):
            cepea.normalizar(self.P["acucar"], pagina_cepea("Outro indicador", [("02/12/2026", "1,00", "1,00")]), AGORA)

    def test_trigo_algodao_e_acucar_santos(self):
        r = cepea.normalizar(self.P["trigo"], pagina_cepea("Preço Médio do Trigo CEPEA/ESALQ - Paraná",
                                                           [("02/12/2026", "1.350,00", "230,00")]), AGORA)
        self.assertEqual((r[0]["campos"]["serie"], r[0]["unidade"]), ("cepea.trigo_parana", "R$/t"))
        r = cepea.normalizar(self.P["algodao"], pagina_cepea(
            "Indicador do Algodão em Pluma CEPEA/ESALQ - Prazo de 8 dias", [("02/12/2026", "410,00", "70,00")]), AGORA)
        self.assertEqual(r[0]["campos"]["serie"], "cepea.algodao_pluma")
        # página do açúcar com os dois indicadores (título do site com "do", planilha sem)
        dois = pagina_cepea("Indicador do Açúcar Cristal Branco CEPEA/ESALQ - São Paulo",
                            [("02/12/2026", "130,00", "24,00")]) + pagina_cepea(
            "Indicador do Açúcar Cristal - Santos (FOB)", [("02/12/2026", "120,00", "22,00")])
        series = {x["campos"]["serie"] for x in cepea.normalizar(self.P["acucar"], dois, AGORA)}
        self.assertEqual(series, {"cepea.acucar_cristal", "cepea.acucar_santos_fob"})
        # Santos é opcional: sumir da página não derruba o indicador de São Paulo
        so_sp = cepea.normalizar(self.P["acucar"], pagina_cepea(
            "Indicador do Açúcar Cristal Branco CEPEA/ESALQ - São Paulo", [("02/12/2026", "130,00", "24,00")]), AGORA)
        self.assertEqual([x["campos"]["serie"] for x in so_sp], ["cepea.acucar_cristal"])
        with self.assertRaises(ErroFonte):  # trigo é o indicador da página: sumir = falha visível
            cepea.normalizar(self.P["trigo"], pagina_cepea("Outro", [("02/12/2026", "1.350,00", "230,00")]), AGORA)
        with self.assertRaises(ErroFonte):  # faixa
            cepea.normalizar(self.P["trigo"], pagina_cepea("Preço Médio do Trigo CEPEA/ESALQ - Paraná",
                                                           [("02/12/2026", "13,50", "2,30")]), AGORA)

    def test_algodao_centavos_sem_dolar_e_prazo(self):
        html = ("<html><body><h3>Indicador do Algodão em Pluma CEPEA/ESALQ - Prazo de 8 dias</h3><table>"
                "<tr><th></th><th>Centavos R$/lp</th><th>Var./Dia</th><th>Var./Mês</th><th>Prazo pgto. (dias)</th></tr>"
                "<tr><td>02/12/2026</td><td>412,35</td><td>0,1%</td><td>-1,2%</td><td>8</td></tr>"
                "</table></body></html>").encode()
        [r] = cepea.normalizar(self.P["algodao"], html, AGORA)
        self.assertEqual((r["campos"]["serie"], r["valor"], r["campos"]["valor_usd"]),
                         ("cepea.algodao_pluma", "412.35", None))

    def test_cafe_e_etanol_por_palavras_chave(self):
        dois = pagina_cepea("Indicador do Café Arábica CEPEA/ESALQ", [("02/12/2026", "2.150,00", "390,00")]) + \
            pagina_cepea("Indicador do Café Robusta CEPEA/ESALQ", [("02/12/2026", "1.400,00", "250,00")])
        r = {x["campos"]["serie"]: x for x in cepea.normalizar(self.P["cafe"], dois, AGORA)}
        self.assertEqual(r["cepea.cafe_arabica"]["valor"], "2150.00")
        self.assertIn("cepea.cafe_robusta", r)
        et = cepea.normalizar(self.P["etanol"], pagina_cepea(
            "Indicador Semanal Etanol Hidratado Combustível CEPEA/ESALQ - Estado de São Paulo",
            [("23/11/2026 a 27/11/2026", "2,9500", "0,5300")]), AGORA)
        self.assertEqual((et[0]["campos"]["serie"], et[0]["unidade"], et[0]["valor"]),
                         ("cepea.etanol_hidratado", "R$/L", "2.9500"))
        self.assertTrue(et[0]["identidade"].endswith("|2026-11-27"))  # semana: vale o último dia
        # título não achado: falha visível com os títulos encontrados (para corrigir o adaptador)
        with self.assertRaises(ErroFonte) as c:
            cepea.normalizar(self.P["etanol"], pagina_cepea("Indicador Semanal Etanol Anidro",
                                                            [("02/12/2026", "2.900,00", "520,00")]), AGORA)
        self.assertIn("ETANOL ANIDRO", str(c.exception))
        # duas tabelas casando = ambígua, nunca escolhe uma
        amb = pagina_cepea("Indicador Semanal Etanol Hidratado Combustível A", [("02/12/2026", "2,90", "0,52")]) + \
            pagina_cepea("Indicador Semanal Etanol Hidratado Combustível B", [("02/12/2026", "2,90", "0,52")])
        with self.assertRaisesRegex(ErroFonte, "ambígua"):
            cepea.normalizar(self.P["etanol"], amb, AGORA)


def imea_fake():
    inds = {"soja": [{"Id": "1", "Nome": "Preço soja disponível compra"},
                     {"Id": "2", "Nome": "Preço de soja paridade contrato de março"},
                     {"Id": "3", "Nome": "Comercialização de soja"},
                     {"Id": "4", "Nome": "Preço disponível do Frete de Grãos"}],
            "milho": [{"Id": "5", "Nome": "Preço milho disponível compra"}, {"Id": "6", "Nome": "Comercialização de milho"}],
            "algodao": [{"Id": "7", "Nome": "Preço de pluma disponível"},
                        {"Id": "8", "Nome": "Comercialização de pluma de algodão"}]}

    def c(i, loc, v, u, d="2026-12-02 00:00:00", safra=None):
        return {"IndicadorFinalId": i, "Localidade": loc, "Valor": v, "UnidadeSigla": u, "DataPublicacao": d,
                "Safra": safra, "Variacao": 0}
    cots = {"soja": [c("1", "Sorriso", 120.5, "R$/sc"), c("1", "Sinop", 119, "R$/sc"),
                     c("2", "Mato Grosso", 110, "R$/sc"), c("3", "Mato Grosso", 40.5, "%", "2026-11-28 00:00:00", "26/27"),
                     c("4", "Sorriso - Santos", 500.0, "R$/t"), c("4", "Sorriso - Miritituba", 300.0, "R$/t")],
            "milho": [c("5", "Sorriso", 40.0, "R$/sc"), c("6", "Mato Grosso", 30.0, "%", "2026-11-28 00:00:00", "26/27")],
            "algodao": [c("7", "Mato Grosso", 130.0, "R$/@"),
                        c("8", "Mato Grosso", 20.0, "%", "2026-11-28 00:00:00", "26/27")]}
    return {k: (inds[k], cots[k]) for k in inds}


class Imea(unittest.TestCase):
    def test_series_e_rotas(self):
        r = por_id(imea.ler(imea_fake(), AGORA))
        self.assertEqual(r["imea.soja_sorriso|sorriso|2026-12-02"]["valor"], "120.5")
        self.assertEqual(r["imea.paridade_soja_mt|mato_grosso|2026-12-02"]["valor"], "110")
        self.assertEqual(r["imea.comercializacao|soja|26/27|2026-11-01"]["valor"], "40.5")
        self.assertIn("imea.frete_graos|sorriso_santos|2026-12-02", r)
        self.assertIn("imea.frete_graos|imea_sorriso_miritituba|2026-12-02", r)  # nunca vira sinop_miritituba
        self.assertFalse(any("sinop" in k for k in r))

    def test_consolidar_cruza_indicadores_e_cotacoes(self):
        regs = []
        for cad, (i, c) in imea_fake().items():
            regs += imea.normalizar(Pedido("x", "https://api1.imea.com.br/x", (), contexto={"tipo": "indicadores", "cadeia": cad}),
                                    json.dumps(i).encode(), AGORA)
            regs += imea.normalizar(Pedido("y", "https://api1.imea.com.br/y", (), contexto={"tipo": "cotacoes", "cadeia": cad}),
                                    json.dumps(c).encode(), AGORA)
        self.assertEqual(len(imea.consolidar(regs, AGORA)), len(imea.ler(imea_fake(), AGORA)))

    def test_indicador_sumido_ou_unidade_errada(self):
        f = imea_fake()
        f["milho"] = ([{"Id": "5", "Nome": "Outro"}], f["milho"][1])
        with self.assertRaises(ErroFonte):
            imea.ler(f, AGORA)
        f = imea_fake()
        f["soja"][1][0]["UnidadeSigla"] = "US$/sc"
        with self.assertRaises(ErroFonte):
            imea.ler(f, AGORA)


class Conab(unittest.TestCase):
    def test_escolhe_ultimo_levantamento_e_semana(self):
        base = conab.SAFRAS + "safra-de-graos/boletim-da-safra-de-graos/"
        hrefs = [base + "1o-levantamento-safra-2026-27/site_previsao_de_safra-por_produto-out-2026.xlsx",
                 base + "2o-levantamento-safra-2026-27/site_previsao_de_safra-por_produto-nov-2026.xlsx",
                 "https://www.gov.br/outro/2o-levantamento-safra-2026-27/site_previsao_de_safra-por_produto-dez-2026.xlsx"]
        u, info = conab.escolher_levantamento(hrefs)
        self.assertTrue(u.endswith("nov-2026.xlsx"))
        self.assertEqual((info["levantamento"], info["safra"], info["competencia"]), (2, "2026/27", "2026-11-01"))
        p = conab.SAFRAS + "progresso-de-safra/"
        s = conab.escolher_semana([p + "acompanhamento-das-lavouras-16-11-a-22-11-26/x",
                                   p + "acompanhamento-das-lavouras-23-11-a-29-11-26/x"])
        self.assertIn("23-11-a-29-11-26", s)

    def test_levantamento(self):
        cab = [["PRODUTO", "SAFRAS"], ["25/26", "26/27"]]
        abas = {a: cab + [["SOJA", 1.0, 2.0, 3.04], ["MILHO TOTAL", 4.0, 5.0, 6.0]] for a in conab.ABAS_BRASIL}
        abas["MT"] = cab + [["SOJA", 10, 11, 1, 3000, 3100.4, 2, 30, 34.1, 3], ["MILHO TOTAL", 1, 2, 3, 4, 5, 6, 7, 8, 9]]
        r = por_id(conab.ler_levantamento(abas, {"levantamento": 2, "safra": "2026/27", "competencia": "2026-11-01"}, AGORA))
        self.assertEqual(r["conab.levantamento|soja|brasil|2026/27|2026-11-01"]["valor"], "3.0")
        self.assertEqual(r["conab.produtividade|soja|mt|2026/27|2026-11-01"]["valor"], "3100")
        self.assertEqual(r["conab.produtividade|soja|mt|2026/27|2026-11-01"]["campos"]["safra_anterior_valor"], "3000")
        self.assertEqual(r["conab.area|soja|brasil|2026/27|2026-11-01"]["campos"]["safra_anterior_valor"], "1.0")
        self.assertEqual(r["conab.levantamento|soja|mt|2026/27|2026-11-01"]["natureza"], "PROJETADO")
        del abas["MT"]
        with self.assertRaises(ErroFonte):
            conab.ler_levantamento(abas, {"levantamento": 2, "safra": "2026/27", "competencia": "2026-11-01"}, AGORA)

    def test_progresso(self):
        d = [datetime(2025, 11, 28), datetime(2026, 11, 20), datetime(2026, 11, 27)]
        linhas = [["Soja - Safra 2026/27"], ["Semeadura"], ["Estado", "Semana até:", "Média 5 anos"], [2025, 2026], d,
                  ["Mato Grosso", 1.0, 0.98, 1.0, 0.99], ["13 estados", 0.84, 0.82, 0.895, 0.87]]
        r = por_id(conab.ler_progresso(linhas, AGORA))
        self.assertEqual(r["conab.progresso_safra|soja|semeadura|mato_grosso|2026-11-27"]["valor"], "100.0")
        a = r["conab.progresso_safra|soja|semeadura|amostra_nacional|2026-11-27"]
        self.assertEqual((a["valor"], a["campos"]["semana_anterior"]), ("89.5", "82.0"))
        linhas[5] = ["Mato Grosso", 1.0, 0.98, 1.7, 0.99]
        with self.assertRaises(ErroFonte):
            conab.ler_progresso(linhas, AGORA)

    def test_planilha_da_semana_em_link_do_portal(self):
        # desde dez/2026 a página da semana aponta para o item do portal (".../plantio-e-colheita-.../view")
        s = conab.SAFRAS + "progresso-de-safra/acompanhamento-das-lavouras-30-11-a-06-12-26"
        html = (f"<a href='{s}/fenologia-das-lavouras-28-11-a-04-12/view'>f</a>"
                f"<a href='{s}/plantio-e-colheita-28-11-a-04-12/view'>p</a>"
                f"<a href='{s}/plantio-e-colheita-28-11-a-04-12/@@download/file'>d</a>").encode()
        # desde 18/12/2026 a mesma página também gera o pedido da fenologia (logo depois do progresso)
        [p, f] = conab.seguintes(Pedido("s", s, conab.HTML, contexto={"tipo": "semana"}), html, AGORA)
        self.assertEqual(p.url, s + "/plantio-e-colheita-28-11-a-04-12")
        self.assertEqual(p.contexto["tipo"], "progresso")
        self.assertEqual(f.url, s + "/fenologia-das-lavouras-28-11-a-04-12")
        self.assertEqual(f.contexto["tipo"], "fenologia")

    def test_progresso_planilha_antiga_sem_media(self):
        d = [datetime(2023, 11, 25), datetime(2024, 11, 17), datetime(2024, 11, 24)]
        linhas = [["Soja - Safra 2024/25"], ["Semeadura"], ["Estado", "Semana até:"], ["2023", "2024"], d,
                  ["12 estados", 0.75, 0.72, 0.774]]
        a = por_id(conab.ler_progresso(linhas, AGORA))["conab.progresso_safra|soja|semeadura|amostra_nacional|2024-11-24"]
        self.assertEqual((a["valor"], a["campos"]["media_5_anos"]), ("77.4", None))

    def test_progresso_estilos_corrompidos_e_datas_em_serie(self):
        import io, zipfile
        import openpyxl
        wb = openpyxl.Workbook()
        for r in [["Soja - Safra 2024/25"], ["Semeadura"], ["Estado", "Semana até:"],
                  [datetime(2023, 11, 25), datetime(2024, 11, 17), datetime(2024, 11, 24)],
                  ["Mato Grosso", 0.9, 0.95, 0.99, 0.97]]:
            wb.active.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        # styles.xml com <fill> inválido: openpyxl recusa (TypeError) -> leitura sem estilos, datas viram série
        zin, out = zipfile.ZipFile(io.BytesIO(buf.getvalue())), io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for i in zin.infolist():
                x = zin.read(i)
                if i.filename == "xl/styles.xml":
                    x = x.replace(b"<fill>", b"<fill><gradientFill degree='x'/>", 1)
                z.writestr(i.filename, x)
        linhas = next(iter(conab._linhas_xlsx(out.getvalue()).values()))
        self.assertEqual(linhas[3], [45255, 45613, 45620])  # datas como número de série do Excel
        a = por_id(conab.ler_progresso(linhas, AGORA))["conab.progresso_safra|soja|semeadura|mato_grosso|2024-11-24"]
        self.assertEqual(a["valor"], "99.0")

    def test_historico_paginas_e_zips(self):
        env = {"NIVON_HISTORICO_DESDE": "2024-01-01", "NIVON_HISTORICO_ATE": "2026-11-30"}
        ps = conab.pedidos(AGORA, env)
        self.assertEqual(ps[0].contexto["tipo"], "arquivo_prog")
        self.assertTrue(all(p.contexto["tipo"] == "indice_prog_hist" for p in ps[1:]))
        arq = ("<a href='https://arquivosportal.conab.gov.br/api/public/dl/AB_1/progressodesafra/2023.zip'>a</a>"
               "<a href='https://arquivosportal.conab.gov.br/api/public/dl/CD-2/progressodesafra/2024.zip'>b</a>"
               "<a href='https://evil.example/progressodesafra/2024.zip'>c</a>").encode()
        [z] = conab.seguintes(ps[0], arq, AGORA)
        self.assertTrue(z.url.endswith("/2024.zip"))
        self.assertEqual((z.contexto["tipo"], z.max_bytes), ("progresso_zip", conab.ZIP_MAX))
        base = conab.SAFRAS + "progresso-de-safra/acompanhamento-das-lavouras-"
        idx = "".join(f"<a href='{base}{w}'>x</a>" for w in ("23-11-a-29-11-26", "23-11-a-29-11-26",
                                                               "28-12-a-03-01-23", "30-11-a-06-12-26")).encode()
        sem = conab.seguintes(ps[1], idx, AGORA)
        self.assertEqual([p.url[-16:] for p in sem], ["23-11-a-29-11-26", "30-11-a-06-12-26"])  # sem duplicata e só no período

    def test_zip_historico_le_so_plantio_e_colheita(self):
        import io as _io
        import zipfile as _zip
        import openpyxl
        wb = openpyxl.Workbook()
        for l in [["Soja - Safra 2024/25"], ["Semeadura"], ["Estado"], ["2023", "2024"],
                  [datetime(2023, 11, 25), datetime(2024, 11, 17), datetime(2024, 11, 24)], ["12 estados", 0.75, 0.72, 0.774]]:
            wb.active.append(l)
        x = _io.BytesIO(); wb.save(x)
        z = _io.BytesIO()
        with _zip.ZipFile(z, "w") as f:
            f.writestr("2024/25-11-2024/PlantioZeZColheitaZ18-11ZaZ24-11.xlsx", x.getvalue())
            f.writestr("2024/25-11-2024/FenologiaZdasZLavouras.xlsx", b"nao lido")
            f.writestr("2024/25-11-2024/Monitoramento.pdf", b"%PDF")
        r = conab.ler_zip_progresso(z.getvalue(), AGORA, date(2024, 1, 1), date(2024, 12, 31))
        self.assertEqual([i["valor"] for i in r], ["77.4"])
        with self.assertRaises(ErroFonte):
            conab.ler_zip_progresso(z.getvalue(), AGORA, date(2025, 1, 1), date(2025, 12, 31))
        with self.assertRaises(ErroFonte):
            conab.ler_zip_progresso(b"nao e zip", AGORA, date(2024, 1, 1), date(2024, 12, 31))
        # RAW guardado: só a planilha de plantio, com o nome e os bytes originais
        p = Pedido("progresso_2024", "https://x/2024.zip", ("application/zip",), contexto={"tipo": "progresso_zip"})
        red = _zip.ZipFile(_io.BytesIO(conab.reduzir_raw(p, z.getvalue())))
        self.assertEqual(red.namelist(), ["2024/25-11-2024/PlantioZeZColheitaZ18-11ZaZ24-11.xlsx"])
        self.assertEqual(red.read(red.namelist()[0]), x.getvalue())

    def test_zip_2021_fica_de_fora_e_semana_repetida_vale_uma_vez(self):
        hrefs = [f"https://arquivosportal.conab.gov.br/api/public/dl/A/progressodesafra/{a}.zip" for a in (2021, 2022)]
        self.assertEqual([a for a, _ in conab.zips_no_periodo(hrefs, date(2021, 6, 1), date(2022, 12, 31))], [2022])

        class Resp:
            headers = {"Content-Type": "text/html"}

            def read(self, n):
                return b"x"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Abridor:
            def open(self, req, timeout):
                return Resp()

        class Mod:
            HOSTS = frozenset({"x.example"})
            DEDUPLICAR = True

            @staticmethod
            def pedidos(agora, env):
                return [Pedido(f"p{i}", f"https://x.example/{i}", ("text/html",)) for i in range(2)]

            @staticmethod
            def normalizar(p, raw, agora):
                return [obs(fonte="t", serie="a", entidade="1", referencia="2026-12-01", valor=1, unidade="t"),
                        obs(fonte="t", serie="b", entidade=p.chave, referencia="2026-12-01", valor=2, unidade="t")]
        c = ex.coletar(Mod, agora=AGORA, env={}, abridor=Abridor())
        self.assertEqual(sorted(r["identidade"] for r in c["registros"]),
                         ["a|1|2026-12-01", "b|p0|2026-12-01", "b|p1|2026-12-01"])


CSV_ANTT = ("Mes_Ano;Ferrovia;Mercadoria_ANTT;Estacao_Origem;UF_Origem;Estacao_Destino;UF_Destino;TU;TKU\n"
            "10/2026;RMN;Soja;Rondonópolis;MT;Santos;SP;100.000;1\n"
            "10/2026;RMN;Soja;Rondonópolis;MT;Conceiçãozinha;SP;50.000;1\n"
            "10/2026;RMN;Álcool;Rondonópolis;MT;Replan;SP;9.000;1\n"
            "10/2026;RMP;Cloreto de Potássio;Santos;SP;Rondonópolis;MT;20.000;1\n"
            "10/2026;RMP;Óleo Diesel;Replan;SP;Rondonópolis;MT;7.500;1\n")


class AnttFerrovia(unittest.TestCase):
    def test_soma_por_fluxo_produto_polo(self):
        r = por_id(antt_ferrovia.ler_csv(CSV_ANTT.encode("latin-1"), 2026, AGORA))
        self.assertEqual(r["antt.tu_rondonopolis_santos|exportacao|soja|baixada_santista|2026-10-01"]["valor"], "150000")
        self.assertEqual(r["antt.tu_rondonopolis_santos|importacao|fertilizantes|baixada_santista|2026-10-01"]["valor"],
                         "20000")
        self.assertEqual(r["antt.tu_rondonopolis_santos|importacao|diesel|paulinia|2026-10-01"]["valor"], "7500")
        # terminal de origem: grãos que saem de Rondonópolis para qualquer destino (álcool fora)
        self.assertEqual(r["antt.tu_terminal|rondonopolis|2026-10-01"]["valor"], "150000")
        self.assertEqual(r["antt.tu_terminal|rondonopolis|2026-10-01"]["campos"]["por_produto"], {"soja": "150000"})
        self.assertEqual(len(r), 4)  # álcool para Replan não é produto do boletim

    def test_colunas_e_ano(self):
        with self.assertRaises(ErroFonte):
            antt_ferrovia.ler_csv(CSV_ANTT.replace("TKU", "X").encode("latin-1"), 2026, AGORA)
        with self.assertRaises(ErroFonte):
            antt_ferrovia.ler_csv(CSV_ANTT.encode("latin-1"), 2025, AGORA)

    def test_catalogo_ckan_escolhe_csv_dos_dois_anos(self):
        pre = f"https://dados.antt.gov.br/dataset/{antt_ferrovia.PACOTE}/resource/"
        res = [{"url": pre + "00000000-0000-0000-0000-000000000001/download/producao_origem_destino_2025.csv"},
               {"url": pre + "00000000-0000-0000-0000-000000000002/download/producao_origem_destino_2026.csv"},
               {"url": pre + "00000000-0000-0000-0000-000000000003/download/producao_origem_destino_2026.json"},
               {"url": "https://outro.example/producao_origem_destino_2026.csv"}]
        ps = antt_ferrovia.seguintes(antt_ferrovia.pedidos(AGORA)[0],
                                     json.dumps({"success": True, "result": {"resources": res}}).encode(), AGORA)
        self.assertEqual([p.contexto["ano"] for p in ps], [2025, 2026])


PAG_AR = """AVANCE DE LA SIEMBRA DE SOJA                                   26
CAMPAÑA: 2026/27(*)
                       ÁREA       29/10   05/11   12/11   19/11   26/11   03/12
Bolívar  1ª           200.000        9      41     61      71
           TOTAL PAÍS                 26/27          16.655.173         1,5       6,3       18        29        36        48
                                      25/26          16.000.000         1,0       5         12        24        36        45
"""
PAG_TRIGO = """AVANCE DE LA COSECHA DE TRIGO                                     29
                  AREA          29/10     05/11      12/11     19/11      26/11     03/12           ÁREA      ÁREA
           TOTAL PAÍS                        26/27           6.921.565         4,5         9        14         23        29        41             50.694             2.833.396
"""


class Argentina(unittest.TestCase):
    def test_total_pais_por_cultura(self):
        r = por_id(argentina.ler_texto([PAG_AR, PAG_TRIGO], date(2026, 12, 3), AGORA))
        s = r["argentina.progresso_ar|soja|siembra|2026-12-03"]
        self.assertEqual((s["valor"], s["campos"]["area_ha"]), ("48", "16655173"))
        self.assertEqual(r["argentina.progresso_ar|trigo|cosecha|2026-12-03"]["valor"], "41")

    def test_provincias_e_campanha_anterior(self):
        # números fictícios; layout do Informe Semanal (subtotal de província + linha da campanha anterior)
        pag = """AVANCE DE LA SIEMBRA DE SOJA                                   26
CAMPAÑA: 2026/27(*)
                       ÁREA       29/10   05/11   12/11   19/11   26/11   03/12
Delegacion Uno  1ª     100.000        3      10     20      30
         2ª            50.000
       BUENOS AIRES                  26/27            1.000.000         2        5,5        11        21        32         44
                                     25/26              900.000         1        3,5         9        17        28         40
         CÓRDOBA                     26/27              800.000         4         8         16        26        35         47
         ENTRE RÍOS                  26/27              300.000         5        10         15        22        31         39

                                     25/26              290.000         4         9         14        20        30         41
         LA PAMPA                    26/27              200.000         1         2         3         4         5          6
                                     24/25              190.000         1         2         3         4         5          9
         SANTA FE                    26/27              400.000         10        20        30        40        50  12.350
         SALTA                       26/27              100.000         1         2         3         4         5        150
         TOTAL PAIS LA               26/27              100.000         1         2         3         4         5          6
MISIONES                                               4.000          10        20        30        40        50        60
OTRA (Zona)                            1ª            100.000
           TOTAL PAÍS                 26/27           5.000.000         3         7         13        23        33         45
                                      25/26           4.800.000         2         6         12        21        31         43
"""
        r = por_id(argentina.ler_texto([pag], date(2026, 12, 3), AGORA))
        pre = "argentina.progresso_provincia|soja|siembra|"
        ba = r[pre + "BUENOS AIRES|2026-12-03"]
        self.assertEqual((ba["valor"], ba["campos"]["mesma_semana_ano_anterior"], ba["campos"]["campanha_anterior"]),
                         ("44", "40", "25/26"))
        self.assertEqual((ba["campos"]["semanas"]["05/11"], ba["campos"]["semanas_anterior"]["05/11"]), ("5.5", "3.5"))
        self.assertNotIn("mesma_semana_ano_anterior", r[pre + "CORDOBA|2026-12-03"]["campos"])  # sem linha: ausente
        self.assertEqual(r[pre + "ENTRE RIOS|2026-12-03"]["campos"]["mesma_semana_ano_anterior"], "41")  # linha vazia no meio
        self.assertNotIn("campanha_anterior", r[pre + "LA PAMPA|2026-12-03"]["campos"])  # 24/25 não é a anterior
        # célula em branco + coluna de área (12.350) e % acima de 100: província fica fora, coleta segue
        # rótulo que não é província (TOTAL PAIS LA), MISIONES (sem campanha) e delegação: fora
        self.assertEqual(sorted(k[len(pre):-11] for k in r if k.startswith(pre)),
                         ["BUENOS AIRES", "CORDOBA", "ENTRE RIOS", "LA PAMPA"])
        tot = r["argentina.progresso_ar|soja|siembra|2026-12-03"]
        self.assertEqual((tot["valor"], tot["campos"]["mesma_semana_ano_anterior"]), ("45", "43"))

    def test_data_divergente_ou_sem_soja(self):
        with self.assertRaises(ErroFonte):
            argentina.ler_texto([PAG_AR], date(2026, 12, 10), AGORA)
        with self.assertRaises(ErroFonte):
            argentina.ler_texto([PAG_TRIGO], date(2026, 12, 3), AGORA)

    def test_escolhe_informe_mais_recente_e_codifica_espacos(self):
        html = ('<a href="/sitio/areas/estimaciones/_archivos/estimaciones/x/261126_Informe Semanal al 26_11_2026.pdf">a</a>'
                '<a href="/sitio/areas/estimaciones/_archivos/estimaciones/x/261203_Informe Semanal al 03_12_2026.pdf">b</a>')
        u, d = argentina.escolher_pdf(html, AGORA)
        self.assertEqual(d, date(2026, 12, 3))
        self.assertTrue(u.startswith("https://www.magyp.gob.ar/") and "%20" in u and " " not in u)


class BrentEia(unittest.TestCase):
    ENV = {"NIVON_EIA_API_KEY": "chaveFicticia390"}
    LINHA = {"period": "2026-11-26", "series": "RBRTE", "value": "98.14"}

    def setUp(self):
        self.pedido, = brent_eia.pedidos(AGORA, self.ENV)

    def test_spot_serie_propria_e_feriado_ausente(self):
        linhas = [self.LINHA, dict(self.LINHA, period="2026-11-30", value=99.13)]
        regs = brent_eia.normalizar(self.pedido, json.dumps({"response": {"data": linhas}}).encode(), AGORA)
        self.assertEqual([(r["campos"]["serie"], r["referencia"], r["valor"]) for r in regs],
                         [("brent_eia.brent_spot", "2026-11-26", "98.14"), ("brent_eia.brent_spot", "2026-11-30", "99.13")])
        self.assertEqual(regs[0]["natureza"], "OBSERVADO")
        self.assertEqual(regs[0]["unidade"], "US$/bbl")
        self.assertIsNone(regs[0]["publicacao"])
        self.assertEqual(regs[0]["campos"]["entidade"], "RBRTE")
        self.assertEqual(regs[0]["campos"]["via"], "EIA API v2")

    def test_layout_faixa_e_data_futura(self):
        corpos = [b"?", b"{}", b'{"response":{"data":[]}}', b'{"response":{"data":{}}}']
        for alteracao in ({"series": "WTI"}, {"period": "2026-12-09"}, {"period": "20261126"},
                          {"period": "2026-02-30"}, {"period": "2026-10-01"},
                          *({"value": v} for v in (900, 4, None, ".", True, "NaN", "x", "9_8"))):
            corpos.append(json.dumps({"response": {"data": [dict(self.LINHA, **alteracao)]}}).encode())
        for corpo in corpos:
            with self.subTest(corpo=corpo), self.assertRaises(ErroFonte):
                brent_eia.normalizar(self.pedido, corpo, AGORA)

    def test_sem_chave(self):
        for env in ({}, {"NIVON_EIA_API_KEY": " "}):
            with self.assertRaisesRegex(ErroFonte, "^brent_eia exige NIVON_EIA_API_KEY$"):
                brent_eia.pedidos(AGORA, env)

    def test_chave_so_no_transporte(self):
        import base64
        import traceback
        from unittest.mock import MagicMock
        from urllib.error import HTTPError
        from urllib.parse import parse_qs, urlsplit
        from nivon.fontes.base import baixar

        chave = self.ENV["NIVON_EIA_API_KEY"]
        self.assertIn("api_key=***", self.pedido.url)
        self.assertNotIn(chave, repr(self.pedido))
        abridor = MagicMock()
        resposta = abridor.open.return_value.__enter__.return_value
        resposta.headers = {"Content-Type": "application/json"}
        resposta.read.return_value = json.dumps({"response": {"data": [self.LINHA]},
                                                 "request": {"params": {"api_key": chave}}}).encode()
        with self.assertNoLogs(level="DEBUG"):
            coleta = ex.coletar(brent_eia, agora=AGORA, env=self.ENV, abridor=abridor)
            self.assertFalse(coleta["falhas"])
            url = abridor.open.call_args.args[0].full_url
            self.assertEqual(urlsplit(url).hostname, "api.eia.gov")
            self.assertEqual(parse_qs(urlsplit(url).query), {
                "api_key": [chave], "frequency": ["daily"], "data[0]": ["value"],
                "facets[series][]": ["RBRTE"], "start": ["2026-11-03"],
                "sort[0][column]": ["period"], "sort[0][direction]": ["asc"]})
            gravada, = coleta["respostas"]
            self.assertNotIn(chave, str(coleta))
            raw = base64.b64decode(gravada["base64"])
            self.assertNotIn(chave.encode(), raw)
            self.assertEqual(json.loads(raw)["response"]["data"], [self.LINHA])
            abridor.open.side_effect = HTTPError(url, 429, url, {"Retry-After": "7200"}, None)
            try:
                baixar(self.pedido, brent_eia.HOSTS, abridor=abridor)
            except ErroFonte as erro:
                self.assertNotIn(chave, str(erro))
                self.assertNotIn(chave, traceback.format_exc())
            else:
                self.fail("HTTP 429 aceito")
            falha = ex.coletar(brent_eia, agora=AGORA, env=self.ENV, abridor=abridor)
            self.assertIn("HTTP 429", falha["falhas"]["RBRTE"])
            self.assertNotIn(chave, str(falha))

    def test_catalogo_fallback_validado(self):
        dados = json.loads(json.dumps(config.carregar()))
        self.assertEqual(config.series(dados)["brent.brent_c1"]["fallback"], "brent_eia.brent_spot")
        dados["fontes"]["brent"]["series"]["brent_c1"]["fallback"] = "brent.brent_c1"
        with self.assertRaises(config.ErroCatalogo):
            config.validar(dados)
        dados["fontes"]["brent"]["series"]["brent_c1"]["fallback"] = "bcb.ptax_venda"  # outra unidade
        with self.assertRaises(config.ErroCatalogo):
            config.validar(dados)


class Ana(unittest.TestCase):
    def test_cota_recebe_serie_do_catalogo(self):
        from nivon.ana_gcp import para_observacoes
        o = para_observacoes([{"data_hora_medicao_utc": "2026-12-03T02:00:00+00:00", "variavel": "COTA_CM",
                               "unidade": "CM", "valor": 1000, "qualidade": "BOA", "utilizar_para_modelo": True}],
                             estacao="17900000")
        self.assertEqual((o[0]["campos"]["serie"], o[0]["campos"]["entidade"]), ("ana.cota_17900000", "17900000"))


if __name__ == "__main__":
    unittest.main()
