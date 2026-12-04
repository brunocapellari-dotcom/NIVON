"""Cobertura do boletim (toda série ativa tem coletor) e adaptadores BCB, CEPEA, IMEA, Conab,
ANTT ferrovia, fretes e Argentina/MAGyP. Dados artificiais, nunca cópia de dado real."""
import importlib
import json
import unittest
from decimal import Decimal
from datetime import date, datetime, timezone

from nivon.carga import executar_fonte as ex
from nivon.carga.registro_fontes import FONTES
from nivon.fontes import antt_ferrovia, argentina, bcb, brent_eia, cepea, conab, fretes, imea
from nivon.fontes.base import ErroFonte, Pedido
from nivon.nucleo import config, referencias

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
# coletores legados (fora de nivon.fontes) que gravam séries do catálogo
LEGADOS: dict = {}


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

    def test_rodovias_retirado(self):
        self.assertNotIn("rodovias", self.d["fontes"])
        self.assertNotIn("rodovias", self.d["boletim"]["modulos"])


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


class Fretes(unittest.TestCase):
    ref = referencias.fretes()

    def test_portaria_confere_coeficientes(self):
        texto = " ".join(f"{v['ccd_rs_km']:.4f} {v['cc_rs']:.2f}".replace(".", ",")
                         for v in self.ref["veiculos_antt"].values())
        fretes.conferir_portaria(f"<p>{texto}</p>", self.ref)
        with self.assertRaises(ErroFonte):
            fretes.conferir_portaria("<p>tabela nova</p>", self.ref)

    def test_piso_por_rota_e_pedagio_ausente_vira_none(self):
        r = por_id(fretes.calcular(self.ref, AGORA))
        vig = self.ref["piso_antt"]["vigencia_desde"]
        k = f"fretes.piso_antt|sorriso_santos|rodotrem_9_eixos|graneleiro|{vig}"
        esperado = referencias.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro", self.ref)
        self.assertEqual(r[k]["valor"], str(esperado))
        self.assertEqual(len(r), 6 * 3 * 2 * 2)
        if self.ref["rotas"]["sorriso_santos"]["pedagio_rs_eixo"] is None:
            self.assertIsNone(r[k.replace("piso_antt", "pedagio_t")]["valor"])


def tabela_antt(rotulos, valores_6_eixos, primeira_vazia=False):
    pre = "<td></td>" if primeira_vazia else ""
    cab = "".join(f"<th>{r}</th>" for r in rotulos)
    v = "".join(f"<td>{x}</td>" for x in valores_6_eixos)
    return (f"<table><tr>{pre}<th>Categoria</th><th>Tipo</th><th>Eixos</th><th>Rodagem</th><th>Multiplicador</th>"
            f"<th>Valores</th></tr><tr>{cab}</tr>"
            f"<tr>{pre}<td>1</td><td>Automóvel</td><td>2</td><td>Simples</td><td>1,0</td>{v}</tr>"
            f"<tr>{pre}<td>8</td><td>Caminhão com reboque</td><td>6</td><td>Dupla</td><td>6,0</td>{v}</tr></table>")


