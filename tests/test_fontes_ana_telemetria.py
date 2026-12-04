"""ANA telemetria pública: cota diária (última leitura do dia), recusas e relatório de Rios com
histórico. XML artificial, nunca cópia de dado real."""
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from nivon.carga import edicao_boletim as eb
from nivon.fontes import ana_telemetria as ana
from nivon.fontes.base import ErroFonte
from nivon.terminal import boletim

AGORA = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)  # 11h em Brasília


def linha(est, quando, nivel):
    return (f"<DadosHidrometereologicos diffgr:id='x'><CodEstacao>{est}</CodEstacao>"
            f"<DataHora>{quando} </DataHora><Vazao>1.0</Vazao><Nivel>{nivel}</Nivel><Chuva>0.00</Chuva>"
            "</DadosHidrometereologicos>")


def xml(*linhas):
    return ("<?xml version='1.0' encoding='utf-8'?><DataTable xmlns='http://MRCS/'><diffgr:diffgram>"
            + "".join(linhas) + "</diffgr:diffgram></DataTable>").encode()


EST = "16030000"
P = next(p for p in ana.pedidos(AGORA) if p.contexto["estacao"] == EST)


class Leitura(unittest.TestCase):
    def test_ultima_leitura_de_cada_dia_e_sem_nivel_ignorado(self):
        raw = xml(linha(EST, "2026-12-04 10:00:00", "297.00"), linha(EST, "2026-12-04 08:00:00", "298.00"),
                  linha(EST, "2026-12-03 23:00:00", "300.00"), linha(EST, "2026-12-03 07:00:00", "305.00"),
                  linha(EST, "2026-12-02 12:00:00", ""))
        regs = ana.normalizar(P, raw, AGORA)
        por_dia = {r["referencia"]: r for r in regs}
        self.assertEqual(sorted(por_dia), ["2026-12-03", "2026-12-04"])
        self.assertEqual(por_dia["2026-12-04"]["valor"], "297.00")
        self.assertEqual(por_dia["2026-12-03"]["valor"], "300.00")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["hora_leitura"], "10:00")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["serie"], f"ana.cota_{EST}")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["rio"], "Amazonas")

    def test_pedido_sem_login_e_janela_de_dias(self):
        self.assertTrue(P.url.startswith("https://telemetriaws1.ana.gov.br/"))
        self.assertIn("dataInicio=24/11/2026&dataFim=04/12/2026", P.url)
        self.assertEqual(len(ana.pedidos(AGORA)), 5)  # 4 estações + página da Sala de Situação
        sala = next(p for p in ana.pedidos(AGORA) if p.contexto.get("tipo") == "sala")
        self.assertEqual(sala.url, "https://www.gov.br/ana/pt-br/sala-de-situacao/rio-amazonas")
        self.assertEqual(ana.normalizar(sala, b"<html></html>", AGORA), [])

    def test_recusas(self):
        for raw in (b"<!DOCTYPE x><DataTable/>", b"<html>erro</html>", xml(),
                    xml(linha("99999999", "2026-12-04 10:00:00", "1")),
                    xml(linha(EST, "2026-12-04 10:00:00", "99999"))):
            with self.assertRaises(ErroFonte):
                ana.normalizar(P, raw, AGORA)


BASE_PDF = "/ana/pt-br/sala-de-situacao/rio-amazonas/boletins/diario/boletim_01_amazonas_publica"


def texto_sala(dif_itaituba="10"):
    """Texto no formato da 1ª página do boletim (valores artificiais)."""
    return ("Acompanhamento da Bacia do Rio Amazonas\nData do boletim\n03/12/2026\n"
            "MANAUS - RIO NEGRO\nCódigo 14990000 - Área\nData Nível\n02/12/2026 1000 Estiagem 900 100\n"
            "ITAITUBA - RIO TAPAJÓS\nCódigo 17730000 - Área\nData Nível\n(cm)\nReferência Limite\n"
            f"02/12/2026 210 Estiagem 200 10\n03/12/2026 210 Estiagem 200 {dif_itaituba}\n"
            "ITACOATIARA - RIO AMAZONAS\nCódigo 16030000 - Área\n03/12/2026 500 Normal 450 50\n")


