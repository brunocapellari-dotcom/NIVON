"""Cadeia comum das fontes do boletim: RAW -> GCS -> stage -> MERGE nivon_observacoes -> readback.

Extraída de `nivon.sgs11_gcp` para que cada fonte nova só escreva coleta e
normalização. Sucesso só com readback do BigQuery; nada é publicado.
Etapas injetáveis para testes sem rede/nuvem.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from nivon.arquivo_raw_gcs import arquivar_gcs
from nivon.carga_bigquery_fontes import executar_carga
from nivon.ingestao_fontes_reais import exportar_jsonl, gravar_lote
from nivon.lote_cloud_recuperavel import arquivar_stage
from nivon.preflight_gcp_fontes import verificar_nuvem
from nivon.verificacao_cloud_fontes import verificar_publicacao


class ErroCadeia(ValueError):
    pass


def preflight(*, projeto: str, dataset: str, bucket: str, checker=None, erro=ErroCadeia) -> None:
    """Valida tabela particionada e bucket ANTES de baixar a fonte."""
    pre = (checker or verificar_nuvem)(projeto=projeto, dataset=dataset, bucket=bucket)
    if pre.get("tabela_validada") is not True or pre.get("bucket_existe") is not True:
        raise erro("destino GCP sem tabela particionada e bucket verificados")


def carregar(*, base: str | Path, projeto: str, dataset: str, bucket: str,
             dataset_id: str, origem: str, raw: bytes, tipo: str, registros: list[dict],
             coletado_em: datetime, nome_stage: str, erro=ErroCadeia,
             raw_upload=None, stage_upload=None, bq_load=None, verificacao=None) -> dict:
    base = Path(base)
    if base.is_symlink():
        raise erro("diretório de trabalho não pode ser symlink")
    ledger, raw_dir = base / "fontes_reais.sqlite", base / "raw"
    registro = gravar_lote(banco=ledger, diretorio_bruto=raw_dir, dataset_id=dataset_id,
                           origem=origem, raw=raw, tipo=tipo,
                           coletado_em=coletado_em.isoformat(), registros=registros,
                           estado="NORMALIZED")
    archive = (raw_upload or arquivar_gcs)(
        banco=ledger, raw_dir=raw_dir, bucket=bucket, executar=True,
        fonte_dataset=dataset_id, snapshot_ids=[registro["snapshot_id"]])
    if archive.get("executado") is not True:
        raise erro("armazenamento RAW GCS não confirmado")
    arquivo = base / nome_stage
    export = exportar_jsonl(banco=ledger, destino=arquivo, dataset_id=dataset_id,
                            snapshot_ids=[registro["snapshot_id"]])
    if export["observacoes"] < 1:
        raise erro("sem observações exportadas, não gerar sucesso artificial")
    stage = (stage_upload or arquivar_stage)(
        banco=ledger, arquivo_jsonl=arquivo, bucket=bucket,
        projeto=projeto, dataset=dataset, executar=True)
    if stage.get("executado") is not True:
        raise erro("stage/manifesto GCS não comprovado")
    carga = (bq_load or executar_carga)(
        arquivo=arquivo, project_id=projeto, dataset_id=dataset, executar=True)
    if carga.get("executado") is not True:
        raise erro("MERGE BigQuery não confirmado")
    conferido = (verificacao or verificar_publicacao)(
        banco=ledger, raw_dir=raw_dir, bucket=bucket, arquivo_jsonl=arquivo,
        project_id=projeto, dataset_id=dataset, executar=True)
    if conferido.get("executado") is not True or conferido.get("amostras_bigquery_confirmadas", 0) < 1:
        raise erro("pós-carga não provou RAW e dados no BigQuery")
    return {
        "dataset_id": dataset_id,
        "observacoes": export["observacoes"],
        "novas_observacoes_locais": registro["novas_observacoes"],
        "snapshot_id": registro["snapshot_id"],
        "sha256_original": registro["sha256"],
        "manifesto_sha256": stage["manifesto_sha256"],
        "bigquery_executado": True,
        "bigquery_amostras_conferidas": conferido["amostras_bigquery_confirmadas"],
        "publicacao_externa": False,
    }
