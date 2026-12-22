#!/usr/bin/env bash
set -euo pipefail

projeto=nivon-data
regiao=southamerica-east1
repo=brunocapellari-dotcom/NIVON
conta=nivon-publicador@nivon-data.iam.gserviceaccount.com
executor=nivon-coletor-de-dados@nivon-data.iam.gserviceaccount.com
membro="serviceAccount:$conta"

parar() { printf '%s\n' "$1" >&2; exit 1; }

printf '%s\n' "Verificar projeto, WIF e aprovação em producao antes de qualquer alteração." \
  "Criar $conta se necessário e permitir acesso pelo ambiente producao." \
  "Conceder escrita em nivon, leitura Cloud Run, atualização dos dois jobs e uso de $executor."
[[ $(gcloud config get-value project) == "$projeto" ]] || parar "Selecione nivon-data."
numero=$(gcloud projects describe "$projeto" --format='value(projectNumber)')
[[ $numero =~ ^[0-9]+$ ]] || parar "Número de projeto inválido."
pool="projects/$numero/locations/global/workloadIdentityPools/nivon-github"
gcloud iam workload-identity-pools describe nivon-github --location=global --project="$projeto" --format=json |
  jq -e --arg pool "$pool" '.name == $pool and .state == "ACTIVE" and (.disabled | not)' >/dev/null ||
  parar "Pool nivon-github indisponível."

condicao=$(gcloud iam workload-identity-pools providers describe github-actions \
  --location=global --workload-identity-pool=nivon-github --project="$projeto" --format=json |
  jq -er --arg nome "$pool/providers/github-actions" '
    select(.name == $nome and .state == "ACTIVE" and (.disabled | not)
      and .oidc.issuerUri == "https://token.actions.githubusercontent.com"
      and .attributeMapping["google.subject"] == "assertion.sub") | .attributeCondition') ||
  parar "Confira provedor GitHub e mapeamento do assunto."
# Aceitar somente a conjunção exata, sem alternativas que ampliem o acesso.
condicao=${condicao//\"/\'}
chave_repo="assertion\.repository[[:space:]]*==[[:space:]]*'$repo'"
chave_ref="assertion\.ref[[:space:]]*==[[:space:]]*'refs/heads/main'"
e='[[:space:]]*&&[[:space:]]*'
[[ $condicao =~ ^[[:space:]]*($chave_repo$e$chave_ref|$chave_ref$e$chave_repo)[[:space:]]*$ ]] ||
  parar "Condição WIF divergente. Confira repositório e main."

curl -fsS --max-time 20 "https://api.github.com/repos/$repo" |
  jq -e '.owner.id == 304934265 and .id == 1420796509' >/dev/null ||
  parar "Confira os IDs do proprietário e do repositório no GitHub."

curl -fsS --max-time 20 "https://api.github.com/repos/$repo/environments/producao" |
  jq -e '.can_admins_bypass == false and any(.protection_rules[];
    .type == "required_reviewers" and (.reviewers | type == "array" and
    any(.[]; .reviewer.login == "brunocapellari-dotcom")))' >/dev/null ||
  parar "Exija Bruno como revisor em producao e desative a exceção para administradores."

existente=$(gcloud iam service-accounts list --project="$projeto" --filter="email=$conta" --format='value(email)')
if [[ -z $existente ]]; then
  gcloud iam service-accounts create nivon-publicador --project="$projeto" --quiet
  for tentativa in {1..6}; do
    if gcloud iam service-accounts describe "$conta" --project="$projeto" --format=none 2>/dev/null; then
      break
    fi
    ((tentativa < 6)) || parar "Conta ainda indisponível. Repita o preparo após a propagação."
    sleep 3
  done
elif [[ $existente != "$conta" ]]; then
  parar "Conta divergente."
fi

assunto="principal://iam.googleapis.com/$pool/subject/repo:brunocapellari-dotcom@304934265/NIVON@1420796509:environment:producao"
vincular() {
  local papel=$1 identidade=$2
  shift 2
  if [[ $1 != run ]]; then set -- "$@" --condition=None; fi
  gcloud "$@" --role="$papel" --member="$identidade" --quiet --format=none
}
vincular roles/iam.workloadIdentityUser "$assunto" iam service-accounts add-iam-policy-binding "$conta" --project="$projeto"
vincular roles/artifactregistry.writer "$membro" artifacts repositories add-iam-policy-binding nivon --location="$regiao" --project="$projeto"
for job in nivon-coletor nivon-boletim; do
  vincular roles/run.developer "$membro" run jobs add-iam-policy-binding "$job" --region="$regiao" --project="$projeto"
done
vincular roles/run.viewer "$membro" projects add-iam-policy-binding "$projeto"
vincular roles/iam.serviceAccountUser "$membro" iam service-accounts add-iam-policy-binding "$executor" --project="$projeto"
printf '%s\n' "Publicador pronto em $projeto para $repo / main / producao." \
  "Para desligar o acesso do GitHub:" \
  "gcloud iam service-accounts remove-iam-policy-binding $conta --project=$projeto --role=roles/iam.workloadIdentityUser --member=$assunto --condition=None"
