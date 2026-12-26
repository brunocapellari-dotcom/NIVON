"""Conab Boletim Logístico (PDF). Linhas artificiais no formato que o pdfplumber devolve; nunca dado real.

Na linha crua, None = continuação de célula mesclada (a origem da linha de cima vale) e '' = célula vazia.
"""
import io
import unittest
from contextlib import redirect_stderr
from datetime import UTC, datetime

from nivon.fontes import conab_logistico as c
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
CAB = [["ROTAS", None, "DISTÂNCIA", "R$ / tonelada", None, None, "VARIAÇÃO (%)", None],
       ["ORIGEM-UF", "DESTINO-UF", "KM", "out/25", "Set/26", "Out/26", "ANO", "MÊS"]]


def titulo(estado):
    return ["#TXT", f"Tabela 8 - Preços de fretes praticados em {estado}"]


def rotas(origem, n, uf="MT", base=100):
    """n rotas da mesma origem (1ª com o nome, demais mescladas): 100 -> 110 -> 121 (ANO 21%, MÊS 10%)."""
    out = []
    for i in range(n):
        a, m, v = base + i, (base + i) * 1.1, (base + i) * 1.21
        out.append([origem if i == 0 else None, f"DESTINO {i} ({uf})", f"{1000 + i:,}".replace(",", "."),
                    None, f"{a:.1f}".replace(".", ","), f"{m:.1f}".replace(".", ","),
                    f"{v:.1f}".replace(".", ","), "21%", "10%"])
    return out


def ler(linhas, edicao="2026-11-01"):
    err = io.StringIO()
    with redirect_stderr(err):
        regs = c.ler(linhas, edicao=edicao, agora=AGORA, url="https://www.gov.br/x")
    return {r["identidade"]: r for r in regs}, err.getvalue()


class Indice(unittest.TestCase):
    HTML = (b'<a href="https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico/'
            b'boletim-logistico-novembro-2026.pdf/@@download/file">nov</a>'
            b'<a href="https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico/'
            b'boletim-logistico-setembro-2026-pdf.pdf/@@download/file">set</a>'
            b'<a href="https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico/'
            b'boletim-logistico-abril-2026/@@download/file">abr</a>'
            b'<a href="https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico/'
            b'6-boletim-logistico-junho-2024.pdf/@@download/file">jun</a>'
            b'<a href="https://example.com/boletim-logistico-maio-2026.pdf/@@download/file">fora</a>')

    def test_indice_por_mes_da_edicao(self):
        ed = c.indice(self.HTML)
        self.assertEqual(sorted(ed), ["2024-06-01", "2026-04-01", "2026-09-01", "2026-11-01"])
        self.assertTrue(all(u.startswith("https://www.gov.br/conab/") for u in ed.values()))

    def test_diario_pega_so_a_edicao_mais_recente(self):
        (p,) = c.pedidos(AGORA, {})
        (s,) = c.seguintes(p, self.HTML, AGORA)
        self.assertEqual(s.contexto, {"tipo": "pdf", "edicao": "2026-11-01"})

    def test_historico_por_periodo(self):
        (p,) = c.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2024-06-01", "NIVON_HISTORICO_ATE": "2026-06-30"})
        self.assertEqual([s.contexto["edicao"] for s in c.seguintes(p, self.HTML, AGORA)],
                         ["2024-06-01", "2026-04-01"])

    def test_pagina_sem_links_falha(self):
        with self.assertRaises(ErroFonte):
            c.indice(b"<html>nada</html>")

    def test_resposta_que_nao_e_pdf_falha(self):
        with self.assertRaises(ErroFonte):
            c.normalizar(Pedido("b", "https://www.gov.br/x", c.PDF_MIME,
                                contexto={"tipo": "pdf", "edicao": "2026-11-01"}), b"<html>", AGORA)


