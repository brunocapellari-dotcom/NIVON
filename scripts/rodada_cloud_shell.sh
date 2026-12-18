#!/usr/bin/env bash
# Rodada completa pelo DONO no Cloud Shell do projeto nivon-data, na raiz do clone ~/NIVON:
#   1. mostra a versão; 2. implanta coletor + boletim (scripts/deploy_coletor_job.sh);
#   3. mostra erros recentes de BCB/USDA/Conab; 4. coleta as fontes novas;
#   5. carrega o histórico dos portos só se ainda faltar (idempotente: pula o que já está no BigQuery);
#   6. gera todos os relatórios (HTML + PDF de distribuição) e baixa os PDFs para o computador;
#   7. confere o que foi carregado. Termina com PRONTO; fonte com erro na etapa 4 não para as outras
#      e falha no histórico (etapa 5) também não (aparecem no fim, com o erro do log);
#      falha nas demais etapas para a rodada com a mensagem.
# Nada aqui concede IAM, cria bucket/dataset ou torna arquivo público.
set -euo pipefail
P=nivon-data
R=southamerica-east1
B="${NIVON_GCS_BUCKET:-nivon-data-raw-2026}"
export NIVON_COLETOR_ARTIFACT_REPO="${NIVON_COLETOR_ARTIFACT_REPO:-nivon}"
export NIVON_COLETOR_SA="${NIVON_COLETOR_SA:-nivon-coletor-de-dados@nivon-data.iam.gserviceaccount.com}"
T="$P.nivon_raw.nivon_observacoes"
# O bq do Cloud Shell imprime RequestsDependencyWarning; o aviso era lido como "mês já carregado"
# (texto com espaço < "2010-03") e o histórico era pulado sem ter sido carregado. Helpers só aceitam AAAA-MM.
export PYTHONWARNINGS=ignore
etapa() { printf '\n=== %s ===\n' "$*"; }

# O Cloud Shell perde o login (e desliga a máquina) quando a aba fica parada: em vez de seguir
# falhando passo a passo, a rodada para com o aviso. Rodar de novo retoma (pula o que já existe).
logado() { gcloud auth print-access-token >/dev/null 2>&1; }
exige_login() {
  logado && return 0
  echo; echo "LOGIN_PERDIDO: o Cloud Shell ficou sem login no meio da rodada (aba parada ou tela apagada)."
  echo "Abra o Cloud Shell de novo e rode o mesmo comando: a rodada continua de onde parou."
  exit 4
}

# Executa o coletor para uma fonte (e período histórico opcional); na falha mostra o motivo do log.
H() {
  exige_login
  echo "-> $1${2:+ ($2 a $3)}"
  gcloud run jobs execute nivon-coletor --region="$R" --wait --format=none \
    "--update-env-vars=^@^NIVON_COLETOR_FONTES=$1${2:+@NIVON_HISTORICO_DESDE=$2@NIVON_HISTORICO_ATE=$3}${4:+@$4}" || {
    gcloud logging read "resource.type=\"cloud_run_job\" AND (jsonPayload.fonte=\"$1\" OR jsonPayload.diagnostico=\"$1\")" \
      --project="$P" --limit=2 --freshness=1h \
      --format="value(jsonPayload.status,jsonPayload.falhas,jsonPayload.motivo,jsonPayload.linhas,jsonPayload.tabelas_descartadas)"
    # Erro fora do JSON (traceback): últimas linhas de erro do coletor, na ordem em que saíram.
    gcloud logging read "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"nivon-coletor\" AND severity>=ERROR" \
      --project="$P" --limit=25 --freshness=15m --format="value(textPayload)" | tac
    return 1
  }
}

# Primeiro mês já carregado de uma série de um dataset (vazio se não houver nada).
primeiro_mes_serie() {
  bq query -q --nouse_legacy_sql --format=csv \
    "SELECT FORMAT_DATE('%Y-%m', MIN(data_referencia)) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = '$1' AND JSON_VALUE(campos,'$.serie') = '$2'" |
    tr -d '\r' | grep -Eo '^[0-9]{4}-[0-9]{2}$' | head -n 1 || true
}

# Primeiro mês já carregado de um dataset (vazio se não houver nada).
primeiro_mes() {
  bq query -q --nouse_legacy_sql --format=csv \
    "SELECT FORMAT_DATE('%Y-%m', MIN(data_referencia)) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = '$1'" |
    tr -d '\r' | grep -Eo '^[0-9]{4}-[0-9]{2}$' | head -n 1 || true
}

meses_por_ano() {  # dataset desde ate: "ano meses" de cada ano com dado (meses distintos)
  bq query -q --nouse_legacy_sql --format=csv \
    "SELECT EXTRACT(YEAR FROM data_referencia) AS a, COUNT(DISTINCT FORMAT_DATE('%Y-%m', data_referencia)) FROM \`$T\` WHERE data_referencia BETWEEN '$2' AND '$3' AND dataset_id = '$1' GROUP BY a" |
    tr -d '\r' | grep -E '^[0-9]{4},[0-9]+$' | tr ',' ' ' || true
}
anos_com_buraco() {  # dataset ano_ini ano_fim [ano:meses_esperados ...]: anos fechados com menos de 12 meses
  local ds="$1" ini="$2" fim="$3" cont ano esp x n; shift 3
  cont="$(meses_por_ano "$ds" "$ini-01-01" "$fim-12-31")"
  for (( ano = ini; ano <= fim; ano++ )); do
    esp=12; for x in "$@"; do [[ "${x%%:*}" == "$ano" ]] && esp="${x#*:}"; done
    n="$(awk -v a="$ano" '$1 == a {print $2}' <<<"$cont" | head -n 1)"
    if (( ${n:-0} < esp )); then echo "$ano"; fi
  done
  return 0
}

