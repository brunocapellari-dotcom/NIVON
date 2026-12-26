"""Previsão de colheita por cultura e UF a partir do progresso semanal da Conab (projeção NIVON, natureza
PROJETADO; nunca é dado da Conab). Aprovada pelo dono em 18/12/2026 (teste v5 do relatório Plantio e Colheita).

Método "misto", com validação temporal por data de referência e treino em safras anteriores:
  1. curva de plantio da safra atual até hoje; o que falta plantar segue o ritmo médio das safras anteriores;
  2. cada ponto p% do plantio é levado à colheita pelo ciclo (dias) médio entre plantio p% e colheita p% das
     safras anteriores, metade "ciclo médio" e metade "ciclo ajustado pela data de plantio" (regressão com
     inclinação comum: plantio mais tarde costuma ter ciclo mais curto);
  3. a previsão por ciclo é combinada com o calendário médio de colheita pelo peso = fração já plantada
     (plantio no início -> quase só calendário; plantio concluído -> só ciclo).
Margem de erro = erro absoluto médio do mesmo método no backtest (dias), por marco (10, 50, 90%).

Entrada: linhas (entidade "cultura|operacao|uf", data, valor %, mesma_semana_ano_anterior %). A coluna do ano
anterior que a Conab publica em cada planilha preenche semanas faltantes da safra passada (só quando não há
observação própria a ±3 dias; a colheita de algodão fica de fora: o calendário dela não bate com o do ano
anterior). Sem dependências externas; determinístico.
"""
from __future__ import annotations

import statistics as st
from datetime import date, timedelta

PS = tuple(range(5, 100, 5))
MARCOS = (10, 50, 90)
MIN_SAFRAS = 3
TD = timedelta
# janela de cada operação dentro da safra a/a+1: ((mês, dia) início, deslocamento de ano), ((mês, dia) fim)
_JANELA = {("soja", "semeadura"): (((8, 15), 0), (3, 15)), ("soja", "colheita"): (((12, 1), 0), (7, 31)),
           ("milho_1a", "semeadura"): (((7, 1), 0), (3, 31)), ("milho_1a", "colheita"): (((12, 1), 0), (9, 30)),
           ("algodao", "semeadura"): (((10, 1), 0), (4, 30)), ("algodao", "colheita"): (((3, 1), 1), (11, 30))}
CULTURAS = frozenset(c for c, _ in _JANELA)


class Historico:
    def __init__(self, linhas):
        self.linhas = list(linhas)
        self.obs: dict[str, dict[date, float]] = {}
        ant: dict[str, dict[date, float]] = {}
        for ent, d, v, a in self.linhas:
            if v is not None:
                self.obs.setdefault(ent, {})[d] = float(v)
            if a is not None and not ent.startswith("algodao|colheita"):
                ant.setdefault(ent, {})[d - TD(days=364)] = float(a)
        self.pts: dict[str, dict[date, float]] = {}
        for ent in set(self.obs) | set(ant):
            od = sorted(self.obs.get(ent, {}))
            p = {d: v for d, v in ant.get(ent, {}).items() if not any(abs((d - o).days) <= 3 for o in od)}
            p.update(self.obs.get(ent, {}))
            self.pts[ent] = p

    def curva(self, cultura: str, op: str, uf: str, a: int, ate: date | None = None) -> list[tuple[date, float]]:
        """Curva acumulada (monotônica) da safra a/a+1. Descarta o 100% da safra anterior que a Conab repete
        no começo da série; para ao chegar a 99,5%; ancora 0% uma semana antes quando começa baixo."""
        ((m0, d0), da), (m1, d1) = _JANELA[(cultura, op)]
        ini, fim = date(a + da, m0, d0), date(a + 1, m1, d1)
        xs = sorted((d, v) for d, v in self.pts.get(f"{cultura}|{op}|{uf}", {}).items()
                    if ini <= d <= fim and (ate is None or d <= ate))
        k = 0
        while k < len(xs) and xs[k][1] >= 99:
            k += 1
        out, mx = [], 0.0
        for d, v in xs[k:]:
            mx = max(mx, v)
            out.append((d, mx))
            if mx >= 99.5:
                break
        if out and 0 < out[0][1] <= 15:
            out.insert(0, (out[0][0] - TD(days=7), 0.0))
        return out


def t_de(curva, p: float) -> date | None:
    """Data (interpolada) em que a curva atinge p%."""
    for (d0, v0), (d1, v1) in zip(curva, curva[1:]):
        if v0 < p <= v1:
            return d0 + TD(days=(d1 - d0).days * (p - v0) / (v1 - v0))
    return None


def _ano_safra(d: date) -> int:
    return d.year if d.month >= 7 else d.year - 1


def _mesma_data(hoje: date, a: int) -> date:
    ano = a + (0 if hoje.month >= 7 else 1)
    try:
        return hoje.replace(year=ano)
    except ValueError:  # 29/02
        return date(ano, 2, 28)


def _doy(d: date, a: int) -> int:
    return (d - date(a, 7, 1)).days


def safras_completas(h: Historico, cultura: str, uf: str, antes_de: int) -> list[int]:
    ok = []
    for a in range(antes_de - 10, antes_de):
        s, c = h.curva(cultura, "semeadura", uf, a), h.curva(cultura, "colheita", uf, a)
        if (s and c and s[-1][1] >= 99 and c[-1][1] >= 99
                and all(t_de(s, p) and t_de(c, p) for p in PS if p >= 50)):
            ok.append(a)
    return ok


def _ciclos(h, cultura, uf, b):
    s, c = h.curva(cultura, "semeadura", uf, b), h.curva(cultura, "colheita", uf, b)
    out = {}
    for p in PS:
        ts, tc = t_de(s, p), t_de(c, p)
        if ts and tc:
            out[p] = ((tc - ts).days, _doy(ts, b))
    return out


