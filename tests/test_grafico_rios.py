"""Gráfico anual do relatório de Rios: estatística só com anos anteriores, rótulos das cotas de
referência, consulta do histórico e anexo ao relatório. Séries artificiais (senoide), nunca dado real."""
import math
import re
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from nivon.carga import edicao_boletim as eb
from nivon.carga import grafico_rios as gr

HOJE = date(2026, 7, 15)
EST = "16030000"


def serie(anos, ate=HOJE, base=700):
    """Nível artificial: senoide anual + deslocamento por ano."""
    out, d = {}, date(anos[0], 1, 1)
    while d <= ate:
        if d.year in anos:
            out[d] = Decimal(round(base + 400 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365) + (d.year - 2020) * 10))
        d += timedelta(days=1)
    return out


class Estatisticas(unittest.TestCase):
    def test_so_anos_anteriores_completos(self):
        s = serie(range(2021, 2027))
        del_ = [d for d in s if d.year == 2022 and d.month > 3]  # 2022 incompleto: fora
        for d in del_:
            del s[d]
        est = gr.estatisticas(s, 2026)
        self.assertEqual(est["anos"], (2021, 2025, 4))
        self.assertEqual(len(est["p10"]), 365)
        for dia in (0, 100, 200, 364):
            self.assertLessEqual(est["minimo"][dia], est["p10"][dia])
            self.assertLessEqual(est["p10"][dia], est["media"][dia])
            self.assertLessEqual(est["media"][dia], est["p90"][dia])
            self.assertLessEqual(est["p90"][dia], est["maximo"][dia])
        # o ano atual (2026, +60 cm) nunca entra na própria referência
        self.assertLess(max(est["maximo"]), 700 + 400 + 60)

    def test_poucos_anos_sem_faixa(self):
        self.assertIsNone(gr.estatisticas(serie(range(2024, 2027)), 2026))  # só 2 anos anteriores
        html = gr.svg(serie(range(2024, 2027)), HOJE, {})
        self.assertIn("menos de 3 anos completos", html)
        self.assertNotIn("Faixa 10%–90%", html)

    def test_29_de_fevereiro_alinha_com_28(self):
        self.assertEqual(gr._dia_ano(date(2024, 2, 29)), gr._dia_ano(date(2024, 2, 28)))
        self.assertEqual(gr._dia_ano(date(2024, 12, 31)), 364)


class Svg(unittest.TestCase):
    def test_linhas_faixa_referencias_e_legenda(self):
        html = gr.svg(serie(range(2020, 2027)), HOJE, {"cota_95": Decimal(377), "cota_inundacao": 1400,
                                                       "cota_inundacao_severa": 1405, "cota_5": None})
        self.assertTrue(html.startswith("<svg"))
        for t in ("Cota 95%: 377", "Inundação: 1.400", "Inundação severa: 1.405", "2026", "2025", "2024",
                  "estatística 2020–2025 (6 anos de telemetria)", "Média", "Mínima e máxima"):
            self.assertIn(t, html)
        self.assertNotIn("Cota 5%", html)  # referência ausente não aparece
        # rótulos de cotas próximas (1400 e 1405) não se sobrepõem: >= 11 px entre as linhas de texto
        ys = sorted(float(re.search(rf"<text x='[\d.]+' y='([\d.]+)'[^>]*>{r}<", html).group(1))
                    for r in ("Inundação: 1.400", "Inundação severa: 1.405"))
        self.assertGreaterEqual(ys[1] - ys[0], 11)
        self.assertNotIn("class='ax'", html)  # estilo em atributo (WeasyPrint ignora classe dentro do SVG)

    def test_buraco_na_serie_nao_e_ligado(self):
        s = serie(range(2026, 2027))
        for d in [d for d in s if date(2026, 3, 1) <= d <= date(2026, 3, 31)]:
            del s[d]
        path = gr.svg(s, HOJE).split("stroke='#1f7a45'")[0].rsplit("<path d='", 1)[1]
        self.assertEqual(path.count("M"), 2)  # dois trechos: jan–fev e abr–jul

    def test_eixo_fracionario_cobre_minimo_e_maximo(self):
        # preço em R$/L (passo de centavos): a grade precisa ir do mínimo ao máximo dos dados
        s, d = {}, date(2024, 1, 1)
        while d <= HOJE:
            s[d] = Decimal(str(round(6.6 + 0.88 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365), 2)))
            d += timedelta(days=1)
        html = gr.svg(s, HOJE, passos=(0.05, 0.1, 0.2, 0.25, 0.5, 1.0), casas=2, origem="pesquisa ANP")
        eixo = [float(t.replace(",", ".")) for t in re.findall(r"text-anchor='end'[^>]*>([\d.,]+)<", html)]
        self.assertLessEqual(min(eixo), float(min(s.values())))
        self.assertGreaterEqual(max(eixo), float(max(s.values())))
        # nenhum ponto desenhado fora da área da grade
        ys = [float(y) for y in re.findall(r"[ML]\s*[\d.]+[ ,]([\d.-]+)", html)]
        grade = [float(y) for y in re.findall(r"<line x1='[\d.]+' x2='[\d.]+' y1='([\d.]+)'", html)]
        self.assertGreaterEqual(min(ys), min(grade) - 0.5)
        self.assertLessEqual(max(ys), max(grade) + 0.5)

    def test_sem_leitura_no_ano_nao_desenha(self):
        self.assertEqual(gr.svg(serie(range(2023, 2026), ate=date(2025, 12, 31)), HOJE), "")


