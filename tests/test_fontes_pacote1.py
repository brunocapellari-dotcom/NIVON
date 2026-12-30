"""ENSO (NOAA ONI), CFTC COT (fundos) e seus relatórios; importação de fertilizantes no relatório.

Fixtures pequenos e artificiais (sem dado real versionado)."""
import json
import unittest
from datetime import date, datetime, timezone

from nivon.carga import edicao_boletim as e
from nivon.fontes import cftc_cot, enso_noaa
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

ONI = b"""SEAS  YR   TOTAL   ANOM
  NDJ 2025  26.30  -0.40
  DJF 2026  26.60  -0.20
  JFM 2026  27.10   0.10
  SON 2026  29.44   2.73
"""


def cot(cod="005602", d="2026-11-24", comprado="169684", vendido="41994", spread="143889", oi="1010173", **k):
    return {"cftc_contract_market_code": cod, "report_date_as_yyyy_mm_dd": f"{d}T00:00:00.000",
            "futonly_or_combined": "FutOnly", "open_interest_all": oi, "m_money_positions_long_all": comprado,
            "m_money_positions_short_all": vendido, "m_money_positions_spread": spread,
            "change_in_m_money_long_all": "-638", "change_in_m_money_short_all": "-14698",
            "contract_units": "(CONTRACTS OF 5,000 BUSHELS)", **k}


class Enso(unittest.TestCase):
    def test_referencia_no_mes_central_e_fase(self):
        regs = enso_noaa.ler_oni(ONI, AGORA)
        self.assertEqual([(r["referencia"], r["valor"]) for r in regs],
                         [("2025-12-01", "-0.40"), ("2026-01-01", "-0.20"), ("2026-02-01", "0.10"),
                          ("2026-10-01", "2.73")])
        ult = regs[-1]["campos"]
        self.assertEqual((ult["estacao"], ult["fase"], ult["tsm_total_c"]), ("SON 2026", "el_nino", "29.44"))
        self.assertEqual(enso_noaa.fase(enso_noaa.decimal("-0.5")), "la_nina")

    def test_historico_filtra_periodo(self):
        regs = enso_noaa.ler_oni(ONI, AGORA, desde=date(2026, 1, 1), ate=date(2026, 2, 28))
        self.assertEqual([r["referencia"] for r in regs], ["2026-01-01", "2026-02-01"])

    def test_arquivo_completo_desde_1950_valida_tudo_e_grava_so_a_partir_de_2010(self):
        # o arquivo da NOAA começa em DJF 1950; o piso do NIVON (2010) é filtro, não erro
        antigo = b"""SEAS  YR   TOTAL   ANOM
  DJF 1950  24.90  -1.10
  JFM 1950  25.20  -0.90
  NDJ 2009  27.80   1.20
"""
        corpo = antigo + ONI.split(b"\n", 1)[1]
        regs = enso_noaa.ler_oni(corpo, AGORA)
        self.assertEqual(regs[0]["referencia"], "2025-12-01")
        self.assertEqual(len(regs), 4)
        regs = enso_noaa.ler_oni(corpo, AGORA, desde=date(1950, 1, 1), ate=date(2026, 12, 31))
        self.assertEqual(regs[0]["referencia"], "2025-12-01")
        for ruim in (antigo.replace(b"-1.10", b"-9.10"),            # fora de faixa antes do piso
                     antigo.replace(b"JFM 1950", b"DJF 1950"),     # duplicada antes do piso
                     antigo.replace(b"NDJ 2009", b"NDJ 1949")):    # anterior ao início da série (1950)
            with self.assertRaises(ErroFonte):
                enso_noaa.ler_oni(ruim + ONI.split(b"\n", 1)[1], AGORA)
        with self.assertRaises(ErroFonte):                         # só estações antes do piso
            enso_noaa.ler_oni(antigo, AGORA)

    def test_formato_inesperado_recusa(self):
        for corpo in (b"SEAS YR ANOM\nDJF 2026 -0.2\n",                 # cabeçalho mudou
                      ONI + b"  XYZ 2026  27.00   0.10\n",              # estação desconhecida
                      ONI.replace(b"2.73", b"9.73"),                    # anomalia implausível
                      ONI + b"  DJF 2027  27.00   0.10\n",              # estação futura
                      ONI.replace(b"JFM 2026", b"DJF 2026")):           # duplicada
            with self.assertRaises(ErroFonte):
                enso_noaa.ler_oni(corpo, AGORA)

    def test_pedido_unico_no_host_permitido(self):
        (p,) = enso_noaa.pedidos(AGORA, {})
        self.assertTrue(p.url.startswith("https://www.cpc.ncep.noaa.gov/"))


