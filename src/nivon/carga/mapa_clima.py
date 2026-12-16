"""Mapas de clima do Brasil em cores (estilo Agritempo), a partir da grade de 1° da Open-Meteo (clima_grade).

O campo é interpolado (bilinear entre os 4 nós vizinhos) só dentro do contorno do Brasil e pintado em faixas
de cor fixas por variável. A imagem vai embutida no SVG (PNG em base64), com as divisas dos estados e os
pontos das cidades de referência por cima: nada é buscado na rede na hora de gerar o relatório.
"""
from __future__ import annotations

import base64
import html
import io
import re

from nivon.carga import mapa_br
from nivon.carga.grafico_rios import FONTE_SVG

# (limite superior da faixa, cor, rótulo); a última faixa não tem limite
CHUVA = ((10, "#fbf7ea", "< 10"), (25, "#dcebf5", "10–25"), (50, "#b3d4ea", "25–50"), (75, "#84b8dc", "50–75"),
         (100, "#5a9acb", "75–100"), (150, "#3279b6", "100–150"), (200, "#1d5a99", "150–200"),
         (300, "#183f7a", "200–300"), (None, "#3b2470", "≥ 300"))
TEMPERATURA = ((22, "#4575b4", "< 22"), (25, "#91bfdb", "22–25"), (28, "#e0f3f8", "25–28"), (30, "#ffffbf", "28–30"),
               (32, "#fee090", "30–32"), (34, "#fdae61", "32–34"), (36, "#f46d43", "34–36"), (None, "#d73027", "≥ 36"))
SOLO = ((10, "#8c510a", "< 10"), (15, "#bf812d", "10–15"), (20, "#dfc27d", "15–20"), (25, "#f6e8c3", "20–25"),
        (30, "#c7eae5", "25–30"), (35, "#80cdc1", "30–35"), (40, "#35978f", "35–40"), (None, "#01665e", "≥ 40"))
UMIDADE_AR = ((30, "#a50026", "< 30"), (40, "#f46d43", "30–40"), (50, "#fdae61", "40–50"), (60, "#fee08b", "50–60"),
              (70, "#d9ef8b", "60–70"), (80, "#91cf60", "70–80"), (90, "#1a9850", "80–90"), (None, "#006837", "≥ 90"))
# focos de queimada por UF em 7 dias (contagem, satélite de referência)
FOCOS = ((1, "#f4f4ef", "0"), (10, "#fff3b0", "1–9"), (50, "#fed976", "10–49"), (100, "#feb24c", "50–99"),
         (250, "#fd8d3c", "100–249"), (500, "#f03b20", "250–499"), (1000, "#bd0026", "500–999"),
         (None, "#67000d", "≥ 1.000"))
ESCALA_PX = 1.5  # pixels da imagem por unidade da malha (400 de largura -> 600 px)
_TXT = FONTE_SVG


def cor(classes, v) -> str | None:
    if v is None:
        return None
    return next(c for lim, c, _ in classes if lim is None or v < lim)


def _indice(grade) -> dict[tuple[float, float], float]:
    return {(round(float(a), 1), round(float(b), 1)): float(v) for a, b, v in grade if v is not None}


def valor_em(grade, lat: float, lon: float) -> float | None:
    """Valor interpolado (bilinear, só nós com dado) da grade de 1° (nós em lat x,5 e lon inteira)."""
    return _interp(_indice(grade), lat, lon)


def _interp(idx, lat, lon):
    import math
    la0 = math.floor(lat - 0.5) + 0.5
    lo0 = float(math.floor(lon))
    fy, fx = lat - la0, lon - lo0
    soma = peso = 0.0
    for dla, wy in ((0, 1 - fy), (1, fy)):
        for dlo, wx in ((0, 1 - fx), (1, fx)):
            v = idx.get((round(la0 + dla, 1), round(lo0 + dlo, 1)))
            w = wy * wx
            if v is not None and w > 0:
                soma, peso = soma + v * w, peso + w
    if peso > 1e-9:
        return soma / peso
    # borda (vizinhos no mar ou fora da grade): média dos nós com dado a até 1,5° (inverso da distância)
    for dla in (-1, 0, 1, 2):
        for dlo in (-1, 0, 1, 2):
            v = idx.get((round(la0 + dla, 1), round(lo0 + dlo, 1)))
            dist = math.hypot(la0 + dla - lat, lo0 + dlo - lon)
            if v is not None and dist <= 1.5:
                soma, peso = soma + v / max(dist, 0.05), peso + 1 / max(dist, 0.05)
    return soma / peso if peso else None


