"""Previsão de colheita (método misto) e fenologia Conab — dados 100% sintéticos."""
from __future__ import annotations

import io
import unittest
from collections import defaultdict
from unittest.mock import Mock
from xml.etree import ElementTree
from datetime import date, datetime, timedelta, timezone

from nivon.carga import edicao_boletim as eb
from nivon.carga import previsao_colheita as pc
from nivon.fontes import conab
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)


def _curva(ini: date, semanas: int, passo: float) -> list[tuple[date, float]]:
    return [(ini + timedelta(days=7 * k), min(100.0, k * passo)) for k in range(semanas + 1)]


def _linhas(uf="mato_grosso", ciclo=110, anos=range(2021, 2026), atual=True, desloc=None):
    """Plantio de 15/set a ~10/nov (10 semanas a 10%/sem) e colheita `ciclo` dias depois, por safra."""
    out = []
    for a in anos:
        d = (desloc or {}).get(a, 0)
        sem = _curva(date(a, 9, 15) + timedelta(days=d), 10, 10)
        col = [(x + timedelta(days=ciclo), v) for x, v in sem]
        out += [(f"soja|semeadura|{uf}", x, v, None) for x, v in sem]
        out += [(f"soja|colheita|{uf}", x, v, None) for x, v in col]
    if atual:
        out += [(f"soja|semeadura|{uf}", x, v, None) for x, v in _curva(date(2026, 9, 15), 5, 10)]
    return out


class TestRelatorioPrevisao(unittest.TestCase):
    def setUp(self):
        self.d = date(2026, 10, 20)
        self.r = pc.prever(pc.Historico(_linhas()), "soja", "mato_grosso", self.d)

    def test_data_acima_da_linha_de_referencia(self):
        svg = ElementTree.fromstring(eb.grafico_previsao(self.r, "soja", self.d))
        linha = svg.find("{*}line[@stroke-dasharray='2 2']")
        data = next(t for t in svg.findall("{*}text") if t.text == "20/10")
        self.assertEqual(data.get("x"), linha.get("x1"))
        self.assertLess(float(data.get("y")), float(linha.get("y1")))

    def test_legenda_exclui_series_vazias_isoladas_ou_fora_do_eixo(self):
        r = dict(self.r, plantio_previsto=[], colhido=[(self.d, 2)],
                 colheita_anterior=_curva(date(2023, 1, 1), 3, 10))
        svg = ElementTree.fromstring(eb.grafico_previsao(r, "soja", self.d))
        self.assertEqual(len(svg.findall("{*}polyline")), 2)
        self.assertEqual([t.text for t in svg.findall("{*}g/{*}text")], ["Plantio", "Colheita prevista"])

    def test_cabecalhos_da_previsao(self):
        h = eb._bloco_previsao("soja", [("Mato Grosso", self.r)], [], eb.html.escape)
        self.assertIn("<tr class='c2'><td>Local</td>", h)
        self.assertIn(">Erro médio no marco de 50%</td>", h)

    def test_quadrados_das_fases(self):
        h = eb._barra_fenologia({"emergencia": 20, "desenvolvimento_vegetativo": 80})
        self.assertNotEqual(eb._COR_ESTADIO["emergencia"], "#DCEBDF")
        for chave, nome in (("emergencia", "Emergência"), ("desenvolvimento_vegetativo", "Desenvolvimento vegetativo")):
            self.assertIn(f"<i class='chip' style='background:{eb._COR_ESTADIO[chave]}'></i>{nome}", h)

    def test_comentario_soma_fases_e_identifica_local(self):
        fen = [{"entidade": "soja|" + fase, "valor": v, "data_referencia": self.d}
               for fase, v in (("floracao", 60), ("enchimento_de_graos", 25), ("maturacao", 15))]
        h = eb._bloco_previsao("soja", [("Mato Grosso", self.r)], fen, eb.html.escape)
        self.assertIn("40,0% já em enchimento de grãos ou maturação", h)
        h = eb._bloco_previsao("algodao", [("Mato Grosso", dict(self.r, plantado=1))], [], eb.html.escape)
        self.assertIn("Em Mato Grosso, o plantio de algodão está em 1,0% da área.", h)

    def test_consulta_preserva_campos_da_fenologia(self):
        cliente = Mock()
        campos = {"area_semeada": "81.5", "semana_inicio": "2026-10-14"}
        cliente.query.return_value.result.return_value = [defaultdict(lambda: None, campos)]
        obs = eb.consultar_observacoes("p", "d", self.d, ["conab.fenologia"], cliente=cliente, sdk=Mock())
        for campo in campos:
            self.assertIn(f"JSON_VALUE(campos, '$.{campo}') AS {campo}", cliente.query.call_args.args[0])
        self.assertEqual(obs[0]["campos"], campos)

    def test_historico_corta_coleta_antes_de_escolher_revisao(self):
        cliente = Mock()
        cliente.query.return_value.result.return_value = []
        eb.consultar_historico_progresso("p", "d", self.d, ["soja|semeadura|goias"], cliente=cliente, sdk=Mock())
        filtro, revisao = cliente.query.call_args.args[0].split("QUALIFY")
        self.assertIn("STARTS_WITH(identidade, 'conab.progresso_safra|')", filtro)
        self.assertIn("DATE(data_coleta, 'America/Sao_Paulo') <= @d", filtro)
        self.assertIn("PARTITION BY identidade ORDER BY data_coleta DESC", revisao)


