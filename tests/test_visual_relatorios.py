"""Visual dos relatórios (pacote de design de 16/12): moldura comum e layout por relatório.

O pacote define LAYOUT e VISUAL; dados e regras de dado continuam os do repositório. Aqui só se testa
a apresentação: cabeçalho repetido, rodapé, tokens, texto mínimo de 7,5 pt e os blocos de cada relatório."""
import unittest
from datetime import date, datetime, timezone

from nivon.carga import edicao_boletim as e

AGORA = datetime(2026, 12, 7, 9, 40, tzinfo=timezone.utc)
D = date(2026, 12, 7)


def pdf_de(html_):
    """(n.º de páginas, menor fonte em pt, textos por página) do PDF renderizado; None sem WeasyPrint."""
    try:
        import io
        import pdfplumber
        _, completo = e.gerar_pdfs([("x", html_)])
    except ImportError:
        return None
    with pdfplumber.open(io.BytesIO(completo)) as pdf:
        tamanhos = [c["size"] for p in pdf.pages for c in p.chars]
        return len(pdf.pages), min(tamanhos), [p.extract_text() or "" for p in pdf.pages]


class Moldura(unittest.TestCase):
    def test_tokens_cabecalho_running_e_rodape(self):
        h = e.render_html([], D, repeticao=False, gerado_em=AGORA, relatorio="Diesel", distribuicao=True,
                          credito="Criado por Fulano", subtitulo="Preços médios de revenda")
        self.assertIn(":root{--nivon-primaria:#153D2B;", h)
        self.assertIn("--nivon-dourado:#C9A633", h)
        self.assertIn("header{position:running(cab)", h)
        self.assertIn("@top-center{content:element(cab)", h)
        self.assertIn('content:counter(page) " / " counter(pages)', h)
        self.assertIn("border-top:0.6pt solid", h)
        self.assertIn("<div class='tit'><h1>Diesel</h1><p class='st'>Preços médios de revenda</p></div>", h)
        self.assertIn("'Lato','DejaVu Sans'", h)

    def test_subtitulo_semanal_usa_a_ultima_referencia_com_dado(self):
        lista = [{"data_referencia": date(2026, 12, 13), "valor": 7}, {"data_referencia": date(2026, 12, 20),
                                                                        "valor": None}]
        self.assertEqual(e.subtitulo_relatorio("combustiveis", lista),
                         "Preços médios de revenda · semana até 13/12/2026")
        self.assertEqual(e.subtitulo_relatorio("mercado", lista), "Inteligência de mercado e agronegócio")

    def test_relatorio_de_um_modulo_nao_repete_o_nome_numa_faixa(self):
        from nivon.terminal import boletim
        obs = [{"serie": "argentina.progresso_ar", "entidade": "soja|siembra", "data_referencia": D, "valor": "48",
                "natureza": "OBSERVADO", "campos": {}}]
        itens = boletim.montar(D, obs, fontes_ok_hoje={"argentina"}, modo="interno", modulos=["safra_eua_argentina"])
        self.assertTrue(itens)
        nome = "Safra e Comércio Internacional"
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio=nome, distribuicao=True)
        self.assertNotIn(f"<div class='faixa'> {nome}", h)
        self.assertIn(f"<h1>{nome}</h1>", h)
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA)  # boletim inteiro: faixa por módulo
        self.assertIn(f"<div class='faixa'>🌎 {nome}</div>", h)

    def test_pdf_com_cabecalho_em_todas_as_paginas_e_texto_minimo(self):
        corpo = "".join(f"<p>linha {k}</p>" for k in range(160))
        h = e.render_html([], D, repeticao=False, gerado_em=AGORA, relatorio="Teste", distribuicao=True)
        r = pdf_de(h.replace("</div></body>", corpo + "</div></body>"))
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertGreater(paginas, 1)
        self.assertTrue(all("Teste" in t and "NIVON · Inteligência em Agronegócio e Logística" in t for t in textos))
        self.assertTrue(textos[-1].rstrip().endswith(f"{paginas} / {paginas}"))
        self.assertGreaterEqual(round(menor, 1), 7.5)


if __name__ == "__main__":
    unittest.main()