class _Cliente:
    def __init__(self, linhas):
        self.linhas, self.sql = linhas, None

    def query(self, sql, job_config=None):
        self.sql, self.cfg = sql, job_config
        return types.SimpleNamespace(result=lambda: self.linhas)


_SDK = types.SimpleNamespace(ScalarQueryParameter=lambda *a: a, ArrayQueryParameter=lambda *a: a,
                             QueryJobConfig=lambda **k: types.SimpleNamespace(**k))


def _linha(serie_, dia, valor, **refs):
    r = {"serie": serie_, "data_referencia": dia, "valor": valor}
    r.update({k: refs.get(k) for k in ("cota_95", "cota_5", "cota_inundacao", "cota_inundacao_severa")})
    return r


class Consulta(unittest.TestCase):
    def test_serie_e_referencias_do_boletim_mais_recente(self):
        c = _Cliente([_linha(f"ana.cota_{EST}", date(2025, 1, 2), "800"),
                      _linha(f"ana.cota_{EST}", date(2026, 7, 14), "1336"),
                      _linha(f"ana.limite_{EST}", date(2026, 7, 10), "380", cota_95="380"),
                      _linha(f"ana.limite_{EST}", date(2026, 7, 14), "377", cota_95="377", cota_inundacao="1400"),
                      _linha(f"ana.limite_{EST}", date(2026, 7, 15), "377"),  # boletim sem as cotas: ignora
                      _linha("ana.cota_99999999", date(2026, 7, 14), "1")])
        out = eb.consultar_curvas_rios("p", "ds", HOJE, [EST], cliente=c, sdk=_SDK)
        self.assertEqual(out[EST]["serie"], {date(2025, 1, 2): Decimal(800), date(2026, 7, 14): Decimal(1336)})
        self.assertEqual(out[EST]["referencias"], {"cota_95": Decimal(377), "cota_inundacao": Decimal(1400)})
        self.assertNotIn("99999999", out)
        self.assertIn("QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1", c.sql)
        self.assertEqual(c.cfg.maximum_bytes_billed, eb.LIMITE_BYTES)
        self.assertEqual(eb.consultar_curvas_rios("p", "ds", HOJE, [], cliente=c, sdk=_SDK), {})


class Relatorio(unittest.TestCase):
    def _item(self):
        return {"item": f"ana.cota_{EST}", "modulo": "hidrologia", "rotulo": "Cota Itacoatiara", "fonte": "ana",
                "data_edicao": HOJE, "data_referencia": HOJE, "valor": Decimal(1336), "detalhe": {"rio": "Amazonas"},
                "historico": [(HOJE, Decimal(1336))], "limites": [], "contingencia": False}

    def test_grafico_anexado_e_renderizado_em_largura_total(self):
        i = self._item()
        eb.anexar_curvas([i], lambda ests: {EST: {"serie": serie(range(2020, 2027)), "referencias": {"cota_95": 377}}})
        html = eb.render_html([i], HOJE, repeticao=False, gerado_em=datetime(2026, 7, 15, 10, tzinfo=timezone.utc))
        self.assertIn("<svg class='graf'", html)
        self.assertIn("<div class='grade um'>", html)
        self.assertIn("Cota 95%: 377 cm", html)

    def test_falha_na_consulta_sai_sem_grafico(self):
        i = self._item()

        def quebra(_):
            raise RuntimeError("bq fora")
        eb.anexar_curvas([i], quebra)
        self.assertNotIn("curva", i)
        html = eb.render_html([i], HOJE, repeticao=False, gerado_em=datetime(2026, 7, 15, 10, tzinfo=timezone.utc))
        self.assertNotIn("<svg class='graf'", html)
        self.assertIn("<td class='c'>1.336</td>", html)

    def test_nome_do_relatorio(self):
        [(slug, nome, _)] = eb.relatorios([self._item()])
        self.assertEqual(nome, "Nível dos Rios")

    def test_sem_estacao_de_rio_nao_consulta(self):
        chamado = []
        eb.anexar_curvas([{"item": "cbot.soja_c1"}], lambda e: chamado.append(e))
        self.assertEqual(chamado, [])


if __name__ == "__main__":
    unittest.main()
