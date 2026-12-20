"""Conab: levantamento mensal da safra de grãos (Brasil e MT) e progresso semanal de safra.

Fluxo (links mudam a cada edição, nunca fixados no código):
  índice do boletim da safra  -> XLSX "site_previsao_de_safra-por_produto-<mes>-<ano>.xlsx" mais recente
  índice do progresso de safra -> página da semana mais recente -> XLSX "plantio-e-colheita-*.xlsx"
                                   (e, na mesma página, XLSX "fenologia-das-lavouras-*": desde 18/12/2026)

Levantamento: estimativa do mês corrente para a safra corrente = PROJETADO (a safra ainda
pode mudar); referência = mês do levantamento. Progresso: % semeado/colhido por UF na semana
(OBSERVADO, pesquisa Conab), referência = último dia da semana informado na planilha.
Fenologia: % da área semeada em cada estádio, média nacional ponderada publicada pela Conab (não há por UF),
OBSERVADO; referência = último dia da semana escrita na planilha ("Semana de 5 a 11 de dezembro de 2026.").
"""
from __future__ import annotations

import io
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urljoin

import zipfile

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "conab"
DATASET = "CONAB_LEVANTAMENTO_PROGRESSO"
HOSTS = frozenset({"www.gov.br", "arquivosportal.conab.gov.br"})
SERIES = frozenset({"conab.progresso_safra", "conab.fenologia", "conab.levantamento", "conab.area", "conab.produtividade"})
SAFRAS = "https://www.gov.br/conab/pt-br/atuacao/informacoes-agropecuarias/safras/"
IDX_LEV = SAFRAS + "safra-de-graos/boletim-da-safra-de-graos"
IDX_PROG = SAFRAS + "progresso-de-safra"
ARQ_PROG = IDX_PROG + "/acompanhamento-das-lavouras-2020-a-2024"  # semanas antigas em ZIP anual
ZIP = ("application/zip", "application/octet-stream", "application/x-zip-compressed")
HISTORICO_MIN = date(2020, 1, 1)   # primeiro ano com planilhas semanais publicadas
PAGINAS_INDICE = range(0, 201, 20)  # paginação do índice (b_start:int), semanas desde 2025
ZIP_MAX = 90_000_000                # ZIP anual (2024 ~55 MB)
XLSX_MAX = 2_000_000                # cada planilha descompactada (~80 KB)
RX_ZIP = re.compile(r"^https://arquivosportal\.conab\.gov\.br/api/public/dl/[\w-]+/progressodesafra/(20\d\d)\.zip$")
DEDUPLICAR = True  # mesma semana em mais de um arquivo (ZIP anual, página da semana, '_1'): vale a 1ª leitura
ZIP_PRIMEIRO_ANO = 2022  # 2020-21: ZIPs quase só com PDF (nenhuma planilha legível)
RX_ZIP_XLSX = re.compile(r"(^|/)Plantio\w*Colheita[^/]*\.xlsx$", re.I)  # 2020-21: quase tudo em PDF (fica de fora)
HTML = ("text/html",)
XLSX = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/octet-stream")
MESES = {m: i + 1 for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split())}
RX_LEV = re.compile(r"/(\d+)o-levantamento-safra-(\d{4})-(\d{2})/site_previsao_de_safra-por_produto-([a-z]{3})-(\d{4})\.xlsx$")
RX_SEMANA = re.compile(r"/progresso-de-safra/acompanhamento-das-lavouras-(\d{2})-(\d{2})-a-(\d{2})-(\d{2})-(\d{2})/")
# planilha da semana: link direto .xlsx (até 2025) ou item do portal (".../plantio-e-colheita-28-11-a-04-12",
# com "/view" ou "/@@download/file"), que também entrega o XLSX
RX_PC = re.compile(r"/plantio-e-colheita[^/]*?(?:\.xlsx)?(?:/view|/@@download/file)?$", re.I)
RX_FEN = re.compile(r"/fenologia-das-lavouras[^/]*?(?:\.xlsx)?(?:/view|/@@download/file)?$", re.I)
# linha da planilha (normalizada) -> produto
PRODUTOS = {"SOJA": "soja", "MILHO TOTAL": "milho", "MILHO 1A SAFRA": "milho_1", "MILHO 2A SAFRA": "milho_2",
            "ALGODAO EM PLUMA": "algodao_pluma", "ALGODAO - PLUMA": "algodao_pluma", "TRIGO": "trigo"}
