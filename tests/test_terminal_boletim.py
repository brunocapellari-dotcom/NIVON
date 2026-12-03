"""Montador do boletim: grade, modo externo, contingência e ausência = None."""
import unittest
from datetime import date
from decimal import Decimal

from nivon.terminal import boletim as b

SEG, TER, QUA, SEX, SAB = date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 11), date(2026, 12, 12)


def obs(serie, d, valor, situacao="VALIDO"):
    return {"serie": serie, "data_referencia": d, "valor": valor, "situacao": situacao}


class Grade(unittest.TestCase):
    def test_dias(self):
        self.assertIn("clima", b.modulos_do_dia(SEG))
        self.assertNotIn("rodovias", b.modulos_do_dia(SEG))  # retirado do boletim (Bruno, 03/12/2026)
        self.assertIn("fretes", b.modulos_do_dia(TER))
        self.assertIn("safra_brasil", b.modulos_do_dia(QUA))
        self.assertIn("safra_eua_argentina", b.modulos_do_dia(SEX))
        self.assertNotIn("fretes", b.modulos_do_dia(SEG))
        self.assertEqual(b.modulos_do_dia(SAB), [])
        self.assertEqual(b.modulos_do_dia(date(2026, 12, 25), feriados={date(2026, 12, 25)}), [])

    def test_especial_mensal(self):
        self.assertEqual(b.data_especial_mensal(2026, 12), date(2026, 12, 15))
        self.assertEqual(b.data_especial_mensal(2026, 11), date(2026, 11, 16))  # 15/11 domingo
        self.assertEqual(b.data_especial_mensal(2026, 12, data_conab=date(2026, 12, 17)), date(2026, 12, 18))
        self.assertIn("especial_mensal", b.modulos_do_dia(date(2026, 12, 15)))
        self.assertNotIn("especial_mensal", b.modulos_do_dia(date(2026, 12, 14)))


class Montagem(unittest.TestCase):
    OBS = [obs("cepea.soja_paranagua", date(2026, 12, 4), "140.10"),
           obs("cepea.soja_paranagua", date(2026, 12, 7), "142.90"),
           obs("ana.cota_16030000", date(2026, 12, 6), "1200"),
           obs("ana.cota_16030000", date(2026, 12, 7), "1180"),
           obs("bcb.ptax_venda", date(2026, 12, 7), "5.40", situacao="QUARENTENA")]

    def item(self, itens, serie):
        return next(i for i in itens if i["item"] == serie)

    def test_interno_exibe_cepea_externo_oculta(self):
        interno = b.montar(SEG, self.OBS, fontes_ok_hoje={"cepea", "ana"}, modo="interno")
        externo = b.montar(SEG, self.OBS, fontes_ok_hoje={"cepea", "ana"}, modo="externo")
        self.assertIn("cepea.soja_paranagua", {i["item"] for i in interno})
        self.assertIn("cbot.soja_c1", {i["item"] for i in interno})
        self.assertFalse({i["direito_uso"] for i in externo} & {"uso_interno_ia"})
        self.assertIn("imea.paridade_soja_mt", {i["item"] for i in externo})

    def test_variacao_e_cor(self):
        itens = b.montar(SEG, self.OBS, fontes_ok_hoje={"cepea", "ana"}, modo="interno")
        soja = self.item(itens, "cepea.soja_paranagua")
        self.assertEqual(soja["variacao_pct"], Decimal("2.00"))
        self.assertEqual(soja["cor"], "verde")
        cota = self.item(itens, "ana.cota_16030000")
        self.assertEqual(cota["cor"], "vermelho")
        self.assertFalse(cota["contingencia"])

    def test_contingencia_com_etiqueta(self):
        itens = b.montar(SEG, self.OBS, fontes_ok_hoje={"cepea"}, modo="interno")
        cota = self.item(itens, "ana.cota_16030000")
        self.assertTrue(cota["contingencia"])
        self.assertEqual(cota["etiqueta"], "Atualizado em 07/12")
        self.assertEqual(cota["valor"], Decimal("1180"))

    def test_ausencia_nunca_vira_zero_e_quarentena_ignorada(self):
        itens = b.montar(SEG, self.OBS, fontes_ok_hoje=set(), modo="interno")
        ptax = self.item(itens, "bcb.ptax_venda")
        self.assertIsNone(ptax["valor"])
        self.assertIsNone(ptax["variacao_pct"])
        self.assertFalse(ptax["contingencia"])
        self.assertIn("Dólar PTAX (venda): sem dado", b.texto(itens))

    def test_nao_usa_dado_futuro(self):
        itens = b.montar(SEG, [obs("ana.cota_16030000", date(2026, 12, 8), "999")],
                         fontes_ok_hoje={"ana"}, modo="interno")
        self.assertIsNone(self.item(itens, "ana.cota_16030000")["valor"])


if __name__ == "__main__":
    unittest.main()
