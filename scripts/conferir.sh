#!/usr/bin/env bash
# Confere se tudo que os relatórios precisam já está no ar e no BigQuery. Só leitura.
#   bash scripts/conferir.sh              -> lista OK / FALTA
#   bash scripts/conferir.sh --completar  -> se faltar algo, dispara a rodada completa em segundo plano
#                                            (ela pula o que já existe; queda do Cloud Shell não para)
set -uo pipefail
P=nivon-data
T="$P.nivon_raw.nivon_observacoes"
S="$P.nivon_core.saude_fontes"
cd "$(dirname "$0")/.."
export PYTHONWARNINGS=ignore
FALTA=()

incompleta=0
n() {
  local resultado
  resultado=$(bq query -q --nouse_legacy_sql --format=csv "$1" 2>/dev/null | tr -d '\r' | tail -n 1) || return 1
  [[ $resultado =~ ^[0-9]+$ ]] && echo "$resultado"
}
item() {
  local v="$2"
  if [[ -z "$v" ]]; then echo "  INDISPONIVEL  $1"; incompleta=1
  elif (( v >= $3 )); then echo "  OK  $1  $4 ($v)"
  else echo "  FALTA  $1  $4 ($v de $3)"; FALTA+=("$1"); fi
}
serie_dias() {  # serie desde [entidade]
  local ent=""; [[ -n "${3:-}" ]] && ent=" AND JSON_VALUE(campos,'\$.entidade') = '$3'"
  [[ "${3:-}" == *%* ]] && ent=" AND JSON_VALUE(campos,'\$.entidade') LIKE '$3'"
  n "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= '$2' AND JSON_VALUE(campos,'\$.serie') = '$1'$ent"
}

local_rev=$(git rev-parse --short=12 HEAD) || exit 2
echo "Versão local: $local_rev"
if pgrep -f "rodada_cloud_shell.sh" >/dev/null; then echo "Rodada completa: AINDA RODANDO (log: ~/NIVON_relatorios/rodada_ultima.log)"; fi

echo; echo "== No ar =="
rev="$(bq query -q --nouse_legacy_sql --format=csv "SELECT revisao FROM \`$S\` WHERE inicio BETWEEN TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 3 DAY) AND CURRENT_TIMESTAMP() AND NOT STARTS_WITH(fonte, 'historico:') AND revisao IS NOT NULL ORDER BY inicio DESC LIMIT 1" 2>/dev/null | tr -d '\r' | tail -n 1)"
if [[ $? != 0 || ! $rev =~ ^[0-9a-f]{12}$ ]]; then echo "  INDISPONIVEL  revisão"; incompleta=1
elif [[ "$local_rev" == "$rev" ]]; then echo "  OK     última revisão registrada                  $rev"
else echo "  FALTA  última revisão registrada                  no ar: ${rev:-?} (local: $local_rev)"; FALTA+=("implantação"); fi

echo; echo "== Históricos =="
item "Nível dos Rios (desde 2010)" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND JSON_VALUE(campos,'\$.serie') LIKE 'ana.cota_%'")" $((4 * 365 * 3)) "dias-estação"
item "Plantio e Colheita (Conab 2021+)" "$(serie_dias conab.progresso_safra 2021-01-01 'soja|semeadura|amostra_nacional')" 60 "semanas de soja"
item "B3 (últimos 90 dias)" "$(n "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY) AND JSON_VALUE(campos,'\$.serie') = 'b3.cafe_b3'")" 55 "pregões do café B3"
item "Diesel por cidade (2023+)" "$(serie_dias anp.diesel_s10_cidade 2023-01-01 'MT|RONDONOPOLIS')" 120 "semanas em Rondonópolis"
item "Chuva média 2010-2024" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia BETWEEN '2010-01-01' AND '2024-12-31' AND JSON_VALUE(campos,'\$.serie') = 'clima.acum_15d'")" $((26 * 5479 * 98 / 100)) "dias-polo"
item "Esmagamento ABIOVE" "$(serie_dias abiove.balanco_mensal 2010-01-01 'soja|processamento|ajustado')" 180 "meses"
item "WASDE como publicado (jul/2010+)" "$(serie_dias wasde.mundial 2010-07-01 'soja|brasil|production|%')" 190 "edições"
item "Vazão ONS das hidrovias (2010+)" "$(n "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = 'ONS_HIDROLOGIA_RESERVATORIOS' AND JSON_VALUE(campos,'\$.serie') = 'ons.vazao_natural'")" $((5 * 365 * 16)) "dias-usina"
item "Armazéns IBGE" "$(serie_dias ibge.capacidade_armazenagem_t 2010-01-01 'MT|total')" 20 "semestres"

echo; echo "== Saúde das fontes por intervalo e agenda padrão =="
saude=$(bq query -q --nouse_legacy_sql --format=csv --max_rows=1000 \
  "SELECT fonte, status, UNIX_SECONDS(inicio) AS segundo FROM \`$S\`
   WHERE inicio BETWEEN TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 8 DAY) AND CURRENT_TIMESTAMP()
     AND NOT STARTS_WITH(fonte, 'historico:')
   QUALIFY ROW_NUMBER() OVER (PARTITION BY fonte ORDER BY inicio DESC, registrado_em DESC) = 1" 2>/dev/null) \
  || { echo "CONFERIR: consulta de saúde indisponível."; exit 2; }
if (( incompleta )); then echo "CONFERIR: leitura incompleta."; exit 2; fi
PYTHONPATH=.:src python3 -m scripts.cobertura_fontes <<<"$saude" || exit $?
if ((${#FALTA[@]} == 0)); then echo "Históricos conferidos e fontes registradas sem alerta."; exit 0; fi
echo "FALTA: ${FALTA[*]}"
if [[ " $* " == *" --completar "* ]]; then
  if pgrep -f "rodada_cloud_shell.sh" >/dev/null; then echo "A rodada já está rodando; confira de novo quando ela terminar."; exit 0; fi
  echo "Disparando a rodada completa em segundo plano (pula o que já existe)..."
  exec bash scripts/rodada_cloud_shell.sh
fi
echo "Para completar: bash scripts/conferir.sh --completar"
exit 1
