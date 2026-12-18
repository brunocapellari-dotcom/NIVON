"""Estimativa semanal de barcaças (nowcast). Séries e sinais INVENTADOS no teste, nunca dado real."""
import csv
import json
import math
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from nivon.hidrovia import nowcast as nc

ROTULO = "Miritituba (Itaituba) -> Barcarena"
ROTA = ("ITAITUBA", "BARCARENA")
PW = "pw_exportacao_granel_t|vila_do_conde_belem"
S0 = date(2022, 1, 3)  # segunda-feira


def semanas(n, inicio=S0):
    return [inicio + nc.SEMANA * k for k in range(n)]


def serie_de(valores, inicio=S0, t_por_barcaca=2000.0):
    return {s: (float(v), float(v) * t_por_barcaca) for s, v in zip(semanas(len(valores), inicio), valores)}


class TestLeitura(unittest.TestCase):
    def test_semanal_so_todos_e_sem_semana_parcial(self):
        linhas = [
            {"semana_inicio": "2025-03-03", "rota": ROTULO, "sentido_rio": "DESCIDA", "operacao": "EMBARQUE",
             "grupo": "TODOS", "barcacas": "10", "toneladas": "20000", "semana_parcial": "False"},
            {"semana_inicio": "2025-03-03", "rota": ROTULO, "sentido_rio": "DESCIDA", "operacao": "EMBARQUE",
             "grupo": "SOJA", "barcacas": "7", "toneladas": "14000", "semana_parcial": "False"},
            {"semana_inicio": "2025-03-10", "rota": ROTULO, "sentido_rio": "DESCIDA", "operacao": "EMBARQUE",
             "grupo": "TODOS", "barcacas": "3", "toneladas": "6000", "semana_parcial": "True"},
        ]
        series, cobertas, ultima = nc.ler_semanal(linhas)
        self.assertEqual(series[(ROTULO, "DESCIDA", "EMBARQUE")], {date(2025, 3, 3): (10.0, 20000.0)})
        self.assertEqual(cobertas, {date(2025, 3, 3)})
        self.assertEqual(ultima, date(2025, 3, 3))

    def test_rota_desconhecida_falha(self):
        with self.assertRaises(ValueError):
            nc.ler_semanal([{"semana_inicio": "2025-03-03", "rota": "Belém -> Manaus", "sentido_rio": "DESCIDA",
                             "operacao": "EMBARQUE", "grupo": "TODOS", "barcacas": "1", "toneladas": "1"}])

    def test_sinais(self):
        s = nc.ler_sinais([{"periodo": "2025-03-03", "sinal": PW, "valor": "1000.5", "dias": "7"},
                           {"periodo": "2025-03-10", "sinal": PW, "valor": "", "dias": "7"}])
        self.assertEqual(s, {PW: {date(2025, 3, 3): (1000.5, 7)}})