def _aneis():
    for d in mapa_br.CONTORNO.values():
        for anel in re.findall(r"M([^Z]+)Z", d):
            yield [tuple(float(x) * ESCALA_PX for x in p.split(",")) for p in anel.split()]


def _png(grade, classes) -> tuple[bytes, int, int]:
    from PIL import Image, ImageDraw
    w, h = round(mapa_br.LARGURA * ESCALA_PX), round(mapa_br.ALTURA * ESCALA_PX)
    mascara = Image.new("1", (w, h), 0)
    desenho = ImageDraw.Draw(mascara)
    for anel in _aneis():
        desenho.polygon(anel, fill=1)
    idx = _indice(grade)
    rgb = {c: tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) for _, c, _ in classes}
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px, m = img.load(), mascara.load()
    k = mapa_br.ESCALA * ESCALA_PX
    for y in range(h):
        lat = mapa_br.LAT0 - (y + 0.5) / k
        for x in range(w):
            if not m[x, y]:
                continue
            v = _interp(idx, lat, mapa_br.LON0 + (x + 0.5) / k)
            c = cor(classes, v)
            if c:
                px[x, y] = (*rgb[c], 255)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), w, h


def svg(grade, classes, pontos=()) -> str:
    """Mapa do Brasil pintado pela grade, com divisas de UF e pontos (lat, lon, rótulo) das cidades."""
    png, _, _ = _png(grade, classes)
    W, H = mapa_br.LARGURA, mapa_br.ALTURA
    p = [(f"<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' "
          f"viewBox='0 0 {W} {H:.1f}' width='100%' role='img'>"),
         (f"<image x='0' y='0' width='{W}' height='{H:.1f}' preserveAspectRatio='none' "
          f"xlink:href='data:image/png;base64,{base64.b64encode(png).decode()}'/>")]
    for d in mapa_br.CONTORNO.values():
        p.append(f"<path d='{d}' fill='none' stroke='#4a524c' stroke-width='0.45' stroke-opacity='0.7'/>")
    for lat, lon, rotulo in pontos:
        x, y = mapa_br.projetar(lat, lon)
        p.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='2.1' fill='#111' stroke='#fff' stroke-width='0.7'>"
                 f"<title>{html.escape(rotulo)}</title></circle>")
    p.append("</svg>")
    return "".join(p)


def legenda(classes, unidade: str) -> str:
    """Barra de cores com as faixas (HTML)."""
    cels = "".join(f"<span class='fx' style='background:{c}'></span>" for _, c, _ in classes)
    # rótulo = limite no início de cada faixa (10, 25, 50...): números curtos, sem "100–150" colado no vizinho
    lim = lambda v: f"{v:g}".replace(".", ",")  # noqa: E731
    rot = "".join(f"<span class='tk'>{html.escape(lim(classes[k - 1][0]) if k else ('' if r.startswith('<') else r))}"
                  "</span>" for k, (_, _, r) in enumerate(classes))
    return f"<div class='escala'><div class='cores'>{cels}</div><div class='rots'>{rot}</div>" \
           f"<div class='un'>{html.escape(unidade)}</div></div>"


def svg_uf(valores: dict[str, float | None], classes) -> str:
    """Mapa do Brasil com cada UF pintada pela faixa do seu valor (sem valor: cinza claro), sigla por cima."""
    W, H = mapa_br.LARGURA, mapa_br.ALTURA
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H:.1f}' width='100%' role='img'>"]
    for uf, d in mapa_br.CONTORNO.items():
        v = valores.get(uf)
        c = cor(classes, v) or "#eceee9"
        dica = f"{uf}: {'sem dado' if v is None else round(v)}"
        p.append(f"<path d='{d}' fill='{c}' stroke='#ffffff' stroke-width='0.8'><title>{dica}</title></path>")
    for uf in valores:
        x, y = mapa_br.CENTRO.get(uf, (None, None))
        if x is not None and uf not in ("DF", "SE", "AL", "PB", "RN", "ES", "RJ"):
            # fonte 12,5 no viewBox de 400: ~7,7 pt com o mapa em 47% da largura do PDF (mínimo de 7,5 pt)
            p.append(f"<text x='{x:.1f}' y='{y + 4:.1f}' text-anchor='middle' {_TXT} font-size='12.5' "
                     f"font-weight='700' fill='#1d2a24' fill-opacity='0.75'>{uf}</text>")
    p.append("</svg>")
    return "".join(p)

