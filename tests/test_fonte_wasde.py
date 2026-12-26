"""WASDE como publicado (ESMIS): XML artificial no formato das edições, sem rede."""
import json
import unittest
from datetime import date, datetime, timezone

from nivon.fontes import wasde
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
BASE = "https://esmis.nal.usda.gov/sites/default/release-files/"


def _cel(attr, valor, n=1, embrulho=False):
    cel = f'<Cell cell_value{n}="{valor}" />'
    if embrulho:  # algumas tabelas embrulham a célula real em FormatFiller
        cel = f"<FormatFiller2>{cel}</FormatFiller2>"
    return f'<m1_attribute_group attribute{n}="{attr}">{cel}</m1_attribute_group>'


def _regiao(nome, celulas, n=1):
    return f'<m1_region_group region{n}="{nome}"><m1_attribute_group_Collection>{celulas}</m1_attribute_group_Collection></m1_region_group>'


def _xml(mes="November 2026", ns=False, brasil_prod_nov="186.00"):
    soja = (
        '<matrix1 region_header1="2025/26 Est."><m1_region_group_Collection>'
        + _regiao("World  2/", _cel("Production", "428.23") + _cel("Ending&#xD;&#xA;Stocks", "120.10"))
        + _regiao("Brazil", _cel("Production", "180.50", embrulho=True))
        + _regiao("Mexico", _cel("Production", "0.30"))
        + "</m1_region_group_Collection>"
        # cópia de layout sem região nem valor: fica fora
        + '<FormatFiller3><m1_attribute_group attribute1="Production"><Cell /></m1_attribute_group></FormatFiller3>'
        + "</matrix1>"
        + '<matrix2 region_header2="2026/27 Proj."><m1_region_group_Collection>'
        + '<m1_region_group region2="Brazil"><m1_month_group forecast_month2="Oct">'
        + _cel("Production", "185.00", 2) + '</m1_month_group><m1_month_group forecast_month2="Nov">'
        + _cel("Production", brasil_prod_nov, 2) + _cel("Imports", "3/", 2) + "</m1_month_group></m1_region_group>"
        + "</m1_region_group_Collection></matrix2>")
    algodao = ('<matrix3 region_header3="2024/25"><m1_region_group_Collection>'
               + _regiao("United States", _cel("Production", "14.41", 3) + _cel("Loss&#xD;&#xA;  /2  ", "-0.23", 3), 3)
               + "</m1_region_group_Collection></matrix3>")
    xmlns = ' xmlns="wasde"' if ns else ""
    return (f'<?xml version="1.0" encoding="utf-8"?><Report Name="wasde"{xmlns}>'
            f'<sr28><Report Name="sr28" Report_Month="{mes}" sub_report_title="World Soybean Supply and Use  1/" '
            f'sub_report_subtitle="(Million Metric Tons)">{soja}</Report></sr28>'
            f'<sr26><Report Name="sr26" Report_Month="{mes}" sub_report_title="World Cotton Supply and Use  1" '
            f'sub_report_subtitle="(Million 480-Pound Bales)">{algodao}</Report></sr26>'
            f'<sr15><Report Name="sr15" Report_Month="{mes}" sub_report_title="U.S. Soybeans and Products Supply and Use">'
            f'</Report></sr15></Report>').encode()