class TestVariaveis(unittest.TestCase):
    def test_semana_coberta_sem_linha_conta_zero_registrado(self):
        serie = {S0: (4.0, 8000.0)}
        cobertas = {S0, S0 + nc.SEMANA}
        self.assertEqual(nc._y(serie, cobertas, S0 + nc.SEMANA, 0), 0.0)
        self.assertIsNone(nc._y(serie, cobertas, S0 + 2 * nc.SEMANA, 0))  # fora da cobertura: ausência

    def test_persistencia_so_usa_o_publicado_antes_da_defasagem(self):
        serie = serie_de([10, 10, 10, 10, 99, 99])
        cobertas = set(serie)
        s = S0 + 5 * nc.SEMANA
        self.assertEqual(nc.persistencia(serie, cobertas, s, 2, 0), 10.0)  # semanas 0..3; 4 e 5 não

    def test_pw_da_semana_anterior_e_so_semana_completa(self):
        s = date(2025, 3, 10)
        sinais = {PW: {s - nc.SEMANA: (500.0, 7), s: (999.0, 7)}}
        self.assertEqual(nc.externos(ROTA, s, sinais)["pw"], 500.0)
        sinais = {PW: {s - nc.SEMANA: (500.0, 5)}}
        self.assertIsNone(nc.externos(ROTA, s, sinais)["pw"])

    def test_cota_so_da_semana_anterior_fechada(self):
        s = date(2025, 3, 10)
        nome = f"ana_cota|{nc.rotas.REGUA_DA_ROTA[ROTA]}"
        # a semana s (corrente, parcial na estimativa real) nunca entra, nem no backtest
        sinais = {nome: {s - nc.SEMANA: (400.0, 7), s: (900.0, 3)}}
        self.assertEqual(nc.externos(ROTA, s, sinais)["cota"], 400.0)
        sinais = {nome: {s: (900.0, 7)}}
        self.assertIsNone(nc.externos(ROTA, s, sinais)["cota"])
        sinais = {nome: {s - nc.SEMANA: (400.0, nc.DIAS_MIN_COTA - 1)}}
        self.assertIsNone(nc.externos(ROTA, s, sinais)["cota"])

    def test_mdfe_do_mes_ja_publicado(self):
        sinais = {"mdfe_graos_t|itaituba:mes": {date(2025, 1, 1): (100.0, 2), date(2025, 2, 1): (200.0, 2)}}
        self.assertEqual(nc.externos(ROTA, date(2025, 3, 10), sinais)["mdfe"], 100.0)  # 45 dias antes = janeiro
        # a subida usa o município de origem da descida (Itaituba) também
        self.assertEqual(nc.externos(ROTA[::-1], date(2025, 3, 10), sinais)["mdfe"], 100.0)


class TestRidge(unittest.TestCase):
    def test_recupera_relacao_linear(self):
        rnd = random.Random(3)
        xs = [[rnd.uniform(-5, 5), rnd.uniform(0, 10)] for _ in range(200)]
        ys = [3 + 2 * a - 0.5 * b for a, b in xs]
        m = nc.Ridge(xs, ys, lam=0.0)
        self.assertAlmostEqual(m.prever([1.0, 2.0]), 3 + 2 - 1, places=6)
        self.assertLess(max(abs(r) for r in m.residuos), 1e-6)


def cenario_pw(n=160, ruido=0.0, seed=7):
    """Barcaças proporcionais à exportação no porto de destino da semana anterior (o que o PortWatch mede)."""
    rnd = random.Random(seed)
    pw = [rnd.uniform(100_000, 600_000) for _ in range(n + 1)]
    sinais = {PW: {s: (v, 7) for s, v in zip(semanas(n + 1, S0 - nc.SEMANA), pw)}}
    y = [round(pw[k] / 5000 + rnd.gauss(0, ruido), 3) for k in range(n)]  # pw[k] = semana anterior à k
    serie = serie_de(y)
    return {(ROTULO, "DESCIDA", "EMBARQUE"): serie}, set(serie), sinais


