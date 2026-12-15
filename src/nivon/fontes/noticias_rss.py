"""Notícias RSS (Canal Rural, Globo Rural, Agência Brasil e Safras & Mercado por produto): Top 8 do dia com sentimento (-1/0/+1) e tags. Só título + link (direito de uso).

Feeds que bloqueiam coletores (403) não são usados nem contornados.
Sentimento e tags são regras léxicas determinísticas -> natureza INFERIDO.
XML com DOCTYPE/ENTITY é recusado antes do parser (evita expansão de entidades).
Título e link são UNTRUSTED_EXTERNAL: exibidos como texto, nunca interpretados.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, obs

NOME = "noticias"
DATASET = "NOTICIAS_RSS_BOLETIM"
SP = ZoneInfo("America/Sao_Paulo")
FEEDS = {
    "canal_rural": "https://www.canalrural.com.br/feed/",
    "canal_rural_agricultura": "https://www.canalrural.com.br/agricultura/feed/",
    "globo_rural": "https://globorural.globo.com/rss/globorural/",
    "agencia_brasil_economia": "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml",
}
# Safras & Mercado: feed oficial (WordPress) por produto. O produto do feed vira tag da notícia; os 7 feeds
# contam como um só veículo no limite de 3 por veículo do Top 8.
SAFRAS = {"milho": "milho", "soja": "soja", "fertilizantes": "insumos", "clima": "clima",
          "acucar-e-etanol": "acucar_etanol", "algodao": "algodao", "trigo": "trigo"}
FEEDS.update({f"safras_{k.replace('-', '_')}": f"https://safras.com.br/commodity/{k}/feed/" for k in SAFRAS})
TAG_DO_FEED = {f"safras_{k.replace('-', '_')}": v for k, v in SAFRAS.items()}
HOSTS = frozenset(urlsplit(u).hostname for u in FEEDS.values())
SERIES = frozenset({"noticias.manchetes"})
MIME = ("application/rss+xml", "application/xml", "text/xml", "application/atom+xml")
JANELA = timedelta(hours=36)
TOP = 8

# termo terminado em "*" casa como prefixo; os demais só como palavra inteira.
TAGS = {
    "soja": ("soja",), "milho": ("milho",), "algodao": ("algodao",), "cafe": ("cafe", "cafes"),
    "acucar_etanol": ("acucar", "etanol", "cana"), "trigo": ("trigo",),
    "logistica": ("frete*", "porto", "portos", "portuari*", "logistic*", "ferrovi*", "hidrovi*", "rodovi*",
                  "br-163", "br-364", "caminhao", "caminhoes", "navio*", "embarque*", "line-up", "armazen*"),
    "clima": ("chuva*", "seca", "clima*", "estiagem", "geada*", "el nino", "la nina"),
    "mercado": ("preco*", "cotac*", "chicago", "dolar", "export*", "import*", "china", "premio*"),
    "safra": ("safra*", "plantio", "colheita*", "conab", "usda", "produtividade", "lavoura*"),
    "politica": ("tarifa*", "imposto*", "juros", "selic"),
    "insumos": ("fertilizant*", "adubo*", "potassio", "ureia", "fosfat*", "defensivo*"),
}
NUCLEO = {"soja", "milho", "algodao", "cafe", "acucar_etanol", "trigo", "logistica", "clima", "safra", "insumos"}
POSITIVO = ("alta", "altas", "sobe", "sobem", "subiu", "avanc*", "recorde*", "valoriz*", "ganho*", "cresce*",
            "aument*", "melhora*", "recupera*", "supera*", "acordo", "libera*", "regulariza*")
NEGATIVO = ("queda*", "cai", "caem", "caiu", "recua*", "recuo", "perda*", "perde*", "seca", "quebra*", "atraso*",
            "greve*", "bloqueio*", "interdi*", "desvaloriz*", "preocupa*", "crise*", "risco*", "praga*",
            "estiagem", "embargo*", "suspend*", "congestion*", "prejuizo*", "baixa", "baixas")


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _re(termos):
    partes = [re.escape(t[:-1]) + r"\w*" if t.endswith("*") else re.escape(t) for t in termos]
    return re.compile(r"(?<![\w-])(?:" + "|".join(partes) + r")(?![\w-])")


_TAGS_RE = {k: _re(v) for k, v in TAGS.items()}
_POS, _NEG = _re(POSITIVO), _re(NEGATIVO)


def tags(titulo: str) -> list[str]:
    n = _norm(titulo)
    return sorted(k for k, rx in _TAGS_RE.items() if rx.search(n))


def sentimento(titulo: str) -> int:
    n = _norm(titulo)
    pos, neg = len(_POS.findall(n)), len(_NEG.findall(n))
    return (pos > neg) - (neg > pos)


def relevancia(titulo: str, tg: list[str] | None = None) -> int:
    tg = tags(titulo) if tg is None else tg
    if not NUCLEO & set(tg):
        return 0  # sem tema agro/logístico central: não entra no Top 8
    peso = {"soja": 3, "milho": 3, "logistica": 3, "safra": 2, "clima": 2, "mercado": 2, "algodao": 2}
    return sum(peso.get(t, 1) for t in tg)


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(k, u, MIME) for k, u in FEEDS.items()]


def _itens(raw: bytes):
    cabeca = raw[:4096].upper()
    if b"<!DOCTYPE" in cabeca or b"<!ENTITY" in raw.upper():
        raise ErroFonte("RSS com DOCTYPE/ENTITY recusado")
    try:
        raiz = ET.fromstring(raw)
    except ET.ParseError as exc:  # feed malformado derruba só este veículo
        raise ErroFonte(f"RSS malformado: {exc}") from exc
    for it in raiz.iter("item"):
        titulo = " ".join((it.findtext("title") or "").split())
        link = (it.findtext("link") or "").strip()
        data = it.findtext("pubDate")
        if titulo and link.startswith("https://") and data:
            yield titulo[:300], link[:500], parsedate_to_datetime(data)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    regs = []
    for titulo, link, quando in _itens(raw):
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        if not agora - JANELA <= quando <= agora + timedelta(minutes=5):
            continue
        sent, tg = sentimento(titulo), tags(titulo)
        if pedido.chave in TAG_DO_FEED:
            tg = sorted(set(tg) | {TAG_DO_FEED[pedido.chave]})
        chave = hashlib.sha256(link.encode()).hexdigest()[:16]
        regs.append(obs(fonte="noticias", serie="noticias.item", entidade=chave,
                        referencia=quando.astimezone(SP).date(), valor=sent, unidade="sentimento",
                        natureza="INFERIDO", publicacao=quando.astimezone(timezone.utc),
                        extra={"titulo": titulo, "link": link, "veiculo": pedido.chave, "tags": tg,
                               "relevancia": relevancia(titulo, tg), "metodo": "lexico_v1",
                               "conteudo": "UNTRUSTED_EXTERNAL", "data_coleta": agora.isoformat()}))
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Top 8: relevância, depois mais recente; um link só uma vez; no máximo 3 por veículo."""
    vistos, por_veiculo, top = set(), {}, []
    titulos = set()
    ordenados = sorted(registros, key=lambda x: (x["campos"]["relevancia"], x["publicacao"]), reverse=True)
    for r in ordenados:
        c = r["campos"]
        t = _norm(c["titulo"]).strip()
        if c["entidade"] in vistos or t in titulos or c["relevancia"] == 0:
            continue
        veiculo = "safras" if c["veiculo"].startswith("safras_") else c["veiculo"]
        if por_veiculo.get(veiculo, 0) >= 3:
            continue
        vistos.add(c["entidade"])
        titulos.add(t)
        por_veiculo[veiculo] = por_veiculo.get(veiculo, 0) + 1
        top.append(r)
        if len(top) == TOP:
            break
    dia = agora.astimezone(SP).date().isoformat()
    extras = [{**r, "identidade": f"noticias.manchetes|{i}|{dia}", "referencia": dia, "competencia": dia[:7],
               "campos": {**r["campos"], "serie": "noticias.manchetes", "entidade": str(i), "posicao": i}}
              for i, r in enumerate(top, start=1)]
    return registros + extras