class TestPrevisao(unittest.TestCase):
    def test_ciclo_constante_preve_data_exata_e_erro_zero(self):
        h = pc.Historico(_linhas())
        r = pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20))
        self.assertIsNotNone(r)
        self.assertEqual(r["safra"], "2026/27")
        self.assertEqual(r["plantado"], 50.0)
        # plantio 50% em 20/10 + 110 dias = 07/02
        self.assertEqual(r["marcos"][50], date(2026, 10, 20) + timedelta(days=110))
        self.assertEqual(r["ciclo_50"], 110)
        self.assertEqual(r["erro_dias"][50], 0.0)
        datas = [d for d, _ in r["colheita_prevista"]]
        vals = [v for _, v in r["colheita_prevista"]]
        self.assertEqual(datas, sorted(datas))
        self.assertEqual(vals, sorted(vals))  # monotônica
        self.assertEqual(r["colheita_prevista"][0][1], 0.0)  # âncora 0%
        self.assertTrue(all(d > date(2026, 10, 20) for d, _ in r["plantio_previsto"]))

    def test_menos_de_tres_safras_ou_sem_plantio_nao_preve(self):
        h = pc.Historico(_linhas(anos=range(2024, 2026)))
        self.assertIsNone(pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20)))
        h = pc.Historico(_linhas(atual=False))
        self.assertIsNone(pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20)))
        self.assertIsNone(pc.prever(h, "cafe", "mato_grosso", date(2026, 10, 20)))

    def test_descarta_100_da_safra_anterior_no_inicio(self):
        linhas = _linhas() + [("soja|semeadura|mato_grosso", date(2026, 9, 1), 100.0, None),
                              ("soja|semeadura|mato_grosso", date(2026, 9, 8), 100.0, None)]
        c = pc.Historico(linhas).curva("soja", "semeadura", "mato_grosso", 2026)
        self.assertLess(c[0][1], 99)
        self.assertEqual([v for _, v in c], sorted(v for _, v in c))

    def test_coluna_ano_anterior_preenche_buraco_sem_sobrepor_observado(self):
        # safra 2025 sem observação; a coluna "mesma semana do ano anterior" de 2026 a reconstrói
        linhas = [(e, d, v, None) for e, d, v, _ in _linhas(anos=range(2021, 2025), atual=False)]
        for d, v in _curva(date(2025, 9, 15), 10, 10):
            linhas.append(("soja|semeadura|mato_grosso", d + timedelta(days=364), None, v))
        linhas.append(("soja|semeadura|mato_grosso", date(2025, 9, 22), 13.0, None))  # observado vence
        h = pc.Historico(linhas)
        c = dict(h.curva("soja", "semeadura", "mato_grosso", 2025))
        self.assertEqual(c[date(2025, 9, 29)], 20.0)
        self.assertEqual(c[date(2025, 9, 22)], 13.0)
        self.assertNotIn(date(2025, 9, 23), c)  # 'ant' a ±3 dias do observado fica de fora

    def test_algodao_colheita_ignora_coluna_ano_anterior(self):
        h = pc.Historico([("algodao|colheita|mato_grosso", date(2027, 7, 1), None, 40.0)])
        self.assertEqual(h.curva("algodao", "colheita", "mato_grosso", 2025), [])

    def test_backtest_sem_treino_anterior_nao_publica_erro(self):
        anos = list(range(2021, 2024))
        h = pc.Historico(_linhas(anos=anos))
        erros = pc.backtest(h, "soja", "mato_grosso", AGORA.date(), anos)
        self.assertEqual(erros, {10: None, 50: None, 90: None})

    def test_backtest_nao_reconstroi_plantio_com_planilha_futura(self):
        linhas = _linhas(anos=range(2021, 2025), atual=False)
        linhas = [l for l in linhas if not ("semeadura" in l[0] and l[1].year == 2024)]
        linhas.append(("soja|semeadura|mato_grosso", date(2025, 10, 19), None, 50))
        h = pc.Historico(linhas)
        erros = pc.backtest(h, "soja", "mato_grosso", AGORA.date(), list(range(2021, 2025)))
        self.assertIsNone(erros[50])

    def test_previsao_sem_erro_estimavel_nao_gera_parenteses_vazios(self):
        h = pc.Historico(_linhas(anos=range(2023, 2026)))
        r = pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20))
        self.assertIsNone(r["erro_dias"][50])
        texto = eb._bloco_previsao("soja", [("Brasil", r)], [], eb.html.escape)
        self.assertNotIn("(; em", texto)
        self.assertNotIn("±", texto)

    def test_backtest_capta_atraso_do_plantio(self):
        # safras com plantio deslocado: o ciclo é o mesmo; com metade plantada a previsão já segue o plantio
        # (o calendário médio ainda pesa a outra metade, então o erro fica pequeno, não zero)
        h = pc.Historico(_linhas(desloc={2022: 14, 2024: -7}))
        r = pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20))
        self.assertLess(r["erro_dias"][50], 5.0)
        self.assertGreater(r["erro_dias"][50], 0.0)


