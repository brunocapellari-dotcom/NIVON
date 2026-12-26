"""ED-03: fingerprint do ledger cobre valor, unidade e natureza, nunca metadado volátil."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from nivon.ingestao_fontes_reais import gravar_lote

DATASET = "TESTE_FINGERPRINT_SINTETICO"


def _linha(*, valor="10.5", unidade="t", natureza="INFORMADO", campos=None):
    return {"identidade": "serie|MT|2026-12-01", "referencia": "2026-12-01",
            "natureza": natureza, "valor": valor, "unidade": unidade,
            "campos": dict(campos if campos is not None else {"serie": "serie", "entidade": "MT"})}


class FingerprintObservacoes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.lotes = 0

    def tearDown(self):
        self._tmp.cleanup()

    def _gravar(self, linha, *, dataset=DATASET):
        self.lotes += 1
        return gravar_lote(
            banco=self.base / "fontes.sqlite", diretorio_bruto=self.base / "raw",
            dataset_id=dataset, origem="https://example.test/serie",
            raw=f"fixture sintetica {self.lotes}".encode(), tipo="text/csv",
            coletado_em=f"2026-12-{self.lotes:02d}T12:00:00+00:00", registros=[linha])

    def _fingerprints(self, dataset=DATASET):
        with sqlite3.connect(self.base / "fontes.sqlite") as con:
            return [r[0] for r in con.execute(
                "SELECT fingerprint FROM observacoes WHERE dataset_id=? ORDER BY coletado_em",
                (dataset,))]

    def test_valor_revisado_com_campos_iguais_vira_versao_nova(self):
        self._gravar(_linha(valor="10.5"))
        self.assertEqual(self._gravar(_linha(valor="11.0"))["novas_observacoes"], 1)
        fps = self._fingerprints()
        self.assertEqual(len(fps), 2)
        self.assertNotEqual(fps[0], fps[1])

    def test_unidade_ou_natureza_revisadas_viram_versao_nova(self):
        self._gravar(_linha())
        self.assertEqual(self._gravar(_linha(unidade="kg"))["novas_observacoes"], 1)
        self.assertEqual(self._gravar(_linha(natureza="ESTIMADO"))["novas_observacoes"], 1)
        self.assertEqual(len(set(self._fingerprints())), 3)

    def test_reprocessar_mesmo_dado_nao_gera_versao(self):
        self._gravar(_linha())
        self.assertEqual(self._gravar(_linha())["novas_observacoes"], 0)
        self.assertEqual(len(self._fingerprints()), 1)

    def test_data_coleta_diferente_nao_muda_fingerprint(self):
        campos = {"serie": "serie", "entidade": "MT"}
        self._gravar(_linha(campos={**campos, "data_coleta": "2026-12-01T12:00:00+00:00"}))
        resp = self._gravar(_linha(campos={**campos, "data_coleta": "2026-12-02T09:00:00+00:00",
                                           "coletado_em": "2026-12-02T09:00:00+00:00"}))
        self.assertEqual(resp["novas_observacoes"], 0)
        self.assertEqual(len(self._fingerprints()), 1)

    def test_compatibilidade_dataset_com_data_coleta_mantem_fingerprint_anterior(self):
        # Fórmula vigente antes do ED-03 para linhas com metadado de coleta em campos
        # (caso de quase todas as fontes do boletim, via fontes.base.obs + data_coleta).
        campos = {"fonte": "x", "serie": "serie", "entidade": "MT", "data_referencia": "2026-12-01",
                  "data_publicacao": None, "data_coleta": "2026-12-01T12:00:00+00:00"}
        linha = _linha(campos=campos)
        self._gravar(linha)
        conteudo = {k: v for k, v in campos.items() if k != "data_coleta"}
        texto = json.dumps([conteudo, "10.5", "t", "INFORMADO"], sort_keys=True,
                           ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        esperado = hashlib.sha256(
            ("serie|MT|2026-12-01|2026-12-01|" + texto).encode()).hexdigest()
        self.assertEqual(self._fingerprints(), [esperado])

    def test_sem_metadado_usa_mesma_formula_de_quem_tem(self):
        # Sem data_coleta em campos o fingerprint é o mesmo da linha equivalente com
        # data_coleta: uma fórmula só, independente de metadado volátil.
        self._gravar(_linha())
        self._gravar(_linha(campos={"serie": "serie", "entidade": "MT",
                                    "data_coleta": "2026-12-09T00:00:00+00:00"}),
                     dataset=DATASET + "_B")
        self.assertEqual(self._fingerprints(), self._fingerprints(DATASET + "_B"))


if __name__ == "__main__":
    unittest.main()