class Cftc(unittest.TestCase):
    def test_comprado_vendido_e_liquido_inferido(self):
        regs = cftc_cot.normalizar(None, json.dumps([cot()]).encode(), AGORA)
        self.assertEqual([(r["campos"]["serie"], r["valor"], r["natureza"]) for r in regs],
                         [("cftc.fundos_comprado", "169684", "OBSERVADO"),
                          ("cftc.fundos_vendido", "41994", "OBSERVADO"),
                          ("cftc.fundos_liquido", "127690", "INFERIDO")])
        c = regs[0]["campos"]
        self.assertEqual((c["entidade"], regs[0]["referencia"], c["open_interest"], c["publicacao_prevista"]),
                         ("soja", "2026-11-24", 1010173, "2026-11-27"))

    def test_dado_incoerente_recusa(self):
        for linha in (cot(cod="999999"),                                  # mercado não pedido
                      cot(futonly_or_combined="Combined"),                 # outro relatório
                      cot(d="2026-11-27"),                                 # sexta: não é data de posição
                      cot(d="2026-12-08"),                                 # futura
                      cot(comprado="12a"),                                 # número inválido
                      cot(comprado="1500000", vendido="900000")):          # acima do open interest
            with self.assertRaises(ErroFonte):
                cftc_cot.ler_cot([linha], AGORA)
        with self.assertRaises(ErroFonte):
            cftc_cot.ler_cot([cot(), cot()], AGORA)                        # duplicada

    def test_pedido_filtra_mercados_e_janela(self):
        (p,) = cftc_cot.pedidos(AGORA, {})
        self.assertTrue(p.url.startswith("https://publicreporting.cftc.gov/resource/72hh-3qpy.json?"))
        self.assertIn("005602", p.url)
        hist = cftc_cot.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2024-01-01", "NIVON_HISTORICO_ATE": "2025-12-31"})
        self.assertEqual([p.chave for p in hist], ["cot_2024", "cot_2025"])


def o(serie, d, valor, entidade=None, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor,
            "natureza": "OBSERVADO", "campos": campos}


