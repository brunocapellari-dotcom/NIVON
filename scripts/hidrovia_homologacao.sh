#!/usr/bin/env bash
# Homologação do módulo de inteligência hidroviária, rodada pelo DONO no Cloud Shell (raiz do clone).
# Só LÊ: baixa a réplica secundária da ANTAQ (revisão fixada) e os CSVs públicos do ONS, exporta a cota
# diária da ANA e os sinais semanais já guardados no BigQuery, roda nivon.hidrovia.relatorio e a estimativa
# semanal (nivon.hidrovia.nowcast). Rodar de novo toda semana atualiza a estimativa e confere a anterior. Não grava no BigQuery, não
# implanta nada, não cria recurso. A saída fica FORA do repositório ($NIVON_HIDROVIA_DIR) porque os
# eventos e vínculos têm inscrição de barcaça; para o GitHub só vai o resumo agregado.
#
#   bash scripts/hidrovia_homologacao.sh            # 2010 até o ano atual (parcial), corte do backtest em 2024-01-01
#   ANOS=2023:2025 CORTE=2025-01-01 bash scripts/hidrovia_homologacao.sh
set -euo pipefail
P=nivon-data
T="$P.nivon_raw.nivon_observacoes"
ANOS="${ANOS:-2010:$(date +%Y)}"  # ano corrente entra se a réplica tiver; senão o manifesto diz que falta
CORTE="${CORTE:-2024-01-01}"
D="${NIVON_HIDROVIA_DIR:-$HOME/nivon_hidrovia}"
V=/tmp/nivon-hidrovia-venv
etapa() { printf '\n=== %s ===\n' "$*"; }

[[ -f src/nivon/hidrovia/relatorio.py ]] || { echo "rode na raiz do clone do NIVON"; exit 2; }
case "$(realpath -m "$D")" in "$(pwd)"*) echo "NIVON_HIDROVIA_DIR não pode ficar dentro do repositório"; exit 2;; esac
mkdir -p "$D/ons" "$D/resultado"

etapa "1/6 Ambiente isolado (pyarrow e huggingface_hub só para este utilitário)"
[[ -x "$V/bin/python" ]] || python3 -m venv "$V"
"$V/bin/pip" install -q --upgrade pip >/dev/null
"$V/bin/pip" install -q 'pyarrow>=15,<30' 'huggingface_hub>=0.24,<3' >/dev/null  # = extra "hidrovia" do pyproject
export PYTHONPATH="$PWD/src"

etapa "2/6 Extrato das 4 rotas na réplica ANTAQ ($ANOS)"
"$V/bin/python" -m nivon.experimental.hidrovia_extrato_replica --anos "$ANOS" --saida "$D" \
  --aceitar-fonte-terceira || echo "AVISO: algum ano falhou; ver $D/manifesto.json (os demais seguem)"
mapfile -t EVENTOS < <("$V/bin/python" -m nivon.experimental.hidrovia_extrato_replica --anos "$ANOS" \
  --saida "$D" --listar-validados)  # só os anos que ESTA rodada validou (situação OK no manifesto)
(( ${#EVENTOS[@]} )) || { echo "nenhum ano extraído; parando"; exit 1; }
echo "${#EVENTOS[@]} ano(s) validado(s) entram na análise"

etapa "3/6 Cota da ANA das 4 réguas e chuva de 7 dias do Tapajós (BigQuery, só leitura)"
bq query -q --nouse_legacy_sql --format=csv --max_rows=200000 \
  "SELECT est, CAST(dia AS STRING), valor FROM (SELECT JSON_VALUE(campos,'\$.entidade') AS est, data_referencia AS dia, valor, ROW_NUMBER() OVER (PARTITION BY JSON_VALUE(campos,'\$.entidade'), data_referencia ORDER BY data_coleta DESC) AS n FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND JSON_VALUE(campos,'\$.serie') LIKE 'ana.cota_%' AND valor IS NOT NULL) WHERE n = 1 ORDER BY 1, 2" \
  | tr -d '\r' | tail -n +2 > "$D/cotas_ana.csv"
echo "$(wc -l < "$D/cotas_ana.csv") dias-estação"
bq query -q --nouse_legacy_sql --format=csv --max_rows=200000 \
  "SELECT polo, CAST(dia AS STRING), valor FROM (SELECT JSON_VALUE(campos,'\$.entidade') AS polo, data_referencia AS dia, valor, ROW_NUMBER() OVER (PARTITION BY JSON_VALUE(campos,'\$.entidade'), data_referencia ORDER BY data_coleta DESC) AS n FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND JSON_VALUE(campos,'\$.serie') = 'clima.acum_7d' AND JSON_VALUE(campos,'\$.entidade') IN ('miritituba','santarem') AND valor IS NOT NULL) WHERE n = 1 ORDER BY 1, 2" \
  | tr -d '\r' | tail -n +2 > "$D/chuva_7d.csv"
echo "$(wc -l < "$D/chuva_7d.csv") dias-polo de chuva (clima.acum_7d)"

etapa "4/6 Vazão do ONS (CSV anual público, 2010 até hoje)"
for ano in $(seq 2010 "$(date +%Y)"); do
  f="$D/ons/DADOS_HIDROLOGICOS_RES_$ano.csv"
  [[ -s "$f" && "$ano" -lt "$(date +%Y)" ]] && continue
  curl -fsS --max-time 300 -o "$f" \
    "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_$ano.csv" \
    || { echo "AVISO: ONS $ano indisponível"; rm -f "$f"; }
done

etapa "5/6 Análise (vínculos, comboios, fase do rio, backtest com corte em $CORTE)"
"$V/bin/python" -m nivon.hidrovia.relatorio --eventos "${EVENTOS[@]}" --terminais "$D/terminais.json" \
  --cotas "$D/cotas_ana.csv" --chuva "$D/chuva_7d.csv" --ons "$D"/ons/*.csv --corte "$CORTE" --saida "$D/resultado"

etapa "6/6 Estimativa semanal de barcaças até esta semana (ESTIMADO) e conferência da anterior"
sed "s/__TABELA__/$T/" scripts/hidrovia_sinais_semanais.sql > "$D/sinais.sql"
bq query -q --nouse_legacy_sql --format=csv --max_rows=200000 < "$D/sinais.sql" | tr -d '\r' > "$D/sinais.csv"
echo "$(($(wc -l < "$D/sinais.csv") - 1)) linhas de sinais semanais"
ANT=()
[[ -s "$D/nowcast/nowcast.csv" ]] && cp "$D/nowcast/nowcast.csv" "$D/nowcast_anterior.csv" && ANT=(--anterior "$D/nowcast_anterior.csv")
"$V/bin/python" -m nivon.hidrovia.nowcast --semanal "$D/resultado/semanal.csv" --sinais "$D/sinais.csv" \
  --backtest-inicio "$CORTE" --defasagens 4,13,26,52 "${ANT[@]}" --saida "$D/nowcast"

etapa "Resumo para colar na conversa (só agregados, sem inscrição de barcaça)"
"$V/bin/python" -m nivon.hidrovia.relatorio_curto "$D/resultado/resumo.json" "$D/manifesto.json"