class TestBacktest(unittest.TestCase):
    def test_sinal_informativo_ganha_da_persistencia_e_e_escolhido(self):
        series, cobertas, sinais = cenario_pw()
        bt = nc.backtest(series, cobertas, sinais, S0 + 100 * nc.SEMANA, defasagens=(4,))
        r = bt["series"][f"{ROTULO} | EMBARQUE"]["defasagem_4_semanas"]
        self.assertLess(r["wape_modelo"], 0.5 * r["wape_persistencia"])
        self.assertEqual(nc.metodo_escolhido(bt, ROTULO, "EMBARQUE", 3)[0], "modelo")
        self.assertEqual(bt["natureza"], "ESTIMADO")

    def test_sinal_sem_relacao_nao_e_escolhido_a_toa(self):
        series, cobertas, sinais = cenario_pw()
        rnd = random.Random(99)  # embaralha o sinal: deixa de explicar as barcaças
        sinais = {PW: {s: (rnd.uniform(100_000, 600_000), 7) for s in sinais[PW]}}
        bt = nc.backtest(series, cobertas, sinais, S0 + 100 * nc.SEMANA, defasagens=(4,))
        r = bt["series"][f"{ROTULO} | EMBARQUE"]["defasagem_4_semanas"]
        self.assertGreaterEqual(r["wape_modelo"], 0.9 * r["wape_persistencia"])

    def test_sazonal_ganha_da_persistencia_com_defasagem_longa(self):
        y = [60 + 40 * math.sin(2 * math.pi * k / 52) for k in range(52 * 4)]
        serie = serie_de(y)
        series = {(ROTULO, "DESCIDA", "EMBARQUE"): serie}
        bt = nc.backtest(series, set(serie), {}, S0 + 52 * 3 * nc.SEMANA, defasagens=(26,))
        r = bt["series"][f"{ROTULO} | EMBARQUE"]["defasagem_26_semanas"]
        self.assertLess(r["wape_sazonal"], 0.2 * r["wape_persistencia"])
        self.assertIn(nc.metodo_escolhido(bt, ROTULO, "EMBARQUE", 30)[0], ("sazonal", "modelo"))

    def test_serie_curta_nao_estimavel(self):
        serie = serie_de([5] * 10)
        bt = nc.backtest({(ROTULO, "DESCIDA", "EMBARQUE"): serie}, set(serie), {}, S0 + 5 * nc.SEMANA)
        self.assertEqual(bt["series"][f"{ROTULO} | EMBARQUE"], {"situacao": "NAO_ESTIMAVEL"})

    def test_escolha_sem_backtest_e_empate(self):
        self.assertEqual(nc.metodo_escolhido(None, ROTULO, "EMBARQUE", 4), ("modelo", "SEM_BACKTEST"))
        bt = {"series": {f"{ROTULO} | EMBARQUE": {"defasagem_4_semanas": {
            "wape_modelo": 0.2, "wape_persistencia": 0.2, "wape_sazonal": 0.3}}}}
        self.assertEqual(nc.metodo_escolhido(bt, ROTULO, "EMBARQUE", 52)[0], "persistencia")


class TestEstimativaCorrente(unittest.TestCase):
    def test_semanas_depois_da_antaq_ate_o_alvo_e_sempre_estimado(self):
        series, cobertas, sinais = cenario_pw(n=120)
        ultima = max(cobertas)
        alvo = ultima + timedelta(days=17)  # 2 semanas e meia depois
        linhas = nc.estimativa_corrente(series, cobertas, ultima, sinais, alvo)
        self.assertEqual([r["semana_inicio"] for r in linhas],
                         [(ultima + nc.SEMANA).isoformat(), (ultima + 2 * nc.SEMANA).isoformat()])
        self.assertEqual([r["defasagem_semanas"] for r in linhas], [1, 2])
        self.assertTrue(all(r["natureza"] == "ESTIMADO" and r["antaq_ate"] == ultima.isoformat() for r in linhas))
        self.assertTrue(all(r["barcacas_p10"] <= r["barcacas_est"] <= r["barcacas_p90"] for r in linhas))

    def test_conferir_troca_pelo_observado(self):
        serie = serie_de([10, 12])
        series = {(ROTULO, "DESCIDA", "EMBARQUE"): serie}
        anteriores = [{"semana_inicio": (S0 + nc.SEMANA).isoformat(), "rota": ROTULO, "sentido_rio": "DESCIDA",
                       "operacao": "EMBARQUE", "barcacas_est": "15", "barcacas_p10": "11", "barcacas_p90": "20",
                       "defasagem_semanas": "1"},
                      {"semana_inicio": (S0 + 2 * nc.SEMANA).isoformat(), "rota": ROTULO, "sentido_rio": "DESCIDA",
                       "operacao": "EMBARQUE", "barcacas_est": "9", "barcacas_p10": "", "barcacas_p90": ""}]
        conf = nc.conferir(anteriores, series, set(serie))
        self.assertEqual(len(conf), 1)  # a segunda semana a ANTAQ ainda não publicou
        self.assertEqual((conf[0]["barcacas_observadas"], conf[0]["erro"], conf[0]["dentro_p10_p90"]), (12.0, 3.0, True))


