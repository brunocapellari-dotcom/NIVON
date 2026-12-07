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
SERIES = frozenset(s for s, *_ in CEPEA.values())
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


LEITORES = {"cepea": (lambda raw: linhas_xls(raw), registros_cepea, "application/vnd.ms-excel", (".xls",))}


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
                dataset_id=DATASET, origem=_origem(bucket, nome), raw=raw, tipo=tipo, registros=regs,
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
            regs = registros_cepea(linhas_xls(Path(f).read_bytes()), sha256="-", arquivo=Path(f).name, agora=agora)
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
