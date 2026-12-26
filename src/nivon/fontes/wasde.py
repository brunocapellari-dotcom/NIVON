"""WASDE como publicado em cada relatório mensal (USDA, arquivo ESMIS, XML oficial de cada edição).

Fonte: ESMIS (esmis.nal.usda.gov), o mesmo arquivo público do Crop Progress, sem chave. A lista
`findByIdentifier/wasde` traz cada edição com seus arquivos; desde jul/2010 há um XML por edição, com
as tabelas exatamente como saíram naquele dia. É a vintage (point-in-time): o que o mercado sabia
em cada divulgação, sem as revisões posteriores. A série revisada oficial continua no PSD da FAS
(nivon.fontes.usda, usda.wasde_*). São evidências distintas e não se misturam.

O CSV "Historical WASDE Report Data" do site www.usda.gov recusa o User-Agent do coletor (HTTP 403)
e não é usado; o recusado não é contornado.

Diária: primeira página da lista -> XML da edição mais recente. Histórica
(NIVON_HISTORICO_DESDE/ATE): páginas da lista até 2010 -> um XML por edição do período.

Recorte: tabelas "World ... Supply and Use" de soja, farelo, óleo, milho, trigo e algodão, regiões
Mundo, EUA, Brasil, Argentina e China. Série wasde.mundial, entidade produto|regiao|atributo|ano_safra.
data_referencia = data de divulgação. No ano projetado a tabela traz o mês anterior e o atual: só
o mês do relatório entra. Natureza: "Proj." -> PROJETADO; "Est." e ano anterior -> ESTIMADO.
O mesmo item com dois valores na edição vira ErroFonte, nunca escolha silenciosa.
"""
from __future__ import annotations

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "wasde"
DATASET = "USDA_WASDE_VINTAGE"
HOSTS = frozenset({"esmis.nal.usda.gov"})
SERIES = frozenset({"wasde.mundial"})
ESMIS_LISTA = "https://esmis.nal.usda.gov/api/v1/release/findByIdentifier/wasde?latest=true&page={p}"
RX_XML = re.compile(r"^https://esmis\.nal\.usda\.gov/sites/default/release-files/[A-Za-z0-9/_.-]+\.xml$")
HISTORICO_MIN = date(2010, 7, 1)  # primeiro XML no ESMIS (jul/2010)
PAGINAS_HISTORICO = 10            # 25 edições por página, da mais nova para a mais antiga
JSON = ("application/json",)
XML = ("application/xml", "text/xml", "application/octet-stream")
XML_MAX = 8_000_000
TABELAS = (("World Soybean Meal Supply and Use", "farelo_soja"), ("World Soybean Oil Supply and Use", "oleo_soja"),
           ("World Soybean Supply and Use", "soja"), ("World Corn Supply and Use", "milho"),
           ("World Wheat Supply and Use", "trigo"), ("World Cotton Supply and Use", "algodao"))
REGIOES = {"world": "mundo", "united states": "eua", "brazil": "brasil", "argentina": "argentina",
           "china": "china"}
MESES = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
         "october", "november", "december")
RX_CONTEXTO = re.compile(r"^(region|region_header|forecast_month|attribute)\d*$")
RX_ANO = re.compile(r"^(\d{4}/\d{2})\s*(proj\.?|est\.?)?$", re.IGNORECASE)
RX_NOTA = re.compile(r"\s*/?\d+/?\s*$")  # "World 2/", "Loss /2", "Domestic Total 2/"


def _txt(s: str | None) -> str:
    return " ".join((s or "").split())


