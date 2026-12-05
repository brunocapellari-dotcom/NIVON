"""Extrator determinístico de tabelas HTML (sem executar JavaScript).

Adaptado de AgroLogMT `collector/official_lineup_html.py`. Se a página oficial
deixar de expor a tabela em HTML, o adaptador falha fechado.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser


@dataclass(frozen=True)
class Tabela:
    contexto: str
    linhas: tuple[tuple[str, ...], ...]


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tabelas: list[Tabela] = []
        self._prof = 0
        self._linha: list[str] | None = None
        self._celula: list[str] | None = None
        self._linhas: list[tuple[str, ...]] = []
        self._fora: list[str] = []
        self._ctx = ""

    @staticmethod
    def _limpo(partes) -> str:
        return " ".join(" ".join(partes).replace("\xa0", " ").split())

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._prof += 1
            if self._prof == 1:
                self._linhas, self._ctx = [], self._limpo(self._fora[-60:])[-1500:]
        elif self._prof == 1 and tag == "tr":
            self._linha = []
        elif self._prof == 1 and tag in ("td", "th") and self._linha is not None:
            self._celula = []
        elif tag == "br" and self._celula is not None:
            self._celula.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._celula is not None and self._linha is not None:
            self._linha.append(self._limpo(self._celula))
            self._celula = None
        elif tag == "tr" and self._linha is not None:
            if any(self._linha):
                self._linhas.append(tuple(self._linha))
            self._linha = None
        elif tag == "table" and self._prof:
            if self._prof == 1 and self._linhas:
                self.tabelas.append(Tabela(self._ctx, tuple(self._linhas)))
            self._prof -= 1

    def handle_data(self, data):
        if not data.strip():
            return
        if self._celula is not None:
            if self._prof == 1:  # texto de tabela aninhada não vaza para a célula externa
                self._celula.append(data)
        elif not self._prof:
            self._fora.append(data)
            if len(self._fora) > 400:
                del self._fora[:200]


def tabelas(html: str) -> list[Tabela]:
    p = _Parser()
    p.feed(html)
    p.close()
    return p.tabelas


def chave(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


def registros(t: Tabela, exigidos: set[str], alias=None) -> list[dict[str, str]]:
    """Primeira linha que contém todos os cabeçalhos `exigidos` vira cabeçalho."""
    alias = alias or (lambda k: k)
    for i, linha in enumerate(t.linhas):
        cab = [alias(chave(c)) for c in linha]
        if exigidos <= set(cab):
            out = []
            for l in t.linhas[i + 1:]:
                if len(l) < len(cab) // 2:
                    continue
                vals = list(l) + [""] * (len(cab) - len(l))
                out.append({cab[j]: vals[j].strip() for j in range(len(cab)) if cab[j]})
            return out
    return []