class Relatorios(unittest.TestCase):
    D = date(2026, 12, 7)

    def montar(self, obs, modulo):
        from nivon.terminal import boletim
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima", "enso", "cftc", "secex", "conab", "abiove", "ibge_sidra"}, modo="interno",
                               modulos=[modulo])
        return e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)

    def test_enso_vira_linha_de_contexto_no_clima_e_nao_cidade(self):
        obs = [o("clima.chuva_7d", self.D, "46", "sorriso", nome="Sorriso"),
               o("enso.oni", date(2026, 10, 1), "2.73", "nino34")]
        html = self.montar(obs, "clima")
        self.assertIn("ENSO (NOAA): El Niño muito forte</b>, anomalia ONI +2,73 °C no trimestre SON 2026", html)
        self.assertNotIn("<td>Nino34</td>", html)
        self.assertIn("<td class='nm'>Sorriso</td>", html)
        self.assertIn("<div class='enso'>", html)  # caixa própria: não some no PDF (notas saem da distribuição)

    def test_fundos_nao_e_mais_relatorio(self):
        from nivon.nucleo import config
        self.assertNotIn("fundos", config.carregar()["boletim"]["modulos"])
        self.assertNotIn("fundos", e._MODULOS)

    def test_especial_area_produtividade_contra_safra_anterior(self):
        ref = date(2026, 11, 1)
        obs = [o("conab.area", ref, "48000.0", "soja|brasil|2026/27", safra_anterior_valor="47000.0"),
               o("conab.produtividade", ref, "3600", "soja|brasil|2026/27", safra_anterior_valor="3500"),
               o("conab.levantamento", ref, "172800.0", "soja|brasil|2026/27", safra_anterior_valor="164500.0"),
               o("conab.produtividade", ref, "3700", "soja|mt|2026/27", safra_anterior_valor="3700")]
        html = self.montar(obs, "especial_mensal")
        # pacote visual 16/12: Brasil e MT lado a lado, variação contra a safra anterior embaixo do valor
        self.assertIn("Conab — safra 2026/27, Brasil e Mato Grosso", html)
        self.assertIn("48.000,0<br><span class='up vc'>+2,1%</span>", html)
        self.assertIn("3.600<br><span class='up vc'>+2,9%</span>", html)
        self.assertIn("<td class='c gs'>—</td><td class='c'>3.700<br><span class='nt vc'>0,0%</span>", html)

    def test_especial_esmagamento_abiove_sem_misturar_medidas(self):
        obs = []
        for m in range(1, 13):
            obs.append(o("abiove.balanco_mensal", date(2025, m, 1), "4000000", "soja|processamento|ajustado"))
        for m in range(1, 10):
            obs.append(o("abiove.balanco_mensal", date(2026, m, 1), "4500000", "soja|processamento|reportado"))
        html = self.montar(obs, "especial_mensal")
        self.assertIn("ABIOVE — esmagamento de soja, Brasil (set/26)", html)
        self.assertIn("<tr><td>Soja processada (esmagamento)</td><td class='v'>4.500</td><td class='v'>4.000</td>"
                      "<td class='v'>40.500</td><td class='v'>36.000</td></tr>", html)
        self.assertIn("não calcula variação entre elas", html)

    def test_especial_armazenagem_contra_producao(self):
        obs = [o("ibge.capacidade_armazenagem_t", date(2026, 6, 30), "62000000", "MT|total"),
               o("ibge.capacidade_armazenagem_t", date(2026, 6, 30), "1000", "5107925|total"),
               o("conab.levantamento", date(2026, 11, 1), "50000.0", "soja|mt|2026/27"),
               o("conab.levantamento", date(2026, 11, 1), "52000.0", "milho|mt|2026/27")]
        html = self.montar(obs, "especial_mensal")
        # barras: capacidade 62.000 x produção 102.000 mil t e a razão capacidade/produção (sem coluna de "déficit")
        self.assertIn("Armazenagem × produção de soja e milho — safra 2026/27", html)
        self.assertIn("<div class='bv'>62.000</div>", html)   # mil t (unidade padronizada do Especial)
        self.assertIn("<div class='bv'>102.000</div>", html)
        self.assertIn("<b class='gr'>61%</b>", html)
        self.assertIn("A capacidade estática equivale a 61% da produção estimada de soja e milho em Mato Grosso.",
                      html)
        self.assertNotIn("class='dn'>40,0", html)
        self.assertNotIn("5107925", html)

    def test_fertilizantes_volume_e_preco_cif(self):
        set26, out26 = date(2026, 9, 1), date(2026, 10, 1)
        obs = [o("secex.importacao_fert_t", set26, "800000", "ureia"),
               o("secex.importacao_fert_t", out26, "900000", "ureia"),
               o("secex.importacao_fert_cif_usd_t", set26, "450.00", "ureia"),
               o("secex.importacao_fert_cif_usd_t", out26, "468.00", "ureia")]
        html = self.montar(obs, "exportacao")
        # pacote visual 16/12: volume e preço CIF no mesmo quadro; base em cima, variação embaixo
        self.assertIn("Fertilizantes — volume e preço no mesmo quadro", html)
        self.assertIn("<tr><td class='nm'>Ureia<br><span class='ref'>vol. (mil t)</span></td><td class='c pr'>900</td>",
                      html)
        self.assertIn("<tr class='pc'><td class='nm'>preço CIF (US$/t)</td><td class='c pr'>468</td><td class='c'>—</td>"
                      "<td class='c'>—</td><td class='c'>450<br><span class='up vc'>+4,0%</span></td>", html)
        self.assertIn("preço médio calculado, não cotação", html)

    def test_fertilizante_so_com_preco_cif_sem_volume_mostra_traco(self):
        obs = [o("secex.importacao_fert_cif_usd_t", date(2026, 10, 1), "450.00", "ureia")]
        html = self.montar(obs, "exportacao")   # antes: TypeError em _d(None) / 1000
        self.assertIn("Fertilizantes — preço CIF", html)
        self.assertIn("<span class='ref'>vol. (mil t)</span></td><td class='c pr'>—</td>", html)
        self.assertIn("<td class='nm'>preço CIF (US$/t)</td><td class='c pr'>450</td>", html)

if __name__ == "__main__":
    unittest.main()
