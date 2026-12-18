#!/usr/bin/env bash
# Confere se tudo que os relatórios precisam já está no ar e no BigQuery. Só leitura.
#   bash scripts/conferir.sh              -> lista OK / FALTA
#   bash scripts/conferir.sh --completar  -> se faltar algo, dispara a rodada completa em segundo plano
#                                            (ela pula o que já existe; queda do Cloud Shell não para)
set -uo pipefail
P=nivon-data
T="$P.nivon_raw.nivon_observacoes"
S="$P.nivon_core.saude_fontes"
if ! gcloud auth print-access-token >/dev/null 2>&1; then
  echo "O Cloud Shell está sem login no Google Cloud (nada foi conferido)."
  echo "Rode:  gcloud auth login   -> abra o link, escolha sua conta, copie o código e cole aqui."
  exit 1
fi
cd "$(dirname "$0")/.."
export PYTHONWARNINGS=ignore
FALTA=()

n() {  # primeira linha numérica de uma consulta (vazio = 0)
  bq query -q --nouse_legacy_sql --format=csv "$1" 2>/dev/null | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true
}
item() {  # item NOME VALOR MINIMO TEXTO
  local v="${2:-0}"
  if (( v >= $3 )); then printf '  OK     %-34s %s\n' "$1" "$4 ($v)"
  else printf '  FALTA  %-34s %s\n' "$1" "$4 ($v de $3)"; FALTA+=("$1"); fi
}
serie_dias() {  # serie desde [entidade]
  local ent=""; [[ -n "${3:-}" ]] && ent=" AND JSON_VALUE(campos,'\$.entidade') = '$3'"
  [[ "${3:-}" == *%* ]] && ent=" AND JSON_VALUE(campos,'\$.entidade') LIKE '$3'"
  n "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= '$2' AND JSON_VALUE(campos,'\$.serie') = '$1'$ent"
}

git pull -q --ff-only 2>/dev/null || true
echo "Versão no GitHub: $(git rev-parse --short=12 HEAD)"
if pgrep -f "rodada_cloud_shell.sh" >/dev/null; then echo "Rodada completa: AINDA RODANDO (log: ~/NIVON_relatorios/rodada_ultima.log)"; fi

