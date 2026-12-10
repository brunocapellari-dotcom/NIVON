import json
import unittest
from datetime import date, datetime, timedelta, timezone

from nivon.carga import contrato_observacoes
from nivon.fontes import clima_grade as g

AGORA = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)  # 06:00 em Brasília
HOJE = date(2026, 12, 10)


def local(chuva=2.0, tmax=31.0, tmin=21.0, solo=0.3, elevacao=350.0, ur=70.0, ur_min=45.0):
    dias = [(HOJE + timedelta(days=k)).isoformat() for k in range(-g.PASSADO, g.FUTURO + 1)]
    return {"elevation": elevacao, "daily_units": {"precipitation_sum": "mm", "temperature_2m_max": "°C"},
            "daily": {"time": dias, "precipitation_sum": [chuva] * len(dias),
                      "temperature_2m_max": [tmax] * len(dias), "temperature_2m_min": [tmin] * len(dias),
                      "relative_humidity_2m_mean": [ur] * len(dias), "relative_humidity_2m_min": [ur_min] * len(dias)},
            "current": {g.SOLO: solo}}


class Grade(unittest.TestCase):
    def test_nos_e_lotes(self):
        self.assertEqual(len(g.NOS), len(set(g.NOS)))
        self.assertIn((-12.5, -56.0), g.NOS)  # Médio-Norte de MT
        ps = g.pedidos(AGORA)
        self.assertEqual(sum(p.contexto["fim"] - p.contexto["inicio"] for p in ps), len(g.NOS))
        self.assertTrue(all(p.url.startswith("https://api.open-meteo.com/v1/forecast?") for p in ps))

    def test_um_registro_por_variavel_com_grade(self):
        p = g.pedidos(AGORA)[0]
        n = p.contexto["fim"] - p.contexto["inicio"]
        dados = [local() for _ in range(n - 1)] + [local(solo=0.0, elevacao=0.0)]  # último nó no mar
        regs = g.consolidar(g.normalizar(p, json.dumps(dados).encode(), AGORA), AGORA)
        por = {r["campos"]["serie"]: r for r in regs}
        self.assertEqual(set(por), g.SERIES)
        self.assertEqual(por["clima.grade_acum_15d"]["valor"], "30.0")      # 15 dias x 2 mm
        self.assertEqual(por["clima.grade_previsao_15d"]["valor"], "30.0")
        self.assertEqual(por["clima.grade_tmax_7d"]["valor"], "31.0")
        self.assertEqual(por["clima.grade_umidade_solo"]["valor"], "30.0")
        self.assertEqual(por["clima.grade_ur_7d"]["valor"], "70.0")
        self.assertEqual(por["clima.grade_ur_min_7d"]["valor"], "45.0")
        self.assertEqual(por["clima.grade_acum_15d"]["natureza"], "ESTIMADO")
        self.assertEqual(por["clima.grade_previsao_15d"]["natureza"], "PROJETADO")
        self.assertEqual(por["clima.grade_acum_15d"]["campos"]["nos"], n - 1)  # nó no mar fica de fora
        ruins, _ = contrato_observacoes.validar(regs, coletado_em=AGORA)
        self.assertEqual(ruins, [])

    def test_quantidade_errada_falha(self):
        p = g.pedidos(AGORA)[0]
        with self.assertRaises(g.ErroFonte):
            g.normalizar(p, json.dumps([local()]).encode(), AGORA)

    def test_valor_implausivel_falha(self):
        p = g.pedidos(AGORA)[0]
        n = p.contexto["fim"] - p.contexto["inicio"]
        with self.assertRaises(g.ErroFonte):
            g.normalizar(p, json.dumps([local(tmax=80.0)] * n).encode(), AGORA)


if __name__ == "__main__":
    unittest.main()


class Registro(unittest.TestCase):
    def test_todo_adaptador_do_coletor_tem_o_que_o_executor_usa(self):
        # caso real de 10/12/2026: clima_grade sem DATASET quebrava só na nuvem (AttributeError)
        from nivon.carga import executar_fonte as ef
        for nome in sorted(ef.ADAPTADORES):
            with self.subTest(fonte=nome):
                mod = ef.adaptador(nome)
                self.assertRegex(mod.DATASET, r"^[A-Z][A-Z0-9_]+$")
                self.assertTrue(mod.HOSTS)
                self.assertTrue(callable(mod.pedidos) and callable(mod.normalizar))

