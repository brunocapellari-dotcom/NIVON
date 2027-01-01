"""Cloud Run Job `nivon-coletor`: executa as fontes e grava a saúde no BigQuery.

Uma fonte que falha não impede as demais; o job termina com código 1 se
qualquer fonte falhou (ou se a saúde de alguma não pôde ser gravada), para o
Cloud Run registrar a execução como falha. A saúde de cada fonte é gravada logo
que ela termina, para sobreviver a timeout/morte do job no meio da execução.
Fail-closed: sem NIVON_COLETOR_HABILITADO=true nada é executado.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from nivon.carga.registro_fontes import FONTES, Contexto

TABELA_SAUDE = "nivon_core.saude_fontes"
TIMEOUT_ETAPA_S = 900
SAIDA_HISTORICO_PARCIAL = 75
PROJETO_ESPERADO = "nivon-data"
EXECUCAO = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
# Início das execuções varia alguns minutos; sem folga, 11:15 -> 17:15 pularia a fonte de 6 h.
FOLGA = timedelta(minutes=30)


def ultimas_execucoes_ok(projeto, *, cliente=None, sdk=None):
    """Início da última execução OK por fonte (8 dias de partição, no máximo 100 MB)."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    sql = (f"SELECT fonte, MAX(inicio) AS ultima FROM `{projeto}.{TABELA_SAUDE}` "
           "WHERE status = 'OK' AND DATE(inicio) >= DATE_SUB(CURRENT_DATE(), INTERVAL 8 DAY) "
           "AND inicio <= CURRENT_TIMESTAMP() GROUP BY fonte")
    cfg = sdk.QueryJobConfig(maximum_bytes_billed=100_000_000)
    return {linha["fonte"]: linha["ultima"] for linha in cliente.query(sql, job_config=cfg).result()}


def fontes_vencidas(nomes, ultimas, agora):
    """Fonte sem execução OK conhecida é sempre vencida."""
    vencidas = []
    for nome in nomes:
        ultima = ultimas.get(nome)
        if ultima is None or ultima > agora or agora - ultima >= FONTES[nome].intervalo - FOLGA:
            vencidas.append(nome)
    return vencidas


def executar_fonte(fonte, ctx, *, runner=subprocess.run, relogio=time.monotonic,
                   agora=lambda: datetime.now(timezone.utc)):
    """Roda as etapas em ordem e para na primeira falha. Não guarda stdout."""
    inicio, t0 = agora(), relogio()
    env = {**os.environ, **fonte.env, "PYTHONPATH": os.pathsep.join(
        filter(None, [str(Path.cwd()), str(Path.cwd() / "src"), os.environ.get("PYTHONPATH")]))}
    status, etapa_falha, codigo = "OK", None, 0
    motivo = None
    for n, cmd in enumerate(fonte.etapas(ctx), 1):
        modulo = cmd[2] if len(cmd) > 2 else cmd[0]
        print(json.dumps({"fonte": fonte.nome, "etapa": n, "modulo": modulo}), flush=True)
        arquivo_conab = fonte.nome == "conab" and modulo == "nivon.conab_gcs_archive"
        adaptador = modulo == "nivon.carga.executar_fonte"
        aceita_motivo = adaptador or modulo == "nivon.antt_gcp_pipeline"
        if aceita_motivo:
            arquivo = ctx.trabalho / f"motivo-{uuid4().hex}"
            cmd = [*cmd, "--arquivo-motivo", str(arquivo)]
        opcoes = {"stdout": subprocess.PIPE} if arquivo_conab else {}
        try:
            r = runner(cmd, env=env, timeout=TIMEOUT_ETAPA_S, check=False, **opcoes)
            codigo = r.returncode
        except subprocess.TimeoutExpired:
            codigo, motivo = 124, "tempo esgotado"
        if codigo != 0:
            if codigo == SAIDA_HISTORICO_PARCIAL and (adaptador or fonte.nome == "historico_informado"):
                status = "PARCIAL"
            else:
                status, etapa_falha = "FALHA", f"{n}:{modulo}"
            if aceita_motivo and not motivo:
                try:
                    motivo = arquivo.read_text(encoding="utf-8").strip()
                except (OSError, UnicodeError):
                    pass
            break
        if arquivo_conab:
            # O stage exige pelo menos um registro elegível.
            try:
                resultado = json.loads(r.stdout)
            except (ValueError, TypeError):
                resultado = None
            estado = resultado.get("status") if isinstance(resultado, dict) else None
            if estado not in ("SEM_DADO_NOVO", "RAW_CONAB_IMUTAVEL_GCS_COM_READBACK"):
                status, etapa_falha, codigo = "FALHA", f"{n}:{modulo}", 1
                break
            print(json.dumps(resultado, ensure_ascii=False), flush=True)
            if estado == "SEM_DADO_NOVO":
                break
    if codigo and not motivo:
        motivo = f"{n}:{modulo} (código {codigo})"
    return {"fonte": fonte.nome, "status": status, "motivo": motivo, "etapa_falha": etapa_falha,
            "codigo_saida": codigo, "inicio": inicio.isoformat(), "fim": agora().isoformat(),
            "duracao_s": round(relogio() - t0, 3)}