class Pedagio(unittest.TestCase):
    ref = referencias.fretes()

    def test_tarifa_por_eixo_nos_tres_formatos_da_antt(self):
        self.assertEqual(fretes.ler_tarifas(tabela_antt(["Praça 1", "Praça 2"], ["39,60", "45,00"]), "x"),
                         {1: Decimal("6.6000"), 2: Decimal("7.5000")})
        t = fretes.ler_tarifas(tabela_antt(["P1", "P2", "P3"], ["64,80", "64,80", "470,40"]), "via-brasil")
        self.assertEqual(t[3], Decimal("78.4000"))  # Trairão: tarifa só de caminhão
        faixa = fretes.ler_tarifas(tabela_antt(["P1 a P7"], ["41,40"], primeira_vazia=True), "ecovias-do-cerrado")
        self.assertEqual(sorted(faixa), list(range(1, 8)))
        self.assertEqual(faixa[2], Decimal("6.9000"))
        self.assertEqual(fretes.ler_tarifas(tabela_antt(["P1", "P2"], ["60,00", "-"]), "x"), {1: Decimal("10.0000")})

    def test_layout_divergente_falha(self):
        with self.assertRaises(ErroFonte):
            fretes.ler_tarifas(tabela_antt(["P1", "P2"], ["60,00"]), "x")
        with self.assertRaises(ErroFonte):
            fretes.ler_tarifas("<table><tr><td>sem linha de 6 eixos</td></tr></table>", "x")

    def test_aba_da_antt_vira_pedido_seguinte(self):
        base = "https://www.gov.br/antt/pt-br/assuntos/rodovias/concessionarias/lista-de-concessoes/pr-vias/tarifas-de-pedagio"
        p = Pedido("tarifa_pr-vias", base, ("text/html",), contexto={"tipo": "tarifa", "concessao": "pr-vias"})
        html = f'<div data-url="{base}/tarifas-de-pedagio"></div><div data-url="{base}/revisoes-e-reajustes"></div>'
        seg = fretes.seguintes(p, html.encode(), AGORA)
        self.assertEqual([x.url for x in seg], [f"{base}/tarifas-de-pedagio"])
        self.assertEqual(fretes.normalizar(p, html.encode(), AGORA), [])
        self.assertEqual(fretes.seguintes(p, tabela_antt(["P1"], ["60,00"]).encode(), AGORA), [])

    def test_praca_desativada_na_base_sem_parar_falha(self):
        ids = [x["id_sem_parar"] for r in self.ref["rotas"].values() for x in r["pedagio"]["pracas"]]
        ativo = "id_praca,situacao\n" + "".join(f"{i},ativa\n" for i in ids)
        fretes.conferir_pracas(ativo.encode(), self.ref)
        with self.assertRaises(ErroFonte):
            fretes.conferir_pracas(ativo.replace(f"{ids[0]},ativa", f"{ids[0]},encerrada").encode(), self.ref)

    def test_soma_por_rota_e_nunca_parcial(self):
        tarifas = {c: {n: Decimal(1) for n in range(1, 10)} for c in self.ref["pedagio"]["concessoes"]}
        r = fretes.pedagio_por_rota(self.ref, tarifas, AGORA)
        n_rond = len(self.ref["rotas"]["sorriso_rondonopolis"]["pedagio"]["pracas"])
        self.assertEqual(r["sorriso_rondonopolis"]["valor"], Decimal(n_rond))
        self.assertIsNone(r["sorriso_santos"]["valor"])          # praças SP sem tarifa automática
        self.assertTrue(r["sorriso_santos"]["faltando"])
        self.assertIsNone(r["sapezal_porto_velho"]["valor"])     # sem praça mapeada: None, nunca 0
        sem = fretes.pedagio_por_rota(self.ref, {}, AGORA)
        self.assertIsNone(sem["sorriso_rondonopolis"]["valor"])

    def test_consolidar_exige_portaria_e_base_conferida(self):
        tar = [{"_fretes": "tarifa", "concessao": c, "tarifas": {n: Decimal(2) for n in range(1, 10)}}
               for c in self.ref["pedagio"]["concessoes"]]
        self.assertEqual(fretes.consolidar(tar, AGORA), [])
        r = por_id(fretes.consolidar([{"_fretes": "portaria"}, {"_fretes": "sem_parar"}] + tar, AGORA))
        vig = self.ref["piso_antt"]["vigencia_desde"]
        x = r[f"fretes.pedagio_t|sorriso_rondonopolis|rodotrem_9_eixos|graneleiro|{vig}"]
        n = len(self.ref["rotas"]["sorriso_rondonopolis"]["pedagio"]["pracas"])
        cap = self.ref["veiculos_antt"]["rodotrem_9_eixos"]["capacidade_liquida_t"]["graneleiro"]
        self.assertEqual(Decimal(x["valor"]), (Decimal(2 * n) * 9 / Decimal(str(cap))).quantize(Decimal("0.01")))
        sem_base = por_id(fretes.consolidar([{"_fretes": "portaria"}] + tar, AGORA))
        self.assertIsNone(sem_base[f"fretes.pedagio_t|sorriso_rondonopolis|rodotrem_9_eixos|graneleiro|{vig}"]["valor"])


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
    CSV = b"observation_date,DCOILBRENTEU\n2026-11-26,98.14\n2026-11-27,.\n2026-11-30,99.13\n"

    def test_spot_serie_propria_e_feriado_ausente(self):
        regs = brent_eia.ler_csv(self.CSV, AGORA)
        self.assertEqual([(r["campos"]["serie"], r["referencia"], r["valor"]) for r in regs],
                         [("brent_eia.brent_spot", "2026-11-26", "98.14"), ("brent_eia.brent_spot", "2026-11-30", "99.13")])
        self.assertEqual(regs[0]["natureza"], "OBSERVADO")

    def test_layout_faixa_e_data_futura(self):
        for corpo in (b"DATE,VALUE\n2026-11-26,98\n", b"observation_date,DCOILBRENTEU\n2026-11-26,900\n",
                      b"observation_date,DCOILBRENTEU\n2026-12-09,98\n", b"observation_date,DCOILBRENTEU\n2026-11-27,.\n"):
            with self.assertRaises(ErroFonte):
                brent_eia.ler_csv(corpo, AGORA)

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