echo; echo "== No ar =="
rev="$(bq query -q --nouse_legacy_sql --format=csv "SELECT revisao FROM \`$S\` WHERE inicio >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 3 DAY) AND revisao IS NOT NULL ORDER BY inicio DESC LIMIT 1" 2>/dev/null | tr -d '\r' | tail -n 1)"
if [[ -n "$rev" && "$(git rev-parse HEAD)" == "$rev"* ]]; then echo "  OK     versão implantada                  $rev"
else echo "  FALTA  versão implantada                  no ar: ${rev:-?} (GitHub: $(git rev-parse --short=12 HEAD))"; FALTA+=("implantação"); fi

echo; echo "== Históricos =="
item "Nível dos Rios (desde 2010)" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND JSON_VALUE(campos,'\$.serie') LIKE 'ana.cota_%'")" $((4 * 365 * 3)) "dias-estação"
item "Plantio e Colheita (Conab 2021+)" "$(serie_dias conab.progresso_safra 2021-01-01 'soja|semeadura|amostra_nacional')" 60 "semanas de soja"
item "B3 (últimos 90 dias)" "$(n "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY) AND JSON_VALUE(campos,'\$.serie') = 'b3.cafe_b3'")" 55 "pregões do café B3"
item "Diesel por cidade (2023+)" "$(serie_dias anp.diesel_s10_cidade 2023-01-01 'MT|RONDONOPOLIS')" 120 "semanas em Rondonópolis"
item "Queimadas INPE (2016+)" "$(serie_dias inpe.focos_ref 2016-01-01)" 3650 "dias"
item "Chuva média 2010-2024" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia BETWEEN '2010-01-01' AND '2024-12-31' AND JSON_VALUE(campos,'\$.serie') = 'clima.acum_15d'")" $((26 * 5479 * 98 / 100)) "dias-polo"
item "Esmagamento ABIOVE" "$(serie_dias abiove.balanco_mensal 2010-01-01 'soja|processamento|ajustado')" 180 "meses"
item "WASDE como publicado (jul/2010+)" "$(serie_dias wasde.mundial 2010-07-01 'soja|brasil|production|%')" 190 "edições"
item "Vazão ONS das hidrovias (2010+)" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = 'ONS_HIDROLOGIA_RESERVATORIOS' AND JSON_VALUE(campos,'\$.serie') = 'ons.vazao_natural'")" $((5 * 365 * 16)) "dias-usina"
item "Armazéns IBGE" "$(serie_dias ibge.capacidade_armazenagem_t 2010-01-01 'MT|total')" 20 "semestres"

echo; echo "== Coletas das últimas 24 h (última execução de cada fonte) =="
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT fonte, status, FORMAT_TIMESTAMP('%d/%m %H:%M', inicio, 'America/Sao_Paulo') AS quando FROM \`$S\` WHERE inicio >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR) QUALIFY ROW_NUMBER() OVER (PARTITION BY fonte ORDER BY inicio DESC) = 1 ORDER BY status DESC, fonte" 2>/dev/null \
  || echo "  (consulta falhou)"
falhas="$(n "SELECT COUNT(*) FROM (SELECT status FROM \`$S\` WHERE inicio >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR) QUALIFY ROW_NUMBER() OVER (PARTITION BY fonte ORDER BY inicio DESC) = 1) WHERE status != 'OK'")"
(( ${falhas:-0} > 0 )) && echo "  ${falhas} fonte(s) com a última coleta em FALHA (acima). Isso a rodada não resolve sozinha: me mande o print."

if (( ${falhas:-0} > 0 )); then
  echo; echo "== Motivo das falhas (últimas 24 h; nenhum segredo vai para os logs) =="
  bq query -q --nouse_legacy_sql --format=csv \
    "SELECT fonte, execucao_id FROM \`$S\` WHERE inicio >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR) QUALIFY ROW_NUMBER() OVER (PARTITION BY fonte ORDER BY inicio DESC) = 1 AND status != 'OK'" 2>/dev/null \
    | tr -d '\r' | tail -n +2 | while IFS=, read -r fonte exe; do
      [[ -n "$exe" ]] || continue
      echo "-- $fonte"
      # 1) falhas por pedido que o coletor registrou para esta fonte; 2) só a linha da exceção (o motivo),
      # não o caminho do traceback
      { gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$exe\" AND jsonPayload.fonte=\"$fonte\"" \
          --project="$P" --freshness=1d --limit=2 --format="value(jsonPayload.status,jsonPayload.falhas)" 2>/dev/null
        gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$exe\" AND textPayload=~\"(Error|Exception|Erro[A-Za-z]*|Killed|Memory)\"" \
          --project="$P" --freshness=1d --limit=10 --format="value(textPayload)" 2>/dev/null \
          | grep -E '^[A-Za-z_][A-Za-z0-9_.]*(Error|Exception|Erro[A-Za-z]*)(: |$)|Killed|Memory' | sort -u
      } | grep -v '^[[:space:]]*$' | cut -c1-300 | head -n 6
    done
fi

echo
if ((${#FALTA[@]} == 0)); then echo "TUDO PRONTO"; exit 0; fi
echo "FALTA: ${FALTA[*]}"
if [[ " $* " == *" --completar "* ]]; then
  if pgrep -f "rodada_cloud_shell.sh" >/dev/null; then echo "A rodada já está rodando; confira de novo quando ela terminar."; exit 0; fi
  echo "Disparando a rodada completa em segundo plano (pula o que já existe)..."
  exec bash scripts/rodada_cloud_shell.sh
fi
echo "Para completar: bash scripts/conferir.sh --completar"
