#!/usr/bin/env bash
# Limpeza das cópias repetidas das CARGAS DE HISTÓRICO (planilhas CEPEA/IMEA, prêmio CEPEA inferido e PDF de
# fretes), autorizada pelo dono (docs/DECISOES.md). A mesma planilha/PDF recarregada gerou linhas idênticas
# (mesma identidade e mesmo conteúdo, só a coleta diferente). De cada grupo de cópias ficam DUAS linhas:
#   - a mais antiga (quando o NIVON soube: consultas ponto-no-tempo com data_coleta <= as_of);
#   - a mais recente ("a mais recente vence" no boletim e idempotência do MERGE das cargas).
# Só as intermediárias são apagadas.
#
# Fora do escopo, de propósito: os datasets de coleta diária. Neles a repetição é a fotografia de cada coleta
# (line-up, painel ANTT mercado interno leem "a última coleta inteira"); apagar repetição ali quebraria leituras.
#
# Uso (Cloud Shell, como dono, FORA da janela da rodada: o MERGE do coletor nos mesmos meses pode conflitar):
#   bash scripts/limpar_copias_historico.sh             -> só conta (não apaga nada)
#   bash scripts/limpar_copias_historico.sh --executar  -> snapshot verificado + apaga + confere
# O snapshot (tabela inteira) expira sozinho em 30 dias. Nada aqui concede IAM.
set -euo pipefail
P=nivon-data
T="$P.nivon_raw.nivon_observacoes"
ROT="--label=operacao:limpeza_copias_historico"
TETO="--maximum_bytes_billed=20000000000"   # 20 GB; a varredura medida é ~1,5 GB
PART="data_referencia >= '1900-01-01'"
ESCOPO="dataset_id IN ('CEPEA_HISTORICO_INFORMADO_XLS', 'IMEA_HISTORICO_INFORMADO_XLS', 'CEPEA_PREMIO_HISTORICO_INFERIDO', 'FRETES_INFORMADOS_HISTORICO_PDF')"
# conteúdo = tudo menos a coleta e os metadados do arquivo (mesma regra do fingerprint canônico das cargas)
CONTEUDO="TO_JSON_STRING(STRUCT(valor, publicacao, natureza, unidade, referencia, competencia,
  TO_JSON_STRING(JSON_REMOVE(campos, '\$.data_coleta', '\$.coletado_em', '\$.arquivo', '\$.arquivo_sha256',
    '\$.origem_cepea_arquivo', '\$.origem_cepea_sha256')) AS c))"
REPETIDAS="SELECT AS STRUCT dataset_id, identidade, fingerprint FROM (
  SELECT dataset_id, identidade, fingerprint,
    ROW_NUMBER() OVER (PARTITION BY dataset_id, identidade, $CONTEUDO ORDER BY data_coleta, fingerprint) AS n,
    ROW_NUMBER() OVER (PARTITION BY dataset_id, identidade, $CONTEUDO ORDER BY data_coleta DESC, fingerprint DESC) AS m
  FROM \`$T\` WHERE $PART AND $ESCOPO) WHERE n > 1 AND m > 1"

q() { bq query --project_id="$P" --use_legacy_sql=false "$ROT" "$TETO" "$@"; }
valor() { q --format=csv "$1" | tail -n 1; }

# linhas | chaves únicas | fatos (identidade+conteúdo) | identidades | cópias a apagar
retrato() {
  valor "SELECT FORMAT('%d|%d|%d|%d', COUNT(*), COUNT(DISTINCT CONCAT(dataset_id,'|',identidade,'|',fingerprint)),
           COUNT(DISTINCT CONCAT(dataset_id,'|',identidade,'|',$CONTEUDO)), COUNT(DISTINCT CONCAT(dataset_id,'|',identidade)))
         FROM \`$T\` WHERE $PART AND $ESCOPO"
}
copias() { valor "SELECT COUNT(*) FROM ($REPETIDAS)"; }

echo "=== antes (por dataset) ==="
q --format=pretty "SELECT dataset_id, COUNT(*) AS linhas FROM \`$T\` WHERE $PART AND $ESCOPO GROUP BY 1 ORDER BY 1"
IFS='|' read -r L0 K0 F0 I0 <<<"$(retrato)"
C0=$(copias)
echo "linhas=$L0 chaves_unicas=$K0 fatos=$F0 identidades=$I0 copias_a_apagar=$C0"
if [ "$L0" != "$K0" ]; then
  echo "PARADO: há linhas com a mesma chave (dataset, identidade, fingerprint); o DELETE apagaria a que deve ficar."
  exit 2
fi
[ "${1:-}" = "--executar" ] || { echo; echo "Só contagem. Para apagar: bash scripts/limpar_copias_historico.sh --executar"; exit 0; }
[ "$C0" -gt 0 ] || { echo "Nada a apagar."; exit 0; }

BKP="nivon_observacoes_antes_limpeza_$(date -u +%Y%m%d%H%M)"
echo "=== snapshot: $P:nivon_raw.$BKP (expira em 30 dias) ==="
TOTAL=$(valor "SELECT COUNT(*) FROM \`$T\` WHERE $PART")
bq cp --snapshot --no_clobber --expiration=2592000 "$P:nivon_raw.nivon_observacoes" "$P:nivon_raw.$BKP"
SNAP=$(valor "SELECT COUNT(*) FROM \`$P.nivon_raw.$BKP\` WHERE $PART")
# o coletor pode ter gravado entre as duas contagens: o snapshot nunca pode ter MENOS que a contagem anterior
if [ "$SNAP" -lt "$TOTAL" ]; then echo "PARADO: snapshot com $SNAP linhas, tabela tinha $TOTAL. Nada apagado."; exit 3; fi
echo "snapshot conferido: $SNAP linhas"

echo "=== apagando $C0 cópias intermediárias ==="
q "DELETE FROM \`$T\` WHERE $PART AND $ESCOPO AND STRUCT(dataset_id, identidade, fingerprint) IN ($REPETIDAS)"

echo "=== depois ==="
IFS='|' read -r L1 K1 F1 I1 <<<"$(retrato)"
echo "linhas=$L1 fatos=$F1 identidades=$I1 apagadas=$((L0 - L1))"
RESTAURAR="Restaurar o que foi apagado (sem mexer no que entrou depois):
  bq cp --restore $P:nivon_raw.$BKP $P:nivon_raw.nivon_observacoes_restaurada
  bq query --use_legacy_sql=false \"INSERT INTO \\\`$T\\\` SELECT r.* FROM \\\`$P.nivon_raw.nivon_observacoes_restaurada\\\` r
    WHERE r.$PART AND r.$ESCOPO AND STRUCT(r.dataset_id, r.identidade, r.fingerprint) NOT IN
    (SELECT AS STRUCT dataset_id, identidade, fingerprint FROM \\\`$T\\\` WHERE $PART AND $ESCOPO)\"
  (segunda rede: viagem no tempo do BigQuery, FOR SYSTEM_TIME AS OF, por 7 dias)"
if [ "$F1" != "$F0" ] || [ "$I1" != "$I0" ] || [ "$((L0 - L1))" != "$C0" ]; then
  echo "DIVERGENCIA: fatos $F0->$F1, identidades $I0->$I1, apagadas $((L0 - L1)) de $C0 esperadas."
  echo "$RESTAURAR"; exit 5
fi
echo "LIMPEZA_OK: $C0 cópias apagadas; nenhum fato nem identidade perdido. Snapshot: nivon_raw.$BKP"
echo "$RESTAURAR"
echo "Registre em docs/DECISOES.md as contagens acima e o nome do snapshot."