class TestCli(unittest.TestCase):
    def test_ponta_a_ponta(self):
        series, cobertas, sinais = cenario_pw(n=120)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with open(d / "semanal.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["semana_inicio", "rota", "sentido_rio", "operacao", "grupo", "barcacas", "toneladas",
                            "semana_parcial", "natureza"])
                for s, (b, t) in sorted(series[(ROTULO, "DESCIDA", "EMBARQUE")].items()):
                    w.writerow([s.isoformat(), ROTULO, "DESCIDA", "EMBARQUE", "TODOS", b, t, "False", "INFORMADO"])
            with open(d / "sinais.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["periodo", "sinal", "valor", "dias"])
                for s, (v, n) in sorted(sinais[PW].items()):
                    w.writerow([s.isoformat(), PW, v, n])
            ultima = max(cobertas)
            alvo = ultima + 2 * nc.SEMANA
            rc = nc.main(["--semanal", str(d / "semanal.csv"), "--sinais", str(d / "sinais.csv"),
                          "--alvo", alvo.isoformat(), "--backtest-inicio", (S0 + 90 * nc.SEMANA).isoformat(),
                          "--defasagens", "1,2", "--saida", str(d / "out")])
            self.assertEqual(rc, 0)
            res = json.loads((d / "out" / "nowcast.json").read_text())
            self.assertEqual(res["antaq_ultima_semana_completa"], ultima.isoformat())
            self.assertEqual(res["semanas_estimadas"], 2)
            self.assertEqual(res["semana_alvo"][0]["metodo"], "modelo")
            with open(d / "out" / "nowcast.csv", encoding="utf-8") as f:
                linhas = list(csv.DictReader(f))
            self.assertEqual({r["natureza"] for r in linhas}, {"ESTIMADO"})
            rc = nc.main(["--semanal", str(d / "semanal.csv"), "--sinais", str(d / "sinais.csv"),
                          "--alvo", alvo.isoformat(), "--anterior", str(d / "out" / "nowcast.csv"),
                          "--saida", str(d / "out2")])
            self.assertEqual(rc, 0)  # nada publicado ainda: conferência vazia, sem erro
            res2 = json.loads((d / "out2" / "nowcast.json").read_text())
            self.assertEqual(res2["conferencia_estimativas_anteriores"]["semanas_serie"], 0)


    def test_conferencia_quando_a_antaq_publica_e_resumo_em_texto(self):
        series, cobertas, sinais = cenario_pw(n=120)
        serie = series[(ROTULO, "DESCIDA", "EMBARQUE")]
        corte = S0 + 110 * nc.SEMANA  # finge que a ANTAQ só tinha publicado até aqui
        antes = {s: v for s, v in serie.items() if s <= corte}
        bt = nc.backtest({(ROTULO, "DESCIDA", "EMBARQUE"): antes}, set(antes), sinais, S0 + 90 * nc.SEMANA,
                         defasagens=(1, 2, 4, 8))
        est = nc.estimativa_corrente({(ROTULO, "DESCIDA", "EMBARQUE"): antes}, set(antes), corte, sinais,
                                     corte + 9 * nc.SEMANA, bt)
        self.assertEqual(len(est), 9)
        anterior = [{k: str(v) for k, v in r.items()} for r in est]  # como volta do CSV
        conf = nc.conferir(anterior, series, cobertas)  # agora com a série completa publicada
        self.assertEqual(len(conf), 9)
        self.assertTrue(all(c["barcacas_observadas"] == serie[date.fromisoformat(c["semana_inicio"])][0]
                            for c in conf))
        res = {"antaq_ultima_semana_completa": corte.isoformat(), "semanas_estimadas": 9,
               "alvo": (corte + 9 * nc.SEMANA).isoformat(), "backtest": bt,
               "semana_alvo": [{"rota": ROTULO, "operacao": "EMBARQUE", "barcacas_est": 80.0,
                                "barcacas_p10": 70.0, "barcacas_p90": 90.0, "metodo": "modelo", "situacao": "OK"}],
               "conferencia_estimativas_anteriores": {"semanas_serie": 9, "wape": 0.1, "dentro_p10_p90": 0.8}}
        texto = "\n".join(nc.resumo_texto(res))
        self.assertIn("ESTIMADO, não observado", texto)
        self.assertIn("80.0 (70.0–90.0), modelo", texto)
        self.assertIn("WAPE 0.1", texto)


if __name__ == "__main__":
    unittest.main()
