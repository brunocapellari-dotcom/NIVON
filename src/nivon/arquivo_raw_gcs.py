"""NIVON: arquivo bruto permanente, imutável, com verificação de integridade no GCS.

Somente processo opt-in autenticado externamente por Workload Identity / ADC.
Carrega snapshots previamente registrados no ledger SQLite; proíbe upload de
arquivos que não estejam na árvore RAW permitida e não aceita URLs externas.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sqlite3
from pathlib import Path

BUCKET = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")
DATASET = re.compile(r"^[A-Z][A-Z0-9_]{2,90}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_OBJECTS = 200
MAX_BYTES = 25_000_000
PREFIX = "nivon/raw/v1"


class ErroArquivoCloud(ValueError):
    pass


def _validar_bucket(nome):
    if (not isinstance(nome, str) or not BUCKET.fullmatch(nome)
            or ".." in nome or nome.startswith("goog")):
        raise ErroArquivoCloud("bucket GCS fora do formato")
    return nome


def preparar_manifesto(*, banco, raw_dir, bucket, limite=MAX_OBJECTS,
                       fonte_dataset=None, snapshot_ids=None):
    """Valida todos os objetos sem abrir cliente Google nem conexão de rede."""
    _validar_bucket(bucket)
    if fonte_dataset is not None and (not isinstance(fonte_dataset,str)
                                      or not DATASET.fullmatch(fonte_dataset)):
        raise ErroArquivoCloud("fonte_dataset inválido")
    if snapshot_ids is not None:
        if (not isinstance(snapshot_ids,(list,tuple,frozenset)) or
                not 1 <= len(snapshot_ids) <= MAX_OBJECTS or
                len(set(snapshot_ids)) != len(snapshot_ids) or
                not all(isinstance(x,str) and SHA.fullmatch(x) for x in snapshot_ids)):
            raise ErroArquivoCloud("snapshot_ids fora do contrato")
    if type(limite) is not int or not 1 <= limite <= MAX_OBJECTS:
        raise ErroArquivoCloud("limite de objetos invalido")
    path = Path(banco)
    root = Path(raw_dir)
    if path.is_symlink() or not path.is_file() or root.is_symlink() or not root.is_dir():
        raise ErroArquivoCloud("SQLite/RAW inexistente ou symlink")
    base = root.resolve(strict=True)
    db = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        sql = """SELECT dataset_id, snapshot_id, sha256, coletado_em,
                         content_type, tamanho, arquivo, url_publica FROM snapshots
                         WHERE (? IS NULL OR dataset_id=?)"""
        args = [fonte_dataset, fonte_dataset]
        if snapshot_ids is not None:
            sql += " AND snapshot_id IN (" + ",".join("?" for _ in snapshot_ids) + ")"
            args.extend(snapshot_ids)
        sql += " ORDER BY dataset_id, sha256"
        registros = db.execute(sql, args).fetchall()
        if snapshot_ids is not None and len(registros) != len(snapshot_ids):
            raise ErroArquivoCloud("um ou mais snapshots selecionados inexistentes")
    finally:
        db.close()
    if not registros or len(registros) > limite:
        raise ErroArquivoCloud("manifesto vazio ou acima do limite")
    itens = []
    for ds, sid, sha, dt, mime, tamanho, arq, uri in registros:
        if (not isinstance(ds, str) or not DATASET.fullmatch(ds) or
                not all(isinstance(v,str) and SHA.fullmatch(v) for v in (sid, sha))):
            raise ErroArquivoCloud("identidade de snapshot invalida")
        nome = Path(arq)
        if nome.is_symlink() or not nome.is_file():
            raise ErroArquivoCloud("RAW ausente ou symlink")
        resolved = nome.resolve(strict=True)
        if resolved.parent != base / ds or resolved.name != sha + ".raw":
            raise ErroArquivoCloud("caminho RAW difere do hash/dataset")
        if type(tamanho) is not int or not 1 <= tamanho <= MAX_BYTES or resolved.stat().st_size != tamanho:
            raise ErroArquivoCloud("tamanho de RAW invalido")
        digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
        if digest != sha:
            raise ErroArquivoCloud("arquivo RAW alterado/corrompido")
        if (not isinstance(uri,str) or not uri.startswith("https://") or
                any(x in uri for x in ("@", "#", "\r", "\n"))):
            raise ErroArquivoCloud("origem do snapshot invalida")
        if not isinstance(dt,str) or len(dt)>45:
            raise ErroArquivoCloud("timestamp de coleta invalido")
        if mime not in ("text/html","text/csv","application/json","application/octet-stream","application/vnd.ms-excel"):
            raise ErroArquivoCloud("MIME de arquivo invalido")
        itens.append({
            "dataset": ds, "snapshot_id": sid, "sha256": sha,
            "coletado_em": dt, "content_type": mime,
            "bytes": tamanho, "arquivo_local": str(resolved),
            "origem": uri,
            "objeto": f"{PREFIX}/{ds}/{sha}.raw",
        })
    return {"bucket":bucket, "objetos":itens, "quantidade":len(itens),
            "bytes_total":sum(x["bytes"] for x in itens), "executado":False}


def _mesmo_objeto(blob, item) -> bool:
    """Objeto do bucket é exatamente o RAW do manifesto (o MD5 do GCS é conferido quando existe)."""
    meta = blob.metadata
    if (blob.size != item["bytes"] or not isinstance(meta, dict) or meta.get("sha256") != item["sha256"]
            or meta.get("snapshot_id") != item["snapshot_id"]):
        return False
    md5 = getattr(blob, "md5_hash", None)
    if isinstance(md5, str):
        bruto = Path(item["arquivo_local"]).read_bytes()
        local = base64.b64encode(hashlib.md5(bruto, usedforsecurity=False).digest()).decode()
        return md5 == local
    return True


def arquivar_gcs(*, banco, raw_dir, bucket, executar=False, client=None,
                 fonte_dataset=None, snapshot_ids=None):
    manifest = preparar_manifesto(banco=banco, raw_dir=raw_dir, bucket=bucket,
                                   fonte_dataset=fonte_dataset,
                                   snapshot_ids=snapshot_ids)
    if executar is not True:
        raise PermissionError("UPLOAD_GCS_RAW_OFF")
    if client is None:
        try:
            from google.cloud import storage
        except ImportError as exc:
            raise RuntimeError("instale o extra nivon[gcp] para armazenamento") from exc
        client = storage.Client()
    recipiente = client.bucket(bucket)
    novos = 0
    ja_existiam = 0
    for item in manifest["objetos"]:
        blob = recipiente.blob(item["objeto"])
        esperado = {"sha256":item["sha256"],"snapshot_id":item["snapshot_id"],
                    "dataset_id":item["dataset"],"coletado_em":item["coletado_em"],
                    "origem":item["origem"]}
        existe = recipiente.get_blob(item["objeto"])
        if existe is not None:
            if not _mesmo_objeto(existe, item):
                raise ErroArquivoCloud("objeto existente diverge do SHA/tamanho")
            ja_existiam += 1
            continue
        blob.metadata = esperado
        try:
            blob.upload_from_filename(item["arquivo_local"],
                content_type=item["content_type"], if_generation_match=0,
                checksum="crc32c", timeout=90)
            novos += 1
        except Exception as exc:
            # A biblioteca repete o envio quando a resposta se perde; a repetição recebe 412
            # (if_generation_match=0) porque o 1º envio já criou o objeto. Só conta como gravado
            # se o objeto no bucket for este RAW (tamanho, MD5, SHA e snapshot); qualquer outra
            # coisa, inclusive corrida com terceiro, continua fail-closed e nada é sobrescrito.
            try:
                depois = recipiente.get_blob(item["objeto"])
            except Exception:  # noqa: BLE001 - sem confirmação o envio segue como falha (abaixo)
                depois = None
            if depois is not None and _mesmo_objeto(depois, item):
                novos += 1
                continue
            raise ErroArquivoCloud(
                "falha GCS ao gravar RAW imutavel; verificar permisos/custo/rede"
            ) from exc
    return {"bucket":bucket,"objetos_verificados":manifest["quantidade"],
            "novos":novos,"ja_existiam":ja_existiam,
            "bytes_totais":manifest["bytes_total"],
            "armazenamento":"GCS_RAW_SHA256","executado":True,
            "bigquery_executado":False}


def main(argv=None):
    p=argparse.ArgumentParser(description="Arquivar RAW do NIVON no GCS (opt-in)")
    p.add_argument("--banco", required=True)
    p.add_argument("--raw-dir", required=True)
    p.add_argument("--bucket", required=True)
    p.add_argument("--executar",action="store_true")
    args=p.parse_args(argv)
    if args.executar:
        output=arquivar_gcs(banco=args.banco,raw_dir=args.raw_dir,bucket=args.bucket,
                           executar=True)
    else:
        output=preparar_manifesto(banco=args.banco,raw_dir=args.raw_dir,bucket=args.bucket)
        output={"bucket":output["bucket"],
                "quantidade":output["quantidade"],
                "bytes_total":output["bytes_total"],
                "executado":False}
    print(json.dumps(output,ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
