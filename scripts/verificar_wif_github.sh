#!/usr/bin/env bash
# NIVON: verificação SOMENTE LEITURA do Workload Identity Federation do GitHub.
# Executar pelo dono no Cloud Shell. Não cria, não altera e não concede nada:
# se a condição do provedor não restringir repositório + main, para e pede revisão humana.
set -euo pipefail

PROJECT="nivon-data"
POOL="nivon-github"
PROVIDER="github-actions"
SA_NAME="nivon-coletor-de-dados"
SA_EMAIL="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"
REPO="brunocapellari-dotcom/NIVON"

command -v gcloud >/dev/null || { echo 'FALTA_GCLOUD'; exit 3; }
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
[[ -n "$PROJECT_NUMBER" ]] || { echo 'PROJETO_GCP_NAO_VERIFICADO'; exit 3; }

# Nunca criar outra SA nem outro WIF: ausência é erro para revisão humana.
gcloud iam service-accounts describe "$SA_EMAIL" --project "$PROJECT" >/dev/null 2>&1 ||
  { echo 'SERVICE_ACCOUNT_EXISTENTE_AUSENTE; revisar IAM, sem criar identidade paralela'; exit 3; }
gcloud iam workload-identity-pools describe "$POOL" --location=global --project "$PROJECT" >/dev/null 2>&1 ||
  { echo 'POOL_EXISTENTE_AUSENTE; nao criar outro WIF'; exit 3; }
EXISTING="$(gcloud iam workload-identity-pools providers describe "$PROVIDER" \
  --workload-identity-pool="$POOL" --location=global --project="$PROJECT" \
  --format='value(attributeCondition)')" || {
    echo 'PROVEDOR_EXISTENTE_AUSENTE; nao criar outro WIF'; exit 3;
  }
# Não alargar a condição nem conceder novo Workload Identity User.
[[ "$EXISTING" == *"assertion.repository"* &&
   "$EXISTING" == *"$REPO"* &&
   "$EXISTING" == *"assertion.ref"* &&
   "$EXISTING" == *"refs/heads/main"* ]] ||
  { echo 'PROVEDOR_EXISTENTE_SEM_ESCOPO_VERIFICAVEL: revisar WIF'; exit 3; }

WIF_NAME="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL}/providers/${PROVIDER}"
echo 'WIF_ESCOPO_REPO_E_MAIN_OK'
echo "NIVON_GCP_PROVIDER=$WIF_NAME"
echo "NIVON_GCP_SERVICE_ACCOUNT=$SA_EMAIL"