ABAS_BRASIL = {"Produção_Brasil": ("conab.levantamento", "mil t"), "Área_Brasil": ("conab.area", "mil ha"),
               "Produtividade_Brasil": ("conab.produtividade", "kg/ha")}


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.replace("ª", "A").replace("º", "O")).strip().upper()


def _slug(s) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            h = dict(attrs).get("href")
            if h:
                self.hrefs.append(h)


def links(html: str, base: str) -> list[str]:
    p = _Links()
    p.feed(html)
    return [urljoin(base, h).split("#")[0] for h in p.hrefs]


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    """Diário: levantamento + semana mais recente do progresso. Carga histórica (NIVON_HISTORICO_DESDE):
    só o progresso semanal do período, das páginas do índice (2025+) e dos ZIPs anuais (2020-2024)."""
    hist = periodo_historico(env or {}, HISTORICO_MIN, agora.date())
    if hist:
        ctx = {"desde": hist[0].isoformat(), "ate": hist[1].isoformat()}
        return ([Pedido("arquivo_progresso", ARQ_PROG, HTML, contexto={"tipo": "arquivo_prog", **ctx})]
                + [Pedido(f"indice_progresso_{n}", IDX_PROG + (f"?b_start:int={n}" if n else ""), HTML,
                          contexto={"tipo": "indice_prog_hist", **ctx}) for n in PAGINAS_INDICE])
    return [Pedido("indice_levantamento", IDX_LEV, HTML, contexto={"tipo": "indice_lev"}),
            Pedido("indice_progresso", IDX_PROG, HTML, contexto={"tipo": "indice_prog"})]


def _url_ok(u: str) -> bool:
    return u.startswith(SAFRAS)


def escolher_levantamento(hrefs: list[str]) -> tuple[str, dict] | None:
    melhor = None
    for u in hrefs:
        m = RX_LEV.search(u)
        if not m or not _url_ok(u) or m.group(4) not in MESES:
            continue
        chave = (int(m.group(5)), MESES[m.group(4)])
        info = {"levantamento": int(m.group(1)), "safra": f"{m.group(2)}/{m.group(3)}",
                "competencia": date(chave[0], chave[1], 1).isoformat()}
        if melhor is None or chave > melhor[0]:
            melhor = (chave, u, info)
    return None if melhor is None else (melhor[1], melhor[2])


def _fim_semana(u: str) -> date | None:
    m = RX_SEMANA.search(u + "/")
    if not m or not _url_ok(u):
        return None
    try:
        return date(2000 + int(m.group(5)), int(m.group(4)), int(m.group(3)))
    except ValueError:
        return None


def semanas_no_periodo(hrefs: list[str], desde: date, ate: date) -> list[str]:
    """Páginas semanais (uma por semana) cujo fim cai no período, em ordem cronológica."""
    por_fim: dict[date, str] = {}
    for u in hrefs:
        fim = _fim_semana(u)
        if fim and desde <= fim <= ate + timedelta(days=7):
            por_fim.setdefault(fim, u.rstrip("/"))
    return [por_fim[k] for k in sorted(por_fim)]


def zips_no_periodo(hrefs: list[str], desde: date, ate: date) -> list[tuple[int, str]]:
    out = {}
    for u in hrefs:
        m = RX_ZIP.match(u)
        if m and max(desde.year, ZIP_PRIMEIRO_ANO) <= int(m.group(1)) <= ate.year:
            out.setdefault(int(m.group(1)), u)
    return sorted(out.items())