def _plantio(h, cultura, uf, a, asof, treino):
    """Datas de plantio p% da safra a sabendo só até asof; o que falta segue o ritmo médio do treino."""
    s = h.curva(cultura, "semeadura", uf, a, ate=asof)
    atual = s[-1][1] if s else 0.0
    out = {p: t for p in PS if (t := t_de(s, p))}
    if atual < 99:
        for p in PS:
            if p in out:
                continue
            ds = []
            for b in treino:
                sb = h.curva(cultura, "semeadura", uf, b)
                t0, tp = t_de(sb, max(atual, 0.5)), t_de(sb, p)
                if t0 and tp:
                    ds.append((tp - t0).days)
            if ds:
                out[p] = asof + TD(days=st.mean(ds))
    return out, atual


def _por_ciclo(h, cultura, uf, a, asof, treino):
    """Colheita p% = plantio p% + média de (ciclo médio, ciclo ajustado pela data de plantio)."""
    pl, atual = _plantio(h, cultura, uf, a, asof, treino)
    cic = {b: _ciclos(h, cultura, uf, b) for b in treino}
    media, mx = {}, {}
    for p in PS:
        tb = [b for b in treino if p in cic[b]]
        if tb:
            media[p] = st.mean(cic[b][p][0] for b in tb)
            mx[p] = st.mean(cic[b][p][1] for b in tb)
    xs, ys = [], []
    for p in media:
        for b in treino:
            if p in cic[b]:
                xs.append(cic[b][p][1] - mx[p])
                ys.append(cic[b][p][0] - media[p])
    sxx = sum(x * x for x in xs)
    beta = max(-1.0, min(0.5, sum(x * y for x, y in zip(xs, ys)) / sxx)) if sxx else 0.0
    out = {}
    for p in PS:
        if p in pl and p in media:
            ajustado = media[p] + beta * (_doy(pl[p], a) - mx[p])
            out[p] = pl[p] + TD(days=(media[p] + ajustado) / 2)
    return out, atual, pl


def _calendario(h, cultura, uf, a, treino):
    out = {}
    for p in PS:
        ds = [(t - date(b, 7, 1)).days for b in treino if (t := t_de(h.curva(cultura, "colheita", uf, b), p))]
        if ds:
            out[p] = date(a, 7, 1) + TD(days=st.mean(ds))
    return out


def _misto(h, cultura, uf, a, asof, treino):
    ciclo, atual, pl = _por_ciclo(h, cultura, uf, a, asof, treino)
    cal = _calendario(h, cultura, uf, a, treino)
    w = atual / 100
    pts, ult = [], None
    for p in PS:
        if p in ciclo and p in cal:
            d = cal[p] + (ciclo[p] - cal[p]) * w
            if ult and d < ult:
                d = ult  # a curva nunca volta no tempo
            pts.append((d, p))
            ult = d
    return pts, atual, pl


def backtest(h: Historico, cultura: str, uf: str, hoje: date, safras: list[int]) -> dict[int, float | None]:
    """Erro absoluto médio (dias) por marco, com safras anteriores e corte pela data de referência.
    A entrada não distingue revisões publicadas posteriormente."""
    errs = {p: [] for p in MARCOS}
    for a in safras:
        corte = _mesma_data(hoje, a)
        # Filtrar antes de reconstruir semanas com a coluna do ano anterior.
        passado = Historico(l for l in h.linhas if l[1] <= corte)
        treino = [b for b in safras_completas(passado, cultura, uf, a) if b in safras]
        if len(treino) < MIN_SAFRAS:
            continue
        pts, atual, _ = _misto(passado, cultura, uf, a, corte, treino)
        if atual <= 0:
            continue
        prev, real = {p: d for d, p in pts}, h.curva(cultura, "colheita", uf, a)
        for p in MARCOS:
            if prev.get(p) and (r := t_de(real, p)):
                errs[p].append(abs((prev[p] - r).days))
    return {p: (round(st.mean(v), 1) if v else None) for p, v in errs.items()}


def prever(h: Historico, cultura: str, uf: str, hoje: date) -> dict | None:
    """Previsão da safra corrente em `hoje`, ou None sem plantio nesta safra ou com menos de MIN_SAFRAS safras
    completas de histórico."""
    if cultura not in CULTURAS:
        return None
    a = _ano_safra(hoje)
    sem = h.curva(cultura, "semeadura", uf, a, ate=hoje)
    safras = safras_completas(h, cultura, uf, a)
    if not sem or sem[-1][1] <= 0 or len(safras) < MIN_SAFRAS:
        return None
    pts, atual, pl = _misto(h, cultura, uf, a, hoje, safras)
    if not pts:
        return None
    curva_prev = [(pts[0][0] - TD(days=7), 0.0)] + [(d, float(p)) for d, p in pts]
    ant = h.curva(cultura, "colheita", uf, a - 1)
    return {"safra": f"{a}/{(a + 1) % 100:02d}", "safras_base": safras, "plantado": atual,
            "plantio": sem, "plantio_previsto": sorted((d, float(p)) for p, d in pl.items() if d > hoje),
            "colheita_prevista": curva_prev, "colhido": h.curva(cultura, "colheita", uf, a, ate=hoje),
            "colheita_anterior": ant, "marcos": {p: t_de(curva_prev, p) for p in MARCOS},
            "anterior_50": t_de(ant, 50), "erro_dias": backtest(h, cultura, uf, hoje, safras),
            "ciclo_50": round(st.mean(c[50][0] for b in safras if 50 in (c := _ciclos(h, cultura, uf, b))))}
