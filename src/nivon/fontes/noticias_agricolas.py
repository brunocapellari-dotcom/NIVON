"""Notícias Agrícolas: destaques da página inicial (manchete + resumo + link), referência do boletim.

Uma única leitura da página inicial por execução, User-Agent identificado, robots.txt sem
restrições (verificado em 04/12/2026). O feed RSS do site passa por desafio do Cloudflare:
NÃO é usado nem contornado. Se a página inicial também passar a exigir desafio, a fonte
falha (ErroFonte) e o boletim mostra o RSS de outros veículos como reserva identificada.

Só manchete, resumo curto e link (uso interno). Ordem = destaque editorial da página.
Texto é UNTRUSTED_EXTERNAL: exibido escapado, nunca interpretado.
"""
from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, obs
from nivon.fontes.noticias_rss import relevancia, sentimento, tags

NOME = "noticias_agricolas"
DATASET = "NOTICIAS_AGRICOLAS_BOLETIM"
BASE = "https://www.noticiasagricolas.com.br"
HOSTS = frozenset({"www.noticiasagricolas.com.br"})
SERIES = frozenset({"noticias_agricolas.manchetes"})
SP = ZoneInfo("America/Sao_Paulo")
TOP = 8
MIN_ITENS = 5  # menos que isso = layout mudou; falha em vez de publicar página quebrada
RX_ARTIGO = re.compile(r"^/noticias/([a-z0-9-]{2,40})/(\d{4,9})-[a-z0-9-]{3,200}\.html$")
DESAFIO = (b"Just a moment", b"cf-chl", b"challenge-platform")
EXCLUIR = frozenset({"informe-publicitario"})  # conteúdo pago não é notícia


class _Leitor(HTMLParser):
    """Coleta <a href=artigo> com o texto de h2/h3 (manchete) e p (resumo) internos."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.itens, self._atual, self._tag = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            m = RX_ARTIGO.match(href)
            self._atual = {"href": href, "categoria": m.group(1), "id": m.group(2),
                           "titulo": [], "resumo": [], "texto": []} if m else None
        elif self._atual is not None and tag in ("h1", "h2", "h3", "h4", "p"):
            self._tag = "resumo" if tag == "p" else "titulo"

    def handle_endtag(self, tag):
        if tag == "a" and self._atual is not None:
            self.itens.append(self._atual)
            self._atual = None
        elif tag in ("h1", "h2", "h3", "h4", "p"):
            self._tag = None

    def handle_data(self, data):
        if self._atual is not None:
            (self._atual[self._tag] if self._tag else self._atual["texto"]).append(data)


def _limpo(partes, limite):
    return " ".join(" ".join(partes).split())[:limite]


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("home", BASE + "/", ("text/html",), contexto={"tipo": "home"})]


def ler_home(raw: bytes) -> list[dict]:
    if any(s in raw[:20000] for s in DESAFIO):
        raise ErroFonte("Notícias Agrícolas pediu desafio anti-robô; não contornado")
    leitor = _Leitor()
    leitor.feed(raw.decode("utf-8", errors="replace"))
    vistos, out = {}, []
    for it in leitor.itens:
        titulo = _limpo(it["titulo"], 300) or _limpo(it["texto"], 300)
        if it["id"] in vistos:
            anterior = vistos[it["id"]]  # mesmo artigo em foto + texto: completa o que faltou
            anterior["titulo"] = anterior["titulo"] or titulo
            anterior["resumo"] = anterior["resumo"] or _limpo(it["resumo"], 400)
            continue
        item = {"id": it["id"], "categoria": it["categoria"], "link": BASE + it["href"],
                "titulo": titulo, "resumo": _limpo(it["resumo"], 400)}
        vistos[it["id"]] = item
        out.append(item)
    out = [i for i in out if len(i["titulo"]) >= 15 and i["categoria"] not in EXCLUIR]
    if len(out) < MIN_ITENS:
        raise ErroFonte(f"Notícias Agrícolas: só {len(out)} manchetes reconhecidas (layout mudou?)")
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dia = agora.astimezone(SP).date()
    regs = []
    for pos, it in enumerate(ler_home(raw), start=1):
        regs.append(obs(fonte=NOME, serie="noticias_agricolas.item", entidade=it["id"], referencia=dia,
                        valor=sentimento(it["titulo"]), unidade="sentimento", natureza="INFERIDO",
                        extra={"titulo": it["titulo"], "resumo": it["resumo"], "link": it["link"],
                               "veiculo": "Notícias Agrícolas", "categoria": it["categoria"],
                               "tags": tags(it["titulo"]), "relevancia": relevancia(it["titulo"]),
                               "posicao_home": pos, "metodo": "lexico_v1",
                               "conteudo": "UNTRUSTED_EXTERNAL", "data_coleta": agora.isoformat()}))
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Top 8 na ordem de destaque da página; entidade = posição (o boletim ordena por ela)."""
    top = sorted(registros, key=lambda r: r["campos"]["posicao_home"])[:TOP]
    extras = []
    for i, r in enumerate(top, start=1):
        dia = r["referencia"]
        extras.append({**r, "identidade": f"noticias_agricolas.manchetes|{i}|{dia}",
                       "campos": {**r["campos"], "serie": "noticias_agricolas.manchetes",
                                  "entidade": str(i), "posicao": i}})
    return registros + extras