def escolher_semana(hrefs: list[str]) -> str | None:
    melhor = None
    for u in hrefs:
        m = RX_SEMANA.search(u + "/")
        if not m or not _url_ok(u):
            continue
        fim = date(2000 + int(m.group(5)), int(m.group(4)), int(m.group(3)))
        if melhor is None or fim > melhor[0]:
            melhor = (fim, u)
    return None if melhor is None else melhor[1]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    t = pedido.contexto["tipo"]
    if t not in ("indice_lev", "indice_prog", "semana", "indice_prog_hist", "arquivo_prog"):
        return []
    hrefs = links(raw.decode("utf-8", errors="replace"), pedido.url)
    if t in ("indice_prog_hist", "arquivo_prog"):
        desde, ate = date.fromisoformat(pedido.contexto["desde"]), date.fromisoformat(pedido.contexto["ate"])
        if t == "arquivo_prog":
            return [Pedido(f"progresso_{ano}", u, ZIP, contexto={"tipo": "progresso_zip", "ano": ano,
                                                                  "desde": desde.isoformat(), "ate": ate.isoformat()},
                           max_bytes=ZIP_MAX) for ano, u in zips_no_periodo(hrefs, desde, ate)]
        return [Pedido(f"semana_{u.rsplit('/', 1)[-1]}", u, HTML, contexto={"tipo": "semana", "hist": True})
                for u in semanas_no_periodo(hrefs, desde, ate)]
    if t == "indice_lev":
        e = escolher_levantamento(hrefs)
        if e is None:
            raise ErroFonte("Conab: XLSX do levantamento não encontrado no índice")
        return [Pedido("levantamento", e[0], XLSX, contexto={"tipo": "levantamento", **e[1]})]
    if t == "indice_prog":
        u = escolher_semana(hrefs)
        if u is None:
            raise ErroFonte("Conab: semana de progresso não encontrada no índice")
        return [Pedido("semana_progresso", u, HTML, contexto={"tipo": "semana"})]
    xs = sorted({re.sub(r"/(view|@@download/file)$", "", u) for u in hrefs if RX_PC.search(u) and _url_ok(u)},
                key=lambda u: (not u.lower().endswith(".xlsx"), u))
    if not xs:
        raise ErroFonte("Conab: planilha plantio-e-colheita não encontrada na página da semana")
    nome = xs[0].rstrip("/").rsplit("/", 1)[-1]
    out = [Pedido("progresso" if t == "semana" and not pedido.contexto.get("hist") else f"progresso_{nome}",
                  xs[0], XLSX, contexto={"tipo": "progresso"})]
    if not pedido.contexto.get("hist"):  # fenologia só da semana corrente; ausência não derruba o progresso
        fen = sorted({re.sub(r"/(view|@@download/file)$", "", u) for u in hrefs if RX_FEN.search(u) and _url_ok(u)},
                     key=lambda u: (not u.lower().endswith(".xlsx"), u))
        if fen:
            out.append(Pedido("fenologia", fen[0], XLSX, contexto={"tipo": "fenologia"}))
    return out


_ESTILO_MINIMO = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  b'<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                  b'<fonts count="1"><font/></fonts><fills count="1"><fill><patternFill/></fill></fills>'
                  b'<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
                  b'<cellXfs count="1"><xf/></cellXfs></styleSheet>')


def _sem_estilos(raw: bytes) -> bytes:
    """Mesmo XLSX com xl/styles.xml trocado por um mínimo válido (só em memória; RAW fica o original)."""
    try:
        zin = zipfile.ZipFile(io.BytesIO(raw))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for info in zin.infolist():
                z.writestr(info.filename, _ESTILO_MINIMO if info.filename == "xl/styles.xml" else zin.read(info))
    except zipfile.BadZipFile as exc:
        raise ErroFonte("planilha ilegível (BadZipFile)") from exc
    return out.getvalue()


def _linhas_xlsx(raw: bytes) -> dict[str, list[list]]:
    try:
        import openpyxl
    except ImportError as exc:  # extra [excel]
        raise ErroFonte("openpyxl ausente (instalar extra excel)") from exc
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except TypeError:  # estilos corrompidos (ex.: Fill inválido): valores não dependem deles
        try:
            wb = openpyxl.load_workbook(io.BytesIO(_sem_estilos(raw)), read_only=True, data_only=True)
        except (TypeError, KeyError, ValueError, zipfile.BadZipFile) as exc:
            raise ErroFonte(f"planilha ilegível ({type(exc).__name__})") from exc
    except (KeyError, ValueError, zipfile.BadZipFile) as exc:  # estrutura corrompida
        raise ErroFonte(f"planilha ilegível ({type(exc).__name__})") from exc
    return {ws.title: [[c for c in r if c is not None] for r in ws.iter_rows(values_only=True)]
            for ws in wb.worksheets}


