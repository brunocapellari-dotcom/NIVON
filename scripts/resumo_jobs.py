"""Somente leitura. Compara os horários padrão do deploy e a revisão esperada (12 hex)."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import re
import subprocess

P, R = "nivon-data", "southamerica-east1"
JOBS = {"nivon-coletor": ("15 6,8,9,17,23 * * *", "horario", (6, 8, 9, 17, 23)),
        "nivon-boletim": ("40 9 * * *", "diario", (9,))}


def alvo(job):
    return f"https://run.googleapis.com/v2/projects/{P}/locations/{R}/jobs/{job}:run"


def consulta(*args):
    r = subprocess.run(["gcloud", *args, "--project=" + P, "--quiet"], capture_output=True,
                       text=True, check=True, timeout=25, stdin=subprocess.DEVNULL)
    return json.loads(r.stdout)


def ler(job):
    agenda = consulta("scheduler", "jobs", "describe", job + "-" + JOBS[job][1], "--location=" + R,
                      "--format=json(state,schedule,timeZone,httpTarget.uri,httpTarget.httpMethod)")
    atual = consulta("run", "jobs", "describe", job, "--region=" + R,
                     "--format=json(spec.template.spec.template.spec.containers[].env)")
    execucoes = consulta("run", "jobs", "executions", "list", "--job=" + job, "--region=" + R,
                         "--limit=1", "--sort-by=~metadata.creationTimestamp",
                         "--format=json(metadata.creationTimestamp,status.conditions,spec.containers[].env)")
    return agenda, atual, execucoes


def prevista(agora, horas, minuto):
    return max(t for dia in (0, 1) for h in horas
               if (t := agora.replace(hour=h, minute=minuto, second=0, microsecond=0)
                   - timedelta(days=dia)) <= agora)


def revisao(spec):
    for c in spec.get("containers", []):
        for e in c.get("env", []):
            if e.get("name") == "NIVON_REVISAO" and re.fullmatch("[0-9a-f]{12}", e.get("value", "")):
                return e["value"]
    return "?"


def resumo(agora, esperada, obter):
    linhas = [f"NIVON {agora:%d/%m %H:%M} UTC | alvo {esperada}"]
    codigo = 0
    for job, (cron, _, horas) in JOBS.items():
        nome = job.removeprefix("nivon-").upper()
        try:
            a, i, execucoes = obter(job)
            destino = a.get("httpTarget", {})
            ativa = (a.get("state") == "ENABLED" and a.get("schedule") == cron
                     and a.get("timeZone") == "UTC" and destino.get("uri") == alvo(job)
                     and destino.get("httpMethod") == "POST")
            rev = revisao(i["spec"]["template"]["spec"]["template"]["spec"])
            linhas.append(f"{nome} agenda {'OK' if ativa else 'CONFERIR'} | job {rev}")
            if not isinstance(execucoes, list):
                raise ValueError()
            if not execucoes:
                linhas.append("  SEM EXECUCAO")
                codigo = max(codigo, 1)
                continue
            exe = execucoes[0]
            inicio = datetime.fromisoformat(exe["metadata"]["creationTimestamp"].replace("Z", "+00:00"))
            if inicio.tzinfo is None:
                raise ValueError()
            inicio = inicio.astimezone(timezone.utc)
            ultima = prevista(agora, horas, int(cron.split()[0]))
            cond = exe.get("status", {}).get("conditions", [])
            fim = next((x.get("status") for x in cond if x.get("type") == "Completed"), None)
            estado = {"True": "OK", "False": "FALHA"}.get(str(fim), "PENDENTE")
            recente = ultima <= inicio <= agora
            versao = revisao(exe.get("spec", {}))
            linhas.append(f"  {inicio:%d/%m %H:%M} {estado} | exec {versao}")
            if not recente:
                linhas.append(f"  CONFERIR HORARIO previsto {ultima:%d/%m %H:%M}")
            if not (ativa and recente and estado == "OK" and rev == versao == esperada):
                codigo = max(codigo, 1)
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError, KeyError, TypeError):
            linhas.append(f"{nome} CONSULTA INDISPONIVEL")
            codigo = 2
    linhas.append(("JOBS COMPATIVEIS", "CONFERIR JOBS", "LEITURA INCOMPLETA")[codigo])
    linhas.append("Fontes e entrega do e-mail fora deste teste.")
    return linhas, codigo


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("revisao")
    args = cli.parse_args()
    if not re.fullmatch("[0-9a-f]{12}", args.revisao):
        cli.error("use 12 caracteres hexadecimais da revisão")
    linhas, codigo = resumo(datetime.now(timezone.utc), args.revisao, ler)
    print(*linhas, sep="\n")
    raise SystemExit(codigo)