class TestAnexarPrevisao(unittest.TestCase):
    def _itens(self):
        return [{"item": "conab.progresso_safra", "entidade": "soja|semeadura|amostra_nacional",
                 "data_referencia": date(2026, 10, 20), "valor": 50}]

    def test_anexa_uf_com_historico_e_pula_as_demais(self):
        itens = self._itens()
        eb.anexar_previsao(itens, lambda ents: _linhas())
        nomes = [n for n, _ in itens[0]["previsao"]]
        self.assertEqual(nomes, ["Mato Grosso"])

    def test_falha_na_consulta_nao_derruba(self):
        itens = self._itens()

        def falha(ents):
            raise RuntimeError("bq fora")
        eb.anexar_previsao(itens, falha)
        self.assertNotIn("previsao", itens[0])

    def test_render_uma_pagina_por_produto_com_previsao_e_fenologia(self):
        h = pc.Historico(_linhas())
        r = pc.prever(h, "soja", "mato_grosso", date(2026, 10, 20))
        lista = []
        for cult in ("soja", "algodao"):
            for k, uf in enumerate(("mato_grosso", "goias")):
                lista.append({"item": "conab.progresso_safra", "entidade": f"{cult}|semeadura|{uf}", "valor": 50,
                              "data_referencia": date(2026, 10, 20), "detalhe": {"safra": "2026/27"}})
            br = {"item": "conab.progresso_safra", "entidade": f"{cult}|semeadura|amostra_nacional", "valor": 50,
                  "data_referencia": date(2026, 10, 20),
                  "detalhe": {"safra": "2026/27", "abrangencia": "2 estados"}}
            if cult == "soja":
                br["previsao"] = [("Mato Grosso", r)]
            lista.append(br)
        for est, v in (("emergencia", 40), ("desenvolvimento_vegetativo", 60)):
            lista.append({"item": "conab.fenologia", "entidade": f"soja|{est}", "valor": v,
                          "data_referencia": date(2026, 10, 18),
                          "detalhe": {"semana_inicio": "2026-10-12", "area_semeada": "50"}})
        for est, v in (("colheita", 60), ("maturacao", 30)):  # safra passada: nunca entra na barra
            lista.append({"item": "conab.fenologia", "entidade": f"soja|{est}", "valor": v,
                          "data_referencia": date(2026, 4, 10), "detalhe": {}})
        out = eb._tabela_conab(lista, eb.html.escape)
        self.assertNotIn("Colheita 60", out)
        self.assertIn("Soja — previsão de colheita", out)
        self.assertIn("Fase das lavouras — Brasil", out)
        self.assertIn("Emergência 40,0%", out)
        self.assertIn("± 0 dias", out)
        self.assertIn("projeção (projetado, não é dado da Conab)", out)
        self.assertIn("Estados em cinza claro", out)
        self.assertNotIn("Comparação nacional", out)
        self.assertEqual(out.count("class='produto quebra'"), 1)  # algodão começa página nova
        self.assertNotIn("Algodão — previsão de colheita", out)  # sem previsão, sem bloco


def _xlsx(linhas: list[list]) -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for l in linhas:
        ws.append(l)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


FEN = [["Fenologia das Lavouras"], [],
       ["Soja - Safra 2026/27", "Emergência", 0.25],
       ["(Média nacional fictícia)", "Desenvolvimento vegetativo", 0.5],
       ["Semana de 28 de novembro a 4 de dezembro de 2026.", "Floração", 0.25],
       ["Percentual da área semeada nacional: 80,5%", "Colheita", 0], [],
       ["Arroz - Safra 2026/27", "Emergência", 0.5],
       ["Semana de 28 de novembro a 4 de dezembro de 2026.", "Desenvolvimento vegetativo", 0.3]]


