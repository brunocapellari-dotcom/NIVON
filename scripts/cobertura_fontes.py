"""Confere o CSV de saúde usando a agenda padrão, após a tolerância de início."""
import csv
from datetime import datetime, timezone
import sys

from nivon.carga.coletor import FOLGA, FONTES, fontes_vencidas
from scripts.resumo_jobs import JOBS, prevista


def cobertura(linhas, agora):
    esperadas = {*FONTES, "boletim"}
    ultimas, falhas = {}, []
    leitor = csv.reader(linhas, strict=True)
    if next(leitor, []) != ["fonte", "status", "segundo"]:
        raise ValueError()
    for nome, status, segundo in leitor:
        if nome not in esperadas:
            continue
        inicio = datetime.fromtimestamp(int(segundo), timezone.utc)
        if nome in ultimas or inicio > agora:
            raise ValueError()
        ultimas[nome] = inicio
        if status != "OK":
            falhas.append(nome)

    def janela(job):
        cron, _, horas = JOBS[job]
        return prevista(agora - FOLGA, horas, int(cron.split()[0]))

    ausentes = sorted(esperadas - ultimas.keys())
    corte = janela("nivon-coletor")
    anteriores = [n for n in FONTES if n in ultimas and ultimas[n] < corte]
    atrasadas = fontes_vencidas(anteriores, ultimas, corte)
    if "boletim" in ultimas and ultimas["boletim"] < janela("nivon-boletim"):
        atrasadas.append("boletim")
    return ausentes, sorted(falhas), sorted(set(atrasadas) - set(falhas))


def main():
    try:
        grupos = cobertura(sys.stdin, datetime.now(timezone.utc))
    except (ValueError, OverflowError, OSError, csv.Error):
        print("CONFERIR: leitura de saúde inválida.")
        return 2
    for grupo, nomes in zip(("Ausentes", "Com alerta", "Atrasadas"), grupos):
        if nomes:
            print(f"{grupo} ({len(nomes)}): " + ", ".join(nomes[:4]))
    return 2 if grupos[0] else int(any(grupos))


if __name__ == "__main__":
    raise SystemExit(main())
