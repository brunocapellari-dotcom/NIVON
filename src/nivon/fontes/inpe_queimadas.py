"""INPE Programa Queimadas: focos de calor por estado e por dia, do satélite de referência (AQUA_M-T).

Dado aberto do INPE (dataserver COIDS, sem chave). O satélite de referência é o único usado pelo INPE para
comparar anos entre si (mesmo sensor e horário de passagem ao longo da série); os demais satélites ficam de fora
para não misturar contagens incomparáveis.

  diário:    csv/diario/Brasil/focos_diario_br_AAAAMMDD.csv (todos os satélites; filtra AQUA_M-T)
             últimos DIAS_RECENTES dias (o arquivo do dia é completado ao longo do dia seguinte)
  histórico: csv/anual/Brasil_sat_ref/focos_br_ref_AAAA.zip (anos fechados, desde 2010)
             + arquivos diários do ano corrente

Série inpe.focos_ref, entidade = sigla da UF, referência = dia (UTC da passagem), valor = nº de focos.
Todas as 27 UFs recebem registro em cada dia lido (0 quando não há foco), para a média não confundir
"sem foco" com "sem dado". OBSERVADO.
"""
from __future__ import annotations

import csv
import io
import unicodedata
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "inpe_queimadas"
DATASET = "INPE_QUEIMADAS_FOCOS"
HOSTS = frozenset({"dataserver-coids.inpe.br"})
SERIES = frozenset({"inpe.focos_ref"})
BASE = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/"
SATELITE_REF = "AQUA_M-T"
HISTORICO_MIN = INICIO_HISTORICO
DIAS_RECENTES = 4
CSV = ("text/csv", "text/plain", "application/octet-stream")
ZIP = ("application/zip", "application/octet-stream", "application/x-zip-compressed")
ZIP_MAX = 40_000_000       # ZIP anual do satélite de referência (~6 MB)
CSV_MAX = 200_000_000      # CSV anual descompactado (~18 MB)
UFS = {"ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM", "BAHIA": "BA", "CEARA": "CE",
       "DISTRITO FEDERAL": "DF", "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA", "MATO GROSSO": "MT",
       "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG", "PARA": "PA", "PARAIBA": "PB", "PARANA": "PR",
       "PERNAMBUCO": "PE", "PIAUI": "PI", "RIO DE JANEIRO": "RJ", "RIO GRANDE DO NORTE": "RN",
       "RIO GRANDE DO SUL": "RS", "RONDONIA": "RO", "RORAIMA": "RR", "SANTA CATARINA": "SC", "SAO PAULO": "SP",
       "SERGIPE": "SE", "TOCANTINS": "TO"}


def _uf(nome: str) -> str | None:
    n = unicodedata.normalize("NFKD", str(nome or "")).encode("ascii", "ignore").decode().upper().strip()
    return UFS.get(" ".join(n.split()))


def _url_dia(d: date) -> str:
    return f"{BASE}diario/Brasil/focos_diario_br_{d:%Y%m%d}.csv"


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.date()
    hist = periodo_historico(env or {}, HISTORICO_MIN, hoje)
    if not hist:
        return [Pedido(f"dia_{d:%Y%m%d}", _url_dia(d), CSV, contexto={"tipo": "dia", "dia": d.isoformat()})
                for d in (hoje - timedelta(days=k) for k in range(1, DIAS_RECENTES + 1))]
    desde, ate = hist[0], min(hist[1], hoje - timedelta(days=1))
    out = [Pedido(f"ano_{a}", f"{BASE}anual/Brasil_sat_ref/focos_br_ref_{a}.zip", ZIP,
                  contexto={"tipo": "ano", "ano": a, "desde": desde.isoformat(), "ate": ate.isoformat()},
                  max_bytes=ZIP_MAX)
           for a in range(desde.year, min(ate.year, hoje.year - 1) + 1)]
    d = max(desde, date(hoje.year, 1, 1))
    while d <= ate:  # ano corrente: ainda sem ZIP anual
        out.append(Pedido(f"dia_{d:%Y%m%d}", _url_dia(d), CSV, contexto={"tipo": "dia", "dia": d.isoformat()}))
        d += timedelta(days=1)
    return out


def _registros(contagem: Counter, dias: list[date], agora: datetime, origem: str) -> list[dict]:
    return [obs(fonte=NOME, serie="inpe.focos_ref", entidade=uf, referencia=d, valor=contagem.get((d, uf), 0),
                unidade="focos", extra={"satelite": SATELITE_REF, "origem": origem,
                                        "data_coleta": agora.isoformat()})
            for d in dias if d >= HISTORICO_MIN for uf in sorted(UFS.values())]


def ler_dia(raw: bytes, dia: date, agora: datetime) -> list[dict]:
    """CSV diário (todos os satélites): conta só o de referência, por UF, no dia do arquivo."""
    texto = raw.decode("utf-8-sig", errors="replace")
    leitor = csv.DictReader(io.StringIO(texto))
    if not {"data_hora_gmt", "satelite", "estado"} <= set(leitor.fieldnames or []):
        raise ErroFonte(f"INPE diário: colunas inesperadas {leitor.fieldnames}")
    c: Counter = Counter()
    linhas = 0
    for r in leitor:
        linhas += 1
        if r["satelite"] != SATELITE_REF:
            continue
        uf = _uf(r["estado"])
        if uf and r["data_hora_gmt"][:10] == dia.isoformat():
            c[(dia, uf)] += 1
    if linhas == 0:
        raise ErroFonte(f"INPE diário {dia}: arquivo vazio")
    return _registros(c, [dia], agora, "csv diário")


def ler_ano(raw: bytes, ano: int, desde: date, ate: date, agora: datetime) -> list[dict]:
    """ZIP anual do satélite de referência: contagem por UF e dia, dentro do período."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ErroFonte(f"INPE {ano}: ZIP inválido") from exc
    nomes = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
    if len(nomes) != 1 or nomes[0].file_size > CSV_MAX:
        raise ErroFonte(f"INPE {ano}: esperado um CSV de até {CSV_MAX} bytes no ZIP")
    leitor = csv.DictReader(io.StringIO(zf.read(nomes[0]).decode("utf-8-sig", errors="replace")))
    if not {"data_pas", "estado"} <= set(leitor.fieldnames or []):
        raise ErroFonte(f"INPE {ano}: colunas inesperadas {leitor.fieldnames}")
    c: Counter = Counter()
    for r in leitor:
        uf = _uf(r["estado"])
        try:
            d = date.fromisoformat(r["data_pas"][:10])
        except ValueError:
            continue
        if uf and d.year == ano:
            c[(d, uf)] += 1
    if not c:
        raise ErroFonte(f"INPE {ano}: nenhum foco lido")
    ini, fim = max(desde, HISTORICO_MIN, date(ano, 1, 1)), min(ate, date(ano, 12, 31))
    dias = [ini + timedelta(days=k) for k in range((fim - ini).days + 1)]
    return _registros(c, dias, agora, "zip anual satélite de referência")


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    c = pedido.contexto
    if c["tipo"] == "dia":
        return ler_dia(raw, date.fromisoformat(c["dia"]), agora)
    return ler_ano(raw, c["ano"], date.fromisoformat(c["desde"]), date.fromisoformat(c["ate"]), agora)