class SalaDeSituacao(unittest.TestCase):
    HOJE = date(2026, 12, 4)

    def test_pdf_mais_recente_pela_data_do_nome(self):
        html = (f"<a href='https://www.gov.br{BASE_PDF}2711-1.pdf'>a</a><a href='{BASE_PDF}0312-1.pdf'>b</a>"
                f"<a href='https://www.gov.br{BASE_PDF}0312.pdf'>c</a><a href='https://x.com{BASE_PDF}0412.pdf'>")
        self.assertEqual(ana.pdf_mais_recente(html, self.HOJE), f"https://www.gov.br{BASE_PDF}0312-1.pdf")
        # dezembro listado em janeiro é do ano anterior, não do futuro
        self.assertEqual(ana.pdf_mais_recente(f"<a href='{BASE_PDF}3112.pdf'>", date(2027, 1, 2)),
                         f"https://www.gov.br{BASE_PDF}3112.pdf")
        for velho in ("", f"<a href='{BASE_PDF}1011.pdf'>"):
            with self.assertRaises(ErroFonte):
                ana.pdf_mais_recente(velho, self.HOJE)

    def test_seguintes_so_da_pagina(self):
        sala = next(p for p in ana.pedidos(AGORA) if p.contexto.get("tipo") == "sala")
        [pdf] = ana.seguintes(sala, f"<a href='{BASE_PDF}0312.pdf'>".encode(), AGORA)
        self.assertEqual(pdf.aceitar, ("application/pdf",))
        self.assertEqual(ana.seguintes(P, b"", AGORA), [])

    def test_le_referencia_e_limite_das_estacoes_do_boletim(self):
        data, tab = ana.ler_sala(texto_sala())
        self.assertEqual(data, date(2026, 12, 3))
        self.assertEqual(sorted(tab), ["16030000", "17730000"])  # Manaus fica de fora
        self.assertEqual(tab["17730000"][-1], (date(2026, 12, 3), Decimal(210), "Estiagem", Decimal(200),
                                               Decimal(10)))
        self.assertEqual(tab["16030000"][0][2], "Normal")

    def test_diferenca_que_nao_fecha_e_recusada(self):
        with self.assertRaises(ErroFonte):
            ana.ler_sala(texto_sala(dif_itaituba="11"))
        with self.assertRaises(ErroFonte):
            ana.ler_sala("sem data do boletim Código 17730000 03/12/2026 1 Estiagem 1 0")

    def test_registro_limite_e_recusa_de_nao_pdf(self):
        pdf = ana.Pedido("sala_situacao_pdf", "https://www.gov.br/x.pdf", ("application/pdf",),
                         contexto={"tipo": "pdf"})
        with self.assertRaises(ErroFonte):
            ana.normalizar(pdf, b"<html>bloqueio</html>", AGORA)
        orig = ana._texto_pdf
        ana._texto_pdf = lambda raw: texto_sala()
        try:
            regs = ana.normalizar(pdf, b"%PDF-1.7", AGORA)
        finally:
            ana._texto_pdf = orig
        r = next(x for x in regs if x["identidade"] == "ana.limite_17730000|17730000|2026-12-03")
        self.assertEqual(r["valor"], "200")
        self.assertEqual(r["natureza"], "INFORMADO")
        self.assertEqual(r["publicacao"], "2026-12-03")
        self.assertEqual(r["campos"]["estado_referencia"], "Estiagem")


class Relatorio(unittest.TestCase):
    def test_rios_com_ultimos_dias_e_variacao(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {"rio": "Amazonas", "hora_leitura": "10:00"}}
               for d, v in ((4, 297), (3, 300), (2, 304), (1, 310), (30 % 30 or 1, 310))]
        obs.append({**obs[0], "data_referencia": date(2026, 11, 26), "valor": Decimal(330)})
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        self.assertEqual([d.day for d, _ in rio["historico"]], [4, 3, 2, 1, 26])  # um por dia
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        self.assertIn("Itacoatiara — rio Amazonas", html)
        # formato da tabela da Sala de Situação: Data | Nível | Referência | Limite | Diferença
        self.assertIn("<td>Data</td><td class='v'>Nível (cm)</td><td>Referência</td><td class='v'>Limite (cm)</td>"
                      "<td class='v'>Diferença (cm)</td>", html)
        self.assertIn("<tr><td>04/12/2026<br><span class='ref'>até 10:00</span></td><td class='v'>297</td>"
                      "<td>—</td><td class='v'>—</td><td class='v'>—</td></tr>", html)
        self.assertIn("<tr><td>26/11/2026</td><td class='v'>330</td>", html)
        self.assertIn("sem boletim da Sala de Situação coletado", html)   # sem boletim da Sala: avisa

    def test_referencia_limite_e_diferenca(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {"rio": "Amazonas"}} for d, v in ((4, 297), (3, 300), (2, 304))]
        obs += [{"serie": f"ana.limite_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                 "valor": Decimal(lim), "campos": {"estado_referencia": ref}}
                for d, lim, ref in ((3, 310, "Estiagem"), (2, 290, "Normal"))]
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        self.assertFalse(any(i["item"].startswith("ana.limite_") for i in itens))  # não vira item próprio
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        # 04/12 ainda sem boletim: usa o limite de 03/12 (310) -> 297 - 310
        self.assertIn("<tr><td>04/12/2026</td><td class='v'>297</td><td>Estiagem</td><td class='v'>310</td>"
                      "<td class='v'><span class='dn'>-13</span></td></tr>", html)
        self.assertIn("<tr><td>03/12/2026</td><td class='v'>300</td><td>Estiagem</td><td class='v'>310</td>"
                      "<td class='v'><span class='dn'>-10</span></td></tr>", html)
        # cada dia com a própria referência e limite
        self.assertIn("<tr><td>02/12/2026</td><td class='v'>304</td><td>Normal</td><td class='v'>290</td>"
                      "<td class='v'><span class='up'>+14</span></td></tr>", html)
        self.assertIn("Cota 95%", html)
        self.assertNotIn("sem boletim da Sala", html)

    def test_sem_boletim_da_sala_avisa_em_vez_de_sumir(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {}} for d, v in ((4, 297), (3, 300))]
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        self.assertIn("sem boletim da Sala de Situação coletado", html)
        self.assertIn("<td class='v'>297</td><td>—</td><td class='v'>—</td><td class='v'>—</td>", html)


if __name__ == "__main__":
    unittest.main()
