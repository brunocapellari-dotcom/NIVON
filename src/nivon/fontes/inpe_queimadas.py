"""INPE Programa Queimadas: focos de calor por estado e por dia, do satélite de referência (AQUA_M-T).

Dado aberto do INPE (dataserver COIDS, sem chave). O satélite de referência é o único usado pelo INPE para
comparar anos entre si (mesmo sensor e horário de passagem ao longo da série); os demais satélites ficam de fora
para não misturar contagens incomparáveis.

  diário:    csv/diario/Brasil/focos_diario_br_AAAAMMDD.csv (todos os satélites; filtra AQUA_M-T)
             últimos DIAS_RECENTES dias (o arquivo do dia é completado ao longo do dia seguinte)
  mensal:    csv/mensal/Brasil/focos_mensal_br_AAAAMM.csv (ZIP nos meses de 2023)
             meses fechados do ano corrente; o mês aberto usa os diários enquanto disponíveis
  histórico: csv/anual/Brasil_sat_ref/focos_br_ref_AAAA.zip (anos fechados, o NIVON lê desde 2010)

Série inpe.focos_ref, entidade = sigla da UF, referência = dia (UTC da passagem), valor = nº de focos.
Todas as 27 UFs recebem registro em cada dia lido (0 quando não há foco), para a média não confundir
"sem foco" com "sem dado". OBSERVADO.
"""
from __future__ import annotations

import csv
import gzip
import io
import unicodedata
import zipfile
from calendar import monthrange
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
MENSAL_MAX = 500_000_000   # o índice publica CSVs mensais de até centenas de MB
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


def _dias(desde: date, ate: date):
    return (desde + timedelta(days=k) for k in range((ate - desde).days + 1))


def _pedido_dia(dia: date) -> Pedido:
    return Pedido(f"dia_{dia:%Y%m%d}", _url_dia(dia), CSV,
                  contexto={"tipo": "dia", "dia": dia.isoformat()})


def _pedido_mes(desde: date, ate: date, *, parcial: bool = False) -> Pedido:
    ext = "zip" if desde.year == 2023 else "csv"
    nome = f"focos_mensal_br_{desde:%Y%m}.{ext}"
    chave = f"mes_{desde:%Y%m}" if not parcial else f"mes_para_{desde:%Y%m%d}"
    return Pedido(chave, f"{BASE}mensal/Brasil/{nome}", ZIP if ext == "zip" else CSV,
                  contexto={"tipo": "mes", "desde": desde.isoformat(), "ate": ate.isoformat(),
                            "parcial": parcial, "ext": ext},
                  max_bytes=MENSAL_MAX)


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.date()
    hist = periodo_historico(env or {}, HISTORICO_MIN, hoje)
    ontem = hoje - timedelta(days=1)
    if hist:
        desde, ate = hist[0], min(hist[1], ontem)
        out = [Pedido(f"ano_{a}", f"{BASE}anual/Brasil_sat_ref/focos_br_ref_{a}.zip", ZIP,
                      contexto={"tipo": "ano", "ano": a, "desde": desde.isoformat(), "ate": ate.isoformat()},
                      max_bytes=ZIP_MAX)
               for a in range(desde.year, min(ate.year, hoje.year - 1) + 1)]
        desde = max(desde, date(hoje.year, 1, 1))
    else:
        desde, ate = hoje - timedelta(days=DIAS_RECENTES), ontem
        out = []

    dia = desde
    while dia <= ate and dia < hoje.replace(day=1):
        fim = min(ate, dia.replace(day=monthrange(dia.year, dia.month)[1]))
        out.append(_pedido_mes(dia, fim))
        dia = fim + timedelta(days=1)
    recentes = list(_dias(dia, ate))
    out.extend(_pedido_dia(d) for d in (recentes if hist else reversed(recentes)))
    return out


def alternativas_404(pedido: Pedido, agora: datetime) -> list[Pedido]:
    c = pedido.contexto
    if c["tipo"] == "mes" and not c["parcial"]:
        return [_pedido_dia(d) for d in _dias(date.fromisoformat(c["desde"]), date.fromisoformat(c["ate"]))]
    if c["tipo"] == "dia":
        dia = date.fromisoformat(c["dia"])
        if dia.replace(day=1) == agora.date().replace(day=1):
            return [_pedido_mes(dia, dia, parcial=True)]
    return []


