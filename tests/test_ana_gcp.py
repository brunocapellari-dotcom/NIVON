"""ANA -> nivon_observacoes com transporte e nuvem simulados (sem rede)."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from nivon.ana_gcp import DATASET, ESTACOES, ErroANAGCP, executar, main, para_observacoes
from nivon.ana_hidrowebservice import LOGIN

AGORA = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
TOKEN = "t" * 40
SENHA = "senha-secreta-de-teste"


def pack(items):
    return json.dumps({"status": "OK", "code": 200, "message": "Sucesso", "items": items}).encode()


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status = data, status
    def read(self, n):
        return self.data[:n]
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class Transporte:
    def __init__(self, sem_dados=()):
        self.urls, self.sem_dados = [], set(sem_dados)
    def open(self, req, timeout):
        self.urls.append(req.full_url)
        if req.full_url == LOGIN:
            return Resp(pack({"tokenautenticacao": TOKEN}))
        q = parse_qs(urlsplit(req.full_url).query)
        est = q["CodigoDaEstacao"][0]
        assert q["RangeIntervaloDeBusca"] == ["HORA_24"]
        assert req.get_header("Authorization") == "Bearer " + TOKEN
        if est in self.sem_dados:
            return Resp(pack([]))
        return Resp(pack([{"codigoestacao": est, "Data_Hora_Medicao": "2026-12-02 22:00:00.0",
                           "Cota_Adotada": "512.00", "Cota_Adotada_Status": "0"}]))


def etapas(hist):
    return dict(
        preflight=lambda **kw: hist.append("PRE") or {"bucket_existe": True, "tabela_validada": True},
        raw_upload=lambda **kw: hist.append("RAW") or {"executado": True},
        stage_upload=lambda **kw: hist.append("STAGE") or {"executado": True, "manifesto_sha256": "a" * 64},
        bq_load=lambda **kw: hist.append("BQ") or {"executado": True},
        verificacao=lambda **kw: hist.append("READ") or {"executado": True, "amostras_bigquery_confirmadas": 1},
    )


class TestANAGCP(unittest.TestCase):
    def test_estacoes_do_boletim(self):
        self.assertEqual(set(ESTACOES), {"16030000", "15400000", "17730000", "17900000"})

    def test_referencia_na_data_local_da_estacao(self):
        # 22h em Manaus (UTC-4) = 02h UTC do dia seguinte; referência fica no dia local.
        obs = para_observacoes([{"data_hora_medicao_utc": "2026-12-03T02:00:00+00:00",
                                 "variavel": "COTA_CM", "unidade": "CM", "valor": 512.0,
                                 "qualidade": "APROVADO", "utilizar_para_modelo": True}],
                               estacao="16030000")
        self.assertEqual(obs[0]["referencia"], "2026-12-02")
        self.assertEqual(obs[0]["natureza"], "OBSERVADO")
        self.assertEqual(obs[0]["campos"]["estacao_nome"], "Itacoatiara")

    def test_quatro_estacoes_uma_sessao_e_cadeia_completa(self):
        hist, t = [], Transporte()
        with tempfile.TemporaryDirectory() as d:
            r = executar(base=d, projeto="nivon-data", dataset="nivon_raw", bucket="b", agora=AGORA,
                         transporte=t, credenciais=("12345678901", SENHA), **etapas(hist))
            self.assertEqual(r["status"], "OK")
            self.assertEqual(r["estacoes_ok"], sorted(ESTACOES))
            self.assertEqual(t.urls.count(LOGIN), 1)
            self.assertEqual(hist[0], "PRE")
            self.assertEqual(hist[1:], ["RAW", "STAGE", "BQ", "READ"] * 4)
            self.assertTrue(all(SENHA not in u and TOKEN not in u for u in t.urls))
            self.assertTrue((Path(d) / "16030000" / "raw" / DATASET).is_dir())

    def test_estacao_sem_dado_vira_falha_parcial_sem_zero(self):
        hist = []
        with tempfile.TemporaryDirectory() as d:
            r = executar(base=d, projeto="nivon-data", dataset="nivon_raw", bucket="b", agora=AGORA,
                         transporte=Transporte(sem_dados={"17900000"}),
                         credenciais=("12345678901", SENHA), **etapas(hist))
        self.assertEqual(r["status"], "PARCIAL")
        self.assertIn("17900000", r["falhas"])
        self.assertNotIn("17900000", r["estacoes_ok"])

    def test_preflight_antes_do_login(self):
        t = Transporte()
        with self.assertRaises(ErroANAGCP):
            executar(base="x", projeto="nivon-data", dataset="nivon_raw", bucket="b",
                     transporte=t, credenciais=("12345678901", SENHA),
                     preflight=lambda **kw: {"bucket_existe": False})
        self.assertEqual(t.urls, [])

    def test_main_sem_gate_nao_executa(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"NIVON_ANA_GCP_WRITE_APPROVED": ""}):
            with self.assertRaises(PermissionError):
                main(["--executar"])
        self.assertEqual(main([]), 0)


if __name__ == "__main__":
    unittest.main()
