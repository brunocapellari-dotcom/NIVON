"""Porto de Santos (SPA/APS): Mensário Estatístico, movimento mensal por mercadoria.

Fonte: página pública "Mensário Estatístico" (portodesantos.com.br), uma tabela por ano com um link
por mês para o PDF (intranet.portodesantos.com.br/docs_codesp/doc_codesp_pdf_site.asp?id=N).
Página FL.24 "MOVIMENTO GERAL NO PORTO DE SANTOS - NO MÊS" (layout igual de 2010 a 2026):
linha por mercadoria com 9 colunas em toneladas: importação (longo curso, cabotagem, total),
exportação (idem) e total geral (idem). "-" = sem movimento (0 publicado pelo porto).

Série `porto_santos.movimento_mensal`, entidade = produto|sentido (importacao, exportacao, total);
valor = total (longo curso + cabotagem), conferido linha a linha; partes no extra. OBSERVADO.
Diário: os 2 últimos meses publicados (revisões). Carga histórica: NIVON_HISTORICO_DESDE/ATE.
"""
from __future__ import annotations

import html
import io
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal

from nivon.nucleo.periodo import INICIO_HISTORICO
from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "porto_santos"
DATASET = "PORTO_SANTOS_MENSARIO"
HOSTS = frozenset({"www.portodesantos.com.br", "intranet.portodesantos.com.br"})
SERIES = frozenset({"porto_santos.movimento_mensal"})
INDICE = "https://www.portodesantos.com.br/informacoes-operacionais/estatisticas/mensario-estatistico/"
RX_PDF = re.compile(r'href="(https://intranet\.portodesantos\.com\.br/docs_codesp/doc_codesp_pdf_site\.asp\?id=(\d{4,9}))"'
                    r'[^>]*>\s*([A-Za-zçÇ]{3})\s*<')
RX_ANO = re.compile(r'<th colspan="12">\s*(20\d{2})\s*</th>')
MESES = {m: i + 1 for i, m in enumerate(("jan", "fev", "mar", "abr", "mai", "jun",
                                          "jul", "ago", "set", "out", "nov", "dez"))}
HISTORICO_MIN = INICIO_HISTORICO  # piso do NIVON
MESES_DIARIO = 2
PDF_MIME = ("application/pdf", "application/octet-stream")
# rótulo da linha (sem acento, maiúsculo) -> produto
PRODUTOS = {"SOJA EM GRAOS": "soja", "MILHO": "milho", "FARELO DE SOJA": "farelo_soja",
            "SOJA PELETIZADA": "farelo_soja",  # nome do farelo nos mensários até ~2012
            "ACUCAR": "acucar", "ADUBO": "adubo", "TRIGO": "trigo", "SAL": "sal",
            "OLEO DE ORIGEM VEGETAL": "oleo_vegetal", "OLEO DIESEL E GASOLEO": "diesel",
            "ALCOOL": "etanol", "CARGA CONTEINERIZADA": "conteinerizada", "TOTAL GERAL": "total_geral"}
OBRIGATORIOS = {"soja", "milho", "total_geral"}
SENTIDOS = ("importacao", "exportacao", "total")
_NUM = r"(-|\d{1,3}(?:\.\d{3})*)"
RX_LINHA = re.compile(rf"^(.*?)\s+{_NUM}" + rf"\s+{_NUM}" * 8 + r"\s*$")
RX_REF = re.compile(r"ESTAT[IÍ]STICA\s*-\s*([A-Za-z]{3})\s*/\s*(\d{2})", re.IGNORECASE)
# rótulos de grupo que o PDF imprime na mesma linha da mercadoria (coluna da esquerda)
_GRUPOS = ("GRANEL ", "SOLIDOS ", "LIQUIDOS ", "A ", "CONSUMO ", "DE BORDO ")
MAX_LINHA_T = Decimal(60_000_000)


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def _rotulo(txt: str) -> str:
    r = _norm(txt)
    mudou = True
    while mudou:
        mudou = False
        for g in _GRUPOS:
            if r.startswith(g) and r not in PRODUTOS:
                r, mudou = r[len(g):], True
    return r


def _t(x: str) -> Decimal:
    return Decimal(0) if x == "-" else Decimal(x.replace(".", ""))