def ler_levantamento(abas: dict[str, list[list]], info: dict, agora: datetime) -> list[dict]:
    regs = []
    comum = {"levantamento": info["levantamento"], "safra": info["safra"], "competencia": info["competencia"],
             "data_coleta": agora.isoformat()}

    def num(valor, unidade):
        v = decimal(valor) if not isinstance(valor, str) or valor.strip() else None
        if v is not None and v < 0:
            raise ErroFonte("Conab: valor negativo")
        if v is not None:  # planilha traz ruído de ponto flutuante (148015.90000000002)
            v = v.quantize(Decimal("1") if unidade == "kg/ha" else Decimal("0.1"))
        return v

    def reg(serie, unidade, produto, uf, valor, anterior=None):
        ant = num(anterior, unidade)  # coluna (a): safra anterior (estimativa final), para comparação
        return obs(fonte="conab", serie=serie, entidade=f"{produto}|{uf}|{info['safra']}",
                   referencia=info["competencia"], valor=num(valor, unidade), unidade=unidade, natureza="PROJETADO",
                   extra={**comum, "produto": produto, "uf": uf,
                          "safra_anterior_valor": None if ant is None else str(ant)})

    for aba, (serie, unidade) in ABAS_BRASIL.items():
        linhas = abas.get(aba)
        if linhas is None:
            raise ErroFonte(f"Conab: aba {aba} ausente")
        achados = set()
        for l in linhas:
            if l and isinstance(l[0], str) and _norm(l[0]) in PRODUTOS and len(l) >= 4:
                produto = PRODUTOS[_norm(l[0])]
                if produto in achados:
                    continue  # culturas de inverno repetem o bloco; 1ª ocorrência é a do produto
                achados.add(produto)
                regs.append(reg(serie, unidade, produto, "brasil", l[3], l[1]))  # (c) = mês atual; (a) = safra anterior
        if not {"soja", "milho"} <= achados:
            raise ErroFonte(f"Conab {aba}: soja/milho não encontrados (layout mudou?)")
    mt = abas.get("MT")
    if mt is None:
        raise ErroFonte("Conab: aba MT ausente")
    achados = set()
    for l in mt:
        if l and isinstance(l[0], str) and _norm(l[0]) in PRODUTOS and len(l) >= 9:
            produto = PRODUTOS[_norm(l[0])]
            if produto in achados:
                continue
            achados.add(produto)
            # colunas: área (a)(b) var | produtividade (c)(d) var | produção (e)(f) var -> safra atual = b, d, f
            regs.append(reg("conab.area", "mil ha", produto, "mt", l[2], l[1]))
            regs.append(reg("conab.produtividade", "kg/ha", produto, "mt", l[5], l[4]))
            regs.append(reg("conab.levantamento", "mil t", produto, "mt", l[8], l[7]))
    if not {"soja", "milho"} <= achados:
        raise ErroFonte("Conab MT: soja/milho não encontrados (layout mudou?)")
    return regs


RX_CULTURA = re.compile(r"^(.+?) - SAFRA (\d{4}(?:/\d{2})?)$")


def _serial_excel(c) -> date | None:
    """Data como número de série do Excel (planilha lida sem estilos): só 2000..2099."""
    if isinstance(c, int) and not isinstance(c, bool) and 36526 <= c <= 73050:
        return date(1899, 12, 30) + timedelta(days=c)
    return None


