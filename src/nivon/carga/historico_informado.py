"""Históricos enviados pelo Bruno (planilhas baixadas das fontes) -> nivon_observacoes.

Arquivos em gs://<bucket>/entrada/historico/<assunto>/ (bucket privado; nunca no GitHub). Cada
assunto tem um leitor estrito; arquivo fora do formato aborta só aquele arquivo (os demais seguem) e
a execução sai PARCIAL, visível em saude_fontes.

Assunto "cepea": exportação "consulta" do site do CEPEA (.xls, aba "Plan 1"): título
"Produto | INDICADOR ...", linhas Nota/Fonte, cabeçalho "Data | À vista R$ | À vista US$" (algodão:
"Valor Real | Valor Dólar | 8/15/30 dias R$"; dólar: só R$) e uma linha por dia (dd/mm/aaaa, número
com vírgula). As séries do boletim mantêm a mesma identidade do coletor diário (serie|entidade|dia):
o histórico completa o passado e a coleta diária segue a partir dele.

Prêmio Paranaguá: não existe série pública de prêmio; o boletim usa o prêmio implícito (INFERIDO) do
coletor diário (CEPEA Paranaguá US$/sc -> US¢/bu menos CBOT ZS=F do mesmo dia). O histórico é
reconstruído com o MESMO cálculo (`cepea.consolidar`) a partir da planilha de soja Paranaguá e do
fechamento diário ZS=F (Yahoo, mesmo host do coletor diário), em carga própria cuja evidência RAW é o
JSON do Yahoo e cujos campos apontam o arquivo CEPEA usado.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import unicodedata
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from nivon.fontes.base import ErroFonte, decimal, obs

NOME = "historico_informado"
PREFIXO_GCS = "entrada/historico/"
MAX_ARQUIVO = 20_000_000
MIN_LINHAS = 20

# título normalizado (sem acento, maiúsculo) -> (série, entidade, unidade, faixa do valor em R$)
CEPEA = {
    "SOJA | INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUA":
        ("cepea.soja_paranagua", "paranagua", "R$/sc 60 kg", (20, 600)),
    "SOJA | INDICADOR DA SOJA CEPEA/ESALQ - PARANA":
        ("cepea.soja_parana", "parana", "R$/sc 60 kg", (20, 600)),
    "MILHO | INDICADOR DO MILHO ESALQ/BM&FBOVESPA":
        ("cepea.milho_campinas", "campinas", "R$/sc 60 kg", (8, 300)),
    "ACUCAR | INDICADOR DO ACUCAR CRISTAL BRANCO CEPEA/ESALQ - SAO PAULO":
        ("cepea.acucar_cristal", "sao_paulo", "R$/sc 50 kg", (20, 600)),
    "ACUCAR | INDICADOR ACUCAR CRISTAL - SANTOS (FOB)":
        ("cepea.acucar_santos_fob", "santos", "R$/sc 50 kg", (20, 600)),
    "TRIGO | PRECO MEDIO DO TRIGO CEPEA/ESALQ - PARANA":
        ("cepea.trigo_parana", "parana", "R$/t", (200, 5000)),
    "ALGODAO | INDICADOR DO ALGODAO EM PLUMA CEPEA/ESALQ - PRAZO DE 8 DIAS":
        ("cepea.algodao_pluma", "8_dias", "centavos de R$/lp", (50, 1500)),
    "DOLAR | DOLAR":
        ("cepea.dolar", "cepea", "R$/US$", (1, 20)),
}
DATASET = "CEPEA_HISTORICO_INFORMADO_XLS"


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def ler_cepea(linhas: list[list[str]], *, hoje: date) -> tuple[tuple, list[tuple[date, Decimal, Decimal | None]]]:
    """Linhas da planilha (texto) -> (definição da série, [(dia, R$, US$)]). Fail-closed."""
    if len(linhas) < 4 + MIN_LINHAS:
        raise ErroFonte("CEPEA histórico: planilha curta demais")
    titulo = _norm(linhas[0][0])
    if titulo not in CEPEA:
        raise ErroFonte(f"CEPEA histórico: indicador não reconhecido: {titulo[:80]}")
    serie, entidade, unidade, (lo, hi) = CEPEA[titulo]
    cab = [_norm(c) for c in linhas[3]]
    if cab[0] != "DATA" or not (cab[1] in ("A VISTA R$", "VALOR REAL")):
        raise ErroFonte(f"CEPEA histórico: cabeçalho inesperado {linhas[3][:3]}")
    col_usd = next((i for i, c in enumerate(cab) if c in ("A VISTA US$", "VALOR DOLAR")), None)
    if _norm(linhas[2][0]) != "FONTE" or _norm(linhas[2][1]) != "CEPEA":
        raise ErroFonte("CEPEA histórico: linha 'Fonte | Cepea' ausente")
    out, vistos = [], set()
    for n, lin in enumerate(linhas[4:], start=5):
        if not any(str(c).strip() for c in lin):
            continue
        try:
            dia = datetime.strptime(str(lin[0]).strip(), "%d/%m/%Y").date()
        except ValueError as exc:
            raise ErroFonte(f"CEPEA histórico: data inválida na linha {n}: {str(lin[0])[:20]}") from exc
        if dia > hoje or dia < date(1990, 1, 1):
            raise ErroFonte(f"CEPEA histórico: data fora do intervalo na linha {n}: {dia}")
        if dia in vistos:
            raise ErroFonte(f"CEPEA histórico: dia repetido {dia}")
        vistos.add(dia)
        brl = decimal(str(lin[1]), decimal_br=True) if str(lin[1]).strip() else None
        usd = (decimal(str(lin[col_usd]), decimal_br=True)
               if col_usd is not None and str(lin[col_usd]).strip() else None)
        if brl is None:
            continue
        if not Decimal(lo) <= brl <= Decimal(hi):
            raise ErroFonte(f"CEPEA histórico: {serie} fora de faixa em {dia}: {brl}")
        out.append((dia, brl, usd))
    if len(out) < MIN_LINHAS:
        raise ErroFonte("CEPEA histórico: poucas linhas com valor")
    return CEPEA[titulo], out


def linhas_xls(raw: bytes) -> list[list[str]]:
    """Primeira aba do .xls do CEPEA. O site grava o arquivo com a tabela de setores fora do padrão;
    xlrd aceita com ignore_workbook_corruption (só pula a checagem dessa tabela, o conteúdo é lido)."""
    if not raw.startswith(b"\xd0\xcf\x11\xe0") or len(raw) > MAX_ARQUIVO:
        raise ErroFonte("histórico: arquivo não é .xls (Excel 97-2003) ou acima do limite")
    import xlrd  # extra [excel] da imagem do coletor
    with contextlib.redirect_stdout(io.StringIO()):
        wb = xlrd.open_workbook(file_contents=raw, ignore_workbook_corruption=True, logfile=io.StringIO(),
                                on_demand=True)
    sh = wb.sheet_by_index(0)
    return [[str(c.value) for c in sh.row(r)] for r in range(sh.nrows)]


def registros_cepea(linhas, *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    (serie, entidade, unidade, _), dias = ler_cepea(linhas, hoje=agora.date())
    titulo = str(linhas[0][0]).split("|", 1)[-1].strip()
    return [obs(fonte="cepea", serie=serie, entidade=entidade, referencia=dia, valor=brl, unidade=unidade,
                extra={"valor_usd": None if usd is None else str(usd), "indicador": titulo,
                       "licenca": "CC BY-NC 4.0", "origem_arquivo": "planilha CEPEA enviada pelo Bruno",
                       "arquivo": arquivo, "arquivo_sha256": sha256, "data_coleta": agora.isoformat()})
            for dia, brl, usd in dias]


YAHOO_ZS = "https://query1.finance.yahoo.com/v8/finance/chart/ZS%3DF?period1={a}&period2={b}&interval=1d"
DATASET_PREMIO = "CEPEA_PREMIO_HISTORICO_INFERIDO"


def baixar_cbot(inicio: date, fim: date) -> tuple[str, bytes]:
    """Fechamentos diários ZS=F cobrindo [inicio, fim] (host permitido do coletor CEPEA)."""
    from nivon.fontes import base, cepea
    a = int(datetime(inicio.year, inicio.month, inicio.day, tzinfo=timezone.utc).timestamp())
    b = int(datetime(fim.year, fim.month, fim.day, tzinfo=timezone.utc).timestamp()) + 2 * 86400
    url = YAHOO_ZS.format(a=a, b=b)
    raw, _ = base.baixar(base.Pedido("ZS=F", url, ("application/json",)), cepea.HOSTS)
    return url, raw


def registros_premio(regs: list[dict], raw_cbot: bytes, *, agora: datetime, arquivo: str, sha256: str) -> list[dict]:
    """Prêmio implícito Paranaguá pelo mesmo cálculo do coletor diário; exige cobertura CBOT."""
    from nivon.fontes import cepea
    soja = [r for r in regs if r["campos"]["serie"] == "cepea.soja_paranagua"]
    out = [r for r in cepea.consolidar(soja + cepea._cbot(raw_cbot, agora), agora)
           if r["campos"]["serie"] == "cepea.premio_paranagua"]
    com_usd = sum(1 for r in soja if r["campos"].get("valor_usd") is not None)
    if com_usd and len(out) < 0.9 * com_usd:   # feriados nos EUA tiram poucos dias; mais que isso = série CBOT curta
        raise ErroFonte(f"prêmio: CBOT cobre só {len(out)} de {com_usd} dias da planilha")
    for r in out:
        r["campos"].update({"origem_cepea_arquivo": arquivo, "origem_cepea_sha256": sha256,
                            "reconstrucao_historica": True})
    return out


# ---------------------------------------------------------------- IMEA
# Planilha consolidada que o IMEA envia (.xlsx): abas "indicadores diarios", "indicadores semanais",
# "frete", "semeadura", "colheita"; colunas localizadas pelo nome do cabeçalho. Séries PRÓPRIAS da
# planilha (imea.preco_mt_*, imea.frete_rota, ...): a planilha traz média MT e o coletor diário traz
# Sorriso, então nada aqui reaproveita a identidade do coletor diário. Linhas de outras fontes que a
# planilha repete (CEPEA, CME, PTAX) são puladas: essas séries vêm das fontes originais.
DATASET_IMEA = "IMEA_HISTORICO_INFORMADO_XLSX"
_PREMIO_UN = {"₵US$/BU": 1, "¢US$/BU": 1, "US¢/BU": 1, "US$/BU": 100}
IMEA_DIARIO = {  # (produto, informação) -> (série, unidades aceitas {unidade: fator}, unidade final, faixa)
    ("SOJA", "PRECO MEDIO SOJA DISPONIVEL"): ("imea.preco_mt_soja", {"R$/SC": 1}, "R$/sc", (20, 500)),
    ("MILHO", "PRECO MEDIO MILHO DISPONIVEL"): ("imea.preco_mt_milho", {"R$/SC": 1}, "R$/sc", (5, 300)),
    ("ALGODAO", "PRECO MEDIO PLUMA"): ("imea.preco_mt_pluma", {"R$/@": 1}, "R$/@", (30, 600)),
    ("SOJA", "PREMIO PORTUARIO - SANTOS SOJA"): ("imea.premio_santos_soja", _PREMIO_UN, "US¢/bu", (-500, 800)),
    ("MILHO", "PREMIO PORTUARIO - SANTOS MILHO"): ("imea.premio_santos_milho", _PREMIO_UN, "US¢/bu", (-500, 800)),
}
IMEA_OUTRAS_FONTES = {"INDICADOR CEPEA", "CEPEA", "DOLAR COMPRA PTAX", "SOJA - CONTRATO CORRENTE",
                      "MILHO - CONTRATO CORRENTE"}
IMEA_SEMANAL = {"CAROCO DISPONIVEL", "TORTA DE ALGODAO", "OLEO DE ALGODAO", "FARELO DE SOJA", "OLEO DE SOJA"}
IMEA_FRETE = {"FRETE GRAOS": "graos", "FRETE PLUMA": "pluma"}
IMEA_SERIES = frozenset({s for s, *_ in IMEA_DIARIO.values()} |
                        {"imea.subprodutos", "imea.frete_rota", "imea.semeadura", "imea.colheita"})
SERIES = frozenset(s for s, *_ in CEPEA.values()) | IMEA_SERIES
_ABAS = {"INDICADORES DIARIOS": ("DATA", "PRODUTO", "INFORMACAO", "LOCAL", "UNIDADE", "FONTE", "DADO"),
         "INDICADORES SEMANAIS": ("DATA", "PRODUTO", "INFORMACAO", "LOCAL", "UNIDADE", "FONTE", "DADO"),
         "FRETE": ("DATA", "TIPO_FRETE", "ORIGEM", "DESTINO", "FRETE", "UNIDADE"),
         "SEMEADURA": ("DATA", "PRODUTO", "SAFRA", "TOTAL MT"),
         "COLHEITA": ("DATA", "PRODUTO", "SAFRA", "TOTAL MT")}
_REGIOES = ("CENTRO-SUL", "MEDIO-NORTE", "NORDESTE", "NOROESTE", "NORTE", "OESTE", "SUDESTE", "TOTAL MT")


def abas_xlsx(raw: bytes) -> dict[str, list[tuple]]:
    """Abas do .xlsx (nome normalizado -> linhas). Assinatura ZIP conferida antes do openpyxl."""
    if not raw.startswith(b"PK\x03\x04") or len(raw) > MAX_ARQUIVO:
        raise ErroFonte("histórico: arquivo não é .xlsx ou acima do limite")
    import openpyxl  # extra [excel] da imagem do coletor
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        return {_norm(ws.title): list(ws.iter_rows(values_only=True)) for ws in wb.worksheets}
    finally:
        wb.close()


def _dia(v, hoje: date) -> date:
    if isinstance(v, datetime):
        d = v.date()
    elif isinstance(v, date):
        d = v
    elif isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 80000:
        d = date.fromordinal(date(1899, 12, 30).toordinal() + int(v))   # número de série do Excel
    else:
        try:
            d = datetime.strptime(str(v).strip()[:10], "%d/%m/%Y" if "/" in str(v) else "%Y-%m-%d").date()
        except ValueError as exc:
            raise ErroFonte(f"IMEA histórico: data inválida {str(v)[:20]}") from exc
    if d > hoje or d < date(2000, 1, 1):
        raise ErroFonte(f"IMEA histórico: data fora do intervalo {d}")
    return d


def _num(v) -> Decimal | None:
    if v is None or str(v).strip() in ("", "-"):
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return Decimal(repr(float(v))) if isinstance(v, float) else Decimal(v)
    return decimal(str(v), decimal_br="," in str(v))


def ler_imea(abas: dict[str, list[tuple]], *, hoje: date) -> tuple[list[tuple], dict]:
    """Abas -> [(série, entidade, dia, valor, unidade, extra)] + resumo (abas, pulados). Fail-closed."""
    out, resumo = [], {"abas": {}, "outras_fontes": 0, "nao_mapeados": Counter(), "abas_desconhecidas": []}
    for nome, linhas in abas.items():
        if nome not in _ABAS:
            resumo["abas_desconhecidas"].append(nome)
            continue
        cab = [_norm(c) if c is not None else "" for c in (linhas[0] if linhas else ())]
        falta = [c for c in _ABAS[nome] if c not in cab]
        if falta:
            raise ErroFonte(f"IMEA histórico: aba '{nome}' sem colunas {falta}")
        col = {c: cab.index(c) for c in cab if c}
        antes = len(out)
        for lin in linhas[1:]:
            if not any(c is not None and str(c).strip() for c in lin):
                continue
            g = lambda c: lin[col[c]] if col[c] < len(lin) else None  # noqa: E731
            dia = _dia(g("DATA"), hoje)
            if nome in ("INDICADORES DIARIOS", "INDICADORES SEMANAIS"):
                prod, info, local, un = _norm(g("PRODUTO")), _norm(g("INFORMACAO")), str(g("LOCAL") or ""), _norm(g("UNIDADE"))
                v = _num(g("DADO"))
                if v is None:
                    continue
                extra = {"informacao": g("INFORMACAO"), "fonte_original": g("FONTE"), "aba": nome.lower()}
                if nome == "INDICADORES DIARIOS" and (prod, info) in IMEA_DIARIO:
                    serie, unidades, unidade, (lo, hi) = IMEA_DIARIO[(prod, info)]
                    if un not in unidades:
                        raise ErroFonte(f"IMEA histórico: {serie} com unidade inesperada {un}")
                    v = (v * unidades[un]).quantize(Decimal("0.0001"))
                    if unidade == "US¢/bu" and unidades[un] != 1:
                        extra["unidade_original"] = g("UNIDADE")
                    ent = _slug(local)
                elif nome == "INDICADORES SEMANAIS" and info in IMEA_SEMANAL:
                    serie, unidade, (lo, hi) = "imea.subprodutos", "R$/t", (100, 30000)
                    if un != "R$/T":
                        raise ErroFonte(f"IMEA histórico: {info} com unidade inesperada {un}")
                    ent = f"{_slug(info)}|{_slug(local)}"
                elif info in IMEA_OUTRAS_FONTES:
                    resumo["outras_fontes"] += 1
                    continue
                else:
                    resumo["nao_mapeados"][f"{prod}|{info}|{un}"] += 1
                    continue
                if not Decimal(lo) <= v <= Decimal(hi):
                    raise ErroFonte(f"IMEA histórico: {serie} fora de faixa em {dia}: {v}")
                out.append((serie, ent, dia, v, unidade, extra))
            elif nome == "FRETE":
                tipo = IMEA_FRETE.get(_norm(g("TIPO_FRETE")))
                v = _num(g("FRETE"))
                if tipo is None:
                    resumo["nao_mapeados"][f"FRETE|{_norm(g('TIPO_FRETE'))}"] += 1
                    continue
                if v is None:
                    continue
                if _norm(g("UNIDADE")) != "R$/T" or not Decimal(5) <= v <= Decimal(2000):
                    raise ErroFonte(f"IMEA histórico: frete com unidade/faixa inválida em {dia}: {v}")
                out.append(("imea.frete_rota", f"{_slug(str(g('ORIGEM')))}|{_slug(str(g('DESTINO')))}|{tipo}", dia,
                            v, "R$/t", {"origem": g("ORIGEM"), "destino": g("DESTINO"), "tipo_frete": g("TIPO_FRETE")}))
            else:
                serie = "imea.semeadura" if nome == "SEMEADURA" else "imea.colheita"
                prod, safra = _slug(str(g("PRODUTO"))), str(g("SAFRA") or "").strip()
                if not re.fullmatch(r"\d{2}/\d{2}", safra):
                    raise ErroFonte(f"IMEA histórico: safra inválida {safra[:10]}")
                for reg in _REGIOES:
                    if reg not in col:
                        continue
                    v = _num(g(reg))
                    if v is None:
                        continue
                    if not Decimal(0) <= v <= Decimal("1.0001"):
                        raise ErroFonte(f"IMEA histórico: {serie} fora de 0..1 em {dia}: {v}")
                    out.append((serie, f"{prod}|{safra}|{_slug(reg)}", dia, (v * 100).quantize(Decimal("0.01")),
                                "%", {"safra": safra, "regiao": reg}))
        resumo["abas"][nome.lower()] = len(out) - antes
    if not resumo["abas"]:
        raise ErroFonte("IMEA histórico: nenhuma aba reconhecida")
    if len(out) < MIN_LINHAS:
        raise ErroFonte("IMEA histórico: poucas linhas com valor")
    vistos = {}
    for serie, ent, dia, v, *_ in out:
        k = (serie, ent, dia)
        if k in vistos and vistos[k] != v:
            raise ErroFonte(f"IMEA histórico: valores conflitantes para {serie}|{ent}|{dia}")
        vistos[k] = v
    resumo["nao_mapeados"] = dict(resumo["nao_mapeados"].most_common(15))
    return out, resumo


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9/]+", "_", _norm(s).lower()).strip("_")


def registros_imea(abas, *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    linhas, _ = ler_imea(abas, hoje=agora.date())
    unicos = {}
    for serie, ent, dia, v, unidade, extra in linhas:
        unicos[(serie, ent, dia)] = obs(
            fonte="imea", serie=serie, entidade=ent, referencia=dia, valor=v, unidade=unidade, natureza="INFORMADO",
            extra={**extra, "origem_arquivo": "planilha IMEA enviada pelo Bruno", "arquivo": arquivo,
                   "arquivo_sha256": sha256, "data_coleta": agora.isoformat()})
    return list(unicos.values())


LEITORES = {"cepea": (lambda raw: linhas_xls(raw), registros_cepea, "application/vnd.ms-excel", (".xls",)),
            # .xlsx não está na lista fechada de MIME do ledger: guardado como binário (como o PDF de fretes)
            "imea": (abas_xlsx, registros_imea, "application/octet-stream", (".xlsx",))}
DATASETS = {"cepea": DATASET, "imea": DATASET_IMEA}


def _arquivos_gcs(bucket: str):
    from google.cloud import storage
    for b in storage.Client().list_blobs(bucket, prefix=PREFIXO_GCS):
        partes = b.name[len(PREFIXO_GCS):].split("/")
        if len(partes) != 2 or partes[0] not in LEITORES or not partes[1]:
            continue
        if not partes[1].lower().endswith(LEITORES[partes[0]][3]):
            continue
        if (b.size or 0) > MAX_ARQUIVO:
            raise ErroFonte(f"histórico: {b.name} acima do limite")
        yield b.name, b.download_as_bytes()


def executar(*, base, projeto, dataset, bucket, agora=None, ler=None, carregar=None, preflight=None,
             cbot=None) -> dict:
    from nivon.carga import cadeia_observacoes
    from nivon.carga.fretes_informados import _origem
    agora = agora or datetime.now(timezone.utc)
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket, checker=preflight, erro=ErroFonte)
    cargas, falhas = [], {}
    for i, (nome, raw) in enumerate((ler or _arquivos_gcs)(bucket)):
        assunto = nome[len(PREFIXO_GCS):].split("/")[0]
        abrir, montar, tipo, _ = LEITORES[assunto]
        sha = hashlib.sha256(raw).hexdigest()
        try:
            regs = montar(abrir(raw), sha256=sha, arquivo=nome.rsplit("/", 1)[-1], agora=agora)
            series = Counter(r["campos"]["serie"] for r in regs)
            r = (carregar or cadeia_observacoes.carregar)(
                base=Path(base) / f"arq{i}", projeto=projeto, dataset=dataset, bucket=bucket,
                dataset_id=DATASETS[assunto], origem=_origem(bucket, nome), raw=raw, tipo=tipo, registros=regs,
                coletado_em=agora, nome_stage=f"historico_{assunto}.jsonl", erro=ErroFonte)
            cargas.append({"arquivo": nome, "sha256": sha, "series": dict(series), "carga": r})
        except ErroFonte as exc:
            falhas[nome] = str(exc)[:300]
            continue
        if "cepea.soja_paranagua" not in series:
            continue
        try:
            refs = sorted(x["referencia"] for x in regs)
            url, raw_cbot = (cbot or baixar_cbot)(date.fromisoformat(refs[0]), date.fromisoformat(refs[-1]))
            premios = registros_premio(regs, raw_cbot, agora=agora, arquivo=nome.rsplit("/", 1)[-1], sha256=sha)
            r = (carregar or cadeia_observacoes.carregar)(
                base=Path(base) / f"arq{i}_premio", projeto=projeto, dataset=dataset, bucket=bucket,
                dataset_id=DATASET_PREMIO, origem=url, raw=raw_cbot, tipo="application/json", registros=premios,
                coletado_em=agora, nome_stage="historico_cepea_premio.jsonl", erro=ErroFonte)
            cargas.append({"arquivo": nome + "#premio", "sha256": hashlib.sha256(raw_cbot).hexdigest(),
                           "series": {"cepea.premio_paranagua": len(premios)}, "carga": r})
        except ErroFonte as exc:
            falhas[nome + "#premio"] = str(exc)[:300]
    status = "PARCIAL" if falhas and cargas else "FALHA" if falhas else "OK" if cargas else "SEM_DADO_NOVO"
    return {"fonte": NOME, "status": status, "arquivos": len(cargas), "cargas": cargas, "falhas": falhas}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: históricos enviados (entrada/historico/) -> nivon_observacoes")
    p.add_argument("--base", required=True)
    p.add_argument("--executar", action="store_true")
    p.add_argument("--arquivo", nargs="*", help="planilhas locais para conferir a leitura (não grava nada)")
    a = p.parse_args(argv)
    if a.arquivo:
        agora = datetime.now(timezone.utc)
        for f in a.arquivo:
            raw = Path(f).read_bytes()
            if raw.startswith(b"PK\x03\x04"):
                linhas, resumo = ler_imea(abas_xlsx(raw), hoje=agora.date())
                por = {}
                for serie, ent, dia, *_ in linhas:
                    x = por.setdefault(serie, [0, dia, dia, set()])
                    x[0] += 1
                    x[1], x[2] = min(x[1], dia), max(x[2], dia)
                    x[3].add(ent)
                print(json.dumps({"arquivo": Path(f).name, **resumo}, ensure_ascii=False, default=str))
                for serie, (n, de, ate, ents) in sorted(por.items()):
                    print(f"{serie:28} {n:6} linhas  {de} .. {ate}  {len(ents)} entidades")
                continue
            regs = registros_cepea(linhas_xls(raw), sha256="-", arquivo=Path(f).name, agora=agora)
            refs = sorted(r["referencia"] for r in regs)
            print(json.dumps({"arquivo": Path(f).name, "serie": regs[0]["campos"]["serie"], "dias": len(regs),
                              "de": refs[0], "ate": refs[-1]}, ensure_ascii=False))
        return 0
    if not a.executar:
        print(json.dumps({"status": "PLANO_SEM_REDE", "fonte": NOME, "gcs": PREFIXO_GCS + "<assunto>/"}))
        return 0
    env = os.environ
    if env.get("NIVON_FONTES_BOLETIM_WRITE_APPROVED") != "true":
        raise PermissionError("gate de escrita das fontes do boletim fechado")
    Path(a.base).mkdir(parents=True, exist_ok=True)
    r = executar(base=a.base, projeto=env.get("NIVON_BQ_PROJECT"), dataset=env.get("NIVON_BQ_DATASET"),
                 bucket=env.get("NIVON_GCS_BUCKET"))
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0 if r["status"] in ("OK", "SEM_DADO_NOVO") else 1


if __name__ == "__main__":
    raise SystemExit(main())