class Leitura(unittest.TestCase):
    def test_rotas_com_origem_mesclada_e_meses_do_cabecalho(self):
        r, _ = ler([titulo("Mato Grosso"), *CAB, *rotas("SORRISO (MT)", 25)])
        self.assertEqual(len(r), 25)
        x = r["conab.frete_boletim|MT|graos|SORRISO (MT)|DESTINO 3 (MT)|2026-10-01"]
        self.assertEqual((x["valor"], x["unidade"], x["natureza"]), ("124.6", "R$/t", "OBSERVADO"))
        cp = x["campos"]
        self.assertEqual((cp["km"], cp["valor_mes_anterior"], cp["mes_anterior"]), (1003, "113.3", "2026-09-01"))
        self.assertEqual((cp["valor_mesmo_mes_ano_anterior"], cp["mes_ano_anterior"]), ("103.0", "2025-10-01"))
        self.assertEqual((cp["edicao"], cp["conteudo"]), ("2026-11-01", "UNTRUSTED_EXTERNAL"))

    def test_secao_de_cafe_em_reais_por_saca_e_sem_informacao(self):
        cafe = [["FRETE DE CAFÉ", None, None, None, None, None, None, None],
                ["ROTAS", None, "DISTÂNCIA", "R$ / saca", None, None, "VARIAÇÃO (%)", None], CAB[1],
                ["ALFENAS (MG)", "GUAXUPÉ (MG)", "100", "6,5", "6,8", "6,8", "5%", "0%"],
                ["LAVRAS (MG)", "VARGINHA (MG)", "106", "SI", "SI", "SI", "-", "-"],
                ["PASSOS (MG)", "VARGINHA (MG)", "220", "SC", "7,0", "7,7", "-", "10%"]]
        r, _ = ler([titulo("Minas Gerais"), *CAB, *rotas("UBERLÂNDIA (MG)", 20, "MG"), *cafe])
        x = r["conab.frete_boletim|MG|cafe|ALFENAS (MG)|GUAXUPE (MG)|2026-10-01"]
        self.assertEqual((x["valor"], x["unidade"]), ("6.8", "R$/saca"))
        self.assertIsNone(r["conab.frete_boletim|MG|cafe|PASSOS (MG)|VARGINHA (MG)|2026-10-01"]["campos"][
            "valor_mesmo_mes_ano_anterior"])
        self.assertFalse(any("LAVRAS" in k for k in r))  # sem informação não vira valor

    def test_layout_antigo_dois_meses_km_sem_ponto_e_decimais(self):
        cab = [["ROTAS", None, "R$ / t", None, "VARIAÇÃO PERCENTUAL (%)"],
               ["ORIGEM-UF", "", "DESTINO-UF", "KM", "", "abr/24", "mai/24", "MÊS"]]
        linhas = [["RIO VERDE (GO)" if i == 0 else None, None, f"DESTINO {i} (SP)", None, f"{1100 + i}",
                   "200,00", "210,00", "", "5,0%", ""] for i in range(21)]
        r, _ = ler([["#TXT", "TABELA 3 / Preços de fretes praticados em Goiás 9"], *cab, *linhas], "2024-06-01")
        x = r["conab.frete_boletim|GO|graos|RIO VERDE (GO)|DESTINO 0 (SP)|2024-05-01"]
        self.assertEqual((x["valor"], x["campos"]["km"], x["campos"]["mes_ano_anterior"]), ("210.00", 1100, None))

    def test_tabela_de_estado_sem_atualizacao_fica_no_seu_mes(self):
        cab_pi = [CAB[0], ["ORIGEM-UF", "DESTINO-UF", "KM", "Set/25", "Ago/26", "Set/26", "ANO", "MÊS"]]
        r, _ = ler([titulo("Mato Grosso"), *CAB, *rotas("SORRISO (MT)", 20),
                    ["#TXT", "Tabela 12 - Preços de fretes praticados no Piauí"], *cab_pi,
                    *rotas("URUÇUÍ (PI)", 3, "PI")])
        self.assertIn("conab.frete_boletim|PI|graos|URUCUI (PI)|DESTINO 0 (PI)|2026-09-01", r)


class FailClosed(unittest.TestCase):
    def base(self):
        return [titulo("Mato Grosso"), *CAB, *rotas("SORRISO (MT)", 22)]

    def assert_descartada(self, tabela):
        r, diag = ler([*self.base(), ["#TXT", "Tabela 9 - Preços de fretes praticados no Mato Grosso do Sul"],
                       *CAB, *tabela])
        self.assertEqual(len(r), 22)
        self.assertFalse(any("|MS|" in k for k in r))
        self.assertIn('"MS/graos"', diag)

    def test_origem_em_celula_vazia_descarta_a_tabela(self):
        self.assert_descartada([["DOURADOS (MS)", "PARANAGUÁ (PR)", "156", "200,0", "248,0", "255,0", "28%", "3%"],
                                ["", "MARINGÁ (PR)", "84", "94,0", "120,0", "120,0", "28%", "0%"]])

    def test_varias_cidades_numa_celula_descarta_a_tabela(self):
        self.assert_descartada([["DOURADOS (MS)\nMARACAJU (MS)", "PARANAGUÁ (PR)", "156", "200,0", "248,0",
                                 "255,0", "28%", "3%"]])

    def test_nome_solto_de_celula_mesclada_descarta_a_tabela(self):
        self.assert_descartada([["DOURADOS (MS)", "", "84", "94,0", "120,0", "120,0", "28%", "0%"],
                                ["PARANAGUÁ (PR)"]])

    def test_variacao_que_nao_bate_descarta_a_tabela(self):
        self.assert_descartada([["DOURADOS (MS)", "PARANAGUÁ (PR)", "156", "200,0", "248,0", "255,0", "8%", "3%"]])

    def test_rota_repetida_por_origem_perdida_descarta_a_tabela(self):
        self.assert_descartada([["DOURADOS (MS)", "SANTOS (SP)", "900", "200,0", "248,0", "255,0", "28%", "3%"],
                                [None, "SANTOS (SP)", "960", "210,0", "250,0", "260,0", "24%", "4%"]])

    def test_cabecalho_de_meses_errado_descarta_a_tabela(self):
        cab = ["ORIGEM-UF", "DESTINO-UF", "KM", "mar/26", "fev/26", "mar/26", "ANO", "MÊS"]
        r, diag = ler([*self.base(), ["#TXT", "Tabela 11 - Preços de fretes praticados no Paraná"], CAB[0], cab,
                       ["TOLEDO (PR)", "PARANAGUÁ (PR)", "640", "170,0", "218,0", "210,0", "24%", "-4%"]])
        self.assertEqual(len(r), 22)
        self.assertIn('"PR/graos"', diag)

    def test_poucas_rotas_legiveis_falha(self):
        with self.assertRaises(ErroFonte):
            ler([titulo("Mato Grosso"), *CAB, *rotas("SORRISO (MT)", 5)])

    def test_edicao_com_mes_que_nao_e_o_anterior_falha(self):
        with self.assertRaises(ErroFonte):
            ler(self.base(), edicao="2026-12-01")

    def test_estado_desconhecido_falha(self):
        with self.assertRaises(ErroFonte):
            ler([["#TXT", "Tabela 1 - Preços de fretes praticados em Atlântida"], *CAB, *rotas("X (MT)", 22)])

    def test_frete_fora_de_faixa_falha(self):
        linha = ["SINOP (MT)", "SANTOS (SP)", "2.100", "9.000,0", "9.900,0", "10.890,0", "21%", "10%"]
        with self.assertRaises(ErroFonte):
            ler([*self.base(), linha])


if __name__ == "__main__":
    unittest.main()
