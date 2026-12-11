"""ANP biocombustíveis, IBGE SIDRA (6588/255/259) e Comex Stat por município de MT.
Dados artificiais (valores e nomes inventados), nunca cópia de dado real."""
import io
import json
import unittest
import zipfile
from datetime import UTC, datetime

from nivon.fontes import anp_biocombustiveis as anp
from nivon.fontes import comexstat, ibge_sidra
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
CAP_E = ("Mês/Ano,Razão Social,CNPJ,Região,Estado,Município,Capacidade Produção Etanol Anidro (m³/d),"
         "Capacidade Produção Etanol Hidratado (m³/d)\n")
CAP_B = "Mês/Ano,Razão Social,CNPJ,Região,Estado,Município,Capacidade Produção Biodiesel (m³/d)\n"


def zip_(arquivos: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, txt in arquivos.items():
            z.writestr(nome, txt.encode("utf-8-sig"))
    return buf.getvalue()


def etanol(mp=None, prod=None, cap=None):
    return zip_({
        "Etanol_MatériaPrima.csv": mp or ("Mês/Ano,Região,Estado,Produto,Quantidade Processada (t)\n"
                                         '10/2026,CENTRO-OESTE,Mato Grosso,MILHO,"1000,500"\n'
                                         '10/2026,CENTRO-OESTE,Mato Grosso,CANA DE AÇÚCAR,"2000,000"\n'
                                         '01/2020,SUDESTE,São Paulo,CANA DE AÇÚCAR,"9,000"\n'),
        "Etanol_Produção.csv": prod or ("Mês/Ano,Região,Estado,Produção Etanol Hidratado(m³),"
                                       "Produção Etanol Anidro (m³)\n10/2026,CENTRO-OESTE,Mato Grosso,,300\n"),
        "Etanol_Capacidade 2021-2026.csv": cap or (CAP_E + "10/2026,USINA FICTICIA SA,11111111000111,CENTRO-OESTE,"
                                                   "Mato Grosso,CIDADE A,100,\"200,5\"\n"
                                                   "10/2026,OUTRA FICTICIA SA,22222222000122,CENTRO-OESTE,"
                                                   "Mato Grosso,CIDADE B,50,0\n"
                                                   "10/2026,PAULISTA FICTICIA SA,33333333000133,SUDESTE,"
                                                   "São Paulo,CIDADE C,10,10\n"),
    })


def por_id(regs):
    return {r["identidade"]: r for r in regs}


class AnpBiocombustiveis(unittest.TestCase):
    def pedido(self, tipo, env=None):
        return next(p for p in anp.pedidos(AGORA, env) if p.chave == tipo)

    def test_pedidos_dois_zips_em_host_permitido(self):
        ps = anp.pedidos(AGORA)
        self.assertEqual({p.chave for p in ps}, {"etanol", "biodiesel"})
        self.assertEqual(ps[0].contexto["de"], "2025-11")
        self.assertTrue(all(p.url.startswith("https://www.gov.br/anp/") for p in ps))

    def test_materia_prima_separa_milho_de_cana_por_uf(self):
        r = por_id(anp.normalizar(self.pedido("etanol"), etanol(), AGORA))
        milho = r["anp_bio.materia_prima_etanol_t|MT|milho|2026-10-01"]
        self.assertEqual((milho["valor"], milho["unidade"], milho["natureza"]), ("1000.500", "t", "OBSERVADO"))
        self.assertIn("anp_bio.materia_prima_etanol_t|MT|cana_de_acucar|2026-10-01", r)
        self.assertNotIn("anp_bio.materia_prima_etanol_t|SP|cana_de_acucar|2020-01-01", r)  # fora da janela

    def test_vazio_e_ausencia_nunca_zero(self):
        r = por_id(anp.normalizar(self.pedido("etanol"), etanol(), AGORA))
        self.assertIsNone(r["anp_bio.producao_etanol_m3|MT|hidratado|2026-10-01"]["valor"])
        self.assertEqual(r["anp_bio.producao_etanol_m3|MT|anidro|2026-10-01"]["valor"], "300")

    def test_capacidade_soma_por_uf_e_planta_so_de_mt(self):
        r = por_id(anp.normalizar(self.pedido("etanol"), etanol(), AGORA))
        uf = r["anp_bio.capacidade_etanol_m3d|MT|hidratado|2026-10-01"]
        self.assertEqual((uf["valor"], uf["campos"]["plantas"]), ("200.5", 2))
        planta = r["anp_bio.capacidade_etanol_m3d|MT|11111111000111|anidro|2026-10-01"]
        self.assertEqual((planta["valor"], planta["campos"]["municipio"]), ("100", "CIDADE A"))
        self.assertFalse(any("33333333000133" in k for k in r))
        self.assertIn("anp_bio.capacidade_etanol_m3d|SP|anidro|2026-10-01", r)

    def test_historico_le_a_serie_inteira(self):
        r = por_id(anp.normalizar(self.pedido("etanol", {"NIVON_HISTORICO_DESDE": "2017-01-01"}), etanol(), AGORA))
        self.assertIn("anp_bio.materia_prima_etanol_t|SP|cana_de_acucar|2020-01-01", r)

    def test_cabecalho_mudado_falha(self):
        ruim = etanol(mp="Mês/Ano,Região,Estado,Produto,Quantidade (t)\n10/2026,X,Mato Grosso,MILHO,1\n")
        with self.assertRaises(ErroFonte):
            anp.normalizar(self.pedido("etanol"), ruim, AGORA)

    def test_estado_desconhecido_falha(self):
        ruim = etanol(mp="Mês/Ano,Região,Estado,Produto,Quantidade Processada (t)\n10/2026,X,Matto Grosso,MILHO,1\n")
        with self.assertRaises(ErroFonte):
            anp.normalizar(self.pedido("etanol"), ruim, AGORA)

    def test_planta_repetida_com_valor_diferente_falha(self):
        cap = CAP_E + ("10/2026,A SA,11111111000111,CENTRO-OESTE,Mato Grosso,C,100,1\n"
                       "10/2026,A SA,11111111000111,CENTRO-OESTE,Mato Grosso,C,90,1\n")
        with self.assertRaises(ErroFonte):
            anp.normalizar(self.pedido("etanol"), etanol(cap=cap), AGORA)

    def test_zip_com_membro_estranho_falha(self):
        with self.assertRaises(ErroFonte):
            anp.normalizar(self.pedido("etanol"), zip_({"../x.csv": "a"}), AGORA)
        with self.assertRaises(ErroFonte):
            anp.normalizar(self.pedido("etanol"), b"nao e zip", AGORA)

    def test_biodiesel_producao_por_regiao_e_materia_prima_por_uf(self):
        raw = zip_({
            "Biodiesel_DadosAbertos_CSV_MatériaPrima.csv": "Mês/Ano,Região,Estado,Produto,Quantidade (m³)\n"
                                                         '10/2026,CENTRO-OESTE,Mato Grosso,ÓLEO DE SOJA (GLYCINE MAX),"10,5"\n',
            "Biodiesel_DadosAbertos_CSV_Produção.csv": 'Mês/Ano,Região,Produção de Biodiesel\n10/2026,CENTRO OESTE,"7,25"\n',
            "Biodiesel_DadosAbertos_CSV_Capacidade.csv": CAP_B + "10/2026,B SA,44444444000144,CENTRO-OESTE,"
                                                                 "Mato Grosso,C,\"650,00\"\n",
        })
        r = por_id(anp.normalizar(self.pedido("biodiesel"), raw, AGORA))
        self.assertEqual(r["anp_bio.materia_prima_biodiesel_m3|MT|oleo_de_soja|2026-10-01"]["valor"], "10.5")
        self.assertEqual(r["anp_bio.producao_biodiesel_m3|centro_oeste|2026-10-01"]["valor"], "7.25")
        self.assertEqual(r["anp_bio.capacidade_biodiesel_m3d|MT|44444444000144|biodiesel|2026-10-01"]["valor"],
                         "650.00")


def sidra(linhas, d4="Produtos"):
    cab = {"NC": "Nível Territorial (Código)", "NN": "Nível Territorial", "MC": "c", "MN": "Unidade de Medida",
           "V": "Valor", "D1C": "c", "D1N": "Território", "D2C": "c", "D2N": "Variável", "D3C": "c", "D3N": "Período",
           "D4C": "c", "D4N": d4}
    return json.dumps([cab, *linhas]).encode()


def linha(nc, d1c, d1n, d2c, d2n, d3c, d3n, d4c, d4n, mn, v):
    return {"NC": nc, "NN": "", "MC": "", "MN": mn, "V": v, "D1C": d1c, "D1N": d1n, "D2C": d2c, "D2N": d2n,
            "D3C": d3c, "D3N": d3n, "D4C": d4c, "D4N": d4n}


class IbgeSidra(unittest.TestCase):
    def pedido(self, tipo, env=None):
        return next(p for p in ibge_sidra.pedidos(AGORA, env) if p.chave == tipo)

    def test_pedidos_brasil_mt_e_municipios_de_mt(self):
        p = self.pedido("estoque")
        self.assertIn("/t/255/n1/all/n3/51/n6/in%20n3%2051/v/2173/p/last%202/", p.url)
        self.assertIn("/t/259/", self.pedido("capacidade").url)
        self.assertIn("/t/6588/n1/all/n3/51/", self.pedido("lspa").url)
        hist = self.pedido("estoque", {"NIVON_HISTORICO_DESDE": "2006-09-01"})
        self.assertIn("/p/200701-202602/", hist.url)  # começa no início da própria tabela

    def test_estoque_municipal_simbolos_do_ibge(self):
        raw = sidra([
            linha("6", "5100001", "Cidade Ficticia (MT)", "2173", "Estoque", "202601", "1º semestre 2026",
                  "3047", "Soja (em grão)", "Toneladas", "1234"),
            linha("6", "5100002", "Outra Ficticia (MT)", "2173", "Estoque", "202601", "1º semestre 2026",
                  "3047", "Soja (em grão)", "Toneladas", "-"),
            linha("6", "5100003", "Terceira (MT)", "2173", "Estoque", "202601", "1º semestre 2026",
                  "3047", "Soja (em grão)", "Toneladas", "X"),
            linha("3", "51", "Mato Grosso", "2173", "Estoque", "202602", "2º semestre 2026",
                  "118423", "Total", "Toneladas", "..."),
        ])
        r = por_id(ibge_sidra.normalizar(self.pedido("estoque"), raw, AGORA))
        a = r["ibge.estoque_t|5100001|soja|2026-06-30"]
        self.assertEqual((a["valor"], a["campos"]["municipio"], a["natureza"]), ("1234", "Cidade Ficticia", "OBSERVADO"))
        self.assertEqual(r["ibge.estoque_t|5100002|soja|2026-06-30"]["valor"], "0")  # "-" = zero absoluto
        sig = r["ibge.estoque_t|5100003|soja|2026-06-30"]
        self.assertEqual((sig["valor"], sig["campos"]["simbolo_ibge"]), (None, "X"))
        self.assertIsNone(r["ibge.estoque_t|MT|total|2026-12-31"]["valor"])

    def test_capacidade_de_armazenagem(self):
        raw = sidra([linha("6", "5100001", "Cidade Ficticia (MT)", "153", "Capacidade útil", "202601",
                           "1º semestre 2026", "114628", "Silos", "Toneladas", "500")], d4="Armazéns")
        r = por_id(ibge_sidra.normalizar(self.pedido("capacidade"), raw, AGORA))
        self.assertEqual(r["ibge.capacidade_armazenagem_t|5100001|silos|2026-06-30"]["valor"], "500")

    def test_lspa_e_vintage_estimada(self):
        raw = sidra([linha("3", "51", "Mato Grosso", "35", "Produção", "202610", "outubro 2026",
                           "39443", "1.17 Soja", "Toneladas", "100")], d4="Produto")
        r = por_id(ibge_sidra.normalizar(self.pedido("lspa"), raw, AGORA))
        x = r["ibge.lspa|MT|soja|producao|2026-10-01"]
        self.assertEqual((x["valor"], x["natureza"], x["campos"]["ano_safra"]), ("100", "ESTIMADO", 2026))

    def test_pim_oleos_indice_nacional(self):
        p = self.pedido("pim_oleos")
        self.assertIn("/t/8885/n1/all/v/12606/p/last%2013/c542/", p.url)
        raw = sidra([linha("1", "1", "Brasil", "12606", "PIMPF - Número-índice", "202610", "outubro 2026",
                           "129182", "10.41 Óleos em bruto", "Número-índice", "111.5")], d4="Grupos")
        r = por_id(ibge_sidra.normalizar(p, raw, AGORA))
        x = r["ibge.pim_oleos_indice|BR|oleos_vegetais_bruto|2026-10-01"]
        self.assertEqual((x["valor"], x["unidade"], x["natureza"]), ("111.5", "índice 2022=100", "OBSERVADO"))
        ruim = sidra([linha("1", "1", "Brasil", "12606", "x", "202610", "o", "129182", "x", "Toneladas", "1")])
        with self.assertRaises(ErroFonte):
            ibge_sidra.normalizar(p, ruim, AGORA)

    def test_fora_de_mt_unidade_ou_categoria_nao_pedida_falham(self):
        casos = [
            linha("6", "4100001", "Cidade (PR)", "2173", "E", "202601", "s", "3047", "Soja", "Toneladas", "1"),
            linha("6", "5100001", "Cidade (MT)", "2173", "E", "202601", "s", "3047", "Soja", "Mil toneladas", "1"),
            linha("6", "5100001", "Cidade (MT)", "2173", "E", "202601", "s", "3328", "Trigo", "Toneladas", "1"),
            linha("6", "5100001", "Cidade (MT)", "2173", "E", "202603", "s", "3047", "Soja", "Toneladas", "1"),
        ]
        for c in casos:
            with self.subTest(c=c), self.assertRaises(ErroFonte):
                ibge_sidra.normalizar(self.pedido("estoque"), sidra([c]), AGORA)
        with self.assertRaises(ErroFonte):
            ibge_sidra.normalizar(self.pedido("estoque"), json.dumps([{"x": 1}]).encode(), AGORA)


class ComexMunicipio(unittest.TestCase):
    def test_pedido_usa_codigo_de_uf_do_comex(self):
        ps = [p for p in comexstat.pedidos(AGORA) if p.contexto["tipo"] == "municipio_mt"]
        self.assertEqual(len(ps), 2)
        corpo = json.loads(ps[0].corpo)
        self.assertTrue(ps[0].url.endswith("/cities?language=pt"))
        self.assertEqual(corpo["filters"][0], {"filter": "state", "values": [52]})  # MT no Comex Stat, não 51
        self.assertEqual(sorted(corpo["filters"][1]["values"]), sorted(comexstat.SH4_MUNICIPIO))

    def test_normaliza_municipio_e_produto(self):
        p = next(p for p in comexstat.pedidos(AGORA) if p.contexto["tipo"] == "municipio_mt")
        lista = [{"noMunMinsgUf": "Cidade Ficticia - MT", "year": "2026", "monthNumber": "10", "headingCode": "1201",
                  "heading": "Soja", "metricKG": "2000000", "metricFOB": "900000"}]
        r = por_id(comexstat.normalizar(p, json.dumps({"success": True, "data": {"list": lista}}).encode(), AGORA))
        t = r["secex.exportacao_municipio_t|Cidade Ficticia|soja|2026-10-01"]
        self.assertEqual((t["valor"], t["campos"]["sh4"]), ("2000", "1201"))
        self.assertEqual(r["secex.exportacao_municipio_usd|Cidade Ficticia|soja|2026-10-01"]["valor"], "900000")
        for ruim in ({**lista[0], "noMunMinsgUf": "Cidade - PR"}, {**lista[0], "headingCode": "0901"}):
            with self.subTest(ruim=ruim), self.assertRaises(ErroFonte):
                comexstat.normalizar(p, json.dumps({"success": True, "data": {"list": [ruim]}}).encode(), AGORA)



class ComexPorto(unittest.TestCase):
    def pedido(self):
        return next(p for p in comexstat.pedidos(AGORA) if p.contexto["tipo"] == "porto_urf")

    def test_pedido_por_urf_e_sh4(self):
        corpo = json.loads(self.pedido().corpo)
        self.assertEqual(corpo["details"], ["urf", "heading"])
        self.assertEqual(sorted(corpo["filters"][0]["values"]), sorted(comexstat.SH4_MUNICIPIO))

    def test_normaliza_urf_com_nome_do_porto(self):
        lista = [{"year": "2026", "monthNumber": "10", "urf": "0210200 - SANTAREM", "headingCode": "1005",
                  "heading": "Milho", "metricKG": "3000000", "metricFOB": "600000"},
                 {"year": "2026", "monthNumber": "10", "urf": "9999999 - URF FICTICIA", "headingCode": "1201",
                  "heading": "Soja", "metricKG": "1000", "metricFOB": "400"}]
        r = por_id(comexstat.normalizar(self.pedido(), json.dumps({"success": True, "data": {"list": lista}}).encode(),
                                        AGORA))
        t = r["secex.exportacao_porto_t|0210200|milho|2026-10-01"]
        self.assertEqual((t["valor"], t["campos"]["porto"], t["campos"]["urf_nome"]), ("3000", "santarem", "SANTAREM"))
        self.assertEqual(r["secex.exportacao_porto_usd|0210200|milho|2026-10-01"]["valor"], "600000")
        self.assertIsNone(r["secex.exportacao_porto_t|9999999|soja|2026-10-01"]["campos"]["porto"])

    def test_urf_mal_formada_sh4_estranho_ou_repetida_falham(self):
        base = {"year": "2026", "monthNumber": "10", "urf": "0210200 - SANTAREM", "headingCode": "1005",
                "metricKG": "1", "metricFOB": "1"}
        for lista in ([{**base, "urf": "SANTAREM"}], [{**base, "headingCode": "0901"}], [base, base]):
            with self.subTest(lista=lista), self.assertRaises(ErroFonte):
                comexstat.normalizar(self.pedido(), json.dumps({"success": True, "data": {"list": lista}}).encode(),
                                     AGORA)


if __name__ == "__main__":
    unittest.main()
