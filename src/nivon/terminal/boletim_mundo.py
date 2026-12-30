"""Boletim Mundo e Agro: até 6 notícias do mundo e o efeito no agro, sem preços, para ler em 1 minuto.

Dois comandos (nada é gravado no BigQuery nem enviado):
  python -m nivon.terminal.boletim_mundo noticias [--horas 36]     lista candidatas (título + link)
  python -m nivon.terminal.boletim_mundo gerar edicao.json saida.html

A escolha e o texto são de quem escreve a edição, conforme docs/BOLETIM_MUNDO_AGRO.md; aqui o código
só recusa o que quebra a regra (preço, texto longo, item sem fonte). "No agro" é natureza INFERIDO.
A edição não entra no repositório, que é público: só código e exemplo inventado (tests/fixtures/).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from nivon.fontes.base import ErroFonte, Pedido, baixar
from nivon.fontes.noticias_rss import MIME, _itens

MAX_ITENS = 6
MAX_DESTAQUE = 130
LIMITES = {"titulo": 45, "fato": 110, "agro": 110}
PRECO = re.compile(r"R\$|US\$|US¢|€|\bpor (?:tonelada|saca|barril|litro|bushel|arroba)\b"
                   r"|/(?:t|saca|sc|barril|bbl|litro|bushel|bu|@)(?!\w)|\bcotaç|\d(?: mil| mi| bi| milh(?:ão|ões)(?: de)?| bilh(?:ão|ões)(?: de)?)? (?:reais|real|d[óo]lar(?:es)?)\b", re.I)


def _busca(termos: str, *, ingles: bool = False) -> str:
    lingua = {"hl": "en-US", "gl": "US", "ceid": "US:en"} if ingles else {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
    return "https://news.google.com/rss/search?" + urlencode({"q": f"{termos} when:3d", **lingua})


# Canal Rural, Agência Brasil e Safras já são coletados por fontes/noticias_rss.py; aqui só o que é do mundo.
# Reuters: o site recusa leitura automática (401) e não é contornado; vêm só os títulos, pelo Google Notícias.
FEEDS = {
    "oilprice": "https://oilprice.com/rss/main",
    "rotas": _busca('(Ormuz OR "Mar Vermelho")'),
    "mar_negro": _busca('("Mar Negro" OR trigo Rússia OR trigo Ucrânia)'),
    "comercio": _busca("(China soja OR China carne OR tarifa agro)"),
    "embargos": _busca('(embargo carne OR "União Europeia" agro OR sanções agro)'),
    "fertilizantes": _busca("(fertilizante OR ureia OR potássio)"),
    "reuters_energia": _busca("site:reuters.com (oil OR hormuz OR fertilizer)", ingles=True),
    "reuters_graos": _busca("site:reuters.com (grain OR soybeans OR wheat OR beef)", ingles=True),
}
TIPOS = MIME + ("rss+xml",)  # o OilPrice declara o tipo sem "application/"
HOSTS = frozenset(urlsplit(u).hostname for u in FEEDS.values())


def noticias(agora: datetime, horas: int = 36, *, abridor=None) -> tuple[list[dict], list[str]]:
    """Candidatas da janela, da mais nova para a mais antiga, sem título repetido, e os feeds que falharam."""
    def ler(par):
        chave, url = par
        try:
            return chave, list(_itens(baixar(Pedido(chave, url, TIPOS), HOSTS, abridor=abridor, tentativas=2)[0])), None
        except (ErroFonte, ValueError, TypeError) as exc:
            return chave, [], f"{chave}: {exc}"

    vistos, falhas = {}, []
    with ThreadPoolExecutor(4) as grupo:
        for chave, itens, falha in grupo.map(ler, FEEDS.items()):
            if falha:
                falhas.append(falha)
            for titulo, link, quando in itens:
                quando = quando if quando.tzinfo else quando.replace(tzinfo=timezone.utc)
                if agora - timedelta(hours=horas) <= quando <= agora + timedelta(minutes=5):
                    vistos.setdefault(titulo.casefold(), {"titulo": titulo, "link": link, "quando": quando, "feed": chave})
    if len(falhas) == len(FEEDS):
        raise ErroFonte("nenhum feed respondeu: " + "; ".join(falhas))
    return sorted(vistos.values(), key=lambda x: x["quando"], reverse=True), falhas


def validar(edicao: dict) -> list[str]:
    """Lista de problemas da edição; vazia = pode gerar."""
    erros = []

    def texto(nome, valor, limite):
        if not isinstance(valor, str) or not valor.strip():
            erros.append(f"{nome}: vazio")
            return
        if len(valor) > limite:
            erros.append(f"{nome}: longo demais ({len(valor)} de {limite})")
        if PRECO.search(valor):
            erros.append(f"{nome}: tem preço")

    try:
        date.fromisoformat(edicao.get("data"))
    except (TypeError, ValueError):
        erros.append("data: inválida")
    texto("destaque", edicao.get("destaque"), MAX_DESTAQUE)
    itens = edicao.get("itens") or []
    if not 1 <= len(itens) <= MAX_ITENS:
        erros.append(f"itens: precisa ter de 1 a {MAX_ITENS}")
    for n, item in enumerate(itens, 1):
        for campo, limite in LIMITES.items():
            texto(f"item {n}, {campo}", item.get(campo), limite)
        fontes = item.get("fontes") or []
        if not fontes or any(not f.get("nome") or not str(f.get("link", "")).startswith("https://") for f in fontes):
            erros.append(f"item {n}: fonte ausente ou sem link https")
    return erros


_CSS = """:root{color-scheme:light dark;--b:#f5f5f2;--t:#1d211e;--m:#5b625c;--l:#d9dcd6;--a:#1f6b3a}
@media(prefers-color-scheme:dark){:root{--b:#141614;--t:#eceee9;--m:#a5ada6;--l:#343934;--a:#7cc795}}
*{box-sizing:border-box}body{margin:0 auto;max-width:720px;padding:20px 16px 48px;background:var(--b);color:var(--t);
font:17px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}h1{font-size:26px;line-height:1.2;margin:0}
h2{font-size:18px;margin:0 0 2px}p{margin:0}a{color:var(--a)}.m{color:var(--m);font-size:14px}
.d{margin:12px 0;font-weight:600}article,.f{border-top:1px solid var(--l);padding:12px 0}"""


def gerar(edicao: dict) -> str:
    erros = validar(edicao)
    if erros:
        raise ValueError("; ".join(erros))
    blocos = []
    for i in edicao["itens"]:
        fontes = "; ".join(f'<a href="{escape(f["link"])}" target="_blank" rel="noopener noreferrer">{escape(f["nome"])}</a>'
                           for f in i["fontes"])
        blocos.append(f'<article><h2>{escape(i["titulo"])}</h2><p>{escape(i["fato"])}</p>'
                      f'<p><b>No agro:</b> {escape(i["agro"])}</p><p class="m">{fontes}</p></article>')
    dia = date.fromisoformat(edicao["data"]).strftime("%d/%m/%Y")
    return (f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Boletim Mundo e Agro, {dia}</title>'
            f'<style>{_CSS}</style></head><body><h1>Boletim Mundo e Agro</h1><p class="m">{dia}</p>'
            f'<p class="d">{escape(edicao["destaque"])}</p>{"".join(blocos)}'
            f'<p class="m f">“No agro” é interpretação a partir das fontes (INFERIDO), não previsão.</p></body></html>')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Boletim Mundo e Agro")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("noticias", help="lista as candidatas")
    p.add_argument("--horas", type=int, default=36)
    p = sub.add_parser("gerar", help="confere a edição e gera a página")
    p.add_argument("edicao", type=Path)
    p.add_argument("saida", type=Path)
    a = ap.parse_args(argv)
    if a.comando == "noticias":
        lista, falhas = noticias(datetime.now(timezone.utc), a.horas)
        for n in lista:
            print(f"{n['quando']:%Y-%m-%d %H:%M} | {n['feed']} | {n['titulo']} | {n['link']}")
        print(f"{len(lista)} notícias em {a.horas} h" + (f"; falharam: {'; '.join(falhas)}" if falhas else ""), file=sys.stderr)
        return 0
    try:
        pagina = gerar(json.loads(a.edicao.read_text(encoding="utf-8")))
    except ValueError as exc:
        print(f"edição recusada: {exc}", file=sys.stderr)
        return 1
    a.saida.write_text(pagina, encoding="utf-8")
    print(a.saida)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