def _registros(contagem: Counter, dias) -> list[dict]:
    registros = []
    for d in (d for d in dias if d >= HISTORICO_MIN):
        for uf in sorted(UFS.values()):
            focos = contagem.get((d, uf), 0)
            registros.append(obs(fonte=NOME, serie="inpe.focos_ref", entidade=uf, referencia=d, valor=focos,
                                 unidade="focos", extra={"satelite": SATELITE_REF, "focos": focos}))
    return registros


def _ler_mensal(texto, pedido: Pedido) -> tuple[list[dict], bytes]:
    c = pedido.contexto
    desde, ate = date.fromisoformat(c["desde"]), date.fromisoformat(c["ate"])
    dias = {d.isoformat(): d for d in _dias(desde, ate)}
    leitor = csv.DictReader(texto)
    if not {"data_hora_gmt", "satelite", "estado"} <= set(leitor.fieldnames or []):
        raise ErroFonte(f"INPE mensal: colunas inesperadas {leitor.fieldnames}")
    contagem: Counter = Counter()
    mes = desde.isoformat()[:7]
    tem_mes = False
    publicados: set[date] = set()   # dias com alguma linha (qualquer satélite) no arquivo
    saida = io.BytesIO()
    with gzip.GzipFile(fileobj=saida, mode="wb", mtime=0) as compactado:
        with io.TextIOWrapper(compactado, encoding="utf-8", newline="") as filtrado:
            escritor = csv.DictWriter(filtrado, fieldnames=leitor.fieldnames)
            escritor.writeheader()
            for linha in leitor:
                referencia = linha["data_hora_gmt"][:10]
                if referencia[:7] == mes:
                    tem_mes = True
                dia = dias.get(referencia)
                if dia is None:
                    continue
                publicados.add(dia)
                if linha["satelite"] == SATELITE_REF and (uf := _uf(linha["estado"])):
                    contagem[(dia, uf)] += 1
                    escritor.writerow(linha)
    if not tem_mes or (c["parcial"] and not publicados):
        raise ErroFonte(f"INPE mensal: sem dados publicados para {desde} a {ate}")
    # dia sem nenhuma linha no arquivo fica sem registro (lacuna visível), nunca "0 focos" inventado
    return _registros(contagem, sorted(publicados)), saida.getvalue()


def _mensal(pedido: Pedido, raw: bytes) -> tuple[list[dict], bytes]:
    if pedido.contexto["ext"] == "csv":
        with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", errors="replace", newline="") as texto:
            return _ler_mensal(texto, pedido)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            csvs = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
            if len(csvs) != 1 or csvs[0].file_size > MENSAL_MAX:
                raise ErroFonte("INPE mensal: esperado um CSV dentro do limite no ZIP")
            with zf.open(csvs[0]) as csv_bruto:
                with io.TextIOWrapper(csv_bruto, encoding="utf-8-sig", errors="replace", newline="") as texto:
                    return _ler_mensal(texto, pedido)
    except zipfile.BadZipFile as exc:
        raise ErroFonte("INPE mensal: ZIP inválido") from exc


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
    return _registros(c, [dia])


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
    return _registros(c, _dias(ini, fim))


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    c = pedido.contexto
    if c["tipo"] == "dia":
        return ler_dia(raw, date.fromisoformat(c["dia"]), agora)
    if c["tipo"] == "mes":
        return _mensal(pedido, raw)[0]
    return ler_ano(raw, c["ano"], date.fromisoformat(c["desde"]), date.fromisoformat(c["ate"]), agora)


def normalizar_e_reduzir(pedido: Pedido, raw: bytes, agora: datetime) -> tuple[list[dict], bytes]:
    """Guarda em CSV compactado os focos usados do mensal; o executor registra o hash original."""
    if pedido.contexto["tipo"] == "mes":
        return _mensal(pedido, raw)
    return normalizar(pedido, raw, agora), raw