class LerXml(unittest.TestCase):
    def _regs(self, **kw):
        return {r["campos"]["entidade"]: r for r in wasde.ler_xml(_xml(**kw), date(2026, 11, 10), AGORA)}

    def test_regioes_mes_do_relatorio_e_natureza(self):
        regs = self._regs()
        self.assertEqual(regs["soja|brasil|production|2026/27"]["valor"], "186.00")  # Nov, nunca o Oct
        self.assertEqual(regs["soja|brasil|production|2026/27"]["natureza"], "PROJETADO")
        self.assertEqual(regs["soja|brasil|production|2025/26"]["valor"], "180.50")  # célula embrulhada
        self.assertEqual(regs["soja|mundo|ending_stocks|2025/26"]["natureza"], "ESTIMADO")
        self.assertEqual(regs["soja|mundo|production|2025/26"]["unidade"], "Million Metric Tons")
        self.assertEqual(regs["algodao|eua|loss|2024/25"]["valor"], "-0.23")
        self.assertEqual(regs["algodao|eua|production|2024/25"]["unidade"], "Million 480-Pound Bales")
        self.assertEqual(regs["algodao|eua|production|2024/25"]["campos"]["situacao"], "anterior")
        self.assertNotIn("soja|brasil|imports|2026/27", regs)  # "3/" é chamada de nota, não número
        self.assertFalse(any("mexico" in e for e in regs))
        r = regs["soja|brasil|production|2026/27"]
        self.assertEqual((r["referencia"], r["publicacao"]), ("2026-11-10", "2026-11-10"))
        self.assertEqual(r["identidade"], "wasde.mundial|soja|brasil|production|2026/27|2026-11-10")
        self.assertEqual(len(regs), 6)

    def test_namespace_das_edicoes_antigas(self):
        self.assertEqual(self._regs(ns=True).keys(), self._regs().keys())

    def test_xml_de_outro_mes_ou_sem_tabela_e_erro(self):
        with self.assertRaises(ErroFonte):
            wasde.ler_xml(_xml(mes="October 2026"), date(2026, 11, 10), AGORA)
        with self.assertRaises(ErroFonte):
            wasde.ler_xml(b'<Report Name="wasde"><sr08><Report Name="sr08" Report_Month="November 2026" '
                          b'sub_report_title="U.S. Wheat Supply and Use"/></sr08></Report>', date(2026, 11, 10), AGORA)
        with self.assertRaises(ErroFonte):
            wasde.ler_xml(b"<nao-fecha>", date(2026, 11, 10), AGORA)

    def test_dois_valores_para_o_mesmo_item_e_erro(self):
        dup = _xml().replace(b"</Report></sr28>", _xml().split(b"<sr28>")[1].split(b"</sr28>")[0]
                             .replace(b"428.23", b"999.99").split(b">", 1)[1] + b"</sr28>", 1)
        with self.assertRaises(ErroFonte):
            wasde.ler_xml(dup, date(2026, 11, 10), AGORA)


class Pedidos(unittest.TestCase):
    def _lista(self, *edicoes):
        return json.dumps({"results": [{"release_datetime": f"{d}T12:00:00+0000", "files": f} for d, f in edicoes]}).encode()

    def test_diaria_pega_so_a_edicao_mais_recente_e_prefere_v2(self):
        (p,) = wasde.pedidos(AGORA, {})
        self.assertEqual(p.url, wasde.ESMIS_LISTA.format(p=0))
        raw = self._lista(("2026-10-09", [BASE + "1/wasde1026.xml"]),
                          ("2026-11-10", [BASE + "2/wasde1126.pdf", BASE + "2/wasde1126.xml", BASE + "2/wasde1126v2.xml"]))
        (x,) = wasde.seguintes(p, raw, AGORA)
        self.assertEqual((x.url, x.contexto["divulgacao"]), (BASE + "2/wasde1126v2.xml", "2026-11-10"))

    def test_lista_vazia_so_e_aceita_no_historico(self):
        historico = wasde.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2012-01-01"})
        self.assertEqual(wasde.seguintes(historico[-1], self._lista(), AGORA), [])
        with self.assertRaises(ErroFonte):
            wasde.seguintes(wasde.pedidos(AGORA)[0], self._lista(), AGORA)

    def test_diaria_sem_xml_na_ultima_edicao_nao_recua_para_a_anterior(self):
        raw = self._lista(("2026-10-09", [BASE + "1/wasde1026.xml"]),
                          ("2026-11-10", [BASE + "2/wasde1126.pdf"]))
        with self.assertRaises(ErroFonte):
            wasde.seguintes(wasde.pedidos(AGORA)[0], raw, AGORA)

    def test_historico_filtra_o_periodo_e_ignora_edicao_sem_xml(self):
        ps = wasde.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2012-01-01", "NIVON_HISTORICO_ATE": "2012-12-31"})
        self.assertEqual(len(ps), wasde.PAGINAS_HISTORICO)
        raw = self._lista(("2013-01-11", [BASE + "a/w.xml"]), ("2012-12-11", [BASE + "b/w.xml"]),
                          ("2012-11-09", [BASE + "c/w.pdf"]), ("2011-12-09", [BASE + "d/w.xml"]))
        self.assertEqual([x.contexto["divulgacao"] for x in wasde.seguintes(ps[3], raw, AGORA)], ["2012-12-11"])
        with self.assertRaises(ErroFonte):
            wasde.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2009-01-01"})

    def test_link_fora_do_esmis_e_recusado(self):
        p = Pedido("l", wasde.ESMIS_LISTA.format(p=0), wasde.JSON, contexto={"tipo": "lista"})
        with self.assertRaises(ErroFonte):
            wasde.seguintes(p, self._lista(("2026-11-10", ["https://exemplo.invalid/wasde.xml"])), AGORA)
        with self.assertRaises(ErroFonte):
            wasde.seguintes(p, b"nao e json", AGORA)
        self.assertEqual(wasde.normalizar(p, b"{}", AGORA), [])


if __name__ == "__main__":
    unittest.main()
