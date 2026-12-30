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
        self.assertIn("portos", b.modulos_do_dia(TER))
        self.assertIn("fretes", b.modulos_do_dia(TER))
        self.assertNotIn("fluxo_rodoviario", b.modulos_do_dia(QUA))
        self.assertIn("safra_brasil", b.modulos_do_dia(QUA))
        self.assertIn("safra_eua_argentina", b.modulos_do_dia(SEX))
        self.assertNotIn("fretes", b.modulos_do_dia(SEG))
        self.assertEqual(b.modulos_do_dia(SAB), [])
        self.assertEqual(b.modulos_do_dia(date(2026, 12, 25), feriados={date(2026, 12, 25)}), [])

    def test_especial_mensal(self):
        self.assertEqual(b.data_especial_mensal(2026, 12), date(2026, 12, 15))
        self.assertEqual(b.data_especial_mensal(2026, 11), date(2026, 11, 16))  # 15/11 domingo
        self.assertEqual(b.data_especial_mensal(2026, 12, data_conab=date(2026, 12, 17)), date(2026, 12, 18))
        from nivon.nucleo import config
        import copy
        dados = config.carregar()
        # pausado pelo dono (17/12/2026): no dia do especial não sai nem ele nem o fluxo rodoviário
        self.assertFalse(dados["boletim"]["especial_mensal"]["ativo"])
        self.assertNotIn("especial_mensal", b.modulos_do_dia(date(2026, 12, 15), dados=dados))
        self.assertNotIn("fluxo_rodoviario", b.modulos_do_dia(date(2026, 12, 15), dados=dados))
        ativo = copy.deepcopy(dados)
        ativo["boletim"]["especial_mensal"]["ativo"] = True
        self.assertIn("especial_mensal", b.modulos_do_dia(date(2026, 12, 15), dados=ativo))
        self.assertIn("fluxo_rodoviario", b.modulos_do_dia(date(2026, 12, 15), dados=ativo))
        self.assertNotIn("fluxo_rodoviario", b.modulos_do_dia(date(2026, 12, 14), dados=ativo))
        self.assertNotIn("especial_mensal", b.modulos_do_dia(date(2026, 12, 14), dados=ativo))


class Montagem(unittest.TestCase):
    OBS = [obs("cepea.soja_paranagua", date(2026, 12, 4), "140.10"),
           obs("cepea.soja_paranagua", date(2026, 12, 7), "142.90"),
           obs("ana.cota_16030000", date(2026, 12, 6), "1200"),
           obs("ana.cota_16030000", date(2026, 12, 7), "1180"),
           obs("dolar_fechamento.usd_brl_17h", date(2026, 12, 7), "5.40", situacao="QUARENTENA")]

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
        ptax = self.item(itens, "dolar_fechamento.usd_brl_17h")
        self.assertIsNone(ptax["valor"])
        self.assertIsNone(ptax["variacao_pct"])
        self.assertFalse(ptax["contingencia"])
        self.assertIn("Dólar comercial 17h: sem dado", b.texto(itens))

    def test_nao_usa_dado_futuro(self):
        itens = b.montar(SEG, [obs("ana.cota_16030000", date(2026, 12, 8), "999")],
                         fontes_ok_hoje={"ana"}, modo="interno")
        self.assertIsNone(self.item(itens, "ana.cota_16030000")["valor"])


class ReservaBrent(unittest.TestCase):
    """Brent spot EIA só substitui o BZ=F quando ele falta, sempre identificado."""
    SPOT = [obs("brent_eia.brent_spot", date(2026, 12, 3), "97.00"),
            obs("brent_eia.brent_spot", date(2026, 12, 4), "98.00")]

    def brent(self, observacoes, ok):
        return next(i for i in b.montar(SEG, observacoes, fontes_ok_hoje=ok, modo="interno")
                    if i["item"] == "brent.brent_c1")

    def test_primaria_do_dia_prevalece(self):
        i = self.brent(self.SPOT + [obs("brent.brent_c1", date(2026, 12, 4), "63.10")], {"brent", "brent_eia"})
        self.assertEqual((i["valor"], i["reserva"], i["serie_exibida"], i["etiqueta"]),
                         (Decimal("63.10"), False, "brent.brent_c1", None))

    def test_primaria_ausente_usa_reserva_com_etiqueta(self):
        i = self.brent(self.SPOT, {"brent_eia"})
        self.assertEqual((i["valor"], i["reserva"], i["serie_exibida"], i["fonte"]),
                         (Decimal("98.00"), True, "brent_eia.brent_spot", "brent_eia"))
        self.assertEqual(i["etiqueta"], "Reserva: Brent spot (EIA) de 04/12")
        self.assertEqual(i["variacao_pct"], Decimal("1.03"))  # variação dentro da própria reserva

    def test_primaria_atrasada_so_troca_se_reserva_mais_recente(self):
        velho = [obs("brent.brent_c1", date(2026, 12, 4), "63.10")]
        i = self.brent(self.SPOT + velho, {"brent_eia"})  # Yahoo falhou hoje; reserva também é de 04/12
        self.assertEqual((i["valor"], i["reserva"], i["etiqueta"]), (Decimal("63.10"), False, "Atualizado em 04/12"))

    def test_sem_nenhuma_fica_sem_dado(self):
        i = self.brent([], set())
        self.assertEqual((i["valor"], i["reserva"]), (None, False))


if __name__ == "__main__":
    unittest.main()
