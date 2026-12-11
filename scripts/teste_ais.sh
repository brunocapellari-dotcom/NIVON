#!/usr/bin/env bash
# Teste de cobertura AIS (AISStream) nos portos do line-up, no Cloud Shell. Não grava nada.
# Uso: bash scripts/teste_ais.sh [minutos]     (padrão 15)
# Antes, uma vez: bash scripts/preparar_segredos_coletor.sh --so AISSTREAM_API_KEY
set -euo pipefail
P=nivon-data
cd "$(dirname "$0")/.."
MIN="${1:-15}"
python3 -c "import websockets" 2>/dev/null || python3 -m pip install --user -q websockets
CHAVE="$(gcloud secrets versions access latest --secret=aisstream-api-key --project="$P" 2>/dev/null || true)"
if [[ -z "$CHAVE" ]]; then
  echo "Chave do AISStream não cadastrada. Rode: bash scripts/preparar_segredos_coletor.sh --so AISSTREAM_API_KEY"
  exit 3
fi
echo "Ouvindo os navios por $MIN minutos (Santos, Paranaguá, S. Francisco do Sul, Tubarão, Itaqui, Vila do Conde, Santarém, Itacoatiara)..."
AISSTREAM_API_KEY="$CHAVE" PYTHONPATH=src python3 -m nivon.maritime.sonda_ais --minutos "$MIN"
unset CHAVE
