#!/usr/bin/env bash
# Copia, UMA vez, as chaves de API que já estão nos secrets do GitHub para o
# Secret Manager do nivon-data, para o Cloud Run Job nivon-coletor poder usá-las.
# Executar pelo DONO no Cloud Shell. O valor é digitado sem eco: nunca aparece
# na tela, no histórico do shell, em log ou no repositório.
# Idempotente: cria o segredo se faltar e só adiciona versão se você digitar um valor
# (Enter vazio mantém a versão atual). Acesso só para a SA do coletor, por segredo.
# Uso: bash scripts/preparar_segredos_coletor.sh [--so] [NOME...]
#   --so: pergunta só pelos NOMEs passados (ex.: --so NIVON_EMAIL_CONTA NIVON_EMAIL_SENHA).
set -euo pipefail
P=nivon-data
SA="nivon-coletor-de-dados@$P.iam.gserviceaccount.com"
# Mesmos nomes dos secrets do GitHub (workflow acessos-privados.yml).
SEGREDOS=(NIVON_ANA_IDENTIFICADOR NIVON_ANA_SENHA AGROBR_USDA_API_KEY NIVON_NASS_API_KEY)
if [[ "${1:-}" == "--so" ]]; then shift; SEGREDOS=(); fi

[[ "$(gcloud config get-value project 2>/dev/null)" == "$P" ]] || {
  echo "Projeto ativo não é $P. Rode: gcloud config set project $P"; exit 3; }
gcloud services enable secretmanager.googleapis.com --project="$P"

for nome in "${SEGREDOS[@]+"${SEGREDOS[@]}"}" "$@"; do
  id=$(printf '%s' "$nome" | tr '[:upper:]_' '[:lower:]-')
  if ! gcloud secrets describe "$id" --project="$P" >/dev/null 2>&1; then
    gcloud secrets create "$id" --project="$P" --replication-policy=automatic \
      --labels=sistema=nivon,uso=coletor >/dev/null
    echo "Criado: $id"
  fi
  read -r -s -p "Valor de $nome (Enter vazio = manter atual): " valor; echo
  if [[ -n "$valor" ]]; then
    printf '%s' "$valor" | gcloud secrets versions add "$id" --project="$P" --data-file=- >/dev/null
    echo "Nova versão gravada em $id"
  fi
  unset valor
  gcloud secrets add-iam-policy-binding "$id" --project="$P" \
    --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor \
    --condition=None >/dev/null
  echo "Acesso de leitura: $SA -> $id"
done
echo "Pronto. Nenhum valor foi exibido."