def _slug(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", RX_NOTA.sub("", _txt(s)).lower()).strip("_")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env or {}, HISTORICO_MIN, agora.date())
    if not hist:
        return [Pedido("wasde_edicoes_0", ESMIS_LISTA.format(p=0), JSON, contexto={"tipo": "lista"})]
    desde, ate = max(hist[0], HISTORICO_MIN), min(hist[1], agora.date())
    return [Pedido(f"wasde_edicoes_{p}", ESMIS_LISTA.format(p=p), JSON,
                   contexto={"tipo": "lista", "desde": desde.isoformat(), "ate": ate.isoformat()})
            for p in range(PAGINAS_HISTORICO)]


def _xml_da_edicao(r: dict) -> str | None:
    xmls = sorted(f for f in (r.get("files") or []) if isinstance(f, str) and f.lower().endswith(".xml"))
    if not xmls:
        return None
    corrigido = [f for f in xmls if re.search(r"v\d|revis", f.rsplit("/", 1)[-1], re.IGNORECASE)]
    url = (corrigido or xmls)[-1]
    if not RX_XML.match(url):
        raise ErroFonte("ESMIS: link de XML fora do padrão")
    return url


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto.get("tipo") != "lista":
        return []
    try:
        res = [r for r in (json.loads(raw).get("results") or [])
               if isinstance(r, dict) and r.get("release_datetime")]
        edicoes = [(date.fromisoformat(r["release_datetime"][:10]), r) for r in res]
    except (ValueError, TypeError, AttributeError) as exc:
        raise ErroFonte(f"lista do ESMIS ilegível: {type(exc).__name__}") from exc
    if "desde" in pedido.contexto:
        d0, d1 = date.fromisoformat(pedido.contexto["desde"]), date.fromisoformat(pedido.contexto["ate"])
        escolhidas = [(d, r) for d, r in edicoes if d0 <= d <= d1]
    else:
        if not edicoes:
            raise ErroFonte("ESMIS: nenhuma edição do WASDE na lista")
        escolhidas = [max(edicoes, key=lambda x: x[0])]
    out = []
    for d, r in escolhidas:
        url = _xml_da_edicao(r)
        if url:
            out.append(Pedido(f"wasde_{d:%Y%m%d}", url, XML, max_bytes=XML_MAX,
                              contexto={"tipo": "xml", "divulgacao": d.isoformat()}))
        elif "desde" not in pedido.contexto:
            raise ErroFonte(f"ESMIS: edição mais recente do WASDE ({d}) sem XML")
    return out


def _local(tag: str) -> str:
    """Nome sem namespace: algumas edições (2010, 2015) declaram xmlns="wasde"."""
    return tag.rsplit("}", 1)[-1]


def _celulas(e, ctx: dict, out: list) -> None:
    # FormatFiller* às vezes embrulha a célula real e às vezes é cópia de layout sem região/valor:
    # não se descarta pelo nome; célula sem região reconhecida ou sem valor fica fora em ler_xml.
    c = dict(ctx)
    for k, v in e.attrib.items():
        m = RX_CONTEXTO.match(k)
        if m:
            c[m[1]] = _txt(v)
    if _local(e.tag) == "Cell":
        v = next((v for k, v in e.attrib.items() if k.startswith("cell_value")), None)
        if v is not None:
            out.append((c, v))
        return
    for f in e:
        _celulas(f, c, out)


def ler_xml(raw: bytes, divulgacao: date, agora: datetime) -> list[dict]:
    try:
        raiz = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ErroFonte(f"WASDE {divulgacao}: XML ilegível") from exc
    vistos: dict[str, dict] = {}
    meses_rel = set()
    for rep in (x for x in raiz.iter() if _local(x.tag) == "Report"):
        titulo = _txt(rep.attrib.get("sub_report_title"))
        prod = next((p for t, p in TABELAS if titulo.startswith(t)), None)
        if not prod:
            continue
        rm = _txt(rep.attrib.get("Report_Month")).lower().split(" ")
        if not rm or rm[0] not in MESES:
            raise ErroFonte(f"WASDE {divulgacao}: mês do relatório ilegível")
        mes_rel = rm[0]
        meses_rel.add(mes_rel)
        unidade = _txt(rep.attrib.get("sub_report_subtitle")).strip("()").strip()
        if not unidade:
            raise ErroFonte(f"WASDE {divulgacao}: tabela {titulo!r} sem unidade")
        cel: list = []
        _celulas(rep, {}, cel)
        for c, v in cel:
            reg = REGIOES.get(RX_NOTA.sub("", c.get("region", "")).strip().lower())
            if not reg:
                continue
            fm = c.get("forecast_month", "").strip().lower().rstrip(".")
            if fm and not mes_rel.startswith(fm):
                continue  # coluna do mês anterior no ano projetado
            m = RX_ANO.match(c.get("region_header", ""))
            if not m:
                raise ErroFonte(f"WASDE {divulgacao}: ano-safra ilegível {c.get('region_header')!r}")
            ano, flag = m[1], (m[2] or "").rstrip(".").lower()
            if v.strip().upper() in ("NA", "N/A") or re.fullmatch(r"\d+/", v.strip()):
                continue  # sem número ou só a chamada de nota de rodapé ("3/" = desprezível)
            valor = decimal(v.replace(",", ""))
            if valor is None:
                continue
            entidade = f"{prod}|{reg}|{_slug(c.get('attribute', ''))}|{ano}"
            r = obs(fonte=NOME, serie="wasde.mundial", entidade=entidade, referencia=divulgacao, valor=valor,
                    unidade=unidade, natureza="PROJETADO" if flag == "proj" else "ESTIMADO",
                    publicacao=divulgacao,
                    extra={"ano_safra": ano, "situacao": flag or "anterior", "atributo_usda": c.get("attribute"),
                           "tabela": titulo, "relatorio": rep.attrib.get("Report_Month"),
                           "data_coleta": agora.isoformat()})
            if entidade in vistos and vistos[entidade]["valor"] != r["valor"]:
                raise ErroFonte(f"WASDE {divulgacao}: dois valores para {entidade}")
            vistos[entidade] = r
    if not vistos:
        raise ErroFonte(f"WASDE {divulgacao}: nenhuma tabela mundial de soja/milho/trigo/algodão reconhecida")
    if meses_rel != {MESES[divulgacao.month - 1]}:
        raise ErroFonte(f"WASDE {divulgacao}: XML de outro mês ({', '.join(sorted(meses_rel))})")
    return list(vistos.values())


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto.get("tipo") == "lista":
        return []
    return ler_xml(raw, date.fromisoformat(pedido.contexto["divulgacao"]), agora)
