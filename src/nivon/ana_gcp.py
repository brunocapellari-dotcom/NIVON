"""ANA HidroWebService -> nivon_observacoes: cotas das 4 estações do Boletim.

Usa o cliente oficial `nivon.ana_hidrowebservice` (login SSO por header, endpoint
fixo, sem redirect) e a cadeia comum `nivon.carga.cadeia_observacoes`.
Credenciais só por ambiente (Secret Manager no Cloud Run); nunca em log.
Medição com QC ruim/suspeito é guardada com a qualidade, nunca promovida.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from nivon import ana_hidrowebservice as ana
from nivon.carga import cadeia_observacoes

DATASET = "ANA_HIDRO_TELEMETRIA_BOLETIM"
# Estações definidas na especificação do Boletim (docs/BOLETIM_ESPECIFICACAO.md).
# A API transmite horário local sem fuso; a zona é declarada por estação.
# Santarém/Itaituba (oeste do Pará) usam UTC-3 sem horário de verão, igual a America/Belem.
ESTACOES = {
    "16030000": {"nome": "Itacoatiara", "rio": "Amazonas", "zona": "America/Manaus"},
    "15400000": {"nome": "Porto Velho", "rio": "Madeira", "zona": "America/Porto_Velho"},
    "17730000": {"nome": "Itaituba", "rio": "Tapajós", "zona": "America/Belem"},
    "17900000": {"nome": "Santarém", "rio": "Tapajós", "zona": "America/Belem"},
}
SERIES = frozenset({f"ana.cota_{e}" for e in ESTACOES})  # séries do catálogo do boletim


class ErroANAGCP(ValueError):
    pass


def para_observacoes(medicoes: list[dict], *, estacao: str) -> list[dict]:
    """Converte a saída de `normalizar_adotada` no contrato de nivon_observacoes."""
    cfg = ESTACOES[estacao]
    zona = ZoneInfo(cfg["zona"])
    out = []
    for m in medicoes:
        quando = datetime.fromisoformat(m["data_hora_medicao_utc"])
        ref = quando.astimezone(zona).date().isoformat()
        out.append({
            "identidade": f"ANA|{estacao}|{m['variavel']}|{m['data_hora_medicao_utc']}",
            "referencia": ref, "competencia": ref[:7], "publicacao": None,
            "natureza": "OBSERVADO", "unidade": m["unidade"], "valor": str(m["valor"]),
            "campos": {
                # serie/entidade = id do catálogo config/fontes.yaml (lido pelo montador do boletim)
                **({"serie": f"ana.cota_{estacao}", "entidade": estacao} if m["variavel"] == "COTA_CM" else {}),
                "fonte": "ANA_HIDROWEBSERVICE", "estacao_id": estacao,
                "estacao_nome": cfg["nome"], "rio": cfg["rio"], "variavel": m["variavel"],
                "data_hora_medicao_utc": m["data_hora_medicao_utc"],
                "zona_horaria_assumida": cfg["zona"], "qualidade": m["qualidade"],
                "utilizar_para_modelo": m["utilizar_para_modelo"],
            },
        })
    return out


def executar(*, base, projeto, dataset, bucket, agora=None, transporte=None,
             credenciais=None, preflight=None, **etapas) -> dict:
    """Uma sessão SSO, uma consulta por estação; cada estação é um snapshot RAW."""
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket,
                                 checker=preflight, erro=ErroANAGCP)
    tempo = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    usuario, senha = credenciais or ana.credenciais_ambiente()
    token = ana.extrair_token(ana.efetuar_request(
        ana.construir_login(identificador=usuario, senha=senha),
        habilitar_rede=True, transporte=transporte))
    del senha
    base = Path(base)
    resultados, falhas = {}, {}
    for estacao, cfg in ESTACOES.items():
        # Data local da estação; HORA_24 cobre as últimas 24h de leituras.
        dia = tempo.astimezone(ZoneInfo(cfg["zona"])).date()
        try:
            req = ana.construir_consulta_adotada(estacao=estacao, token=token,
                                                 data_busca=dia.isoformat(), intervalo="HORA_24")
            raw = ana.efetuar_request(req, habilitar_rede=True, transporte=transporte)
            sha = hashlib.sha256(raw).hexdigest()
            medicoes = ana.normalizar_adotada(raw, estacao=estacao, zona_estacao=cfg["zona"],
                                              coletado_em=tempo.isoformat(), origem_sha256=sha)
            registros = para_observacoes(medicoes, estacao=estacao)
            if not registros:
                raise ErroANAGCP("estação sem medição nas últimas 24h")
            resultados[estacao] = cadeia_observacoes.carregar(
                base=base / estacao, projeto=projeto, dataset=dataset, bucket=bucket,
                dataset_id=DATASET, origem=req.full_url.split("?")[0], raw=raw,
                tipo="application/json", registros=registros, coletado_em=tempo,
                nome_stage=f"ana_{estacao}.jsonl", erro=ErroANAGCP, **etapas)
        except (ana.ErroANAAPI, ErroANAGCP, cadeia_observacoes.ErroCadeia) as exc:
            falhas[estacao] = str(exc)  # mensagens do cliente nunca contêm token/senha
    return {"status": "OK" if not falhas else ("PARCIAL" if resultados else "FALHA"),
            "dataset_id": DATASET, "estacoes_ok": sorted(resultados),
            "falhas": falhas, "publicacao_externa": False}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: ANA 4 estações do boletim -> nivon_observacoes")
    p.add_argument("--base", default="data/nivon/ana")
    p.add_argument("--executar", action="store_true")
    a = p.parse_args(argv)
    if not a.executar:
        print(json.dumps({"status": "PLANO_SEM_REDE", "estacoes": sorted(ESTACOES)}))
        return 0
    env = os.environ
    if env.get("NIVON_ANA_GCP_WRITE_APPROVED") != "true":
        raise PermissionError("ANA: gate de escrita fechado")
    r = executar(base=a.base, projeto=env.get("NIVON_BQ_PROJECT"),
                 dataset=env.get("NIVON_BQ_DATASET"), bucket=env.get("NIVON_GCS_BUCKET"))
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
