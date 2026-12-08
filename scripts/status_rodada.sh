#!/usr/bin/env bash
# Resumo da última rodada, só leitura (não implanta, não coleta, não altera nada):
#   bash scripts/status_rodada.sh
# Mostra: segredos do e-mail, últimas execuções dos jobs, resultado do e-mail do boletim,
# falhas do coletor nas últimas 24 h e o que já está no BigQuery de portos/PortWatch.
set -uo pipefail
P=nivon-data
R=southamerica-east1
T="$P.nivon_raw.nivon_observacoes"
etapa() { printf '\n=== %s ===\n' "$*"; }
export PYTHONWARNINGS=ignore

etapa "Versão do clone"
git log --oneline -1

etapa "Rodada em segundo plano"
if pgrep -f "rodada_cloud_shell.sh" >/dev/null; then echo "AINDA RODANDO"; else echo "não está rodando agora"; fi
L="$HOME/NIVON_relatorios/rodada_ultima.log"
if [[ -e "$L" ]]; then
  echo "Log: $(readlink -f "$L")"
  grep -E "^=== |^-> |TERMINOU COM FALHA|^PRONTO|^E-mail:|já tem histórico|PortWatch:" "$L" | tail -n 30
  if ! pgrep -f "rodada_cloud_shell.sh" >/dev/null && ! grep -qE "^PRONTO|TERMINOU COM FALHA" "$L"; then
    echo "-- a rodada parou antes do fim; últimas linhas do log:"
    tail -n 15 "$L"
  fi
else
  echo "sem log de rodada em segundo plano (rodadas antigas só mostravam na tela)"
fi

etapa "Segredos do e-mail (só o estado, nunca o valor)"
for s in nivon-email-conta nivon-email-senha; do
  printf '%s: %s\n' "$s" "$(gcloud secrets versions describe latest --secret="$s" --project="$P" --format='value(state)' 2>/dev/null || echo AUSENTE)"
done
printf 'job nivon-boletim com e-mail montado: '
gcloud run jobs describe nivon-boletim --region="$R" --project="$P" --format=json 2>/dev/null |
  python3 -c 'import json,sys
d=json.load(sys.stdin); env=d["spec"]["template"]["spec"]["template"]["spec"]["containers"][0].get("env",[])
print("SIM" if any(e.get("name")=="NIVON_EMAIL_CONTA" for e in env) else "NAO (rodar a rodada de novo depois de cadastrar)")' 2>/dev/null || echo "?"

etapa "Últimas execuções (horário UTC; Brasília = UTC-3)"
for j in nivon-boletim nivon-coletor; do
  echo "-- $j"
  gcloud run jobs executions list --job="$j" --region="$R" --project="$P" --limit=6 \
    --format="table(metadata.name.basename(),metadata.creationTimestamp.date('%d/%m %H:%M'),status.succeededCount,status.failedCount)" 2>/dev/null
done

etapa "E-mail do boletim (últimas 24 h)"
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-boletim" AND jsonPayload.boletim.edicao:*' \
  --project="$P" --limit=3 --freshness=24h --format=json |
  python3 -c 'import json,sys
r=json.load(sys.stdin)
if not r: print("nenhuma execução do boletim nas últimas 24 h")
for x in r:
    ts=x.get("timestamp",""); b=x["jsonPayload"]["boletim"]
    st=b.get("email"); extra={"ENVIADO":"%s PDFs" % b.get("email_anexos"),"FALHA":b.get("erro_email"),"SEM_PDF":b.get("erro_pdf")}.get(st,"")
    print(ts[:16], "teste" if b.get("teste") else "do dia", "| e-mail:", st, extra or "")'

etapa "Fontes do coletor com falha (últimas 24 h)"
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-coletor" AND jsonPayload.status!="OK" AND jsonPayload.fonte:*' \
  --project="$P" --limit=20 --freshness=24h --format='value(timestamp.date("%d/%m %H:%M"),jsonPayload.fonte,jsonPayload.status,jsonPayload.motivo)' | sort -u

etapa "BigQuery: portos e PortWatch"
Q=$(bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT dataset_id, JSON_VALUE(campos,'$.serie') AS serie, COUNT(*) AS linhas, MIN(data_referencia) AS de, MAX(data_referencia) AS ate FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND (dataset_id = 'IMF_PORTWATCH_PORTOS_DIARIO' OR JSON_VALUE(campos,'$.serie') = 'secex.exportacao_porto_t') GROUP BY 1,2 ORDER BY 1,2" 2>/dev/null)
if [[ -n "$Q" ]]; then echo "$Q"; else echo "ainda nada carregado (PortWatch e exportação por porto entram nas etapas 4 e 5)"; fi
echo
echo "FIM DO STATUS (nada foi alterado)"