etapa "1/7 Versão"
exige_login
[[ "$(gcloud config get-value project 2>/dev/null)" == "$P" ]] || { echo "PROJETO_ATIVO_NAO_E_$P"; exit 3; }
git rev-parse --short=12 HEAD
# E-mail dos PDFs: sem os dois segredos o boletim sai só no bucket. Pede aqui, uma vez (valor sem eco).
versao_ok() { [[ "$(gcloud secrets versions describe latest --secret="$1" --project="$P" --format='value(state)' 2>/dev/null)" == ENABLED ]]; }
if versao_ok nivon-email-conta && versao_ok nivon-email-senha; then
  echo "E-mail do boletim: segredos presentes"
elif [[ -n "${NIVON_RODADA_FUNDO:-}" ]]; then
  echo "E-mail do boletim não cadastrado (segundo plano não pergunta): a rodada segue sem e-mail"
else
  echo "E-mail do boletim ainda não cadastrado. Digite o seu Gmail e depois a senha de app (16 letras; não aparece na tela)."
  bash scripts/preparar_segredos_coletor.sh --so NIVON_EMAIL_CONTA NIVON_EMAIL_SENHA
  versao_ok nivon-email-conta && versao_ok nivon-email-senha || { echo "E-mail NÃO cadastrado: a rodada segue sem e-mail"; }
fi
# Crédito no fim dos relatórios: texto guardado no Secret Manager (repositório é público). Pergunta uma vez.
if versao_ok nivon-credito; then
  echo "Crédito dos relatórios: segredo presente"
elif [[ -z "${NIVON_RODADA_FUNDO:-}" ]]; then
  bash scripts/preparar_segredos_coletor.sh --so NIVON_CREDITO
  versao_ok nivon-credito || echo "Crédito NÃO cadastrado: os relatórios saem sem a linha de crédito"
fi

# Daqui em diante roda em segundo plano: queda rápida da conexão não interrompe a rodada. Mas o
# Cloud Shell desliga a máquina e perde o login depois de um tempo com a aba parada: a aba precisa
# ficar aberta até o fim (se cair, a rodada para com LOGIN_PERDIDO e rodar de novo retoma).
if [[ -z "${NIVON_RODADA_FUNDO:-}" ]]; then
  LOG="$HOME/NIVON_relatorios/rodada_$(TZ=America/Sao_Paulo date +%F_%H%M).log"
  mkdir -p "$(dirname "$LOG")"
  ln -sfn "$LOG" "$HOME/NIVON_relatorios/rodada_ultima.log"
  NIVON_RODADA_FUNDO=1 setsid nohup bash "$0" "$@" >"$LOG" 2>&1 </dev/null &
  echo "Rodada em segundo plano. Deixe esta aba do Cloud Shell aberta até o fim (a máquina desliga"
  echo "se a aba ficar parada); se cair, rode o mesmo comando de novo: ela continua de onde parou."
  echo "Log: $LOG"
  echo "Para ver depois: cd ~/NIVON && bash scripts/status_rodada.sh"
  echo "Acompanhando ao vivo (Ctrl+C só para de mostrar, a rodada continua):"
  sleep 2
  exec tail -n +1 -f "$LOG"
fi

etapa "2/7 Implantação (coletor e boletim, uns 8 minutos)"
bash scripts/deploy_coletor_job.sh

# Cadastro agroindustrial (config versionada -> nivon_silver): acrescenta a versão só quando o arquivo muda
# (SHA-256); versões anteriores ficam na tabela, a vigente sai da view cadastro_agroindustrial_vigente.
exige_login
CAD="$P.nivon_silver.cadastro_agroindustrial_evidencias"
if ! cad_sha="$(PYTHONPATH=src python3 -m nivon.nucleo.referencias cadastro-sha256)" || [[ ! "$cad_sha" =~ ^[0-9a-f]{64}$ ]]; then
  echo "CADASTRO_INVALIDO: config/cadastro_agroindustrial_mt.yaml não passou na validação; corrija e rode de novo."
  exit 1
