import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CAMADAS = ["010_silver_observacoes.sql", "020_gold_boletim.sql", "030_ia_feature_store.sql", "040_referencias.sql"]


class DDL(unittest.TestCase):
    def test_ausencia_nunca_zero_e_particao_com_filtro(self):
        for nome in CAMADAS:
            sql = re.sub(r"--[^\n]*", "", (RAIZ / "sql/bigquery" / nome).read_text())
            self.assertNotRegex(sql, r"(?i)DEFAULT\s+0", nome)
            for bloco in re.split(r";\s*\n", sql):
                if "PARTITION BY" in bloco:
                    self.assertIn("require_partition_filter=TRUE", bloco, nome)

    def test_silver_tem_metadados_obrigatorios(self):
        sql = (RAIZ / "sql/bigquery/010_silver_observacoes.sql").read_text()
        for col in ("fonte", "data_referencia", "data_publicacao", "data_coleta", "data_revisao",
                    "unidade", "situacao", "direito_uso"):
            self.assertRegex(sql, rf"\n\s*{col}\s", col)
        self.assertRegex(sql, r"\n\s*valor NUMERIC,")  # valor anulável

    def test_preparar_cria_camadas_sem_conceder_escrita(self):
        t = (RAIZ / "scripts/preparar_coletor_gcp.sh").read_text()
        for nome in CAMADAS:
            self.assertIn(f"sql/bigquery/{nome}", t)
        self.assertIn("DATASETS=(nivon_core nivon_raw)", t)  # escrita da SA continua só nesses


if __name__ == "__main__":
    unittest.main()
