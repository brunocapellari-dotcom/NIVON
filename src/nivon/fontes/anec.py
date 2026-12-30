"""ANEC (Associação Nacional dos Exportadores de Cereais): embarques de grãos por porto e mês.

Fonte: PDF semanal "Shipment Flow" (dados Cargonave compilados pela ANEC), publicado nas
estatísticas públicas de anec.com.br, sem login. Termos de uso não explícitos: uso interno da IA
por decisão do Bruno em 03/12/2026 (config/fontes.yaml, direito_uso=uso_interno_ia).

Fluxo: sitemap das estatísticas -> página "Estatísticas - Semana NN - AAAA" mais recente -> PDF.
Tabelas lidas pela POSIÇÃO das colunas (pdfplumber): célula vazia não desloca valores.
  - anec.embarque_semanal: t por produto|porto (e produto|total), semana anterior (INFORMADO)
    e semana corrente pela programação de navios (PROJETADO); referência = início da semana.
  - anec.embarque_mensal: t por produto no mês; mês com "*" = estimativa pela programação
    (PROJETADO), demais INFORMADO; referência = 1º dia do mês.
"-" na tabela = zero declarado; célula vazia = ausência (não vira registro).
Só se admite "Total Products" sem título após os seis produtos mensais na ordem esperada,
com uma única coluna alinhada cuja soma confere em cada mês com valores e no total anual.
Outras colunas sem título ou somas divergentes geram ErroFonte.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, obs

NOME = "anec"
DATASET = "ANEC_SHIPMENT_FLOW"
HOSTS = frozenset({"anec.com.br"})
SERIES = frozenset({"anec.embarque_semanal", "anec.embarque_mensal"})
# Desde 12/2026 as páginas semanais ficam em /estatistica/ (antes /biblioteca/), com o nome
# "estatisticas-semana-NN-AAAA" ou "shipment-flow-anec-week-NN-AAAA".
SITEMAP = "https://anec.com.br/wp-sitemap-posts-cpt_estatistica-1.xml"
RX_PAGINA = re.compile(r"<loc>(https://anec\.com\.br/(?:estatistica|biblioteca)/"
                       r"(?:estatisticas-semana|shipment-flow-anec-week)-(\d{1,2})-(20\d{2})/)</loc>")
RX_PDF = re.compile(r'href="(https://anec\.com\.br/[^"]+\.pdf)"', re.I)
PRODUTOS = {"SOYBEAN": "soja", "SOYBEAN MEAL": "farelo_soja", "MAIZE": "milho", "WHEAT": "trigo",
            "DDGS": "ddgs", "SORGHUM": "sorgo", "TOTAL PRODUCTS": "total"}
MESES = {m: i for i, m in enumerate(("JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
                                     "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"), 1)}
MES_CURTO = {k[:3]: v for k, v in MESES.items()}
RX_SEMANA = re.compile(r"\(\s*(\d{1,2})(?:ST|ND|RD|TH)?\s*([A-Z]{3})?\s*TO\s*(\d{1,2})(?:ST|ND|RD|TH)?\s*([A-Z]{3})\s*\)")
RX_NUM = re.compile(r"^(\d{1,3}(?:\.\d{3})*|-)$")
TOLERANCIA_X = 40  # pt entre o centro do número e o centro do cabeçalho da coluna
MAX_T = Decimal(40_000_000)


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("sitemap", SITEMAP, ("application/xml", "text/xml"), contexto={"tipo": "sitemap"})]


def escolher_pagina(xml: str) -> tuple[str, int, int]:
    achadas = [(int(a), int(s), u) for u, s, a in RX_PAGINA.findall(xml)]
    if not achadas:
        raise ErroFonte("ANEC: nenhuma página 'estatisticas-semana' no sitemap")
    a, s, u = max(achadas)
    return u, s, a


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    tipo = pedido.contexto["tipo"]
    if tipo == "sitemap":
        u, s, a = escolher_pagina(raw.decode("utf-8", errors="replace"))
        return [Pedido("pagina", u, ("text/html",), contexto={"tipo": "pagina", "semana": s, "ano": a})]
    if tipo == "pagina":
        pdfs = sorted(set(RX_PDF.findall(raw.decode("utf-8", errors="replace"))))
        if len(pdfs) != 1:
            raise ErroFonte(f"ANEC: esperado 1 PDF na página da semana, achados {len(pdfs)}")
        return [Pedido("pdf", pdfs[0], ("application/pdf",),
                       contexto={**pedido.contexto, "tipo": "pdf", "pagina": pedido.url})]
    return []


# ---------- leitura do PDF por posição ----------

def _linhas(palavras: list[dict]) -> list[list[dict]]:
    """Agrupa palavras por linha (tolerância de 3 pt) e junta números partidos ('1' + '5.768.042')."""
    linhas: list[list[dict]] = []
    for w in sorted(palavras, key=lambda w: (round(w["top"]), w["x0"])):
        if linhas and abs(linhas[-1][0]["top"] - w["top"]) <= 3:
            linhas[-1].append(dict(w))
        else:
            linhas.append([dict(w)])
    out = []
    for ln in linhas:
        ln.sort(key=lambda w: w["x0"])
        juntas: list[dict] = []
        for w in ln:
            p = juntas[-1] if juntas else None
            if (p and w["x0"] - p["x1"] < 1.5 and re.fullmatch(r"[\d.]+", p["text"])
                    and re.fullmatch(r"[\d.]+", w["text"])):
                p["text"] += w["text"]
                p["x1"] = w["x1"]
            else:
                juntas.append(w)
        out.append(juntas)
    return out


def _texto(ln: list[dict]) -> str:
    return " ".join(w["text"] for w in ln)


def _valor(t: str, limite: Decimal = MAX_T) -> Decimal:
    if t == "-":
        return Decimal(0)
    v = Decimal(t.replace(".", ""))
    if v > limite:
        raise ErroFonte(f"ANEC: tonelagem fora de faixa {t}")
    return v


def _confere(soma: Decimal, total: Decimal) -> bool:
    """Totais da ANEC vêm de valores com casas decimais arredondados: aceita até 10 t ou 0,01%."""
    return abs(soma - total) <= max(Decimal(10), total * Decimal("0.0001"))


def _colunas(ln: list[dict]) -> list[tuple[float, str]]:
    """Cabeçalho -> [(centro_x, produto)], juntando 'Soybean meal' / 'Total Products'."""
    cols, i = [], 0
    while i < len(ln):
        a = _norm(ln[i]["text"])
        b = _norm(ln[i + 1]["text"]) if i + 1 < len(ln) else ""
        if f"{a} {b}" in PRODUTOS:
            cols.append(((ln[i]["x0"] + ln[i + 1]["x1"]) / 2, PRODUTOS[f"{a} {b}"]))
            i += 2
        elif a in PRODUTOS:
            cols.append(((ln[i]["x0"] + ln[i]["x1"]) / 2, PRODUTOS[a]))
            i += 1
        else:
            i += 1
    return cols


def _celulas(ln: list[dict], cols: list[tuple[float, str]], limite: Decimal = MAX_T) -> dict[int, Decimal]:
    out = {}
    for w in ln:
        if not RX_NUM.match(w["text"]):
            continue
        centro = (w["x0"] + w["x1"]) / 2
        idx = min(range(len(cols)), key=lambda k: abs(cols[k][0] - centro))
        if abs(cols[idx][0] - centro) > TOLERANCIA_X:
            raise ErroFonte(f"ANEC: número {w['text']} fora de qualquer coluna (x={centro:.0f})")
        if idx in out:
            raise ErroFonte(f"ANEC: dois números na mesma coluna ({w['text']})")
        out[idx] = _valor(w["text"], limite)
    return out


def _fim_da_semana(ano: int, mes: int, dia: int, semana: int | None) -> date:
    """A tabela não traz o ano. Na virada, vale o ano que deixa a data mais perto da semana da edição."""
    if semana is None:
        return date(ano, mes, dia)
    edicao = date(ano, 1, 4) + timedelta(weeks=semana - 1)
    candidatas = []
    for a in (ano - 1, ano, ano + 1):
        try:
            candidatas.append(date(a, mes, dia))
        except ValueError:  # 29/02 fora de ano bissexto
            continue
    fim = min(candidatas, key=lambda d: abs(d - edicao), default=None)
    if fim is None or abs(fim - edicao) > timedelta(days=60):
        raise ErroFonte(f"ANEC: datas da tabela longe da semana {semana}/{ano}")
    return fim


def _datas_semana(texto: str, ano: int, semana: int | None = None) -> list[date]:
    out = []
    for d1, m1, d2, m2 in RX_SEMANA.findall(_norm(texto)):
        fim = _fim_da_semana(ano, MES_CURTO[m2], int(d2), semana)
        ini_mes = MES_CURTO[m1 or m2]
        ini = date(fim.year if ini_mes <= fim.month else fim.year - 1, ini_mes, int(d1))
        if not 5 <= (fim - ini).days <= 7:
            raise ErroFonte(f"ANEC: semana inválida {ini}..{fim}")
        out.append(ini)
    return out


def ler_semanal(linhas: list[list[dict]], ano: int, agora: datetime, base: dict) -> list[dict]:
    cab = next((i for i, ln in enumerate(linhas) if ln and _norm(ln[0]["text"]) == "PORT"), None)
    if cab is None:
        raise ErroFonte("ANEC semanal: cabeçalho PORT ausente")
    cols = _colunas(linhas[cab])
    if len(cols) != 12 or [p for _, p in cols[:6]] != [p for _, p in cols[6:]]:
        raise ErroFonte(f"ANEC semanal: colunas inesperadas {[p for _, p in cols]}")
    # rótulos "Last Week" / "Current Week*" e as datas ficam acima do cabeçalho
    acima = linhas[max(0, cab - 4):cab]
    rot = sorted((w["x0"], _norm(w["text"])) for ln in acima for w in ln if _norm(w["text"]) in ("LAST", "CURRENT"))
    periodos = []  # datas da linha, da esquerda para a direita
    for ln in acima:
        ds = _datas_semana(_texto(ln), ano, base.get("semana_anec"))
        if len(ds) == 2:
            periodos = ds
    if len(rot) != 2 or len(periodos) != 2:
        raise ErroFonte("ANEC semanal: rótulos/datas das semanas não encontrados")
    if periodos[1] - periodos[0] != timedelta(days=7):
        raise ErroFonte(f"ANEC semanal: semanas não consecutivas {periodos[0]} e {periodos[1]}")
    meio = (cols[5][0] + cols[6][0]) / 2
    blocos = {}
    for (x, nome), ini in zip(rot, periodos):
        lado = 0 if x < meio else 1
        blocos[lado] = ("PROJETADO" if nome == "CURRENT" else "INFORMADO", ini, nome.lower())
    if set(blocos) != {0, 1} or blocos[0][0] == blocos[1][0]:
        raise ErroFonte("ANEC semanal: não foi possível separar semana anterior e corrente")
    regs, soma, total = [], {}, {}
    i = cab + 1
    while i < len(linhas):
        ln = linhas[i]
        rotulo_ws = [w for w in ln if not RX_NUM.match(w["text"])]
        rotulo = _norm(" ".join(w["text"] for w in rotulo_ws))
        if rotulo.startswith("*BASED"):
            break
        cel = _celulas(ln, cols)
        if rotulo == "TOTAL" and i + 1 < len(linhas) and not [w for w in linhas[i + 1] if not RX_NUM.match(w["text"])]:
            cel.update(_celulas(linhas[i + 1], cols))  # TOTAL quebrado em duas linhas
            i += 1
        if rotulo == "TOTAL":
            total = cel
        elif rotulo:
            porto = _slug(rotulo)
            for k, v in cel.items():
                soma[k] = soma.get(k, Decimal(0)) + v
                regs.append((k, porto, v))
        i += 1
    if not total:
        raise ErroFonte("ANEC semanal: linha TOTAL ausente")
    for k, v in total.items():
        if not _confere(soma.get(k, Decimal(0)), v):
            raise ErroFonte(f"ANEC semanal: soma dos portos {soma.get(k)} != TOTAL {v} ({cols[k][1]})")
    out = []
    for k, porto, v in regs + [(k, "total", v) for k, v in total.items()]:
        natureza, ini, semana = blocos[0 if k < 6 else 1]
        produto = cols[k][1]
        out.append(obs(fonte="anec", serie="anec.embarque_semanal", entidade=f"{produto}|{porto}", referencia=ini,
                       valor=v, unidade="t", natureza=natureza,
                       extra={**base, "produto": produto, "porto": porto, "semana": semana,
                              "metodo": "programação de navios (Cargonave)" if natureza == "PROJETADO" else
                              "embarques da semana (Cargonave)", "data_coleta": agora.isoformat()}))
    return out


def _comprovar_total(linhas: list[list[dict]], cols: list[tuple[float, str]]) -> float:
    centro = None
    for ln in linhas:
        rotulo = _norm(" ".join(w["text"] for w in ln if not RX_NUM.match(w["text"])))
        anual = rotulo == "TOTAL OF THE YEAR"
        centros = [(w["x0"] + w["x1"]) / 2 for w in ln if RX_NUM.match(w["text"])]
        if anual and (not centros or centro is None):
            break
        if not centros:
            continue
        extras = [x for x in centros if x > cols[-1][0] + TOLERANCIA_X]
        if len(extras) != 1:
            raise ErroFonte("ANEC mensal: esperada uma coluna sem título à direita de sorgo")
        if centro is None:
            centro = extras[0]
        cel = _celulas(ln, cols + [(centro, "total")], limite=12 * MAX_T if anual else MAX_T)
        total = cel.pop(6, None)
        if total is None or not _confere(sum(cel.values(), Decimal(0)), total):
            raise ErroFonte("ANEC mensal: total sem título ausente ou divergente")
        if anual:
            if cel:
                return centro
            break
    raise ErroFonte("ANEC mensal: cabeçalho de 7 colunas ausente e sem confirmação anual")


def ler_mensal(linhas: list[list[dict]], ano: int, agora: datetime, base: dict) -> list[dict]:
    titulo = next((i for i, ln in enumerate(linhas) if _norm(_texto(ln)) == f"MONTHLY SHIPMENTS {ano}"), None)
    if titulo is None:
        raise ErroFonte(f"ANEC mensal: título 'Monthly shipments {ano}' ausente")
    candidatos = range(titulo + 1, min(titulo + 4, len(linhas)))
    cab = next((i for i in candidatos if len(_colunas(linhas[i])) == 7), None)
    if cab is None:
        cab = next((i for i in candidatos if _norm(_texto(linhas[i])) ==
                    "SOYBEAN SOYBEAN MEAL MAIZE WHEAT DDGS SORGHUM"), None)
    if cab is None:
        raise ErroFonte("ANEC mensal: cabeçalho de 7 colunas ausente")
    cols = _colunas(linhas[cab])
    if len(cols) == 6:
        cols.append((_comprovar_total(linhas[cab + 1:], cols), "total"))
    if [p for _, p in cols] != ["soja", "farelo_soja", "milho", "trigo", "ddgs", "sorgo", "total"]:
        raise ErroFonte(f"ANEC mensal: colunas inesperadas {[p for _, p in cols]}")
    out, meses, mes_projetado = [], 0, None
    for ln in linhas[cab + 1:]:
        rotulo = _norm(" ".join(w["text"] for w in ln if not RX_NUM.match(w["text"])))
        if rotulo.startswith("TOTAL OF THE YEAR"):
            break
        projetado = rotulo.endswith("*")
        mes = MESES.get(rotulo.rstrip("*"))
        if mes is None:
            raise ErroFonte(f"ANEC mensal: linha inesperada {rotulo!r}")
        meses += 1
        if projetado:
            mes_projetado = mes
        if (mes_projetado and mes > mes_projetado) or date(ano, mes, 1) > agora.date():
            continue  # mês ainda não começou: "-" aqui é vazio, nunca zero
        cel = _celulas(ln, cols)
        partes = [v for k, v in cel.items() if k < 6]
        if 6 in cel and len(partes) == 6 and not _confere(sum(partes), cel[6]):
            raise ErroFonte(f"ANEC mensal: soma do mês {mes} != Total Products")
        for k, v in sorted(cel.items()):
            out.append(obs(fonte="anec", serie="anec.embarque_mensal", entidade=cols[k][1],
                           referencia=date(ano, mes, 1), valor=v, unidade="t",
                           natureza="PROJETADO" if projetado else "INFORMADO",
                           extra={**base, "produto": cols[k][1],
                                  "metodo": "total do mês pela programação de navios" if projetado
                                  else "embarques do mês (Cargonave)", "data_coleta": agora.isoformat()}))
    if meses != 12:
        raise ErroFonte(f"ANEC mensal: {meses} meses lidos, esperado 12")
    return out


def _paginas(raw: bytes) -> list[list[list[dict]]]:
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover - imagem do coletor instala o extra pdf
        raise ErroFonte("pdfplumber ausente (instalar extra pdf)") from exc
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if len(pdf.pages) > 40:
            raise ErroFonte("ANEC: PDF com páginas demais")
        # Inclinações mínimas fazem o pdfplumber classificar letras da tabela horizontal como giradas.
        return [
            _linhas(p.extract_words(line_dir_rotated="ttb", char_dir_rotated="ltr", x_tolerance=1.5))
            for p in pdf.pages[:6]
        ]


def ler_pdf(paginas: list[list[list[dict]]], semana: int, ano: int, agora: datetime, url: str) -> list[dict]:
    cabecalho = " ".join(_texto(ln) for pg in paginas for ln in pg)
    if f"WEEK {semana}/{ano}" not in _norm(cabecalho):
        raise ErroFonte(f"ANEC: PDF não é da semana {semana}/{ano}")
    base = {"semana_anec": semana, "ano": ano, "fonte_dados": "Cargonave (compilado ANEC)", "url_pdf": url}
    semanal = next((pg for pg in paginas if any(_norm(_texto(ln)) == "WEEKLY SHIPMENTS" for ln in pg)), None)
    mensal = next((pg for pg in paginas if any(_norm(_texto(ln)) == f"MONTHLY SHIPMENTS {ano}" for ln in pg)), None)
    if semanal is None or mensal is None:
        raise ErroFonte("ANEC: páginas Weekly/Monthly shipments não encontradas")
    hoje = agora.date()
    regs = ler_semanal(semanal, ano, agora, base) + ler_mensal(mensal, ano, agora, base)
    return [r for r in regs if r["referencia"] <= hoje.isoformat()]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] != "pdf":
        return []
    c = pedido.contexto
    return ler_pdf(_paginas(raw), c["semana"], c["ano"], agora, pedido.url)
