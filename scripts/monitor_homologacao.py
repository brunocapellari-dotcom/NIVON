"""Conferência parcial de logs de um dia fechado. Não dispara jobs nem mensagens."""
import argparse
from datetime import date, datetime, timedelta
import json
import subprocess
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")
MAXIMO = 5000


def consultar(dia):
    inicio = datetime.combine(dia, datetime.min.time(), FUSO)
    fim = inicio + timedelta(days=1)
    filtro = ('resource.type="cloud_run_job" '
              'AND (resource.labels.job_name="nivon-coletor" OR resource.labels.job_name="nivon-boletim") '
              f'AND timestamp>="{inicio.isoformat()}" AND timestamp<"{fim.isoformat()}" '
              'AND (severity>=ERROR OR jsonPayload.fonte:* OR jsonPayload.boletim.edicao:*)')
    campos = ('resource.labels.job_name,severity,jsonPayload.fonte,jsonPayload.status,'
              'jsonPayload.boletim.edicao,jsonPayload.boletim.teste,jsonPayload.boletim.email,'
              'jsonPayload.boletim.email_anexos')
    r = subprocess.run(['gcloud', 'logging', 'read', filtro, '--project=nivon-data', '--quiet',
                        f'--limit={MAXIMO}', f'--format=json({campos})'],
                       capture_output=True, text=True, check=True, timeout=90)
    return json.loads(r.stdout)


def avaliar(eventos, esperadas, boletim, dia):
    if not isinstance(eventos, list) or len(eventos) >= MAXIMO:
        raise ValueError('leitura incompleta')
    ok, falhas = set(), set()
    erros = envios = 0
    for evento in eventos:
        job = evento['resource']['labels']['job_name']
        if evento.get('severity') in ('ERROR', 'CRITICAL', 'ALERT', 'EMERGENCY'):
            erros += 1
        dados = evento.get('jsonPayload', {})
        if job == 'nivon-coletor' and dados.get('fonte'):
            fonte = dados['fonte']
            if dados.get('status') == 'OK':
                ok.add(fonte)
            else:
                falhas.add(fonte)
        if job == 'nivon-boletim' and 'boletim' in dados:
            b = dados['boletim']
            if b.get('teste') is True:
                continue
            if (b.get('teste') is False and b.get('edicao') == dia.isoformat()
                    and dados.get('status') == 'OK' and b.get('email') == 'ENVIADO'
                    and type(b.get('email_anexos')) is int and b['email_anexos'] > 0):
                envios += 1
            else:
                erros += 1
    ausentes = esperadas - ok
    pendente = bool(ausentes or falhas or erros or envios != int(boletim))
    return dict(estado='CONFERIR' if pendente else 'LOGS_COMPATIVEIS',
                fontes_ausentes=sorted(ausentes), fontes_com_alerta=len(falhas),
                erros=erros, envios_com_anexo=envios,
                responsaveis=sorted(({'diagnosticador-coletas'} if ausentes or falhas else set())
                                    | ({'engenheiro-infra'} if erros else set())
                                    | ({'revisor-relatorio'} if envios != int(boletim) else set())))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('dia', type=date.fromisoformat)
    cli.add_argument('--fonte', action='append', required=True, help='ID devido no dia. Repita para cada fonte.')
    cli.add_argument('--boletim', choices=['sim', 'nao'], required=True)
    args = cli.parse_args()
    if args.dia >= datetime.now(FUSO).date() or any(not f.strip() for f in args.fonte):
        cli.error('informe um dia encerrado e as fontes esperadas')
    try:
        resultado = avaliar(consultar(args.dia), set(args.fonte), args.boletim == 'sim', args.dia)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps(dict(dia=str(args.dia), estado='BLOQUEADO', motivo=type(exc).__name__,
                              responsaveis=['engenheiro-infra'])))
        return 2
    print(json.dumps(dict(dia=str(args.dia), **resultado)))
    return int(resultado['estado'] != 'LOGS_COMPATIVEIS')


if __name__ == '__main__':
    raise SystemExit(main())
