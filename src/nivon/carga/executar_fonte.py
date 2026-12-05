"""Executor comum dos adaptadores `nivon.fontes.*` -> nivon_observacoes.

Uma execução = um RAW combinado (envelope JSON com os bytes exatos de cada
resposta em base64 e o SHA-256 de cada uma) -> cadeia_observacoes (GCS, stage,
MERGE, readback). Falha de um pedido não descarta os demais; o código de saída
indica PARCIAL/FALHA para aparecer em saude_fontes.

Uso: python -m nivon.carga.executar_fonte --fonte mercado --base DIR --executar
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from nivon.carga import cadeia_observacoes
from nivon.fontes.base import ErroFonte, baixar

ADAPTADORES = {
    "mercado": "nivon.fontes.mercado_yahoo",
    "b3": "nivon.fontes.b3_ajustes",
    "noticias": "nivon.fontes.noticias_rss",
    "secex": "nivon.fontes.comexstat",
    "anp": "nivon.fontes.anp_lpc",
    "clima": "nivon.fontes.clima_open_meteo",
    "portos": "nivon.fontes.lineup_portos",
    "usda": "nivon.fontes.usda",
    "bcb": "nivon.fontes.bcb",
    "cepea": "nivon.fontes.cepea",
    "imea": "nivon.fontes.imea",
    "conab_boletim": "nivon.fontes.conab",
    "antt_boletim": "nivon.fontes.antt_ferrovia",
    "argentina": "nivon.fontes.argentina",
    "brent_eia": "nivon.fontes.brent_eia",
    "enso": "nivon.fontes.enso_noaa",
    "antt_mdfe": "nivon.fontes.antt_mdfe",
    "cftc": "nivon.fontes.cftc_cot",
    "anec": "nivon.fontes.anec",
    "noticias_agricolas": "nivon.fontes.noticias_agricolas",
    "ana_telemetria": "nivon.fontes.ana_telemetria",
}


def adaptador(nome: str):
    if nome not in ADAPTADORES:
        raise ErroFonte(f"fonte sem adaptador: {nome}")
    return importlib.import_module(ADAPTADORES[nome])


MAX_PEDIDOS = 200
_PARAMS_SECRETOS = {"key", "api_key", "apikey", "token", "access_token"}


def url_publica(url: str) -> str:
    """Remove da URL parâmetros de credencial antes de gravar no RAW, na origem ou em log."""
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in _PARAMS_SECRETOS]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))


def envelope(nome: str, agora: datetime, respostas: list[dict]) -> bytes:
    return json.dumps({"fonte": nome, "coletado_em": agora.isoformat(), "respostas": respostas},
                      ensure_ascii=False, sort_keys=True).encode()


def coletar(mod, *, agora: datetime, env=None, abridor=None, espera=None) -> dict:
    """Baixa e normaliza todos os pedidos. Não toca a nuvem."""
    env = os.environ if env is None else env
    respostas, registros, falhas = [], [], {}
    pedidos = mod.pedidos(agora, env)
    if not pedidos:
        raise ErroFonte("adaptador sem pedidos para hoje")
    extra = {} if espera is None else {"espera": espera}
    fila, total = list(pedidos), len(pedidos)
    pausa = getattr(mod, "PAUSA_S", 0)  # espaçamento entre pedidos ao mesmo provedor (limite de taxa)
    primeiro = True
    while fila:
        p = fila.pop(0)
        if pausa and not primeiro:
            (espera or time.sleep)(pausa)
        primeiro = False
        try:
            raw, mime = baixar(p, mod.HOSTS, abridor=abridor, **extra)
            respostas.append({"chave": p.chave, "url": url_publica(p.url), "mime": mime,
                              "sha256": hashlib.sha256(raw).hexdigest(),
                              "base64": base64.b64encode(raw).decode()})
            registros.extend(mod.normalizar(p, raw, agora))
            # Página-índice -> arquivo da edição atual (link muda a cada publicação).
            # Os novos pedidos passam pelo mesmo `baixar` (HTTPS e HOSTS do adaptador).
            novos = list(mod.seguintes(p, raw, agora)) if hasattr(mod, "seguintes") else []
            if total + len(novos) > MAX_PEDIDOS:
                raise ErroFonte(f"pedidos derivados acima do limite ({MAX_PEDIDOS})")
            fila.extend(novos)
            total += len(novos)
        except ErroFonte as exc:
            if exc.codigo == 404 and p.contexto.get("opcional"):
                continue  # ex.: contrato futuro já vencido; ausência esperada, não falha
            falhas[p.chave] = f"ErroFonte: {exc}"[:300]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            falhas[p.chave] = f"{type(exc).__name__}: {exc}"[:300]
    if hasattr(mod, "consolidar"):
        registros = mod.consolidar(registros, agora)
    return {"respostas": respostas, "registros": registros, "falhas": falhas,
            "pedidos": total}


def executar(nome: str, *, base, projeto, dataset, bucket, agora=None, env=None,
             abridor=None, preflight=None, espera=None, **etapas) -> dict:
    mod = adaptador(nome)
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket,
                                 checker=preflight, erro=ErroFonte)
    tempo = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    c = coletar(mod, agora=tempo, env=env, abridor=abridor, espera=espera)
    resultado = None
    if c["registros"]:
        resultado = cadeia_observacoes.carregar(
            base=Path(base), projeto=projeto, dataset=dataset, bucket=bucket,
            dataset_id=mod.DATASET, origem=c["respostas"][0]["url"].split("?")[0],
            raw=envelope(nome, tempo, c["respostas"]), tipo="application/json",
            registros=c["registros"], coletado_em=tempo, nome_stage=f"{nome}.jsonl",
            erro=ErroFonte, **etapas)
    if c["falhas"]:
        status = "PARCIAL" if c["respostas"] else "FALHA"
    else:
        status = "OK" if c["registros"] else "SEM_DADO_NOVO"
    return {"fonte": nome, "status": status, "dataset_id": mod.DATASET,
            "pedidos": c["pedidos"], "registros": len(c["registros"]),
            "falhas": c["falhas"], "carga": resultado, "publicacao_externa": False}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: adaptador de fonte -> nivon_observacoes")
    p.add_argument("--fonte", required=True, choices=sorted(ADAPTADORES))
    p.add_argument("--base", required=True)
    p.add_argument("--executar", action="store_true")
    a = p.parse_args(argv)
    mod = adaptador(a.fonte)
    if not a.executar:
        pedidos = mod.pedidos(datetime.now(timezone.utc), os.environ)
        print(json.dumps({"status": "PLANO_SEM_REDE", "fonte": a.fonte, "dataset_id": mod.DATASET,
                          "pedidos": [x.chave for x in pedidos]}, ensure_ascii=False))
        return 0
    env = os.environ
    if env.get("NIVON_FONTES_BOLETIM_WRITE_APPROVED") != "true":
        raise PermissionError("gate de escrita das fontes do boletim fechado")
    r = executar(a.fonte, base=a.base, projeto=env.get("NIVON_BQ_PROJECT"),
                 dataset=env.get("NIVON_BQ_DATASET"), bucket=env.get("NIVON_GCS_BUCKET"))
    # uma linha só: no Cloud Logging vira uma entrada (jsonPayload) com fonte, status e falhas juntos
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0 if r["status"] in ("OK", "SEM_DADO_NOVO") else 1


if __name__ == "__main__":
    raise SystemExit(main())
