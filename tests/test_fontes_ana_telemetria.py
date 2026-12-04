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
        self.assertEqual(len(ana.pedidos(AGORA)), 4)

    def test_recusas(self):
        for raw in (b"<!DOCTYPE x><DataTable/>", b"<html>erro</html>", xml(),
                    xml(linha("99999999", "2026-12-04 10:00:00", "1")),
                    xml(linha(EST, "2026-12-04 10:00:00", "99999"))):
            with self.assertRaises(ErroFonte):
                ana.normalizar(P, raw, AGORA)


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
        self.assertIn("04/12 <span class='ref'>até 10:00</span>", html)
        self.assertIn("297 cm", html)
        self.assertIn("-3 cm", html)           # 04/12 contra 03/12
        self.assertIn("Variação em 4 dias", html)
        self.assertIn("-33 cm", html)          # 04/12 contra 26/11


if __name__ == "__main__":
    unittest.main()
