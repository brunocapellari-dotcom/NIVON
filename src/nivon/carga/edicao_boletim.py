"""Cloud Run Job `nivon-boletim`: monta a edição do dia e grava HTML/texto privados no GCS.

Lê `nivon_observacoes` (BigQuery) e a saúde das fontes, chama o montador puro
(`nivon.terminal.boletim`) e grava **um relatório por módulo do dia** (Mercado com notícias,
Rios, Clima, Portos...) em `gs://<bucket>/boletim/AAAA-MM-DD/<relatorio>.html` e na cópia
fixa `boletim/<relatorio>.html`, mais o índice `boletim/ultimo.html` (e `AAAA-MM-DD.html`) com
o link de cada relatório e o texto `AAAA-MM-DD.txt`. Nada é público: o objeto herda o IAM
privado do bucket; os links usam storage.cloud.google.com (exige login do dono).
Cada relatório sai também em PDF de distribuição (`<relatorio>.pdf`, mais o boletim completo
`AAAA-MM-DD.pdf` / `ultimo.pdf`): cabeçalho com a data de divulgação, sem notas de fonte, avisos
internos, rodapé técnico, versão ou marca de uso interno. O PDF é renderizado sem rede (nenhum
recurso externo é buscado). Entrega por e-mail/mensagem fica para quando o canal for escolhido.

Fim de semana/feriado: gera de novo a edição do último dia útil (marcada), para
quem abrir o link ver o fechamento mais recente.
Fail-closed: sem NIVON_BOLETIM_HABILITADO=true nada é lido nem gravado.
"""
from __future__ import annotations

from collections import Counter
import argparse
import html
import json
import math
import os
import re
import statistics
import string
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.carga import entrega_email, grafico_rios, mapa_br, mapa_clima, previsao_colheita
from nivon.carga.coletor import FOLGA, PROJETO_ESPERADO, registrar_saude, ultimas_execucoes_ok
from nivon.carga.registro_fontes import FONTES
from nivon.carga.fretes_informados import SERIE_SEMANAL
from nivon.fontes import usda as usda_fonte
from nivon.nucleo import config
from nivon.terminal import boletim

SP = ZoneInfo("America/Sao_Paulo")
JANELA_DIAS = 400  # séries mensais (Conab, Secex, ANTT) precisam de ~1 ano para variação
# Teto por consulta. O BigQuery compara com a ESTIMATIVA (que ignora o clustering), e a janela longa (~6 anos
# para médias de 5 anos) lê o JSON de todas as partições: 15/12/2026 a estimativa passou de 500 MB para 570 MB
# com a carga do Mercado Interno e o boletim caiu. 2 GB cobre a tabela inteira hoje (~1,6 GB) a ~US$ 0,01 por
# consulta; o teste test_limite_cobre_janela_longa_da_tabela marca o teto antes de a tabela crescer além disso.
LIMITE_BYTES = 2_000_000_000
PREFIXO = "boletim"
URL_GCS = "https://storage.cloud.google.com"
# Resumo de Mercado da especificação = cotações + notícias, num relatório só.
RELATORIO_DO_MODULO = {"resumo_mercado": "mercado", "noticias": "mercado"}
NOME_RELATORIO = {"mercado": "Resumo de Mercado"}
_MODULOS = {
    "resumo_mercado": "Mercado", "noticias": "Notícias", "hidrologia": "Nível dos Rios", "clima": "Previsão do Tempo",
    # nomes do pacote visual de 16/12 (cabeçalho, índice e assunto do e-mail)
    "portos": "Line-up dos Portos", "exportacao": "Comércio Exterior", "combustiveis": "Diesel",
    "fretes": "Fretes Rodoviários", "safra_brasil": "Plantio e Colheita — Brasil",
    "safra_eua_argentina": "Safra e Comércio Internacional",
    "fluxo_rodoviario": "Fluxo Rodoviário",
    "especial_mensal": "Especial Mensal",
}


def data_edicao(hoje: date, feriados=frozenset()) -> tuple[date, bool]:
    """(data da edição, é_repeticao). Fora de dia útil repete o último dia útil."""
    d = hoje
    while not boletim.dia_util(d, feriados):
        d -= timedelta(days=1)
    return d, d != hoje


# Frescor pela série (ED-02). O catálogo não tem cadência de publicação por fonte/série: `intervalo_h` é o
# intervalo do COLETOR (Secex roda a cada 24 h, mas publica uma vez por mês), então não serve de cadência.
# A cadência de cada série é derivada das próprias observações que o boletim já consultou (sem consulta extra):
# mediana dos intervalos, em dias, entre datas de referência distintas na janela. Série marcada como mensal no
# catálogo (`comparar_anos` ou `serie_mensal`) tem cadência de pelo menos CADENCIA_MENSAL_DIAS, para que uma
# fonte mensal nunca seja julgada como diária. Atraso aceito = max(cadência x ATRASO_FATOR_CADENCIA,
# cadência + ATRASO_FOLGA_DIAS): diária -> 5 dias (cobre fim de semana + feriado); semanal -> 17,5 dias;
# mensal -> 77,5 dias (mês M publicado ao longo do mês M+1, conferido até a publicação de M+1).
ATRASO_FATOR_CADENCIA = 2.5
ATRASO_FOLGA_DIAS = 4
CADENCIA_MENSAL_DIAS = 31


def cadencia_dias(datas, meta: dict | None = None) -> float | None:
    """Cadência típica (dias) de uma série pelas datas de referência; None se não dá para decidir."""
    distintas = sorted(set(datas))
    intervalos = [(b - a).days for a, b in zip(distintas, distintas[1:])]
    cad = float(statistics.median(intervalos)) if intervalos else None
    if (meta or {}).get("comparar_anos") or (meta or {}).get("serie_mensal"):
        cad = max(cad or 0.0, float(CADENCIA_MENSAL_DIAS))
    return cad


def atraso_maximo_dias(cadencia: float) -> float:
    return max(cadencia * ATRASO_FATOR_CADENCIA, cadencia + ATRASO_FOLGA_DIAS)


def _frescor_series(obs: list[dict], d: date, dados) -> tuple[dict[str, bool], dict[str, date]]:
    meta = config.series(dados)
    datas: dict[str, list[date]] = {}
    for o in obs:
        if (o.get("serie") in meta and o.get("valor") is not None and o.get("data_referencia") is not None
                and o["data_referencia"] <= d and o.get("situacao", "VALIDO") == "VALIDO"):
            datas.setdefault(o["serie"], []).append(o["data_referencia"])
    out: dict[str, bool] = {}
    atrasadas = {}
    for serie, ds in datas.items():
        cad = cadencia_dias(ds, meta[serie])
        if cad is None:
            continue
        fonte = meta[serie]["fonte"]
        ultima = max(ds)
        em_dia = (d - ultima).days <= atraso_maximo_dias(cad)
        out[fonte] = out.get(fonte, False) or em_dia
        if not em_dia:
            atrasadas[serie] = ultima
    return out, {s: ref for s, ref in atrasadas.items() if not out[meta[s]["fonte"]]}


def fontes_em_dia(obs: list[dict], d: date, dados) -> dict[str, bool]:
    """{fonte: alguma série dela usada na edição tem a referência mais recente dentro do atraso da cadência}.

    Só entram fontes decidíveis (série com cadência conhecida); fonte sem observação na edição, ou só com
    séries de uma data (cadência desconhecida), fica fora e segue a regra da execução OK (comportamento antigo).
    Regra "alguma série" (a referência mais recente das séries da fonte): uma série sazonal parada (ex.: crop
    progress na entressafra) não derruba a fonte inteira enquanto outra série dela segue publicando."""
    return _frescor_series(obs, d, dados)[0]


def series_atrasadas(obs: list[dict], d: date, dados) -> dict[str, date]:
    """Última referência das séries atrasadas de fontes sem nenhuma série em dia."""
    return _frescor_series(obs, d, dados)[1]


def _motivo_atraso(atrasadas: dict[str, date]) -> str | None:
    if not atrasadas:
        return None
    motivo = "dado atrasado: "
    for i, (serie, ref) in enumerate(sorted(atrasadas.items())):
        item = ("; " if i else "") + f"{serie} ({ref:%d/%m/%Y})"
        restantes = len(atrasadas) - i - 1
        sufixo = f"; +{restantes}" if restantes else ""
        if len(motivo + item + sufixo) > 500:
            return motivo + ("; " if i else "") + f"+{restantes + 1}"
        motivo += item
    return motivo


def fontes_frescas(ultimas: dict, agora: datetime, dados=None, obs: list[dict] | None = None,
                   d: date | None = None) -> set[str]:
    """Fontes do catálogo cujos coletores tiveram execução OK dentro do próprio intervalo e cujas séries
    da edição estão em dia com a própria cadência.

    O coletor só roda fonte vencida; "não rodou hoje" não é falha se a última coleta OK
    ainda está dentro do intervalo (mesma regra de coletor.fontes_vencidas). Uma execução OK que não trouxe
    dado novo não basta: com `obs` (as observações da própria edição) e `d`, a fonte também precisa ter a
    referência mais recente dentro do atraso da cadência (fontes_em_dia). Sem `obs`/`d`, ou fonte sem dado
    para decidir, vale só a execução (comportamento anterior).
    """
    dados = dados or config.carregar()
    ok_registro = {n for n, ult in ultimas.items()
                   if n in FONTES and ult is not None and ult <= agora and agora - ult < FONTES[n].intervalo + FOLGA}
    executou = {fid for fid, f in dados["fontes"].items()
                if f.get("coletor") and any(c in ok_registro for c in f["coletor"])}
    if obs is None or d is None:
        return executou
    em_dia = fontes_em_dia(obs, d, dados)
    return {fid for fid in executou if em_dia.get(fid, True)}


def janelas_longas(series: list[str], dados) -> dict[str, int]:
    """Janela mensal de (anos + 1) anos + 1 mês e histórico semanal da ANEC, em dias."""
    meta = config.series(dados)
    longas = {s: (meta[s]["comparar_anos"] + 1) * 366 + 31 for s in series if meta[s].get("comparar_anos")}
    # O sitemap da ANEC cobre 20xx. O histórico do módulo comporta 100 anos de semanas.
    if "anec.embarque_semanal" in series:
        longas["anec.embarque_semanal"] = 100 * 366
    return longas


def consultar_observacoes(projeto, dataset, d: date, series: list[str], longas: dict[str, int] | None = None, *,
                          cliente=None, sdk=None):
    """Última revisão de cada identidade (por data_coleta), só das séries pedidas.

    `longas` = {série: dias}: séries mensais que precisam de anos anteriores (comparação)."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    janelas = dict(longas or {})
    semanal = min(janelas.pop("anec.embarque_semanal", 0), (d - date(2000, 1, 1)).days)
    sql = (
        "SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS entidade, "
        "data_referencia, valor, natureza, "
        "JSON_VALUE(campos, '$.titulo') AS titulo, JSON_VALUE(campos, '$.link') AS link, "
        "JSON_VALUE(campos, '$.veiculo') AS veiculo, JSON_VALUE(campos, '$.posicao') AS posicao, "
        "JSON_VALUE(campos, '$.contrato') AS contrato, JSON_VALUE(campos, '$.vencimento') AS vencimento, "
        "JSON_VALUE(campos, '$.resumo') AS resumo, JSON_VALUE(campos, '$.categoria') AS categoria, "
        "SAFE_CAST(JSON_VALUE(campos, '$.relevancia') AS INT64) AS relevancia, "
        "SAFE_CAST(JSON_VALUE(campos, '$.posicao_home') AS INT64) AS posicao_home, "
        "JSON_VALUE(campos, '$.rio') AS rio, JSON_VALUE(campos, '$.hora_leitura') AS hora_leitura, "
        "JSON_VALUE(campos, '$.estado_referencia') AS estado_referencia, JSON_VALUE(campos, '$.nome') AS nome, "
        "JSON_VALUE(campos, '$.uf') AS uf, SAFE_CAST(JSON_VALUE(campos, '$.navios_chegados') AS INT64) AS navios_chegados, "
        "JSON_VALUE(campos, '$.semana_inicio') AS semana_inicio, JSON_VALUE(campos, '$.area_semeada') AS area_semeada, "
        "JSON_VALUE(campos, '$.semana_anterior') AS semana_anterior, "
        "JSON_VALUE(campos, '$.mesma_semana_ano_anterior') AS mesma_semana_ano_anterior, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.por_produto')) AS por_produto, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.principais')) AS principais, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.diaria')) AS diaria, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.grade')) AS grade, "
        "JSON_VALUE(campos, '$.produto') AS produto, "
        "JSON_VALUE(campos, '$.abrangencia') AS abrangencia, JSON_VALUE(campos, '$.safra') AS safra, "
        "JSON_VALUE(campos, '$.media_5_anos') AS media_5_anos, "
        # line-up por mês (17/12): navios do mês, base da data e hora da coleta (coleta repetida no mesmo dia)
        "SAFE_CAST(JSON_VALUE(campos, '$.navios_mes') AS INT64) AS navios_mes, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.base_mes')) AS base_mes, "
        "JSON_VALUE(campos, '$.data_coleta') AS data_coleta, JSON_VALUE(campos, '$.urf_nome') AS urf_nome, "
        # Argentina (MAGyP, 17/12): semanas do informe da campanha atual e da anterior
        "TO_JSON_STRING(JSON_QUERY(campos, '$.semanas')) AS semanas, "
        "TO_JSON_STRING(JSON_QUERY(campos, '$.semanas_anterior')) AS semanas_anterior, "
        "JSON_VALUE(campos, '$.campanha') AS campanha, JSON_VALUE(campos, '$.campanha_anterior') AS campanha_anterior, "
        # USDA ESR por destino (18/12): nome oficial do país e vendas líquidas da semana
        "JSON_VALUE(campos, '$.pais') AS pais, JSON_VALUE(campos, '$.vendas_semana') AS vendas_semana "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN DATE_SUB(@d, INTERVAL @janela_max DAY) AND @d "
        "AND ((JSON_VALUE(campos, '$.serie') = 'anec.embarque_semanal' "
        "AND ENDS_WITH(JSON_VALUE(campos, '$.entidade'), '|total')) "
        "OR data_referencia >= IF(JSON_VALUE(campos, '$.serie') IN UNNEST(@longas), "
        "DATE_SUB(@d, INTERVAL @janela_longa DAY), DATE_SUB(@d, INTERVAL @janela DAY))) "
        "AND JSON_VALUE(campos, '$.serie') IN UNNEST(@series) "
        # B3 coletada à noite (até 09/12/2026) gravou o ajuste do dia com a data do pregão anterior
        "AND NOT (JSON_VALUE(campos, '$.fonte') = 'b3' "
        "AND SUBSTR(JSON_VALUE(campos, '$.carimbo_b3'), 12, 2) >= '18' "
        "AND data_referencia < SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(JSON_VALUE(campos, '$.carimbo_b3'), 1, 10))) "
        # MDF-e: chegadas gravadas antes do recorte de 11/12/2026 (origem MT/RO/PA) não entram; sem isso, mês
        # sem linha no recorte novo (ex.: farelo do PA em Santarém) manteria o valor antigo como atual
        "AND NOT (JSON_VALUE(campos, '$.serie') IN ('antt_mdfe.chegada_t', 'antt_mdfe.chegada_origem_t') "
        "AND IFNULL(JSON_VALUE(campos, '$.recorte'), '') < '2026-12-11') "
        # Fretes: linhas "TIA / TIUB" gravadas como Araguari antes de 16/12/2026 (AGRO-02). O valor é do
        # corredor Araguari/Uberaba e foi regravado em `araguari_uberaba`; as antigas ficam no ledger, fora daqui
        "AND NOT (JSON_VALUE(campos, '$.serie') = 'fretes_informados.frete_historico' "
        "AND JSON_VALUE(campos, '$.coluna_pdf') = 'TIA / TIUB' "
        "AND ENDS_WITH(IFNULL(JSON_VALUE(campos, '$.entidade'), ''), '|araguari')) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    frete = "imea.frete_graos"
    out = []
    if frete in series:
        janela = max(janelas.pop(frete, 0), janelas.pop(SERIE_SEMANAL, 0)) or JANELA_DIAS
        # A visão já escolhe a vintage e trata cada publicação, inclusive a anterior.
        consulta = (f"SELECT entidade, data, valor, natureza FROM `{projeto}.nivon_core.frete_imea` "
                    "WHERE data BETWEEN DATE_SUB(@d, INTERVAL @janela DAY) AND @d")
        cfg = sdk.QueryJobConfig(query_parameters=[P("d", "DATE", d),
                                                  P("janela", "INT64", janela)],
                                 maximum_bytes_billed=LIMITE_BYTES)
        for r in cliente.query(consulta, job_config=cfg).result():
            out.append({"serie": frete, "entidade": r["entidade"], "data_referencia": r["data"],
                        "valor": r["valor"], "natureza": r["natureza"], "campos": {}})
        series = [serie for serie in series if serie not in (frete, SERIE_SEMANAL)]
        if not series:
            return out
    cfg = sdk.QueryJobConfig(
        query_parameters=[P("d", "DATE", d), P("janela", "INT64", JANELA_DIAS),
                          P("janela_max", "INT64", max([JANELA_DIAS, semanal, *janelas.values()])),
                          P("janela_longa", "INT64", max([JANELA_DIAS, *janelas.values()])),
                          sdk.ArrayQueryParameter("longas", "STRING", sorted(janelas)),
                          sdk.ArrayQueryParameter("series", "STRING", series)],
        maximum_bytes_billed=LIMITE_BYTES)
    for r in cliente.query(sql, job_config=cfg).result():
        campos = {k: r[k] for k in ("titulo", "link", "veiculo", "posicao", "contrato", "vencimento", "resumo", "categoria",
                                      "relevancia", "posicao_home", "rio", "hora_leitura",
                                      "estado_referencia", "nome", "uf", "navios_chegados", "semana_anterior",
                                      "mesma_semana_ano_anterior", "por_produto", "principais", "produto", "abrangencia",
                                      "diaria", "grade", "safra", "media_5_anos", "navios_mes", "base_mes",
                                      "data_coleta", "urf_nome", "semanas", "semanas_anterior", "campanha",
                                      "campanha_anterior", "pais", "vendas_semana", "semana_inicio", "area_semeada")
                  if r[k] is not None and r[k] != "null"}
        for k in ("por_produto", "principais", "diaria", "grade", "base_mes", "semanas", "semanas_anterior"):
            if isinstance(campos.get(k), str):
                campos[k] = json.loads(campos[k])
        out.append({"serie": r["serie"], "entidade": r["entidade"], "data_referencia": r["data_referencia"],
                    "valor": r["valor"], "natureza": r["natureza"], "campos": campos})
    return out


CURVA_DESDE = date(2010, 1, 1)  # início do histórico de telemetria carregado (ana_telemetria.HISTORICO_MIN)
_REF_CAMPOS = tuple(k for k, _, _ in grafico_rios.REFERENCIAS)


def consultar_curvas_rios(projeto, dataset, d: date, estacoes: list[str], *, cliente=None, sdk=None) -> dict:
    """{estação: {"serie": {dia: cota}, "referencias": {cota_95: ...}}} para o gráfico anual do relatório de Rios.

    Série: `ana.cota_<estação>` desde CURVA_DESDE (última revisão por identidade). Referências: as cotas do
    boletim da Sala de Situação mais recente da estação (campos do `ana.limite_<estação>`)."""
    if not estacoes:
        return {}
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    refs = ", ".join(f"JSON_VALUE(campos, '$.{k}') AS {k}" for k in _REF_CAMPOS)
    sql = (
        f"SELECT JSON_VALUE(campos, '$.serie') AS serie, data_referencia, valor, {refs} "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @desde AND @d AND JSON_VALUE(campos, '$.serie') IN UNNEST(@series) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    series = [f"ana.cota_{e}" for e in estacoes] + [f"ana.limite_{e}" for e in estacoes]
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(query_parameters=[P("desde", "DATE", CURVA_DESDE), P("d", "DATE", d),
                                               sdk.ArrayQueryParameter("series", "STRING", series)],
                             maximum_bytes_billed=LIMITE_BYTES)
    out = {e: {"serie": {}, "referencias": {}} for e in estacoes}
    ref_dia: dict[str, date] = {}
    for r in cliente.query(sql, job_config=cfg).result():
        tipo, _, est = str(r["serie"]).partition(".")[2].partition("_")
        if est not in out or r["valor"] is None:
            continue
        if tipo == "cota":
            out[est]["serie"][r["data_referencia"]] = Decimal(str(r["valor"]))
        elif tipo == "limite" and r["data_referencia"] >= ref_dia.get(est, date.min):
            cotas = {k: Decimal(str(r[k])) for k in _REF_CAMPOS if r[k] not in (None, "")}
            if cotas:  # boletim mais recente que trouxe as cotas de referência
                ref_dia[est], out[est]["referencias"] = r["data_referencia"], cotas
    return out


EVOLUCAO_DESDE = date(2021, 1, 1)  # início do histórico do progresso Conab carregado (conab.HISTORICO_MIN)


def consultar_evolucao_safra(projeto, dataset, d: date, entidades: list[str], *, cliente=None, sdk=None) -> dict:
    """{entidade: {safra: [(semana, %)]}} do total Conab (amostra_nacional), para o gráfico de evolução."""
    if not entidades:
        return {}
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    sql = (
        "SELECT JSON_VALUE(campos, '$.entidade') AS entidade, JSON_VALUE(campos, '$.safra') AS safra, "
        "data_referencia, valor "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @desde AND @d AND JSON_VALUE(campos, '$.serie') = 'conab.progresso_safra' "
        "AND JSON_VALUE(campos, '$.entidade') IN UNNEST(@ents) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(query_parameters=[P("desde", "DATE", EVOLUCAO_DESDE), P("d", "DATE", d),
                                               sdk.ArrayQueryParameter("ents", "STRING", sorted(entidades))],
                             maximum_bytes_billed=LIMITE_BYTES)
    out: dict[str, dict[str, list]] = {}
    for r in cliente.query(sql, job_config=cfg).result():
        if r["valor"] is None or not r["safra"]:
            continue
        out.setdefault(r["entidade"], {}).setdefault(r["safra"], []).append(
            (r["data_referencia"], Decimal(str(r["valor"]))))
    for por_safra in out.values():
        for pts in por_safra.values():
            pts.sort()
    return out


def anexar_evolucao(itens: list[dict], consultar) -> None:
    """Histórico do total Conab nos itens amostra_nacional. Falha = mapas sem gráfico (nunca sem boletim)."""
    alvo = {i["entidade"]: i for i in itens if i.get("item") == "conab.progresso_safra"
            and str(i.get("entidade") or "").endswith("|amostra_nacional")}
    if not alvo:
        return
    try:
        dados = consultar(sorted(alvo))
    except Exception as exc:
        print(json.dumps({"aviso": "EVOLUCAO_SAFRA_INDISPONIVEL", "erro": type(exc).__name__}))
        return
    for ent, i in alvo.items():
        if dados.get(ent):
            i["evolucao"] = dados[ent]


# Previsão de colheita (projeção NIVON, aprovada pelo dono em 18/12/2026): UFs da tabela por cultura; as duas
# primeiras viram gráfico. Histórico com a coluna "mesma semana do ano anterior" (preenche semanas faltantes).
PREVISAO_UFS = {"soja": (("mato_grosso", "Mato Grosso"), ("amostra_nacional", "Brasil (Conab)"),
                         ("goias", "Goiás"), ("parana", "Paraná")),
                "milho_1a": (("amostra_nacional", "Brasil (Conab)"), ("goias", "Goiás"),
                             ("minas_gerais", "Minas Gerais")),
                "algodao": (("mato_grosso", "Mato Grosso"), ("amostra_nacional", "Brasil (Conab)"),
                            ("goias", "Goiás"))}


def consultar_historico_progresso(projeto, dataset, d: date, entidades: list[str], *, cliente=None,
                                  sdk=None) -> list[tuple]:
    """[(entidade, semana, valor, mesma_semana_ano_anterior)] do progresso Conab até `d` (última coleta de cada
    semana), para a previsão de colheita."""
    if not entidades:
        return []
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    sql = (
        "SELECT JSON_VALUE(campos, '$.entidade') AS entidade, data_referencia, valor, "
        "SAFE_CAST(JSON_VALUE(campos, '$.mesma_semana_ano_anterior') AS FLOAT64) AS ant "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @desde AND @d AND JSON_VALUE(campos, '$.serie') = 'conab.progresso_safra' "
        "AND STARTS_WITH(identidade, 'conab.progresso_safra|') "
        "AND DATE(data_coleta, 'America/Sao_Paulo') <= @d "
        "AND JSON_VALUE(campos, '$.entidade') IN UNNEST(@ents) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(query_parameters=[P("desde", "DATE", EVOLUCAO_DESDE), P("d", "DATE", d),
                                               sdk.ArrayQueryParameter("ents", "STRING", sorted(entidades))],
                             maximum_bytes_billed=LIMITE_BYTES)
    return [(r["entidade"], r["data_referencia"], r["valor"], r["ant"])
            for r in cliente.query(sql, job_config=cfg).result()]


def anexar_previsao(itens: list[dict], consultar) -> None:
    """Previsão de colheita por cultura (PREVISAO_UFS) no item Brasil do plantio daquela cultura
    (i["previsao"] = [(nome da UF, resultado)]). Falha ou histórico curto = relatório sem a previsão."""
    alvo = {}
    for i in itens:
        partes = str(i.get("entidade") or "").split("|")
        if (i.get("item") == "conab.progresso_safra" and len(partes) == 3 and partes[0] in PREVISAO_UFS
                and partes[1] == "semeadura" and partes[2] == "amostra_nacional" and i.get("data_referencia")):
            alvo[partes[0]] = i
    if not alvo:
        return
    ents = sorted(f"{c}|{op}|{uf}" for c in alvo for uf, _ in PREVISAO_UFS[c] for op in ("semeadura", "colheita"))
    try:
        hist = previsao_colheita.Historico(consultar(ents))
    except Exception as exc:
        print(json.dumps({"aviso": "PREVISAO_COLHEITA_INDISPONIVEL", "erro": type(exc).__name__}))
        return
    for c, i in alvo.items():
        res = []
        for uf, nome in PREVISAO_UFS[c]:
            try:
                r = previsao_colheita.prever(hist, c, uf, i["data_referencia"])
            except Exception as exc:  # um estado com série estranha não derruba os outros
                print(json.dumps({"aviso": "PREVISAO_COLHEITA_UF", "cultura": c, "uf": uf,
                                  "erro": type(exc).__name__}))
                r = None
            if r:
                res.append((nome, r))
        if res:
            i["previsao"] = res


# Média de referência 2010-2024 (decisão do Bruno em 15/12/2026: histórico só de 2010 em diante). Não é a normal
# OMM 1991-2020: o relatório sempre mostra os anos usados ao lado do "% do normal".
NORMAL_ANOS = (2010, 2024)
NORMAL_MIN_ANOS = 13  # de 15: carga parcial do histórico não vira referência


def _datas_normal(d: date) -> dict[date, tuple[int, str]]:
    """Datas do acumulado de 15 dias nos anos da normal: no mesmo dia (últimos 15 dias) e 15 dias à frente
    (janela da previsão: o acumulado do dia d+15 cobre d..d+14). 29/02 fora dos bissextos fica de fora."""
    out = {}
    for ano in range(NORMAL_ANOS[0], NORMAL_ANOS[1] + 1):
        try:
            dia = d.replace(year=ano)
        except ValueError:
            continue
        out[dia] = (ano, "passado")
        out[dia + timedelta(days=15)] = (ano, "futuro")
    try:  # mesmo dia do ano passado (comparação em mm e do solo)
        out[d.replace(year=d.year - 1)] = (d.year - 1, "ano_anterior")
    except ValueError:
        pass
    return out


def normais_clima(linhas, d: date) -> dict:
    """{cidade: {"passado": mm, "futuro": mm, "anos": (primeiro, último, n)}} pela média dos anos da normal.

    `linhas` = (entidade, data_referencia, valor) do `clima.acum_15d` histórico (reanálise ERA5). Janela com
    menos de NORMAL_MIN_ANOS anos fica sem normal (nunca média de poucos anos apresentada como normal)."""
    datas = _datas_normal(d)
    acc: dict[str, dict[str, dict[int, float]]] = {}
    for linha in linhas:  # (entidade, dia, valor) de clima.acum_15d ou (serie, entidade, dia, valor)
        serie, ent, dia, v = linha if len(linha) == 4 else ("clima.acum_15d", *linha)
        if v is None or dia not in datas:
            continue
        ano, janela = datas[dia]
        if serie == "clima.umidade_solo":
            if janela == "futuro":
                continue
            janela = "solo" if janela == "passado" else "solo_ano_anterior"
        acc.setdefault(ent, {}).setdefault(janela, {})[ano] = float(v)
    out = {}
    for ent, js in acc.items():
        r = {}
        for janela, por_ano in js.items():
            if janela in ("ano_anterior", "solo_ano_anterior"):
                r[janela] = next(iter(por_ano.values()))
            elif len(por_ano) >= NORMAL_MIN_ANOS:
                r[janela] = sum(por_ano.values()) / len(por_ano)
                r[f"anos_{janela}"] = (min(por_ano), max(por_ano), len(por_ano))
        if r:
            out[ent] = r
    return out


def consultar_normais_clima(projeto, dataset, d: date, *, cliente=None, sdk=None) -> dict:
    """Normal de chuva (15 dias passados e 15 à frente) por cidade, a partir do histórico em BigQuery."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    datas = sorted(_datas_normal(d))
    sql = (
        "SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS entidade, "
        "data_referencia, valor "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @ini AND @fim AND data_referencia IN UNNEST(@datas) "
        "AND JSON_VALUE(campos, '$.serie') IN ('clima.acum_15d', 'clima.umidade_solo') "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(query_parameters=[P("ini", "DATE", datas[0]), P("fim", "DATE", datas[-1]),
                                               sdk.ArrayQueryParameter("datas", "DATE", datas)],
                             maximum_bytes_billed=LIMITE_BYTES)
    return normais_clima(((r["serie"], r["entidade"], r["data_referencia"], r["valor"])
                          for r in cliente.query(sql, job_config=cfg).result()), d)


def anexar_normais(itens: list[dict], consultar) -> None:
    """Média de referência 2010-2024 (NORMAL_ANOS) nas cidades do Clima MT. Falha = relatório sem comparação (nunca sem boletim)."""
    alvo = [i for i in itens if i["item"] in ("clima.acum_15d", "clima.previsao_15d", "clima.umidade_solo")
            and i.get("entidade")]
    if not alvo:
        return
    try:
        normais = consultar()
    except Exception as exc:
        print(json.dumps({"aviso": "NORMAIS_CLIMA_INDISPONIVEIS", "erro": type(exc).__name__}))
        return
    for i in alvo:
        n = normais.get(i["entidade"]) or {}
        if i["item"] == "clima.umidade_solo":
            if "solo" in n:
                i["normal"] = {"mm": n["solo"], "anos": n["anos_solo"]}
            if "solo_ano_anterior" in n:
                i["ano_anterior"] = n["solo_ano_anterior"]
            continue
        janela = "passado" if i["item"] == "clima.acum_15d" else "futuro"
        if janela in n:
            i["normal"] = {"mm": n[janela], "anos": n[f"anos_{janela}"]}
        if janela == "passado" and "ano_anterior" in n:
            i["ano_anterior"] = n["ano_anterior"]


# Relatório de Clima (pedido de 17/12): comparação em unidades físicas, sem índice "% normal". Para cada cidade:
# valor de 2026 | mesmo período do ano anterior | média 2010-2024 (NORMAL_ANOS), sempre na mesma janela de
# calendário e da reanálise ERA5. Chave -> (série, deslocamento do dia de referência). Diárias (tmax..urmin):
# média dos 7 dias d..d+6 de cada ano, só com os 7 dias presentes.
_COMP_JANELA = {"acum15": ("clima.acum_15d", 0),     # acumulado dos 15 dias antes de d
                "prev7": ("clima.acum_7d", 7),       # o acumulado do dia d+7 cobre d..d+6 (janela da previsão)
                "prev15": ("clima.acum_15d", 15),    # o do dia d+15 cobre d..d+14
                "solo": ("clima.umidade_solo", 0)}   # 06h do dia d, camada 7 a 28 cm
_COMP_DIARIA = {"tmax": "clima.tmax_dia", "tmin": "clima.tmin_dia", "urmed": "clima.ur_media_dia",
                "urmin": "clima.ur_min_dia"}
SOLO_ATUAL_DIAS = 25  # reanálise do solo mais recente aceita como "atual" (chega com ~5 dias de atraso)


def _no_ano(d: date, ano: int) -> date:
    """Mesmo dia do calendário em outro ano; 29/02 vira 28/02 nos anos não bissextos (nunca some o ano)."""
    try:
        return d.replace(year=ano)
    except ValueError:
        return d.replace(year=ano, day=28)


def _anos_comparacao(d: date) -> list[int]:
    return sorted(set(range(NORMAL_ANOS[0], NORMAL_ANOS[1] + 1)) | {d.year - 1})


def _datas_comparacao(d: date) -> list[date]:
    out = {d - timedelta(days=k) for k in range(1, SOLO_ATUAL_DIAS + 1)}
    for ano in _anos_comparacao(d):
        base = _no_ano(d, ano)
        out |= {base + timedelta(days=k) for k in (0, 7, 15)} | {base + timedelta(days=k) for k in range(7)}
        out |= {base - timedelta(days=k) for k in range(1, SOLO_ATUAL_DIAS + 1)}  # solo: dia da última reanálise
    return sorted(out)


def comparacoes_clima(linhas, d: date) -> dict:
    """{cidade: {chave: {"ant": valor do ano anterior, "med": média 2010-2024, "anos": n}, "solo_atual": (v, dia)}}.

    `linhas` = (serie, entidade, dia, valor) da reanálise. Média só com NORMAL_MIN_ANOS anos válidos (nunca média
    de poucos anos); ausência fica ausente, nunca zero."""
    por: dict[tuple[str, str], dict[date, float]] = {}
    for serie, ent, dia, v in linhas:
        if v is not None:
            por.setdefault((ent, serie), {})[dia] = float(v)
    out: dict[str, dict] = {}
    for ent in sorted({e for e, _ in por}):
        r: dict = {}
        recentes = sorted((dia, v) for dia, v in por.get((ent, "clima.solo_reanalise"), {}).items()
                          if d - timedelta(days=SOLO_ATUAL_DIAS) <= dia < d)
        recentes += sorted((dia, v) for dia, v in por.get((ent, "clima.umidade_solo"), {}).items()
                           if d - timedelta(days=SOLO_ATUAL_DIAS) <= dia < d and dia not in dict(recentes))
        if recentes:
            dia, v = max(recentes)
            r["solo_atual"] = (v, dia)
        for chave, (serie, desl) in _COMP_JANELA.items():
            vals = por.get((ent, serie), {})
            ref = d
            if chave == "solo":
                # mesma camada nos dois nomes (histórico antigo e reanálise diária); compara no mesmo dia do
                # calendário do "Atual" da cidade, nunca no dia da edição
                vals = {**vals, **por.get((ent, "clima.solo_reanalise"), {})}
                if "solo_atual" in r:
                    ref = r["solo_atual"][1]
            anos = {}
            for ano in _anos_comparacao(d):
                dia = _no_ano(ref, ref.year - d.year + ano) + timedelta(days=desl)
                if dia in vals:
                    anos[ano] = vals[dia]
            r[chave] = _resumo_anos(anos, d) | ({"dia": ref} if chave == "solo" else {})
        for chave, serie in _COMP_DIARIA.items():
            vals = por.get((ent, serie), {})
            anos = {}
            for ano in _anos_comparacao(d):
                base = _no_ano(d, ano)
                dias = [vals.get(base + timedelta(days=k)) for k in range(7)]
                if all(x is not None for x in dias):
                    anos[ano] = sum(dias) / 7
            r[chave] = _resumo_anos(anos, d)
        out[ent] = r
    return out


def _resumo_anos(anos: dict[int, float], d: date) -> dict:
    media = [v for a, v in anos.items() if NORMAL_ANOS[0] <= a <= NORMAL_ANOS[1]]
    return {"ant": anos.get(d.year - 1),
            "med": sum(media) / len(media) if len(media) >= NORMAL_MIN_ANOS else None, "anos": len(media)}


def consultar_comparacoes_clima(projeto, dataset, d: date, *, cliente=None, sdk=None) -> dict:
    """Ano anterior e média 2010-2024 de chuva, temperatura, umidade do ar e do solo (reanálise ERA5)."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    datas = _datas_comparacao(d)
    series = sorted({s for s, _ in _COMP_JANELA.values()} | set(_COMP_DIARIA.values()) | {"clima.solo_reanalise"})
    # umidade_solo: só a camada da reanálise (7 a 28 cm); a da previsão (9 a 27 cm) não se compara com ela
    sql = (
        "SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS entidade, "
        "data_referencia, valor "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @ini AND @fim AND data_referencia IN UNNEST(@datas) "
        "AND dataset_id = 'CLIMA_PREVISAO_MT' AND JSON_VALUE(campos, '$.serie') IN UNNEST(@series) "
        # só reanálise: o acumulado e o solo gravados ao vivo (modelo de previsão) têm a mesma identidade
        "AND STARTS_WITH(JSON_VALUE(campos, '$.modelo'), 'open-meteo historical') "
        "AND data_coleta < @corte "  # ponto no tempo: edição regerada não vê reanálise coletada depois
        "AND (JSON_VALUE(campos, '$.serie') != 'clima.umidade_solo' "
        "     OR STARTS_WITH(JSON_VALUE(campos, '$.camada'), '7 a 28')) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    corte = datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    cfg = sdk.QueryJobConfig(query_parameters=[P("ini", "DATE", datas[0]), P("fim", "DATE", datas[-1]),
                                               P("corte", "TIMESTAMP", corte),
                                               sdk.ArrayQueryParameter("datas", "DATE", datas),
                                               sdk.ArrayQueryParameter("series", "STRING", series)],
                             maximum_bytes_billed=LIMITE_BYTES)
    return comparacoes_clima(((r["serie"], r["entidade"], r["data_referencia"], r["valor"])
                              for r in cliente.query(sql, job_config=cfg).result()), d)


def anexar_comparacoes(itens: list[dict], consultar) -> None:
    """Põe as comparações por cidade nos itens de grade do Clima. Falha = colunas com '—' (nunca sem boletim).
    `consultar(ref)`: ref = data da previsão (a mesma do relatório), não o dia da edição, para as janelas baterem."""
    alvo = [i for i in itens if str(i.get("item", "")).startswith("clima.grade_")]
    ref = max((i["data_referencia"] for i in itens if str(i.get("item", "")).startswith("clima.")
               and not str(i.get("item")).startswith("clima.grade_") and i.get("data_referencia")), default=None)
    if not alvo or ref is None:
        return
    try:
        comp = consultar(ref)
    except Exception as exc:
        print(json.dumps({"aviso": "COMPARACOES_CLIMA_INDISPONIVEIS", "erro": type(exc).__name__}))
        return
    for i in alvo:
        i["comparacao"] = comp


_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
_SEMANA = ("Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo")
_MESES_LONGOS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
                 "outubro", "novembro", "dezembro")
# Resumo de Mercado: duas colunas de grupos de cotações (ordem de exibição); série fora daqui cai em "Outros".
COLUNAS_MERCADO = (
    (("Chicago — CBOT", ("cbot.soja_c1", "cbot.soja_c2", "cbot.milho_c1", "cbot.milho_c2",
                         "cbot.trigo_c1", "cbot.trigo_c2")),
     ("Nova York — ICE", ("ice.cafe_c1", "ice.cafe_c2", "ice.algodao_c1", "ice.algodao_c2",
                          "ice.acucar_c1", "ice.acucar_c2")),
     ("B3", ("b3.milho_b3", "b3.soja_b3", "b3.cafe_b3", "b3.etanol"))),
    (("Mercado físico — Brasil", ("cepea.soja_paranagua", "imea.soja_sorriso", "imea.paridade_soja_mt",
                                  "cepea.milho_campinas", "imea.milho_sorriso",
                                  "imea.algodao_pluma", "cepea.algodao_pluma", "cepea.trigo_parana",
                                  "cepea.acucar_cristal", "cepea.acucar_santos_fob", "cepea.cafe_arabica",
                                  "cepea.etanol_hidratado")),
     ("Câmbio e energia", ("dolar_fechamento.usd_brl_17h", "brent.brent_c1"))),
)
# nomes sem a fonte (pedido do Bruno, 09/12: nada de "CEPEA"/"IMEA" escrito no relatório)
ROTULO_CURTO = {"cepea.soja_paranagua": "Soja Paranaguá", "imea.soja_sorriso": "Soja Sorriso (MT)",
                "imea.paridade_soja_mt": "Paridade export. MT", "cepea.premio_paranagua": "Prêmio soja Paranaguá",
                "cepea.milho_campinas": "Milho Campinas (SP)", "imea.milho_sorriso": "Milho Sorriso (MT)",
                "imea.algodao_pluma": "Algodão pluma MT", "cepea.acucar_cristal": "Açúcar cristal (SP)",
                "cepea.algodao_pluma": "Algodão nacional", "cepea.trigo_parana": "Trigo Paraná",
                "cepea.acucar_santos_fob": "Açúcar export. Santos",
                "cepea.cafe_arabica": "Café arábica", "cepea.etanol_hidratado": "Etanol hidratado (semanal SP)",
                "imea.premio_santos_soja": "Prêmio soja Santos", "imea.premio_santos_milho": "Prêmio milho Santos",
                "dolar_fechamento.usd_brl_17h": "Dólar", "b3.etanol": "Etanol", "b3.di_futuro": "DI futuro",
                "b3.milho_b3": "Milho", "b3.soja_b3": "Soja", "b3.cafe_b3": "Café arábica"}
RESUMO_MAX = 105  # caracteres do resumo (≈2 linhas no cartão); com 8 notícias o Resumo de Mercado cabe em 1 página
_ICONES = {"noticias": "📰", "hidrologia": "🌊", "clima": "🌦️", "portos": "⚓", "exportacao": "🚢",
           "combustiveis": "⛽", "fretes": "🚚", "safra_brasil": "🌱", "safra_eua_argentina": "🌎", "fluxo_rodoviario": "🚛",
           "especial_mensal": "📊"}


_PDF_CSS = """
@page{size:A4;margin:88pt 21pt 38pt;
 /* rodapé: 36% + 28% (centrado) + 36% = caixas contíguas, filete de 0,6 pt contínuo */
 @top-center{content:element(cab);width:100%;vertical-align:bottom;padding-bottom:9pt}
 @bottom-left{content:"%RODAPE%";font-family:'Lato','DejaVu Sans',sans-serif;font-size:7.5pt;color:#586B60;
  border-top:0.6pt solid #C9A633;vertical-align:top;padding-top:5pt;width:36%}
 @bottom-center{content:"%CREDITO%";font-family:'Lato','DejaVu Sans',sans-serif;font-size:7.5pt;color:#586B60;
  border-top:0.6pt solid #C9A633;vertical-align:top;padding-top:5pt;width:28%}
 @bottom-right{content:counter(page) " / " counter(pages);font-family:'Lato','DejaVu Sans',sans-serif;
  font-size:8pt;font-weight:700;color:#20332A;border-top:0.6pt solid #C9A633;vertical-align:top;padding-top:5pt;
  text-align:right;width:36%}}
body{background:#fff;font-family:var(--nivon-fonte);font-size:9pt}
.pg{max-width:none;padding:0}
header{position:running(cab);margin:0}
.grade{grid-template-columns:1fr 1fr}
.cartao,tr,.nt-lista li{break-inside:avoid}.faixa{break-after:avoid}
.cartao{box-shadow:none}.rol{overflow:visible}
.faixa.qp,.cartao.qp{break-before:page}
.grade.um>.cartao:nth-child(2n+1):not(:first-child){break-before:page}
.rg{display:table;width:100%;table-layout:fixed}.rg-t,.rg-g{display:table-cell;vertical-align:top}.rg-t{width:37%}
.rg-t table.tab{font-size:8.5pt}.rg-t table.tab td{padding:3px 4px}
tr.sd,.cartao.vazio,table.cot.vazio{display:none}
.cols{display:table;width:100%;table-layout:fixed;border-spacing:0}.cols>.col{display:table-cell;vertical-align:top;width:50%}
.cols>.col:first-child{padding-right:4pt}.cols>.col+.col{padding-left:4pt}
table.cot{font-size:8.5pt;margin-bottom:4pt}table.cot th{font-size:9.5pt;padding:2.4pt 6pt}
table.cot td{padding:1.1pt 4pt}table.cot tr.c2 td{font-size:8pt}table.cot .bdg{font-size:8.5pt}table.cot td.u{font-size:7.5pt}
.nts{display:block;column-count:2;column-gap:8pt}.ntc{break-inside:avoid;margin-bottom:3.5pt;padding:3pt 7pt}
.ntc h4{font-size:9pt}.ntc .rs{font-size:7.8pt;line-height:1.2}.ntc small{font-size:7.5pt}.ntc .cat{font-size:7.5pt}
table.cot .ref{font-size:7.5pt}table.cot td.nm{white-space:nowrap}table.cot.fx{width:100%;table-layout:fixed}table.cot.fx td.nm{white-space:normal}.credito{margin-top:4px}
table.clima,table.cal{font-size:8pt}table.clima td,table.cal td{padding:2px 3px}table.cal td.dc{font-size:7.5pt}
h4.sub{font-size:9.5pt;margin:8px 0 3px;break-after:avoid}.enso,.alertas li,.alertas p{font-size:8.5pt}.leg{font-size:7.5pt}.cx{background:var(--nivon-analise);border:0.6pt solid var(--nivon-borda);border-radius:5pt;padding:6pt 10pt;margin:0 0 8pt;break-inside:avoid}.cx h4{margin:0 0 3pt;font-size:9pt;color:var(--nivon-primaria);text-transform:uppercase}.cx h5{margin:4pt 0 1pt;font-size:8.5pt;color:#805B13}.cx p{margin:0;font-size:8.5pt;line-height:1.35}.cx.al{background:#FFF5DB;border-color:#EBD9A6}.cx.al h4,.cx.al p{color:#805B13}.cx.an h4{font-size:10.5pt}.cx.an p{font-size:9.5pt}.cx.mt{background:none;border:0;padding:2pt 2pt}.cx.mt p{color:var(--nivon-texto-2)}
.graf,table.cal,table.clima{break-inside:avoid}
table.clima{table-layout:fixed}table.clima col.cn{width:22%}table.clima td.v{text-align:center}table.clima td.gs{border-left:1px solid var(--nivon-borda)}table.clima tr:nth-child(even):not(.rgc):not(.c2) td{background:var(--nivon-zebra)}table.clima tr.c2 td{white-space:normal;line-height:1.15}table.clima tr.c2 td.v{font-size:7.5pt;padding:2px 3px;text-align:center}table.clima td{padding:3px 3px}.nclima{font-size:7.5pt;margin:3px 2px 8px;line-height:1.35}.leg i.bl{width:11px;height:11px;border-radius:50%}
.mapas{display:table;width:100%;table-layout:fixed}.mapas>.mp{display:table-cell;width:50%;padding:0 4px 8px 0;vertical-align:top}
.mapas.mg>.mp:first-child{width:53%;padding-right:8px}.mapas.mg{break-inside:avoid}table.clima.cid{font-size:7.5pt}table.clima.cid td{padding:0.2pt 3pt;line-height:1.04;border-bottom:none}table.clima.cid tr.rgc td{font-size:7.5pt;padding:0.3pt 4pt;line-height:1.06}table.clima.cid tr.c2 td,table.clima.cid tr.c2 td.v{padding:1.5pt 3pt;line-height:1.1;vertical-align:bottom}table.clima.cid tr.c2 .u{font-weight:400;font-size:7.5pt;color:var(--nivon-texto-2)}.cartao.clm:not(.fg) .mapas.mg>.mp:first-child svg{max-height:205pt}.cartao.clm .mapas{padding:4pt 8pt 5pt}.cartao.clm .coment{margin:4pt 0 0}table.clima.cid td.nm{width:37%;white-space:nowrap;overflow:hidden}.chip{display:inline-block;width:7px;height:7px;border-radius:2px;margin-right:3px;vertical-align:0;border:0.3px solid #9aa39b}.escala{margin:2px 0 0}.escala .cores{display:flex;height:8px}.escala .fx{flex:1}.escala .rots{display:flex}.escala .rots span{flex:1;text-align:center;font-size:7.5pt;color:var(--nivon-texto)}.escala .un{font-size:7.5pt;color:var(--nivon-texto-2);text-align:right}
figure.mapa{break-inside:avoid;padding:5px}figure.mapa figcaption b{font-size:9.5pt}figure.mapa figcaption span{font-size:7.5pt}
"""
# emoji/pictogramas: a fonte do PDF não os tem (sairiam como quadrados)
_RX_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
# notas de fonte e avisos operacionais (markup gerado aqui; texto externo sempre escapado, nunca casa)
_RX_INTERNO = re.compile(r"<p class='(?:nota|aviso)[^']*'>.*?</p>", re.DOTALL)


_RX_ETQ_ATUALIZADO = re.compile(r" ?<span class='etq'>Atualizado em \d{2}/\d{2}</span>")


def _distribuicao(pagina: str, rodape: str, credito: str = "") -> str:
    # crédito vazio vira espaço fixo (\a0): a caixa do rodapé existe e o filete de 0,6 pt sai contínuo
    css = (_PDF_CSS.replace("%RODAPE%", re.sub(r'[^\w ·/,.-]', "", rodape))
           .replace("%CREDITO%", re.sub(r'[^\w ·/,.-]', "", credito or "") or "\\a0"))
    pagina = _RX_INTERNO.sub("", pagina).replace("</style>", css + "</style>", 1)
    pagina = pagina.replace("<span class='etq'>Reserva: ", "<span class='etq'>")  # jargão operacional
    # "Atualizado em" é aviso operacional (fonte sem coleta nova na hora da geração); a data do dado já aparece
    pagina = _RX_ETQ_ATUALIZADO.sub("", pagina)
    return _RX_EMOJI.sub("", pagina)


def _fetcher_sem_rede():
    """Busca de recurso do WeasyPrint que recusa tudo (http, file e qualquer data:), exceto PNG embutido na
    própria página (mapas de clima gerados aqui): o PDF nunca sai da página."""
    from weasyprint.urls import URLFetcher

    class SemRede(URLFetcher):
        def fetch(self, url, headers=None):
            if url.startswith("data:image/png;base64,"):  # conteúdo inline, decodificado sem rede
                return super().fetch(url, headers)
            raise ValueError("PDF sem recursos externos")

    return SemRede()


def gerar_pdfs(paginas: list[tuple[str, str]]) -> tuple[dict[str, bytes], bytes]:
    """[(slug, html de distribuição)] -> ({slug: pdf}, pdf completo com todos em sequência)."""
    from weasyprint import HTML  # extra [relatorio] da imagem
    busca = _fetcher_sem_rede()
    docs = {slug: HTML(string=h, url_fetcher=busca).render() for slug, h in paginas}
    individuais = {slug: doc.write_pdf() for slug, doc in docs.items()}
    if not docs:
        return {}, b""
    primeiro = next(iter(docs.values()))
    return individuais, primeiro.copy([pg for doc in docs.values() for pg in doc.pages]).write_pdf()


def _num_br(v: Decimal, casas: int = 2) -> str:
    s = f"{v:,.{casas}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _fmt(v: Decimal | None) -> str:
    if v is None:
        return "sem dado"
    return _num_br(v, 0 if abs(v) >= 100_000 else 2)


def _valor(v: Decimal | None, unidade: str | None) -> str:
    """Valor com a unidade no formato de mesa: R$ 136,75/sc, 1.273,25 ¢/bu, US$ 95,33/barril."""
    if v is None:
        return "sem dado"
    u = unidade or ""
    if u == "BRL/USD":
        return f"R$ {_num_br(v, 4)}"
    if u.startswith("R$/"):
        return f"R$ {_fmt(v)}/{u[3:]}"
    if u.startswith("US$/"):
        return f"US$ {_fmt(v)}/{'barril' if u == 'US$/bbl' else u[4:]}"
    if u.startswith("US¢/"):
        return f"{_fmt(v)} ¢/{u[4:]}"
    if u.startswith("%"):
        return f"{_num_br(v, 0 if v == v.to_integral_value() else 1)}{u}"
    if u == "t" and abs(v) >= 1_000_000:
        return f"{_num_br(v / 1_000_000, 2)} mi t"
    if u == "t" and abs(v) >= 1_000:
        return f"{_num_br(v / 1_000, 1)} mil t"
    return f"{_fmt(v)} {u}".strip()


def _partes(v: Decimal | None, unidade: str | None) -> tuple[str, str]:
    """(número, unidade) para o cartão: o número em destaque e a unidade embaixo, menor."""
    if v is None:
        return "sem dado", ""
    u = unidade or ""
    if u == "BRL/USD":
        return _num_br(v, 4), "R$ por US$"
    if u.startswith("R$/") or u.startswith("US$/"):
        return _fmt(v), "US$/barril" if u == "US$/bbl" else u
    if u.startswith("US¢/"):
        return _fmt(v), f"¢/{u[4:]}"
    if u.startswith("%"):
        return _num_br(v, 0 if v == v.to_integral_value() else 1), u
    if u == "t" and abs(v) >= 1_000_000:
        return _num_br(v / 1_000_000, 2), "milhões de t"
    if u == "t" and abs(v) >= 1_000:
        return _num_br(v / 1_000, 1), "mil t"
    return _fmt(v), u


def _rotulo(i: dict) -> str:
    venc = (i.get("detalhe") or {}).get("vencimento")
    if venc and len(venc) == 7 and i["item"].endswith(("_c1", "_c2")):
        produto = i["rotulo"].split(" ")[0]
        return f"{produto} {_MESES[int(venc[5:]) - 1]}/{venc[2:4]}"
    rotulo = i["rotulo"]
    return rotulo + (f" — {i['entidade']}" if i.get("varias_entidades") else "")


def _link_seguro(url) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


# Logo NIVON (proposta 1 "Crescimento", aprovada pelo Bruno em 08/12): barras subindo + folha dourada.
# Versão para o cabeçalho escuro; SVG inline porque o PDF é gerado sem rede.
_LOGO = ("<svg class='logo' xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 90' width='132' height='40' "
         "role='img' aria-label='NIVON'><g transform='translate(6,8)'>"
         "<rect x='0' y='34' width='14' height='40' rx='3' fill='#fff'/>"
         "<rect x='20' y='18' width='14' height='56' rx='3' fill='#fff'/>"
         "<rect x='40' y='2' width='14' height='72' rx='3' fill='#fff'/>"
         "<path d='M58 2 C80 4 88 24 76 44 C70 30 64 22 58 18 Z' fill='#c9a227'/></g>"
         "<text x='104' y='66' font-family='Lato, DejaVu Sans, Segoe UI, Arial, sans-serif' font-size='50' "
         "font-weight='800' letter-spacing='3' fill='#fff'>NIVON</text></svg>")
# Tokens do pacote visual de 16/12 (proposta, não aprovada cor a cor): trocar aqui volta tudo com uma linha.
_TOKENS = (":root{--nivon-primaria:#153D2B;--nivon-secundaria:#286143;--nivon-dourado:#C9A633;"
           "--nivon-texto:#20332A;--nivon-texto-2:#586B60;--nivon-superficie:#FFFFFF;--nivon-cab-tabela:#E7EFE7;"
           "--nivon-zebra:#F1F6F1;--nivon-analise:#EEF4EF;--nivon-borda:#DCE6DD;--nivon-alta:#247443;"
           "--nivon-queda:#B3363D;--nivon-serie-anterior:#507E9F;--nivon-serie-2-anos:#C9A633;"
           "--nivon-sem-dado:#A9B7AC;--nivon-agua:#EAF1F3;--nivon-terra:#F1EFE7;"
           "--nivon-fonte:'Lato','DejaVu Sans','Segoe UI',system-ui,sans-serif}")
_CSS = _TOKENS + """
*{box-sizing:border-box}body{margin:0;background:#f4f6f3;color:var(--nivon-texto);font-family:var(--nivon-fonte)}
.pg{max-width:900px;margin:0 auto;padding:16px}
header{display:table;width:100%;background:var(--nivon-primaria);border-bottom:3pt solid var(--nivon-dourado);
 border-radius:5pt 5pt 0 0;color:#fff;height:59pt}
header>div{display:table-cell;vertical-align:middle}
header .marca{width:1%;line-height:0;padding:6pt 12pt 6pt 14pt}header .marca .logo{display:block;width:112px;height:34px}
header .tit{border-left:1px solid rgba(255,255,255,.4);padding:6pt 10pt 6pt 12pt}
h1{margin:0;font-size:20pt;line-height:1.1;font-weight:700;color:#fff}
h1 span{color:var(--nivon-dourado)}
header .st{margin:2pt 0 0;color:#dfe9da;font-size:9pt;line-height:1.25}
header .dt{text-align:right;white-space:nowrap;padding:6pt 14pt 6pt 6pt;font-size:8pt;color:var(--nivon-dourado);font-weight:700}
header .dt b{display:block;color:#fff;font-size:11pt}header .dt .rt{font-size:8pt;font-weight:400;color:var(--nivon-dourado)}
@media(max-width:520px){header .marca .logo{width:76px;height:23px}header .marca{padding:4pt 8pt}h1{font-size:1.15rem}
 header .st{font-size:.7rem}header .dt{font-size:.65rem;padding-right:8pt}header .dt b{font-size:.8rem}}
.sub{margin-top:8px;color:var(--nivon-primaria);font-size:.95rem}.sub b{font-weight:600}
.faixa{color:var(--nivon-primaria);font-weight:800;text-transform:uppercase;font-size:11.5pt;letter-spacing:.2px;
 margin:12pt 0 6pt;padding:0 0 2pt;border-bottom:0.6pt solid var(--nivon-borda)}
.faixa .fx-d{float:right;text-transform:none;font-weight:400;font-size:9pt;color:var(--nivon-texto-2);padding-top:2pt}
.grade{display:grid;grid-template-columns:1fr;gap:8pt}
@media(min-width:640px){.grade{grid-template-columns:1fr 1fr}}
.cartao{background:#fff;border-radius:5pt;border:1px solid var(--nivon-borda);overflow:hidden}
section.cartao+section.cartao{margin-top:6pt}.grade>section.cartao+section.cartao{margin-top:0}
.cartao h3{margin:0;padding:4pt 9pt;font-size:10pt;text-transform:uppercase;color:#fff;background:var(--nivon-secundaria)}
.cartao.ouro h3{background:var(--nivon-primaria);border-left:4pt solid var(--nivon-dourado)}
table{width:100%;border-collapse:collapse;font-size:.93rem}
td{padding:5px 9px;border-bottom:1px solid var(--nivon-borda);vertical-align:middle}
td.v{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.p{text-align:right;white-space:nowrap;width:1%;font-weight:600}
td.nm{width:46%}.rot{display:block;font-weight:600;color:var(--nivon-texto);line-height:1.2}
tr.c2 td.nm .rot{font-weight:400;color:var(--nivon-texto-2)}
.num{display:block;font-size:1.12em;font-weight:800;color:var(--nivon-primaria);line-height:1.15}
.un{display:block;font-size:.68rem;color:var(--nivon-texto-2);font-weight:400}
tr.c2 .num{font-size:.95em;font-weight:600;color:var(--nivon-texto-2)}
.sd .num{font-size:.8rem;font-weight:400;color:var(--nivon-texto-2)}
.bdg{display:inline-block;padding:0;font-weight:700;font-size:.8rem}
.bdg.up{color:var(--nivon-alta)}.bdg.dn{color:var(--nivon-queda)}.bdg.nt{color:var(--nivon-texto-2)}
tr.c2 td{color:var(--nivon-texto-2);font-size:.85rem}
.s{display:inline-block;width:18px;height:18px;border-radius:50%;color:#fff;font-size:.62rem;
 text-align:center;line-height:18px;margin-right:4px;vertical-align:1px}
.up{color:var(--nivon-alta)}.up .s{background:var(--nivon-alta)}.dn{color:var(--nivon-queda)}.dn .s{background:var(--nivon-queda)}.nt{color:var(--nivon-texto-2)}
.etq{display:inline-block;font-size:.72rem;color:#7a5200;background:#fff1c9;padding:1px 6px;border-radius:4px;margin-left:4px}
.ref{color:var(--nivon-texto-2);font-size:.75rem;white-space:nowrap}.ref.qb{white-space:normal}
.nota{color:var(--nivon-texto-2);font-size:.75rem;margin:.4rem 10px}
table.tab{font-size:.8rem}table.tab td{padding:5px 4px}table.tab tr.c2 td{white-space:normal;font-size:8pt;line-height:1.15;vertical-align:bottom;background:var(--nivon-cab-tabela);color:var(--nivon-texto);font-weight:700}
table.tab tr:nth-child(even) td{background:var(--nivon-zebra)}table.tab td.v{font-weight:600}.rol{overflow-x:auto}.vc{font-size:.8em;font-weight:600}tr.tot td{font-weight:700;background:var(--nivon-cab-tabela)}
.comp{color:var(--nivon-texto-2);font-size:.75rem}.nota.lim{color:var(--nivon-primaria);font-size:.85rem}
.nt-lista{list-style:none;margin:0;padding:0}.nt-lista li{padding:8px 12px;border-bottom:1px solid var(--nivon-borda)}
.nt-lista a{color:var(--nivon-primaria);font-weight:700;text-decoration:none}
.cat{display:inline-block;font-size:.66rem;font-weight:800;text-transform:uppercase;letter-spacing:.4px;
 color:#fff;background:var(--nivon-secundaria);border-radius:4px;padding:1px 6px;margin-right:6px;vertical-align:1px}.nt-lista small{display:block;color:var(--nivon-texto-2);font-size:.75rem}
.rs{margin:3px 0 2px;color:var(--nivon-texto);font-size:.88rem;line-height:1.35}
.aviso{background:#fdecea;padding:10px;border-radius:8px;margin-top:12px}
footer{color:var(--nivon-texto-2);font-size:.78rem;margin:18px 2px}
@media(max-width:480px){.pg{padding:8px}table.tab{font-size:.74rem}table.tab td{padding:4px 3px}}
.enso{background:#fff6e0;border-left:4px solid #c27a1a;padding:7px 12px;margin:6px 0 8px;font-size:.9rem;color:#4a3a12;border-radius:4px}
.alertas{background:#fff;border:1px solid #f0d9a8;border-radius:6px;padding:6px 12px;margin-bottom:8px}
.alertas h4{margin:2px 0 4px;color:#8a5a00;font-size:.95rem}.alertas ul{margin:0;padding-left:18px}.alertas li{margin:2px 0;font-size:.85rem}
.alertas p{margin:2px 0;font-size:.85rem}h4.sub{margin:12px 0 5px;color:var(--nivon-primaria);font-size:.95rem}
table.clima,table.cal{width:100%;border-collapse:collapse;background:#fff;font-size:.8rem}
table.clima td,table.cal td{padding:3px 5px;border-bottom:1px solid var(--nivon-borda)}table.clima td.v{text-align:right}
table.clima tr.c2 td,table.cal tr.c2 td{background:var(--nivon-cab-tabela);color:var(--nivon-primaria);font-weight:700;font-size:.72rem;vertical-align:bottom}
table.clima tr.c2 td.g{text-align:center;border-bottom:1px solid var(--nivon-borda)}
tr.rgc td{background:var(--nivon-primaria);color:#fff;font-weight:800;font-size:.72rem;text-transform:uppercase;letter-spacing:.4px;padding:2px 6px}
table.cal td.dc{text-align:center;width:5.2%;font-size:.72rem;padding:3px 1px;border-left:1px solid #f1f3ee}
table.cal tr.c2 td.dc{font-weight:600}table.cal tr.c2 td.fs{background:#e0e7dc}table.cal td.v{text-align:right;font-weight:700}
td.nm{white-space:nowrap}.nrm{font-weight:700}.nrm.ab{color:#b03a2e}.nrm.ac{color:#1f5fa8}.nrm.fa{color:#b03a2e}.nrm.fb{color:#2e7d32}table.clima tr.br td{font-weight:800;border-top:1.5px solid var(--nivon-primaria)}
.leg{color:var(--nivon-texto-2);font-size:.72rem;margin:4px 2px}.nclima{color:var(--nivon-texto-2);font-size:.72rem;margin:4px 2px 10px;line-height:1.4}.leg i.bl{width:11px;height:11px;border-radius:50%}.lg{display:inline-block;min-width:18px;text-align:center;border-radius:3px;padding:0 3px;margin:0 1px}
.graf{background:#fff;border:1px solid var(--nivon-borda);border-radius:6px;padding:4px}
.mapas{display:grid;grid-template-columns:1fr;gap:10px}@media(min-width:640px){.mapas{grid-template-columns:1fr 1fr}}.chip{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px;border:1px solid #c9cfc5}.escala .cores{display:flex;height:10px}.escala .fx{flex:1}.escala .rots{display:flex}.escala .rots span{flex:1;text-align:center;font-size:.62rem;color:var(--nivon-texto)}.escala .un{font-size:.66rem;color:var(--nivon-texto-2);text-align:right}table.clima.cid td.v{text-align:center}
figure.mapa{margin:0;background:var(--nivon-agua);border-radius:8px;padding:8px}figure.mapa figcaption b{display:block;color:var(--nivon-primaria);font-size:.95rem}
figure.mapa figcaption span{display:block;color:var(--nivon-texto-2);font-size:.72rem;margin-bottom:2px}
""" + grafico_rios.CSS + (".grade.um{grid-template-columns:1fr}.rg{display:flex;flex-wrap:wrap;align-items:flex-start;gap:4px}"
        ".rg-t{flex:0 0 37%;min-width:230px}.rg-g{flex:1 1 58%;min-width:300px;padding:0 8px 4px 0}"
        ".credito{color:var(--nivon-texto-2);font-size:.72rem;text-align:right;margin:14px 2px 0}"
        # Resumo de Mercado: grupos de cotações em 2 colunas + notícias em cartões
        ".cols{display:grid;grid-template-columns:1fr;gap:10px}@media(min-width:640px){.cols{grid-template-columns:1fr 1fr}}"
        "table.cot{background:#fff;margin-bottom:8px;border-radius:5pt;overflow:hidden;font-size:.84rem;border:1px solid var(--nivon-borda)}"
        "table.cot th{background:var(--nivon-secundaria);color:#fff;text-align:left;text-transform:uppercase;font-size:10pt;"
        "padding:4px 8px}"
        "table.cot td{padding:4px 8px}table.cot td.nm{font-weight:600;width:auto}table.cot td.u{color:var(--nivon-texto-2);"
        "font-size:.72rem;white-space:nowrap;padding-left:2px}table.cot td.v{font-weight:800;color:var(--nivon-texto)}"
        "table.cot tr.c2 td{font-size:.8rem}table.cot tr.c2 td.nm{font-weight:400}table.cot tr.c2 td.v{font-weight:600}"
        "table.cot .bdg{background:none;padding:0;font-size:.8rem}table.cot tr:nth-child(even) td{background:var(--nivon-zebra)}"
        ".nts{display:grid;grid-template-columns:1fr;gap:8px}@media(min-width:640px){.nts{grid-template-columns:1fr 1fr}}"
        ".ntc{background:#fff;border-radius:5pt;border:1px solid var(--nivon-borda);border-left:4px solid var(--nivon-secundaria);padding:7px 10px}"
        ".ntc h4{margin:3px 0 2px;font-size:.9rem;line-height:1.25}.ntc h4 a{color:var(--nivon-primaria);text-decoration:none}"
        ".ntc small{display:block;color:var(--nivon-texto-2);font-size:.72rem}.ntc .rs{font-size:.8rem;margin:2px 0}"
        # caixa de comentário/análise (texto só de regra determinística)
        ".coment{background:var(--nivon-analise);border:1px solid var(--nivon-borda);border-radius:5pt;"
        "padding:6pt 9pt;margin:8pt 0;break-inside:avoid}.coment b{display:block;text-transform:uppercase;"
        "color:var(--nivon-primaria);font-size:10pt}.coment p{margin:2pt 0 0;font-size:9pt;line-height:1.35}"
        # diesel: cabeçalho em dois níveis e números centralizados
        "table.dsl td{padding:2.2pt 5pt}table.dsl td.c{text-align:center;font-variant-numeric:tabular-nums}"
        "table.dsl td.pr{font-weight:700}table.dsl tr.n1 td{font-size:9pt;border-bottom:0}"
        ".cols.dsl{margin-top:4pt}"
        "table.lup2{table-layout:fixed}table.lup2 td.nm{width:30%;font-weight:700;white-space:normal}table.lup2 td.nm .ref{display:block;font-weight:400}table.lup2 td.b{font-weight:700}table.lup2 tr.tot td{background:var(--nivon-cab-tabela);font-weight:700}table.lup2 td.sd{color:var(--nivon-texto-2);font-style:italic}table.lup4 td.nm{width:23%}table.lup4 tr td{text-align:center;padding:1.6pt 2pt}table.lup4 td.g0{border-left:1px solid var(--nivon-borda)}"
        # rios: faixa de leitura, tabela com a 1ª linha em negrito, comentário dentro do cartão
        ".leit{background:var(--nivon-cab-tabela);padding:4pt 9pt;font-size:9pt}.leit>span{display:inline-block;"
        "margin-right:14pt}.cartao.rio .rg{padding:0 8pt}.cartao.rio .coment{margin:4pt 8pt 8pt}"
        "table.tab.rio td.c{text-align:center}table.tab.rio tr.ult td{font-weight:800}"
        # line-up: quadro de 7 linhas por porto, barras Exportação × Importação
        "table.lup{table-layout:fixed}table.lup td:first-child{width:28%}table.lup td.c{text-align:center}"
        "table.lup td{padding:2pt 6pt}.mapas.lup>.mp{padding-right:6pt}.cartao.tot h3{background:var(--nivon-primaria)}"
        ".h3s{text-transform:none;font-weight:400;font-size:8.5pt;color:#dfe9da}"
        "table.perfil td{border:0;padding:2.5pt 6pt}table.perfil td.nm{width:28%;font-weight:700;white-space:nowrap}"
        ".barra{width:100%;height:15pt;white-space:nowrap;font-size:0}.barra span{display:inline-block;height:15pt;"
        "line-height:15pt;text-align:center;color:#fff;font-weight:700;font-size:8.5pt}"
        ".barra .exp,.lgb i.exp{background:#286143}.barra .imp,.lgb i.imp{background:#507E9F}"
        ".lgb{margin:5pt 8pt 2pt;font-size:8.5pt;font-weight:700;color:var(--nivon-texto)}"
        ".lgb i{display:inline-block;width:10pt;height:8pt;margin:0 4pt 0 10pt;vertical-align:-1pt}"
        "table.cot .ref{font-size:.68rem;font-weight:400}"
        # plantio e colheita: bloco por cultura inteiro na mesma página; tabela nacional com números centralizados
        ".cult{break-inside:avoid}.cult .mapas{margin-top:4pt}.cult .coment{margin:6pt 0 0}"
        ".produto{break-inside:avoid}.produto.quebra{break-before:page}.cult.prev{margin-top:6pt}"
        "table.cnb.prv td{padding:1.5pt 4pt}.prev .coment{padding:3pt 7pt;margin-top:3pt}"
        ".prev .coment p{line-height:1.2}.produto .fn{line-height:1.15;margin:2pt 0}"
        "table.cnb.prv{font-size:8pt}.fen{margin-top:4pt;font-size:8.5pt}.fen span{font-size:7.5pt;color:#586B60}"
        ".fenb{width:100%;white-space:nowrap;font-size:0;border:1px solid #E3E7E4;margin-top:2pt;height:12px}"
        ".fent span{white-space:nowrap}.fenb i{display:inline-block;height:12px}.fent{font-size:7.5pt;color:#586B60;margin-top:2pt}"
        "table.cnb td.c{text-align:center;font-variant-numeric:tabular-nums}table.cnb td.pr{font-weight:700}"
        "table.cnb td{padding:3pt 6pt}"
        # comércio exterior: quadro mensal com base e variação na mesma célula; barras de contribuição e de corredor
        "table.qm{table-layout:fixed}table.qm td.c{text-align:center;font-variant-numeric:tabular-nums;"
        "vertical-align:top}table.qm td.nm{width:27%;font-weight:700}table.qm td.pr{font-weight:700}"
        "table.qm td{padding:2.5pt 4pt;vertical-align:top}table.qm tr.pc td.nm{padding-left:12pt;font-weight:400}"
        "table.qm .vc{font-size:7.5pt}.sub2{margin:4pt 9pt 2pt;font-size:8.5pt;color:var(--nivon-texto-2)}.fn{margin:3pt 9pt 2pt;font-size:7.5pt;color:var(--nivon-texto-2);line-height:1.3}"
        "table.ctb{width:100%;border-collapse:collapse;table-layout:fixed;margin:2pt 0 4pt}"
        "table.ctb td{padding:2.5pt 6pt;font-size:9pt}table.ctb td.nm{width:22%;font-weight:700}"
        "table.ctb td.ng{width:31%;text-align:right;border-right:0.8pt solid #9aa39b;font-size:0}"
        "table.ctb td.ps{width:31%;font-size:0}table.ctb td.c{text-align:right;font-weight:700}"
        "table.ctb span{display:inline-block;height:10pt}.bp{background:#286143}.bn{background:#B0383A}"
        "table.crd{width:100%;border-collapse:collapse;table-layout:fixed}table.crd td{padding:2pt 6pt;font-size:9pt;"
        "vertical-align:top}table.crd td.nm{width:16%;font-weight:700}table.crd td.c{width:12%;text-align:right}"
        ".pilha{white-space:nowrap;font-size:0;height:11pt}.pilha span{display:inline-block;height:11pt}"
        ".plw{padding:6pt 9pt 3pt}.pilha.lg{height:18pt;width:100%}.pilha.lg span{height:18pt}"
        ".pn{font-size:7.5pt;color:var(--nivon-texto-2)}.lgc{margin:4pt 9pt;font-size:8.5pt}"
        ".lgc span{display:inline-block;margin-right:12pt}.lgc i{display:inline-block;width:9pt;height:8pt;"
        "margin-right:3pt;vertical-align:-1pt}"
        # previsão do tempo: um cartão por variável (mapa | tabela | comentário); dois por página no PDF
        ".cartao.clm{break-inside:avoid}.cartao.clm .mapas.mg>.mp:first-child{width:42%}.escala .rots span.tk{text-align:left;white-space:nowrap;margin-left:-1.5pt}.cartao.clm .mapas{padding:6pt 8pt 0}.cartao.clm .coment{margin:6pt 0 0}.cartao.clm .mapas{padding-bottom:8pt}"
        # fluxo rodoviário: números centralizados no quadro por produto
        "table.flx{table-layout:fixed}table.flx td.nm{width:34%}table.flx td.c{text-align:center;"
        "font-variant-numeric:tabular-nums}table.flx td.pr{font-weight:700}"
        # safra internacional: barra de avanço, números centralizados; data à direita no título do cartão
        "table.sint{table-layout:fixed}table.sint td.nm{width:22%}table.sint td.br{width:34%}"
        "table.sint td.c{text-align:center;font-variant-numeric:tabular-nums}table.sint td.pr{font-weight:700}"
        ".cartao>.coment{margin:4pt 8pt 8pt}table.sint .trk{width:100%}.h3d{float:right;text-transform:none;font-weight:400;font-size:8.5pt;color:#dfe9da}"
        # resumo de mercado: cabeçalho de coluna em cada praça, contrato em coluna própria, variação sem seta
        "table.cot tr.hd td{font-size:7.5pt;font-weight:700;color:var(--nivon-texto);background:var(--nivon-cab-tabela)}"
        "table.cot td.ct{white-space:nowrap;color:var(--nivon-texto)}"
        # especial mensal: barras horizontais (participação, armazenagem, comercialização), Conab BR | MT
        "table.brh{width:100%;border-collapse:collapse;table-layout:fixed;margin:3pt 0 5pt}"
        "table.brh td{padding:3pt 6pt;font-size:9pt;vertical-align:middle}table.brh td.nm{width:20%;font-weight:700}"
        "table.brh td.c{width:16%;text-align:right}.trk{display:inline-block;width:68%;height:9pt;font-size:0;"
        "vertical-align:middle;margin:1.5pt 0}.trk.tr{width:100%;background:#E7ECE7;border-radius:2pt}"
        ".trk span{display:inline-block;height:9pt;border-radius:2pt}.bv{display:inline-block;width:30%;"
        "padding-left:5pt;font-size:8.5pt;vertical-align:middle}b.gr{font-size:12pt;color:var(--nivon-primaria)}"
        "td.sd{color:var(--nivon-texto-2);font-style:italic}"
        "table.cnm td.c{text-align:center;font-variant-numeric:tabular-nums}table.cnm td.gs{border-left:1px solid "
        "var(--nivon-borda)}table.cnm td.nm{font-weight:700}table.cnm td{padding:2.5pt 4pt}"
        "table.cnm tr.n1 td{font-size:9pt;border-bottom:0}")


def _seta(i: dict, seta: bool = True, casas: int = 2) -> str:
    if str(i.get("unidade") or "").startswith("%") and i.get("valor") is not None \
            and i.get("valor_anterior") is not None:
        pp = i["valor"] - i["valor_anterior"]  # percentual: diferença em pontos, não % sobre %
        cls = "up" if pp > 0 else "dn" if pp < 0 else "nt"
        sinal = ("▲ " if pp > 0 else "▼ " if pp < 0 else "") if seta else ""
        return (f"<span class='bdg {cls}'>{sinal}{'+' if pp > 0 else ''}"
                f"{_num_br(pp, 0 if pp == pp.to_integral_value() else 1)} p.p.</span>")
    var = i.get("variacao_pct")
    if var is None:
        return ""
    cls, s = ("up", "▲ ") if var > 0 else ("dn", "▼ ") if var < 0 else ("nt", "")
    s = s if seta else ""
    return f"<span class='bdg {cls}'>{s}{'+' if var > 0 else '−' if var < 0 else ''}{_num_br(abs(var), casas)}%</span>"


_TRADUZ = {"siembra": "plantio", "cosecha": "colheita", "algodao": "algodão", "girassol": "girassol",
           "farelo_soja": "farelo de soja", "oleo_soja": "óleo de soja", "feijao": "feijão",
           "acucar": "açúcar", "cafe": "café", "ddgs": "DDGS",
           "cevada": "cevada", "amendoim": "amendoim", "aveia": "aveia", "centeio": "centeio",
           # Crop Progress (USDA): estágios e condição
           "trigo_inverno": "trigo de inverno", "trigo_primavera": "trigo de primavera",
           "planted": "plantado", "emerged": "emergido", "harvested": "colhido", "silking": "embonecamento",
           "dough": "grão pastoso", "dented": "grão dentado", "mature": "maduro", "blooming": "florescimento",
           "setting_pods": "formação de vagens", "dropping_leaves": "queda de folhas", "squaring": "botões florais",
           "setting_bolls": "formação de maçãs", "bolls_opening": "abertura de maçãs", "headed": "espigado",
           "jointed": "alongamento", "coloring": "maturação",
           "very_poor": "muito ruim", "poor": "ruim", "fair": "regular", "good": "bom", "excellent": "excelente"}
# Módulo com mais de uma fonte/país: cada cartão diz de onde é o dado.
PAIS_FONTE = {"usda": ("🇺🇸", "Estados Unidos (USDA)"), "argentina": ("🇦🇷", "Argentina (MAGyP)")}
_TEMPORADA_NASS = range(4, 12)  # Crop Progress semanal: abril a novembro


def _entidade(i: dict) -> str:
    partes = [_TRADUZ.get(p, p.replace("_", " ")) for p in str(i.get("entidade") or "").split("|") if p]
    return " · ".join(p[:1].upper() + p[1:] for p in partes) or i["rotulo"]


def _linha(i: dict, e, rotulo: str | None = None) -> str:
    if i["valor"] is None and i["item"].startswith("usda.crop_") and i["data_edicao"].month not in _TEMPORADA_NASS:
        return (f"<tr><td>{e(rotulo or _rotulo(i))}<br><span class='ref'>relatório semanal de abril a novembro"
                f"</span></td><td class='v'>entressafra</td><td class='p'></td></tr>")
    etq = f"<span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
    ref = i.get("data_referencia")
    nat = i.get("natureza")
    nota = f"{ref:%d/%m}" if ref else ""
    if nat and nat != "OBSERVADO":
        nota += f" · {nat.lower()}"
    cls = " ".join(c for c in ("c2" if i["item"].endswith("_c2") else "", "sd" if i["valor"] is None else "") if c)
    num, un = _partes(i["valor"], i.get("unidade"))
    return (f"<tr{f' class={chr(39)}{cls}{chr(39)}' if cls else ''}><td class='nm'><span class='rot'>"
            f"{e(rotulo or _rotulo(i))}</span>{etq}<span class='ref'>{e(nota)}</span></td>"
            f"<td class='v'><span class='num'>{e(num)}</span><span class='un'>{e(un)}</span></td>"
            f"<td class='p'>{_seta(i)}</td></tr>")


def _cartao(titulo: str, icone: str, itens: list[dict], e, ouro=False, por_entidade=False) -> str:
    if not itens:
        return ""
    corpo = "".join(_linha(i, e, _entidade(i) if por_entidade else None) for i in itens)
    vazio = corpo.count("<tr") == corpo.count(" sd'") + corpo.count("'sd'")  # só linhas sem dado
    return (f"<section class='cartao{' ouro' if ouro else ''}{' vazio' if vazio else ''}'><h3>{icone} {e(titulo)}</h3>"
            f"<table>{corpo}</table></section>")


def _cm(v) -> str:
    return f"{_num_br(Decimal(v), 0)} cm"


def _delta(v) -> str:
    if v is None:
        return ""
    cls = "up" if v > 0 else "dn" if v < 0 else "nt"
    return f"<span class='{cls}'>{'+' if v > 0 else ''}{_num_br(Decimal(v), 0)} cm</span>"


def _limite_do_dia(limites, dia):
    """Limite vigente no dia: o publicado para o dia ou, se ainda não saiu, o último anterior."""
    return next(((d, v, ref) for d, v, ref in limites if d <= dia), None)


def _comentario_rio(hist: list, limites: list) -> str:
    """Regra (sem causa): variação no período da tabela, posição contra a referência do dia e troca de
    referência dentro do período (ex.: Cota 95% de estiagem -> outra cota na cheia)."""
    frases = []
    (d0, v0), (d1, v1) = hist[0], hist[-1]
    if len(hist) >= 2:
        dv = Decimal(v0) - Decimal(v1)
        mov = "alta" if dv > 0 else "queda" if dv < 0 else "estabilidade"
        frases.append(f"{mov.capitalize()} de {_num_br(abs(dv), 0)} cm desde {d1:%d/%m}." if dv
                      else f"Nível estável desde {d1:%d/%m}.")
    lim = _limite_do_dia(limites, d0)
    if lim is not None:
        dif = Decimal(v0) - Decimal(lim[1])
        pos = "abaixo" if dif < 0 else "acima" if dif > 0 else "igual à"
        frases.append(f"O nível está {_num_br(abs(dif), 0)} cm {pos} da referência ({_num_br(Decimal(lim[1]), 0)} cm)."
                      if dif else f"O nível está igual à referência ({_num_br(Decimal(lim[1]), 0)} cm).")
    refs = [(dia, _limite_do_dia(limites, dia)) for dia, _ in reversed(hist)]
    for (da, la), (db, lb) in zip(refs, refs[1:]):
        if la and lb and Decimal(la[1]) != Decimal(lb[1]):
            frases.append(f"A referência mudou de {_num_br(Decimal(la[1]), 0)} para {_num_br(Decimal(lb[1]), 0)} cm "
                          f"em {db:%d/%m}.")
    return " ".join(frases)


def _cartao_historico(i: dict, e) -> str:
    """Estação de rio (pacote visual de 16/12, layout aprovado): título "ESTAÇÃO — RIO X", faixa de leitura
    (data e hora, nível, variação contra a leitura anterior, referência), "Histórico recente" Data | Nível |
    Ref. | Dif. (mais recente no topo, em negrito; Dif. = nível − referência da Sala de Situação ANA),
    "Evolução anual" com a série real e comentário por regra."""
    det = i.get("detalhe") or {}
    titulo = str(i["rotulo"]).replace("Cota ", "") + (f" — rio {det['rio']}" if det.get("rio") else "")
    hist = i.get("historico") or []
    if not hist:
        return (f"<section class='cartao rio'><h3>🌊 {e(titulo)}</h3><table><tr><td>sem dado</td></tr></table>"
                "</section>")
    limites = i.get("limites") or []
    linhas = []
    for n, (dia, v) in enumerate(hist):
        lim = _limite_do_dia(limites, dia)
        lim_cm, dif = ("—", "—") if lim is None else (
            _num_br(Decimal(lim[1]), 0), _delta(v - lim[1]).replace(" cm", ""))
        parc = (f" <span class='ref'>parcial até {e(det['hora_leitura'])}</span>"
                if n == 0 and det.get("dia_parcial") in (True, "true") and det.get("hora_leitura") else "")
        linhas.append(f"<tr{' class=' + chr(39) + 'ult' + chr(39) if n == 0 else ''}><td>{dia:%d/%m}{parc}</td>"
                      f"<td class='c'>{_num_br(Decimal(v), 0)}</td><td class='c'>{lim_cm}</td><td class='c'>{dif}</td></tr>")
    etq = f" <span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
    topo = ""
    if i.get("limites") == []:  # estação com limite no catálogo, mas sem boletim da Sala no banco
        topo = ("<p class='nota lim'>Limite da ANA: <b>sem boletim da Sala de Situação coletado</b> "
                "(ver saúde da fonte ana_telemetria).</p>")
    nota = ("<p class='nota'>Referência: limite da Sala de Situação ANA; dia ainda sem boletim usa o último limite "
            "publicado. Dif. = nível − referência (negativo = abaixo).</p>") if limites else ""
    (d0, v0) = hist[0]
    hora = f" às {e(det['hora_leitura'])}" if det.get("hora_leitura") else ""
    var = (f"<b>{_delta(Decimal(v0) - Decimal(hist[1][1])).replace(' cm', '')} cm</b> (vs. {hist[1][0]:%d/%m})"
           if len(hist) >= 2 else "—")
    lim0 = _limite_do_dia(limites, d0)
    leitura = (f"<div class='leit'><span><b>Leitura:</b> {d0:%d/%m}{hora}</span><span><b>Nível:</b> "
               f"<b>{_num_br(Decimal(v0), 0)} cm</b></span><span><b>Variação:</b> {var}</span><span><b>Referência:</b> "
               f"{_num_br(Decimal(lim0[1]), 0) + ' cm' if lim0 else '—'}</span></div>")
    curva = i.get("curva") or {}
    # 420 x 230 na coluna de ~60%: texto do eixo com ~8 pt no PDF (mínimo do pacote: 7,5 pt)
    # a tabela e o gráfico mostram a mesma leitura: os dias da tabela entram na série do gráfico (mesma
    # série ana.cota_; sem isso o ponto final poderia vir de outra revisão da consulta da curva)
    serie = {**(curva.get("serie") or {}), **{dia: Decimal(v) for dia, v in hist}} if curva else {}
    grafico = grafico_rios.svg(serie, i["data_edicao"], curva.get("referencias"),
                               largura=420, altura=230, unidade="cm") if curva else ""
    tabela = ("<h4 class='sub'>Histórico recente (cm)</h4><div class='rol'><table class='tab rio'>"
              "<tr class='c2'><td>Data</td><td class='c'>Nível</td><td class='c'>Ref.</td><td class='c'>Dif.</td></tr>"
              + "".join(linhas) + "</table></div>")
    if grafico:  # tabela à esquerda e gráfico à direita: duas estações por página no PDF
        tabela = (f"<div class='rg'><div class='rg-t'>{tabela}</div><div class='rg-g'><h4 class='sub'>Evolução anual"
                  f"</h4>{grafico}</div></div>")
    coment = _comentario(_comentario_rio(hist, limites))
    return f"<section class='cartao rio'><h3>🌊 {e(titulo)}{etq}</h3>{leitura}{topo}{tabela}{coment}{nota}</section>"


# ---- relatórios em tabela (formato pedido pelo Bruno: uma linha por cidade/produto/UF/terminal) ----

def _d(v) -> Decimal | None:
    return None if v is None or v == "" else Decimal(str(v))


def _cel(v, casas=0, suf="") -> str:
    return "—" if v is None else f"{_num_br(Decimal(v), casas)}{suf}"


def _secao(titulo: str, icone: str, cab: list[str], linhas: list[str], nota: str = "", texto: int = 1) -> str:
    """`texto` = quantas colunas iniciais são texto (cabeçalho à esquerda, como o conteúdo); as demais, números."""
    num = " class='v'"
    th = "".join(f"<td{num if n >= texto else ''}>{c}</td>" for n, c in enumerate(cab))
    rodape = f"<p class='nota'>{nota}</p>" if nota else ""
    return (f"<section class='cartao'><h3>{icone} {titulo}</h3><div class='rol'><table class='tab'>"
            f"<tr class='c2'>{th}</tr>" + "".join(linhas) + "</table></div>" + rodape + "</section>")


def _nome(i: dict) -> str:
    det = i.get("detalhe") or {}
    return str(det.get("nome") or str(i.get("entidade") or "").replace("_", " ").title())


_MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}


def _nome_municipio(i: dict) -> str:
    """Nome da cidade do clima: a tabela com acento da fonte (NOMES), senão detalhe.nome, o nome do mapa
    (_ROTULO_MAPA); por último a chave com preposições minúsculas ("Lucas do Rio Verde", nunca "Do")."""
    from nivon.fontes.clima_open_meteo import NOMES
    det = i.get("detalhe") or {}
    c = str(i.get("entidade") or "")
    if c in NOMES:  # tabela canônica da fonte, com acento
        return NOMES[c]
    if det.get("nome"):
        return str(det["nome"])
    if c in _ROTULO_MAPA and "." not in _ROTULO_MAPA[c][0]:
        return _ROTULO_MAPA[c][0]
    return " ".join(p if k and p in _MINUSCULAS else p.capitalize() for k, p in enumerate(c.split("_")) if p)


# faixas plausíveis: valor da grade fora delas (erro de leitura/interpolação) vira "—" e não entra no comentário
_PLAUSIVEL = {"temperatura": (-10.0, 50.0), "umidade": (0.0, 100.0)}


def _plausivel(x, tipo: str):
    if x is None:
        return None
    lo, hi = _PLAUSIVEL[tipo]
    return float(x) if lo <= float(x) <= hi else None


# Clima MT: cidades por macrorregião (divisão do IMEA), na ordem de exibição
REGIOES_MT = (("Médio-Norte", ("sorriso", "sinop", "lucas_do_rio_verde", "nova_mutum", "diamantino")),
              ("Oeste", ("sapezal", "campo_novo_do_parecis")),
              ("Nordeste", ("querencia",)),
              ("Sudeste", ("primavera_do_leste", "rondonopolis")))
REGIOES_OUTRAS = (("Norte (PA)", ("santarem", "miritituba")),
                  ("MATOPIBA", ("luis_eduardo_magalhaes", "balsas", "urucui", "campos_lindos")),
                  ("GO e MS", ("rio_verde", "dourados")),
                  ("MG e SP", ("uberlandia", "ribeirao_preto")),
                  ("PR, SC e RS", ("cascavel", "chapeco", "cruz_alta")))
# clima da Argentina (e EUA) vai no relatório de sexta (Safra EUA/Argentina), não na Previsão do Tempo
_FORA_DO_CLIMA = ("pergamino_ar", "marcos_juarez_ar", "pehuajo_ar")
COR_PASSADO, COR_PREVISAO = "#9db7d5", "#2a68ad"  # chuva estimada (passado) x prevista
_SVG_TXT = grafico_rios.FONTE_SVG
SECO_MM = 1.0            # dia "sem chuva": menos de 1 mm previsto
SECO_DIAS = 7            # alerta: 7 dias seguidos ou mais sem chuva na previsão
SOLO_SECO = 20.0         # alerta: umidade do solo abaixo de 20% do volume
CHUVA_FORTE = 50.0       # alerta: 50 mm ou mais previstos em um dia
ABAIXO_NORMAL = 50.0     # alerta: previsão de 15 dias abaixo de 50% do normal
# chuva diária (mm) -> tom de azul do calendário (escala sequencial, um só matiz); texto branco nos escuros
_TONS_CHUVA = ((1, "#e6f0fa", "#1d3b5c"), (5, "#c6dcf2", "#1d3b5c"), (10, "#94bde6", "#13314f"),
               (20, "#5794d0", "#fff"), (35, "#2a68ad", "#fff"), (50, "#123f75", "#fff"))
_DIA_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


_ESTACOES_ONI = ("DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ")


def _linha_enso(i: dict | None) -> str:
    """Contexto ENSO (NOAA ONI): fase e intensidade pela última estação de 3 meses."""
    if not i or i.get("valor") is None or not i.get("data_referencia"):
        return ""
    v, ref = _d(i["valor"]), i["data_referencia"]
    a = abs(v)
    if a < Decimal("0.5"):
        fase = "neutro"
    else:
        forca = ("fraco" if a < 1 else "moderado" if a < Decimal("1.5") else "forte" if a < 2 else "muito forte")
        if v < 0:  # La Niña: feminino
            forca = {"fraco": "fraca", "moderado": "moderada"}.get(forca, forca)
        fase = f"{'El Niño' if v > 0 else 'La Niña'} {forca}"
    sinal = "+" if v > 0 else "−" if v < 0 else ""
    return (f"<b>ENSO (NOAA): {fase}</b>, anomalia ONI {sinal}{_num_br(abs(v), 2)} °C no trimestre "
            f"{_ESTACOES_ONI[ref.month - 1]} {ref.year}. ")


def _tom_chuva(mm: float | None) -> tuple[str, str] | None:
    if mm is None or mm < SECO_MM:
        return None
    tom = None
    for limite, fundo, texto in _TONS_CHUVA:
        if mm >= limite:
            tom = (fundo, texto)
    return tom


def _diaria(i: dict | None) -> list[tuple[date, float | None]]:
    out = []
    for par in ((i or {}).get("detalhe") or {}).get("diaria") or []:
        try:
            out.append((date.fromisoformat(str(par[0])), None if par[1] is None else float(par[1])))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _seca_mais_longa(diaria: list[tuple[date, float | None]]) -> tuple[int, date | None, date | None]:
    """Maior sequência de dias previstos sem chuva (< SECO_MM); dia sem previsão interrompe a sequência."""
    melhor, ini, atual, comeco = (0, None, None), None, 0, None
    for dia, mm in diaria:
        if mm is not None and mm < SECO_MM:
            atual, comeco = atual + 1, comeco or dia
            if atual > melhor[0]:
                melhor = (atual, comeco, dia)
        else:
            atual, comeco = 0, None
    return melhor


def _pct_normal(i: dict | None) -> float | None:
    n = (i or {}).get("normal") or {}
    if not i or i.get("valor") is None or not n.get("mm"):
        return None
    return float(i["valor"]) / n["mm"] * 100


def _cel_normal(pct: float | None) -> str:
    if pct is None:
        return "—"
    cls = " ab" if pct < 80 else " ac" if pct > 120 else ""
    return f"<span class='nrm{cls}'>{_num_br(Decimal(str(round(pct))), 0)}%</span>"


def _cartao_enso(i: dict | None) -> str:
    txt = _linha_enso(i).replace("<b>ENSO (NOAA): ", "<b>").strip()
    corpo = txt if txt else "Índice ONI indisponível nesta edição."
    return f"<section class='cx'><h4>ENSO (NOAA)</h4><p>{corpo}</p></section>"


def _caixa_enso(i: dict | None) -> str:
    txt = _linha_enso(i)
    return f"<div class='enso'>🌊 {txt.strip()}</div>" if txt else ""


def _listas_alertas(cidades: dict, v, e, solo_de=None) -> tuple[list[tuple[str, list[str]]], bool]:
    """Alertas por regra fixa (sem modelo): [(critério, [cidade (valor)])] e se houve dado para avaliar.
    Solo seco classifica pelo valor bruto; quando o arredondado chegaria ao limite (19,6 -> 20), mostra 1 casa."""
    seca, solo, forte, abaixo = [], [], [], []
    avaliado = False
    for c, nome in cidades.items():
        diaria = _diaria(v("clima.previsao_15d", c, item=True))
        n, ini, fim = _seca_mais_longa(diaria)
        if n >= SECO_DIAS:
            seca.append((-n, f"{e(nome)} ({n} dias, {ini:%d/%m}–{fim:%d/%m})"))
        u = solo_de(c) if solo_de else v("clima.umidade_solo", c)
        avaliado = avaliado or bool(diaria) or u is not None
        if u is not None and float(u) < SOLO_SECO:
            casas = 1 if round(float(u)) >= SOLO_SECO else 0
            solo.append((float(u), f"{e(nome)} ({_num_br(_d(u), casas)}%)"))
        dias_fortes = [(dia, mm) for dia, mm in diaria if mm is not None and mm >= CHUVA_FORTE]
        if dias_fortes:
            dia, mm = max(dias_fortes, key=lambda x: x[1])
            forte.append((-mm, f"{e(nome)} ({_num_br(Decimal(str(round(mm))), 0)} mm em {dia:%d/%m})"))
        pct = _pct_normal(v("clima.previsao_15d", c, item=True))
        if pct is not None and pct < ABAIXO_NORMAL:
            abaixo.append((pct, f"{e(nome)} ({_num_br(Decimal(str(round(pct))), 0)}% do normal)"))
    # mais severo primeiro (ordem estável: empate mantém a ordem das regiões)
    seca, solo, forte, abaixo = ([t for _, t in sorted(l, key=lambda x: x[0])] for l in (seca, solo, forte, abaixo))
    return [(f"{SECO_DIAS} dias ou mais seguidos sem chuva previstos", seca),
            (f"Solo seco — abaixo de {_num_br(Decimal(str(SOLO_SECO)), 0)}% do volume", solo),
            (f"Chuva forte prevista — {_num_br(Decimal(str(CHUVA_FORTE)), 0)} mm ou mais em um dia", forte),
            ("Chuva prevista para 15 dias abaixo de 50% do normal", abaixo)], avaliado


ALERTAS_MAX = 5  # localidades listadas por critério no cartão de alertas


def _cartao_alertas(cidades: dict, v, e, solo_de=None, dia_solo: date | None = None) -> str:
    """Pacote visual do clima: cartão amarelo com os critérios de referência (solo seco e chuva forte prevista).
    'Nenhum alerta' só quando houve dado para avaliar; sem dado, diz que está indisponível. Com alerta de um
    critério, o outro aparece como 'nenhuma localidade' (se avaliado), para não parecer que ficou de fora."""
    listas, avaliado = _listas_alertas(cidades, v, e, solo_de)
    listas = [(t, l) for t, l in listas if t.startswith(("Solo seco", "Chuva forte"))]
    if dia_solo:
        listas = [(f"{t} (reanálise de {dia_solo:%d/%m})" if t.startswith("Solo seco") else t, l) for t, l in listas]
    def nomes(l):  # até ALERTAS_MAX localidades (as mais severas); o resto vira contagem, para caber na página 1
        if len(l) <= ALERTAS_MAX:
            return ", ".join(l) + "."
        return ", ".join(l[:ALERTAS_MAX]) + f" e mais {len(l) - ALERTAS_MAX} localidades ({len(l)} no total)."
    corpo = "".join(f"<h5>{t}</h5><p>{nomes(l)}</p>" for t, l in listas if l)
    if corpo:
        tem_prev = any(_diaria(v("clima.previsao_15d", c, item=True)) for c in cidades)
        tem_solo = any((solo_de(c) if solo_de else v("clima.umidade_solo", c)) is not None for c in cidades)
        corpo = "".join(f"<h5>{t}</h5><p>{nomes(l)}</p>" if l else f"<h5>{t}</h5><p>Nenhuma localidade.</p>"
                        for t, l in listas if l or (tem_prev if t.startswith("Chuva forte") else tem_solo))
    if not corpo:
        corpo = ("<p>Nenhum critério de alerta atingido nos polos acompanhados.</p>" if avaliado else
                 "<p>Alertas indisponíveis: previsão e umidade do solo não coletadas nesta edição.</p>")
    return f"<section class='cx al'><h4>Alertas meteorológicos</h4>{corpo}</section>"


def _alertas_clima(cidades: dict, v, e) -> str:
    """Alertas simples por regra fixa (sem modelo): seca prevista, solo seco, chuva forte, chuva abaixo do normal."""
    listas, _ = _listas_alertas(cidades, v, e)
    seca, solo, forte, abaixo = (l for _, l in listas)
    linhas = [(f"☀️ <b>{SECO_DIAS} dias ou mais seguidos sem chuva previstos:</b> ", seca),
              (f"🟫 <b>Solo seco (abaixo de {_num_br(Decimal(str(SOLO_SECO)), 0)}%):</b> ", solo),
              (f"⛈️ <b>Chuva forte prevista ({_num_br(Decimal(str(CHUVA_FORTE)), 0)} mm ou mais em um dia):</b> ", forte),
              ("📉 <b>Chuva prevista para 15 dias bem abaixo do normal:</b> ", abaixo)]
    itens = "".join(f"<li>{t}{', '.join(l)}</li>" for t, l in linhas if l)
    corpo = f"<ul>{itens}</ul>" if itens else "<p>✅ Nenhum alerta para os próximos 15 dias nos polos acompanhados.</p>"
    return f"<div class='alertas'><h4>⚠️ Alertas</h4>{corpo}</div>"


def _calendario_chuva(cidades: dict, v, e, regioes=REGIOES_MT, titulo: str = "Mato Grosso") -> str:
    """Chuva prevista dia a dia (hoje + 14) por cidade, agrupada por região: células em tons de azul."""
    diarias = {c: dict(_diaria(v("clima.previsao_15d", c, item=True))) for c in cidades}
    dias = sorted({d for x in diarias.values() for d in x})
    if not dias:
        return ""
    cab = "".join(f"<td class='dc{' fs' if d.weekday() >= 5 else ''}'>{_DIA_SEMANA[d.weekday()]}<br>{d:%d}</td>"
                  for d in dias)
    linhas = [f"<tr class='c2'><td>Cidade</td>{cab}<td class='v'>Total</td></tr>"]
    for regiao, membros in regioes:
        presentes = [c for c in membros if c in cidades]
        if not presentes:
            continue
        linhas.append(f"<tr class='rgc'><td colspan='{len(dias) + 2}'>{e(regiao)}</td></tr>")
        for c in presentes:
            cels = []
            for d in dias:
                mm = diarias[c].get(d)
                tom = _tom_chuva(mm)
                txt = "" if mm is None or mm < SECO_MM else _num_br(Decimal(str(round(mm))), 0)
                estilo = f" style='background:{tom[0]};color:{tom[1]}'" if tom else ""
                dica = "" if mm is None else f" title='{d:%d/%m}: {_num_br(Decimal(str(round(mm, 1))), 1)} mm'"
                cels.append(f"<td class='dc'{estilo}{dica}>{txt}</td>")
            tot = v("clima.previsao_15d", c)
            linhas.append(f"<tr><td class='nm'>{e(cidades[c])}</td>{''.join(cels)}"
                          f"<td class='v'>{_cel(tot, 0)}</td></tr>")
    leg = "".join(f"<span class='lg' style='background:{f};color:{t}'>{'≥' if n == 50 else ''}{n}</span>"
                  for n, f, t in _TONS_CHUVA)
    return (f"<h4 class='sub'>🌧️ {e(titulo)}: chuva prevista dia a dia (mm) — {dias[0]:%d/%m} a {dias[-1]:%d/%m}</h4>"
            f"<table class='cal'>{''.join(linhas)}</table>"
            f"<p class='leg'>Escala (mm/dia): {leg} · em branco: menos de 1 mm · fim de semana em destaque</p>")


def _media(vals) -> float | None:
    vals = [x for x in vals if x is not None]
    return sum(vals) / len(vals) if vals else None


# % do normal -> cor (divergente: vermelho = abaixo, cinza = perto da média, azul = acima)
CLASSES_NORMAL = ((50, "#b2182b", "abaixo de 50%"), (80, "#ef8a62", "50 a 80%"), (120, "#cfd3cc", "80 a 120%"),
                  (150, "#67a9cf", "120 a 150%"), (None, "#2166ac", "150% ou mais"))
# caixa de cada mapa (lon oeste, lon leste, lat norte, lat sul)
_CAIXA_MT = (-61.0, -50.6, -9.6, -17.6)
_CAIXA_OUTRAS = (-60.0, -40.0, -1.0, -31.0)
# nome curto no mapa e lado do rótulo (d = direita, padrão; e = esquerda; a = acima; b = abaixo), para não colar
_ROTULO_MAPA = {"sorriso": ("Sorriso", "e"), "sinop": ("Sinop", "d"), "lucas_do_rio_verde": ("Lucas", "d"),
                "nova_mutum": ("Nova Mutum", "d"), "diamantino": ("Diamantino", "d"), "sapezal": ("Sapezal", "a"),
                "campo_novo_do_parecis": ("C. N. Parecis", "b"), "querencia": ("Querência", "e"),
                "primavera_do_leste": ("Primavera", "d"), "rondonopolis": ("Rondonópolis", "e"),
                "rio_verde": ("Rio Verde", "d"), "dourados": ("Dourados", "e"), "cascavel": ("Cascavel", "d"),
                "cruz_alta": ("Cruz Alta", "d"), "luis_eduardo_magalhaes": ("L. E. Magalhães", "e"),
                "balsas": ("Balsas", "b"), "urucui": ("Uruçuí", "d"), "campos_lindos": ("C. Lindos", "e"),
                "pergamino_ar": ("Pergamino", "d"), "marcos_juarez_ar": ("M. Juárez", "d"),
                "pehuajo_ar": ("Pehuajó", "d"), "santarem": ("Santarém", "d"), "miritituba": ("Miritituba", "d"),
                "uberlandia": ("Uberlândia", "d"), "ribeirao_preto": ("Ribeirão Preto", "d"),
                "chapeco": ("Chapecó", "e")}


def _cor_normal(pct: float | None) -> str | None:
    if pct is None:
        return None
    return next(c for lim, c, _ in CLASSES_NORMAL if lim is None or pct < lim)


def _mapa_normal(cidades: list[str], v, serie: str, caixa: tuple, titulo: str, destaque: tuple = ()) -> str:
    """Mapa de pontos: cada cidade colorida pelo % do normal da `serie` (acum_15d ou previsao_15d), com nome curto
    e valor ao lado. Estados em cinza claro; `destaque` em tom um pouco mais forte. Sem normal: vazio."""
    from nivon.fontes.clima_open_meteo import MUNICIPIOS, NOMES
    pts = []
    for c in cidades:
        pct = _pct_normal(v(serie, c, item=True))
        if pct is not None and c in MUNICIPIOS:
            pts.append((c, pct, *mapa_br.projetar(*MUNICIPIOS[c])))
    if not pts:
        return ""
    x0, y0 = mapa_br.projetar(caixa[2], caixa[0])
    x1, y1 = mapa_br.projetar(caixa[3], caixa[1])
    w, h = x1 - x0, y1 - y0
    k = 300 / w  # texto e pontos em tamanho constante, qualquer que seja o zoom
    t = _SVG_TXT
    p = [(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='{x0:.1f} {y0:.1f} {w:.1f} {h:.1f}' width='100%' "
          f"role='img'><rect x='{x0:.1f}' y='{y0:.1f}' width='{w:.1f}' height='{h:.1f}' fill='#f7f9fb'/>")]
    for uf, d in mapa_br.CONTORNO.items():
        cor = "#e2e7de" if uf in destaque else "#eef0eb"
        p.append(f"<path d='{d}' fill='{cor}' stroke='#ffffff' stroke-width='{1.2 / k:.2f}'/>")
    if any(c.endswith("_ar") for c, *_ in pts):
        ax, ay = mapa_br.projetar(-31.0, -63.6)
        p.append(f"<text x='{ax:.1f}' y='{ay:.1f}' {t} font-size='{9 / k:.2f}' font-weight='700' "
                 f"letter-spacing='{1 / k:.2f}' fill='#aab2a6'>ARGENTINA</text>")
    for c, pct, x, y in pts:
        nome, lado = _ROTULO_MAPA.get(c, (NOMES.get(c, c), "d"))
        txt = f"{round(pct)}%"
        dx, dy, anc = {"d": (9, 3.5, "start"), "e": (-9, 3.5, "end"), "a": (0, -9, "middle"),
                       "b": (0, 18, "middle")}[lado]
        p.append(f"<g><title>{html.escape(NOMES.get(c, c))}: {txt} do normal</title>"
                 f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{6 / k:.2f}' fill='{_cor_normal(pct)}' "
                 f"stroke='#fff' stroke-width='{1.5 / k:.2f}'/>"
                 f"<text x='{x + dx / k:.2f}' y='{y + dy / k:.2f}' text-anchor='{anc}' {t} font-size='{9 / k:.2f}' "
                 f"fill='#33413a'>{html.escape(nome)} <tspan font-weight='800' fill='#1d2a24'>{txt}</tspan>"
                 "</text></g>")
    p.append("</svg>")
    return f"<figure class='mapa'><figcaption><b>{titulo}</b></figcaption>{''.join(p)}</figure>"


def _mapas_normal(nome: str, cidades: list[str], v, anos: tuple | None, caixa: tuple, destaque: tuple = ()) -> str:
    """Par de mapas (últimos 15 dias | previstos para 15 dias) em % do normal, com legenda das cores."""
    if not anos:
        return ""
    a = _mapa_normal(cidades, v, "clima.acum_15d", caixa, "Últimos 15 dias", destaque)
    b = _mapa_normal(cidades, v, "clima.previsao_15d", caixa, "Próximos 15 dias (previsão)", destaque)
    if not (a or b):
        return ""
    leg = "".join(f"<span><i class='bl' style='background:{c}'></i>{r}</span>" for _, c, r in CLASSES_NORMAL)
    return (f"<h4 class='sub'>🗺️ {nome}: chuva em % da referência histórica ({anos[0]}–{anos[1]}, mesmos 15 dias)</h4>"
            f"<div class='mapas'><div class='mp'>{a}</div><div class='mp'>{b}</div></div><div class='leg'>{leg}</div>")


# Mapas do Brasil (grade clima_grade): série, título, escala, unidade da legenda
_MAPAS_GRADE = (("clima.grade_acum_15d", "Chuva acumulada — últimos 15 dias", mapa_clima.CHUVA, "mm"),
                ("clima.grade_previsao_15d", "Chuva prevista — próximos 15 dias", mapa_clima.CHUVA, "mm"),
                ("clima.grade_tmax_7d", "Temperatura máxima e mínima — próximos 7 dias", mapa_clima.TEMPERATURA, "°C"),
                ("clima.grade_ur_7d", "Umidade relativa do ar — próximos 7 dias", mapa_clima.UMIDADE_AR, "%"),
                ("clima.grade_umidade_solo", "Umidade do solo", mapa_clima.SOLO, "% do volume"))


def _chip(classes, v, txt) -> str:
    c = mapa_clima.cor(classes, v)
    return txt if c is None else f"<span class='chip' style='background:{c}'></span>{txt}"


def _regra_clima(serie: str, vals: list[tuple[float, str]]) -> str:
    """Comentário do bloco de clima por regra fixa (sem IA, sem causa): extremos entre as cidades da tabela."""
    if len(vals) < 2:
        return ""
    lo, hi = _extremo(vals, False, 0), _extremo(vals, True, 0)
    n = lambda x: _num_br(Decimal(round(x)), 0)  # noqa: E731
    if n(lo[0]) == n(hi[0]):  # todas iguais no arredondamento: não há extremo a apontar
        return ""
    if serie == "clima.grade_acum_15d":
        return f"Maior acumulado em 15 dias: {hi[1]}, {n(hi[0])} mm; menor: {lo[1]}, {n(lo[0])} mm."
    if serie == "clima.grade_previsao_15d":
        return f"Maior chuva prevista em 15 dias: {hi[1]}, {n(hi[0])} mm; menor: {lo[1]}, {n(lo[0])} mm."
    if serie == "clima.grade_tmax_7d":  # lido na grade de 1° interpolada: estimado, não medido na cidade
        return (f"Máximas médias estimadas (grade 1°) entre {n(lo[0])} °C e {n(hi[0])} °C nas cidades "
                f"acompanhadas; mais alta em {hi[1]}.")
    if serie == "clima.grade_ur_7d":
        return (f"Umidade média do ar estimada (grade 1°): menor em {lo[1]}, {n(lo[0])}%; "
                f"maior em {hi[1]}, {n(hi[0])}%.")
    return f"Menor umidade do solo: {lo[1]}, {n(lo[0])}%; maior: {hi[1]}, {n(hi[0])}%."


def _frases_comparacao(cidades: dict, v, comp: dict, ano_ant: int | None) -> list[str]:
    """Regra fixa: em quantas localidades a chuva dos últimos 15 dias ficou abaixo do ano anterior e da média."""
    if not comp:
        return []
    pares = [(float(x), (comp.get(c) or {}).get("acum15") or {}) for c in cidades
             if (x := v("clima.acum_15d", c)) is not None]
    out = []
    for chave, rot in (("ant", f"da registrada em {ano_ant}" if ano_ant else "da do ano anterior"),
                       ("med", "da média 2010–2024")):
        com = [(x, h[chave]) for x, h in pares if h.get(chave) is not None]
        if com:
            abaixo = sum(1 for x, ref in com if x < ref)
            out.append(f"Chuva dos últimos 15 dias abaixo {rot} em {abaixo} de {len(com)} localidades.")
    return out


def _solo_atual(comp: dict, c: str) -> float | None:
    """Umidade do solo 'atual' da tabela: a reanálise mais recente (7 a 28 cm, mesma camada da média)."""
    sa = (comp.get(c) or {}).get("solo_atual")
    return _plausivel(sa[0], "umidade") if sa else None


def _blocos_grade(lista: list[dict], regioes, nomes: dict, v, e, ano_ant: int | None,
                  sintese: list | None = None, nota_inicial: bool = True, ref: date | None = None) -> str:
    """Um bloco por variável: mapa do Brasil em cores (esquerda) e tabela das cidades de referência (direita).
    `sintese` recebe (série, comentário) de cada bloco para a análise final; `nota_inicial=False` deixa a nota dos
    mapas para o cartão de notas de leitura."""
    from nivon.fontes.clima_open_meteo import MUNICIPIOS
    grades = {i["item"]: (i.get("detalhe") or {}).get("grade") for i in lista if i["item"].startswith("clima.grade_")}
    if not any(grades.values()):
        return ""
    tmin = grades.get("clima.grade_tmin_7d") or []
    ur_min = grades.get("clima.grade_ur_min_7d") or []
    pontos = [(*MUNICIPIOS[c], nomes[c]) for _, m in regioes for c in m if c in MUNICIPIOS and not c.endswith("_ar")]
    ap = str(ano_ant) if ano_ant else "ano ant."
    atual_lbl = str(ano_ant + 1) if ano_ant else "atual"
    comp = next((i["comparacao"] for i in lista if i.get("comparacao")), None) or {}
    cidades_tab = [c for _, m in regioes for c in m]
    n0 = lambda x, suf="": "—" if x is None else _num_br(Decimal(round(x)), 0) + suf  # noqa: E731
    out = []

    def num(c, serie, grade):
        """Valor principal da cidade na variável do bloco (o mesmo da 1ª coluna com cor), para a regra."""
        if serie in ("clima.grade_acum_15d", "clima.grade_previsao_15d", "clima.grade_umidade_solo"):
            x = v({"clima.grade_acum_15d": "clima.acum_15d", "clima.grade_previsao_15d": "clima.previsao_15d",
                   "clima.grade_umidade_solo": "clima.umidade_solo"}[serie], c)
            if serie == "clima.grade_umidade_solo":
                return _solo_atual(comp, c)
            return None if x is None else float(x)
        if c not in MUNICIPIOS or c.endswith("_ar"):
            return None
        tipo = "temperatura" if serie == "clima.grade_tmax_7d" else "umidade"
        return _plausivel(mapa_clima.valor_em(grade, *MUNICIPIOS[c]), tipo)

    # período de cada bloco no título (acumulado = 15 dias até a véspera; previsão a partir do dia da previsão)
    periodos = {} if ref is None else {
        "clima.grade_acum_15d": (ref - timedelta(days=15), ref - timedelta(days=1)),
        "clima.grade_previsao_15d": (ref, ref + timedelta(days=14)),
        "clima.grade_tmax_7d": (ref, ref + timedelta(days=6)), "clima.grade_ur_7d": (ref, ref + timedelta(days=6))}
    for serie, titulo, classes, unidade in _MAPAS_GRADE:
        grade = grades.get(serie)
        if not grade:
            continue
        if serie in periodos:
            a_, b_ = periodos[serie]
            titulo = f"{titulo} ({a_:%d/%m} a {b_:%d/%m})"
        ant_lbl, med_lbl = (ap, "2010–2024")

        def par(a, b, suf=""):
            return "—" if a is None and b is None else f"{n0(a, suf)} / {n0(b, suf)}"

        def cp(c, chave):
            return (comp.get(c) or {}).get(chave) or {}
        if serie == "clima.grade_acum_15d":
            cab = ((atual_lbl, "mm"), (ant_lbl, "mm"), ("Média", f"{med_lbl} · mm"))

            def cels(c, classes=classes):
                x = v("clima.acum_15d", c)
                x = None if x is None else float(x)
                return (_chip(classes, x, n0(x)), n0(cp(c, "acum15").get("ant")), n0(cp(c, "acum15").get("med")))
        elif serie == "clima.grade_previsao_15d":
            cab = ((f"Prev. {atual_lbl}", "7d / 15d · mm"), (f"Reanál. {ant_lbl}", "7d / 15d · mm"),
                   ("Média", f"{med_lbl} · mm"))

            def cels(c, classes=classes):
                x7, x15 = v("clima.chuva_7d", c), v("clima.previsao_15d", c)
                x7, x15 = (None if x is None else float(x) for x in (x7, x15))
                return (_chip(classes, x15, par(x7, x15)),
                        par(cp(c, "prev7").get("ant"), cp(c, "prev15").get("ant")),
                        par(cp(c, "prev7").get("med"), cp(c, "prev15").get("med")))
        elif serie == "clima.grade_tmax_7d":
            cab = ((f"Prev. {atual_lbl}", "Máx / Mín · °C"), (f"Reanál. {ant_lbl}", "Máx / Mín · °C"),
                   ("Média", f"{med_lbl} · °C"))

            def cels(c, classes=classes, grade=grade):
                mx = mn = None
                if c in MUNICIPIOS and not c.endswith("_ar"):
                    mx = _plausivel(mapa_clima.valor_em(grade, *MUNICIPIOS[c]), "temperatura")
                    mn = _plausivel(mapa_clima.valor_em(tmin, *MUNICIPIOS[c]), "temperatura") if tmin else None
                return (_chip(classes, mx, par(mx, mn, "°")),
                        par(cp(c, "tmax").get("ant"), cp(c, "tmin").get("ant"), "°"),
                        par(cp(c, "tmax").get("med"), cp(c, "tmin").get("med"), "°"))
        elif serie == "clima.grade_ur_7d":
            cab = ((f"Prev. {atual_lbl}", "Méd / Mín · %"), (f"Reanál. {ant_lbl}", "Méd / Mín · %"),
                   ("Média", f"{med_lbl} · %"))

            def cels(c, classes=classes, grade=grade):
                md = mn = None
                if c in MUNICIPIOS and not c.endswith("_ar"):
                    md = _plausivel(mapa_clima.valor_em(grade, *MUNICIPIOS[c]), "umidade")
                    mn = _plausivel(mapa_clima.valor_em(ur_min, *MUNICIPIOS[c]), "umidade") if ur_min else None
                return (_chip(classes, md, par(md, mn)),
                        par(cp(c, "urmed").get("ant"), cp(c, "urmin").get("ant")),
                        par(cp(c, "urmed").get("med"), cp(c, "urmin").get("med")))
        else:
            # o dia mais comum entre as cidades vai no cabeçalho; cidade com reanálise de outro dia mostra o seu
            dias_solo = Counter(sa[1] for c in cidades_tab if (sa := (comp.get(c) or {}).get("solo_atual")))
            dia_cab = max(dias_solo, key=lambda x: (dias_solo[x], x)) if dias_solo else None
            sub = f"% vol. · {dia_cab:%d/%m}" if dia_cab else "% vol."
            cab = (("Atual", sub), (ant_lbl, sub), ("Média", f"{med_lbl} · %"))

            def cels(c, classes=classes):
                x = _solo_atual(comp, c)
                sa = (comp.get(c) or {}).get("solo_atual")
                outro = f" ({sa[1]:%d/%m})" if sa and x is not None and sa[1] != dia_cab else ""
                return (_chip(classes, x, n0(x) + outro), n0(_plausivel(cp(c, "solo").get("ant"), "umidade")),
                        n0(_plausivel(cp(c, "solo").get("med"), "umidade")))
        linhas = ["<tr class='c2'><td class='nm'>Município</td>"
                  + "".join(f"<td class='v'>{h}<br><span class='u'>{sub_}</span></td>" for h, sub_ in cab) + "</tr>"]
        for regiao, membros in regioes:
            if not membros:
                continue
            linhas.append(f"<tr class='rgc'><td colspan='{len(cab) + 1}'>{e(regiao)}</td></tr>")
            linhas += [f"<tr><td class='nm'>{e(nomes[c])}</td>" + "".join(f"<td class='v'>{x}</td>" for x in cels(c))
                       + "</tr>" for c in membros]
        vals = [(x, nomes[c]) for _, m in regioes for c in m if (x := num(c, serie, grade)) is not None]
        cidades = [c for _, m in regioes for c in m]
        chaves = {"clima.grade_acum_15d": ("acum15",), "clima.grade_previsao_15d": ("prev7", "prev15"),
                  "clima.grade_tmax_7d": ("tmax", "tmin"), "clima.grade_ur_7d": ("urmed", "urmin"),
                  "clima.grade_umidade_solo": ("solo",)}[serie]
        sem_hist = "" if any(cp(c, k).get(q) is not None for c in cidades for k in chaves for q in ("ant", "med")) \
            else f"<p class='sub2'>{ant_lbl} e média 2010–2024: histórico ainda não carregado.</p>"
        if serie == "clima.grade_umidade_solo":
            dia_r = f" de {dia_cab:%d/%m}" if dia_cab else ""
            dia_m = f" em {ref:%d/%m}" if ref else ""
            sem_hist = (f"<p class='sub2'>Mapa: modelo de previsão{dia_m}, 9 a 27 cm. Tabela: reanálise ERA5"
                        f"{dia_r}, 7 a 28 cm (a do histórico). Cor e número podem diferir.</p>" + sem_hist)
        # pacote: 2 blocos por página; o 2º e o 4º cartão que de fato saíram abrem página
        quebra = " qp" if len(out) in (1, 3) else ""
        if sintese is not None:
            sintese.append((serie, _regra_clima(serie, vals)))
        # comentário e nota sob o mapa (a tabela das 23 localidades ocupa a coluna direita inteira): dois blocos
        # por página
        out.append(f"<section class='cartao clm{quebra}'><h3>{titulo}</h3><div class='mapas mg'><div class='mp'>"
                   f"{mapa_clima.svg(grade, classes, pontos)}{mapa_clima.legenda(classes, unidade)}{sem_hist}"
                   f"{_comentario(_regra_clima(serie, vals))}</div>"
                   f"<div class='mp'><table class='clima cid'>{''.join(linhas)}</table></div></div></section>")
    if not out:
        return ""
    if not nota_inicial:
        return "".join(out)
    return ("<p class='nclima'>Mapas: grade de 1° da Open-Meteo interpolada dentro do Brasil (pontos pretos = cidades "
            "da tabela). Temperatura e umidade do ar das cidades lidas no mapa; mínima = média das mínimas "
            "diárias.</p>" + "".join(out))


def _grafico_regioes(regioes: list[tuple[str, list[str]]], v) -> str:
    """Barras horizontais por região: chuva dos últimos 15 dias e prevista para 15 dias, em % do normal
    (linha em 100%). Sem normal carregada: mesmas barras em mm. Média simples das cidades da região."""
    linhas, modo_pct = [], True
    for nome, membros in regioes:
        pp = [_pct_normal(v("clima.acum_15d", c, item=True)) for c in membros]
        pf = [_pct_normal(v("clima.previsao_15d", c, item=True)) for c in membros]
        linhas.append((nome, _media(pp), _media(pf),
                       _media(float(x) if x is not None else None for x in (v("clima.acum_15d", c) for c in membros)),
                       _media(float(x) if x is not None else None for x in (v("clima.previsao_15d", c) for c in membros))))
    if all(p is None and f is None for _, p, f, _, _ in linhas):
        modo_pct = False
        linhas = [(n, a, b, a, b) for n, _, _, a, b in linhas]
    linhas = [x for x in linhas if x[1] is not None or x[2] is not None]
    if not linhas:
        return ""
    W, esq, dir_, barra, gap = 720, 120, 60, 11, 10
    H = 30 + len(linhas) * (2 * barra + gap) + 22
    teto = max([100.0] * modo_pct + [x for _, a, b, _, _ in linhas for x in (a, b) if x is not None])
    teto = max(10.0, teto * 1.08)
    esc = (W - esq - dir_) / teto
    partes = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' role='img'>"]
    y = 26
    for nome, a, b, mm_a, mm_b in linhas:
        partes.append(f"<text x='{esq - 8}' y='{y + barra + 4}' text-anchor='end' {_SVG_TXT} font-size='11' "
                      f"fill='#1f2a24'>{html.escape(nome)}</text>")
        for val, mm, cor, quem in ((a, mm_a, COR_PASSADO, "últimos 15 dias"), (b, mm_b, COR_PREVISAO, "próximos 15 dias")):
            if val is not None:
                w = max(2.0, val * esc)
                rot = (f"{_num_br(Decimal(str(round(val))), 0)}%" if modo_pct else f"{_num_br(Decimal(str(round(val))), 0)} mm")
                dica = f"{nome}, {quem}: {rot}" + (f" ({_num_br(Decimal(str(round(mm))), 0)} mm)" if modo_pct and mm is not None else "")
                partes.append(f"<rect x='{esq}' y='{y}' width='{w:.1f}' height='{barra}' rx='2' fill='{cor}'>"
                              f"<title>{html.escape(dica)}</title></rect>"
                              f"<text x='{esq + w + 4:.1f}' y='{y + barra - 2}' {_SVG_TXT} font-size='9.5' "
                              f"fill='#33413a'>{rot}</text>")
            y += barra
        y += gap
    if modo_pct:
        x100 = esq + 100 * esc
        partes.append(f"<line x1='{x100:.1f}' y1='20' x2='{x100:.1f}' y2='{y - gap + 2}' stroke='#5d6b62' "
                      f"stroke-dasharray='4 3' stroke-width='1'/><text x='{x100:.1f}' y='15' text-anchor='middle' "
                      f"{_SVG_TXT} font-size='9.5' fill='#5d6b62'>normal (100%)</text>")
    ly = H - 8
    partes.append(f"<rect x='{esq}' y='{ly - 9}' width='12' height='10' rx='2' fill='{COR_PASSADO}'/>"
                  f"<text x='{esq + 16}' y='{ly}' {_SVG_TXT} font-size='10' fill='#33413a'>Últimos 15 dias (estimativa)</text>"
                  f"<rect x='{esq + 200}' y='{ly - 9}' width='12' height='10' rx='2' fill='{COR_PREVISAO}'/>"
                  f"<text x='{esq + 216}' y='{ly}' {_SVG_TXT} font-size='10' fill='#33413a'>Próximos 15 dias (previsão)</text>")
    partes.append("</svg>")
    titulo = "% do normal" if modo_pct else "mm (média histórica ainda não carregada)"
    return f"<h4 class='sub'>📊 Chuva por região — {titulo}</h4><div class='graf'>{''.join(partes)}</div>"


def _grafico_dia_a_dia(cidades: list[str], v, titulo: str) -> str:
    """Barras diárias: 15 dias passados (estimativa) e 15 à frente (previsão), média das cidades; linha tracejada
    = média diária normal de cada janela (normal de 15 dias / 15)."""
    passado: dict[date, list[float]] = {}
    futuro: dict[date, list[float]] = {}
    for c in cidades:
        for d, mm in _diaria(v("clima.acum_15d", c, item=True)):
            if mm is not None:
                passado.setdefault(d, []).append(mm)
        for d, mm in _diaria(v("clima.previsao_15d", c, item=True)):
            if mm is not None:
                futuro.setdefault(d, []).append(mm)
    dias = [(d, sum(x) / len(x), False) for d, x in sorted(passado.items())] + \
           [(d, sum(x) / len(x), True) for d, x in sorted(futuro.items()) if d not in passado]
    if not futuro:
        return ""
    n_p = _media([(v("clima.acum_15d", c, item=True) or {}).get("normal", {}).get("mm") for c in cidades])
    n_f = _media([(v("clima.previsao_15d", c, item=True) or {}).get("normal", {}).get("mm") for c in cidades])
    W, H, esq, base, topo = 720, 190, 34, 160, 14
    teto = max([1.0] + [mm for _, mm, _ in dias] + [x / 15 for x in (n_p, n_f) if x]) * 1.15
    passo = (W - esq - 6) / len(dias)
    esc = (base - topo) / teto
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' role='img'>"]
    for k in range(0, int(teto) + 1, max(1, int(teto / 4) or 1)):
        y = base - k * esc
        p.append(f"<line x1='{esq}' y1='{y:.1f}' x2='{W - 6}' y2='{y:.1f}' stroke='#e3e6dd' stroke-width='1'/>"
                 f"<text x='{esq - 4}' y='{y + 3:.1f}' text-anchor='end' {_SVG_TXT} font-size='9' fill='#5d6b62'>{k}</text>")
    hoje_x = None
    for n, (d, mm, prev) in enumerate(dias):
        x = esq + n * passo
        if prev and hoje_x is None:
            hoje_x = x
        h = max(0.0, mm * esc)
        p.append(f"<rect x='{x + 1.5:.1f}' y='{base - h:.1f}' width='{passo - 3:.1f}' height='{h:.1f}' rx='2' "
                 f"fill='{COR_PREVISAO if prev else COR_PASSADO}'><title>{d:%d/%m}: "
                 f"{_num_br(Decimal(str(round(mm, 1))), 1)} mm</title></rect>")
        if n % 2 == 0:
            p.append(f"<text x='{x + passo / 2:.1f}' y='{base + 12}' text-anchor='middle' {_SVG_TXT} font-size='8.5' "
                     f"fill='#5d6b62'>{d:%d/%m}</text>")
    for normal, ini, fim in ((n_p, 0, hoje_x), (n_f, hoje_x, None)):
        if normal and ini is not None:
            y = base - normal / 15 * esc
            x0, x1 = (esq if ini == 0 else ini), (fim if fim is not None else W - 6)
            p.append(f"<line x1='{x0:.1f}' y1='{y:.1f}' x2='{x1:.1f}' y2='{y:.1f}' stroke='#33413a' "
                     f"stroke-dasharray='5 3' stroke-width='1.5'/>")
    if hoje_x is not None:
        p.append(f"<line x1='{hoje_x:.1f}' y1='{topo - 4}' x2='{hoje_x:.1f}' y2='{base}' stroke='#c27a1a' stroke-width='1.5'/>"
                 f"<text x='{hoje_x + 4:.1f}' y='{topo + 4}' {_SVG_TXT} font-size='9.5' fill='#c27a1a'>hoje</text>")
    ly = H - 6
    leg = (f"<rect x='{esq}' y='{ly - 9}' width='12' height='10' rx='2' fill='{COR_PASSADO}'/>"
           f"<text x='{esq + 16}' y='{ly}' {_SVG_TXT} font-size='10' fill='#33413a'>Estimativa (passado)</text>"
           f"<rect x='{esq + 150}' y='{ly - 9}' width='12' height='10' rx='2' fill='{COR_PREVISAO}'/>"
           f"<text x='{esq + 166}' y='{ly}' {_SVG_TXT} font-size='10' fill='#33413a'>Previsão</text>")
    if n_p or n_f:
        leg += (f"<line x1='{esq + 250}' y1='{ly - 4}' x2='{esq + 272}' y2='{ly - 4}' stroke='#33413a' "
                f"stroke-dasharray='5 3' stroke-width='1.5'/><text x='{esq + 278}' y='{ly}' {_SVG_TXT} font-size='10' "
                f"fill='#33413a'>Média diária normal</text>")
    p.append(leg + "</svg>")
    return f"<h4 class='sub'>📈 {html.escape(titulo)} (mm/dia)</h4><div class='graf'>{''.join(p)}</div>"


def _tabela_regioes(titulo: str, regioes: list[tuple[str, list[str]]], cidades: dict, v, e, *,
                    ano_ant: int | None = None, nota: str = "") -> str:
    """Tabela por região: chuva acumulada (passado) e prevista, cada uma com o normal em mm e o % do normal,
    e umidade do solo. O normal aparece em mm ao lado do % para a conta ficar à vista."""
    ap = str(ano_ant) if ano_ant else "ano ant."
    cab = ("<colgroup><col class='cn'>" + "<col>" * 12 + "</colgroup>"
           "<tr class='c2'><td rowspan='2' class='nm'>Cidade</td>"
           "<td colspan='5' class='g gs'>Chuva acumulada (mm)</td>"
           "<td colspan='4' class='g gs'>Chuva prevista (mm)</td>"
           "<td colspan='3' class='g gs'>Umidade do solo (%)</td></tr><tr class='c2'>"
           f"<td class='v gs'>7 dias</td><td class='v'>15 dias</td><td class='v'>Em {ap}</td>"
           "<td class='v'>Normal</td><td class='v'>% normal</td>"
           "<td class='v gs'>7 dias</td><td class='v'>15 dias</td><td class='v'>Normal</td>"
           "<td class='v'>% normal</td>"
           f"<td class='v gs'>Hoje</td><td class='v'>Em {ap}</td><td class='v'>Normal</td></tr>")
    linhas = []
    for regiao, membros in regioes:
        if not membros:
            continue
        linhas.append(f"<tr class='rgc'><td colspan='13'>{e(regiao)}</td></tr>")
        for c in membros:
            u = v("clima.umidade_solo", c)
            solo = _cel(u, 0, "%")
            if u is not None and float(u) < SOLO_SECO:
                solo = f"<span class='nrm ab'>{solo}</span>"
            iu = v("clima.umidade_solo", c, item=True) or {}
            iac = v("clima.acum_15d", c, item=True) or {}
            ipr = v("clima.previsao_15d", c, item=True) or {}
            ant = lambda x, suf="": "—" if x is None else _num_br(Decimal(round(x)), 0) + suf  # noqa: E731
            cels = [_cel(v("clima.acum_7d", c), 0), _cel(v("clima.acum_15d", c), 0), ant(iac.get("ano_anterior")),
                    ant((iac.get("normal") or {}).get("mm")), _cel_normal(_pct_normal(iac or None)),
                    _cel(v("clima.chuva_7d", c), 0), _cel(v("clima.previsao_15d", c), 0),
                    ant((ipr.get("normal") or {}).get("mm")), _cel_normal(_pct_normal(ipr or None)),
                    solo, ant(iu.get("ano_anterior"), "%"), ant((iu.get("normal") or {}).get("mm"), "%")]
            linhas.append(f"<tr><td class='nm'>{e(cidades[c])}</td>"
                          + "".join(f"<td class='v{' gs' if k in (0, 5, 9) else ''}'>{x}</td>"
                                    for k, x in enumerate(cels)) + "</tr>")
    if not linhas:
        return ""
    return (f"<h4 class='sub'>{titulo}</h4><table class='clima'>{cab}{''.join(linhas)}</table>"
            + (f"<p class='nclima'>{nota}</p>" if nota else ""))


def _tabela_clima(lista: list[dict], e) -> str:
    enso = next((i for i in lista if i["item"] == "enso.oni"), None)
    grades = [i for i in lista if i["item"].startswith("clima.grade_")]
    lista = [i for i in lista if i["item"] not in ("enso.oni", "inpe.focos_ref") and i not in grades]
    por = {(i["item"], i["entidade"]): i for i in lista}
    lista = [i for i in lista if i["entidade"] not in _FORA_DO_CLIMA]
    nomes = {i["entidade"]: _nome_municipio(i) for i in lista if i["entidade"] is not None}

    def v(serie, c, item=False):
        i = por.get((serie, c))
        return i if item else (i or {}).get("valor")

    conhecidas = {c for _, m in REGIOES_MT + REGIOES_OUTRAS for c in m}
    mt = [(r, [c for c in m if c in nomes]) for r, m in REGIOES_MT]
    outras = [(r, [c for c in m if c in nomes]) for r, m in REGIOES_OUTRAS]
    resto = [c for c in nomes if c not in conhecidas]
    if resto:
        outras.append(("Outras", resto))
    mt, outras = [x for x in mt if x[1]], [x for x in outras if x[1]]
    cidades_mt = [c for _, m in mt for c in m]
    ref = max((i["data_referencia"] for i in lista if i["data_referencia"]), default=None)
    quando = f" — previsão emitida em {ref:%d/%m}" if ref else ""
    anos = next((i["normal"]["anos"] for i in lista if i.get("normal")), None)
    ano_ant = ref.year - 1 if ref else None
    normal = (f"<b>Em {ano_ant or 'ano ant.'}</b> e <b>Normal</b> referem-se aos mesmos 15 dias da coluna ao lado: "
              f"no ano passado e na média de {anos[0]}–{anos[1]} ({anos[2]} anos) da mesma cidade. "
              "<b>% normal</b> = chuva de 15 dias ÷ normal (100% = igual à média): "
              "<span class='nrm ab'>vermelho</span> abaixo de 80%, <span class='nrm ac'>azul</span> acima de 120%."
              if anos else "Normal e % normal: média histórica ainda não carregada.")
    regioes_todas = [(f"MT {r}", m) for r, m in mt] + outras
    sintese: list[tuple[str, str]] = []
    brasil = _blocos_grade(grades, regioes_todas, nomes, v, e, ano_ant, sintese, nota_inicial=False, ref=ref)
    if brasil:
        # especificação de 17/12 (3 páginas, mapas 1/2/2, sem focos): p1 ENSO + alertas + chuva acumulada +
        # análise + fontes e notas; p2 chuva prevista + temperatura; p3 umidade do ar + umidade do solo
        cid = {c: nomes[c] for _, m in mt + outras for c in m}
        comp = next((i["comparacao"] for i in grades if i.get("comparacao")), None) or {}
        blocos = brasil.split("<section class='cartao clm")
        p1 = "<section class='cartao clm" + blocos[1] if len(blocos) > 1 else ""
        resto = "".join("<section class='cartao clm" + b for b in blocos[2:])
        # a análise não repete o comentário da chuva acumulada (logo acima, na mesma página)
        frases = _frases_comparacao(cid, v, comp, ano_ant)
        frases += [t for serie, t in sintese if t and serie in ("clima.grade_previsao_15d", "clima.grade_tmax_7d",
                                                                 "clima.grade_ur_7d", "clima.grade_umidade_solo")]
        analise = (" ".join(frases) + " Indicadores de modelo, reanálise e previsão, sozinhos, não permitem "
                   "concluir perdas produtivas nem condições de tráfego." if frases else "")
        fontes = ("<section class='cx mt'><h4>Fontes e notas de leitura</h4><p>Open-Meteo: mapas em grade de 1° "
                  "interpolada dentro do Brasil (pontos pretos = municípios das tabelas); chuva dos últimos 15 dias "
                  "e umidade do solo são estimativas de modelo, não pluviômetro. Valores de temperatura e umidade do "
                  "ar por cidade são lidos na grade do mapa; mínima = média das mínimas diárias. "
                  f"{ano_ant or 'Ano anterior'} e média 2010–2024: reanálise ERA5 nos mesmos dias do calendário "
                  "(chuva = acumulado do período; temperatura e umidade = média dos 7 dias), média com pelo menos "
                  f"{NORMAL_MIN_ANOS} dos 15 anos; não é a normal climatológica oficial. NOAA: índice ONI do ENSO, "
                  "trimestre móvel." + (f" Previsão emitida em {ref:%d/%m/%Y}." if ref else "") + "</p></section>")
        solo = (lambda c: _solo_atual(comp, c)) if comp else None
        dias_solo = Counter(sa[1] for c in cid if (sa := (comp.get(c) or {}).get("solo_atual")))
        dia_solo = max(dias_solo, key=lambda x: (dias_solo[x], x)) if dias_solo else None
        return (_cartao_enso(enso) + _cartao_alertas(cid, v, e, solo, dia_solo) + p1
                + (f"<section class='cx an'><h4>Análise meteorológica</h4><p>{e(analise)}</p></section>"
                   if analise else "") + fontes + resto)
    else:
        meio = ((_grafico_regioes(mt + outras, v) if not anos else "")
                + _mapas_normal("Mato Grosso", cidades_mt, v, anos, _CAIXA_MT, ("MT",))
                + _tabela_regioes(f"📍 Mato Grosso{quando}", mt, nomes, v, e, ano_ant=ano_ant, nota=normal)
                + _grafico_dia_a_dia(cidades_mt, v, "Mato Grosso: chuva dia a dia, média dos polos")
                + _calendario_chuva({c: nomes[c] for c in cidades_mt}, v, e, REGIOES_MT, "Mato Grosso")
                + _mapas_normal("Outras regiões", [c for _, m in outras for c in m], v, anos, _CAIXA_OUTRAS)
                + _tabela_regioes("🌎 Outras regiões produtoras", outras, nomes, v, e, ano_ant=ano_ant,
                                  nota=normal)
                + _calendario_chuva({c: nomes[c] for _, m in outras for c in m}, v, e, outras, "Outras regiões"))
    corpo = (_caixa_enso(enso) + _alertas_clima({c: nomes[c] for _, m in mt + outras for c in m}, v, e)
             + meio
             + f"<p class='leg'>Chuva dos últimos dias e umidade do solo (camada de 9 a 27 cm): estimativa de modelo, "
               "não pluviômetro. Previsão: Open-Meteo.</p>")
    return corpo if nomes or enso else "<p>sem dado</p>"


_PORTOS = (("paranagua", "Paranaguá"), ("santos", "Santos"))
# Demais line-ups publicados, fora do Total (Paranaguá + Santos, como a planilha do Bruno).
# Agência marítima = terceiro (portos_agencia.*): identificado no nome, nunca somado ao oficial.
_PORTOS_OUTROS = (("sao_francisco_do_sul", "São Francisco do Sul"), ("santarem", "Santarém"), ("itaqui", "Itaqui"),
                  ("vila_do_conde", "Vila do Conde"), ("itacoatiara", "Itacoatiara"))
_LINEUP = ("portos.navios", "portos.tonelagem", "portos.espera_media",
           "portos_agencia.navios", "portos_agencia.tonelagem", "portos_agencia.espera_media")


# posição aproximada dos portos (lat, lon; referência geográfica pública) para o mapa de círculos
_COORD_PORTO = {"santos": (-23.96, -46.33), "paranagua": (-25.50, -48.52), "sao_francisco_do_sul": (-26.24, -48.64),
                "santarem": (-2.42, -54.71), "itaqui": (-2.57, -44.37), "vila_do_conde": (-1.55, -48.75),
                "itacoatiara": (-3.14, -58.44), "tubarao": (-20.29, -40.24)}
# painéis do mapa: (lon oeste, lon leste, lat norte, lat sul) e lado do rótulo de cada porto
_PAINEIS_PORTOS = (("Norte e Nordeste", (-62.5, -41.0, 1.0, -6.0), 60,
                    {"itacoatiara": "b", "santarem": "a", "vila_do_conde": "a", "itaqui": "b"}),
                   ("Sul e Sudeste", (-51.5, -39.0, -19.0, -28.5), 40,
                    {"santos": "d", "paranagua": "a", "sao_francisco_do_sul": "d"}))
# portos vizinhos no mapa (Paranaguá x São Francisco do Sul, ~80 km): o círculo sai do ponto real em direção
# oposta, com linha guia até a posição verdadeira (deslocamento em unidades de texto do painel)
_DESLOCA_PORTO = {"paranagua": (-10, -12), "sao_francisco_do_sul": (12, 14)}


def _mapa_portos(vol: dict[str, Decimal], nomes: dict[str, str], parcial: frozenset = frozenset(),
                 sem_ton: frozenset = frozenset()) -> str:
    """Dois painéis (N/NE e S/SE) com círculo de área proporcional às toneladas na fila de cada porto.
    Porto sem line-up nesta coleta: ponto vazio (ausência não vira círculo pequeno). Zero publicado = "0 mil t"
    com o raio mínimo. O mapa é só line-up publicado (fila de navios): programação ANEC fica na tabela.
    `parcial`: há navio na fila sem tonelagem publicada, a soma cobre só parte da fila (rótulo "parcial").
    `sem_ton`: há navio na fila e nenhuma tonelagem publicada (rótulo "t não informada", nunca 0)."""
    if all(v is None for v in vol.values()):
        return ""
    vmax = float(max(v for v in vol.values() if v is not None)) or 1.0
    t = _SVG_TXT
    figs = []
    for titulo, caixa, largura, lados in _PAINEIS_PORTOS:
        x0, y0 = mapa_br.projetar(caixa[2], caixa[0])
        x1, y1 = mapa_br.projetar(caixa[3], caixa[1])
        w, h = x1 - x0, y1 - y0
        k = 6 * largura / w  # texto constante (~8,5 pt) em qualquer painel, proporcional à largura dele
        p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='{x0:.1f} {y0:.1f} {w:.1f} {h:.1f}' width='100%' "
             f"role='img' aria-label='{titulo}: portos e toneladas na fila'>"
             f"<rect x='{x0:.1f}' y='{y0:.1f}' width='{w:.1f}' height='{h:.1f}' fill='#EAF1F3'/>"]
        p += [f"<path d='{d}' fill='#F1EFE7' stroke='#c9d3cb' stroke-width='{1 / k:.2f}'/>"
              for d in mapa_br.CONTORNO.values()]
        for porto, lado in lados.items():
            x, y = mapa_br.projetar(*_COORD_PORTO[porto])
            guia = ""
            if porto in _DESLOCA_PORTO:
                ddx, ddy = _DESLOCA_PORTO[porto]
                guia = (f"<line x1='{x:.2f}' y1='{y:.2f}' x2='{x + ddx / k:.2f}' y2='{y + ddy / k:.2f}' "
                        f"stroke='#586B60' stroke-width='{0.8 / k:.2f}'/><circle cx='{x:.2f}' cy='{y:.2f}' "
                        f"r='{1.6 / k:.2f}' fill='#586B60'/>")
                x, y = x + ddx / k, y + ddy / k
            v = vol.get(porto)
            tem = v is not None
            r = (3 + 10 * math.sqrt(float(v) / vmax)) / k if tem else 3.5 / k
            marca = guia + (f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{r:.2f}' fill='#286143' fill-opacity='0.85' "
                            f"stroke='#fff' stroke-width='{1.2 / k:.2f}'/>" if tem else
                            f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{r:.2f}' fill='#fff' stroke='#586B60' "
                            f"stroke-width='{1.2 / k:.2f}'/>")
            # rótulo em duas linhas: nome e toneladas na fila (ou "sem dado")
            dx, dy, anc = {"d": (r * k + 5, -1, "start"), "e": (-r * k - 5, -1, "end"),
                           "a": (0, -r * k - 15, "middle"), "b": (0, r * k + 11, "middle")}[lado]
            seg = ((("&lt;1" if 0 < Decimal(v) < 500 else _num_br(Decimal(v) / 1000, 0)) + " mil t" + (" (parcial)" if porto in parcial else "")) if tem
                   else "t não informada" if porto in sem_ton else "sem dado")
            tx = x + dx / k
            p.append(f"{marca}<text x='{tx:.2f}' y='{y + dy / k:.2f}' text-anchor='{anc}' {t} "
                     f"font-size='{9.5 / k:.2f}' fill='#20332A'><tspan font-weight='700'>"
                     f"{html.escape(nomes.get(porto, porto))}</tspan><tspan x='{tx:.2f}' dy='{10.5 / k:.2f}' "
                     f"fill='#586B60'>{seg}</tspan></text>")
        p.append("</svg>")
        figs.append(f"<div class='mp' style='width:{largura}%'><figure class='mapa'>{''.join(p)}<figcaption>"
                    f"<span>{titulo}</span></figcaption></figure></div>")
    return ("<div class='mapas lup'>" + "".join(figs) + "</div><p class='lgb'>Círculo proporcional às toneladas na "
            "fila (mil t) · círculo vazio = porto sem dado nesta coleta</p>")


def _fila_portos(lista: list[dict]) -> dict:
    """Última fotografia por porto, sem reaproveitar produtos de coletas anteriores."""
    fila = [i for i in lista if i["item"] in _LINEUP and i.get("entidade") and i.get("data_referencia")]
    out: dict = {}
    for i in fila:
        porto = str(i["entidade"]).split("|")[0]
        out.setdefault(porto, {"itens": []})["itens"].append(i)
    for info in out.values():
        ref = max(i["data_referencia"] for i in info["itens"])
        linhas: dict = {}
        for i in info["itens"]:
            _, fluxo, prod = (str(i["entidade"]).split("|") + ["", ""])[:3]
            campo = {"navios": "navios", "tonelagem": "t", "espera_media": "esp"}[i["item"].split(".")[-1]]
            if i["data_referencia"] == ref:
                ln = linhas.setdefault((fluxo, prod), {})
                ln[campo] = i["valor"]
                if campo == "esp":
                    ln["chegados"] = (i.get("detalhe") or {}).get("navios_chegados")
        info.update(ref=ref, linhas=linhas)
        del info["itens"]
    return out


# colunas de produto (fluxo, produto, rótulo curto, rótulo longo)
_PORTOS_PROD = (("exportacao", "soja", "Soja", "Soja"), ("exportacao", "milho", "Milho", "Milho"),
                ("exportacao", "farelo_soja", "Farelo", "Farelo de soja"), ("exportacao", "acucar", "Açúcar", "Açúcar"),
                ("exportacao", "ddgs", "DDG", "DDG (farelo de milho)"),
                ("importacao", "fertilizantes", "Fertilizantes", "Fertilizantes (importação)"),
                ("importacao", "diesel", "Diesel", "Diesel (importação)"))
_GRAOS = _PORTOS_PROD[:3]
_MES_SERIES = ("portos.tonelagem_mes", "portos_agencia.tonelagem_mes")
# URF de despacho do Comex Stat que corresponde a cada porto acompanhado (mesmo mês do ano anterior)
_URF_PORTO = {"santos": "0817800", "paranagua": "0917800", "sao_francisco_do_sul": "0927700", "santarem": "0210200",
              "itaqui": "0317903", "vila_do_conde": "0217800", "itacoatiara": "0227600"}


def _meses_portos(lista: list[dict], fila: dict) -> dict:
    """{porto: {(fluxo, prod): {"AAAA-MM" | "sem_data": (t, navios)}}} da última coleta de cada porto."""
    out: dict = {}
    validos = []
    for i in lista:
        if i["item"] not in _MES_SERIES or not i.get("entidade"):
            continue
        partes = str(i["entidade"]).split("|")
        if len(partes) != 4 or partes[0] not in fila or i["data_referencia"] != fila[partes[0]]["ref"]:
            continue
        validos.append((partes, i))
    # duas coletas no mesmo dia: só a última conta (um mês que sumiu nela não pode sobrar da anterior)
    ultima: dict = {}
    for partes, i in validos:
        dc = (i.get("detalhe") or {}).get("data_coleta") or ""
        ultima[partes[0]] = max(ultima.get(partes[0], ""), dc)
    for partes, i in validos:
        det = i.get("detalhe") or {}
        if (det.get("data_coleta") or "") != ultima[partes[0]]:
            continue
        out.setdefault(partes[0], {}).setdefault((partes[1], partes[2]), {})[partes[3]] = (
            i["valor"], det.get("navios_mes"))
    return out


def _tabela_portos(lista: list[dict], e) -> str:
    """Mapa e corredores, programação e realizado por porto, histórico da ANEC."""
    fila = _fila_portos(lista)
    meses = _meses_portos(lista, fila)
    ordem = list(_PORTOS) + [("__total__", "Paranaguá + Santos")] + list(_PORTOS_OUTROS)
    nomes = dict(ordem)
    ref = max((info["ref"] for info in fila.values()), default=None)
    anec = _bloco_anec(lista, e)
    if ref is None:
        return ("<div class='faixa'>Programação de embarque nos portos<span class='fx-d'>sem line-up nesta coleta"
                "</span></div><p class='sd'>Nenhum porto acompanhado publicou line-up válido nesta coleta.</p>"
                + "".join(anec))
    m0 = date(ref.year, ref.month, 1)
    m1 = date(m0.year + (m0.month == 12), m0.month % 12 + 1, 1)
    cols_mes = [(f"{m0:%Y-%m}", _mc(m0)), (f"{m1:%Y-%m}", _mc(m1)), ("depois", f"{_mc(date(m1.year + (m1.month == 12), m1.month % 12 + 1, 1))} em diante")]

    def por_mes(porto, chave_prod) -> dict | None:
        """{coluna: t} do porto/produto; None = porto sem coleta. Sem série mensal: total da fila em "sem_data"."""
        info = fila.get(porto)
        if not info:
            return None
        ln = info["linhas"].get(chave_prod) or {}
        if not ln and chave_prod[0] == "importacao":
            return {k: None for k in (*dict(cols_mes), "sem_data", "total")}
        tot = _d(ln["t"]) if ln.get("t") is not None else (Decimal(0) if not _d(ln.get("navios") or 0) else None)
        out = {c: Decimal(0) for c, _ in cols_mes}
        out["sem_data"] = Decimal(0)
        mp = (meses.get(porto) or {}).get(chave_prod)
        if not mp:  # coleta sem divisão por mês: tudo em "sem data"; mês desconhecido = "—" (nunca 0)
            for c, _ in cols_mes:
                out[c] = Decimal(0) if tot == 0 else None
            out["sem_data"] = tot
            out["total"] = tot
            return out
        recebidas, n_mes = set(), 0
        sabe_navios = all(n is not None for _t, n in mp.values())  # sem navios_mes: não dá para saber o que falta
        for mes, (t, n) in mp.items():
            col = mes if mes in (cols_mes[0][0], cols_mes[1][0]) else "sem_data" if mes == "sem_data" else (
                "depois" if mes > cols_mes[1][0] else cols_mes[0][0])  # mês já passado = carrega agora
            out[col] = None if t is None or out[col] is None else out[col] + _d(t)
            recebidas.add(col)
            n_mes += int(n or 0)
        # navio cujo mês só tem navios sem peso não chega ao relatório (valor vazio): o mês dele é "—", nunca 0
        if sabe_navios and _d(ln.get("navios") or 0) > n_mes:
            for c in [c for c, _ in cols_mes] + ["sem_data"]:
                if c not in recebidas:
                    out[c] = None
        out["total"] = tot
        return out

    def soma_portos(portos, chave_prod):
        partes = [por_mes(p, chave_prod) for p in portos]
        partes = [x for x in partes if x is not None]
        if not partes:
            return None
        return {k: (None if any(x.get(k) is None for x in partes) else sum(x[k] for x in partes))
                for k in partes[0]}

    coletados = [p for p, _ in ordem if p != "__total__" and p in fila]

    def mil(v, casas=0):  # 0 = nenhum navio; abaixo de 1 mil t aparece "<1"
        if v is None:
            return "—"
        v = _d(v)
        return "&lt;1" if casas == 0 and 0 < v < 500 else _num_br(v / 1000, casas)

    mes_ant = m0.replace(year=m0.year - 1)
    oficiais = {}
    for i in lista:
        if i["item"] not in ("secex.exportacao_porto_t", "porto_santos.movimento_mensal",
                              "porto_paranagua.movimento_mensal"):
            continue
        for dia, v in i.get("historico") or [(i["data_referencia"], i["valor"])]:
            if dia and dia.replace(day=1) == mes_ant and v is not None:
                oficiais[i["item"], i["entidade"]] = _d(v)

    def realizado(p, fluxo, prod):
        if fluxo == "exportacao":
            v = oficiais.get(("secex.exportacao_porto_t", f"{_URF_PORTO[p]}|{prod}"))
            if v is not None:
                return mil(v) + "¹"
        chave = "adubo" if prod == "fertilizantes" else prod
        v = oficiais.get((f"porto_{p}.movimento_mensal", f"{chave}|{fluxo}"))
        return mil(v) + ("²" if p == "santos" else "³") if v is not None else "sem dado"

    frases = []
    for fluxo, prod, curto, _ in _GRAOS[:2]:
        s = soma_portos(coletados, (fluxo, prod))
        if s and s.get(cols_mes[0][0]):
            frases.append(f"{curto}: {mil(s[cols_mes[0][0]])} mil t programadas para {cols_mes[0][1]} e "
                          f"{mil(s[cols_mes[1][0]])} mil t para {cols_mes[1][1]}.")

    # análise por regra
    res_tot = {p: (_d(sum(_d(v["t"]) for v in fila[p]["linhas"].values() if v.get("t") is not None))
                   if p in fila else None) for p, _ in ordem if p != "__total__"}
    # navio na fila sem tonelagem publicada: soma parcial (rótulo "parcial") ou "t não informada" (nunca 0)
    sem_ton = {p for p, info in fila.items() if any(_d(v.get("navios") or 0) > 0 and v.get("t") is None
                                                      for v in info["linhas"].values())}
    parcial = {p for p in sem_ton if res_tot.get(p)}
    vol = {p: (None if p in sem_ton - parcial else v) for p, v in res_tot.items()}
    com = [(v / 1000, nomes[p]) for p, v in res_tot.items() if v and p not in sem_ton]
    if com:
        v, quem = _extremo(com, True, 0)
        frases.append(f"Maior fila: {quem}, {_num_br(v, 0)} mil t.")
    sem = [nomes[p] for p, v in res_tot.items() if v is None]
    if sem:
        frases.append(f"Sem dado nesta coleta: {', '.join(sem)}.")
    partes = [f"<div class='faixa'>Programação de embarque nos portos<span class='fx-d'>line-up de {ref:%d/%m/%Y}"
              f" · {len(coletados)} de {len(ordem) - 1} portos · mil toneladas</span></div>",
              _mapa_portos(vol, nomes, frozenset(parcial), frozenset(sem_ton - parcial)),
              _comentario(" ".join(frases), "Análise de line-up")]

    def linha_porto(p, produtos, cls=""):
        if p == "__total__":
            if not all(x in fila for x, _ in _PORTOS):
                return ""
            dados = {c: soma_portos([x for x, _ in _PORTOS], c[:2]) for c in produtos}
        elif p not in fila:
            return (f"<tr><td class='nm'>{e(nomes[p])}</td><td class='c sd' colspan='{len(produtos) * 3 + 1}'>"
                    "sem dado nesta coleta</td></tr>")
        else:
            dados = {c: por_mes(p, c[:2]) for c in produtos}
        cels = "".join(f"<td class='c{' g0' if j == 0 else ''}'>{mil(dados[c].get(k))}</td>"
                       for c in produtos for j, (k, _) in enumerate(cols_mes))
        esp = None
        if p != "__total__":
            pes = [(_d(v["esp"]), _d(v.get("chegados") or v.get("navios") or 0))
                   for c in produtos if (v := fila[p]["linhas"].get(c[:2])) and v.get("esp") is not None]
            pes = [(a, b) for a, b in pes if b]
            esp = sum(a * b for a, b in pes) / sum(b for _, b in pes) if pes else None
        return f"<tr{cls}><td class='nm'>{e(nomes[p])}</td>{cels}<td class='c g0'>{_cel(esp, 1)}</td></tr>"

    partes.append("<div class='faixa qp'>Programação por porto<span class='fx-d'>mil toneladas por mês previsto "
                  "· inferido ou estimado</span></div>")
    for produtos, titulo in ((_GRAOS, "Soja, milho e farelo de soja por porto · exportação"),
                             (_PORTOS_PROD[-2:], "Fertilizantes e diesel por porto · importação")):
        sub = "".join(f"<td class='c{' g0' if j == 0 else ''}'>{r.split(' ')[0]}{'+' if j == 2 else ''}</td>"
                      for _ in produtos for j, (_, r) in enumerate(cols_mes))
        partes.append(f"<section class='cartao'><h3>{titulo}</h3><table class='tab lup2 lup4'>"
                      "<tr class='c2 n1'><td class='nm'></td>"
                      + "".join(f"<td colspan='3' class='c g0'>{c[2]}</td>" for c in produtos)
                      + "<td class='c g0'>Espera</td></tr><tr class='c2'><td>Porto</td>" + sub
                      + "<td class='c g0'>dias</td></tr>"
                      + "".join(linha_porto(p, produtos, " class='tot'" if p == "__total__" else "") for p, _ in ordem)
                      + "</table></section>")
    partes.append("<p class='fn'>Espera média dos navios na barra. — = mês ou tonelagem sem informação.</p>")

    # Uma célula por porto e produto, com a base oficial identificada embaixo.
    cab = "".join(f"<td class='c'>{c[2]}</td>" for c in _PORTOS_PROD)
    linhas = []
    for p in coletados:
        cels = []
        for fluxo, prod, *_ in _PORTOS_PROD:
            chave = (fluxo, prod)
            valor = por_mes(p, chave)[cols_mes[0][0]] if chave in fila[p]["linhas"] else None
            atual = mil(valor) if valor is not None else "sem dado"
            cels.append(f"<td class='c'>{atual}<br>{realizado(p, fluxo, prod)}</td>")
        data = fila[p]["ref"]
        aviso = f"<span class='ref'>(Atualizado em {data:%d/%m})</span>" if data < ref else ""
        linhas.append(f"<tr><td class='nm'>{e(nomes[p])}{aviso}</td>{''.join(cels)}</tr>")
    partes.append(f"<section class='cartao'><h3>Line-up {_mc(m0)} e realizado {_mc(mes_ant)} por porto (mil t)</h3>"
                  "<table class='tab lup2 lup4'><tr class='c2 n1'><td class='nm'></td>"
                  "<td colspan='5'>Exportação</td><td colspan='2'>Importação</td></tr>"
                  f"<tr class='c2'><td>Porto</td>{cab}</tr>" + "".join(linhas) +
                  "</table><p class='fn'>Acima, programação inferida ou estimada. Abaixo, movimento observado. "
                  "¹ Secex por URF de despacho (pode diferir do terminal). ² APS, Santos. "
                  "³ APPA, conjunto Paranaguá e Antonina. Fertilizantes comparados com adubo.</p></section>")
    partes.append("<p class='fn'>Fila = navios ainda não atracados no line-up publicado pelo porto. Mês previsto: "
                  "data de atracação publicada pelo porto; sem ela, chegada (ou a coleta, se o navio já está na "
                  "barra) + espera média atual do porto. Fertilizantes e diesel são descarga (importação). Vila do "
                  "Conde e Itacoatiara: line-up de agência marítima.</p>")
    partes.extend(anec)
    return "".join(partes)


_CULTURAS = {"soja": "Soja", "milho_1a": "Milho 1ª safra", "milho_2a": "Milho 2ª safra", "milho": "Milho",
             "algodao": "Algodão"}
_OPERACAO = {"semeadura": "Plantio", "colheita": "Colheita"}
_UFS = {"acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
        "distrito_federal": "DF", "espirito_santo": "ES", "goias": "GO", "maranhao": "MA", "mato_grosso": "MT",
        "mato_grosso_do_sul": "MS", "minas_gerais": "MG", "para": "PA", "paraiba": "PB", "parana": "PR",
        "pernambuco": "PE", "piaui": "PI", "rio_de_janeiro": "RJ", "rio_grande_do_norte": "RN",
        "rio_grande_do_sul": "RS", "rondonia": "RO", "roraima": "RR", "santa_catarina": "SC", "sao_paulo": "SP",
        "sergipe": "SE", "tocantins": "TO"}


# Mapa de plantio/colheita: rótulo fora do centróide onde os estados apertam (x, y na caixa de mapa_br)
_ROTULO_UF = {"SC": (300, 338), "PR": (222, 300), "SP": (270, 280), "GO": (243, 214), "PI": (326, 138),
              "MA": (286, 98), "TO": (262, 152), "MG": (300, 238), "RS": (206, 362), "MS": (192, 258),
              "BA": (328, 182), "DF": (290, 208), "RJ": (334, 288), "ES": (356, 254)}
COR_ATUAL, COR_ANTERIOR = "#17402a", "#a06d0c"   # paleta NIVON: verde do cabeçalho e dourado escuro
COR_UF_COM, COR_UF_SEM = "#cfe3c2", "#ebe8df"     # estado acompanhado pela Conab / fora do levantamento


def _safra_anterior(safra: str) -> str:
    """'2026/27' -> '2025/26'; '2026' -> '2025' (trigo); vazio se não reconhecer."""
    m = re.fullmatch(r"(\d{4})(?:/(\d{2}))?", safra or "")
    if not m:
        return ""
    ano = int(m.group(1)) - 1
    return f"{ano}/{(ano + 1) % 100:02d}" if m.group(2) else str(ano)


def _pct_txt(v) -> str:
    return "—" if v is None else f"{_num_br(_d(v), 1)}%"


def mapa_progresso(valores: dict[str, tuple], brasil: tuple | None, rotulos: tuple[str, str, str]) -> str:
    """SVG do Brasil por UF: atual (verde) e mesma semana da safra anterior (dourado). UF sem dado: cinza claro.

    valores = {UF: (atual, ano_anterior)}; brasil = (atual, ano_anterior, média 5 anos) do total Conab;
    rotulos = (safra atual, safra anterior, operação)."""
    W, H = mapa_br.LARGURA, mapa_br.ALTURA
    t = _SVG_TXT
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H:.0f}' width='100%' role='img'>"]
    for uf, d in mapa_br.CONTORNO.items():
        cor = COR_UF_COM if uf in valores else COR_UF_SEM
        p.append(f"<path d='{d}' fill='{cor}' stroke='#ffffff' "
                 f"stroke-width='0.8'/>")
    for uf, (atual, ant) in valores.items():
        x, y = _ROTULO_UF.get(uf, mapa_br.CENTRO.get(uf, (0, 0)))
        cx, cy = mapa_br.CENTRO.get(uf, (x, y))
        if abs(x - cx) > 30:  # rótulo fora do estado (SC, faixa estreita): linha guia até o estado
            p.append(f"<line x1='{x - 17}' y1='{y - 2}' x2='{cx + 6}' y2='{cy}' stroke='#586B60' stroke-width='0.7'/>"
                     f"<circle cx='{cx + 6}' cy='{cy}' r='1.6' fill='#586B60'/>")
        dica = f"{uf}: {_pct_txt(atual)} ({rotulos[0]}) x {_pct_txt(ant)} ({rotulos[1]})"
        # fonte 11,5 no viewBox de 400: ~7,6 pt com o mapa em meia coluna do PDF (mínimo de 7,5 pt)
        p.append(f"<g><title>{html.escape(dica)}</title>"
                 f"<text x='{x}' y='{y - 11}' text-anchor='middle' {t} font-size='11.5' font-weight='700' "
                 f"fill='#17402a'>{uf}</text>"
                 f"<text x='{x}' y='{y + 1}' text-anchor='middle' {t} font-size='11.5' font-weight='700' "
                 f"fill='{COR_ATUAL}'>{_pct_txt(atual)}</text>"
                 f"<text x='{x}' y='{y + 13}' text-anchor='middle' {t} font-size='11.5' font-weight='700' "
                 f"fill='{COR_ANTERIOR}'>{_pct_txt(ant)}</text></g>")
    ly = 300
    br_txt = f"Brasil: {_pct_txt(brasil[0])}" if brasil else "Brasil: —"
    p.append(f"<rect x='8' y='{ly}' width='12' height='12' fill='{COR_ATUAL}'/>"
             f"<text x='25' y='{ly + 10}' {t} font-size='11.5' font-weight='700' fill='#20332A'>"
             f"Safra {html.escape(rotulos[0])}</text>"
             f"<text x='25' y='{ly + 24}' {t} font-size='11.5' fill='#20332A'>{br_txt}</text>"
             f"<rect x='8' y='{ly + 34}' width='12' height='12' fill='{COR_ANTERIOR}'/>"
             f"<text x='25' y='{ly + 44}' {t} font-size='11.5' font-weight='700' fill='#20332A'>"
             f"Safra {html.escape(rotulos[1])}</text>"
             f"<text x='25' y='{ly + 58}' {t} font-size='11.5' fill='#20332A'>"
             f"Brasil: {_pct_txt(brasil[1]) if brasil else '—'}</text>"
             f"<text x='8' y='{ly + 76}' {t} font-size='11.5' fill='#586B60'>"
             f"Média 5 anos: {_pct_txt(brasil[2]) if brasil else '—'}</text>")
    p.append("</svg>")
    return "".join(p)


EVOLUCAO_MIN_SAFRAS = 3   # faixa mín–máx e média só com pelo menos 3 safras anteriores
EVOLUCAO_SAFRAS = 5       # até 5 safras anteriores na faixa (como a média 5 anos da Conab)
COR_FAIXA, COR_MEDIA = "#d6e8cc", "#5d6b62"
_MES_CURTO = "jan fev mar abr mai jun jul ago set out nov dez".split()


def _ano_safra(safra: str) -> int | None:
    m = re.fullmatch(r"(\d{4})(?:/\d{2})?", safra or "")
    return int(m.group(1)) if m else None


def _desloca(d: date, anos: int) -> date:
    try:
        return d.replace(year=d.year + anos)
    except ValueError:  # 29/02
        return d.replace(year=d.year + anos, day=28)


def _interp(pts: list[tuple[date, float]], x: date) -> float | None:
    """% na data x: linear entre semanas; antes da 1ª semana só se ela ainda estiver perto de zero; depois da
    última, o último valor (operação encerrada)."""
    if not pts:
        return None
    if x < pts[0][0]:
        return 0.0 if pts[0][1] <= 5 and (pts[0][0] - x).days <= 21 else None
    if x >= pts[-1][0]:
        return pts[-1][1] if pts[-1][1] >= 99.5 or (x - pts[-1][0]).days <= 7 else None
    for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
        if d0 <= x <= d1:
            if (d1 - d0).days > 21:  # semanas faltando no histórico: não inventa o meio
                return None
            return v0 + (v1 - v0) * (x - d0).days / max((d1 - d0).days, 1)
    return None


def _limpa_safra(pts: list[tuple[date, float]]) -> list[tuple[date, float]]:
    """Curva acumulada de uma safra (só sobe): descarta semana solta fora de ordem (valor bem acima da seguinte,
    ou queda de mais de 5 pontos, como planilha que repete outra safra) e corta duas semanas depois dos 100%."""
    pts = sorted(pts)
    while len(pts) > 1 and pts[0][1] > pts[1][1] + 5:
        pts = pts[1:]
    out: list[tuple[date, float]] = []
    for dt, v in pts:
        if out and v < out[-1][1] - 5:
            continue
        out.append((dt, v))
        if v >= 99.5 and sum(1 for _, x in out if x >= 99.5) >= 3:
            break
    return out


def grafico_evolucao(evolucao: dict[str, list], safra: str, operacao: str, ant_publicado=None,
                     atual_publicado=None, ref: date | None = None) -> str:
    """Linha do % acumulado do total Conab: safra atual, anterior e faixa mín–máx + média das safras anteriores
    (alinhadas pelo calendário da safra atual). Vazio se faltar a safra atual ou histórico suficiente.
    ant_publicado: % da safra anterior na mesma semana publicado pela Conab (o mesmo do mapa); sem ele, interpola.
    atual_publicado/ref: o "Brasil" do mapa (mesmo total Conab) na semana ref — é o ponto final da curva atual,
    para o gráfico e o mapa mostrarem o mesmo número."""
    ano = _ano_safra(safra)
    atual = _limpa_safra([(dt, float(v)) for dt, v in evolucao.get(safra) or []])
    if atual_publicado is not None and ref is not None and atual:
        atual = [(dt, v) for dt, v in atual if dt < ref] + [(ref, float(atual_publicado))]
    if ano is None or len(atual) < 2:
        return ""
    anteriores = []
    for s_ in sorted(evolucao, key=lambda k: _ano_safra(k) or 0, reverse=True):
        a = _ano_safra(s_)
        if a is None:
            continue
        pts = _limpa_safra([(_desloca(dt, ano - a), float(v)) for dt, v in evolucao[s_]])
        if a is None or a >= ano or len(pts) < 4 or min(v for _, v in pts) > 50:
            continue  # poucas semanas ou só o fim da safra: não descreve a curva
        anteriores.append((s_, pts))
        if len(anteriores) == EVOLUCAO_SAFRAS:
            break
    if len(anteriores) < EVOLUCAO_MIN_SAFRAS:
        return ""
    ini = min([atual[0][0]] + [p[0][0] for _, p in anteriores])
    fim = max([atual[-1][0]] + [p[-1][0] for _, p in anteriores])
    fim = min(fim, ini + timedelta(days=210), atual[-1][0] + timedelta(days=120))
    grade = [ini + timedelta(days=7 * k) for k in range((fim - ini).days // 7 + 1)]
    faixa = []
    for x in grade:
        vs = [v for _, p in anteriores if (v := _interp(p, x)) is not None]
        if len(vs) >= EVOLUCAO_MIN_SAFRAS:
            faixa.append((x, min(vs), max(vs), sum(vs) / len(vs)))
    # viewBox de 300 em meia coluna do PDF (~265 pt): fonte 8,6 vira ~7,6 pt (mínimo de 7,5 pt)
    W, H, L, R, T, B = 300, 218, 30, 42, 8, 60
    pw, ph, dias = W - L - R, H - T - B, max((grade[-1] - ini).days, 1)
    X = lambda dt: L + pw * min(max((dt - ini).days, 0), dias) / dias  # noqa: E731
    Y = lambda v: T + ph * (1 - max(0.0, min(v, 100.0)) / 100)  # noqa: E731
    t = _SVG_TXT
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' role='img'>"]
    for v in range(0, 101, 20):
        p.append(f"<line x1='{L}' x2='{L + pw}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='#E3E7E4' stroke-width='0.6'/>"
                 f"<text x='{L - 3}' y='{Y(v) + 3:.1f}' text-anchor='end' {t} font-size='8.6' fill='#586B60'>{v}%</text>")
    passo = max(2, -(-len(grade) // 5))  # no máximo ~5 rótulos de data
    for k, x in enumerate(grade):
        if k % passo == 0:
            p.append(f"<text x='{X(x):.1f}' y='{T + ph + 11}' text-anchor='middle' {t} font-size='8.6' "
                     f"fill='#586B60'>{x.day:02d}/{_MES_CURTO[x.month - 1]}</text>")
    if len(faixa) < 2:  # um ponto só não desenha faixa: legenda também sem ela
        faixa = []
    if faixa:
        topo = " ".join(f"{X(x):.1f},{Y(mx):.1f}" for x, _, mx, _ in faixa)
        base = " ".join(f"{X(x):.1f},{Y(mn):.1f}" for x, mn, _, _ in reversed(faixa))
        p.append(f"<polygon points='{topo} {base}' fill='{COR_FAIXA}'/>")
        media = " ".join(f"{X(x):.1f},{Y(md):.1f}" for x, _, _, md in faixa)
        p.append(f"<polyline points='{media}' fill='none' stroke='{COR_MEDIA}' stroke-width='1.3' "
                 f"stroke-dasharray='4 3'/>")
    s_ant, pts_ant = anteriores[0]
    for pts, cor, w in ((pts_ant, COR_ANTERIOR, 1.5), (atual, COR_ATUAL, 2.2)):
        pts = [(dt, v) for dt, v in pts if ini <= dt <= grade[-1]]
        if pts:
            p.append(f"<polyline points='{' '.join(f'{X(dt):.1f},{Y(v):.1f}' for dt, v in pts)}' fill='none' "
                     f"stroke='{cor}' stroke-width='{w}' stroke-linejoin='round'/>")
    # valores no fim: safra atual na última semana e a anterior na mesma semana. O valor publicado pela Conab
    # (mesma semana do ano anterior) tem prioridade sobre a interpolação, para o gráfico bater com o mapa.
    ult = atual[-1]
    ant_mesma = float(ant_publicado) if ant_publicado is not None else _interp(pts_ant, ult[0])
    rot = [(Y(ult[1]), _pct_txt(ult[1]), COR_ATUAL)]
    if ant_mesma is not None:
        rot.append((Y(ant_mesma), _pct_txt(ant_mesma), COR_ANTERIOR))
    if len(rot) == 2 and abs(rot[0][0] - rot[1][0]) < 10:  # afasta rótulos colados
        meio = (rot[0][0] + rot[1][0]) / 2
        cima, baixo = sorted(rot, key=lambda r: r[0])
        rot = [(meio - 5, cima[1], cima[2]), (meio + 5, baixo[1], baixo[2])]
    xr = X(ult[0])
    p.append(f"<line x1='{xr:.1f}' x2='{xr:.1f}' y1='{T}' y2='{T + ph}' stroke='#B8C2BB' stroke-width='0.6' "
             f"stroke-dasharray='2 2'/>")
    # ponto no fim de cada curva, na altura do valor; o rótulo fica ao lado (só se afasta se colar no outro)
    pontos = [(Y(ult[1]), COR_ATUAL)] + ([(Y(ant_mesma), COR_ANTERIOR)] if ant_mesma is not None else [])
    for yp, cor in pontos:
        p.append(f"<circle cx='{xr:.1f}' cy='{yp:.1f}' r='2.4' fill='{cor}' stroke='#fff' stroke-width='0.8'/>")
    for y, txt, cor in rot:
        p.append(f"<text x='{L + pw + 3}' y='{y + 3:.1f}' {t} font-size='8.6' font-weight='700' fill='{cor}'>"
                 f"{html.escape(txt)}</text>")
    n = len(anteriores)
    ly = T + ph + 27
    leg = ([(f"<rect x='0' y='-7' width='13' height='8' fill='{COR_FAIXA}'/>", f"Mín–máx ({n} safras)"),
            (f"<line x1='0' x2='13' y1='-3' y2='-3' stroke='{COR_MEDIA}' stroke-width='1.3' "
             f"stroke-dasharray='4 3'/>", f"Média ({n} safras)")] if faixa else []) + [
           (f"<line x1='0' x2='13' y1='-3' y2='-3' stroke='{COR_ANTERIOR}' stroke-width='1.6'/>", f"Safra {s_ant}"),
           (f"<line x1='0' x2='13' y1='-3' y2='-3' stroke='{COR_ATUAL}' stroke-width='2.2'/>", f"Safra {safra}")]
    for k, (marca, txt) in enumerate(leg):
        gx, gy = 4 + (k % 2) * 140, ly + (k // 2) * 13
        p.append(f"<g transform='translate({gx},{gy})'>{marca}<text x='17' y='0' {t} font-size='8.6' "
                 f"fill='#20332A'>{html.escape(txt)}</text></g>")
    p.append("</svg>")
    return "".join(p)


def _pp_txt(v) -> str:
    """Diferença em pontos percentuais com sinal: +3,2 p.p. / −1,0 p.p. / 0,0 p.p."""
    v = round(float(v), 1)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{_num_br(_d(abs(v)), 1)} p.p."


def _comentario_conab(nome_op: str, valores: dict[str, tuple], brasil: tuple | None, rotulo_ant: str) -> str:
    """Comentário por regra fixa (sem IA, sem causa): Brasil contra a safra anterior na mesma semana e contra a
    média de 5 anos publicada pela Conab; maior avanço e maior atraso entre os estados."""
    frases = []
    if brasil and brasil[0] is not None:
        f = f"{nome_op} no Brasil em {_pct_txt(brasil[0])} da área"
        if brasil[1] is not None:
            f += f", {_pp_txt(float(brasil[0]) - float(brasil[1]))} contra a safra {rotulo_ant} na mesma semana"
        if brasil[2] is not None:
            f += f" e {_pp_txt(float(brasil[0]) - float(brasil[2]))} contra a média de 5 anos"
        frases.append(f + ".")
    difs = sorted((float(a) - float(b), uf) for uf, (a, b) in valores.items() if a is not None and b is not None)
    hi, lo = _extremo(difs, True, 1), _extremo(difs, False, 1)
    if hi and round(hi[0], 1) > 0:
        frases.append(f"Maior avanço sobre a safra anterior: {hi[1]} ({_pp_txt(hi[0])}).")
    if lo and round(lo[0], 1) < 0:
        frases.append(f"Maior atraso: {lo[1]} ({_pp_txt(lo[0])}).")
    return " ".join(frases)


_MESES_CURTOS = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
# eixo do gráfico de previsão por cultura: (mês, deslocamento de ano) do início e do fim, a partir de 1º/jul da safra
_EIXO_PREVISAO = {"soja": ((9, 0), (5, 1)), "milho_1a": ((8, 0), (7, 1)), "algodao": ((11, 0), (10, 1))}
_ESTADIOS = (("emergencia", "Emergência"), ("desenvolvimento_vegetativo", "Desenvolvimento vegetativo"),
             ("floracao", "Floração"), ("enchimento_de_graos", "Enchimento de grãos"),
             ("formacao_de_macas", "Formação de maçãs"), ("maturacao", "Maturação"), ("colheita", "Colheita"))
_COR_ESTADIO = {"emergencia": "#36845A", "desenvolvimento_vegetativo": "#A9D1B4", "floracao": "#E9C46A",
                "enchimento_de_graos": "#C8961E", "formacao_de_macas": "#C8961E", "maturacao": "#7A5A10",
                "colheita": "#4A3A0C"}


def grafico_previsao(r: dict, cultura: str, hoje: date) -> str:
    """Plantio observado, plantio previsto (pontilhado), colheita prevista (tracejada), colhido e colheita da
    safra anterior deslocada um ano (cinza), em % da área."""
    a = int(r["safra"][:4])
    (m0, a0), (m1, a1) = _EIXO_PREVISAO.get(cultura, ((8, 0), (7, 1)))
    x0, x1 = date(a + a0, m0, 1), date(a + a1, m1, 28)
    tem_colhido = bool(r["colhido"] and r["colhido"][-1][1] > 0)
    W, H, L, R_, T, B = 300, (108 if tem_colhido else 100), 30, 12, 13, (38 if tem_colhido else 30)
    pw, ph = W - L - R_, H - T - B
    X = lambda d: L + pw * (d - x0).days / (x1 - x0).days
    Y = lambda v: T + ph * (1 - v / 100)
    t = _SVG_TXT
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%'>"]
    for v in (0, 25, 50, 75, 100):
        p.append(f"<line x1='{L}' x2='{L + pw}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='#E3E7E4' stroke-width='0.6'/>"
                 f"<text x='{L - 3}' y='{Y(v) + 3:.1f}' text-anchor='end' {t} font-size='8.6' fill='#586B60'>{v}%</text>")
    n = (x1.year - x0.year) * 12 + x1.month - x0.month
    for m in range(0, n + 1, 2 if n <= 10 else 3):
        d = date(x0.year + (x0.month + m - 1) // 12, (x0.month + m - 1) % 12 + 1, 1)
        p.append(f"<text x='{X(d):.1f}' y='{T + ph + 11}' text-anchor='middle' {t} font-size='8.6' "
                 f"fill='#586B60'>{_MESES_CURTOS[d.month - 1]}</text>")
    if x0 <= hoje <= x1:
        p.append(f"<line x1='{X(hoje):.1f}' x2='{X(hoje):.1f}' y1='{T}' y2='{T + ph}' stroke='#9AA8A0' "
                 f"stroke-width='0.8' stroke-dasharray='2 2'/><text x='{X(hoje):.1f}' y='{T - 4}' {t} "
                 f"text-anchor='middle' font-size='8.6' fill='#586B60'>{_dm(hoje)}</text>")

    leg = []

    def linha(pts, nome, cor, pos, tr=""):
        pts = [(d, v) for d, v in pts if x0 <= d <= x1]
        if len(pts) > 1:
            p.append(f"<polyline points='{' '.join(f'{X(d):.1f},{Y(v):.1f}' for d, v in pts)}' fill='none' "
                     f"stroke='{cor}' stroke-width='2' {tr}/>")
            leg.append((nome, cor, tr, pos))

    linha([(_desloca(d, 1), v) for d, v in r["colheita_anterior"]],
          f"Colheita {_safra_anterior(r['safra'])}", "#B9C4BE", (60, 9) if tem_colhido else (212, 0))
    linha(r["plantio"], "Plantio", "#1F6B45", (2, 0))
    if r["plantio_previsto"] and r["plantio"]:
        linha([r["plantio"][-1]] + r["plantio_previsto"], "Plantio previsto", "#1F6B45", (50, 0),
              "stroke-dasharray='1.5 2.5' stroke-linecap='round'")
    linha(r["colheita_prevista"], "Colheita prevista", "#C8961E", (130, 0), "stroke-dasharray='5 3'")
    if tem_colhido:
        linha(r["colhido"], "Colhido", "#7A5A10", (2, 9))
    for nm, c, tr, (gx, gy) in leg:
        p.append(f"<g transform='translate({gx},{T + ph + 21 + gy})'><line x1='0' x2='12' y1='-3' y2='-3' stroke='{c}' "
                 f"stroke-width='2' {tr}/><text x='15' y='0' {t} font-size='8.6' fill='#20332A'>{nm}</text></g>")
    return "".join(p) + "</svg>"


def _dm(d) -> str:
    return f"{d:%d/%m}" if d else "—"


def _barra_fenologia(fen: dict[str, float]) -> str:
    seg = "".join(f"<i style='width:{fen[k]:.2f}%;background:{_COR_ESTADIO[k]}'></i>"
                  for k, _ in _ESTADIOS if fen.get(k))
    txt = " · ".join(f"<span><i class='chip' style='background:{_COR_ESTADIO[k]}'></i>{n} {_num_br(fen[k], 1)}%</span>"
                     for k, n in _ESTADIOS if fen.get(k))
    return f"<div class='fenb'>{seg}</div><div class='fent'>{txt}</div>"


def _bloco_previsao(cultura: str, prev: list[tuple[str, dict]], fen: list[dict], e) -> str:
    """Previsão de colheita da cultura (gráficos das 2 primeiras UFs, tabela de marcos, comentário por regra)
    e a fase das lavouras (fenologia Conab, média nacional) logo abaixo."""
    if not prev:
        return ""
    nome_c = _CULTURAS.get(cultura, cultura.title())
    r0 = prev[0][1]
    hoje = max(d for _, r in prev for d, _ in r["plantio"])
    figs = "".join(f"<div class='mp'><figure class='mapa'><figcaption><b>{e(nome)}</b><span>% da área · plantio e "
                   f"previsão de colheita</span></figcaption>{grafico_previsao(r, cultura, r['plantio'][-1][0])}</figure></div>"
                   for nome, r in prev[:2])
    ant = _safra_anterior(r0["safra"])
    linhas = []
    for nome, r in prev:
        err = r["erro_dias"].get(50)
        linhas.append(f"<tr><td>{e(nome)}</td><td class='c'>{_num_br(r['plantado'], 1)}%</td>"
                      + "".join(f"<td class='c pr'>{_dm(r['marcos'][p])}</td>" for p in (10, 50, 90))
                      + f"<td class='c'>{_dm(r['anterior_50'])}</td>"
                      f"<td class='c'>{'± ' + str(round(err)) + ' dias' if err is not None else '—'}</td></tr>")
    tab = ("<table class='tab cnb prv'><tr class='c2'><td>Local</td><td class='c'>Plantado</td>"
           "<td class='c'>Colheita 10%</td><td class='c'>Colheita 50%</td><td class='c'>Colheita 90%</td>"
           f"<td class='c'>50% em {e(ant)}</td><td class='c'>Erro médio no marco de 50%</td></tr>" + "".join(linhas)
           + "</table>")
    frases = []
    n0, r0 = prev[0]
    lugar = "No Brasil" if n0.startswith("Brasil") else f"Em {n0}"
    plantio = ("concluído" if r0["plantado"] >= 99 else f"em {_num_br(r0['plantado'], 1)}% da área")
    if r0["marcos"][50]:
        e50 = r0["erro_dias"].get(50)
        detalhes = [f"± {round(e50)} dias"] if e50 is not None else []
        if r0["anterior_50"]:
            detalhes.append(f"em {ant} foi {_dm(r0['anterior_50'])}")
        frases.append(f"{lugar}, o plantio de {nome_c.lower()} está {plantio}. Com ciclo médio de "
                      f"{r0['ciclo_50']} dias, a colheita deve chegar a 50% por volta de {_dm(r0['marcos'][50])}"
                      + (" (" + "; ".join(detalhes) + ")" if detalhes else "") + ".")
    if len(prev) > 1 and prev[1][1]["marcos"][50]:
        n1, r1 = prev[1]
        e1 = r1["erro_dias"].get(50)
        frases.append(f"{'No Brasil' if n1.startswith('Brasil') else 'Em ' + n1}, 50% por volta de "
                      f"{_dm(r1['marcos'][50])}" + (f" (± {round(e1)} dias)." if e1 is not None else "."))
    if r0["plantado"] < 50:
        frases.append("No início do plantio, a previsão segue o calendário médio das últimas safras.")
    # só a semana mais recente da cultura, até 10 dias da semana do plantio e somando ~100% (um estádio da
    # safra passada que sumiu da planilha nunca se mistura com a semana atual)
    fen = [i for i in fen if str(i.get("entidade") or "").startswith(cultura + "|") and i.get("valor") is not None
           and i.get("data_referencia")]
    ult = max((i["data_referencia"] for i in fen), default=None)
    fen = [i for i in fen if i["data_referencia"] == ult and abs((ult - hoje).days) <= 10]
    fen_c = {str(i["entidade"]).split("|")[1]: float(i["valor"]) for i in fen}
    if fen_c and not 99 <= sum(fen_c.values()) <= 101:
        fen, fen_c = [], {}
    if "enchimento_de_graos" in fen_c and "maturacao" in fen_c:
        avancada = fen_c["enchimento_de_graos"] + fen_c["maturacao"]
        frases.append(f"No Brasil, a área semeada tem {_num_br(avancada, 1)}% já em enchimento de grãos ou maturação.")
    else:
        for chave, fase in _ESTADIOS:
            if chave in ("enchimento_de_graos", "formacao_de_macas", "maturacao") and fen_c.get(chave):
                frases.append(f"No Brasil, {_num_br(fen_c[chave], 1)}% da área semeada já está em {fase.lower()}.")
                break
    bloco_fen = ""
    if fen_c:
        i0 = next(i for i in fen if str(i.get("entidade") or "").startswith(cultura + "|"))
        ini = _d_iso((i0.get("detalhe") or {}).get("semana_inicio"))
        ref = i0.get("data_referencia")
        semana = (f"semana de {ini:%d/%m} a {ref:%d/%m/%Y}" if ini and ref else
                  f"semana até {ref:%d/%m/%Y}" if ref else "")
        bloco_fen = (f"<div class='fen'><b>Fase das lavouras — Brasil</b> <span>(Conab, {e(semana)}, % da área "
                     f"semeada)</span>{_barra_fenologia(fen_c)}</div>")
    return (f"<div class='cult prev'><div class='faixa'>{e(nome_c)} — previsão de colheita<span class='fx-d'>"
            f"PROJEÇÃO NIVON</span></div><div class='mapas'>{figs}</div>{tab}{_comentario(' '.join(frases))}"
            f"{bloco_fen}</div>")


def _d_iso(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


NOTA_PREVISAO = ("Previsão de colheita: projeção (projetado, não é dado da Conab) baseada no progresso semanal "
                 "da Conab desde 2021/22. O NIVON usa o calendário médio no início e ajusta o ciclo médio pela "
                 "data de plantio. Erro médio absoluto em dias nas safras com pelo menos três anteriores para "
                 "treino. Não considera o clima.")


def _tabela_conab(lista: list[dict], e) -> str:
    """Plantio e Colheita — Brasil (Conab, semanal; layout do pacote de 16/12): por cultura, faixa com o nome,
    mapa por UF (safra atual x anterior) ao lado da evolução nacional e comentário por regra. A tabela de
    comparação nacional no fim saiu em 18/12 (pedido do dono: repetia o que o mapa e o comentário já mostram)."""
    grupos: dict[tuple, list[dict]] = {}
    for i in lista:
        partes_ent = str(i.get("entidade") or "").split("|")
        if len(partes_ent) == 3:
            grupos.setdefault((partes_ent[0], partes_ent[1]), []).append(i)
    blocos, omitidos, previsoes = [], [], {}
    ordem = ("soja", "milho_1a", "milho", "milho_2a", "algodao")
    ops_por_cultura: dict[str, int] = {}
    for cultura, _ in grupos:
        ops_por_cultura[cultura] = ops_por_cultura.get(cultura, 0) + 1
    for (cultura, op), itens in sorted(grupos.items(), key=lambda g: (ordem.index(g[0][0]) if g[0][0] in ordem
                                                                         else len(ordem), g[0])):
        nome_c, nome_op = _CULTURAS.get(cultura, cultura.title()), _OPERACAO.get(op, op)
        nome = f"{nome_c} — {nome_op}"
        ufs = [i for i in itens if not i["entidade"].endswith("|amostra_nacional") and i["valor"] is not None]
        br = next((i for i in itens if i["entidade"].endswith("|amostra_nacional")), None)
        m = re.search(r"\d+", str(((br or {}).get("detalhe") or {}).get("abrangencia") or ""))
        if not ufs or (m and len(ufs) < int(m.group())):
            omitidos.append(nome)  # falta estado: não publica parcial
            continue
        valores = {}
        for i in ufs:
            uf = _UFS.get(i["entidade"].split("|")[2])
            if uf:
                valores[uf] = (i["valor"], _d((i.get("detalhe") or {}).get("mesma_semana_ano_anterior")))
        det_br = (br or {}).get("detalhe") or {}
        brasil = ((br["valor"], _d(det_br.get("mesma_semana_ano_anterior")), _d(det_br.get("media_5_anos")))
                  if br and br["valor"] is not None else None)
        safra = str(next((((i.get("detalhe") or {}).get("safra")) for i in itens
                          if (i.get("detalhe") or {}).get("safra")), "") or "")
        rotulos = (safra or "atual", _safra_anterior(safra) or "anterior", nome_op)
        ref = max((i["data_referencia"] for i in itens if i["data_referencia"]), default=None)
        titulo = f"{nome_op} comparativo — {nome_c}"
        quando = " · ".join(x for x in (f"Safra {safra} x {rotulos[1]}" if safra else "",
                                         f"semana até {ref:%d/%m/%Y}" if ref else "", "% da área") if x)
        fig = (f"<figure class='mapa'><figcaption><b>{e(titulo)}</b><span>{e(quando)}</span>"
               f"</figcaption>{mapa_progresso(valores, brasil, rotulos)}</figure>")
        graf = grafico_evolucao((br or {}).get("evolucao") or {}, safra, nome_op,
                                brasil[1] if brasil else None, brasil[0] if brasil else None,
                                br.get("data_referencia")) if br else ""
        if graf:
            graf = (f"<figure class='mapa'><figcaption><b>{e(nome_op + ' — evolução — ' + nome_c)}</b>"
                    f"<span>{e(nome_op + (' acumulada' if nome_op.endswith('a') else ' acumulado'))}"
                    " no Brasil, % da área (total Conab), semana a semana</span>"
                    f"</figcaption>{graf}</figure>")
        rot_faixa = nome_c if ops_por_cultura.get(cultura) == 1 and op == "semeadura" else nome
        blocos.append((cultura, rot_faixa, fig, graf, _comentario_conab(nome_op, valores, brasil, rotulos[1])))
        if br and br.get("previsao") and op == "semeadura":
            previsoes[cultura] = br["previsao"]
    fen = [i for i in lista if i.get("item") == "conab.fenologia"]
    por_cultura: dict[str, list[str]] = {}
    for cultura, rot_faixa, fig, graf, com in blocos:  # faixa, mapa | evolução + comentário
        por_cultura.setdefault(cultura, []).append(
            f"<div class='cult'><div class='faixa'>{e(rot_faixa)}</div>"
            f"<div class='mapas'><div class='mp'>{fig}</div><div class='mp'>{graf}{_comentario(com)}</div>"
            "</div></div>")
    fn = "Estados em cinza claro não são acompanhados pela Conab para o produto."
    out = []
    # com previsão: uma página por produto (mapa, evolução, previsão e fase das lavouras juntos; pedido de 18/12)
    for n, (cultura, partes) in enumerate(por_cultura.items()):
        prev = _bloco_previsao(cultura, previsoes.get(cultura) or [], fen, e)
        ultimo = n == len(por_cultura) - 1
        nota = ""
        if ultimo:
            if previsoes:
                nota = f"<p class='fn'>{e(NOTA_PREVISAO)}</p>"
            nota += f"<p class='fn'>{e(fn)}</p>"
        classe = "produto" + (" quebra" if previsoes and n else "")
        out.append(f"<div class='{classe}'>" + "".join(partes) + prev + nota + "</div>")
    if omitidos:
        out.append("<p class='nota'>Sem mapa por falta de algum estado no levantamento Conab: "
                   + e(", ".join(omitidos)) + ".</p>")
    if not blocos:
        out.append("<p class='leg'>Sem progresso de safra Conab para soja, milho ou algodão: sem dado.</p>"
                   f"<p class='fn'>{e(fn)}</p>")
    return "".join(out)


_TERMINAIS = (("rondonopolis", "Rondonópolis (MT)"), ("alto_araguaia", "Alto Araguaia (MT)"),
              ("itiquira", "Itiquira (MT)"), ("dom_aquino", "Dom Aquino (MT)"), ("uberaba", "Uberaba (MG)"),
              ("araguari", "Araguari (MG)"), ("rio_verde", "Rio Verde (GO)"), ("sao_simao", "São Simão (GO)"),
              ("porto_nacional", "Porto Nacional (TO)"), ("palmeirante", "Palmeirante (TO)"),
              ("porto_franco", "Porto Franco (MA)"))
_PRODUTO = {"soja": "soja", "milho": "milho", "farelo_soja": "farelo", "acucar": "açúcar"}


def _tabela_ferrovia(lista: list[dict], e) -> str:
    por = {i["entidade"]: i for i in lista}
    ref = max((i["data_referencia"] for i in lista if i["data_referencia"]), default=None)
    linhas = []
    for ent, nome in _TERMINAIS:
        i = por.get(ent)
        if not i or i["valor"] is None:
            # sem linha ou valor ausente é falta de dado, não movimento zero (zero publicado cai no else)
            linhas.append(f"<tr><td>{e(nome)}</td><td class='v sd'>sem dado</td><td class='p'></td></tr>")
            continue
        comp = (i.get("detalhe") or {}).get("por_produto") or {}
        txt = " · ".join(f"{_PRODUTO.get(k, k)} {_mil_t(v)}" for k, v in comp.items() if Decimal(v))
        aviso = (f" <span class='ref'>({i['data_referencia']:%m/%Y})</span>"
                 if ref and i["data_referencia"] and i["data_referencia"] != ref else "")
        linhas.append(f"<tr><td>{e(nome)}{aviso}<br><span class='comp'>{e(txt)}</span></td>"
                      f"<td class='v'>{_mil_t(i['valor'])}</td><td class='p'>{_seta(i)}</td></tr>")
    # coluna de variação só quando alguma linha tem variação (senão é coluna vazia espremida)
    if not any(_seta(i) for i in lista if i.get("valor") is not None):
        linhas = [re.sub(r"<td class='p'>[^<]*</td></tr>$", "</tr>", x) for x in linhas]
        cab = ["Terminal", "Mil t"]
    else:
        cab = ["Terminal", "Mil t", "vs mês ant."]
    titulo = "Ferrovia: grãos por terminal de origem (mil t)" + (f" — {ref:%m/%Y}" if ref else "")
    return _secao(e(titulo), "🚆", cab, linhas,
                  "ANTT/SIADE: toneladas úteis de soja, milho, farelo e açúcar que saíram de cada terminal no mês, "
                  "para qualquer destino (dado mensal da concessionária).")


def _mi(v, unidade) -> str:
    """WASDE no Especial: mil t e mil ha sem casas (unidade padronizada do relatório); t/ha com duas casas."""
    if v is None:
        return "—"
    v = Decimal(v)
    return _num_br(v, 2 if unidade == "t/ha" else 0)


_CONAB_CULTURAS = (("soja", "Soja"), ("milho", "Milho (total)"), ("milho_1", "Milho 1ª safra"),
                   ("milho_2", "Milho 2ª safra"), ("algodao_pluma", "Algodão (pluma)"))
_WASDE_CULTURAS = (("soja", "Soja"), ("milho", "Milho"), ("trigo", "Trigo"))
_WASDE_LINHAS = (("producao", "Produção"), ("exportacao", "Exportação"), ("importacao", "Importação"),
                 ("esmagamento", "Esmagamento"), ("consumo_domestico", "Consumo"), ("estoque_final", "Estoque final"),
                 ("area_colhida", "Área colhida (mil ha)"), ("produtividade", "Produtividade (t/ha)"))
_WASDE_PAISES = (("eua", "EUA"), ("brasil", "Brasil"), ("argentina", "Argentina"), ("mundo", "Mundo"))


_PORTOS_MENSAL = (("porto_santos.movimento_mensal", "Porto de Santos", "total_geral|total",
                   "Mensário Estatístico da APS (PDF oficial, movimento no mês)."),
                  ("porto_paranagua.movimento_mensal", "Portos do Paraná", "total|total",
                   "Estatística mensal da APPA, Paranaguá e Antonina (resumo por mercadoria)."))
_PORTO_LINHAS = (("soja|exportacao", "Soja (exp.)"), ("milho|exportacao", "Milho (exp.)"),
                 ("farelo_soja|exportacao", "Farelo de soja (exp.)"), ("acucar|exportacao", "Açúcar (exp.)"),
                 ("adubo|importacao", "Adubo (imp.)"))


def _tabela_portos_mensal(lista: list[dict], e=html.escape) -> list[str]:
    """Movimento mensal oficial de cada porto (quadro único do pacote: mês, ano anterior, média, mês anterior e
    acumulado) e barras da variação do acumulado de soja e milho contra o ano anterior, com análise por regra."""
    out, var_acum = [], []
    for serie, titulo, total, fonte in _PORTOS_MENSAL:
        mov = [i for i in lista if i["item"] == serie and i["valor"] is not None]
        if not mov:
            continue
        ref = max(i["data_referencia"] for i in mov)
        por = {i["entidade"]: i for i in mov if i["data_referencia"] == ref}
        itens = [(nome, por[ent]) for ent, nome in (*_PORTO_LINHAS, (total, "Total")) if ent in por]
        mc = _MES_CURTO[ref.month - 1]
        out.append(_quadro_mensal(itens, ref, f"{titulo} — {_mc(ref)} e acumulado jan–{mc} (mil t)", e))
        out.append(f"<p class='fn'>{fonte} Total = toda a carga do porto (não é a soma dos produtos).</p>")
        curto = titulo.replace("Porto de ", "").replace("Portos do ", "")
        for ent, prod in (("soja|exportacao", "soja"), ("milho|exportacao", "milho")):
            v = ((por.get(ent) or {}).get("comparacao") or {}).get("var_acumulado")
            if v is not None:
                var_acum.append((f"{curto} · {prod}", _d(v)))
    if var_acum:
        escala = max(abs(v) for _, v in var_acum) or 1
        linhas = []
        for rot, v in var_acum:
            w = float(abs(v) / escala) * 100
            neg = f"<span class='bn' style='width:{w:.1f}%'></span>" if v < 0 else ""
            pos = f"<span class='bp' style='width:{w:.1f}%'></span>" if v > 0 else ""
            cls = "up" if v > 0 else "dn" if v < 0 else "nt"
            linhas.append(f"<tr><td class='nm'>{e(rot)}</td><td class='ng'>{neg}</td><td class='ps'>{pos}</td>"
                          f"<td class='c {cls}'>{_pct_txt_sinal(v)}</td></tr>")
        out.append("<section class='cartao'><h3>Variação do acumulado contra o ano anterior — soja e milho</h3>"
                   "<table class='ctb'>" + "".join(linhas) + "</table></section>")
        out.append(_comentario(" ".join(f"{rot[0].upper() + rot[1:]}: {_pct_txt_sinal(v)} no acumulado do ano."
                                        for rot, v in var_acum), "Análise logística"))
    return out


def _barras_h(linhas: list[tuple[str, list[tuple[float, str, str]], str]], trilho: bool = False) -> str:
    """Barras horizontais do pacote: (rótulo, [(fração 0–1, cor, valor ao lado)], texto à direita). Com trilho,
    a barra corre sobre um fundo cinza (participação, %)."""
    out = []
    for rot, barras, dir_ in linhas:
        cel = "".join(f"<div class='trk{' tr' if trilho else ''}'><span style='width:{max(0.0, min(f, 1.0)) * 100:.1f}%;"
                      f"background:{cor}'></span></div>" + (f"<div class='bv'>{v}</div>" if v else "")
                      for f, cor, v in barras)
        out.append(f"<tr><td class='nm'>{rot}</td><td class='br'>{cel}</td><td class='c'>{dir_}</td></tr>")
    return "<table class='brh'>" + "".join(out) + "</table>"


def _tabela_especial(lista: list[dict], e) -> str:
    """Especial Mensal (pacote visual de 16/12, até 4 páginas): produção e armazenagem; oferta mundial (WASDE);
    comercialização, indústria e ferrovia; movimentação portuária. Comentários só por regra fixa."""
    paginas = []
    pg1, analise1 = _tabelas_conab_safra(lista, e), []
    part = _participacao_mt(lista)
    if part:
        pg1.append("<section class='cartao'><h3>Participação de MT na produção brasileira (%)</h3>"
                   + _barras_h([(e(n), [(float(v) / 100, "#286143", "")], f"<b>{_num_br(v, 1)}%</b>")
                                for n, v in part], trilho=True) + "</section>")
        analise1.append("Mato Grosso responde por " + ", ".join(f"{_num_br(v, 1)}% da produção estimada de "
                                                                 f"{n.lower()}" for n, v in part) + ".")
    arm, txt = _tabela_armazenagem(lista)
    pg1.extend(arm)
    if txt:
        analise1.append(txt)
    if pg1:
        pg1.append(_comentario(" ".join(analise1), "Análise de produção e armazenagem"))
        paginas.append(("Produção e armazenagem", "Conab e IBGE", pg1))
    wasde = {}
    for i in sorted((i for i in lista if i["item"].startswith("usda.wasde_") and i["entidade"]),
                    key=lambda i: str(i["entidade"])):   # ano-safra mais recente vence (3ª parte da entidade)
        wasde[(i["item"].removeprefix("usda.wasde_"), *str(i["entidade"]).split("|")[:2])] = i

    def safra_usda(itens_):
        """'projeção USDA, safra 2026/27' (ano-safra PSD da entidade; natureza do dado: projeção/estimativa)."""
        anos = {p_[2] for i in itens_ if len(p_ := str(i["entidade"]).split("|")) > 2 and p_[2].isdigit()}
        tipo = "projeção" if any(i.get("natureza") == "PROJETADO" for i in itens_) else "estimativa"
        if len(anos) != 1:
            return f"{tipo} USDA"
        a = int(next(iter(anos)))
        return f"{tipo} USDA, safra {a}/{(a + 1) % 100:02d}"
    pg2, ec = [], []
    for cult, nome in _WASDE_CULTURAS:
        linhas = []
        for var, rot in _WASDE_LINHAS:
            vals = [wasde.get((var, cult, p)) for p, _ in _WASDE_PAISES]
            if not any(v and v["valor"] is not None for v in vals):
                continue
            linhas.append(f"<tr><td>{rot}</td>" + "".join(
                f"<td class='v'>{_mi(v['valor'] if v else None, (v or {}).get('unidade'))}</td>" for v in vals) + "</tr>")
        if linhas:
            da_cult = [i for k, i in wasde.items() if k[1] == cult]
            ref = max((i["data_referencia"] for i in da_cult if i["data_referencia"]), default=None)
            pg2.append(_secao(e(f"{nome} — {safra_usda(da_cult)} · mil t (exceto onde indicado)")
                              + e(f" · WASDE/PSD {ref:%m/%Y}" if ref else " · WASDE/PSD"),
                              "", ["Indicador", *[p for _, p in _WASDE_PAISES]], linhas))
        est, con = wasde.get(("estoque_final", cult, "mundo")), wasde.get(("consumo_domestico", cult, "mundo"))
        if est and con and est["valor"] is not None and con["valor"] and est.get("unidade") == con.get("unidade"):
            ec.append((nome, _d(est["valor"]) / _d(con["valor"]) * 100))
    if ec:
        escala = max(v for _, v in ec) or 1
        usados = [i for k, i in wasde.items() if k[0] in ("estoque_final", "consumo_domestico") and k[2] == "mundo"]
        pg2.append(f"<section class='cartao'><h3>{e('Estoque final / consumo mundial (%) — ' + safra_usda(usados))}</h3>"
                   + _barras_h([(e(n), [(float(v / escala), "#286143", "")], f"<b>{_num_br(v, 1)}%</b>")
                                for n, v in ec], trilho=True)
                   + "<p class='sub2'>Razão calculada pelo NIVON sobre projeções do USDA (WASDE/PSD).</p></section>")
    if not wasde and any(i["item"].startswith("usda.wasde_") for i in lista):
        pg2.append("<p class='leg'>WASDE: sem dado.</p>")
    if pg2:
        paginas.append(("Oferta mundial de grãos", "USDA/WASDE", pg2))
    pg3 = []
    com = [i for i in lista if i["item"] == "imea.comercializacao" and i["entidade"] and i["valor"] is not None]
    if com:
        linhas, refs = [], set()
        for cult, nome in (("soja", "Soja"), ("milho", "Milho"), ("algodao", "Algodão")):
            safras = sorted((i for i in com if i["entidade"].startswith(cult + "|")),
                            key=lambda i: i["entidade"].split("|")[1], reverse=True)[:2]
            if not safras:
                continue
            refs.update(i["data_referencia"] for i in safras)
            barras = [(float(i["valor"]) / 100, cor, f"Safra {e(i['entidade'].split('|')[1])}: "
                       f"<b>{_cel(i['valor'], 0, '%')}</b>{_seta(i)}")
                      for i, cor in zip(safras, ("#286143", "#C9A633"))]
            linhas.append((e(nome), barras, ""))
        ref = max(refs)
        # sem nome de fonte de preço/comercialização escrito no relatório (pedido do dono, 09/12)
        pg3.append(f"<section class='cartao'><h3>Comercialização de Mato Grosso — {_mc(ref)}</h3>"
                   + _barras_h(linhas, trilho=True) + "</section>")
    esm = _tabela_esmagamento(lista)
    pg3.extend(esm)
    ferrovia = [i for i in lista if i["item"] == "antt.tu_terminal"]
    if ferrovia:
        pg3.append(_tabela_ferrovia(ferrovia, e))
    if pg3:  # título e fontes da faixa só com os blocos que existem
        nomes3 = [n for n, ok in (("Comercialização", com), ("indústria", esm), ("ferrovia", ferrovia)) if ok]
        titulo3 = (", ".join(nomes3[:-1]) + " e " + nomes3[-1]) if len(nomes3) > 1 else nomes3[0]
        fontes3 = [f for f, ok in (("ABIOVE", esm), ("ANTT", ferrovia)) if ok]
        paginas.append((titulo3[0].upper() + titulo3[1:], " e ".join(fontes3), pg3))
    pg4 = _tabela_portos_mensal(lista, e)
    if pg4:
        paginas.append(("Movimentação portuária", "Santos e Paraná · mil t", pg4))
    # WASDE curto (poucas linhas) não abre página sozinho: segue logo abaixo da página anterior
    out = [f"<div class='faixa{' qp' if k and t != 'Oferta mundial de grãos' else ''}'>{e(t)}"
           + (f"<span class='fx-d'>{e(d)}</span>" if d else "") + "</div>" + "".join(blocos)
           for k, (t, d, blocos) in enumerate(paginas)]
    resto = [i for i in lista if not i["item"].startswith(("conab.levantamento", "conab.area", "abiove.",
                                                           "ibge.capacidade_armazenagem",
                                                           "conab.produtividade", "usda.wasde_",
                                                           "imea.comercializacao", "antt.tu_terminal",
                                                           "porto_santos.", "porto_paranagua."))]
    if resto:
        out.append(_cartao("Outros", "📌", resto, e, por_entidade=True))
    return "".join(out)


_PARTICIPACAO = (("soja", "Soja"), ("milho", "Milho total"), ("algodao_pluma", "Algodão pluma"))


def _participacao_mt(lista: list[dict]) -> list[tuple[str, Decimal]]:
    """% de MT na produção brasileira estimada pela Conab (mesma safra e levantamento)."""
    prod = {str(i["entidade"]): i for i in lista if i["item"] == "conab.levantamento" and i["entidade"]
            and i["valor"] is not None}
    safra = max((k.split("|")[2] for k in prod if k.count("|") >= 2), default="")
    out = []
    for cult, nome in _PARTICIPACAO:
        br, mt = prod.get(f"{cult}|brasil|{safra}"), prod.get(f"{cult}|mt|{safra}")
        if br and mt and _d(br["valor"]):
            out.append((nome, _d(mt["valor"]) / _d(br["valor"]) * 100))
    return out


def _var_safra(i) -> str:
    """Variação % contra a safra anterior (mesmo levantamento); vazio sem base."""
    if not i or i.get("valor") is None:
        return ""
    ant = (i.get("detalhe") or i.get("campos") or {}).get("safra_anterior_valor")
    try:
        ant = float(ant)
    except (TypeError, ValueError):
        return ""
    if ant == 0:
        return ""
    v = (float(i["valor"]) / ant - 1) * 100
    cls = "up" if v > 0.05 else "dn" if v < -0.05 else "nt"
    return f" <span class='{cls} vc'>{'+' if v > 0 else ''}{_num_br(Decimal(str(round(v, 1))), 1)}%</span>"


def _tabelas_conab_safra(lista: list[dict], e) -> list[str]:
    """Área, produtividade e produção da Conab, Brasil e MT lado a lado (pacote), cada valor com a variação
    contra a safra anterior embaixo."""
    por = {(i["item"], i["entidade"]): i for i in lista
           if i["item"] in ("conab.levantamento", "conab.area", "conab.produtividade") and i["entidade"]}
    if not por:
        return []
    safra = max((str(k[1]).split("|")[2] for k in por if str(k[1]).count("|") >= 2), default="")
    ref = max((i["data_referencia"] for i in por.values() if i["data_referencia"]), default=None)
    linhas = []
    for cult, nome in _CONAB_CULTURAS:
        cel, algum = [], False
        for escopo in ("brasil", "mt"):
            ent = f"{cult}|{escopo}|{safra}"
            for s_, casas in (("conab.area", 1), ("conab.produtividade", 0), ("conab.levantamento", 1)):
                x = por.get((s_, ent))
                gs = " gs" if escopo == "mt" and s_ == "conab.area" else ""
                if x and x.get("valor") is not None:
                    algum = True
                    var = _var_safra(x).replace(" <span", "<br><span", 1)
                    cel.append(f"<td class='c{gs}'>{_num_br(Decimal(str(x['valor'])), casas)}{var}</td>")
                else:
                    cel.append(f"<td class='c{gs}'>—</td>")
        if algum:
            linhas.append(f"<tr><td class='nm'>{nome}</td>{''.join(cel)}</tr>")
    if not linhas:
        return []
    com_var = any("<br><span" in x for x in linhas)
    cab = "".join(f"<td class='c{' gs' if k == 3 else ''}'>{c}</td>"
                  for k, c in enumerate(("Área", "Produtiv.", "Produção") * 2))
    return [f"<section class='cartao'><h3>{e(f'Conab — safra {safra}, Brasil e Mato Grosso')}"
            + (f" · {ref:%m/%Y}" if ref else "") + "</h3><table class='tab cnm'>"
            "<tr class='c2 n1'><td></td><td colspan='3' class='c'>Brasil</td><td colspan='3' class='c gs'>Mato Grosso"
            f"</td></tr><tr class='c2'><td>Cultura</td>{cab}</tr>" + "".join(linhas) + "</table>"
            "<p class='sub2'>Área: mil ha · produtividade: kg/ha · produção: mil t."
            + (" Embaixo, a variação contra a safra anterior." if com_var else "") + "</p></section>",
            "<p class='fn'>Levantamento mensal da Conab (estimativa).</p>"]


_ESMAGAMENTO = (("soja", "processamento", "Soja processada (esmagamento)"), ("farelo", "producao", "Farelo produzido"),
                ("oleo", "producao", "Óleo produzido"))


def _mil_t(v) -> str:
    return "—" if v is None else _num_br(Decimal(str(v)) / 1000, 0)


def _tabela_esmagamento(lista: list[dict]) -> list[str]:
    """ABIOVE: mês mais recente e acumulado do ano (reportado, piso) ao lado do mesmo período do ano
    anterior (ajustado, 100% da indústria). Medidas diferentes: sem % entre elas."""
    por = {str(i["entidade"]): i for i in lista if i["item"] == "abiove.balanco_mensal" and i["entidade"]}
    linhas, ref = [], None
    for prod, ind, nome in _ESMAGAMENTO:
        rep = por.get(f"{prod}|{ind}|reportado")
        mensal = (rep or {}).get("mensal") or {}
        mrep, maju = mensal.get(f"{prod}|{ind}|reportado") or {}, mensal.get(f"{prod}|{ind}|ajustado") or {}
        r = (rep or {}).get("data_referencia")
        if not r or r not in mrep:
            continue
        ref = r
        ant = r.replace(year=r.year - 1)
        meses = [date(r.year, m, 1) for m in range(1, r.month + 1)]
        acum = sum(mrep[m] for m in meses) if all(m in mrep for m in meses) else None
        meses_ant = [m.replace(year=r.year - 1) for m in meses]
        acum_ant = sum(maju[m] for m in meses_ant) if all(m in maju for m in meses_ant) else None
        linhas.append(f"<tr><td>{nome}</td><td class='v'>{_mil_t(mrep[r])}</td><td class='v'>{_mil_t(maju.get(ant))}</td>"
                      f"<td class='v'>{_mil_t(acum)}</td><td class='v'>{_mil_t(acum_ant)}</td></tr>")
    if not linhas:
        return []
    a, b = _mc(ref), _mc(ref.replace(year=ref.year - 1))
    return [_secao(f"ABIOVE — esmagamento de soja, Brasil ({a})", "🏭",
                   ["", a, b, f"jan–{a}", f"jan–{b}"], linhas,
                   f"Mil t. {ref.year}: o que as empresas associadas informaram (cobertura parcial, piso). "
                   f"{ref.year - 1}: balanço ajustado pela ABIOVE para 100% da indústria. Por serem medidas "
                   "diferentes, a tabela não calcula variação entre elas.")]


def _tabela_armazenagem(lista: list[dict]) -> tuple[list[str], str]:
    """Capacidade útil de armazéns (IBGE) contra a produção estimada de soja + milho (Conab), em barras (pacote):
    capacidade e produção lado a lado e a razão capacidade/produção; mais a frase da análise por regra."""
    cap = {str(i["entidade"]): i for i in lista if i["item"] == "ibge.capacidade_armazenagem_t" and i["entidade"]
           and i["valor"] is not None}
    prod = {str(i["entidade"]): i for i in lista if i["item"] == "conab.levantamento" and i["entidade"]
            and i["valor"] is not None}
    safra = max((k.split("|")[2] for k in prod if k.count("|") >= 2), default="")
    dados, refs = [], set()
    for uf, esc, nome in (("BR", "brasil", "Brasil"), ("MT", "mt", "Mato Grosso")):
        c = cap.get(f"{uf}|total")
        sj, mi = prod.get(f"soja|{esc}|{safra}"), prod.get(f"milho|{esc}|{safra}")
        if not c or not sj or not mi:
            continue
        refs.add(c["data_referencia"])
        cap_t = Decimal(str(c["valor"]))
        prod_t = (Decimal(str(sj["valor"])) + Decimal(str(mi["valor"]))) * 1000  # Conab em mil t
        dados.append((nome, cap_t / 1000, prod_t / 1000, (cap_t / prod_t * 100) if prod_t else None))
    if not dados:
        return [], ""
    r = max(refs)
    escala = max(max(c, p) for _, c, p, _ in dados) or 1
    linhas = [(n, [(float(c / escala), "#286143", _num_br(c, 0)), (float(p / escala), "#C9A633", _num_br(p, 0))],
               f"<b class='gr'>{'—' if pct is None else _num_br(pct, 0) + '%'}</b><br><span class='ref'>cap./prod."
               "</span>") for n, c, p, pct in dados]
    html_ = [f"<section class='cartao'><h3>Armazenagem × produção de soja e milho — safra {html.escape(safra)} (mil t)</h3>"
             "<div class='lgc'><span><i style='background:#286143'></i>Capacidade estática (IBGE, "
             f"{r:%m/%Y})</span><span><i style='background:#C9A633'></i>Produção estimada (Conab)</span></div>"
             + _barras_h(linhas) + "</section>",
             "<p class='fn'>Capacidade útil de armazéns e silos do IBGE (Pesquisa de Estoques). Produção estimada "
             "pela Conab no levantamento mais recente. Capacidade estática: o mesmo armazém recebe mais de uma safra "
             "no ano, e outros grãos também ocupam espaço.</p>"]
    txt = ("A capacidade estática equivale a " + " e ".join(
        f"{_num_br(pct, 0)}% da produção estimada de soja e milho {'no Brasil' if n == 'Brasil' else 'em ' + n}"
        for n, _, _, pct in dados if pct is not None) + ".")
    return html_, txt


_EXP_PRODUTOS = (("soja", "Soja"), ("milho", "Milho"), ("farelo_soja", "Farelo de soja"),
                 ("oleo_soja", "Óleo de soja"), ("algodao", "Algodão"), ("acucar", "Açúcar"), ("cafe", "Café"),
                 ("trigo", "Trigo"), ("sorgo", "Sorgo"), ("ddgs", "DDGS"))
_ARCO_NORTE = ("barcarena", "itacoatiara", "santarem", "sao_luis_itaqui", "santana")


def _mes_ano(d: date) -> str:
    return f"{_MESES_LONGOS[d.month - 1]}/{d:%y}"


_MES_CURTO = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


def _mc(d: date) -> str:
    return f"{_MES_CURTO[d.month - 1]}/{d:%y}"


def _cel_base(base, var, div: int = 1000) -> str:
    """Célula do quadro mensal (pacote visual): valor-base em cima (mil t ou US$/t) e, embaixo, a variação do
    período atual contra ele (verde alta, vermelho queda). '—' sem base; sem variação, só o valor."""
    if base is None:
        return "<td class='c'>—</td>"
    sub = ""
    if var is not None:
        v = round(_d(var), 1)  # arredonda antes de escolher sinal e cor: 0,0% é neutro, nunca "+0,0%" verde
        cls = "up" if v > 0 else "dn" if v < 0 else "nt"
        sub = f"<br><span class='{cls} vc'>{'+' if v > 0 else '−' if v < 0 else ''}{_num_br(abs(v), 1)}%</span>"
    return f"<td class='c'>{_num_br(_d(base) / div, 0)}{sub}</td>"


def _quadro_mensal(itens: list[tuple[str, dict]], ref: date, titulo: str, e, preco: dict | None = None) -> str:
    """Quadro único do pacote: mês, mesmo mês do ano anterior, média dos anos, mês anterior e acumulado do ano
    contra o do ano anterior, cada base com a variação embaixo. preco = {nome: item de US$/t CIF}: linha
    "preço CIF" abaixo do volume (fertilizantes)."""
    from nivon.terminal.boletim import _mes
    anos = sorted({a for _, i in itens for a in ((i.get("comparacao") or {}).get("anos_media") or [])})
    media = f"Média {str(anos[0])[2:]}–{str(anos[-1])[2:]}" if anos else "Média"
    mc = _MES_CURTO[ref.month - 1]
    cab = ["Produto" if not preco else "Produto / medida", _mc(ref), _mc(ref.replace(year=ref.year - 1)), media,
           _mc(_mes(ref, 1)), f"jan–{mc}/{ref:%y}", f"jan–{mc}/{ref.replace(year=ref.year - 1):%y}"]
    linhas = []
    for nome, i in itens:
        c = i.get("comparacao") or {}
        cls = " class='tot'" if nome == "Total" else ""
        rot = f"{e(nome)}<br><span class='ref'>vol. (mil t)</span>" if preco else e(nome)
        vol = None if i.get("valor") is None else _d(i["valor"]) / 1000  # só preço CIF publicado: "—"
        linhas.append(f"<tr{cls}><td class='nm'>{rot}</td><td class='c pr'>{_cel(vol, 0)}</td>"
                      + _cel_base(c.get("ano_anterior"), c.get("var_ano_anterior"))
                      + _cel_base(c.get("media_anos"), c.get("var_media"))
                      + _cel_base(c.get("mes_anterior"), c.get("var_mes_anterior"))
                      + f"<td class='c pr'>{_cel(_d(c['acumulado']) / 1000, 0) if c.get('acumulado') is not None else '—'}</td>"
                      + _cel_base(c.get("acumulado_ano_anterior"), c.get("var_acumulado")) + "</tr>")
        p = (preco or {}).get(nome)
        if p:
            cp = p.get("comparacao") or {}
            linhas.append(f"<tr class='pc'><td class='nm'>preço CIF (US$/t)</td>"
                          f"<td class='c pr'>{_cel(_d(p['valor']), 0)}</td>"
                          + _cel_base(cp.get("ano_anterior"), cp.get("var_ano_anterior"), 1)
                          + "<td class='c'>—</td>"
                          + _cel_base(cp.get("mes_anterior"), cp.get("var_mes_anterior"), 1)
                          + "<td class='c'>—</td><td class='c'>—</td></tr>")
    th = "".join(("<td class='c'>" if k else "<td>") + f"{c}</td>" for k, c in enumerate(cab))
    return (f"<section class='cartao'><h3>{titulo}</h3><table class='tab qm'><tr class='c2'>{th}</tr>"
            + "".join(linhas) + "</table></section>")


def _barras_contribuicao(itens: list[tuple[str, dict]], ref: date, e) -> tuple[str, str]:
    """Barras divergentes: diferença do acumulado do ano contra o mesmo período do ano anterior (mil t), por
    produto; e a análise por regra (maior contribuição positiva e negativa). Só produto com os dois acumulados."""
    difs = []
    for nome, i in itens:
        c = i.get("comparacao") or {}
        if nome != "Total" and c.get("acumulado") is not None and c.get("acumulado_ano_anterior") is not None:
            difs.append(((_d(c["acumulado"]) - _d(c["acumulado_ano_anterior"])) / 1000, nome))
    if not difs:
        return "", ""
    difs.sort(reverse=True)
    escala = max(abs(v) for v, _ in difs) or 1
    linhas = []
    for v, nome in difs:
        w = float(abs(v) / escala) * 100
        v = round(v)  # sinal e cor pelo número mostrado (0 = neutro)
        neg = f"<span class='bn' style='width:{w:.1f}%'></span>" if v < 0 else ""
        pos = f"<span class='bp' style='width:{w:.1f}%'></span>" if v > 0 else ""
        cls = "up" if v > 0 else "dn" if v < 0 else "nt"
        linhas.append(f"<tr><td class='nm'>{e(nome)}</td><td class='ng'>{neg}</td><td class='ps'>{pos}</td>"
                      f"<td class='c {cls}'>{'+' if v > 0 else '−' if v < 0 else ''}{_num_br(abs(v), 0)}</td></tr>")
    mc = _MES_CURTO[ref.month - 1]
    html_ = ("<section class='cartao'><h3>Contribuição à variação do acumulado (mil t)</h3>"
             f"<p class='sub2'>Diferença entre jan–{mc}/{ref:%y} e jan–{mc}/{ref.replace(year=ref.year - 1):%y}.</p>"
             "<table class='ctb'>" + "".join(linhas) + "</table></section>")
    pos = [(v, n) for v, n in difs if round(v) > 0]
    neg = [(v, n) for v, n in difs if round(v) < 0]
    hi, lo = _extremo(pos, True, 0), _extremo(neg, False, 0)
    analise = " ".join(x for x in (
        f"Maior aumento no acumulado do ano: {hi[1]} (+{_num_br(hi[0], 0)} mil t)." if hi else "",
        f"Maior recuo: {lo[1]} (−{_num_br(abs(lo[0]), 0)} mil t)." if lo else "") if x)
    return html_, analise


_COR_CORREDOR = (("Santos", "#286143"), ("Paranaguá", "#C9A633"), ("Arco Norte", "#507E9F"),
                 ("Demais portos", "#B8C4BA"))


_CULT_INT = {"milho": "Milho", "soja": "Soja", "algodao": "Algodão", "trigo": "Trigo", "trigo_inverno": "Trigo de inverno",
             "trigo_primavera": "Trigo de primavera", "farelo_soja": "Farelo de soja", "oleo_soja": "Óleo de soja"}
_COND = (("excellent", "Excelente", "#153D2B"), ("good", "Bom", "#5E9A50"), ("fair", "Regular", "#D2B04C"),
         ("poor", "Ruim", "#D98A3D"), ("very_poor", "Muito ruim", "#B3363D"))


def _pp(v) -> str:
    """Pontos percentuais com 1 casa (Safra Internacional): +2,0 p.p."""
    return _pp_txt(v)


_ROTULO_PROV_AR = {"BUENOS AIRES": "Buenos Aires", "CORDOBA": "Córdoba", "SANTA FE": "Santa Fe",
                   "ENTRE RIOS": "Entre Ríos", "LA PAMPA": "La Pampa"}
# culturas com gráfico de evolução e quadro por província (ordem de preferência; no máximo 2)
_AR_MAPAS = (("soja", "siembra"), ("milho", "siembra"), ("trigo", "cosecha"))  # culturas do catálogo


def _linhas_svg(rotulos_x: list[str], series: list[tuple[str, str, list]], ymax: float, fmt,
                un: str = "", intervalos: int = 4) -> str:
    """Gráfico de linhas simples (mesmo eixo, rótulos de x em texto): series = [(nome, cor, valores)], valor None
    não liga o ponto. Valor no fim de cada linha; legenda embaixo. Vazio sem pelo menos 2 pontos em alguma."""
    if not rotulos_x or not any(sum(v is not None for v in vs) >= 2 for _, _, vs in series):
        return ""
    W, H, L, R, T, B = 300, 165, 34, 44, 8, 40
    pw, ph = W - L - R, H - T - B
    n = max(len(rotulos_x) - 1, 1)
    X = lambda k: L + pw * k / n  # noqa: E731
    Y = lambda v: T + ph * (1 - max(0.0, min(float(v), ymax)) / ymax)  # noqa: E731
    t = _SVG_TXT
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' role='img'>"]
    for k in range(intervalos + 1):
        v = ymax * k / intervalos
        p.append(f"<line x1='{L}' x2='{L + pw}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='#E3E7E4' stroke-width='0.6'/>"
                 f"<text x='{L - 3}' y='{Y(v) + 3:.1f}' text-anchor='end' {t} font-size='8.6' fill='#586B60'>"
                 f"{html.escape(fmt(v))}</text>")
    passo = max(1, -(-len(rotulos_x) // 6))
    for k, r in enumerate(rotulos_x):
        if k % passo == 0:
            p.append(f"<text x='{X(k):.1f}' y='{T + ph + 11}' text-anchor='middle' {t} font-size='8.6' "
                     f"fill='#586B60'>{html.escape(r)}</text>")
    fins = []
    for nome, cor, vs in series:
        trecho: list[str] = []
        for k, v in enumerate(vs):
            if v is None:
                if len(trecho) > 1:
                    p.append(f"<polyline points='{' '.join(trecho)}' fill='none' stroke='{cor}' stroke-width='2'/>")
                trecho = []
                continue
            trecho.append(f"{X(k):.1f},{Y(v):.1f}")
        if len(trecho) > 1:
            p.append(f"<polyline points='{' '.join(trecho)}' fill='none' stroke='{cor}' stroke-width='2' "
                     "stroke-linejoin='round'/>")
        ult = max((k for k, v in enumerate(vs) if v is not None), default=None)
        if ult is not None:
            p.append(f"<circle cx='{X(ult):.1f}' cy='{Y(vs[ult]):.1f}' r='2.6' fill='{cor}' stroke='#fff' "
                     "stroke-width='0.8'/>")
            fins.append([Y(vs[ult]), X(ult), fmt(vs[ult]) + un, cor])
    fins.sort()
    for a, b in zip(fins, fins[1:]):  # afasta rótulos colados
        if b[0] - a[0] < 10:
            b[0] = a[0] + 10
    for y, x, txt, cor in fins:
        p.append(f"<text x='{x + 5:.1f}' y='{y + 3:.1f}' {t} font-size='8.6' font-weight='700' fill='{cor}'>"
                 f"{html.escape(txt)}</text>")
    for k, (nome, cor, _) in enumerate(series):
        gx, gy = 4 + k * 140, T + ph + 27
        p.append(f"<g transform='translate({gx},{gy})'><line x1='0' x2='13' y1='-3' y2='-3' stroke='{cor}' "
                 f"stroke-width='2'/><text x='17' y='0' {t} font-size='8.6' fill='#20332A'>{html.escape(nome)}</text></g>")
    p.append("</svg>")
    return "".join(p)


def _semanas(d, ref: date) -> dict[str, float]:
    """{"dd/mm": %} do informe em ordem de data (o BigQuery devolve as chaves do JSON em ordem alfabética:
    "03/12" antes de "29/10"); dd/mm com mês depois do da referência é do ano anterior."""
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except ValueError:
            return {}
    pts = []
    for k, v in (d or {}).items():
        try:
            dia, mes = (int(x) for x in str(k).split("/"))
            pts.append((date(ref.year - (1 if mes > ref.month else 0), mes, dia), str(k), float(v)))
        except (TypeError, ValueError):
            continue
    return {k: v for _, k, v in sorted(pts)}


def _blocos_argentina(lista: list[dict], e) -> list[str]:
    """Argentina (MAGyP): por cultura em andamento, evolução do total do país nas 6 semanas do informe (atual x
    campanha anterior) e quadro das províncias com subtotal (atual x campanha anterior na mesma semana); depois o
    quadro de todas as culturas. Sem mapa (pedido do dono em 18/12)."""
    nac = {str(i["entidade"]): i for i in lista
           if i["item"] == "argentina.progresso_ar" and i["valor"] is not None and i["entidade"]}
    if not nac:
        return []
    ref = max(i["data_referencia"] for i in nac.values())
    prov: dict[str, dict[str, dict]] = {}
    for i in lista:  # só o informe da semana: província de informe anterior não aparece como atual
        if (i["item"] == "argentina.progresso_provincia" and i["valor"] is not None and i["entidade"]
                and i["data_referencia"] == ref):
            cult, op, nome = (str(i["entidade"]).split("|") + ["", ""])[:3]
            prov.setdefault(f"{cult}|{op}", {})[nome] = i
    out, blocos, frases = [], [], []
    escolhidas = [f"{c}|{o}" for c, o in _AR_MAPAS if f"{c}|{o}" in nac and nac[f"{c}|{o}"]["data_referencia"] == ref
                  and float(nac[f"{c}|{o}"]["valor"]) < 99.5][:2]
    for chave in escolhidas:
        cult, op = chave.split("|")
        n = nac[chave]
        det = n.get("detalhe") or {}
        camp = str(det.get("campanha") or "atual")
        camp_ant = str(det.get("campanha_anterior") or "anterior")
        valores = {p: (i["valor"], _d((i.get("detalhe") or {}).get("mesma_semana_ano_anterior")))
                   for p, i in sorted(prov.get(chave, {}).items())}
        nacional = (n["valor"], _d(det.get("mesma_semana_ano_anterior")))
        nome_c, nome_op = _CULT_INT.get(cult, _TRADUZ.get(cult, cult).title()), _TRADUZ.get(op, op)
        sa, sb = _semanas(det.get("semanas"), ref), _semanas(det.get("semanas_anterior"), ref)
        cols = list(sa)
        graf = _linhas_svg(cols, [(f"Campanha {camp_ant}", COR_ANTERIOR, [sb.get(c) for c in cols]),
                                  (f"Campanha {camp}", COR_ATUAL, [sa.get(c) for c in cols])],
                           100, lambda v: f"{v:.0f}%")
        if not graf and not valores:
            continue  # sem semanas do informe nem províncias: a cultura fica só no quadro de todas as culturas
        fig = (f"<div class='mp'><figure class='mapa'><figcaption><b>{e(nome_c + ' — ' + nome_op)}: evolução no "
               f"país</b><span>{e('% da área, semanas do informe')}</span></figcaption>"
               f"{graf}</figure></div>") if graf else ""
        lin = [f"<tr><td>{e(_ROTULO_PROV_AR.get(pv, pv.title()))}</td><td class='c pr'>{_pct_txt(a1)}</td>"
               f"<td class='c'>{_pct_txt(a0)}</td><td class='c'>"
               f"{_pp_txt(float(a1) - float(a0)) if a0 is not None else '—'}</td></tr>" for pv, (a1, a0) in valores.items()]
        lin.append(f"<tr><td><b>País</b></td><td class='c pr'>{_pct_txt(nacional[0])}</td><td class='c'>"
                   f"{_pct_txt(nacional[1])}</td><td class='c'>"
                   f"{_pp_txt(float(nacional[0]) - float(nacional[1])) if nacional[1] is not None else '—'}</td></tr>")
        tab = (f"<div class='mp'><table class='tab sint'><tr class='c2'><td>{e(nome_c)} ({e(nome_op)})</td>"
               f"<td class='c'>{e(camp)}</td><td class='c'>{e(camp_ant)}</td><td class='c'>Dif.</td></tr>"
               + "".join(lin) + "</table></div>")
        blocos.append(f"<div class='mapas'>{fig}{tab}</div>")
        if nacional[1] is not None:
            dif = float(nacional[0]) - float(nacional[1])
            frases.append(f"{nome_c} ({nome_op}): país com {_pct_txt(nacional[0])} da área, "
                          + (f"{_pp_txt(dif).lstrip('+')} {'à frente' if dif > 0 else 'atrás'} da campanha {camp_ant}"
                             if round(dif, 1) != 0 else f"igual à campanha {camp_ant}") + " na mesma semana.")
        if len(valores) >= 2:
            mx = max(valores.items(), key=lambda kv: float(kv[1][0]))
            mn = min(valores.items(), key=lambda kv: float(kv[1][0]))
            if mx[0] != mn[0] and float(mx[1][0]) != float(mn[1][0]):
                frases.append(f"Mais avançada: {_ROTULO_PROV_AR.get(mx[0], mx[0].title())} ({_pct_txt(mx[1][0])}); "
                              f"menos: {_ROTULO_PROV_AR.get(mn[0], mn[0].title())} ({_pct_txt(mn[1][0])}).")
    if blocos:
        out.append(f"<div class='cult'><div class='faixa'>Argentina — evolução e províncias<span class='fx-d'>semana "
                   f"até {ref:%d/%m/%Y} · % da área</span></div>{''.join(blocos)}</div>")
    ordem = list(_CULT_INT)
    linhas, avancos = [], []
    for ent, i in sorted(nac.items(), key=lambda kv: (ordem.index(c) if (c := kv[0].split("|")[0]) in ordem
                                                        else 99, kv[0])):
        cult, op = (ent.split("|") + [""])[:2]
        det = i.get("detalhe") or {}
        ant_camp = _d(det.get("mesma_semana_ano_anterior"))
        dif = _pp_txt(float(i["valor"]) - float(ant_camp)) if ant_camp is not None else "—"
        sem_ant = i.get("valor_anterior")
        av = _seta(i, seta=False) if sem_ant is not None else "—"
        cor = "#C9A633" if op == "cosecha" else "#286143"
        barra = f"<div class='trk tr'><span style='width:{min(float(i['valor']), 100):.1f}%;background:{cor}'></span></div>"
        nome = _CULT_INT.get(cult, _TRADUZ.get(cult, cult).title())
        if sem_ant is not None:
            avancos.append((float(i["valor"]) - float(sem_ant), f"{nome} ({_TRADUZ.get(op, op)})"))
        quando = "" if i["data_referencia"] == ref else f" <span class='ref'>{i['data_referencia']:%d/%m}</span>"
        linhas.append(f"<tr><td class='nm'><b>{e(nome)}</b><br><span class='ref'>{e(_TRADUZ.get(op, op).capitalize())}"
                      f"</span></td><td class='br'>{barra}</td><td class='c pr'>{_pct_txt(i['valor'])}{quando}</td>"
                      f"<td class='c'>{_pct_txt(ant_camp)}</td><td class='c pr'>{dif}</td><td class='c'>{av}</td></tr>")
    out.append(f"<div class='cult'><div class='faixa'>Argentina — todas as culturas<span class='fx-d'>semana até "
               f"{ref:%d/%m/%Y} · % da área</span></div><table class='tab sint'><tr class='c2'><td>Cultura</td><td></td>"
               "<td class='c'>Atual</td><td class='c'>Campanha ant.</td><td class='c'>Dif. anual</td>"
               "<td class='c'>Avanço na semana</td></tr>" + "".join(linhas) + "</table>"
               + _comentario(" ".join(frases + ([f"Maior avanço na semana: {m[1]}, {_pp(m[0])}"]
                                                 if avancos and round((m := _extremo(avancos, True, 1))[0], 1) > 0
                                                 else []))) + "</div>")
    return out


# nome em português dos destinos mais comuns do ESR (o coletor grava o nome oficial em inglês)
_PAIS_PT = {"CHINA, PEOPLES REPUBLIC OF": "China", "MEXICO": "México", "JAPAN": "Japão", "EGYPT": "Egito",
            "SPAIN": "Espanha", "ALGERIA": "Argélia", "VIETNAM": "Vietnã", "INDONESIA": "Indonésia",
            "BANGLADESH": "Bangladesh", "TAIWAN": "Taiwan", "TURKEY": "Turquia", "COLOMBIA": "Colômbia",
            "KOREA, REPUBLIC OF": "Coreia do Sul", "HONDURAS": "Honduras", "ITALY": "Itália", "COSTA RICA": "Costa Rica",
            "PANAMA": "Panamá", "NICARAGUA": "Nicarágua", "UNITED KINGDOM": "Reino Unido", "CANADA": "Canadá",
            "GUATEMALA": "Guatemala", "EL SALVADOR": "El Salvador", "DOMINICAN REPUBLIC": "Rep. Dominicana",
            "PERU": "Peru", "THAILAND": "Tailândia", "MALAYSIA": "Malásia", "PHILIPPINES": "Filipinas",
            "PAKISTAN": "Paquistão", "GERMANY": "Alemanha", "NETHERLANDS": "Holanda", "PORTUGAL": "Portugal",
            "MOROCCO": "Marrocos", "TUNISIA": "Tunísia", "SAUDI ARABIA": "Arábia Saudita", "ISRAEL": "Israel",
            "IRAN": "Irã", "JAMAICA": "Jamaica", "VENEZUELA": "Venezuela", "ECUADOR": "Equador", "CHILE": "Chile",
            "EUROPEAN UNION - 27": "União Europeia", "UNKNOWN": "Não informado"}
DESTINOS_MAX = 6


def _quadro_destinos(itens: list[dict], prod: str, e) -> str:
    """Principais destinos das vendas do ano-safra (USDA ESR, semana mais recente): vendido (embarcado + a
    embarcar), participação no total e vendas líquidas da semana; "Destino não informado" é a categoria oficial
    do relatório (vendas ainda sem país declarado) e fica sempre visível; o resto vira "Demais"."""
    ref = max(i["data_referencia"] for i in itens)
    ds = [i for i in itens if i["data_referencia"] == ref]
    total = sum(float(i["valor"]) for i in ds)
    if total <= 0:
        return ""
    nome = lambda i: _PAIS_PT.get(str((i.get("detalhe") or {}).get("pais") or ""),  # noqa: E731
                                  string.capwords(str((i.get("detalhe") or {}).get("pais") or "").lower())
                                  or f"País {str(i['entidade']).split('|')[-1]}")
    desc = [i for i in ds if not str(i["entidade"]).endswith("|9990")]
    desc.sort(key=lambda i: -float(i["valor"]))
    sem_info = [i for i in ds if str(i["entidade"]).endswith("|9990")]
    top, resto = desc[:DESTINOS_MAX], desc[DESTINOS_MAX:]

    def sem(i):
        v = _d((i.get("detalhe") or {}).get("vendas_semana"))
        return None if v is None else float(v)

    def linha(rot, v, vs, cls=""):
        vs_txt = "—" if vs is None else _num_br(_d(round(vs / 1000, 1)), 1)
        return (f"<tr{cls}><td>{e(rot)}</td><td class='c pr'>{_num_br(_d(round(v / 1000)), 0)}</td>"
                f"<td class='c'>{_num_br(_d(round(v / total * 100, 1)), 1)}%</td><td class='c'>{vs_txt}</td></tr>")
    lin = [linha(nome(i), float(i["valor"]), sem(i)) for i in top]
    if resto:
        vs = [sem(i) for i in resto]
        lin.append(linha(f"Demais ({len(resto)})", sum(float(i["valor"]) for i in resto),
                         None if any(v is None for v in vs) else sum(vs)))
    lin += [linha(nome(i), float(i["valor"]), sem(i)) for i in sem_info]
    vs_tot = [sem(i) for i in ds]
    lin.append(linha("Total", total, None if any(v is None for v in vs_tot) else sum(vs_tot), " class='tot'"))
    etq = next((x.get("etiqueta") for x in ds if x.get("etiqueta")), None)
    etq = f" <span class='etq'>{e(etq)}</span>" if etq else ""
    return (f"<div class='mp'><table class='tab sint'><tr class='c2'><td>{e(_CULT_INT[prod])} — destinos "
            f"(até {ref:%d/%m}){etq}</td>"
            "<td class='c'>Vendido mil t</td><td class='c'>% do total</td><td class='c'>Semana mil t</td></tr>"
            + "".join(lin) + "</table></div>")


# mês de início do ano-safra ESR: a mesma tabela do coletor (fonte única)
_INICIO_ANO_ESR = {prod: mes for prod, mes in usda_fonte.ESR.values()}


def _inicio_ano_esr(d: date, mes: int) -> date:
    return date(d.year if d.month >= mes else d.year - 1, mes, 1)


def grafico_compromissos(hist: list, ref: date, mes_inicio: int) -> tuple[str, float | None, float | None]:
    """Compromissos de exportação acumulados no ano-safra (USDA ESR): ano atual x ano anterior na mesma semana
    do ano-safra (semanas contadas do início do ano-safra). Devolve (svg, atual, anterior na mesma semana).
    O ano anterior vem do histórico do item (historico_dias = nº de observações) dentro da janela da consulta
    (JANELA_DIAS = 400 dias cobre ~57 semanas); sem ele, só a linha atual."""
    ini = _inicio_ano_esr(ref, mes_inicio)
    ini_ant = date(ini.year - 1, ini.month, 1)
    sem = lambda dt, base: (dt - base).days // 7  # noqa: E731
    atual = {sem(dt, ini): float(v) for dt, v in hist or [] if v is not None and ini <= dt <= ref}
    ant = {sem(dt, ini_ant): float(v) for dt, v in hist or [] if v is not None and ini_ant <= dt < ini}
    if len(atual) < 2:
        return "", None, None
    ult = max(atual)
    fim = max(ult + 8, max(ant, default=0) if ant else 0)
    fim = min(max(fim, ult), 52)
    ks = list(range(0, fim + 1))
    topo = max(list(atual.values()) + list(ant.values())) / 1e6
    passo = _passo_eixo(0, max(0, topo), n=5)
    intervalos = max(1, math.ceil(topo / passo))
    ymax = intervalos * passo
    rot = [f"{(ini + timedelta(days=7 * k)).day:02d}/{_MES_CURTO[(ini + timedelta(days=7 * k)).month - 1]}"
           for k in ks]
    series = []
    if ant:
        series.append((f"Ano-safra {ini_ant.year}/{str(ini_ant.year + 1)[2:]}", COR_ANTERIOR,
                       [ant[k] / 1e6 if k in ant else None for k in ks]))
    series.append((f"Ano-safra {ini.year}/{str(ini.year + 1)[2:]}", COR_ATUAL,
                   [atual[k] / 1e6 if k in atual else None for k in ks]))
    casas = max(1, -_d(passo).normalize().as_tuple().exponent)

    def fmt(v):
        return _num_br(_d(v), casas).rstrip("0").rstrip(",")

    svg = _linhas_svg(rot, series, ymax, fmt, " Mt", intervalos)
    return svg, atual[ult], ant.get(ult)


def _tabela_safra_int(lista: list[dict], e) -> str:
    """Safra e Comércio Internacional (refeito em 17/12, 2 páginas): Argentina com mapa por província e evolução do
    país (atual x campanha anterior) das 2 culturas em andamento e quadro de todas as culturas (MAGyP); EUA com
    avanço e qualidade das lavouras (Crop Progress; fora de abril a novembro, "entressafra"), vendas e embarques da
    semana e vendas acumuladas no ano-safra de soja e milho contra o ano anterior (ESR; sem o ano anterior
    carregado, só a linha atual). Comentários só por regra fixa."""
    pct = lambda v: "—" if v is None else f"{_num_br(_d(v), 1)}%"  # noqa: E731  (1 casa, como os demais %)
    ordem = list(_CULT_INT)
    chave = lambda i: (ordem.index(c) if (c := str(i["entidade"]).split("|")[0]) in ordem else 99,  # noqa: E731
                       str(i["entidade"]))
    partes = []
    prog = [i for i in lista if i["item"] == "usda.crop_progress" and i["valor"] is not None and i["entidade"]]
    cond = [i for i in lista if i["item"] == "usda.crop_condition" and i["valor"] is not None and i["entidade"]]
    entressafra = any(i["valor"] is None and i["item"].startswith("usda.crop_")
                      and i["data_edicao"].month not in _TEMPORADA_NASS for i in lista)
    if prog:
        ref = max(i["data_referencia"] for i in prog)
        linhas, frases = [], []
        for i in sorted(prog, key=chave):
            if i["data_referencia"] != ref:
                continue
            cult, est = (str(i["entidade"]).split("|") + [""])[:2]
            det = i.get("detalhe") or {}
            nome = f"<b>{e(_CULT_INT.get(cult, cult.title()))}</b><br><span class='ref'>{e(_TRADUZ.get(est, est).capitalize())}</span>"
            barra = f"<div class='trk tr'><span style='width:{min(float(i['valor']), 100):.1f}%;background:#C9A633'></span></div>"
            linhas.append(f"<tr><td class='nm'>{nome}</td><td class='br'>{barra}</td><td class='c pr'>{pct(i['valor'])}</td>"
                          f"<td class='c'>{pct(det.get('semana_anterior'))}</td>"
                          f"<td class='c'>{pct(det.get('mesma_semana_ano_anterior'))}</td>"
                          f"<td class='c'>{pct(det.get('media_5_anos'))}</td></tr>")
            if det.get("media_5_anos") is not None:
                dif = float(i["valor"]) - float(det["media_5_anos"])
                pos = (f"{_pp(abs(dif)).lstrip('+')} acima da" if round(dif, 1) > 0 else
                       f"{_pp(abs(dif)).lstrip('+')} abaixo da" if round(dif, 1) < 0 else "igual à")
                frases.append(f"{_CULT_INT.get(cult, cult.title())} ({_TRADUZ.get(est, est)}): {pos} média de 5 anos.")
        partes.append(f"<section class='cartao'><h3>Estados Unidos — avanço<span class='h3d'>{ref:%d/%m/%Y}</span></h3>"
                      "<table class='tab sint'><tr class='c2'><td>Cultura</td><td></td><td class='c'>Atual</td>"
                      "<td class='c'>Semana ant.</td><td class='c'>Ano ant.</td><td class='c'>Média 5a</td></tr>"
                      + "".join(linhas) + "</table>" + _comentario(" ".join(frases)) + "</section>")
    if cond:
        ref = max(i["data_referencia"] for i in cond)
        por_cult: dict[str, dict] = {}
        for i in cond:
            if i["data_referencia"] == ref:
                cult, cls = (str(i["entidade"]).split("|") + [""])[:2]
                por_cult.setdefault(cult, {})[cls] = float(i["valor"])
        blocos = []
        for cult, v in por_cult.items():
            seg = "".join(f"<span style='width:{v.get(k, 0):.1f}%;background:{cor}'></span>" for k, _, cor in _COND)
            leg = "".join(f"<span><i style='background:{cor}'></i>{n} {_num_br(_d(v[k]), 1)}%</span>"
                          for k, n, cor in _COND if k in v)
            # boa + excelente só com as duas classes publicadas (uma faltando não vira zero)
            boa = v["good"] + v["excellent"] if "good" in v and "excellent" in v else None
            blocos.append(f"<h4 class='sub'>{e(_CULT_INT.get(cult, cult.title()))} — boa ou excelente: "
                          + (f"{_num_br(_d(round(boa, 1)), 1)}%" if boa is not None else "—")
                          + f"</h4><div class='plw'><div class='pilha lg'>{seg}</div></div><div class='lgc'>{leg}</div>")
        partes.append(f"<section class='cartao'><h3>Estados Unidos — qualidade das lavouras<span class='h3d'>"
                      f"{ref:%d/%m/%Y}</span></h3>{''.join(blocos)}</section>")
    if not prog and not cond and entressafra:
        partes.append("<section class='cartao'><h3>Estados Unidos — avanço e qualidade</h3><p class='sub2'>"
                      "Crop Progress: entressafra (relatório semanal de abril a novembro).</p></section>")
    vend = {str(i["entidade"]): i for i in lista if i["item"] == "usda.export_sales" and i["entidade"]}
    emb = {str(i["entidade"]): i for i in lista if i["item"] == "usda.embarques_semana" and i["entidade"]}
    prods = [p for p in _CULT_INT if p in vend or p in emb] + [p for p in {**vend, **emb} if p not in _CULT_INT]
    if prods and any((x.get("valor") is not None) for x in list(vend.values()) + list(emb.values())):
        refs = [i["data_referencia"] for i in list(vend.values()) + list(emb.values())
                if i.get("data_referencia") and i["valor"] is not None]
        ref = max(refs)

        def cel(i):
            if not i or i["valor"] is None:
                return "<td class='c'>—</td><td class='c'>—</td>"
            return (f"<td class='c pr'>{_num_br(_d(i['valor']) / 1000, 1)}</td>"
                    f"<td class='c'>{_seta(i, seta=False, casas=1) or '—'}</td>")
        linhas = [f"<tr><td class='nm'><b>{e(_CULT_INT.get(p, p.title()))}</b></td>{cel(vend.get(p))}{cel(emb.get(p))}</tr>"
                  for p in prods]
        partes.append(f"<section class='cartao'><h3>Estados Unidos — comércio exterior na semana<span class='h3d'>"
                      f"semana até {ref:%d/%m/%Y} · mil t</span></h3><table class='tab sint'><tr class='c2'><td>Produto</td>"
                      "<td class='c'>Vendas líquidas</td><td class='c'>Var. semanal</td><td class='c'>Embarques</td>"
                      "<td class='c'>Var. semanal</td></tr>" + "".join(linhas) + "</table></section>")
    comp = {str(i["entidade"]): i for i in lista if i["item"] == "usda.compromissos_safra" and i["entidade"]
            and i["valor"] is not None and i.get("historico")}
    figs = []
    for p in ("soja", "milho"):
        i = comp.get(p)
        if not i:
            continue
        svg, atual, ant = grafico_compromissos(i["historico"], i["data_referencia"], _INICIO_ANO_ESR[p])
        if not svg:
            continue
        txt = (f"{_CULT_INT[p]}: {_num_br(_d(round(atual / 1e6, 1)), 1)} milhões de t vendidas no ano-safra"
               + (f", {_num_br(_d(abs(round((atual / ant - 1) * 100, 1))), 1)}% "
                  f"{'acima' if atual > ant else 'abaixo'} do ano anterior na mesma semana." if ant else
                  "; ano anterior: sem dado carregado."))
        figs.append(f"<div class='mp'><figure class='mapa'><figcaption><b>{e(_CULT_INT[p])} — vendas acumuladas no "
                    f"ano-safra</b><span>Compromissos de exportação (embarcado + a embarcar), milhões de t · semana "
                    f"até {i['data_referencia']:%d/%m/%Y}</span></figcaption>{svg}</figure>{_comentario(txt)}</div>")
    if figs:
        partes.append("<div class='cult'><div class='faixa'>Estados Unidos — vendas para exportação no ano-safra"
                      f"</div><div class='mapas'>{''.join(figs)}</div></div>")
    dest = [(p, [i for i in lista if i["item"] == "usda.vendas_destino" and i["valor"] is not None
                 and str(i["entidade"] or "").startswith(p + "|")]) for p in ("soja", "milho")]
    quadros = [q for p, its in dest if its and (q := _quadro_destinos(its, p, e))]
    if quadros:
        partes.append("<div class='cult'><div class='faixa'>Estados Unidos — para onde foram as vendas no "
                      f"ano-safra</div><div class='mapas'>{''.join(quadros)}"
                      "</div><p class='fn'>Vendido = embarcado + a embarcar no ano-safra. Não informado: "
                      "vendas registradas no USDA ainda sem país declarado.</p></div>")
    ar = _blocos_argentina(lista, e)
    return "".join(ar + partes) or "<p class='leg'>Safra internacional: sem dado.</p>"


def _historico_anec(sem, ref, ano):
    """Totais publicados por produto. Semanas ISO pela data inicial, sem interpolar lacunas."""
    linhas = []
    ano_ref, numero, _ = ref.isocalendar()
    semanas = date(ano, 12, 28).isocalendar().week
    for prod, nome in _EXP_PRODUTOS:
        item = next((i for i in sem if i["entidade"] == f"{prod}|total"), None)
        if not item:
            continue
        hist = dict(item.get("historico") or [(item["data_referencia"], item["valor"])])
        por_semana = {dia.isocalendar()[:2]: _d(v) for dia, v in hist.items() if v is not None}
        anteriores = [v for (a, n), v in por_semana.items() if n == numero and a < ano_ref]
        media = sum(anteriores) / len(anteriores) if anteriores else None
        bases = [hist.get(ref - timedelta(days=7)), por_semana.get((ano_ref - 1, numero)), media]
        atual = hist.get(ref)
        comparacoes = "".join(_cel_base(v, boletim._variacao(atual, v)) for v in bases)
        qtd = len(anteriores)
        anos = f"{qtd} ano" + ("s" if qtd != 1 else "")
        valores = [por_semana.get((ano, n)) for n in range(1, semanas + 1)]
        topo = max((v for v in valores if v is not None), default=None)
        grafico = "sem dado"
        if topo is not None:
            barras = []
            for k, v in enumerate(valores):
                if v is None:
                    continue
                altura = 28 * float(v / topo) if v else 0.6
                cor = "#C9A633" if (ano, k + 1) == (ano_ref, numero) else "#286143"
                barras.append(f"<rect x='{4*k}' y='{29-altura:.2f}' width='3' height='{altura:.2f}' fill='{cor}'>"
                              f"<title>Semana {k+1} · {_num_br(v / 1000, 1)} mil t</title></rect>")
            grafico = (f"<svg width='100%' viewBox='0 0 {4*semanas} 30' role='img' aria-label='{nome} em {ano}'>"
                       + "".join(barras) + f"</svg><br>Máx. {_num_br(topo / 1000, 0)}")
        vol = _cel(_d(atual) / 1000, 0) if atual is not None else "—"
        natureza = html.escape(str(item.get("natureza") or "").lower()) if atual is not None else ""
        linhas.append(f"<tr><td class='nm'>{nome}</td><td class='c'>{grafico}</td>"
                      f"<td class='c pr'>{vol}<br>{natureza}</td>{comparacoes}<td class='c'>{anos}</td></tr>")
    if not linhas:
        return ""
    return ("<section class='cartao'><h3>Semana a semana · ANEC (mil t)</h3><table class='tab qm'>"
            f"<tr class='c2'><td>Produto</td><td class='c' style='width:30%'>{ano} · S1 a S{semanas}</td>"
            f"<td class='c'>S{numero} · {ano_ref}</td><td class='c'>Semana<br>anterior</td>"
            f"<td class='c'>S{numero} · {ano_ref-1}</td><td class='c'>Média<br>histórica</td>"
            "<td class='c'>Base</td></tr>" + "".join(linhas) +
            "</table><p class='fn'>Semana ISO do início do período. Dourado indica a semana em destaque. "
            "Escala por produto. Histórico da ANEC com embarques informados e programação projetada. "
            "Média histórica inferida da mesma semana nos anos anteriores disponíveis. Variações contra cada base.</p></section>")


def _bloco_anec(lista: list[dict], e) -> list[str]:
    """ANEC (programação de embarques: mês e semana por corredor). Saiu do Comércio Exterior semanal em 17/12
    (Comércio Exterior passou a sair com o Especial Mensal) e entra no Line-up dos Portos.
    A semana por corredor abre a seção, seguida do histórico e do mês."""
    por = {(i["item"], i["entidade"]): i for i in lista}
    anec = []
    men = [i for i in lista if i["item"] == "anec.embarque_mensal" and i["valor"] is not None]
    if men:
        ref = max(i["data_referencia"] for i in men)
        itens = [(nome, dict(por[("anec.embarque_mensal", p)])) for p, nome in _EXP_PRODUTOS + (("total", "Total"),)
                 if ("anec.embarque_mensal", p) in por
                 and por[("anec.embarque_mensal", p)]["data_referencia"] == ref]
        # A chave da comparação é a competência, mesmo se a referência histórica cair no fim do mês.
        for _, item in itens:
            hist = item.get("historico") or []
            if any(d.day != 1 for d, _ in hist):
                obs = [dict(serie=item["item"], entidade=item["entidade"], data_referencia=d.replace(day=1),
                            valor=v) for d, v in hist]
                item["comparacao"] = boletim._comparacao_mensal(
                    obs, item["item"], item["entidade"], ref.replace(day=1), 5)
        anec.append(_quadro_mensal(itens, ref, "ANEC — mês e acumulado (mil t)", e))
        naturezas = sorted({str(i["natureza"]).lower() for _, i in itens if i.get("natureza")})
        if naturezas:
            anec.append(f"<p class='fn'>Mês de referência · {e(', '.join(naturezas))}. "
                        "Acumulado inferido somente com todos os meses disponíveis.</p>")
        maior = _extremo([(_d(i["valor"]) / 1000, n) for n, i in itens if n != "Total"], True, 0)
        if maior:
            anec.append(_comentario(f"Maior volume ANEC em {_mes_ano(ref)}: {maior[1]} "
                                    f"({_num_br(maior[0], 0)} mil t)."))

    sem = [i for i in lista if i["item"] == "anec.embarque_semanal" and i["valor"] is not None]
    if sem:
        ref = max(i["data_referencia"] for i in sem)
        atual = {tuple(str(i["entidade"]).split("|", 1)): i for i in sem if i["data_referencia"] == ref}

        def soma(prod, portos):
            vs = [_d(atual[(prod, p)]["valor"]) for p in portos if (prod, p) in atual]
            return sum(vs) if vs else None

        barras = []
        dados = []
        for prod, nome in _EXP_PRODUTOS:
            tot = atual.get((prod, "total"))
            if not tot:
                continue
            cels = [soma(prod, ("santos",)), soma(prod, ("paranagua",)), soma(prod, _ARCO_NORTE)]
            total = _d(tot["valor"])
            # corredor sem dado: "Demais portos" também fica "—" (não absorve o corredor ausente)
            resto = None if any(v is None for v in cels) else total - sum(cels)
            dados.append((nome, cels + [resto if resto is not None and resto >= 0 else None], total))
        escala = max((t for _, _, t in dados), default=0) or 1
        for nome, cels, total in dados:
            seg = "".join(f"<span style='width:{float(v / escala) * 100:.1f}%;background:{cor}'></span>"
                          for v, (_, cor) in zip(cels, _COR_CORREDOR) if v)
            nums = " · ".join(f"{n} {_cel(v / 1000 if v is not None else None, 0)}"
                              for v, (n, _) in zip(cels, _COR_CORREDOR))
            barras.append(f"<tr><td class='nm'>{e(nome)}</td><td><div class='pilha'>{seg}</div>"
                          f"<div class='pn'>{nums}</div></td><td class='c pr'>{_cel(total / 1000, 0)}</td></tr>")
        naturezas = sorted({str(i["natureza"]).lower() for i in atual.values() if i.get("natureza")})
        fim = ref + timedelta(days=6)
        edicao = lista[0].get("data_edicao") or ref
        idade = (edicao - fim).days
        inicio = ref.strftime("%d/%m" if ref.year == fim.year else "%d/%m/%Y")
        historico = _historico_anec(sem, ref, edicao.year)
        if historico:
            anec.insert(0, historico)
        aviso = (f"<b>Atenção: última publicação da ANEC cobre até {fim:%d/%m} (há {idade} dias).</b> "
                 if idade > 10 else "")
        leg = "".join(f"<span><i style='background:{cor}'></i>{n}</span>" for n, cor in _COR_CORREDOR)
        anec.insert(0, f"<section class='cartao'><h3>ANEC — semana de {inicio} a {fim:%d/%m/%Y} por corredor (mil t)</h3>"
                    f"<div class='lgc'>{leg}</div><table class='crd'>" + "".join(barras) + "</table>"
                    f"<p class='fn'>{aviso}Semana · {e(', '.join(naturezas))}. Projeção = navios programados. Arco Norte = Barcarena, "
                    "Itacoatiara, Santarém, Itaqui e Santana; demais = total da ANEC menos os corredores listados."
                    "</p></section>")
    if anec:
        anec.insert(0, "<div class='faixa qp'>ANEC · Shipment Flow</div>")
        nota = "ANEC: metodologia própria, não somar ao line-up dos portos nem à Secex."
        if not any(d.year < 2026 and v is not None for i in sem + men for d, v in i.get("historico") or []):
            nota += (" ANEC publica só 2026 no site atual; comparações com anos anteriores entram "
                     "quando houver histórico carregado.")
        anec.append(f"<p class='fn'>{nota}</p>")
    return anec


def _tabela_exportacao(lista: list[dict], e) -> str:
    """Secex (pacote visual de 16/12): exportação mensal e acumulada + contribuição de cada produto à variação
    do acumulado; importação de fertilizantes (volume e preço CIF). Dado mensal: desde 17/12 sai junto com o
    Especial Mensal (dias = especial_mensal; pausado; redesenho depois dos semanais e diários). A ANEC foi para o Line-up (_bloco_anec)."""
    por = {(i["item"], i["entidade"]): i for i in lista}
    paginas = []

    sec = [i for i in lista if i["item"] == "secex.exportacao_t" and i["valor"] is not None]
    if sec:
        ref = max(i["data_referencia"] for i in sec)
        itens = [(nome, por[("secex.exportacao_t", p)]) for p, nome in _EXP_PRODUTOS
                 if ("secex.exportacao_t", p) in por and por[("secex.exportacao_t", p)]["data_referencia"] == ref]
        barras, analise = _barras_contribuicao(itens, ref, e)
        paginas.append(f"<div class='faixa'>Exportação mensal e acumulada<span class='fx-d'>Secex · {_mes_ano(ref)}"
                       " · mil t</span></div>" + _quadro_mensal(itens, ref, "Secex — volumes (mil t)", e)
                       + barras + _comentario(analise, "Análise de exportação")
                       + "<p class='fn'>Exportação do mês fechado (dado oficial). Embaixo de cada base, a "
                       "variação do período atual contra ela. Média = mesmo mês nos anos anteriores (2+ anos); "
                       "— = base ainda não coletada; acumulado só com todos os meses nos dois anos.</p>")

    fert = _importacao_fertilizantes(lista, por, e)
    if fert:
        paginas.append(fert)
    if not paginas:
        return _secao("Comércio Exterior", "🚢", ["—"], ["<tr><td>sem dado</td></tr>"])
    # Exportação e fertilizantes cabem numa página (20/12): sem quebra forçada entre os dois blocos.
    return "".join(paginas)


_FERTILIZANTES = (("ureia", "Ureia"), ("kcl", "Cloreto de potássio"), ("map", "MAP"),
                  ("nitrato_amonio", "Nitrato de amônio"), ("npk", "NPK"))
_COR_FERT = ("#286143", "#6A9A7B", "#C9A633", "#8FA5B8", "#B8C4BA")


def _importacao_fertilizantes(lista: list[dict], por: dict, e=html.escape) -> str:
    """Secex importação mensal (pacote visual): volume e preço médio CIF (US$/t) no mesmo quadro, composição do
    volume do mês entre os produtos listados e análise por regra (participação, preço contra o ano anterior)."""
    vol = [i for i in lista if i["item"] == "secex.importacao_fert_t" and i["valor"] is not None]
    cif = [i for i in lista if i["item"] == "secex.importacao_fert_cif_usd_t" and i["valor"] is not None]
    if not vol and not cif:
        return ""
    ref = max(i["data_referencia"] for i in (vol or cif))

    def do_mes(serie, p):
        i = por.get((serie, p))
        return i if i and i["valor"] is not None and i["data_referencia"] == ref else None

    volume = {nome: i for p, nome in _FERTILIZANTES if (i := do_mes("secex.importacao_fert_t", p))}
    preco = {nome: i for p, nome in _FERTILIZANTES if (i := do_mes("secex.importacao_fert_cif_usd_t", p))}
    # Linhas = união dos produtos com volume OU preço: produto só com preço CIF fica com volume "—", não some.
    linhas = [(nome, volume.get(nome) or {"valor": None, "comparacao": {}}) for _, nome in _FERTILIZANTES
              if nome in volume or nome in preco]
    itens = [(nome, i) for nome, i in linhas if nome in volume]
    partes = [f"<div class='faixa'>Importações e preço CIF<span class='fx-d'>Fertilizantes · {_mes_ano(ref)} · "
              "mil t e US$/t CIF</span></div>"]
    if linhas:
        titulo = "Fertilizantes — volume e preço no mesmo quadro" if itens else "Fertilizantes — preço CIF"
        partes.append(_quadro_mensal(linhas, ref, titulo, e, preco))
    analise = []
    total = sum((_d(i["valor"]) for _, i in itens), Decimal(0))
    if total > 0 and len(itens) > 1:
        cotas = sorted(((_d(i["valor"]) / total * 100, n) for n, i in itens), reverse=True)
        seg = "".join(f"<span style='width:{float(c):.1f}%;background:{cor}'></span>"
                      for (c, _), cor in zip(cotas, _COR_FERT))
        leg = "".join(f"<span><i style='background:{cor}'></i>{e(n)} {_num_br(c, 1)}%</span>"
                      for (c, n), cor in zip(cotas, _COR_FERT))
        partes.append(f"<section class='cartao'><h3>Composição do volume importado — {_mc(ref)}</h3>"
                      f"<div class='plw'><div class='pilha lg'>{seg}</div></div><div class='lgc'>{leg}</div></section>")
        if len(cotas) >= 3 and round(float(cotas[1][0]), 1) != round(float(cotas[2][0]), 1):
            dois = cotas[:2]
            analise.append(f"{dois[0][1]} e {dois[1][1]} somam {_num_br(dois[0][0] + dois[1][0], 1)}% do volume "
                           "entre os produtos listados.")
    vars_ = [(round(_d((i.get("comparacao") or {}).get("var_ano_anterior")), 1), n) for n, i in preco.items()
             if (i.get("comparacao") or {}).get("var_ano_anterior") is not None]
    if vars_:
        def grupo(nomes, um, varios):
            return (f"{nomes[0]} {um}" if len(nomes) == 1 else
                    f"{', '.join(nomes[:-1])} e {nomes[-1]} {varios}") if nomes else ""
        partes_ = [grupo([n for v, n in vars_ if v > 0], "em alta", "em alta"),
                   grupo([n for v, n in vars_ if v < 0], "em queda", "em queda"),
                   grupo([n for v, n in vars_ if v == 0], "estável", "estáveis")]
        analise.append("Preço CIF contra o mesmo mês do ano anterior: " + "; ".join(x for x in partes_ if x) + ".")
    partes.append(_comentario(" ".join(analise), "Análise de fertilizantes"))
    partes.append("<p class='fn'>Preço CIF = valor CIF ÷ peso importado no mês (preço médio calculado, não "
                  "cotação). Participação sobre os produtos listados.</p>")
    partes.append("<p class='nota'>Importação do mês fechado (Comex Stat, oficial). NCM: ureia 3102.10.10, KCl "
                  "3104.20.90, MAP 3105.40.00, NPK 3105.20.00, nitrato de amônio 3102.30.00. Preço CIF = valor CIF ÷ "
                  "peso líquido importado no mês: preço médio calculado, não cotação. Participação calculada sobre "
                  "os produtos listados, não sobre toda a importação de fertilizantes.</p>")
    return "".join(partes)


def _var_pct(var) -> str:
    """Variação atual contra a base, abaixo do valor-base."""
    if var is None:
        return ""
    v = _d(var)
    cls = "up" if v > 0 else "dn" if v < 0 else "nt"
    return f"<br><span class='{cls} vc'>atual {'+' if v > 0 else ''}{_num_br(v, 1)}%</span>"


def _var_curta(i: dict | None) -> str:
    v = (i or {}).get("variacao_pct")
    if v is None:
        return ""
    cls = "up" if v > 0 else "dn" if v < 0 else "nt"
    return f"<br><span class='{cls} vc'>{'+' if v > 0 else ''}{_num_br(v, 1)}%</span>"


_ACENTOS_CIDADE = {"CUIABA": "Cuiabá", "RONDONOPOLIS": "Rondonópolis", "UBERLANDIA": "Uberlândia",
                   "ARAGUAINA": "Araguaína"}


def _nome_cidade(ent: str) -> str:
    uf, _, m = ent.partition("|")
    return f"{_ACENTOS_CIDADE.get(m) or m.title()} ({uf})"


def _extremo(pares, maior: bool = True, casas: int = 1):
    """Extremo de [(valor, nome)] para os comentários por regra. Compara pelo valor arredondado como aparece no
    texto (``casas``) e devolve (valor, "A, B e C") com TODOS os empatados — nunca escolhe o primeiro da lista."""
    pares = [(v, n) for v, n in pares if v is not None]
    if not pares:
        return None
    r = lambda v: round(float(v), casas)  # noqa: E731
    alvo = (max if maior else min)(r(v) for v, _ in pares)
    sel = [(v, n) for v, n in pares if r(v) == alvo]
    nomes = list(dict.fromkeys(str(n) for _, n in sel))
    return sel[0][0], (nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1])


def _comentario(texto: str, titulo: str = "Comentário") -> str:
    """Caixa de comentário/análise do pacote visual. Só recebe texto de regra determinística e factual
    (maior variação, posição contra a média): nada de IA, nada de causa. Sem texto, sem caixa."""
    if not texto:
        return ""
    return f"<div class='coment'><b>{html.escape(titulo)}</b><p>{html.escape(texto)}</p></div>"


def _pct_txt_sinal(v) -> str:
    v = _d(v)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{_num_br(abs(v), 1)}%"


def _graficos_diesel(curvas: dict, hoje: date) -> str:
    blocos, leg = [], ""
    for serie, ent, titulo in GRAFICOS_DIESEL:
        semanal = curvas.get((serie, ent)) or {}
        # 340 x 150: na meia coluna do A4 o texto do eixo fica com ~8 pt (mínimo do pacote: 7,5 pt).
        # Uma legenda só, embaixo dos 4 gráficos (as 4 seriam iguais e empurravam o relatório para a 2ª página)
        r = grafico_rios.svg(grafico_rios.diaria(semanal, max_gap=35), hoje, passos=(0.05, 0.1, 0.2, 0.25, 0.5, 1.0),
                             casas=2, origem="pesquisa ANP", aria=f"Diesel S-10 em {titulo}", largura=340, altura=150,
                             rotulo_faixa="Faixa da semana", separar_legenda=True)
        if r and r[0]:
            g, leg = r[0], leg or r[1]
            blocos.append(f"<div class='mp' style='break-inside:avoid'><h4 class='sub'>{html.escape(titulo)}</h4>"
                          f"{g}</div>")
    if not blocos:
        return ""
    pares = ["<div class='mapas'>" + "".join(blocos[k:k + 2]) + "</div>" for k in range(0, len(blocos), 2)]
    return ("<div class='faixa'>Evolução do S-10 · R$/L</div>" + "".join(pares) + leg
            + "<p class='fn'>Preço médio semanal de revenda (ANP), ligado entre semanas para o desenho. Faixa, "
              "média, mínima e máxima: mesmas semanas dos anos anteriores (pesquisa por revenda desde 2023).</p>")


def _comentario_diesel(por: dict, ufs: list[str], cidades: list[str]) -> str:
    """Regra: S-10 de MT na semana e o polo com a maior alta e a maior queda do S-10 (só fatos da tabela)."""
    frases = []
    mt = por.get(("anp.diesel_s10", "MT")) or {}
    if mt.get("valor") is not None and mt.get("variacao_pct") is not None:
        frases.append(f"S-10 em Mato Grosso: R$ {_num_br(_d(mt['valor']), 2)}/L, "
                      f"{_pct_txt_sinal(mt['variacao_pct'])} na semana.")
    var = [(_d(i["variacao_pct"]), c) for c in cidades
           if (i := por.get(("anp.diesel_s10_cidade", c))) and i.get("variacao_pct") is not None]
    if len(var) >= 2:
        var = [(v, _nome_cidade(c)) for v, c in var]
        hi, lo = _extremo(var, True, 1), _extremo(var, False, 1)
        if round(hi[0], 1) > 0:
            frases.append(f"Maior alta entre os polos: {hi[1]}, {_pct_txt_sinal(hi[0])}.")
        if round(lo[0], 1) < 0:
            frases.append(f"Maior queda: {lo[1]}, {_pct_txt_sinal(lo[0])}.")
    return " ".join(frases)


def _tabela_combustiveis(lista: list[dict], e) -> str:
    """Diesel (pacote visual de 16/12, 1 página): Estados e Polos do agronegócio com cabeçalho em dois níveis
    (S-10 e S-500, cada um com Preço e Var. %), números centralizados, comentário por regra e 4 gráficos S-10."""
    por = {(i["item"], i["entidade"]): i for i in lista}

    def linhas_de(series, ents, nome):
        out = []
        for ent in ents:
            cels = []
            for serie in series:
                i = por.get((serie, ent)) or {}
                v, var = i.get("valor"), i.get("variacao_pct")
                cels.append("<td class='c pr'>" + ("—" if v is None else _num_br(_d(v), 2)) + "</td>")
                cls = "" if var is None else " up" if var > 0 else " dn" if var < 0 else " nt"
                cels.append(f"<td class='c{cls}'>" + ("—" if var is None else _pct_txt_sinal(var)) + "</td>")
            out.append(f"<tr><td>{e(nome(ent))}</td>{''.join(cels)}</tr>")
        return out

    def quadro(titulo, linhas):
        return (f"<section class='cartao diesel'><h3>{titulo}</h3><table class='tab dsl'>"
                "<tr class='c2 n1'><td></td><td colspan='2' class='c'>S-10</td><td colspan='2' class='c'>S-500</td></tr>"
                "<tr class='c2'><td>Localidade</td><td class='c'>Preço</td><td class='c'>Var. %</td>"
                "<td class='c'>Preço</td><td class='c'>Var. %</td></tr>" + "".join(linhas) + "</table></section>")

    uf_series, cid_series = ("anp.diesel_s10", "anp.diesel_s500"), ("anp.diesel_s10_cidade", "anp.diesel_s500_cidade")
    ufs = sorted({i["entidade"] for i in lista if i["item"] in uf_series and i["entidade"]},
                 key=lambda u: (u != "MT", u == "BR", u))
    cidades = sorted({i["entidade"] for i in lista if i["item"] in cid_series and i["entidade"]},
                     key=lambda c: (not c.startswith("MT|"), c))
    ref = max((i["data_referencia"] for i in lista if i["data_referencia"]), default=None)
    curvas = next((i.get("curvas_diesel") for i in lista if i.get("curvas_diesel")), None)
    resto = [i for i in lista if i["item"] not in uf_series + cid_series]
    estados = quadro("Estados", linhas_de(uf_series, ufs, lambda u: "Brasil" if u == "BR" else u)
                     or ["<tr><td colspan='5'>sem dado</td></tr>"])
    coment = _comentario(_comentario_diesel(por, ufs, cidades))
    polos = quadro("Polos do agronegócio", linhas_de(cid_series, cidades, _nome_cidade)) if cidades else ""
    topo = ("<div class='faixa'>Preços por estado e município<span class='fx-d'>R$/L · Var. % contra a semana "
            "anterior</span></div>")
    corpo = (f"<div class='cols dsl'><div class='col'>{estados}{coment}</div><div class='col'>{polos}</div></div>"
             if polos else estados + coment)
    return (topo + corpo + (_graficos_diesel(curvas, ref or date.today()) if curvas else "")
            + (_cartao("Outros", "⛽", resto, e, por_entidade=True) if resto else ""))




def _mil(v) -> str:
    return _num_br(_d(v) / 1000, 0)


def _linha_fluxo(i: dict, e, cls: str = "") -> str:
    """Produto (+ 3 principais origens/destinos em mil t) | mil t | vs ano anterior | vs mês anterior."""
    det = i.get("detalhe") or {}
    c = i.get("comparacao") or {}
    top = [f"{e(str(p.get('nome', '?')))} {_mil(p['t'])}" for p in (det.get("principais") or [])
           if isinstance(p, dict) and p.get("t") is not None and _d(p["t"]) >= 1000][:3]
    sub = f"<br><span class='ref qb'>{' · '.join(top)}</span>" if top else ""
    return (f"<tr{cls}><td>{e(str(det.get('produto') or i.get('entidade')))}{sub}</td>"
            f"<td class='v'>{_mil(i['valor'])}</td>"
            f"{_pct_fluxo(c.get('var_ano_anterior'), c.get('ano_anterior'))}"
            f"{_pct_fluxo(c.get('var_mes_anterior'), c.get('mes_anterior'))}</tr>")


def _pct_fluxo(var, base) -> str:
    """Mesma ordem do Comércio Exterior: base (mil t) em cima, variação embaixo. Base abaixo de 1 mil t
    (terminal novo, rota esporádica) não gera % comparável."""
    if base is not None and _d(base) < 1000:
        return "<td class='v'><span class='ref'>base &lt;1</span></td>"
    return _cel_base(base, var).replace("<td class='c'>", "<td class='v'>", 1)  # alinhado ao cabeçalho


def _nome_hub(hub: str, det: dict) -> str:
    """Nome do terminal/porto de chegada: detalhe.nome; sem ele, a tabela com acento do recorte (nunca a chave
    crua, tipo SANTOS_GUARUJA)."""
    from nivon.fontes.antt_mdfe import DESTINOS_BOLETIM
    if det.get("nome"):
        return str(det["nome"])
    if hub in DESTINOS_BOLETIM:
        nome, uf = DESTINOS_BOLETIM[hub][:2]
        return f"{nome} ({uf})"
    return " ".join(p if k and p in _MINUSCULAS else p.capitalize() for k, p in enumerate(hub.split("_")) if p)


def _tabela_fluxo(lista: list[dict], e) -> str:
    """ANTT MDF-e: chegadas rodoviárias em cada terminal/porto por produto, saídas de MT por produto e
    fertilizantes saindo de Rondonópolis, Sorriso, Sinop e Itaituba por destino."""
    from nivon.terminal.boletim import _mes
    validos = [i for i in lista if i["valor"] is not None and i["data_referencia"]]
    if not validos:
        return _secao("Fluxo rodoviário (MDF-e)", "🚛", ["—"], ["<tr><td>sem dado</td></tr>"])
    ref = max(i["data_referencia"] for i in validos)
    do_mes = [i for i in validos if i["data_referencia"] == ref and _d(i["valor"]) >= 1000]
    cab = lambda primeira: [primeira, "Mil t", _mc(ref.replace(year=ref.year - 1)), _mc(_mes(ref, 1))]  # noqa: E731
    partes = []

    from nivon.fontes.antt_mdfe import DESTINOS_BOLETIM, ORIGENS_FERT, UFS_ORIGEM
    saidas = [i for i in do_mes if i["item"] == "antt_mdfe.saida_t" and ">" not in str(i["entidade"])]
    internas = {str(i["entidade"]): i for i in validos if i["item"] == "antt_mdfe.saida_t"
                and i["data_referencia"] == ref and ">" in str(i["entidade"])}
    linhas, barras, frases = [], [], []
    a_ant, m_ant = _mc(ref.replace(year=ref.year - 1)), _mc(_mes(ref, 1))
    for uf in UFS_ORIGEM:
        doo = sorted((i for i in saidas if str(i["entidade"]).startswith(f"{uf}|")), key=lambda i: -_d(i["valor"]))
        if len(UFS_ORIGEM) > 1 and doo:
            linhas.append(f"<tr class='tot'><td colspan='6'>Origem {uf}</td></tr>")
        for i in doo:
            c = i.get("comparacao") or {}
            det = i.get("detalhe") or {}
            top = [f"{e(str(p.get('nome', '?')))} {_mil(p['t'])}" for p in (det.get("principais") or [])
                   if isinstance(p, dict) and p.get("t") is not None and _d(p["t"]) >= 1000][:3]
            sub = f"<br><span class='ref'>{' · '.join(top)}</span>" if top else ""
            nome = str(det.get("produto") or i.get("entidade"))
            var = lambda k, b: (_var_frete(i["valor"], c.get(b))[0]  # noqa: E731
                                if c.get(b) is not None and _d(c[b]) >= 1000 else "<td class='c'>—</td>")
            linhas.append(f"<tr><td class='nm'><b>{e(nome)}</b>{sub}</td><td class='c pr'>{_mil(i['valor'])}</td>"
                          f"<td class='c'>{_mil(c['ano_anterior']) if c.get('ano_anterior') is not None else '—'}</td>"
                          f"<td class='c'>{_mil(c['mes_anterior']) if c.get('mes_anterior') is not None else '—'}</td>"
                          f"{var('var_ano_anterior', 'ano_anterior')}{var('var_mes_anterior', 'mes_anterior')}</tr>")
            ncm = str(i["entidade"]).split("|", 1)[1] if "|" in str(i["entidade"]) else ""
            dentro = internas.get(f"{uf}>{uf}|{ncm}")
            if dentro and _d(i["valor"]):
                pct = float(_d(dentro["valor"]) / _d(i["valor"]) * 100)
                barras.append((e(nome), [(pct / 100, "#286143", ""), ], f"<b>{_num_br(_d(round(pct, 1)), 1)}%</b>"))
                frases.append(f"{nome.lower()} {_num_br(_d(round(pct, 1)), 1)}%")
        maior = _extremo([(_d(i["valor"]) / 1000, (i.get("detalhe") or {}).get("produto") or i["entidade"])
                          for i in doo], True, 0)
        if maior:
            frases.insert(0, f"Maior volume com origem em {uf}: {maior[1]} ({_num_br(maior[0], 0)} mil t).")
    if linhas:
        partes.append(f"<div class='faixa'>Movimentação mensal<span class='fx-d'>MDF-e · origem "
                      f"{', '.join(UFS_ORIGEM)} · {_mes_ano(ref)} · mil t</span></div>"
                      "<section class='cartao'><h3>Volume por produto — mil t</h3><table class='tab flx'>"
                      f"<tr class='c2'><td>Produto (principais UFs de destino)</td><td class='c'>{_mc(ref)}</td>"
                      f"<td class='c'>{a_ant}</td><td class='c'>{m_ant}</td><td class='c'>Var. anual</td>"
                      "<td class='c'>Var. mensal</td></tr>" + "".join(linhas) + "</table>"
                      # explicação da tabela (não é nota de fonte): fica no cartão e sai no PDF
                      "<p class='sub2'>Toneladas com origem no estado, todas as UFs de destino (inclui dentro do "
                      "próprio estado). Embaixo do produto: principais UFs de destino em mil t.</p></section>")
    if barras:
        uf0 = UFS_ORIGEM[0]
        partes.append(f"<section class='cartao'><h3>Destino dentro de {uf0} (% do volume do produto)</h3>"
                      + _barras_h(barras, trilho=True) + "</section>")
        frases[1:] = [f"Destino dentro de {uf0}: " + ", ".join(frases[1:]) + "."] if len(frases) > 1 else []
    partes.append(_comentario(" ".join(frases), "Análise de fluxo"))

    hubs: dict[str, list[dict]] = {}
    for i in do_mes:
        if i["item"] == "antt_mdfe.chegada_t":
            hubs.setdefault(str(i["entidade"]).split("|")[0], []).append(i)
    for hub in [h for h in DESTINOS_BOLETIM if h in hubs] + [h for h in hubs if h not in DESTINOS_BOLETIM]:
        itens = sorted(hubs[hub], key=lambda i: -_d(i["valor"]))
        nome = _nome_hub(hub, itens[0].get("detalhe") or {})
        total = sum(_d(i["valor"]) for i in itens)
        partes.append(_secao(f"{e(nome)} — chegadas {_mes_ano(ref)}: {_mil(total)} mil t", "📍",
                             cab("Produto (principais origens)"), [_linha_fluxo(i, e) for i in itens], ""))
    fert: dict[str, list[dict]] = {}
    for i in do_mes:
        if i["item"] == "antt_mdfe.fertilizante_t":
            fert.setdefault(str(i["entidade"]).split("|")[0], []).append(i)
    for cod in [str(c) for c in ORIGENS_FERT if str(c) in fert]:
        itens = sorted(fert[cod], key=lambda i: -_d(i["valor"]))
        total = sum(_d(i["valor"]) for i in itens)
        partes.append(_secao(f"Fertilizantes saindo de {e(ORIGENS_FERT[int(cod)])} — {_mes_ano(ref)}: "
                             f"{_mil(total)} mil t", "🧪", cab("Tipo (principais destinos)"),
                             [_linha_fluxo(i, e) for i in itens], ""))
    partes.append(f"<p class='nota'>Fonte: ANTT, Painel de Movimentação de Cargas (MDF-e + RNTRC), toneladas "
                  f"declaradas no MDF-e, origem em MT; soja, milho, farelo, óleo de soja e etanol (NCM 2207, todo "
                  f"álcool etílico). Fertilizantes: NCM 3102 a 3105 saindo de Rondonópolis, Sorriso, Sinop e "
                  f"Itaituba, para qualquer destino. É piso: não cobre produtor rural "
                  f"com nota própria, MEI e carga sem NCM. O mês mais recente ({_mc(ref)}) ainda pode ser "
                  f"completado pela ANTT.</p>"
                  f"<p class='sub2'>Chegadas e fertilizantes: em cada mês de comparação, a base em mil t em cima e "
                  f"a variação embaixo. Só produtos com 1 mil t ou mais no mês; “base &lt;1” = comparação com menos "
                  f"de 1 mil t. O mês mais recente ({_mc(ref)}) ainda pode ser completado pela ANTT.</p>")
    return "".join(partes)


def _rotas_frete():
    from nivon.nucleo import referencias
    grupos = {}
    for chave in referencias.fretes()["rotas_prioritarias"]["entidades_semanais"]:
        grupos.setdefault(chave.split("|")[1], []).append(chave)
    return [rota for grupo in grupos.values() for rota in grupo]


def _rota_frete(entidade):
    from nivon.carga.fretes_informados import ROTAS_IMEA
    if entidade in ROTAS_IMEA:
        return "|".join(ROTAS_IMEA[entidade])
    if entidade and entidade.startswith("imea_campo_novo_do_parecis_"):
        destino = entidade.removeprefix("imea_campo_novo_do_parecis_")
        return "campo_novo_do_parecis|" + ("santos_guaruja" if destino == "santos" else destino)


def _inicio_frete(d):
    return d - timedelta(days=d.weekday() + 7)


def atualizar_fretes(itens, obs, d, dados, frescas):
    """Mantém a contingência por rota e a natureza de cada publicação da visão."""
    serie = "imea.frete_graos"
    rotas = _rotas_frete()
    grupos = {}
    for o in obs:
        if (o["serie"] == serie and o["data_referencia"] <= d and o.get("situacao", "VALIDO") == "VALIDO"
                and _rota_frete(o.get("entidade")) in rotas):
            grupos.setdefault(o["entidade"], []).append(o)
    itens[:] = [i for i in itens if i["item"] != SERIE_SEMANAL]
    inicio = _inicio_frete(d)
    cotadas = set()
    if grupos:
        itens[:] = [i for i in itens if i["item"] != serie]
    for entidade, grupo in grupos.items():
        validas = boletim._validas(grupo, serie, d)
        ultima = max((o["data_referencia"] for o in validas), default=None)
        ok = frescas if ultima and (d - ultima).days <= 10 else frescas - {"imea"}
        item = next(i for i in boletim.montar(d, grupo, fontes_ok_hoje=ok, dados=dados, modulos=["fretes"])
                    if i["item"] == serie)
        # O histórico genérico descarta nulos, mas uma publicação nula substitui a anterior da semana.
        item["entidade"] = entidade
        item["historico"] = [(o["data_referencia"], _d(o["valor"])) for o in grupo]
        item["naturezas"] = {o["data_referencia"]: o.get("natureza") for o in grupo}
        itens.append(item)
        if _semanas_frete(item, inicio + timedelta(days=6)).get(inicio.isocalendar()[:2]) is not None:
            cotadas.add(_rota_frete(entidade))
    faltam = [rota for rota in rotas if rota not in cotadas]
    if faltam:
        print(json.dumps({"aviso": "PEDIR_FRETE_AO_BRUNO", "semana": inicio.strftime("%G-W%V"), "rotas": faltam}))


def _semanas_frete(item, fim):
    historico = item.get("historico") or [(item.get("data_referencia"), item.get("valor"))]
    return {dia.isocalendar()[:2]: _d(valor) for dia, valor in sorted(historico, key=lambda p: p[0])
            if dia and dia <= fim}


def _curva_frete(pontos):
    """Bézier em passos semanais iguais. A menor inclinação adjacente limita os controles ao intervalo."""
    def tangente(delta, dy):
        return math.copysign(min(abs(delta), abs(dy)), dy) / 3 if delta * dy > 0 else 0

    caminho = []
    anterior = None
    for i, ponto in enumerate(pontos):
        if ponto is None:
            anterior = None
            continue
        x, y = ponto
        if anterior is None:
            caminho.append(f"M{x:.2f} {y:.2f}")
        else:
            x0, y0 = anterior
            dx, dy = (x - x0) / 3, y - y0
            antes = pontos[i - 2] if i >= 2 else None
            depois = pontos[i + 1] if i + 1 < len(pontos) else None
            t0 = tangente(y0 - antes[1] if antes else dy, dy)
            t1 = tangente(depois[1] - y if depois else dy, dy)
            caminho.append(f"C{x0+dx:.2f} {y0+t0:.2f} {x-dx:.2f} {y-t1:.2f} {x:.2f} {y:.2f}")
        anterior = ponto
    return " ".join(caminho)


COR_SAZONAL = (("ant", "#507E9F", 1.4), ("media", "#C9A633", 1.4), ("atual", "#286143", 2.6))


def _passo_eixo(lo: float, hi: float, n: int = 4) -> float:
    bruto = (hi - lo) / n or 1
    mag = 10 ** math.floor(math.log10(bruto))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= bruto)


def _periodo_anos(anos) -> str:
    """{2022, 2023, 2025} -> '2022–2023, 2025' (só os anos que de fato entram na conta)."""
    anos = sorted(set(anos))
    if not anos:
        return ""
    trechos, ini = [], anos[0]
    for a, b in zip(anos, anos[1:] + [None]):
        if b != a + 1:
            trechos.append(str(ini) if ini == a else f"{ini}–{a}")
            ini = b
    return ", ".join(trechos)


def _series_frete(semanas, ano, anos_usados):
    linhas = {"ant": {}, "atual": {}, "media": {}}
    historico = {}
    for (a, m), valor in semanas.items():
        if valor is None:
            continue
        if a in (ano, ano - 1):
            linhas["atual" if a == ano else "ant"][m] = valor
        if a < ano:
            historico.setdefault(m, {})[a] = valor
    for m, base in historico.items():
        if len(base) >= 2:
            linhas["media"][m] = sum(base.values()) / len(base)
            anos_usados.update(base)
    return linhas


def grafico_sazonal(linhas, ano, numero, aria):
    """Curvas semanais com ponto isolado nas semanas sem vizinhas."""
    valores = [float(v) for linha in linhas.values() for v in linha.values()]
    if not valores:
        return f"<div class='vazio' role='img' aria-label='{aria}'>Sem dados semanais</div>"
    passo = max(1, _passo_eixo(min(valores), max(valores)))
    lo, hi = math.floor(min(valores) / passo) * passo, math.ceil(max(valores) / passo) * passo
    if hi == lo:
        hi += passo
    W, H, L, R, T, B = 340, 181, 36, 43, 10, 160
    x = lambda m: L + (m - 1) * (W - L - R) / 52  # noqa: E731
    y = lambda v: B - (float(v) - lo) * (B - T) / (hi - lo)  # noqa: E731
    t = f"{_SVG_TXT} font-size='11' fill='#52695d'"
    g = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' "
         f"role='img' aria-label='{aria}'>"]
    v = lo
    while v <= hi + 1e-9:
        g.append(f"<line x1='{L}' x2='{W - R}' y1='{y(v):.1f}' y2='{y(v):.1f}' stroke='#dfe8e1'/>"
                 f"<text x='{L - 5}' y='{y(v) + 4:.1f}' text-anchor='end' {t}>{_num_br(v, 0)}</text>")
        v += passo
    for mes in range(1, 13, 2):
        semana = date(ano, mes, 7).isocalendar().week
        g.append(f"<text x='{x(semana):.1f}' y='{H - 5}' {t}>{_MESES[mes-1].lower()}</text>")
    for chave, cor, larg in COR_SAZONAL:
        ln = linhas[chave]
        if not ln:
            continue
        pts = [(x(m), y(ln[m])) if m in ln else None for m in range(1, 54)]
        tracejado = " stroke-dasharray='5 3'" if chave == "media" else ""
        g.append(f"<path d='{_curva_frete(pts)}' fill='none' stroke='{cor}' stroke-width='{larg}' "
                 f"stroke-linejoin='round'{tracejado}/>")
        for m in ln:
            if m - 1 not in ln and m + 1 not in ln:
                g.append(f"<circle cx='{x(m):.1f}' cy='{y(ln[m]):.1f}' r='2' fill='{cor}'/>")
        if chave == "atual" and numero in ln:
            py = y(ln[numero])
            g.append(f"<circle cx='{x(numero):.1f}' cy='{py:.1f}' r='3.5' fill='white' stroke='{cor}' stroke-width='2'/>"
                     f"<text x='{W-3}' y='{py+4:.1f}' text-anchor='end' {_SVG_TXT} font-size='11' "
                     f"font-weight='bold' fill='{cor}'>{_num_br(ln[numero], 0)}</text>")
    return "".join(g) + "</svg>"


def _manchete_fretes(cotacoes):
    if not cotacoes:
        return "Sem cotação na semana"
    comparaveis = [(v, nome) for v, nome in cotacoes if v is not None]
    n = len(comparaveis)
    if not n:
        return "Sem comparação semanal disponível"
    altas = sum(v > 0 for v, _ in comparaveis)
    quedas = sum(v < 0 for v, _ in comparaveis)
    total = "1 rota" if n == 1 else f"{n} rotas"
    if not altas and not quedas:
        return f"Frete estável em {total}"
    if altas == quedas:
        inicio = "1 rota sobe e 1 cai" if altas == 1 else f"{altas} rotas sobem e {quedas} caem"
        v, nome = max(comparaveis, key=lambda p: abs(p[0]))
        fim = "tem a maior alta" if v > 0 else "tem a maior queda"
    else:
        alta = altas > quedas
        _, nome = (max if alta else min)(comparaveis, key=lambda p: p[0])
        quantas = total if n == 1 else f"{max(altas, quedas)} das {total}"
        inicio = f"Frete {'sobe' if alta else 'cai'} em {quantas}"
        fim = "puxa a alta" if alta else "puxa a queda"
    classe = " class='longa'" if len(nome) + len(fim) > 39 else ""
    return f"{inicio};<br><span{classe}>{nome}</span> {fim}"


def _cor_frete(v):
    if not v:
        return "#52695d"
    return "#197440" if v > 0 else "#bd3038"


def _variacao_frete(v, barra=False):
    if v is None:
        return "—"
    cor = _cor_frete(v)
    sinal = "▲ " if v > 0 else "▼ " if v < 0 else ""
    texto = _pct_txt_sinal(v) if v or barra else "estável"
    saida = f"<b style='color:{cor}'>{sinal}{texto}</b>"
    if barra:
        largura = min(50, abs(v) * 10)
        inicio = 50 if v >= 0 else 50 - largura
        saida += f"<div class='barra'><i style='background:{cor};left:{inicio}%;width:{largura}%'></i></div>"
    return saida


_COORD_FRETE = {"campo_novo_do_parecis": (-13.66, -57.89), "sorriso": (-12.54, -55.72),
                "sinop": (-11.86, -55.51), "sapezal": (-13.54, -58.81), "rondonopolis": (-16.47, -54.64),
                "paranagua": (-25.52, -48.51), "santos_guaruja": (-23.96, -46.33),
                "itaituba": (-4.27, -55.98), "porto_velho": (-8.76, -63.90)}


def _mapa_fretes(rotas):
    # Recorte da malha em coordenadas do SVG de 430 x 386.
    x0, y0 = mapa_br.projetar(-1.6, -67.8)
    k = 1.46
    pontos = {nome: ((x - x0)*k, (y - y0)*k) for nome, coords in _COORD_FRETE.items()
              for x, y in [mapa_br.projetar(*coords)]}
    g = ["<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 430 386' width='430' height='386' "
         "role='img' aria-label='Rotas prioritárias de frete da semana'>",
         f"<g transform='scale({k}) translate({-x0} {-y0})'>"]
    g.extend(f"<path d='{d}' fill='{'#cfe1d3' if uf == 'MT' else '#edf0e9'}' stroke='white' stroke-width='.8'/>"
             for uf, d in mapa_br.CONTORNO.items())
    g.append("</g>")
    etiquetas = {"porto_velho": (55, 59), "itaituba": (237, 43), "rondonopolis": (274, 222),
                 "santos_guaruja": (357, 298), "paranagua": (201, 359)}
    destinos = {}
    for origem, dest, nome, v in rotas:
        x, y = pontos[origem]
        a, b = pontos[dest]
        curva = -.12 if origem == "campo_novo_do_parecis" else .12
        g.append(f"<path d='M{x:.1f} {y:.1f} Q{(x+a)/2+curva*(b-y):.1f} {(y+b)/2-curva*(a-x):.1f} "
                 f"{a:.1f} {b:.1f}' fill='none' stroke='{_cor_frete(v)}' stroke-width='1.8' stroke-dasharray='5 3'/>")
        destinos.setdefault((dest, nome), []).append(v)
    t = f"{_SVG_TXT} font-size='11' font-weight='bold' fill='#20332a'"
    for origem, nome, dx, dy in [("sinop", "Sinop", 7, 0), ("sorriso", "Sorriso", 8, 10),
                                  ("sapezal", "Sapezal", -6, 2), ("campo_novo_do_parecis", "C. N. Parecis", -6, 14)]:
        x, y = pontos[origem]
        g.append(f"<circle cx='{x}' cy='{y}' r='3.4' fill='#20332a'/>"
                 f"<text x='{x+dx}' y='{y+dy}' text-anchor='{'end' if dx < 0 else 'start'}' {t}>{nome}</text>")
    for (dest, nome), variacoes in destinos.items():
        x, y = pontos[dest]
        a, b = etiquetas[dest]
        largura = 134 if len(variacoes) > 1 else 96
        texto = " / ".join(f"<tspan fill='{_cor_frete(v)}'>{_pct_txt_sinal(v) if v is not None else '—'}</tspan>"
                           for v in variacoes)
        g.append(f"<circle cx='{x}' cy='{y}' r='5' fill='white' stroke='#20332a' stroke-width='2'/>"
                 f"<circle cx='{x}' cy='{y}' r='2' fill='#20332a'/>"
                 f"<rect x='{a-largura/2}' y='{b-16}' width='{largura}' height='33' rx='9' fill='white' stroke='#20332a'/>"
                 f"<text x='{a}' y='{b-3}' text-anchor='middle' {t}>{nome}</text>"
                 f"<text x='{a}' y='{b+11}' text-anchor='middle' {t}>{texto}</text>")
    return "".join(g) + "</svg>"


def _var_frete(atual, base) -> tuple[str, Decimal | None]:
    """(célula, variação) do frete atual contra uma base; sem atual ou sem base: "—" (nunca zero)."""
    if atual is None or base is None or not base:
        return "<td class='c'>—</td>", None
    var = boletim._variacao(atual, base)
    if var is None:
        return "<td class='c'>—</td>", None
    cls = "up" if var > 0 else "dn" if var < 0 else "nt"
    return f"<td class='c {cls}'>{_pct_txt_sinal(var)}</td>", var


_CSS_FRETES = """
@page{size:A4;margin:61px 0 40px;background:#f1f7f2;
 @bottom-right{content:counter(page) "/" counter(pages);padding-right:38px;
 font: bold 11px 'DejaVu Sans';color:#52695d}}
body{margin:0;background:#f1f7f2}
@media print{body{background:none}header{position:fixed;top:-61px;left:0;right:0}nav{display:none}}
header{padding:0 38px;background:#153d2b;color:white;border-bottom:4px solid #c9a633;
 height:57px;line-height:57px;font:14px/57px 'DejaVu Sans'}
header strong{font-size:22px;letter-spacing:2px;margin-right:12px}
header b{float:right;color:#ffeaa5;border:1px solid #c9a633;border-radius:20px;
 font:bold 13px/27px 'DejaVu Sans';padding:0 13px;margin-top:14px}
nav{padding:6px 38px;font:14px sans-serif}
.frt{font:13px/1.2 'DejaVu Sans',sans-serif;color:#20332a;width:718px;margin:auto;padding-top:18px}
.frt h1,.frt h2,.frt h3,.frt p{margin:0}
.frt h1{font-size:30px;line-height:1.14;letter-spacing:-.6px}
.frt h1 span{color:#256143}.frt h1 .longa{font-size:25px}
.frt p,.frt small,.frt aside{color:#52695d;font-size:12px}
.frt p{margin:6px 0 9px}
.frt .painel,.frt .graficos{display:grid;grid-template-columns:430px 274px;gap:14px}
.frt article,.frt .quadro,.frt figure{border:1px solid #d7e4da;border-radius:12px;background:white}
.frt article{padding:9px 13px;margin:11px 0}
.frt article strong{font-size:25px;display:block;color:#20332a}
.frt aside p{font-size:11px;line-height:1.35;margin-top:15px}
.frt h3{font-size:20px;margin:14px 0 8px}
.frt h3 small,.frt td small{font-weight:400}
.frt .quadro{padding:6px 13px}
.frt table{width:100%;border-collapse:collapse;text-align:right;table-layout:fixed}
.frt th{font-size:10.5px;color:#52695d;text-transform:uppercase;border-bottom:2px solid #286143}
.frt th,.frt td{padding:0 4px 0 0;height:45px}
.frt th:first-child,.frt td:first-child{text-align:left;padding-left:4px;width:21%}
.frt th:nth-child(2){width:15%}.frt th:nth-child(3){width:14%}
.frt td{font-weight:bold;text-align:right}.frt .up{color:#197440}.frt .dn{color:#bd3038}.frt .nt{color:#52695d}
.frt td:first-child{font-size:12px;font-weight:400;color:#52695d}
.frt td:first-child b{font-size:13px;color:#20332a}
.frt td:nth-child(2){font-size:15px}
.frt tr.fio td{border-top:1px solid #cfe1d3}
.frt .barra{height:4px;background:#e5ede7;margin:5px 0 0 auto;width:75px;border-radius:3px}
.frt .barra:before{content:"";display:block;position:relative;left:50%;top:-1px;height:6px;border-left:1px solid #52695d}
.frt .barra i{display:block;height:4px;position:relative;top:-6px;border-radius:3px}
.frt.ano{break-before:page}
.frt h2{font-size:27px}
.frt .legenda{color:#52695d;font-size:12px;margin-bottom:9px}
.frt .legenda i{display:inline-block;width:20px;margin:0 5px 2px 12px}
.frt .legenda i:first-child{margin-left:0}
.frt .graficos{grid-template-columns:354px 354px;gap:10px}
.frt figure{margin:0;height:211px;break-inside:avoid}
.frt figcaption{font-size:11.5px;font-weight:bold;margin:8px 9px 2px;display:flex;flex-direction:row-reverse;justify-content:space-between}
.frt figcaption b{white-space:nowrap}
.frt figure svg{display:block;width:344px;height:183px;margin:auto}
.frt .vazio{text-align:center;line-height:180px;color:#52695d}
"""


def _cartoes_fretes(cotacoes, anuais, ano):
    partes = []
    for tipo, sinal in (("alta", 1), ("queda", -1)):
        grupo = [(v, nome) for v, nome in cotacoes if v is not None and v * sinal > 0]
        if grupo:
            v, nome = max(grupo, key=lambda p: p[0] * sinal)
            rotulo = "única" if len(grupo) == 1 else "maior"
            partes.append(f"<article><strong style='color:{_cor_frete(v)}'>{_pct_txt_sinal(v)}</strong>"
                          f"{rotulo} {tipo}: {nome}</article>")
        else:
            partes.append(f"<article><strong>Sem {tipo}</strong>nas rotas comparáveis</article>")
    placar = f"{sum(v > 0 for v in anuais)} de {len(anuais)}" if anuais else "—"
    partes.append(f"<article><strong>{placar}</strong>rotas acima da mesma semana de {ano-1}</article>")
    partes.append("<p>No mapa, o primeiro percentual é de Sorriso e o segundo, de Campo Novo do Parecis. "
                  "As linhas ligam origem e destino, sem indicar o traçado da estrada.</p>")
    return "".join(partes)


def _tabela_fretes(lista: list[dict], e) -> str:
    from nivon.carga.fretes_informados import ORIGENS
    inicio = _inicio_frete(lista[0]["data_edicao"])
    fim = inicio + timedelta(days=6)
    ano, numero, _ = inicio.isocalendar()
    anterior = (inicio - timedelta(days=7)).isocalendar()[:2]
    itens = {_rota_frete(i.get("entidade")): i for i in lista if i["item"] == "imea.frete_graos"}
    linhas, mapa, cotacoes, anuais, graficos = [], [], [], [], []
    anos = set()
    for chave in _rotas_frete():
        origem, dest = chave.split("|")
        nome_o = e(ORIGENS.get(origem, "C. Novo do Parecis"))
        nome_d = e({"santos_guaruja": "Santos", "itaituba": "Miritituba", "rondonopolis": "Rondonópolis",
                    "paranagua": "Paranaguá", "porto_velho": "Porto Velho"}[dest])
        nome = f"{nome_o} → {nome_d}"
        item = itens.get(chave, {})
        semanas = _semanas_frete(item, fim)
        series = _series_frete(semanas, ano, anos)
        atual = series["atual"].get(numero)
        ant = series["ant"].get(numero)
        media = series["media"].get(numero)
        semanal = boletim._variacao(atual, semanas.get(anterior))
        c_anual, anual = _var_frete(atual, ant)
        if anual is not None:
            anuais.append(anual)
        preco = "<small>sem cotação</small>"
        if atual is not None:
            cotacoes.append((semanal, nome))
            naturezas = item.get("naturezas", {})
            dia = max((d for d in naturezas if inicio <= d <= fim), default=None)
            natureza = naturezas.get(dia, item.get("natureza"))
            preco = "R$ " + _num_br(atual, 2 if atual % 1 else 0)
            if natureza == "ESTIMADO":
                preco += " <small>est.</small>"
        fio = " class='fio'" if mapa and mapa[-1][1] != dest else ""
        mapa.append((origem, dest, nome_d, semanal))
        linhas.append(f"<tr{fio}><td><b>{nome_o}</b><br>→ {nome_d}</td><td>{preco}</td>"
                      f"<td>{_variacao_frete(semanal, barra=True)}</td>"
                      f"<td>{_num_br(ant, 0) if ant is not None else '—'}</td>"
                      f"{c_anual}<td>{_num_br(media, 0) if media is not None else '—'}</td>"
                      f"{_var_frete(atual, media)[0]}</tr>")
        svg = grafico_sazonal(series, ano, numero, f"Frete semanal {nome}")
        graficos.append(f"<figure><figcaption><span>{_variacao_frete(semanal)}</span><span>{nome}</span></figcaption>{svg}</figure>")
    rotulos = {"atual": str(ano), "ant": str(ano-1), "media": f"Média {_periodo_anos(anos) or 'histórica'}"}
    legenda = "".join(f"<i style='border-top:3px {'dashed' if c == 'media' else 'solid'} {cor}'></i>{rotulos[c]}"
                      for c, cor, _ in (COR_SAZONAL[2], *COR_SAZONAL[:2]))
    return (f"<header><b>Frete da semana #{numero} · {inicio:%d/%m} a {fim:%d/%m/%Y}</b>"
            "<strong>NIVON</strong>Fretes Rodoviários</header>"
            f"<section class='frt'><h1>{_manchete_fretes(cotacoes)}</h1>"
            "<p>Grãos saindo de Mato Grosso · variação contra a semana anterior</p>"
            f"<div class='painel'>{_mapa_fretes(mapa)}<aside>{_cartoes_fretes(cotacoes, anuais, ano)}</aside></div>"
            "<h3>Termômetro dos corredores <small>· R$/t</small></h3>"
            "<div class='quadro'><table><thead><tr><th>Origem<br>→ destino</th><th>Frete da<br>semana</th>"
            f"<th>Vs. semana<br>anterior</th><th>Mesma sem.<br>{ano-1}</th><th>Vs.<br>{ano-1}</th>"
            "<th>Média da<br>mesma sem.</th><th>Vs.<br>média</th></tr></thead>"
            f"<tbody>{''.join(linhas)}</tbody></table></div></section>"
            "<section class='frt ano'><h2>Frete no ano, rota por rota</h2>"
            "<p>R$/t, por semana · a variação ao lado do nome é contra a semana anterior</p>"
            f"<div class='legenda'>{legenda}</div><div class='graficos'>{''.join(graficos)}</div></section>")


TABELAS = {"clima": _tabela_clima, "fretes": _tabela_fretes, "fluxo_rodoviario": _tabela_fluxo, "portos": _tabela_portos, "safra_brasil": _tabela_conab,
           "exportacao": _tabela_exportacao, "combustiveis": _tabela_combustiveis,
           "safra_eua_argentina": _tabela_safra_int,
           "especial_mensal": _tabela_especial}


def _data_longa(d: date) -> str:
    return f"{_SEMANA[d.weekday()]}, {d.day} de {_MESES_LONGOS[d.month - 1]} de {d.year}"


def relatorios(itens: list[dict]) -> list[tuple[str, str, list[dict]]]:
    """[(slug, nome, itens)] na ordem da grade: um relatório por módulo; cotações + notícias juntas."""
    out: dict[str, tuple[str, list[dict]]] = {}
    for i in itens:
        slug = RELATORIO_DO_MODULO.get(i["modulo"], i["modulo"])
        nome = NOME_RELATORIO.get(slug) or _MODULOS.get(i["modulo"], i["modulo"])
        out.setdefault(slug, (nome, []))[1].append(i)
    return [(slug, nome, lista) for slug, (nome, lista) in out.items()]


def _url(bucket: str, nome: str, prefixo: str = PREFIXO) -> str:
    return f"{URL_GCS}/{bucket}/{prefixo}/{nome}"


# Subtítulo do cabeçalho por relatório (pacote visual de 16/12): o que o relatório cobre, sem nome de fonte.
SUBTITULO = {"mercado": "Inteligência de mercado e agronegócio",
             "hidrologia": "Cotas diárias nas estações de referência",
             "clima": "Monitoramento agrometeorológico",
             "portos": "Programação de navios nos portos",
             "exportacao": "Exportações do agronegócio e importação de fertilizantes",
             "combustiveis": "Preços médios de revenda",
             "safra_brasil": "Progresso das lavouras",
             "safra_eua_argentina": "Lavouras, vendas e embarques — EUA e Argentina",
             "fluxo_rodoviario": "Cargas rodoviárias com origem em Mato Grosso",
             "especial_mensal": "Produção, oferta e demanda, comercialização e logística"}
_SUB_SEMANA = ("combustiveis", "safra_brasil")  # relatórios semanais: "semana até" a última referência com dado


def subtitulo_relatorio(slug: str, lista: list[dict]) -> str:
    base = SUBTITULO.get(slug, "")
    if slug in _SUB_SEMANA:
        ref = max((i["data_referencia"] for i in lista if i.get("valor") is not None and i.get("data_referencia")),
                  default=None)
        if ref:
            base += f" · semana até {ref:%d/%m/%Y}"
    return base


def _cabecalho(e, titulo_html: str, subtitulo: str, data_html: str) -> str:
    """Faixa verde compacta: logo | título + subtítulo | data. No PDF vira elemento running (todas as páginas)."""
    st = f"<p class='st'>{e(subtitulo)}</p>" if subtitulo else ""
    return (f"<header><div class='marca'>{_LOGO}</div><div class='tit'><h1>{titulo_html}</h1>{st}</div>"
            f"<div class='dt'>{data_html}</div></header>")


def _abertura(titulo: str, d: date, e, cab: str, subtitulo: str = "") -> list[str]:
    return ["<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
            "<meta name='viewport' content='width=device-width,initial-scale=1'>",
            f"<title>{e(titulo)}</title><style>{_CSS}</style></head><body><div class='pg'>",
            _cabecalho(e, cab, subtitulo, f"<b>{d:%d/%m/%Y}</b>{e(_SEMANA[d.weekday()])} · uso interno")]


def _versao() -> str:
    """Commit da imagem (NIVON_REVISAO, gravado pelo deploy): mostra qual versão gerou o relatório."""
    rev = re.sub(r"[^0-9a-f]", "", os.environ.get("NIVON_REVISAO", ""))[:12]
    return f" · versão {rev}" if rev else ""


def render_indice(rels: list[tuple[str, str, list[dict]]], d: date, *, bucket: str, repeticao: bool,
                  gerado_em: datetime, prefixo: str = PREFIXO, teste: bool = False, pdf: bool = False) -> str:
    """Índice da edição: um cartão por relatório, com link e contagem de itens sem dado."""
    e = html.escape
    partes = _abertura(f"Boletim NIVON — {d:%d/%m/%Y}", d, e, "Relatórios do dia")
    if teste:
        partes.append("<p class='aviso'>Edição de TESTE: relatórios aprovados, exceto os mensais, independentemente do dia da "
                      "semana (não substitui o boletim do dia).</p>")
    if repeticao:
        partes.append(f"<p class='aviso'>Sem edição hoje (fim de semana/feriado). Relatórios de {d:%d/%m}.</p>")
    if pdf and rels:
        completo = e(_url(bucket, "ultimo.pdf", prefixo), quote=True)
        partes.append(f"<p class='sub'><a href='{completo}'>📄 Boletim completo em PDF</a></p>")
    partes.append("<section class='cartao'><ul class='nt-lista'>")
    for slug, nome, lista in rels:
        com = sum(1 for i in lista if i["valor"] is not None or (i.get("detalhe") or {}).get("titulo"))
        icone = "📈" if slug == "mercado" else _ICONES.get(slug, "📌")
        link = e(_url(bucket, f"{slug}.html", prefixo), quote=True)
        lpdf = (f" · <a href='{e(_url(bucket, f'{slug}.pdf', prefixo), quote=True)}'>PDF</a>" if pdf else "")
        partes.append(f"<li><a href='{link}'>{icone} {e(nome)}</a>{lpdf}"
                      f"<small>{com} de {len(lista)} itens com dado</small></li>")
    if not rels:
        partes.append("<li><small>Nenhum relatório programado para esta data.</small></li>")
    partes.append("</ul></section>")
    partes.append(f"<footer>Gerado em {gerado_em.astimezone(SP):%d/%m/%Y %H:%M} (Brasília){_versao()}. "
                  "Uso interno — não distribuir.</footer></div></body></html>")
    return "\n".join(partes)


def _rotulo_cot(i: dict) -> tuple[str, str]:
    """(nome curto, contrato mmm/aa) — contrato vazio quando a série não tem vencimento (físico, câmbio)."""
    venc = str((i.get("detalhe") or {}).get("vencimento") or "")[:7]
    nome = ROTULO_CURTO.get(i["item"]) or (i["rotulo"].split(" ")[0] if i["item"].endswith(("_c1", "_c2"))
                                           else i["rotulo"])
    if len(venc) == 7 and venc[4] == "-" and venc[5:].isdigit():
        return nome, f"{_MESES[int(venc[5:]) - 1]}/{venc[2:4]}"
    return nome, ""


def _linha_cot(i: dict, e, dia, contrato: bool) -> str:
    ref, nat = i.get("data_referencia"), i.get("natureza")
    nota = [f"{ref:%d/%m}"] if ref and ref != dia else []
    if nat and nat not in ("OBSERVADO", "INFORMADO"):
        nota.append("calculado" if nat == "INFERIDO" else nat.lower())  # inferido = conta nossa sobre dado observado
    nota_h = f" <span class='ref'>{e(' · '.join(nota))}</span>" if nota else ""
    etq = f"<span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
    cls = " ".join(c for c in ("c2" if i["item"].endswith("_c2") else "", "sd" if i["valor"] is None else "") if c)
    num, un = _partes(i["valor"], i.get("unidade"))
    # saca padronizada em todas as linhas (as fontes do repositório cotam soja, milho e café em saca de 60 kg)
    un = {"centavos de R$/lp": "centavos/lp", "R$/sc": "R$/sc 60 kg", "US$/sc": "US$/sc 60 kg"}.get(un, un)
    nome, ct = _rotulo_cot(i)
    if not contrato and ct:
        nome = f"{nome} · {ct}"
    cel_ct = f"<td class='ct'>{e(ct)}</td>" if contrato else ""
    return (f"<tr{f' class={chr(39)}{cls}{chr(39)}' if cls else ''}><td class='nm'>{e(nome)}{nota_h}{etq}</td>{cel_ct}"
            f"<td class='v'>{e(num)}</td><td class='u'>{e(un)}</td><td class='p'>{_seta(i, seta=False)}</td></tr>")


def _analise_mercado(mercado: list[dict]) -> str:
    """Análise por regra fixa (sem IA, sem causa): maior alta e maior queda do dia entre as cotações com
    variação, e o dólar."""
    vs = []
    for i in mercado:
        v = i.get("variacao_pct")
        if v is None or i["valor"] is None or i["item"].endswith("_c2") or str(i.get("unidade") or "").startswith("%"):
            continue
        nome, ct = _rotulo_cot(i)
        vs.append((_d(v), nome + (f" ({ct})" if ct else "")))
    if not vs:
        return ""
    vs.sort()
    pct = lambda v: f"{'+' if v > 0 else '−'}{_num_br(abs(v))}%"  # noqa: E731  (2 casas, como a tabela)
    frases = []
    hi, lo = _extremo(vs, True, 2), _extremo(vs, False, 2)

    def quem(ext):  # empate com mais de 3 nomes vira contagem: a análise cabe ao pé da coluna (1 página)
        n = sum(1 for v, _ in vs if round(float(v), 2) == round(float(ext[0]), 2))
        return ext[1] if n <= 3 else f"{n} cotações empatadas"
    if round(hi[0], 2) > 0:
        frases.append(f"Maior alta: {quem(hi)}, {pct(hi[0])}.")
    if round(lo[0], 2) < 0:
        frases.append(f"Maior queda: {quem(lo)}, {pct(lo[0])}.")
    altas, quedas = sum(1 for v, _ in vs if v > 0), sum(1 for v, _ in vs if v < 0)
    frases.append(f"Das {len(vs)} cotações com variação, {altas} {'subiu' if altas == 1 else 'subiram'} e "
                  f"{quedas} {'caiu' if quedas == 1 else 'caíram'}.")
    return " ".join(frases)


def _cotacoes(mercado: list[dict], e, fim_col2: str = "") -> str:
    """Bloco de cotações do Resumo de Mercado (pacote visual): duas colunas de tabelas por praça com cabeçalho
    (Produto | Contrato | Preço | Unid. | Var.); contrato só nas praças de futuros; data ao lado do nome só quando a
    referência difere do fechamento do dia. `fim_col2` (ex.: análise) entra no espaço livre ao pé da 2ª coluna,
    para o relatório caber em uma página."""
    refs = [i["data_referencia"] for i in mercado if i["item"].startswith("cbot.") and i["data_referencia"]]
    dia = max(refs) if refs else max((i["data_referencia"] for i in mercado if i["data_referencia"]), default=None)
    usados: set[int] = set()
    colunas = []
    for grupos in COLUNAS_MERCADO:
        blocos = []
        for nome, series in grupos:
            sel = [i for s in series for i in mercado if i["item"] == s]
            usados.update(id(i) for i in sel)
            blocos.append((nome, sel))
        colunas.append(blocos)
    resto = [i for i in mercado if id(i) not in usados]
    colunas[-1].append(("Outros", resto))
    html_cols = []
    for blocos in colunas:
        corpo = ""
        # mesmas colunas e larguras em todas as tabelas da coluna da página: Contrato, Preço, Unid. e Var. alinhados
        contrato = any(_rotulo_cot(i)[1] for _, sel in blocos for i in sel)
        larg = (30, 14, 20, 22, 14) if contrato else (46, 18, 23, 13)
        grupo = "<colgroup>" + "".join(f"<col style='width:{w}%'>" for w in larg) + "</colgroup>"
        n = len(larg)
        for nome, sel in blocos:
            if not sel:
                continue
            vazio = all(i["valor"] is None for i in sel)
            cab = ("<tr class='hd'><td>Produto</td>" + ("<td class='ct'>Contrato</td>" if contrato else "")
                   + "<td class='v'>Preço</td><td class='u'>Unid.</td><td class='p'>Var.</td></tr>")
            corpo += (f"<table class='cot fx{' vazio' if vazio else ''}'>{grupo}<tr class='gr'><th colspan='{n}'>"
                      f"{e(nome)}</th></tr>{cab}" + "".join(_linha_cot(i, e, dia, contrato) for i in sel) + "</table>")
        html_cols.append(f"<div class='col'>{corpo}</div>")
    if fim_col2 and html_cols:
        html_cols[-1] = html_cols[-1][:-len("</div>")] + fim_col2 + "</div>"
    quando = f"Fechamentos e referências de {dia:%d/%m/%Y}" if dia else "Fechamentos e referências"
    return (f"<div class='faixa'>📈 Cotações<span class='fx-d'>{quando}</span></div>"
            f"<div class='cols'>{''.join(html_cols)}</div>")


def _curto(txt: str, n: int) -> str:
    txt = " ".join(str(txt).split())
    return txt if len(txt) <= n else txt[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def _noticias(noticias: list[dict], e) -> str:
    """Notícias em cartões de duas colunas: categoria, título (link), resumo curto, veículo e data."""
    cards = []
    for i in noticias:
        det = i.get("detalhe") or {}
        if not det.get("titulo"):
            continue
        link = _link_seguro(det.get("link"))
        t = e(det["titulo"])
        t = f"<a href='{e(link, quote=True)}' rel='noopener noreferrer'>{t}</a>" if link else t
        cat = str(det.get("categoria") or "").replace("-", " ").strip()
        tag = f"<span class='cat'>{e(cat)}</span>" if cat else ""
        etq = f"<span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
        resumo = f"<p class='rs'>{e(_curto(det['resumo'], RESUMO_MAX))}</p>" if det.get("resumo") else ""
        ref = i.get("data_referencia")
        rod = " · ".join(x for x in (str(det.get("veiculo") or ""), f"{ref:%d/%m}" if ref else "") if x)
        cards.append(f"<div class='ntc'>{tag}{etq}<h4>{t}</h4>{resumo}<small>{e(rod)}</small></div>")
    corpo = "".join(cards) or "<div class='ntc'><small>Sem manchetes coletadas.</small></div>"
    return f"<div class='faixa'>📰 Notícias em destaque</div><div class='nts'>{corpo}</div>"



def render_html(itens: list[dict], d: date, *, repeticao: bool, gerado_em: datetime,
                relatorio: str | None = None, indice_url: str | None = None, teste: bool = False,
                distribuicao: bool = False, credito: str = "", subtitulo: str = "") -> str:
    """distribuicao=True: versão do PDF (cabeçalho com data de divulgação; sem notas, avisos e rodapé).
    credito: linha discreta no fim do relatório (texto vem do Secret Manager, NIVON_CREDITO).
    subtitulo: linha abaixo do título no cabeçalho (`subtitulo_relatorio`)."""
    e = html.escape  # todo texto vindo de fonte é UNTRUSTED_EXTERNAL
    titulo = f"{relatorio} — {d:%d/%m/%Y}" if relatorio else f"Boletim NIVON — {d:%d/%m/%Y}"
    if not itens and relatorio == _MODULOS["fretes"]:
        itens = [{"modulo": "fretes", "item": "imea.frete_graos", "data_edicao": d}]
    if itens and all(i["modulo"] == "fretes" for i in itens):
        nav = []
        if not distribuicao:
            if indice_url:
                nav.append(f"<a href='{e(indice_url, quote=True)}'>← Todos os relatórios do dia</a>")
            if teste:
                nav.append("Edição de TESTE")
            if repeticao:
                nav.append(f"Sem edição hoje. Dados de {d:%d/%m/%Y}.")
        links = f"<nav>{' · '.join(nav)}</nav>" if nav else ""
        return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                f"<title>{e(titulo)}</title><style>{_CSS_FRETES}</style></head>"
                f"<body>{links}{_tabela_fretes(itens, e)}</body></html>")
    cab = (e(relatorio) if relatorio
           else "Resumo estratégico <span>do agronegócio</span>")
    if distribuicao:
        divulgacao = gerado_em.astimezone(SP).date()
        dados = f"dados de {d:%d/%m/%Y}" if d != divulgacao else ""
        partes = ["<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
                  f"<title>{e(titulo)}</title><style>{_CSS}</style></head><body><div class='pg'>",
                  _cabecalho(e, e(relatorio or "Boletim do agronegócio"), subtitulo,
                             f"<b><span class='rt'>Divulgação</span> {divulgacao:%d/%m/%Y}</b>{dados}")]
        indice_url = None
        teste = repeticao = False
    else:
        partes = _abertura(titulo, d, e, cab, subtitulo)
    if indice_url:
        partes.append(f"<p class='sub'><a href='{e(indice_url, quote=True)}'>← Todos os relatórios do dia</a></p>")
    if teste:
        partes.append("<p class='aviso'>Edição de TESTE: relatórios aprovados, exceto os mensais, independentemente do dia da "
                      "semana (não substitui o boletim do dia).</p>")
    if repeticao:
        partes.append(f"<p class='aviso'>Sem edição hoje (fim de semana/feriado). Abaixo, a edição de "
                      f"{d:%d/%m} com os dados mais recentes coletados.</p>")
    por_modulo: dict[str, list[dict]] = {}
    for i in itens:
        por_modulo.setdefault(i["modulo"], []).append(i)

    mercado = por_modulo.pop("resumo_mercado", [])
    if mercado:  # análise ao pé da 2ª coluna de cotações: o Resumo de Mercado é de uma página só
        partes.append(_cotacoes(mercado, e, _comentario(_analise_mercado(mercado), "Análise de mercado")))
    noticias = por_modulo.pop("noticias", [])
    if noticias:
        partes.append(_noticias(noticias, e))

    so_um = bool(relatorio) and len(por_modulo) == 1  # o cabeçalho já tem o nome: sem faixa repetida

    def faixa(modulo: str, nome: str) -> str:
        return "" if so_um else f"<div class='faixa'>{_ICONES.get(modulo, '📌')} {e(nome)}</div>"

    for modulo, lista in por_modulo.items():
        nome = _MODULOS.get(modulo, modulo)
        if modulo in TABELAS:
            partes.append(faixa(modulo, nome))
            partes.append(TABELAS[modulo](lista, e))
            continue
        ferrovia = [i for i in lista if i["item"] == "antt.tu_terminal"]
        if ferrovia:
            lista = [i for i in lista if i["item"] != "antt.tu_terminal"]
        if any(i.get("historico") is not None for i in lista):
            um = " um" if any(i.get("curva") for i in lista) else ""  # gráfico anual pede largura total
            partes.append(f"{faixa(modulo, nome)}<div class='grade{um}'>")
            partes.extend(_cartao_historico(i, e) for i in lista)
            partes.append("</div>")
            continue
        partes.append(f"{faixa(modulo, nome)}<div class='grade'>")
        fontes = list(dict.fromkeys(i["fonte"] for i in lista))
        por_pais = len(fontes) > 1 and all(f in PAIS_FONTE for f in fontes)
        for fonte in (fontes if por_pais else [None]):
            grupo_fonte = [i for i in lista if fonte is None or i["fonte"] == fonte]
            icone, pais = PAIS_FONTE[fonte] if fonte else ("", "")
            # Séries de valor único juntas num cartão; série com várias entidades ganha cartão próprio.
            partes.append(_cartao(pais or nome, icone, [i for i in grupo_fonte if not i.get("varias_entidades")], e))
            por_serie: dict[str, list[dict]] = {}
            for i in grupo_fonte:
                if i.get("varias_entidades"):
                    por_serie.setdefault(i["rotulo"], []).append(i)
            for rotulo, grupo in por_serie.items():
                ref = max((i["data_referencia"] for i in grupo if i["data_referencia"]), default=None)
                quando = f" — semana até {ref:%d/%m}" if ref and grupo[0].get("unidade") == "t" else ""
                titulo = (f"{pais.split(' (')[0]}: {rotulo}" if pais else rotulo) + quando
                partes.append(_cartao(titulo, icone, grupo, e, por_entidade=True))
        partes.append("</div>")
        if ferrovia:
            partes.append(_tabela_ferrovia(ferrovia, e))

    if not itens:
        partes.append("<p class='aviso'>Nenhum item programado para esta data.</p>")
    if distribuicao:  # PDF: crédito no rodapé da página (não empurra o relatório para outra página)
        partes.append("</div></body></html>")
        rodape = "NIVON · Inteligência em Agronegócio e Logística"
        return _distribuicao("\n".join(partes), rodape, credito)
    if credito:
        partes.append(f"<p class='credito'>{e(credito)}</p>")
    partes.append(f"<footer>Variação contra a observação anterior da mesma série. “Atualizado em” = fonte sem "
                  f"coleta válida no intervalo; “Reserva” = fonte alternativa identificada. Gerado em "
                  f"{gerado_em.astimezone(SP):%d/%m/%Y %H:%M} (Brasília){_versao()}. Uso interno — não distribuir.</footer>")
    partes.append("</div></body></html>")
    return "\n".join(partes)


def gravar_gcs(bucket: str, arquivos: dict[str, tuple[str | bytes, str]], *, cliente=None, sdk=None) -> list[str]:
    if sdk is None:
        from google.cloud import storage as sdk
    b = (cliente or sdk.Client()).bucket(bucket)
    out = []
    for nome, (conteudo, tipo) in arquivos.items():
        blob = b.blob(nome)
        blob.cache_control = "no-store"
        dados = conteudo if isinstance(conteudo, bytes) else conteudo.encode("utf-8")
        blob.upload_from_string(dados, content_type=tipo)
        out.append(f"gs://{bucket}/{nome}")
    return out


def credito(env) -> str:
    """Linha de crédito dos relatórios (segredo NIVON_CREDITO, fora do repositório público): uma linha,
    sem caracteres de controle, até 80 caracteres. Sem o segredo: relatório sem a linha."""
    txt = " ".join(str(env.get("NIVON_CREDITO") or "").split())
    return "".join(c for c in txt if c.isprintable())[:80]


def anexar_curvas(itens: list[dict], consultar) -> None:
    """Gráfico anual nas estações de rio do relatório. Falha na consulta = relatório sem gráfico (nunca sem boletim)."""
    rios = {str(i["item"]).removeprefix("ana.cota_"): i for i in itens
            if str(i["item"]).startswith("ana.cota_") and i.get("historico")}
    if not rios:
        return
    try:
        dados = consultar(sorted(rios))
    except Exception as exc:
        print(json.dumps({"aviso": "CURVAS_RIOS_INDISPONIVEIS", "erro": type(exc).__name__}))
        return
    for est, i in rios.items():
        if (c := dados.get(est)) and c.get("serie"):
            i["curva"] = c


DIESEL_DESDE = date(2023, 1, 1)  # arquivos mensais por revenda da ANP (anp_lpc.HISTORICO_MIN)
# gráficos do relatório Diesel (S-10): média de MT e polos; título de cada um
GRAFICOS_DIESEL = (("anp.diesel_s10", "MT", "Mato Grosso (média estadual)"),
                   ("anp.diesel_s10_cidade", "MT|SORRISO", "Sorriso (MT)"),
                   ("anp.diesel_s10_cidade", "MT|RONDONOPOLIS", "Rondonópolis (MT)"),
                   ("anp.diesel_s10", "BR", "Brasil (média nacional)"))


def consultar_curvas_diesel(projeto, dataset, d: date, *, cliente=None, sdk=None) -> dict:
    """{(serie, entidade): {semana: preço}} do diesel S-10 desde DIESEL_DESDE para os gráficos anuais."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    sql = (
        "SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS entidade, "
        f"data_referencia, valor FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN @desde AND @d "
        "AND JSON_VALUE(campos, '$.serie') IN ('anp.diesel_s10', 'anp.diesel_s10_cidade') "
        "AND JSON_VALUE(campos, '$.entidade') IN UNNEST(@ents) "
        "AND data_coleta <= CURRENT_TIMESTAMP() "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(query_parameters=[P("desde", "DATE", DIESEL_DESDE), P("d", "DATE", d),
                                               sdk.ArrayQueryParameter("ents", "STRING",
                                                                       [g[1] for g in GRAFICOS_DIESEL])],
                             maximum_bytes_billed=LIMITE_BYTES)
    out: dict = {}
    for r in cliente.query(sql, job_config=cfg).result():
        if r["valor"] is not None:
            out.setdefault((r["serie"], r["entidade"]), {})[r["data_referencia"]] = Decimal(str(r["valor"]))
    return out


def anexar_curvas_diesel(itens: list[dict], consultar) -> None:
    """Séries semanais do S-10 no item de MT do relatório Diesel. Falha = relatório sem gráfico."""
    alvo = next((i for i in itens if i.get("item") == "anp.diesel_s10" and i.get("entidade") == "MT"), None)
    if alvo is None:
        return
    try:
        alvo["curvas_diesel"] = consultar()
    except Exception as exc:
        print(json.dumps({"aviso": "CURVAS_DIESEL_INDISPONIVEIS", "erro": type(exc).__name__}))


# Contrato mínimo da edição (ED-07). Cobertura = fração de itens com valor (o "sem dado" de um item conta
# contra; valor em contingência, "Atualizado em DD/MM", conta a favor: o dado existe, só é antigo).
# PARCIAL quando algum relatório do dia fica abaixo de MIN_COBERTURA_RELATORIO ou o dia todo abaixo de
# MIN_COBERTURA_TOTAL. PARCIAL sai com código 0: o boletim é gravado e o e-mail é enviado (o dono quer receber,
# e o job tem 1 nova tentativa no Cloud Run, que reenviaria o e-mail), mas o status em saude_fontes mostra o
# motivo, ex.: "cobertura:3/12 rel=fretes".
MIN_COBERTURA_RELATORIO = 0.5
MIN_COBERTURA_TOTAL = 0.7
ENTREGUE = "ENVIADO"  # único status de entrega_email.enviar que significa e-mail entregue


def cobertura_insuficiente(rels: list[tuple[str, str, list[dict]]]) -> str | None:
    """Motivo "cobertura:<com valor>/<itens> rel=<relatório>" (pior relatório) ou "... total"; None se cumpre."""
    pior = None
    for slug, _, lista in rels:
        n, v = len(lista), sum(1 for i in lista if i["valor"] is not None)
        if n and v / n < MIN_COBERTURA_RELATORIO and (pior is None or v / n < pior[0]):
            pior = (v / n, f"cobertura:{v}/{n} rel={slug}")
    if pior:
        return pior[1]
    n = sum(len(lista) for _, _, lista in rels)
    v = sum(1 for _, _, lista in rels for i in lista if i["valor"] is not None)
    return f"cobertura:{v}/{n} total" if n and v / n < MIN_COBERTURA_TOTAL else None


def situacao_final(itens: list[dict], rels, *, erro_pdf, erro_email, entrega: str) -> tuple[str, int, str | None]:
    """(status, código de saída, etapa_falha) da edição: OK (completa e entregue), PARCIAL (gravada e entregue,
    abaixo do mínimo de cobertura) ou FALHA. E-mail não configurado ou sem PDF nunca conta como entregue."""
    if erro_pdf:
        return "FALHA", 1, "edicao:pdf"
    if erro_email:
        return "FALHA", 1, "edicao:email"
    if not any(i["valor"] is not None for i in itens):  # dia útil sem nenhum valor (o arquivo é gravado)
        return "FALHA", 1, "edicao:sem_valor" if itens else "edicao:sem_itens"
    if entrega != ENTREGUE:
        return "FALHA", 1, f"entrega:{entrega}"
    motivo = cobertura_insuficiente(rels)
    return ("PARCIAL", 0, motivo) if motivo else ("OK", 0, None)


def main(argv=None, *, env=None, consultar=consultar_observacoes, ultimas=ultimas_execucoes_ok,
         gravar=gravar_gcs, registrar=registrar_saude, agora=lambda: datetime.now(timezone.utc), pdf=gerar_pdfs,
         email=entrega_email.enviar, curvas=consultar_curvas_rios, normais=consultar_normais_clima,
         evolucao=consultar_evolucao_safra, diesel=consultar_curvas_diesel,
         comparacoes=consultar_comparacoes_clima, historico_progresso=consultar_historico_progresso):
    env = os.environ if env is None else env
    p = argparse.ArgumentParser(description="NIVON boletim diário (Cloud Run Job)")
    p.add_argument("--data", type=date.fromisoformat, help="edição AAAA-MM-DD (padrão: hoje em Brasília)")
    p.add_argument("--todos-modulos", action="store_true",
                   help="teste: gera os relatórios aprovados, exceto os mensais (qualquer dia) em boletim/teste/, sem tocar o boletim do dia")
    a = p.parse_args(argv)
    if env.get("NIVON_BOLETIM_HABILITADO") != "true":
        print("BOLETIM_NAO_HABILITADO: defina NIVON_BOLETIM_HABILITADO=true no job")
        return 3
    projeto, dataset, bucket = (env.get("NIVON_BQ_PROJECT", ""), env.get("NIVON_BQ_DATASET", ""),
                                env.get("NIVON_GCS_BUCKET", ""))
    if projeto != PROJETO_ESPERADO or not dataset or not bucket:
        print("DESTINO_INVALIDO: NIVON_BQ_PROJECT/NIVON_BQ_DATASET/NIVON_GCS_BUCKET")
        return 3
    t0 = agora()
    dados = config.carregar()
    fer = config.feriados(dados)
    if a.data:
        d, repeticao = a.data, False
    else:
        d, repeticao = data_edicao(t0.astimezone(SP).date(), fer)
    modulos = ([nome for nome, bloco in dados["boletim"]["modulos"].items()
                if "especial_mensal" not in bloco["dias"]] if a.todos_modulos
               else boletim.modulos_do_dia(d, feriados=fer, dados=dados))
    prefixo = f"{PREFIXO}/teste" if a.todos_modulos else PREFIXO
    if a.todos_modulos:
        repeticao = False
    series = sorted({s for m in modulos
                     for s in config.expandir((dados["boletim"]["especial_mensal"] if m == "especial_mensal"
                                               else dados["boletim"]["modulos"][m])["itens"], dados)}
                    | {fb for s, meta in config.series(dados).items() if (fb := meta.get("fallback"))}
                    | {lim for s, meta in config.series(dados).items() if (lim := meta.get("limite"))})
    motivo = None
    status, codigo, gravados, resumo, etapa = "FALHA", 1, [], {}, "edicao:sem_valor"
    try:
        longas = janelas_longas(series, dados)
        if SERIE_SEMANAL in series:
            inicio = date.fromisoformat(dados["fontes"]["fretes_informados"]["backfill_desde"])
            longas[SERIE_SEMANAL] = (d - inicio).days
        obs = consultar(projeto, dataset, d, series, longas) if series else []
        try:
            motivo = _motivo_atraso(series_atrasadas(obs, d, dados))
        except Exception as exc:
            print(json.dumps({"aviso": "ATRASO_INDISPONIVEL", "erro": type(exc).__name__}))
        try:
            ult = ultimas(projeto)
            frescas = fontes_frescas(ult, t0, dados, obs=obs, d=d)
            paradas = sorted(fontes_frescas(ult, t0, dados) - frescas)
            if paradas:  # execução OK, mas a série não avançou dentro da cadência: sai como contingência
                print(json.dumps({"aviso": "FONTE_SEM_DADO_NOVO", "fontes": paradas}))
        except Exception as exc:  # sem saúde: tudo sai como contingência, nunca como dado fresco
            print(json.dumps({"aviso": "SAUDE_INDISPONIVEL", "erro": type(exc).__name__}))
            frescas = set()
        itens = boletim.montar(d, obs, fontes_ok_hoje=frescas, dados=dados, modulos=modulos)
        if "fretes" in modulos:
            atualizar_fretes(itens, obs, d, dados, frescas)
        anexar_curvas(itens, lambda est: curvas(projeto, dataset, d, est))
        anexar_normais(itens, lambda: normais(projeto, dataset, d))
        anexar_evolucao(itens, lambda ents: evolucao(projeto, dataset, d, ents))
        anexar_previsao(itens, lambda ents: historico_progresso(projeto, dataset, d, ents))
        anexar_comparacoes(itens, lambda ref: comparacoes(projeto, dataset, ref))  # focos INPE: fora desde 17/12
        anexar_curvas_diesel(itens, lambda: diesel(projeto, dataset, d))
        com_valor = sum(1 for i in itens if i["valor"] is not None)
        rels = relatorios(itens)
        H = "text/html; charset=utf-8"
        pdfs, completo, erro_pdf = {}, b"", None
        cred = credito(env)
        try:
            pdfs, completo = pdf([(slug, render_html(lista, d, repeticao=repeticao, gerado_em=t0, relatorio=nome,
                                                     distribuicao=True, credito=cred,
                                                     subtitulo=subtitulo_relatorio(slug, lista)))
                                  for slug, nome, lista in rels])
        except Exception as exc:  # HTML sai mesmo assim; a falha do PDF fica no status
            erro_pdf = type(exc).__name__
            print(json.dumps({"erro_pdf": erro_pdf}))
        indice = render_indice(rels, d, bucket=bucket, repeticao=repeticao, gerado_em=t0, prefixo=prefixo,
                               teste=a.todos_modulos, pdf=bool(pdfs))
        txt = (f"Boletim NIVON {d:%d/%m/%Y}" + (" (repetição: fim de semana/feriado)" if repeticao else "")
               + "\n" + boletim.texto(itens))
        arquivos = {f"{prefixo}/{d.isoformat()}.html": (indice, H),
                    f"{prefixo}/{d.isoformat()}.txt": (txt, "text/plain; charset=utf-8"),
                    f"{prefixo}/ultimo.html": (indice, H)}
        for slug, nome, lista in rels:
            pagina = render_html(lista, d, repeticao=repeticao, gerado_em=t0, relatorio=nome,
                                 indice_url=_url(bucket, "ultimo.html", prefixo), teste=a.todos_modulos, credito=cred,
                                 subtitulo=subtitulo_relatorio(slug, lista))
            arquivos[f"{prefixo}/{d.isoformat()}/{slug}.html"] = (pagina, H)
            arquivos[f"{prefixo}/{slug}.html"] = (pagina, H)
        P = "application/pdf"
        for slug, conteudo in pdfs.items():
            arquivos[f"{prefixo}/{d.isoformat()}/{slug}.pdf"] = (conteudo, P)
            arquivos[f"{prefixo}/{slug}.pdf"] = (conteudo, P)
        if completo:
            arquivos[f"{prefixo}/{d.isoformat()}.pdf"] = (completo, P)
            arquivos[f"{prefixo}/ultimo.pdf"] = (completo, P)
        gravados = gravar(bucket, arquivos)
        # E-mail depois de gravar: falha na entrega nunca impede o boletim no bucket, mas fica no status.
        entrega, erro_email = {"status": "SEM_PDF", "anexos": 0}, None
        if pdfs:
            try:
                entrega = email(env, d, pdfs, completo, nomes={slug: nome for slug, nome, _ in rels},
                                teste=a.todos_modulos, repeticao=repeticao)
            except Exception as exc:
                erro_email = type(exc).__name__
                entrega = {"status": "FALHA", "anexos": 0}
        resumo = {"edicao": d.isoformat(), "repeticao": repeticao, "teste": a.todos_modulos,
                  "itens": len(itens), "com_valor": com_valor,
                  "contingencia": sum(1 for i in itens if i["contingencia"]), "observacoes": len(obs),
                  "relatorios": [slug for slug, _, _ in rels], "pdfs": len(pdfs), "erro_pdf": erro_pdf,
                  "email": entrega["status"], "email_anexos": entrega["anexos"], "erro_email": erro_email}
        status, codigo, etapa = situacao_final(itens, rels, erro_pdf=erro_pdf, erro_email=erro_email,
                                               entrega=entrega["status"])
        resumo["entregue"], resumo["etapa"] = entrega["status"] == ENTREGUE, etapa
    except Exception as exc:
        etapa = f"edicao:{type(exc).__name__[:40]}"
        print(json.dumps({"erro": type(exc).__name__, "etapa": etapa}))
    print(json.dumps({"boletim": resumo, "arquivos": gravados, "status": status}))
    if a.todos_modulos:
        return codigo  # teste não entra em saude_fontes (não é a edição do dia)
    execucao_id = env.get("CLOUD_RUN_EXECUTION") or t0.strftime("local-%Y%m%dT%H%M%SZ")
    try:
        registrar([{"fonte": "boletim", "status": status, "etapa_falha": etapa, "motivo": motivo,
                    "codigo_saida": codigo, "inicio": t0.isoformat(), "fim": agora().isoformat(),
                    "duracao_s": round((agora() - t0).total_seconds(), 3)}],
                  execucao_id=execucao_id, revisao=env.get("NIVON_REVISAO", "desconhecida"), projeto=projeto)
    except Exception as exc:
        print(json.dumps({"aviso": "SAUDE_NAO_REGISTRADA", "erro": type(exc).__name__}))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
