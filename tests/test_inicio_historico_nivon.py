"""O corte de referência vale no planejamento e antes de persistir."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from nivon.fontes.base import ErroFonte, periodo_historico
from nivon.ingestao_fontes_reais import exportar_jsonl, gravar_lote


class InicioHistorico(unittest.TestCase):
    def test_janela_pre_2010_e_limitada_e_janela_inteiramente_antiga_e_recusada(self):
        inicio = date(2010, 1, 1)
        hoje = date(2026, 12, 11)
        env = {"NIVON_HISTORICO_DESDE": "2009-12-31", "NIVON_HISTORICO_ATE": "2010-01-01"}
        self.assertEqual(periodo_historico(env, inicio, hoje), (inicio, inicio))
        env["NIVON_HISTORICO_ATE"] = "2009-12-31"
        with self.assertRaises(ErroFonte):
            periodo_historico(env, inicio, hoje)

    def test_ledger_descarta_dia_antigo_e_preserva_primeiro_dia_e_mes(self):
        def linha(ref, *, data_referencia=None):
            return {"identidade": f"s|{ref}", "referencia": ref, "natureza": "INFORMADO",
                    "campos": {"data_referencia": data_referencia or ref}}

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            banco = base / "fontes.sqlite"
            resultado = gravar_lote(
                banco=banco, diretorio_bruto=base / "raw", dataset_id="TESTE_HISTORICO",
                origem="https://example.test/serie", raw=b"fixture sintetica", tipo="text/csv",
                coletado_em="2026-12-11T12:00:00+00:00",
                registros=[linha("2009-12-31"), linha("2010-01-01"), linha("2010-01"),
                           linha("2010-01-02", data_referencia="2009-12-31")],
            )
            self.assertEqual(resultado["novas_observacoes"], 2)
            stage = base / "stage.jsonl"
            exportar_jsonl(banco=banco, destino=stage)
            self.assertEqual([json.loads(x)["referencia"] for x in stage.read_text().splitlines()],
                             ["2010-01", "2010-01-01"])

    def test_ddls_de_historico_usam_particao_mensal(self):
        raiz = Path(__file__).resolve().parents[1]
        canonico = (raiz / "sql/bigquery/002_observacoes_fontes_reais.sql").read_text()
        self.assertIn("PARTITION BY DATE_TRUNC(data_referencia, MONTH)", canonico)
        self.assertIn("CLUSTER BY dataset_id, identidade, fingerprint", canonico)
        self.assertIn("require_partition_filter=TRUE", canonico)
        for arq, campo, quantidade in (
            ("sql/bigquery/010_silver_observacoes.sql", "data_referencia", 1),
            ("infra/google_cloud/maritimo_bigquery.sql", "data_referencia", 2),
            ("database/bigquery/nivon_ptax_schema.sql", "reference_date", 1),
        ):
            with self.subTest(arquivo=arq):
                sql = (raiz / arq).read_text()
                self.assertEqual(sql.count(f"PARTITION BY DATE_TRUNC({campo}, MONTH)"), quantidade)