def indice(raw: bytes) -> dict[str, str]:
    """{AAAA-MM-01: url do PDF} a partir da página do mensário."""
    t = raw.decode("utf-8", errors="replace")
    anos = [(m.start(), int(m.group(1))) for m in RX_ANO.finditer(t)]
    if not anos:
        raise ErroFonte("Santos: página do mensário sem tabela por ano")
    out = {}
    for m in RX_PDF.finditer(t):
        ano = max((a for a in anos if a[0] < m.start()), default=None)
        mes = MESES.get(_norm(m.group(3)).lower())
        if ano is None or mes is None:
            continue
        out[f"{ano[1]}-{mes:02d}-01"] = html.unescape(m.group(1))
    if not out:
        raise ErroFonte("Santos: nenhum link de PDF no mensário")
    return out


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    ctx = {"tipo": "indice"}
    if hist:
        ctx.update(desde=f"{hist[0]:%Y-%m}-01", ate=f"{hist[1]:%Y-%m}-01")
    return [Pedido("indice", INDICE, ("text/html",), contexto=ctx)]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto["tipo"] != "indice":
        return []
    meses = indice(raw)
    if "desde" in pedido.contexto:
        escolha = [m for m in sorted(meses) if pedido.contexto["desde"] <= m <= pedido.contexto["ate"]]
    else:
        escolha = sorted(meses)[-MESES_DIARIO:]
    return [Pedido(f"mensario_{m[:7]}", meses[m], PDF_MIME, contexto={"tipo": "pdf", "referencia": m})
            for m in escolha]


def linhas_pdf(raw: bytes) -> list[str]:
    """Texto da página FL.24 (mês). Procura do fim para o começo: é a penúltima página."""
    if not raw.startswith(b"%PDF"):
        raise ErroFonte("Santos: resposta não é PDF")
    import pdfplumber  # extra [pdf] da imagem do coletor
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for pg in reversed(pdf.pages[-6:]):
            t = pg.extract_text() or ""
            n = _norm(t)
            if "MOVIMENTO GERAL NO PORTO DE SANTOS" in n and "NO MES" in n and "ACUMULADO" not in n:
                return t.splitlines()
    raise ErroFonte("Santos: página FL.24 (movimento geral no mês) não encontrada")


def ler(linhas: list[str], *, referencia: str, agora: datetime, url: str = "") -> list[dict]:
    ref = None
    for ln in linhas:
        m = RX_REF.search(ln)
        if m:
            mes = MESES.get(m.group(1).lower())
            if mes:
                ref = f"20{m.group(2)}-{mes:02d}-01"
            break
    if ref != referencia:
        raise ErroFonte(f"Santos: PDF de {ref} no link de {referencia}")
    if ref > f"{agora:%Y-%m}-01":
        raise ErroFonte(f"Santos: mês futuro {ref}")
    achados: dict[str, list[Decimal]] = {}
    rotulos: dict[str, set] = {}
    for ln in linhas:
        m = RX_LINHA.match(ln.strip())
        if not m:
            continue
        prod = PRODUTOS.get(_rotulo(m.group(1)))
        if prod is None:
            continue
        v = [_t(x) for x in m.groups()[1:]]
        for i in range(0, 9, 3):
            if v[i] + v[i + 1] != v[i + 2]:
                raise ErroFonte(f"Santos {ref}: {prod} longo curso + cabotagem != total")
        for i in range(3):
            if v[i] + v[i + 3] != v[i + 6]:
                raise ErroFonte(f"Santos {ref}: {prod} importação + exportação != total geral")
        if v[8] > MAX_LINHA_T:
            raise ErroFonte(f"Santos {ref}: {prod} fora de faixa")
        rot = _rotulo(m.group(1))
        if prod in achados:
            if rot in rotulos[prod]:
                raise ErroFonte(f"Santos {ref}: {prod} duplicado")
            v = [a + b for a, b in zip(achados[prod], v)]  # farelo: "Farelo de Soja" + "Soja Peletizada"
        rotulos.setdefault(prod, set()).add(rot)
        achados[prod] = v
    faltam = OBRIGATORIOS - set(achados)
    if faltam:
        raise ErroFonte(f"Santos {ref}: layout mudou, faltam {sorted(faltam)}")
    regs = []
    for prod, v in sorted(achados.items()):
        for k, sentido in enumerate(SENTIDOS):
            lc, cab, tot = v[3 * k: 3 * k + 3]
            regs.append(obs(fonte="porto_santos", serie="porto_santos.movimento_mensal",
                            entidade=f"{prod}|{sentido}", referencia=ref, valor=tot, unidade="t",
                            natureza="OBSERVADO",
                            extra={"produto": prod, "sentido": sentido, "longo_curso": str(lc),
                                   "cabotagem": str(cab), "pagina": "FL.24 movimento geral no mês",
                                   "url": url, "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] != "pdf":
        return []
    return ler(linhas_pdf(raw), referencia=pedido.contexto["referencia"], agora=agora, url=pedido.url)
