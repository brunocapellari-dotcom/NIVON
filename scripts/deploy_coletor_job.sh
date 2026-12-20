#!/usr/bin/env bash
# Deploy do Cloud Run Job nivon-coletor + Cloud Scheduler.
# Agenda padrão (UTC): 06:15, 08:15, 09:15 = 03:15, 05:15, 06:15 Brasília, antes do
# boletim das 07:30; 17:15 e 23:15 mantêm PTAX/marítimo atualizados no restante do dia.
# Executar pelo DONO no Cloud Shell do projeto nivon-data, na raiz do clone,
# depois de scripts/preparar_coletor_gcp.sh. Cada fonte só roda se estiver vencida.
# Não concede IAM amplo, não cria buckets/datasets, não torna nada público.
set -euo pipefail
P=nivon-data
R=southamerica-east1
JOB=nivon-coletor
REPO="${NIVON_COLETOR_ARTIFACT_REPO:?Informe o repositório Docker EXISTENTE (Artifact Registry)}"
SA="${NIVON_COLETOR_SA:-nivon-coletor-de-dados@nivon-data.iam.gserviceaccount.com}"
DATASET="${NIVON_BQ_DATASET:-nivon_raw}"
BUCKET="${NIVON_GCS_BUCKET:-nivon-data-raw-2026}"
CRON="${NIVON_COLETOR_CRON:-15 6,8,9,17,23 * * *}"
# Boletim: 09:40 UTC = 06:40 Brasília, depois da janela de 06:15 do coletor. Todo dia:
# fim de semana/feriado regrava a edição do último dia útil (marcada como repetição).
BOLETIM_CRON="${NIVON_BOLETIM_CRON:-40 9 * * *}"
[[ "$(gcloud config get-value project 2>/dev/null)" == "$P" ]] || { echo "PROJETO_ATIVO_NAO_E_$P"; exit 3; }
[[ "$REPO" =~ ^[a-z][a-z0-9-]{1,62}$ ]] || { echo REPOSITORIO_INVALIDO; exit 3; }
[[ "$SA" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]@nivon-data\.iam\.gserviceaccount\.com$ ]] || { echo SA_INVALIDA; exit 3; }
REV=$(git rev-parse --short=12 HEAD)
[[ -z "$(git status --porcelain)" ]] || { echo ARVORE_COM_ALTERACOES_LOCAIS; exit 3; }
bq show --format=none "$P:nivon_core.saude_fontes" || { echo TABELA_SAUDE_AUSENTE; exit 3; }
# Credenciais vêm do Secret Manager (scripts/preparar_segredos_coletor.sh), nunca de env em texto.
# Só monta segredo de fonte ativa no coletor e que já existe; fonte sem credencial falha e aparece em saude_fontes.
# Cada chave é testada na própria API antes de montar (valor só via stdin, nunca em argv/log).
# Chave recusada não é montada: o adaptador USDA usa a DEMO_KEY pública (ver nivon.fontes.usda).
# ANA saiu do job em 04/12/2026 (telemetria pública, sem login): segredos ANA não são montados.
chave() { gcloud secrets versions access latest --secret="$1" --project="$P" 2>/dev/null; }
testa_usda() { chave agrobr-usda-api-key | sed 's/^/X-Api-Key: /' | curl -s -m 30 -o /dev/null \
  -w '%{http_code}' -H @- https://api.fas.usda.gov/api/esr/commodities; }
testa_eia() { chave nivon-eia-api-key | curl -q -s -m 30 -o /dev/null -w '%{http_code}' \
  -G --data-urlencode 'api_key@-' --data 'frequency=daily' --data 'data%5B0%5D=value' \
  --data 'facets%5Bseries%5D%5B%5D=RBRTE' --data 'length=1' https://api.eia.gov/v2/petroleum/pri/spt/data/; }
# Crop Progress saiu do QuickStats (chave NASS) para o ESMIS público em 10/12/2026: a chave NASS não é
# mais montada (--set-secrets abaixo substitui a lista inteira, então ela sai do job).
SEGREDOS=()
RECUSADOS=()
for par in AGROBR_USDA_API_KEY=agrobr-usda-api-key NIVON_EIA_API_KEY=nivon-eia-api-key; do
  if [[ "$(gcloud secrets versions describe latest --secret="${par#*=}" --project="$P" --format='value(state)' 2>/dev/null)" != ENABLED ]]; then
    echo "AVISO: segredo ${par#*=} sem versão habilitada; não montado"; continue
  fi
  # Teste nunca derruba o deploy (set -e): sem resposta (rede/timeout) = não verificada, monta assim mesmo.
  if [[ "${par%%=*}" == NIVON_EIA_API_KEY ]]; then codigo="$(testa_eia || true)"
  else codigo="$(testa_usda || true)"; fi
  codigo="${codigo:-000}"
  if [[ "$codigo" == 200 ]]; then SEGREDOS+=("${par}:latest"); echo "CHAVE_OK ${par#*=}"
  elif [[ "$codigo" == 000 ]]; then SEGREDOS+=("${par}:latest"); echo "AVISO: ${par#*=} não verificada (sem resposta da API); montada"
  else echo "AVISO: ${par#*=} recusada pela API (HTTP $codigo); não montada"; RECUSADOS+=("${par%%=*}"); fi
done
# Sem segredo visível (ausente ou conta de deploy sem leitura): não passa flag e o job
# mantém os segredos já montados (nunca limpa segredos do job).
ARG_SEGREDOS=()
if ((${#SEGREDOS[@]})); then ARG_SEGREDOS=(--set-secrets="$(IFS=,; echo "${SEGREDOS[*]}")")
elif ((${#RECUSADOS[@]})); then  # só tira do job a chave que a própria API acabou de recusar
  ARG_SEGREDOS=(--remove-secrets="$(IFS=,; echo "${RECUSADOS[*]}")"); fi
IMAGE="$R-docker.pkg.dev/$P/$REPO/$JOB:$REV"
gcloud builds submit . --project="$P" --region="$R" \
  --config=infra/google_cloud/cloudbuild.coletor.yaml --substitutions="_IMAGE_URI=$IMAGE"
gcloud run jobs deploy "$JOB" --project="$P" --region="$R" --image="$IMAGE" \
  --service-account="$SA" --tasks=1 --max-retries=0 --task-timeout=50m \
  --cpu=1 --memory=1Gi \
  --labels=nivon-component=coletor,managed-by=cloud-shell "${ARG_SEGREDOS[@]}" \
  --set-env-vars="NIVON_COLETOR_HABILITADO=true,NIVON_BQ_PROJECT=$P,NIVON_BQ_DATASET=$DATASET,NIVON_GCS_BUCKET=$BUCKET,NIVON_REVISAO=$REV"
# Scheduler chama a API do Cloud Run com a própria SA do job (run.invoker só neste job).
gcloud run jobs add-iam-policy-binding "$JOB" --project="$P" --region="$R" \
  --member="serviceAccount:$SA" --role=roles/run.invoker
URI="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/$JOB:run"
if gcloud scheduler jobs describe "$JOB-horario" --project="$P" --location="$R" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$JOB-horario" --project="$P" --location="$R" \
    --schedule="$CRON" --time-zone=UTC --uri="$URI" --http-method=POST --oauth-service-account-email="$SA"
else
  gcloud scheduler jobs create http "$JOB-horario" --project="$P" --location="$R" \
    --schedule="$CRON" --time-zone=UTC --uri="$URI" --http-method=POST --oauth-service-account-email="$SA"
fi
# Job nivon-boletim: mesma imagem e mesma SA (só lê nivon_raw/nivon_core e grava boletim/ no bucket privado).
BJOB=nivon-boletim
# E-mail dos PDFs (Gmail do dono, senha de app): só monta se os dois segredos existirem
# (scripts/preparar_segredos_coletor.sh NIVON_EMAIL_CONTA NIVON_EMAIL_SENHA). Sem eles o boletim sai sem e-mail.
# Crédito no fim dos relatórios (NIVON_CREDITO): texto fora do repositório público; sem ele, sai sem a linha.
segredo_ok() { [[ "$(gcloud secrets versions describe latest --secret="$1" --project="$P" --format='value(state)' 2>/dev/null)" == ENABLED ]]; }
SEG_BOLETIM=()
if segredo_ok nivon-email-conta && segredo_ok nivon-email-senha; then
  SEG_BOLETIM+=(NIVON_EMAIL_CONTA=nivon-email-conta:latest NIVON_EMAIL_SENHA=nivon-email-senha:latest)
  echo "EMAIL_BOLETIM_CONFIGURADO"
else
  echo "AVISO: e-mail do boletim não configurado (segredos nivon-email-conta/nivon-email-senha)"
fi
if segredo_ok nivon-credito; then
  SEG_BOLETIM+=(NIVON_CREDITO=nivon-credito:latest)
  echo "CREDITO_RELATORIOS_CONFIGURADO"
fi
ARG_EMAIL=()
if ((${#SEG_BOLETIM[@]})); then ARG_EMAIL=(--set-secrets="$(IFS=,; echo "${SEG_BOLETIM[*]}")"); fi
gcloud run jobs deploy "$BJOB" --project="$P" --region="$R" --image="$IMAGE" \
  --service-account="$SA" --tasks=1 --max-retries=1 --task-timeout=10m \
  --cpu=1 --memory=1Gi --command=python --args=-m,nivon.carga.edicao_boletim \
  --labels=nivon-component=boletim,managed-by=cloud-shell "${ARG_EMAIL[@]}" \
  --set-env-vars="NIVON_BOLETIM_HABILITADO=true,NIVON_BQ_PROJECT=$P,NIVON_BQ_DATASET=$DATASET,NIVON_GCS_BUCKET=$BUCKET,NIVON_REVISAO=$REV"
gcloud run jobs add-iam-policy-binding "$BJOB" --project="$P" --region="$R" \
  --member="serviceAccount:$SA" --role=roles/run.invoker
BURI="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/$BJOB:run"
if gcloud scheduler jobs describe "$BJOB-diario" --project="$P" --location="$R" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$BJOB-diario" --project="$P" --location="$R" \
    --schedule="$BOLETIM_CRON" --time-zone=UTC --uri="$BURI" --http-method=POST --oauth-service-account-email="$SA"
else
  gcloud scheduler jobs create http "$BJOB-diario" --project="$P" --location="$R" \
    --schedule="$BOLETIM_CRON" --time-zone=UTC --uri="$BURI" --http-method=POST --oauth-service-account-email="$SA"
fi
echo "BOLETIM_IMPLANTADO agenda='$BOLETIM_CRON' UTC -> gs://$BUCKET/boletim/ultimo.html"
echo "COLETOR_IMPLANTADO revisao=$REV agenda='$CRON' UTC"
echo "Primeira execucao manual: gcloud run jobs execute $JOB --region=$R --wait"
