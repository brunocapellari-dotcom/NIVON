"""Curva anual do nível de uma estação de rio (relatório de Rios), no estilo da Sala de Situação da ANA.

Entrada: série diária {data: cota cm} da telemetria ANA (`ana.cota_<estação>`, última leitura do dia)
e as cotas de referência do boletim da Sala (Cota 95%, Cota 5%, inundação). Saída: SVG inline (o PDF
é renderizado sem rede; nada externo). Puro: sem BigQuery, sem rede.

- Ano atual em linha grossa; os dois anos anteriores em linhas finas.
- Faixa 10%–90% e média por dia do ano, calculadas só com anos ANTERIORES ao atual, em janela
  móvel de 15 dias (suaviza o ruído da telemetria bruta). Mínima e máxima na mesma janela.
- Estatística só aparece com pelo menos ANOS_MIN anos completos; o período usado vai no rótulo
  (ex.: "faixa 2014–2025, 12 anos"), para não parecer a série consistida de décadas da ANA.
"""
from __future__ import annotations

import math

from datetime import date, timedelta
from decimal import Decimal

ANOS_MIN = 3
DIAS_MIN_ANO = 300  # ano com menos dias de leitura não entra na estatística
JANELA = 7  # ± dias em torno do dia do ano
# atual, anterior, dois anos antes: tokens do pacote visual de 16/12 (verde da marca, azul-acinzentado, dourado);
# diferem em luminosidade além do matiz (legíveis com daltonismo verde-vermelho)
COR_ANO = ("#286143", "#507E9F", "#C9A633")
COR_FAIXA, COR_MEDIA, COR_EXTREMO = "#d7ebdc", "#6b7a70", "#9aa59e"
REFERENCIAS = (("cota_95", "Cota 95%", "#c0392b"), ("cota_5", "Cota 5%", "#7a5c00"),
               ("cota_inundacao", "Inundação", "#5b2c83"), ("cota_inundacao_severa", "Inundação severa", "#5b2c83"))
# estilo de texto como atributo (o WeasyPrint não aplica CSS de classe dentro de SVG inline)
# Lato (fonts-lato na imagem) com DejaVu de reserva: mesma família do texto do PDF
FONTE_SVG = "font-family='Lato, DejaVu Sans, Arial, sans-serif'"
_FONTE = FONTE_SVG
_AX = f"{_FONTE} font-size='10' fill='#586B60'"
_RF = f"{_FONTE} font-size='10' fill='#20332A'"
_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
_INICIO_MES = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)


def _dia_ano(d: date) -> int:
    """0..364 (29/02 cai no mesmo dia de 28/02, para alinhar anos bissextos)."""
    return _INICIO_MES[d.month - 1] + min(d.day, 28 if d.month == 2 else d.day) - 1


def _quantil(v: list[float], q: float) -> float:
    v = sorted(v)
    pos = (len(v) - 1) * q
    i = int(pos)
    return v[i] if i + 1 >= len(v) else v[i] + (v[i + 1] - v[i]) * (pos - i)


def estatisticas(serie: dict[date, Decimal], ano_atual: int) -> dict | None:
    """{anos: (ini, fim, n), p10, p90, media, minimo, maximo: [365 valores ou None]} ou None se poucos anos."""
    por_ano: dict[int, dict[int, float]] = {}
    for d, v in serie.items():
        if d.year < ano_atual:
            por_ano.setdefault(d.year, {})[_dia_ano(d)] = float(v)
    anos = sorted(a for a, dias in por_ano.items() if len(dias) >= DIAS_MIN_ANO)
    if len(anos) < ANOS_MIN:
        return None
    validos = set(anos)
    por_data = {d: float(v) for d, v in serie.items() if d.year in validos}
    out = {k: [] for k in ("p10", "p90", "media", "minimo", "maximo")}
    for dia in range(365):
        # janela em datas reais: perto da virada usa dez/jan do ano vizinho, nunca o outro extremo do mesmo ano
        centros = [date(a, 1, 1) + timedelta(days=dia + (dia >= 59 and a % 4 == 0)) for a in anos]
        amostra = [v for c in centros for k in range(-JANELA, JANELA + 1)
                   if (v := por_data.get(c + timedelta(days=k))) is not None]
        if len(amostra) < ANOS_MIN * 5:
            for k in out:
                out[k].append(None)
            continue
        out["p10"].append(_quantil(amostra, 0.10))
        out["p90"].append(_quantil(amostra, 0.90))
        out["media"].append(sum(amostra) / len(amostra))
        out["minimo"].append(min(amostra))  # mesma janela da faixa: o envelope sempre contém a faixa
        out["maximo"].append(max(amostra))
    out["anos"] = (anos[0], anos[-1], len(anos))
    return out