class TestFenologia(unittest.TestCase):
    def test_log_por_descarte_e_datas_da_virada(self):
        linhas = [["Soja - Safra 2025/26", "Emergência", 1],
                  ["Semana de 29 de dezembro a 4 de janeiro de 2026."]]
        with self.assertLogs(conab.__name__, level="WARNING") as log:
            regs = conab.ler_fenologia(FEN[-2:] + [["Milho - Safra 2025/26"]] + linhas, AGORA)
        self.assertEqual(len(log.output), 2)
        self.assertIn("soma", log.output[0])
        self.assertIn("semana", log.output[1])
        self.assertEqual(len(regs), 1)
        self.assertEqual(regs[0]["campos"]["semana_inicio"], "2025-12-29")
        self.assertEqual(regs[0]["referencia"], "2026-01-04")

    def test_le_semana_entre_meses_e_descarta_bloco_que_nao_soma_100(self):
        r = conab.normalizar(Pedido("fenologia", "https://x/f.xlsx", "x", contexto={"tipo": "fenologia"}),
                             _xlsx(FEN), AGORA)
        ents = {x["campos"]["entidade"]: x for x in r}
        self.assertEqual(set(ents), {"soja|emergencia", "soja|desenvolvimento_vegetativo", "soja|floracao",
                                     "soja|colheita"})  # arroz soma 80%: fora
        x = ents["soja|desenvolvimento_vegetativo"]
        self.assertEqual(x["valor"], "50.00")
        self.assertEqual(x["referencia"], "2026-12-04")
        self.assertEqual(x["campos"]["semana_inicio"], "2026-11-28")
        self.assertEqual(x["campos"]["area_semeada"], "80.5")

    def test_limites_por_estadio(self):
        for a, b in [(-0.1, 1.1), (1.005, 0)]:
            with self.subTest(a=a), self.assertRaises(ErroFonte):
                conab.ler_fenologia([["Soja - Safra 2026/27", "Emergência", a],
                                     [FEN[4][0], "Floração", b]], AGORA)

    def test_semana_invalida_preserva_virada_de_ano_valida(self):
        valido = [["Soja - Safra 2025/26", "Emergência", 1],
                  ["Semana de 28 de dezembro a 3 de janeiro de 2026."]]
        for semana in ("12 a 6 de dezembro", "31 de novembro a 4 de dezembro"):
            with self.subTest(semana=semana):
                ruim = [["Arroz - Safra 2026/27", "Emergência", 1], [f"Semana de {semana} de 2026."]]
                regs = conab.ler_fenologia(ruim + valido, AGORA)
                self.assertEqual([r["campos"]["semana_inicio"] for r in regs], ["2025-12-28"])

    def test_estadio_desconhecido_ou_semana_futura_falha(self):
        ruim = [l[:] for l in FEN[:6]]
        ruim[3][1] = "Estádio inventado"
        with self.assertRaises(ErroFonte):
            conab.ler_fenologia(ruim, AGORA)
        futuro = [l[:] for l in FEN[:6]]
        futuro[4][0] = "Semana de 20 a 26 de dezembro de 2026."
        with self.assertRaises(ErroFonte):
            conab.ler_fenologia(futuro, AGORA)

    def test_pagina_da_semana_pede_fenologia_e_ausencia_nao_falha(self):
        base = conab.SAFRAS + "progresso-de-safra/acompanhamento-das-lavouras-28-11-a-04-12-26/"
        html_ = (f"<a href='{base}plantio-e-colheita-28-11-a-04-12.xlsx'>p</a>"
                 f"<a href='{base}fenologia-das-lavouras-28-11-a-04-12.xlsx'>f</a>").encode()
        ps = conab.seguintes(Pedido("semana", base, "x", contexto={"tipo": "semana"}), html_, AGORA)
        self.assertEqual([p.contexto["tipo"] for p in ps], ["progresso", "fenologia"])
        so_prog = html_.split(b"<a href='" + base.encode() + b"fenologia")[0]
        ps = conab.seguintes(Pedido("semana", base, "x", contexto={"tipo": "semana"}), so_prog, AGORA)
        self.assertEqual([p.contexto["tipo"] for p in ps], ["progresso"])
        hist = conab.seguintes(Pedido("semana", base, "x", contexto={"tipo": "semana", "hist": True}), html_, AGORA)
        self.assertEqual([p.contexto["tipo"] for p in hist], ["progresso"])


if __name__ == "__main__":
    unittest.main()
