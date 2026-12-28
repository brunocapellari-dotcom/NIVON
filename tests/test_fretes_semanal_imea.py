"""Regra imea_frete_v1 e planilha semanal de fretes (dados fictícios)."""
import io
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from nivon.carga import fretes_informados as f
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 18, tzinfo=timezone.utc)
CAB = ["Origem", "Destino", "Data", "Semana", "Mês", "Ano", "Unidade", "Valor"]


def _xlsx(linhas):
    import openpyxl
    wb = openpyxl.Workbook()
    for l in linhas:
        wb.active.append(l)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class TestRegra(unittest.TestCase):
    def test_arredonda_para_cima_de_5_em_5(self):
        for v, esp in ((161, 165), (162, 165), (165, 165), (166, 170), (277, 280), ("300.0", 300), ("536.12", 540)):
            self.assertEqual(f.frete_arredondado(v), Decimal(esp))
        self.assertIsNone(f.frete_arredondado(None))
        # Sinop × Miritituba = Sorriso × Miritituba arredondado − 20
        self.assertEqual([f.frete_arredondado(v) - f.SPREAD_SINOP for v in (277, 262, 291, 300)],
                         [260, 245, 275, 280])


class TestPlanilha(unittest.TestCase):
    def test_le_publicacoes_e_marca_spread(self):
        raw = _xlsx([CAB, ["Sorriso", "Santos", datetime(2026, 12, 4), 49, 12, 2026, "R$/Ton", 540],
                     ["Sinop", "Miritituba", datetime(2026, 12, 4), 49, 12, 2026, "R$/Ton", 280],
                     ["Sorriso", "Santos", datetime(2026, 12, 2), 49, 12, 2026, "R$/Ton", 535]])
        r = f.registros_xlsx(raw, sha256="x", arquivo="a.xlsx", agora=AGORA)
        self.assertEqual(len(r), 3)  # duas publicações na mesma semana ficam separadas
        sinop = [x for x in r if x["campos"]["entidade"] == "sinop|itaituba"][0]
        self.assertEqual((sinop["natureza"], sinop["campos"]["tipo_registro"], sinop["campos"]["spread_rs_t"]),
                         ("ESTIMADO", "calculado_spread", "-20"))
        self.assertEqual(sinop["referencia"], "2026-12-04")

    def test_spread_por_data_independe_da_ordem(self):
        def linha(origem, dia, valor):
            return [origem, "Miritituba", datetime(2026, 12, dia), 49, 12, 2026, "R$/Ton", valor]

        base = linha("Sorriso", 4, 300)
        for par in ([base, linha("Sinop", 4, 295)], [linha("Sinop", 4, 295), base]):
            with self.assertRaises(ErroFonte):
                f.registros_xlsx(_xlsx([CAB, *par]), sha256="x", arquivo="a.xlsx", agora=AGORA)
        raw = _xlsx([CAB, linha("Sinop", 4, 280), base, linha("Sorriso", 2, 315)])
        self.assertEqual(len(f.registros_xlsx(raw, sha256="x", arquivo="a.xlsx", agora=AGORA)), 3)

    def test_falha_fechada(self):
        ruins = [["Sorriso", "Santos", datetime(2026, 12, 4), 48, 12, 2026, "R$/Ton", 540],  # semana ISO errada
                 ["Sorriso", "Santos", datetime(2026, 12, 4), 49, 12, 2026, "R$/Ton", 541],  # não múltiplo de 5
                 ["Sorriso", "Recife", datetime(2026, 12, 4), 49, 12, 2026, "R$/Ton", 540],  # rota desconhecida
                 ["Sorriso", "Santos", datetime(2027, 1, 8), 1, 1, 2027, "R$/Ton", 540]]  # data futura
        for l in ruins:
            with self.assertRaises(ErroFonte):
                f.registros_xlsx(_xlsx([CAB, l]), sha256="x", arquivo="a.xlsx", agora=AGORA)
        dup = [CAB] + [["Sorriso", "Santos", datetime(2026, 12, 4), 49, 12, 2026, "R$/Ton", 540]] * 2
        with self.assertRaises(ErroFonte):
            f.registros_xlsx(_xlsx(dup), sha256="x", arquivo="a.xlsx", agora=AGORA)


class TestHomologacao(unittest.TestCase):
    def test_confere_por_publicacao_e_detecta_divergencias(self):
        from scripts.homologar_frete_imea import comparar

        dt = datetime(2021, 1, 1)
        raw = _xlsx([CAB, ["Sinop", "Miritituba", dt, 53, 1, 2021, "R$/t", 260]])
        registros = f.registros_xlsx(raw, sha256="x", arquivo="teste.xlsx", agora=AGORA)
        linha = dict(origem="sinop", destino="itaituba", data=dt.date(), semana_iso=53, ano_iso=2020,
                     mes=1, ano=2021, natureza="ESTIMADO", tipo_registro="calculado_spread",
                     unidade="R$/t", valor_original=277, valor_arredondado=280, valor=260,
                     spread=-20, regra=f.REGRA_FRETE, fonte="imea")
        self.assertEqual(comparar(registros, [linha]), (1, []))
        semanal = dict(linha, fonte="fretes_informados", valor_original=None)
        self.assertEqual(comparar(registros, [semanal]), (1, []))
        self.assertTrue(comparar(registros, [dict(linha, valor_original=None)])[1])
        ruim = dict(linha, spread=-15, ano_iso=2021, valor_arredondado=275)
        total, erros = comparar(registros, [linha, ruim, dict(linha, origem="outra")])
        self.assertEqual(total, 3)
        for motivo in ("duplicado", "ano_iso", "spread", "valor_arredondado", "ausente na planilha"):
            self.assertIn(motivo, " ".join(erros))
        self.assertIn("ausente no core", comparar(registros, [])[1][0])

    def test_sapezal_usa_cotacao_de_campo_novo(self):
        from scripts.homologar_frete_imea import comparar

        dt = datetime(2021, 1, 1)
        raw = _xlsx([CAB, ["Sapezal", "Porto Velho", dt, 53, 1, 2021, "R$/t", 165]])
        registros = f.registros_xlsx(raw, sha256="x", arquivo="teste.xlsx", agora=AGORA)
        linha = dict(origem="sapezal", destino="porto_velho", data=dt.date(), semana_iso=53, ano_iso=2020,
                     mes=1, ano=2021, natureza="ESTIMADO", tipo_registro="referencia_outra_origem",
                     unidade="R$/t", valor_original=161, valor_arredondado=165, valor=165,
                     spread=None, regra=f.REGRA_FRETE, fonte="imea")
        self.assertEqual(comparar(registros, [linha]), (1, []))
        self.assertTrue(comparar(registros, [dict(linha, natureza="INFORMADO")])[1])
        self.assertIn("valor", comparar(registros, [dict(linha, valor_original=171, valor_arredondado=175,
                                                         valor=175)])[1][0])


if __name__ == "__main__":
    unittest.main()
