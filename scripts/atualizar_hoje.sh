#!/usr/bin/env bash
# Atualização rápida pelo DONO no Cloud Shell (raiz do clone ~/NIVON), sem a rodada completa:
#   1. implanta coletor + boletim com o código atual (scripts/deploy_coletor_job.sh);
#   2. coleta já, ignorando o intervalo, as fontes que mudaram (Conab, CEPEA, B3, boletim IMEA);
#   3. carrega os ajustes B3 dos últimos 30 dias e o histórico semanal da Conab (só se ainda faltar);
#   4. gera de novo a edição de hoje e reenvia o e-mail.
# Variáveis da coleta valem só para a execução (--update-env-vars/--args do "jobs execute"); o job não muda.
# Nada aqui concede IAM, cria bucket/dataset ou torna arquivo público.
set -euo pipefail
P=nivon-data
R=southamerica-east1
T="$P.nivon_raw.nivon_observacoes"
export NIVON_COLETOR_ARTIFACT_REPO="${NIVON_COLETOR_ARTIFACT_REPO:-nivon}"
etapa() { printf '\n=== %s ===\n' "$*"; }

etapa "1/4 Implantando coletor e boletim (versão $(git rev-parse --short HEAD))"
bash scripts/deploy_coletor_job.sh

etapa "2/4 Coletando Conab, CEPEA, B3 e boletim IMEA"
gcloud run jobs execute nivon-coletor --region="$R" --wait --format=none \
  "--update-env-vars=^@^NIVON_COLETOR_FONTES=conab_boletim,cepea,b3,imea_boletim" \
  --args=python,-m,nivon.carga.coletor,--forcar || echo "AVISO: alguma fonte falhou; o boletim sai com o que foi coletado"

etapa "3/4 Históricos: ajustes B3 das últimas semanas e progresso semanal da Conab"
for k in 3 2 1 0; do  # uma semana por execução (download lento a partir da nuvem; teto do job 50 min)
  gcloud run jobs execute nivon-coletor --region="$R" --wait --format=none \
    "--update-env-vars=^@^NIVON_COLETOR_FONTES=b3@NIVON_HISTORICO_DESDE=$(date -d "$(( k * 7 + 7 )) days ago" +%F)@NIVON_HISTORICO_ATE=$(date -d "$(( k * 7 + 1 )) days ago" +%F)" \
    || echo "AVISO: histórico da B3 falhou nesta semana; a variação volta com as coletas diárias"
done
s="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= '2021-01-01' AND JSON_VALUE(campos,'$.serie') = 'conab.progresso_safra' AND JSON_VALUE(campos,'$.entidade') = 'soja|semeadura|amostra_nacional'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
if (( ${s:-0} >= 60 )); then echo "presente ($s semanas de soja)"
else
  echo "$s semanas de soja; carregando desde 2021 (~10 min)"
  gcloud run jobs execute nivon-coletor --region="$R" --wait --format=none \
    "--update-env-vars=^@^NIVON_COLETOR_FONTES=conab_boletim@NIVON_HISTORICO_DESDE=2021-06-01@NIVON_HISTORICO_ATE=$(date +%F)" \
    || echo "AVISO: histórico da Conab falhou; o Plantio e Colheita sai só com os mapas"
fi

etapa "Falhas parciais desta atualização (para diagnóstico; nenhum segredo é registrado nos logs)"
gcloud logging read "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"nivon-coletor\" AND jsonPayload.falhas:*" \
  --project="$P" --freshness=1h --limit=10 --format="value(jsonPayload.fonte,jsonPayload.status,jsonPayload.falhas)" || true

etapa "4/4 Gerando a edição de hoje (o e-mail chega de novo)"
gcloud run jobs execute nivon-boletim --region="$R" --wait --format=none
echo "PRONTO"
