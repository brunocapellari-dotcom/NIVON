"""Conector BCB SGS11: fonte oficial -> RAW GCS -> estágio recuperável -> BQ.

Reutiliza EXCLUSIVAMENTE o núcleo canônico presente na branch main:
ingestao_fontes_reais, arquivo_raw_gcs, lote_cloud_recuperavel,
carga_bigquery_fontes e verificacao_cloud_fontes.

Não converte taxa diária em Selic-meta, não inventa data de publicação,
não cria recurso Cloud nem usa o histórico legado como dado atual.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import Request, HTTPRedirectHandler, build_opener

from .carga import cadeia_observacoes
from .carga.cadeia_observacoes import carregar

# Séries SGS aceitas (lista fechada). Cada uma mantém unidade e faixa próprias;
# a taxa diária (11) nunca é convertida em meta anual (432) nem vice-versa.
SERIES = {
    11: {"dataset": "BCB_SGS_TAXA_SELIC_DIARIA", "unidade": "PERCENTUAL_AO_DIA",
         "maximo": Decimal("10"), "campo": "valor_pct_ao_dia"},
    432: {"dataset": "BCB_SGS_META_SELIC_COPOM", "unidade": "PERCENTUAL_AO_ANO",
          "maximo": Decimal("100"), "campo": "valor_pct_ao_ano"},
}


def url_serie(serie: int) -> str:
    if serie not in SERIES:
        raise ErroSGSCloud("série SGS fora da lista aceita")
    return f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados/ultimos/1?formato=json"


URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados/ultimos/1?formato=json"
DATASET = SERIES[11]["dataset"]
OPERACOES = frozenset({"COLETA", "ARMAZENAMENTO", "PROCESSAMENTO"})
MAX_RAW = 250_000


class ErroSGSCloud(ValueError):
    pass


class _SemRedirecionar(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def coletar_http(*, abridor=None, serie: int = 11) -> bytes:
    """Aceita somente endpoint SGS da lista fechada, HTTPS, sem redirect ou HTML/WAF."""
    url = url_serie(serie)
    client = abridor if abridor is not None else build_opener(_SemRedirecionar())
    req = Request(url, headers={"Accept": "application/json",
                                "User-Agent": "NIVON/0.1 (serie-oficial-SGS11)"})
    with client.open(req, timeout=30) as response:
        if response.status != 200 or response.geturl() != url:
            raise ErroSGSCloud("HTTP status/redirect SGS11 inesperado")
        mime = str(response.headers.get("Content-Type", "")).split(";", 1)[0].lower().strip()
        if mime not in {"application/json", "text/json"}:
            raise ErroSGSCloud("BCB não retornou JSON oficial")
        raw = response.read(MAX_RAW + 1)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_RAW:
        raise ErroSGSCloud("BCB retornou payload vazio ou excessivo")
    if raw.lstrip()[:16].lower().startswith((b"<html", b"<!doctype")):
        raise ErroSGSCloud("BCB respondeu HTML/WAF, não dados")
    return raw


def _sem_chaves_duplicadas(pares):
    d = {}
    for chave, valor in pares:
        if chave in d:
            raise ErroSGSCloud("JSON BCB com chave duplicada")
        d[chave] = valor
    return d


def normalizar(raw: bytes, *, coletado_em: datetime, serie: int = 11) -> list[dict]:
    cfg = SERIES.get(serie)
    if cfg is None:
        raise ErroSGSCloud("série SGS fora da lista aceita")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_RAW:
        raise ErroSGSCloud("JSON SGS11 vazio ou acima do limite")
    if not isinstance(coletado_em, datetime) or coletado_em.utcoffset() is None:
        raise ErroSGSCloud("data_coleta requer instante com fuso")
    agora = coletado_em.astimezone(timezone.utc)
    try:
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_sem_chaves_duplicadas)
    except (UnicodeError, ValueError) as exc:
        raise ErroSGSCloud("resposta oficial SGS11 inválida") from exc
    if not isinstance(payload, list) or not 1 <= len(payload) <= 31:
        raise ErroSGSCloud("BCB SGS11 sem linhas ou com volume inesperado")
    seen = set()
    obs = []
    for row in payload:
        if not isinstance(row, dict) or set(row) != {"data", "valor"}:
            raise ErroSGSCloud("linha SGS11 fora do contrato")
        s = row["data"]
        v = row["valor"]
        if not isinstance(s, str) or not re.fullmatch(r"\d{2}/\d{2}/\d{4}", s):
            raise ErroSGSCloud("data SGS11 inválida")
        try:
            d = datetime.strptime(s, "%d/%m/%Y").date()
        except ValueError as exc:
            raise ErroSGSCloud("data SGS11 impossível") from exc
        if d > agora.date() or d.isoformat() in seen:
            raise ErroSGSCloud("referência futura ou duplicada")
        seen.add(d.isoformat())
        if not isinstance(v, str) or not re.fullmatch(r"\d{1,3}(?:[,.]\d{1,12})?", v):
            raise ErroSGSCloud("taxa SGS11 sem formato decimal")
        try:
            number = Decimal(v.replace(",", "."))
        except InvalidOperation as exc:
            raise ErroSGSCloud("decimal SGS11 inválido") from exc
        if not number.is_finite() or not 0 <= number <= cfg["maximo"]:
            raise ErroSGSCloud("taxa SGS11 fora dos limites")
        valor = format(number, "f")
        ref = d.isoformat()
        obs.append({
            "identidade": f"BCB_SGS{serie}|" + ref,
            "referencia": ref, "competencia": ref[:7],
            "publicacao": None,
            "natureza": "INFORMADO",
            "unidade": cfg["unidade"],
            "valor": valor,
            "campos": {
                "fonte": "BCB_SGS", "codigo_serie": serie,
                "data_referencia": ref, cfg["campo"]: valor,
                "data_publicacao_verificada": False,
                **({"nao_equivale_a_meta_selic_anual": True} if serie == 11 else {}),
                "aprovado_para_publicacao_externa": False,
            },
        })
    return sorted(obs, key=lambda x: x["referencia"])


def executar_lote(*, base: str | Path, projeto: str, dataset: str, bucket: str,
                  executar: bool = False,
                  autorizacoes: frozenset[str] = frozenset(), evidencia: str = "",
                  agora: datetime | None = None, abridor=None, preflight=None, serie: int = 11,
                  raw_upload=None, stage_upload=None, bq_load=None, verificacao=None) -> dict:
    """E2E único e verificável. Apenas sucesso com retorno do verificador pós-carga."""
    preflight_fn = preflight
    if executar is not True or not OPERACOES <= set(autorizacoes):
        raise PermissionError("BCB SGS11: execução e operações não aprovadas")
    if not isinstance(evidencia, str) or len(evidencia.strip()) < 10:
        raise PermissionError("BCB SGS11: referência de direitos/uso ausente")
    # Sempre validar a infraestrutura real ANTES de baixar a fonte.
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket,
                                 checker=preflight_fn, erro=ErroSGSCloud)
    tempo = agora or datetime.now(timezone.utc)
    if not isinstance(tempo, datetime) or tempo.utcoffset() is None:
        raise ErroSGSCloud("timestamp de execução deve ter fuso")
    tempo = tempo.astimezone(timezone.utc)
    if serie not in SERIES:
        raise ErroSGSCloud("série SGS fora da lista aceita")
    raw = coletar_http(abridor=abridor, serie=serie)
    records = normalizar(raw, coletado_em=tempo, serie=serie)
    resultado = carregar(
        base=base, projeto=projeto, dataset=dataset, bucket=bucket,
        dataset_id=SERIES[serie]["dataset"], origem=url_serie(serie), raw=raw,
        tipo="application/json", registros=records, coletado_em=tempo,
        nome_stage=f"sgs{serie}_stage.jsonl", erro=ErroSGSCloud,
        raw_upload=raw_upload, stage_upload=stage_upload, bq_load=bq_load,
        verificacao=verificacao)
    return {"status": "GCS_BIGQUERY_CONFERIDOS", **resultado,
            "taxa_equivale_meta_selic_anual": serie == 432}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: SGS11 oficial -> RAW GCS -> BigQuery e verificação")
    p.add_argument("--base", default="data/nivon/sgs11")
    p.add_argument("--executar", action="store_true")
    p.add_argument("--serie", type=int, default=11, choices=sorted(SERIES))
    a = p.parse_args(argv)
    if not a.executar:
        print(json.dumps({
            "status": "PLANO_SEM_REDE", "dataset_id": SERIES[a.serie]["dataset"],
            "passos": ["WIF+BQ_PREFLIGHT", "BCB_SGS11", "SQLITE_RAW",
                       "GCS_RAW", "GCS_MANIFESTO", "BIGQUERY_MERGE", "BQ_GCS_READBACK"],
            "cloud_executado": False,
        }, ensure_ascii=False))
        return 0
    env = os.environ
    if any(env.get(key) != "true" for key in (
        "NIVON_SGS11_GCP_WRITE_APPROVED",
        "NIVON_ZERO_COST_BQ_APPROVED", "NIVON_RAW_ARCHIVE_APPROVED",
    )):
        raise PermissionError("BCB SGS11: gates de escrita/custos/RAW fechados")
    projeto, dataset, bucket = (
        env.get("NIVON_BQ_PROJECT"), env.get("NIVON_BQ_DATASET"),
        env.get("NIVON_GCS_BUCKET"),
    )
    resultado = executar_lote(
        base=a.base, projeto=projeto, dataset=dataset, bucket=bucket,
        executar=True, autorizacoes=OPERACOES,
        evidencia=env.get("NIVON_SGS11_EVIDENCIA_USO", ""), serie=a.serie)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
