#!/usr/bin/env bash
# Copia, UMA vez, as chaves de API que já estão nos secrets do GitHub para o
# Secret Manager do nivon-data, para o Cloud Run Job nivon-coletor poder usá-las.
# Executar pelo DONO no Cloud Shell. O valor é digitado sem eco: nunca aparece
# na tela, no histórico do shell, em log ou no repositório.
# Idempotente: cria o segredo se faltar e só adiciona versão se você digitar um valor
# (Enter vazio mantém a versão atual). Acesso só para a SA do coletor, por segredo.
# Uso: bash scripts/preparar_segredos_coletor.sh [--so] [NOME...]
#   --so: pergunta só pelos NOMEs passados (ex.: --so NIVON_EIA_API_KEY).
set +x
set -euo pipefail
P=nivon-data
SA="nivon-coletor-de-dados@$P.iam.gserviceaccount.com"
# Mesmos nomes dos secrets do GitHub (workflow acessos-privados.yml).
SEGREDOS=(NIVON_ANA_IDENTIFICADOR NIVON_ANA_SENHA AGROBR_USDA_API_KEY)
SO=""
# Terminal para as perguntas: /dev/tty (Cloud Shell, Linux); no Git Bash do Windows pode não abrir -> stdin.
TTY=/dev/tty
{ : </dev/tty; } 2>/dev/null || TTY=/dev/stdin
if [[ "${1:-}" == "--so" ]]; then shift; SEGREDOS=(); SO=1; fi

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
  # Descarta o que chegou junto com o comando colado (Enter extra do celular respondia vazio sozinho).
  while read -r -s -t 0.3 _sobra <"$TTY" 2>/dev/null; do :; done
  valor=""
  for tentativa in 1 2 3; do
    if [[ "$nome" == NIVON_CREDITO ]]; then
      # Não é senha: aparece na tela. Fica fora do repositório público (vai no fim de cada relatório).
      read -r -p "Texto do crédito no fim dos relatórios (ex.: Criado por Fulano): " valor <"$TTY"
      valor="$(printf '%s' "$valor" | tr -d '\r')"
      [[ -n "$valor" ]] && echo "  Crédito: $valor"
    elif [[ "$nome" == NIVON_EMAIL_CONTA ]]; then
      # Não é segredo: aparece na tela. No celular o @ atrapalha; basta o nome antes de @gmail.com.
      read -r -p "Seu Gmail, só a parte antes de @gmail.com: " valor <"$TTY"
      valor="$(printf '%s' "$valor" | tr -d '\r ')"
      [[ -n "$valor" && "$valor" != *@* ]] && valor="$valor@gmail.com"
      [[ -n "$valor" ]] && echo "  Gmail: $valor"
    else
      if [[ -n "${SO:-}" ]]; then dica="obrigatório"; else dica="Enter vazio = manter atual"; fi
      if [[ "$nome" == *_KEY && "$nome" != NIVON_EIA_API_KEY ]]; then
        # Chave de API: a colagem com texto escondido falha em alguns terminais (celular). Mostra ao colar e
        # limpa a tela logo depois; `read` não grava no histórico do shell.
        read -r -p "Cole a chave $nome e aperte Enter: " valor <"$TTY"
        clear 2>/dev/null || printf '\033[2J\033[H'
      else
        read -r -s -p "Valor de $nome ($dica; cole e aperte Enter): " valor <"$TTY"; echo
      fi
      # Colar no terminal pode trazer códigos invisíveis (ESC[200~ ... ESC[201~) e espaços: limpa antes de gravar.
      valor="$(printf '%s' "$valor" | sed $'s/\e\\[20[01]~//g' | tr -d '\r\e')"
      [[ "$nome" == *_KEY ]] && valor="$(printf '%s' "$valor" | tr -d ' \t')"
      [[ -n "$valor" ]] && echo "  recebido (${#valor} caracteres, não exibido)"
    fi
    if [[ "$nome" == AGROBR_USDA_API_KEY && -n "$valor" && ! "$valor" =~ ^[A-Za-z0-9]{40}$ ]]; then
      echo "  A chave do api.data.gov tem 40 letras e números; chegaram ${#valor} caracteres. Cole de novo."
      valor=""; continue
    fi
    if [[ "$nome" == NIVON_EMAIL_CONTA && -n "$valor" && ! "$valor" =~ ^[A-Za-z0-9._%+-]+@(gmail|googlemail)\.com$ ]]; then
      echo "  Isso não parece um Gmail (nome@gmail.com). Tente de novo."; valor=""; continue
    fi
    if [[ "$nome" == NIVON_EMAIL_SENHA && -n "$valor" && ${#valor} -ne 16 && "$(printf '%s' "$valor" | tr -d ' ' | wc -c)" -ne 16 ]]; then
      echo "  A senha de app tem 16 letras (com ou sem espaços). Tente de novo."; valor=""; continue
    fi
    [[ -n "$valor" || -z "${SO:-}" ]] && break
    echo "  Vazio. Digite o valor e depois Enter."
  done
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