def registrar_saude(resultados, *, execucao_id, revisao, projeto, cliente=None, sdk=None):
    """MERGE por (execucao_id, fonte): reexecutar a mesma execução não duplica."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    tabela = f"`{projeto}.{TABELA_SAUDE}`"
    sql = (f"MERGE {tabela} T USING (SELECT @execucao_id execucao_id, @fonte fonte) S "
           "ON T.execucao_id = S.execucao_id AND T.fonte = S.fonte "
           "AND DATE(T.inicio) = DATE(TIMESTAMP(@inicio)) "
           "WHEN MATCHED THEN UPDATE SET status=@status, etapa_falha=@etapa_falha, "
           "codigo_saida=@codigo_saida, fim=TIMESTAMP(@fim), duracao_s=@duracao_s, "
           "{atualizar}registrado_em=CURRENT_TIMESTAMP() "
           "WHEN NOT MATCHED THEN INSERT (execucao_id, fonte, status, etapa_falha, codigo_saida, "
           "inicio, fim, duracao_s, revisao, registrado_em{coluna}) VALUES (@execucao_id, @fonte, @status, "
           "@etapa_falha, @codigo_saida, TIMESTAMP(@inicio), TIMESTAMP(@fim), @duracao_s, "
           "@revisao, CURRENT_TIMESTAMP(){valor})")
    com_motivo = sql.format(atualizar="motivo=@motivo, ", coluna=", motivo", valor=", @motivo")
    sem_motivo = sql.format(atualizar="", coluna="", valor="")
    P = sdk.ScalarQueryParameter
    for r in resultados:
        params = [P("execucao_id", "STRING", execucao_id), P("fonte", "STRING", r["fonte"]),
                  P("status", "STRING", r["status"]), P("etapa_falha", "STRING", r["etapa_falha"]),
                  P("codigo_saida", "INT64", r["codigo_saida"]),
                  P("inicio", "STRING", r["inicio"]), P("fim", "STRING", r["fim"]),
                  P("duracao_s", "FLOAT64", r["duracao_s"]), P("revisao", "STRING", revisao)]
        try:
            cfg = sdk.QueryJobConfig(query_parameters=params + [P("motivo", "STRING", r.get("motivo"))],
                                     maximum_bytes_billed=100_000_000)
            cliente.query(com_motivo, job_config=cfg).result()
        except Exception as exc:
            # O MERGE idempotente também funciona antes da migração da tabela.
            print(json.dumps({"aviso": "MOTIVO_NAO_REGISTRADO", "fonte": r["fonte"],
                              "erro": type(exc).__name__}), flush=True)
            cfg = sdk.QueryJobConfig(query_parameters=params, maximum_bytes_billed=100_000_000)
            cliente.query(sem_motivo, job_config=cfg).result()
    return len(resultados)


def main(argv=None, *, env=None, runner=subprocess.run, registrar=registrar_saude,
         consultar_ultimas=ultimas_execucoes_ok, agora=lambda: datetime.now(timezone.utc)):
    env = os.environ if env is None else env
    p = argparse.ArgumentParser(description="NIVON coletor (Cloud Run Job)")
    p.add_argument("--fontes", default=env.get("NIVON_COLETOR_FONTES"))
    p.add_argument("--plano", action="store_true", help="só lista as etapas, sem rede")
    p.add_argument("--forcar", action="store_true", help="ignora o intervalo de cada fonte")
    a = p.parse_args(argv)
    historico = bool(env.get("NIVON_HISTORICO_DESDE"))
    if historico and a.fontes is None:
        # carga histórica é pontual: fontes sempre explícitas, nunca o coletor inteiro
        raise SystemExit("HISTORICO_EXIGE_FONTES: defina NIVON_COLETOR_FONTES ou --fontes")
    if a.fontes is None:
        a.fontes = ",".join(FONTES)
    nomes = [f.strip() for f in a.fontes.split(",") if f.strip()]
    if not nomes or len(set(nomes)) != len(nomes) or any(n not in FONTES for n in nomes):
        raise SystemExit("FONTES_INVALIDAS:" + a.fontes)
    projeto = env.get("NIVON_BQ_PROJECT", "")
    dataset, bucket = env.get("NIVON_BQ_DATASET", ""), env.get("NIVON_GCS_BUCKET", "")
    with tempfile.TemporaryDirectory(prefix="nivon-coletor-") as tmp:
        ctx = Contexto(projeto, dataset, bucket, Path(tmp), datetime.now(timezone.utc).year)
        if a.plano:
            for n in nomes:
                print(json.dumps({"fonte": n, "etapas": [c[2:] for c in FONTES[n].etapas(ctx)]},
                                 default=str))
            return 0
        if env.get("NIVON_COLETOR_HABILITADO") != "true":
            print("COLETOR_NAO_HABILITADO: defina NIVON_COLETOR_HABILITADO=true no job")
            return 3
        if projeto != PROJETO_ESPERADO or not dataset or not bucket:
            print("DESTINO_INVALIDO: NIVON_BQ_PROJECT/NIVON_BQ_DATASET/NIVON_GCS_BUCKET")
            return 3
        execucao_id = env.get("CLOUD_RUN_EXECUTION") or datetime.now(timezone.utc).strftime(
            "local-%Y%m%dT%H%M%SZ")
        if not EXECUCAO.fullmatch(execucao_id):
            return 3
        vencidas = nomes
        if historico:
            print(json.dumps({"carga_historica": {"desde": env.get("NIVON_HISTORICO_DESDE"),
                                                  "ate": env.get("NIVON_HISTORICO_ATE"), "fontes": nomes}}))
        if not (a.forcar or historico):  # carga histórica ignora o intervalo da fonte
            try:
                vencidas = fontes_vencidas(nomes, consultar_ultimas(projeto), agora())
            except Exception as exc:  # consulta indisponível nunca bloqueia a coleta
                print(json.dumps({"aviso": "SAUDE_INDISPONIVEL_RODANDO_TODAS",
                                  "erro": type(exc).__name__}))
        print(json.dumps({"puladas_nao_vencidas": [n for n in nomes if n not in vencidas]}))
        revisao = env.get("NIVON_REVISAO", "desconhecida")
        resultados, saude_falhou = [], []
        for n in vencidas:
            r = executar_fonte(FONTES[n], ctx, runner=runner)
            # A carga de outra competência não comprova atualização da série diária.
            if historico:
                r["fonte"] = "historico:" + n
            resultados.append({k: v for k, v in r.items() if k != "motivo"})
            # Grava a saúde assim que a fonte termina: se o job estourar o task-timeout ou
            # morrer no meio, as fontes já concluídas ficam registradas. MERGE idempotente.
            try:
                registrar([r], execucao_id=execucao_id, revisao=revisao, projeto=projeto)
            except Exception as exc:  # falha ao gravar a saúde não derruba as demais fontes
                saude_falhou.append(n)
                print(json.dumps({"aviso": "SAUDE_NAO_REGISTRADA", "fonte": n,
                                  "erro": type(exc).__name__}), flush=True)
        if not resultados:
            return 0
    print(json.dumps({"execucao_id": execucao_id, "resultados": resultados,
                      "saude_nao_registrada": saude_falhou}))
    return 0 if all(r["status"] == "OK" for r in resultados) and not saude_falhou else 1


if __name__ == "__main__":
    sys.exit(main())
