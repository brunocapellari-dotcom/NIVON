#!/usr/bin/env bash
set -euo pipefail

projeto=nivon-data
regiao=southamerica-east1
registro="$regiao-docker.pkg.dev"
revisao=$(git rev-parse HEAD | cut -c1-12)
[[ $revisao =~ ^[0-9a-f]{12}$ ]]
imagem="$registro/$projeto/nivon/nivon-coletor:$revisao"
jobs=(nivon-coletor nivon-boletim)
declare -A anterior versao prefixo
reverter=false

resumo() {
  printf '%s\n' "- $1" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
}

atualizar() {
  gcloud run jobs update "$1" --project="$projeto" --region="$regiao" \
    --image="$2" --update-env-vars="NIVON_REVISAO=$3" --quiet >/dev/null 2>&1
}

finalizar() {
  local codigo=$?
  if ((codigo == 0)); then return; fi
  resumo "$etapa — FALHA"
  if [[ $reverter == true ]]; then
    for job in "${jobs[@]}"; do
      if atualizar "$job" "${anterior[$job]}" "${versao[$job]}"; then
        resumo "Reversão $job — OK"
      else
        resumo "Reversão $job — FALHA, intervenção manual necessária"
      fi
    done
  fi
  exit "$codigo"
}

etapa="Construção e envio"
trap finalizar EXIT
resumo "Revisão $revisao"
gcloud auth configure-docker "$registro" --quiet >/dev/null 2>&1
# O arquivo temporário de credenciais do Actions fica fora do contexto.
git archive HEAD | docker build -f infra/google_cloud/Dockerfile.coletor -t "$imagem" - >/dev/null 2>&1
docker push "$imagem" >/dev/null 2>&1
resumo "$etapa — OK"

for job in "${jobs[@]}"; do
  etapa="Leitura $job"
  estado=$(gcloud run jobs describe "$job" --project="$projeto" --region="$regiao" --format=json 2>/dev/null |
    jq -er '.spec.template.spec.template.spec.containers | select(length == 1) | .[0] |
      select((.command // []) == [] or .command == ["python"]) |
      [.image, (.env | map(select(.name == "NIVON_REVISAO")) | select(length == 1) | .[0].value),
       (.command[0] // "padrao")] | @tsv')
  read -r antiga rev comando <<< "$estado"
  [[ $antiga =~ ^[a-zA-Z0-9./_:@-]+$ && $rev =~ ^[0-9a-f]{12}$ ]]
  anterior[$job]=$antiga
  versao[$job]=$rev
  # Sem ENTRYPOINT, os argumentos substituem todo o CMD da imagem.
  prefixo[$job]=''
  if [[ $comando == padrao ]]; then prefixo[$job]='python,'; fi
  resumo "$etapa — OK ROLLBACK_IMAGEM=$antiga NIVON_REVISAO=$rev"
done

reverter=true
for job in "${jobs[@]}"; do
  etapa="Atualização $job"
  atualizar "$job" "$imagem" "$revisao"
  resumo "$etapa — OK"
  if [[ $job == nivon-coletor ]]; then
    etapa="Visões"
    argumentos=-m,nivon.carga.aplicar_visoes
  else
    etapa="Teste do boletim"
    argumentos=-m,nivon.carga.edicao_boletim,--todos-modulos
  fi
  gcloud run jobs execute "$job" --project="$projeto" --region="$regiao" \
    --args="${prefixo[$job]}$argumentos" --wait --quiet >/dev/null 2>&1
  resumo "$etapa — OK"
done
