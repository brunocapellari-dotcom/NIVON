"""Regressões de produção (04/12/2026): registros dos adaptadores precisam passar na carga BigQuery."""
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from nivon.carga_bigquery_fontes import ErroCargaBigQuery, planejar_carga
from nivon.fontes.base import obs


def linha(publicacao):
    return {"dataset_id": "TESTE", "identidade": "a|b|2026-12-03", "fingerprint": "a" * 64,
            "referencia": "2026-12-03", "competencia": "2026-12", "publicacao": publicacao,
            "coletado_em": "2026-12-04T09:00:00+00:00", "unidade": "R$/sc", "valor": "1",
            "campos": {}, "snapshot_id": "b" * 64, "natureza": "INFORMADO"}


class Contrato(unittest.TestCase):
    def planejar(self, publicacao):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.jsonl"
            p.write_text(json.dumps(linha(publicacao)) + "\n", encoding="utf-8")
            return planejar_carga(arquivo=p, project_id="nivon-data", dataset_id="nivon_raw")

    def test_publicacao_so_com_dia_e_aceita(self):
        self.assertEqual(self.planejar("2026-12-03")["linhas"], 1)  # IMEA, BCB, MAGyP, portaria ANTT

    def test_instante_sem_fuso_continua_recusado(self):
        with self.assertRaises(ErroCargaBigQuery):
            self.planejar("2026-12-03T10:00:00")

    def test_referencia_mensal_vira_primeiro_dia(self):
        r = obs(fonte="secex", serie="secex.atualizacao", entidade="x", referencia="2026-10", valor=None, unidade=None)
        self.assertEqual((r["referencia"], r["competencia"]), ("2026-10-01", "2026-10"))
        self.assertEqual(r["identidade"], "secex.atualizacao|x|2026-10-01")

    def test_decimal_no_extra_vira_texto_exato(self):
        r = obs(fonte="fretes", serie="fretes.pedagio_t", entidade="r", referencia=date(2026, 12, 4), valor="1",
                unidade="R$/t", extra={"detalhe_pedagio": {"soma": Decimal("46.80"), "pracas": [Decimal("1.5")]}})
        json.dumps(r["campos"], allow_nan=False)  # não pode levantar TypeError
        self.assertEqual(r["campos"]["detalhe_pedagio"], {"soma": "46.80", "pracas": ["1.5"]})


if __name__ == "__main__":
    unittest.main()