fi
sed -e "s/\${PROJECT_ID}/$P/g" sql/bigquery/040_referencias.sql | bq query -q --use_legacy_sql=false >/dev/null
cad_n="$(bq query -q --nouse_legacy_sql --format=csv --parameter="sha:STRING:$cad_sha" \
  "SELECT COUNT(*) FROM \`$CAD\` WHERE config_sha256 = @sha" | tr -d '\r' | grep -Eo '^[0-9]+$' | head -n 1)"
if [[ "$cad_n" == 0 ]]; then
  cad_tmp="$(mktemp)"
  trap 'rm -f "$cad_tmp"' EXIT
  PYTHONPATH=src python3 -m nivon.nucleo.referencias cadastro "$cad_sha" >"$cad_tmp"
  bq load -q --noreplace --source_format=NEWLINE_DELIMITED_JSON "$CAD" "$cad_tmp"
  rm -f "$cad_tmp"; trap - EXIT
  echo "cadastro agroindustrial acrescentado em $CAD (sha256 ${cad_sha:0:12})"
else
  echo "cadastro agroindustrial já carregado (sha256 ${cad_sha:0:12})"
fi

etapa "3/7 Erros recentes de BCB/USDA/Conab (diagnóstico; não para a rodada)"
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-coletor" AND (jsonPayload.fonte=("bcb" OR "usda") OR severity>=ERROR OR textPayload:"conab")' \
  --project="$P" --freshness=8h --limit=12 \
  --format="value(timestamp,jsonPayload.fonte,jsonPayload.falhas,textPayload)" || true

etapa "4/7 Coleta das fontes novas"
# Uma fonte com erro não para as outras; a rodada termina com a lista das que falharam.
FALHARAM=(); AVISOS=()
for f in porto_paranagua conab_dados conab_logistico conab_armazens porto_santos anp_biocombustiveis ibge_sidra abiove secex portwatch wasde ons_hidrologia \
         clima clima_grade; do
  H "$f" || FALHARAM+=("$f")
done

etapa "5/7 Histórico dos portos (só o que ainda falta)"
if [[ " $* " == *" --sem-historico "* ]]; then
  echo "pulado (--sem-historico)"
else
  # Por ano fechado: só o ano com mês faltando é recarregado (recarga regrava as linhas, então nada
  # de recarga inteira). Ano corrente: recarrega se faltar mais de 2 meses (o mensário atrasa).
  ano="$(date +%Y)"; mes_atual="$(date +%-m)"
  for y in $(anos_com_buraco PORTO_SANTOS_MENSARIO 2010 $((ano - 1))); do
    echo "Santos: $y incompleto; carregando o ano"
    H porto_santos "$y-01-01" "$y-12-31" || FALHARAM+=("porto_santos ($y)")
  done
  s="$(meses_por_ano PORTO_SANTOS_MENSARIO "$ano-01-01" "$ano-12-31" | awk '{print $2}')"
  if (( mes_atual > 3 && ${s:-0} < mes_atual - 3 )); then
    echo "Santos: $ano com ${s:-0} meses; carregando o ano"
    H porto_santos "$ano-01-01" "$(date -d "$(date +%Y-%m-01) -1 day" +%F)" || FALHARAM+=("porto_santos ($ano)")
  fi
  echo "Santos: anos fechados conferidos desde 2010"
  # Paranaguá desde 2017 (antes o layout da APPA é outro). 2022-10 não tem resumo na APPA (SEM_RESUMO em
  # nivon.fontes.porto_paranagua). Ano sem pasta no documentador falha com o motivo (entra em FALHARAM).
  for y in $(anos_com_buraco PORTO_PARANAGUA_ESTATISTICA_MENSAL 2017 $((ano - 1)) 2022:11); do
    echo "Paranaguá: $y incompleto; carregando o ano"
    H porto_paranagua "$y-01-01" "$y-12-31" || FALHARAM+=("porto_paranagua ($y)")
  done
  echo "Paranaguá: anos fechados conferidos desde 2017"
  a="$(primeiro_mes ANP_PAINEL_PRODUTORES_BIOCOMBUSTIVEIS)"
  if [[ -n "$a" && "$a" < "2017-03" ]]; then echo "ANP biocombustíveis já tem histórico desde $a"
  else H anp_biocombustiveis 2017-01-01 "$(date +%F)" || FALHARAM+=("anp_biocombustiveis (histórico)"); fi
  i="$(primeiro_mes IBGE_SIDRA_SAFRA_ESTOQUES_MT)"
  if [[ -n "$i" && "$i" < "2010-03" ]]; then echo "IBGE SIDRA já tem histórico desde $i"
  else H ibge_sidra 2010-01-01 "$(date +%F)" || FALHARAM+=("ibge_sidra (histórico)"); fi
  # Exportação por porto (Comex Stat por URF) desde 2010, em faixas de 5 anos (teto de linhas por carga).
  u="$(primeiro_mes_serie SECEX_COMEXSTAT_EXPORTACAO secex.exportacao_porto_t)"
  if [[ -n "$u" && "$u" < "2010-03" ]]; then echo "Exportação por porto já tem histórico desde $u"
  else
    for b in 2010:2014 2015:2019 2020:2024; do
      H secex "${b%:*}-01-01" "${b#*:}-12-31" || FALHARAM+=("secex (histórico)")
    done
  fi
  v="$(primeiro_mes ABIOVE_BALANCO_MENSAL_COMPLEXO_SOJA)"
  if [[ -n "$v" && "$v" < "2010-03" ]]; then echo "ABIOVE já tem histórico desde $v"
  else H abiove 2010-01-01 "$(date +%F)" || FALHARAM+=("abiove (histórico)"); fi
  # WASDE como publicado em cada mês (ESMIS, XML desde jul/2010), em faixas de 2 anos (~25 edições).
  x="$(primeiro_mes USDA_WASDE_VINTAGE)"
  if [[ -n "$x" && "$x" < "2010-08" ]]; then echo "WASDE já tem histórico desde $x"
  else
    for b in 2010-07-01:2011-12-31 2012-01-01:2013-12-31 2014-01-01:2015-12-31 2016-01-01:2017-12-31 \
             2018-01-01:2019-12-31 2020-01-01:2021-12-31 2022-01-01:2023-12-31 2024-01-01:2025-12-31; do
      H wasde "${b%:*}" "${b#*:}" || FALHARAM+=("wasde (${b%%-*})")
    done
    H wasde 2026-01-01 "$(date +%F)" || FALHARAM+=("wasde (2026)")
  fi
  # Navios atracados (IMF PortWatch, AIS) desde 2019: Itacoatiara e demais portos sem line-up público.
  # Completo = 6 portos x dias desde 2019 (tolerância de 2%); carga parcial repete (MERGE, sem duplicar).
  w="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2019-01-01' AND dataset_id = 'IMF_PORTWATCH_PORTOS_DIARIO' AND JSON_VALUE(campos,'$.serie') = 'portwatch.escalas_granel'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  esperado=$(( 6 * ( ($(date -d '46 days ago' +%s) - $(date -d 2019-01-01 +%s)) / 86400 ) * 98 / 100 ))
  if (( ${w:-0} >= esperado )); then echo "PortWatch já tem histórico completo ($w dias-porto)"
  else
    echo "PortWatch: $w de ~$esperado dias-porto; carregando o que falta"
    H portwatch 2019-01-01 "$(date -d '46 days ago' +%F)" || FALHARAM+=("portwatch (histórico)")
  fi
  # Cotas dos rios (ANA telemetria) desde 2010, para as curvas históricas do relatório de Rios.
  # Um ano por execução (48 pedidos mensais, RAW ~60 MB); só roda enquanto houver menos de 3 anos.
  c="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = 'ANA_TELEMETRIA_BOLETIM' AND JSON_VALUE(campos,'$.serie') LIKE 'ana.cota_%'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  if (( ${c:-0} >= 4 * 365 * 3 )); then echo "Nível dos Rios: histórico presente ($c dias-estação)"
  else
    echo "Nível dos Rios: $c dias-estação; carregando 2010 em diante (um ano por vez, ~5 min cada)"
    for ano in $(seq 2010 "$(date +%Y)"); do
      fim="$ano-12-31"; [[ "$ano" == "$(date +%Y)" ]] && fim="$(date -d yesterday +%F)"
      H ana_telemetria "$ano-01-01" "$fim" || FALHARAM+=("ana_telemetria (histórico $ano)")
    done
  fi
  # Vazão e nível das usinas dos rios das hidrovias (ONS) desde 2010: um arquivo anual por pedido,
  # RAW reduzido às 5 usinas (~300 KB/ano). Completo = vazão natural de 5 usinas x dias desde 2010 (98%).
  o="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(*) FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = 'ONS_HIDROLOGIA_RESERVATORIOS' AND JSON_VALUE(campos,'$.serie') = 'ons.vazao_natural'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  esperado=$(( 5 * ( ($(date -d '2 days ago' +%s) - $(date -d 2010-01-01 +%s)) / 86400 ) * 98 / 100 ))
  if (( ${o:-0} >= esperado )); then echo "ONS hidrologia: histórico presente ($o dias-usina)"
  else
    echo "ONS hidrologia: $o de ~$esperado dias-usina; carregando 2010 em diante (faixas de 6 anos)"
    for b in 2010:2015 2016:2021; do
      H ons_hidrologia "${b%:*}-01-01" "${b#*:}-12-31" || FALHARAM+=("ons_hidrologia (${b%:*})")
    done
    H ons_hidrologia 2022-01-01 "$(date -d yesterday +%F)" || FALHARAM+=("ons_hidrologia (2022)")
  fi
  # Progresso semanal de safra (Conab) desde 2021, para o gráfico de evolução do relatório Plantio e Colheita.
  # Uma execução (ZIPs anuais 2021-2024 + páginas semanais desde 2025); só roda enquanto houver menos de 3 safras.
  s="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= '2021-01-01' AND JSON_VALUE(campos,'$.serie') = 'conab.progresso_safra' AND JSON_VALUE(campos,'$.entidade') = 'soja|semeadura|amostra_nacional'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  if (( ${s:-0} >= 60 )); then echo "Plantio e Colheita: histórico Conab presente ($s semanas de soja)"
  else
    echo "Plantio e Colheita: $s semanas de soja; carregando o progresso semanal desde 2021 (~10 min)"
    H conab_boletim 2021-06-01 "$(date +%F)" || FALHARAM+=("conab_boletim (histórico do progresso)")
  fi
  # Ajustes B3 (milho, soja, café, etanol) dos últimos 90 dias, do arquivo diário Preços referenciais
  # (~10 MB/dia). Uma semana por execução: o download a partir da nuvem pode ser lento e o job tem teto
  # de 50 min. Só roda se faltar.
  b="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY) AND JSON_VALUE(campos,'$.serie') = 'b3.cafe_b3'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  if (( ${b:-0} >= 55 )); then echo "B3: ajustes dos últimos 90 dias presentes ($b pregões)"
  else
    echo "B3: $b pregões nos últimos 90 dias; carregando uma semana por vez (~3 min cada)"
    ontem="$(date -d yesterday +%F)"
    for k in $(seq 13 -1 0); do
      ini="$(date -d "$ontem -$(( k * 7 + 6 )) days" +%F)"; fim="$(date -d "$ontem -$(( k * 7 )) days" +%F)"
      H b3 "$ini" "$fim" || FALHARAM+=("b3 (histórico $ini)")
    done
  fi
  # Diesel (ANP, CSV mensal por revenda) desde 2023: base dos gráficos do relatório Diesel.
  # Por trimestre: só o trimestre com semana faltando é recarregado (sábados contados por trimestre).
  # A coleta só guarda semana inteira dentro do período, então a carga vai de 6 dias antes a 5 dias
  # depois do trimestre: entram as duas semanas que atravessam a virada (até 5 CSVs de ~4 MB, abaixo
  # de 25 MB). 04/2026 não saiu na ANP e não conta como semana esperada.
  sem="$(bq query -q --nouse_legacy_sql --format=csv "SELECT FORMAT_DATE('%Y-%m', DATE_TRUNC(data_referencia, QUARTER)), COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia >= '2023-01-01' AND JSON_VALUE(campos,'$.serie') = 'anp.diesel_s10_cidade' AND JSON_VALUE(campos,'$.entidade') = 'MT|RONDONOPOLIS' GROUP BY 1" | tr -d '\r' | grep -E '^[0-9]{4}-[0-9]{2},[0-9]+$' | tr ',' ' ' || true)"
  fim_mes="$(date -d "$(date +%Y-%m-01) -1 day" +%F)"; diesel_ok=1
  for a in $(seq 2023 "$(date +%Y)"); do
    for t in 01 04 07 10; do
      ini="$a-$t-01"; [[ "$ini" > "$fim_mes" ]] && break
      fim="$(date -d "$ini +3 month -1 day" +%F)"; [[ "$fim" > "$fim_mes" ]] && fim="$fim_mes"
      esperado=0; d="$(date -d "$ini" +%F)"
      while [[ ! "$d" > "$fim" ]]; do
        [[ "$(date -d "$d" +%u)" == 6 && "${d:0:7}" != "2026-04" ]] && esperado=$(( esperado + 1 ))
        d="$(date -d "$d +1 day" +%F)"
      done
      tem="$(awk -v q="$a-$t" '$1 == q {print $2}' <<<"$sem")"
      if (( ${tem:-0} < esperado )); then
        diesel_ok=0; echo "Diesel: trimestre $ini com ${tem:-0} de $esperado semanas; carregando"
        de="$ini"; [[ "$ini" > "2023-01-01" ]] && de="$(date -d "$ini -6 day" +%F)"
        fim="$(date -d "$ini +3 month +5 day" +%F)"; [[ "$fim" > "$fim_mes" ]] && fim="$fim_mes"
        H anp "$de" "$fim" || FALHARAM+=("anp (histórico $ini)")
      fi
    done
  done
  if (( diesel_ok )); then echo "Diesel: histórico presente desde 2023 (todos os trimestres)"; fi
  # MDF-e (ANTT) desde jul/2024 no recorte de 11/12/2026 (origem só MT, + Humaitá, óleo, etanol e
  # fertilizantes; registros com extra.recorte). Mês completo = chegadas, saídas e mercado interno (todos os destinos)
  # no recorte novo (fertilizante pode legitimamente não ter linha) (a comparação com o ano anterior precisa do mesmo recorte; o boletim ignora o antigo). Só os meses
  # incompletos até o mês passado são carregados, em blocos de até 3 meses seguidos: o painel público às
  # vezes recusa consulta pesada (capacidade) e o coletor espera e tenta de novo, o que precisa caber em 15 min.
  mdfe="$(bq query -q --nouse_legacy_sql --format=csv "SELECT FORMAT_DATE('%Y-%m', data_referencia) FROM \`$T\` WHERE data_referencia >= '2024-07-01' AND dataset_id = 'ANTT_PAINEL_MOVIMENTACAO_CARGAS' AND JSON_VALUE(campos,'$.serie') IN ('antt_mdfe.chegada_t','antt_mdfe.saida_t','antt_mdfe.mi_destino_t') AND JSON_VALUE(campos,'$.recorte') >= '2026-12-11' GROUP BY 1 HAVING COUNT(DISTINCT JSON_VALUE(campos,'$.serie')) = 3" | tr -d '\r' | grep -E '^[0-9]{4}-[0-9]{2}$' || true)"
  mdfe_falta=(); m="2024-07"; ultimo="$(date -d "$(date +%Y-%m-01) -1 month" +%Y-%m)"
  while [[ ! "$m" > "$ultimo" ]]; do
    grep -qx "$m" <<<"$mdfe" || mdfe_falta+=("$m")
    m="$(date -d "$m-01 +1 month" +%Y-%m)"
  done
  if (( ${#mdfe_falta[@]} == 0 )); then echo "MDF-e: histórico no recorte novo completo desde jul/2024"
  else
    echo "MDF-e: ${#mdfe_falta[@]} mês(es) incompletos no recorte novo; carregando em blocos de até 3 meses (~5 a 12 min cada; a 1ª vez, com o mercado interno, refaz o histórico inteiro)"
    bloco=()
    for k in $(seq 0 "${#mdfe_falta[@]}"); do
      m="${mdfe_falta[$k]:-}"
      if [[ -n "$m" && ${#bloco[@]} -gt 0 && ${#bloco[@]} -lt 3 && "$(date -d "${bloco[-1]}-01 +1 month" +%Y-%m)" == "$m" ]]; then
        bloco+=("$m"); continue
      fi
      if (( ${#bloco[@]} > 0 )); then
        ini="${bloco[0]}-01"; fim="$(date -d "${bloco[-1]}-01 +1 month -1 day" +%F)"
        H antt_mdfe "$ini" "$fim" || FALHARAM+=("antt_mdfe ($ini a $fim)")
      fi
      bloco=(); if [[ -n "$m" ]]; then bloco=("$m"); fi
    done
  fi
  # Focos de queimada (INPE, satélite de referência) desde 2010. O relatório de Clima usa os últimos 10 anos.
  # Anos fechados em blocos (arquivo anual por ano); o ano corrente por mês (um arquivo por dia).
  a="$(date +%Y)"; ontem="$(date -d yesterday +%F)"
  q="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia BETWEEN '2010-01-01' AND '$((a - 1))-12-31' AND JSON_VALUE(campos,'$.serie') = 'inpe.focos_ref'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  qa="$(bq query -q --nouse_legacy_sql --format=csv "SELECT COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia BETWEEN '$a-01-01' AND '$ontem' AND JSON_VALUE(campos,'$.serie') = 'inpe.focos_ref'" | tr -d '\r' | grep -Eo '^[0-9]+$' | tail -n 1 || true)"
  dias_ano=$(( ($(date -d "$ontem" +%s) - $(date -d "$a-01-01" +%s)) / 86400 + 1 ))
  if (( ${q:-0} >= (a - 2010) * 365 * 98 / 100 )); then echo "Queimadas: histórico até $((a - 1)) presente ($q dias)"
  else
    echo "Queimadas: $q dias até $((a - 1)); carregando 2010-$((a - 1)) (~5 min)"
    H inpe_queimadas 2010-01-01 2015-12-31 || FALHARAM+=("inpe_queimadas (2010-2015)")
    H inpe_queimadas 2016-01-01 2020-12-31 || FALHARAM+=("inpe_queimadas (2016-2020)")
    H inpe_queimadas 2021-01-01 "$((a - 1))-12-31" || FALHARAM+=("inpe_queimadas (2021-$((a - 1)))")
  fi
  if (( dias_ano <= 7 || ${qa:-0} >= dias_ano - 5 )); then echo "Queimadas: $a presente ($qa de $dias_ano dias)"
  else
    # Ano corrente = um arquivo por dia (todos os satélites; grandes na seca): carga por mês, só os meses
    # com buraco, para cada execução caber no limite de 15 min do coletor.
    echo "Queimadas: $a com $qa de $dias_ano dias; conferindo mês a mês"
    qm="$(bq query -q --nouse_legacy_sql --format=csv "SELECT EXTRACT(MONTH FROM data_referencia), COUNT(DISTINCT data_referencia) FROM \`$T\` WHERE data_referencia BETWEEN '$a-01-01' AND '$ontem' AND JSON_VALUE(campos,'$.serie') = 'inpe.focos_ref' GROUP BY 1" | tr -d '\r' | grep -E '^[0-9]+,[0-9]+$' | tr ',' ' ' || true)"
    if [[ -z "$qm" && "${qa:-0}" -gt 0 ]]; then
      echo "Queimadas: consulta por mês falhou; recarga do ano adiada para a próxima rodada"
      FALHARAM+=("inpe_queimadas (consulta por mês)")
    else
      cargas_inpe=0
      for m in $(seq 1 "$(date -d "$ontem" +%-m)"); do
        ini="$(printf '%s-%02d-01' "$a" "$m")"; fim="$(date -d "$ini +1 month -1 day" +%F)"
        tol=2  # mês fechado: até 2 dias sem arquivo no INPE não provocam recarga em toda rodada
        if [[ "$fim" > "$ontem" ]]; then fim="$ontem"; tol=1; fi
        esp="$(date -d "$fim" +%-d)"
        tem="$(awk -v x="$m" '$1 == x {print $2}' <<<"$qm")"
        if (( ${tem:-0} < esp - tol )); then
          cargas_inpe=$((cargas_inpe + 1))
          H inpe_queimadas "$ini" "$fim" || FALHARAM+=("inpe_queimadas ($ini a $fim)")
        fi
      done
      if (( cargas_inpe == 0 )); then echo "Queimadas: $a só com dias isolados sem arquivo; nada a recarregar"; fi
    fi
  fi
  # Chuva e solo desde 2010 (reanálise ERA5), para a média de referência 2010-2024 do relatório de Clima.
  # Por ano, só as cidades sem o ano completo; anos seguidos com as mesmas cidades vão juntos até
  # 25 cidade-anos e 13 cidades por execução (~25 MB no staging: acima disso o MERGE passa do teto).
  # A Open-Meteo tem cota por hora e por dia: execução recusada por cota falha na hora com o motivo
  # e entra na próxima rodada (pode levar 2 dias para fechar tudo).
  clima_fim="$(date -d "$(date +%Y-%m-01) -1 day" +%F)"; clima_ano="${clima_fim%%-*}"  # fim do mês anterior
  todas="$(PYTHONPATH=src python3 -c 'from nivon.fontes.clima_open_meteo import MUNICIPIOS; print(" ".join(MUNICIPIOS))')"
  completos="$(bq query -q --nouse_legacy_sql --format=csv --max_rows=5000 "SELECT JSON_VALUE(campos,'$.entidade') AS e, EXTRACT(YEAR FROM data_referencia) AS a FROM \`$T\` WHERE data_referencia BETWEEN '2010-01-01' AND '$clima_fim' AND JSON_VALUE(campos,'$.serie') = 'clima.acum_15d' GROUP BY e, a HAVING COUNT(DISTINCT data_referencia) >= 0.98 * (DATE_DIFF(LEAST(DATE(a, 12, 31), DATE '$clima_fim'), DATE(a, 1, 1), DAY) + 1)" | tr -d '\r' | tail -n +2 || true)"
  # Orçamento por rodada (~75 cidade-anos cabe na cota horária). Grupo que falha é pulado (entra em
  # FALHARAM e na próxima rodada); 2 falhas seguidas = cota esgotada, e o resto fica para a próxima.
  pendentes=0; grupo=""; g_ini=""; g_fim=""; g_anos=0; clima_orcamento=75; clima_parou=""
  clima_seguidas=0; clima_faltam=0; clima_feitos=0
  carregar_grupo() {
    [[ -n "$grupo" && -z "$clima_parou" ]] || return 0
    local cs=($grupo) k parte n
    for (( k = 0; k < ${#cs[@]}; k += 13 )); do  # ano com muitas cidades: até 13 por execução
      parte="${cs[*]:k:13}"; n=$(( $(wc -w <<<"$parte") * g_anos ))
      if (( n > clima_orcamento )); then
        clima_parou="orçamento"; echo "Clima: limite desta rodada atingido; o restante (a partir de $g_ini) entra na próxima rodada"
        return 0
      fi
      echo "Clima $g_ini-${g_fim%%-*}: carregando $(wc -w <<<"$parte") cidade(s): $parte"
      clima_orcamento=$(( clima_orcamento - n ))
      if H clima "$g_ini-01-01" "$g_fim" "NIVON_CLIMA_MUNICIPIOS=${parte// /,}"; then
        clima_feitos=$(( clima_feitos + n )); clima_seguidas=0
      else
        clima_seguidas=$(( clima_seguidas + 1 ))
        FALHARAM+=("clima (histórico $g_ini-${g_fim%%-*}: ${parte// /,})")
        if (( clima_seguidas >= 2 )); then
          clima_parou="falha"; echo "Clima: 2 falhas seguidas (cota da Open-Meteo?); o restante entra na próxima rodada"
          return 0
        fi
      fi
    done
  }
  for ano in $(seq 2010 "$clima_ano"); do
    fim="$ano-12-31"; (( ano == clima_ano )) && fim="$clima_fim"
    faltam=""; for c in $todas; do grep -qx "$c,$ano" <<<"$completos" || faltam+="${faltam:+ }$c"; done
    if [[ -z "$faltam" ]]; then carregar_grupo; grupo=""; continue; fi
    pendentes=1
    n=$(wc -w <<<"$faltam"); clima_faltam=$(( clima_faltam + n ))
    if [[ "$faltam" == "$grupo" ]] && (( n * (g_anos + 1) <= 25 )); then g_fim="$fim"; g_anos=$((g_anos + 1))
    else carregar_grupo; grupo="$faltam"; g_ini="$ano"; g_fim="$fim"; g_anos=1; fi
  done
  carregar_grupo
  if (( pendentes )); then
    resto=$(( clima_faltam - clima_feitos ))
    (( resto > 0 )) && AVISOS+=("Clima: histórico incompleto, faltam $resto cidade-anos (2010-$clima_ano); rode a rodada de novo amanhã")
  else
    echo "Clima: histórico 2010-$clima_ano completo nas $(wc -w <<<"$todas") cidades"
  fi
fi

etapa "6/7 Relatórios (todos os módulos, HTML + PDF)"
exige_login
gcloud run jobs execute nivon-boletim --region="$R" --wait --format=none \
  --args=-m,nivon.carga.edicao_boletim,--todos-modulos
# Resultado da entrega por e-mail (linha JSON final do job; nunca contém a senha).
# Cloud Run grava a linha JSON do stdout como jsonPayload (não textPayload).
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-boletim" AND jsonPayload.boletim.edicao:*' \
  --project="$P" --limit=1 --freshness=30m --format=json |
  python3 -c 'import json,sys
r=json.load(sys.stdin)
b=r[0]["jsonPayload"]["boletim"] if r else {}
m={"ENVIADO":"ENVIADO (%s PDFs) - confira a caixa de entrada" % b.get("email_anexos"),
   "NAO_CONFIGURADO":"NAO ENVIADO: job sem os segredos de e-mail (rode a rodada de novo e cadastre)",
   "SEM_PDF":"NAO ENVIADO: nenhum PDF gerado (%s)" % b.get("erro_pdf"),
   "FALHA":"FALHOU: %s" % b.get("erro_email")}
print("E-mail:", m.get(b.get("email"), "sem registro do job"))'
D="$HOME/NIVON_relatorios/$(TZ=America/Sao_Paulo date +%F)"
mkdir -p "$D"
gcloud storage cp "gs://$B/boletim/teste/*.pdf" "$D/" --quiet
ls -1 "$D"
if command -v cloudshell >/dev/null 2>&1; then
  cloudshell download "$D/ultimo.pdf" || true   # abre o download do boletim completo no navegador
fi

etapa "7/7 Conferência"
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT dataset_id, COUNT(DISTINCT JSON_VALUE(campos,'$.serie')) AS series, COUNT(*) AS linhas, MIN(data_referencia) AS de, MAX(data_referencia) AS ate FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND (dataset_id IN ('CEPEA_HISTORICO_INFORMADO_XLS','CEPEA_PREMIO_HISTORICO_INFERIDO','IMEA_HISTORICO_INFORMADO_XLS','FRETES_INFORMADOS_HISTORICO_PDF','FRETES_INFORMADOS_SEMANAL_CSV','PORTO_SANTOS_MENSARIO','PORTO_PARANAGUA_ESTATISTICA_MENSAL','CONAB_PORTAL_DADOS_ABERTOS','CONAB_BOLETIM_LOGISTICO','ANP_PAINEL_PRODUTORES_BIOCOMBUSTIVEIS','IBGE_SIDRA_SAFRA_ESTOQUES_MT','ABIOVE_BALANCO_MENSAL_COMPLEXO_SOJA') OR JSON_VALUE(campos,'$.fonte') = 'antt_mdfe') GROUP BY 1 ORDER BY 1" || echo "(consulta de conferência falhou; a coleta não é afetada)"
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT JSON_VALUE(campos,'$.fonte') AS porto, data_referencia AS mes, JSON_VALUE(campos,'$.entidade') AS item, valor FROM \`$T\` WHERE data_referencia >= '2026-08-01' AND dataset_id IN ('PORTO_SANTOS_MENSARIO','PORTO_PARANAGUA_ESTATISTICA_MENSAL') AND JSON_VALUE(campos,'$.entidade') IN ('soja|exportacao','milho|exportacao','adubo|importacao') ORDER BY 1,2,3" || echo "(consulta de conferência falhou; a coleta não é afetada)"
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT data_referencia AS mes, JSON_VALUE(campos,'$.entidade') AS rota, valor, JSON_VALUE(campos,'$.valor_mes_anterior') AS mes_ant FROM \`$T\` WHERE data_referencia >= '2026-09-01' AND dataset_id = 'CONAB_BOLETIM_LOGISTICO' AND JSON_VALUE(campos,'$.origem') = 'SORRISO (MT)' ORDER BY 2" || echo "(consulta de conferência falhou; a coleta não é afetada)"
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT JSON_VALUE(campos,'$.serie') AS serie, JSON_VALUE(campos,'$.entidade') AS item, MAX(data_referencia) AS ultimo, ARRAY_AGG(valor ORDER BY data_referencia DESC LIMIT 1)[OFFSET(0)] AS valor FROM \`$T\` WHERE data_referencia >= '2025-06-01' AND JSON_VALUE(campos,'$.entidade') IN ('MT|milho','MT|cana_de_acucar','MT|oleo_de_soja','MT|total','MT|anidro','MT|hidratado','Sorriso|soja','Sorriso|milho','soja|processamento|ajustado','soja|processamento|reportado') AND (JSON_VALUE(campos,'$.serie') LIKE 'anp_bio.%' OR JSON_VALUE(campos,'$.serie') LIKE 'ibge.%' OR JSON_VALUE(campos,'$.serie') LIKE 'secex.exportacao_municipio_t' OR JSON_VALUE(campos,'$.serie') = 'abiove.balanco_mensal') GROUP BY 1,2 ORDER BY 1,2" || echo "(consulta de conferência falhou; a coleta não é afetada)"
bq query -q --nouse_legacy_sql --format=pretty \
  "SELECT JSON_VALUE(campos,'$.porto') AS porto, EXTRACT(YEAR FROM data_referencia) AS ano, ROUND(SUM(IF(JSON_VALUE(campos,'$.sh4')='1201',SAFE_CAST(valor AS FLOAT64),0))/1e6,2) AS soja_mt, ROUND(SUM(IF(JSON_VALUE(campos,'$.sh4')='1005',SAFE_CAST(valor AS FLOAT64),0))/1e6,2) AS milho_mt, MIN(data_referencia) AS de, MAX(data_referencia) AS ate FROM \`$T\` WHERE data_referencia >= '2010-01-01' AND dataset_id = 'SECEX_COMEXSTAT_EXPORTACAO' AND JSON_VALUE(campos,'$.serie') = 'secex.exportacao_porto_t' AND JSON_VALUE(campos,'$.porto') IN ('santarem','itaqui_sao_luis','sao_francisco_do_sul','tubarao_vitoria','vila_do_conde_belem') AND EXTRACT(YEAR FROM data_referencia) IN (2010, 2025, 2026) GROUP BY 1,2 ORDER BY 1,2" || echo "(consulta de conferência falhou; a coleta não é afetada)"

echo
echo "PDFs no Cloud Shell: $D"
echo "Boletim completo (login do dono): https://storage.cloud.google.com/$B/boletim/teste/ultimo.pdf"
echo "Boletim do dia (automático, 06:40 Brasília): https://storage.cloud.google.com/$B/boletim/ultimo.pdf"
for a in "${AVISOS[@]}"; do echo "AVISO: $a"; done
if ((${#FALHARAM[@]})); then
  echo "TERMINOU COM FALHA EM: ${FALHARAM[*]} (erro de cada uma logo abaixo do nome, nas etapas 4 e 5)"
  echo "Nada a fazer aqui: as falhas ficam em saude_fontes e a rotina 'Manutenção do NIVON' (02:40 e 14:40)"
  echo "reproduz, corrige e abre uma PR por item; o que depender de você chega como BLOQUEADO no relatório dela."
  exit 1
fi
echo PRONTO