def ler_progresso(linhas: list[list], agora: datetime) -> list[dict]:
    regs, cultura, safra, operacao, semana = [], None, None, None, None
    hoje = agora.date()
    for l in linhas:
        if not l:
            continue
        p = l[0]
        if isinstance(p, str):
            n = _norm(p)
            m = RX_CULTURA.match(n)
            if m:
                cultura, safra, operacao, semana = _slug(m.group(1)), m.group(2), None, None
                continue
            if n.rstrip("*") in ("SEMEADURA", "COLHEITA"):
                operacao, semana = n.rstrip("*").lower(), None
                continue
        if len(l) == 3 and all(isinstance(c, (datetime, date)) or _serial_excel(c) for c in l):
            semana = [c.date() if isinstance(c, datetime) else c if isinstance(c, date) else _serial_excel(c)
                      for c in l]
            continue
        if (cultura and operacao and semana and isinstance(p, str) and len(l) in (4, 5)
                and all(isinstance(c, (int, float)) for c in l[1:])):  # 4 colunas: planilhas até 2024 (sem média 5 anos)
            if semana[2] > hoje:
                raise ErroFonte(f"Conab progresso: semana futura {semana[2]}")
            vals = [Decimal(str(c)) * 100 for c in l[1:]]
            if any(not Decimal(0) <= v <= Decimal("100.5") for v in vals):
                raise ErroFonte(f"Conab progresso fora de 0..100: {p} {vals}")
            uf = "amostra_nacional" if re.match(r"^\d+ (ESTADOS|UFS?)$", _norm(p)) else _slug(p)
            regs.append(obs(fonte="conab", serie="conab.progresso_safra", entidade=f"{cultura}|{operacao}|{uf}",
                            referencia=semana[2], valor=vals[2].quantize(Decimal("0.1")), unidade="%",
                            extra={"safra": safra, "semana_anterior": str(vals[1].quantize(Decimal("0.1"))),
                                   "mesma_semana_ano_anterior": str(vals[0].quantize(Decimal("0.1"))),
                                   "media_5_anos": str(vals[3].quantize(Decimal("0.1"))) if len(vals) > 3 else None,
                                   "abrangencia": p if uf == "amostra_nacional" else None,
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("Conab progresso: nenhuma linha reconhecida (layout mudou?)")
    return regs


MESES_EXT = {m: i + 1 for i, m in enumerate(("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO",
                                              "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"))}
# "SEMANA DE 5 A 11 DE DEZEMBRO DE 2026." ou "SEMANA DE 28 DE NOVEMBRO A 4 DE DEZEMBRO DE 2026."
RX_SEMANA_FEN = re.compile(r"^SEMANA DE (\d{1,2})(?: DE ([A-Z]+))? A (\d{1,2}) DE ([A-Z]+) DE (\d{4})\.?$")
RX_AREA_FEN = re.compile(r"^PERCENTUAL DA AREA SEMEADA NACIONAL: ([\d.,]+)%$")
ESTADIOS = {"EMERGENCIA": "emergencia", "DESENVOLVIMENTO VEGETATIVO": "desenvolvimento_vegetativo",
            "FLORACAO": "floracao", "ENCHIMENTO DE GRAOS": "enchimento_de_graos",
            "FORMACAO DE MACAS": "formacao_de_macas", "MATURACAO": "maturacao", "COLHEITA": "colheita"}


def ler_fenologia(linhas: list[list], agora: datetime) -> list[dict]:
    """Planilha "Fenologia das Lavouras": por cultura, % da área semeada em cada estádio (média nacional).
    Bloco de cultura sem semana reconhecida, com estádio desconhecido ou que não soma ~100% é descartado
    inteiro (nunca adivinhado)."""
    hoje = agora.date()
    blocos, atual = [], None
    for l in linhas:
        if not l:
            continue
        for c in l:
            if not isinstance(c, str):
                continue
            n = _norm(c)
            m = RX_CULTURA.match(n)
            if m:
                atual = {"cultura": _slug(m.group(1)), "safra": m.group(2), "estadios": [], "semana": None,
                         "area": None, "rotulo": c.strip()}
                blocos.append(atual)
            elif atual and (m := RX_SEMANA_FEN.match(n)):
                mf, ano = MESES_EXT.get(m.group(4)), int(m.group(5))
                mi = MESES_EXT.get(m.group(2)) if m.group(2) else mf
                if mf and mi:
                    try:
                        fim = date(ano, mf, int(m.group(3)))
                        ini = date(ano - (1 if mi > mf else 0), mi, int(m.group(1)))
                    except ValueError:
                        atual["semana"] = None
                    else:
                        atual["semana"] = (ini, fim) if ini <= fim else None
            elif atual and (m := RX_AREA_FEN.match(n)):
                atual["area"] = decimal(m.group(1).replace(".", "").replace(",", "."))
        if atual and len(l) >= 2 and isinstance(l[-2], str) and isinstance(l[-1], (int, float)) \
                and not isinstance(l[-1], bool):
            atual["estadios"].append((_norm(l[-2]), Decimal(str(l[-1])) * 100))
    regs = []
    for numero, b in enumerate(blocos, 1):
        nomes = [ESTADIOS.get(n) for n, _ in b["estadios"]]
        motivo = None
        if not b["semana"]:
            motivo = "semana ausente ou inválida"
        elif b["semana"][1] > hoje:
            motivo = "semana futura"
        elif not nomes:
            motivo = "sem estádios"
        elif None in nomes:
            motivo = "estádio desconhecido"
        elif any(not v.is_finite() or not 0 <= v <= 100 for _, v in b["estadios"]):
            motivo = "percentual inválido"
        elif not Decimal(99) <= sum(v for _, v in b["estadios"]) <= Decimal(101):
            motivo = "soma fora de 99% a 101%"
        if motivo:
            logging.getLogger(__name__).warning("Conab fenologia: bloco %d descartado por %s", numero, motivo)
            continue
        for est, (_, v) in zip(nomes, b["estadios"]):
            regs.append(obs(fonte="conab", serie="conab.fenologia", entidade=f"{b['cultura']}|{est}",
                            referencia=b["semana"][1], valor=v.quantize(Decimal("0.01")), unidade="%",
                            extra={"safra": b["safra"], "semana_inicio": b["semana"][0].isoformat(),
                                   "area_semeada": str(b["area"]) if b["area"] is not None else None,
                                   "abrangencia": "média nacional ponderada (Conab)",
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("Conab fenologia: nenhuma cultura reconhecida (layout mudou?)")
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    t = pedido.contexto["tipo"]
    if t == "levantamento":
        return ler_levantamento(_linhas_xlsx(raw), pedido.contexto, agora)
    if t == "progresso":
        abas = _linhas_xlsx(raw)
        return ler_progresso(next(iter(abas.values())), agora)
    if t == "fenologia":
        return ler_fenologia(next(iter(_linhas_xlsx(raw).values())), agora)
    if t == "progresso_zip":
        c = pedido.contexto
        return ler_zip_progresso(raw, agora, date.fromisoformat(c["desde"]), date.fromisoformat(c["ate"]))
    return []  # páginas-índice: só geram pedidos (seguintes)


def reduzir_raw(pedido: Pedido, raw: bytes) -> bytes:
    """ZIP anual (até ~55 MB, quase tudo PDF): o RAW guardado leva só as planilhas 'Plantio e Colheita',
    com nomes e bytes originais (o teto do RAW é 25 MB). O sha256 do ZIP inteiro fica na resposta."""
    if pedido.contexto.get("tipo") != "progresso_zip":
        return raw
    zf = zipfile.ZipFile(io.BytesIO(raw))
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if not info.is_dir() and RX_ZIP_XLSX.search(info.filename) and info.file_size <= XLSX_MAX:
                z.writestr(info.filename, zf.read(info))
    return saida.getvalue()


def ler_zip_progresso(raw: bytes, agora: datetime, desde: date, ate: date) -> list[dict]:
    """ZIP anual da Conab: só as planilhas 'Plantio e Colheita' (outras entradas ignoradas, nunca extraídas
    para disco). Uma semana repetida (arquivo '_1') fica com a última leitura; planilha ilegível conta como
    falha e o ZIP inteiro falha se nenhuma semana for lida."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ErroFonte("Conab: ZIP histórico inválido") from exc
    por_id: dict[str, dict] = {}
    falhas = 0
    for info in sorted(zf.infolist(), key=lambda i: i.filename):
        if info.is_dir() or not RX_ZIP_XLSX.search(info.filename):
            continue
        if info.file_size > XLSX_MAX:
            raise ErroFonte(f"Conab: planilha grande demais no ZIP ({info.file_size} bytes)")
        try:
            regs = ler_progresso(next(iter(_linhas_xlsx(zf.read(info)).values())), agora)
        except (ErroFonte, StopIteration, zipfile.BadZipFile, KeyError, ValueError):
            falhas += 1
            continue
        for r in regs:
            if desde.isoformat() <= r["referencia"] <= ate.isoformat():
                por_id[r["identidade"]] = r
    if not por_id:
        raise ErroFonte(f"Conab: nenhuma semana lida do ZIP histórico ({falhas} planilhas ilegíveis)")
    return list(por_id.values())
