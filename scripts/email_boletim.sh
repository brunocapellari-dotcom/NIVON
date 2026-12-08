#!/usr/bin/env bash
# Cadastra o e-mail do boletim e testa o envio, sem refazer a rodada inteira (uns 3 minutos):
#   bash scripts/email_boletim.sh
# 1. pede o Gmail e a senha de app (sem eco) se faltarem; 2. monta os dois segredos no job nivon-boletim
# (mesma SA, mesmo acesso que o deploy concede; nada é exposto); 3. gera os relatórios de teste e envia;
# 4. mostra ENVIADO / NAO_CONFIGURADO / FALHA.
set -euo pipefail
export PYTHONWARNINGS=ignore
P=nivon-data
R=southamerica-east1
cd "$(dirname "$0")/.."
# Python: python3 (Linux/Cloud Shell) ou python (Windows; o python3 do Windows pode ser só o atalho da Loja)
PY=""
for c in python3 python; do "$c" -c "import json" >/dev/null 2>&1 && { PY="$c"; break; }; done
[[ -n "$PY" ]] || { echo "Python não encontrado"; exit 3; }
[[ "$(gcloud config get-value project 2>/dev/null)" == "$P" ]] || { echo "Rode antes: gcloud config set project $P"; exit 3; }
versao_ok() { [[ "$(gcloud secrets versions describe latest --secret="$1" --project="$P" --format='value(state)' 2>/dev/null)" == ENABLED ]]; }

if versao_ok nivon-email-conta && versao_ok nivon-email-senha; then
  echo "Gmail e senha de app já cadastrados."
else
  echo
  echo ">>> Vão aparecer DUAS perguntas:"
  echo ">>>   1) Seu Gmail -> só a parte ANTES de @gmail.com (sem o @) e Enter"
  echo ">>>   2) Valor de NIVON_EMAIL_SENHA -> a senha de app de 16 letras e Enter (não aparece; depois mostra quantos caracteres recebeu)"
  echo ">>> Não aperte Enter vazio: Enter vazio deixa sem cadastrar."
  echo
  bash scripts/preparar_segredos_coletor.sh --so NIVON_EMAIL_CONTA NIVON_EMAIL_SENHA
  versao_ok nivon-email-conta && versao_ok nivon-email-senha || {
    echo "AINDA SEM CADASTRO: rode de novo e digite os dois valores."; exit 1; }
fi

echo "Ligando o e-mail no job nivon-boletim..."
gcloud run jobs update nivon-boletim --region="$R" --project="$P" --quiet \
  --update-secrets=NIVON_EMAIL_CONTA=nivon-email-conta:latest,NIVON_EMAIL_SENHA=nivon-email-senha:latest >/dev/null

echo "Gerando os relatórios de teste e enviando (uns 2 minutos)..."
gcloud run jobs execute nivon-boletim --region="$R" --project="$P" --wait --format=none \
  --args=-m,nivon.carga.edicao_boletim,--todos-modulos || echo "(o job terminou com falha; motivo abaixo)"

gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-boletim" AND jsonPayload.boletim.edicao:*' \
  --project="$P" --limit=1 --freshness=30m --format=json |
  "$PY" -c 'import json,sys
r=json.load(sys.stdin); b=r[0]["jsonPayload"]["boletim"] if r else {}
st=b.get("email")
print()
if st=="ENVIADO": print("E-MAIL ENVIADO com %s PDFs. Confira a caixa de entrada (de você para você)." % b.get("email_anexos"))
elif st=="FALHA": print("E-MAIL FALHOU:", b.get("erro_email"), "\n(SMTPAuthenticationError = senha de app errada: crie outra e rode este comando de novo)")
elif st=="NAO_CONFIGURADO": print("E-MAIL NAO CONFIGURADO no job: me mande este print.")
elif st=="SEM_PDF": print("Sem PDF gerado:", b.get("erro_pdf"))
else: print("Sem registro do job nos últimos 30 minutos: me mande este print.")'