def _caminho(pontos: list[tuple[float, float] | None]) -> str:
    """Polilinha com quebras onde falta dado (nunca liga um buraco por cima)."""
    partes, novo = [], True
    for p in pontos:
        if p is None:
            novo = True
            continue
        partes.append(f"{'M' if novo else 'L'}{p[0]:.1f},{p[1]:.1f}")
        novo = False
    return " ".join(partes)


def diaria(semanal: dict[date, Decimal], max_gap: int = 21) -> dict[date, float]:
    """Série semanal -> diária por interpolação linear entre leituras até `max_gap` dias (o gráfico anual e a
    faixa trabalham por dia do ano). Buraco maior fica buraco."""
    pts = sorted((d, float(v)) for d, v in semanal.items())
    out = {d: v for d, v in pts}
    for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
        n = (d1 - d0).days
        if 1 < n <= max_gap:
            for k in range(1, n):
                out[d0 + timedelta(days=k)] = v0 + (v1 - v0) * k / n
    return out


def svg(serie: dict[date, Decimal], hoje: date, referencias: dict | None = None, *,
        largura: int = 680, altura: int = 260, passos=(50, 100, 200, 250, 500, 1000), casas: int = 0,
        origem: str = "telemetria", aria: str = "Nível diário", unidade: str = "",
        rotulo_faixa: str = "Faixa do dia", separar_legenda: bool = False):
    """Gráfico anual (jan–dez); string vazia se não há leitura no ano atual. `passos`/`casas` = eixo Y
    (cota em cm: inteiros; preço em R$/L: centavos); `origem` entra no rótulo do período da estatística.
    `separar_legenda`: devolve (gráfico, legenda) para quem mostra uma legenda só para vários gráficos."""
    fmt = lambda v: f"{v:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")  # noqa: E731  1.100
    referencias = {k: float(v) for k, v in (referencias or {}).items() if v is not None}
    atual = {d: float(v) for d, v in serie.items() if d.year == hoje.year and d <= hoje}
    if not atual:
        return ""
    est = estatisticas(serie, hoje.year)
    anos = [hoje.year, hoje.year - 1, hoje.year - 2]
    linhas = {a: {_dia_ano(d): float(v) for d, v in serie.items() if d.year == a} for a in anos}
    valores = [v for a in anos for v in linhas[a].values()]
    if est:
        valores += [v for k in ("minimo", "maximo") for v in est[k] if v is not None]
    valores += [v for k, _, _ in REFERENCIAS if (v := referencias.get(k)) is not None]
    lo, hi = min(valores), max(valores)
    passo = next((p for p in passos if (hi - lo) / p <= 10), passos[-1])  # até ~11 linhas: menos sobra no eixo
    # índices inteiros de grade: com passo fracionário (R$ 0,05) a soma repetida em float perdia a última linha
    # e o máximo dos dados ficava acima da grade
    n_lo, n_hi = math.floor(lo / passo + 1e-9), math.ceil(hi / passo - 1e-9)
    lo, hi = n_lo * passo, n_hi * passo
    rot_ref = lambda r, v: f"{r}: {fmt(v)}{' ' + unidade if unidade else ''}"  # noqa: E731  "Cota 95%: 1.100 cm"
    rotulos = [rot_ref(r, v) for k, r, _ in REFERENCIAS if (v := referencias.get(k)) is not None]
    # margem direita do tamanho do maior rótulo de cota (fonte 10: ~6 unidades por caractere)
    esq, dir_, topo, base = 42, max((round(len(t) * 6) + 10 for t in rotulos), default=12), 10, altura - 24
    x = lambda dia: esq + dia * (largura - esq - dir_) / 364  # noqa: E731
    y = lambda v: base - (v - lo) * (base - topo) / ((hi - lo) or 1)  # noqa: E731
    g = [f"<svg class='graf' xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {largura} {altura}' "
         f"width='{largura}' height='{altura}' role='img' aria-label='{aria} em {hoje.year} comparado aos anos anteriores'>"]
    for n in range(n_lo, n_hi + 1):  # grade e eixo Y recessivos
        v = n * passo
        g.append(f"<line x1='{esq}' x2='{largura - dir_}' y1='{y(v):.1f}' y2='{y(v):.1f}' stroke='#e6e9e7'/>"
                 f"<text x='{esq - 6}' y='{y(v) + 3:.1f}' text-anchor='end' {_AX}>{fmt(v)}</text>")
    for n, ini in enumerate(_INICIO_MES):
        g.append(f"<text x='{x(ini + 15):.1f}' y='{altura - 8}' text-anchor='middle' {_AX}>{_MESES[n]}</text>")
    if est:
        sup = [(x(d), y(v)) for d, v in enumerate(est["p90"]) if v is not None]
        inf = [(x(d), y(v)) for d, v in enumerate(est["p10"]) if v is not None][::-1]
        if sup and inf:
            g.append(f"<path d='{_caminho(sup)} {_caminho(inf).replace('M', 'L', 1)} Z' fill='{COR_FAIXA}' stroke='none'/>")
        for k, cor, traco in (("minimo", COR_EXTREMO, "1,3"), ("maximo", COR_EXTREMO, "1,3"), ("media", COR_MEDIA, "5,4")):
            pts = [(x(d), y(v)) if v is not None else None for d, v in enumerate(est[k])]
            g.append(f"<path d='{_caminho(pts)}' fill='none' stroke='{cor}' stroke-width='1.2' "
                     f"stroke-dasharray='{traco}'/>")
    refs = sorted(((y(v), rotulo, cor, v) for k, rotulo, cor in REFERENCIAS
                   if (v := referencias.get(k)) is not None), reverse=True)  # de baixo para cima
    ty_ant = None
    for yv, rotulo, cor, v in refs:  # cotas de referência da Sala, com rótulo direto à direita
        ty = yv + 3 if ty_ant is None else min(yv + 3, ty_ant - 11)  # rótulos próximos não se sobrepõem
        ty_ant = ty
        g.append(f"<line x1='{esq}' x2='{largura - dir_}' y1='{yv:.1f}' y2='{yv:.1f}' stroke='{cor}' "
                 f"stroke-width='1.2' stroke-dasharray='6,3'/><text x='{largura - dir_ + 4}' y='{ty:.1f}' "
                 f"{_RF}>{rot_ref(rotulo, v)}</text>")
    for n in (2, 1, 0):  # ano atual por cima
        a = anos[n]
        pts = [(x(d), y(linhas[a][d])) if d in linhas[a] else None for d in range(365)]
        g.append(f"<path d='{_caminho(pts)}' fill='none' stroke='{COR_ANO[n]}' stroke-width='{2.6 if n == 0 else 1.4}' "
                 "stroke-linejoin='round'/>")
    ult = max(atual)
    g.append(f"<circle cx='{x(_dia_ano(ult)):.1f}' cy='{y(atual[ult]):.1f}' r='4' fill='{COR_ANO[0]}' "
             f"stroke='#fff' stroke-width='2'/>")
    g.append("</svg>")
    legenda = [f"<span><i style='background:{COR_ANO[n]};height:{3 if n == 0 else 2}px'></i>{a}</span>"
               for n, a in enumerate(anos) if linhas[a]]
    if est:
        a0, a1, qtd = est["anos"]
        # a faixa é o percentil 10–90 do nível em cada dia do ano (calculado aqui); as linhas tracejadas
        # coloridas são as cotas de referência publicadas pela Sala de Situação (outra coisa: não são a faixa)
        legenda += [f"<span><i class='fx' style='background:{COR_FAIXA}'></i>{rotulo_faixa}: percentis 10–90</span>",
                    f"<span><i class='tr' style='border-color:{COR_MEDIA}'></i>Média</span>",
                    f"<span><i class='pt' style='border-color:{COR_EXTREMO}'></i>Mínima e máxima</span>",
                    f"<span class='per'>estatística {a0}–{a1} ({qtd} anos de {origem})</span>"]
    else:
        legenda.append(f"<span class='per'>faixa histórica: menos de 3 anos completos de {origem}</span>")
    if refs:
        legenda.append("<span class='per'>tracejado colorido: cotas de referência da Sala de Situação ANA</span>")
    leg = "<div class='leg'>" + "".join(legenda) + "</div>"
    return ("".join(g), leg) if separar_legenda else "".join(g) + leg


CSS = (".graf{display:block;margin:6px 0 2px;width:100%;height:auto}"
       ".leg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:10.5px;color:#20332A;margin:2px 0 4px}"
       ".leg span{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.leg i{display:inline-block;width:18px}"
       ".leg i.fx{height:9px;border-radius:2px}.leg i.tr{border-top:2px dashed;height:0}"
       ".leg i.pt{border-top:2px dotted;height:0}.leg .per{color:#586B60}")


def ultimos_dias(serie: dict[date, Decimal], hoje: date, n: int = 5) -> list[tuple[date, Decimal]]:
    """Os n dias mais recentes com leitura, do mais novo ao mais antigo."""
    return sorted(((d, v) for d, v in serie.items() if hoje - timedelta(days=60) <= d <= hoje), reverse=True)[:n]
