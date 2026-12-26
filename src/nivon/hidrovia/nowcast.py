"""Estimativa semanal de barcaças (nowcast) por rota, sentido e lado, para as semanas que a ANTAQ ainda não publicou.

O observado (INFORMADO) vem da série semanal declarada à ANTAQ (``semanal.csv`` do relatório). A ANTAQ publica
com meses de atraso (em dez/2026 a série para em dez/2025), então as semanas seguintes só podem ser ESTIMADAS.
Três métodos, todos usando só o que se sabia antes da semana estimada:

  persistencia  P = média das últimas 4 semanas que a ANTAQ já tinha publicado;
  sazonal       P + mudança sazonal esperada entre aquela janela e a semana (média da mesma época, ±2
                semanas, nos anos anteriores);
  modelo        P + regressão com encolhimento (ridge) do desvio y - P sobre a mudança sazonal e sobre quanto
                os sinais diários do NIVON mudaram entre a janela e a semana:
                  pw    exportação de granel no porto de destino da descida (IMF PortWatch, AIS, ESTIMADO),
                        da semana anterior, porque o PortWatch publica com cerca de uma semana de atraso;
                  cota  cota média da semana anterior, já fechada, na régua da ANA que limita a rota
                        (OBSERVADO); a semana corrente, ainda incompleta, nunca entra, para o backtest
                        não usar dias que na estimativa real ainda não aconteceram;
                  mdfe  soja e milho chegando de caminhão ao município de origem da descida (ANTT, MDF-e,
                        INFORMADO), do mês mais recente já publicado (cerca de 45 dias antes).

Um sinal entra no modelo quando cobre ao menos 80% das últimas 104 semanas de treino, e o ajuste usa só as
semanas em que todos os sinais escolhidos existem; sem amostra, o modelo cai para sazonal e depois para
persistência. A faixa P10–P90 vem dos resíduos do ajuste. O backtest refaz a estimativa semana a semana
com defasagens de 4, 13, 26 e 52 semanas e mede o erro de cada método; a estimativa corrente usa, por série,
o método que errou menos na defasagem mais próxima (empate fica com o mais simples).

Semana sem nenhuma linha na série de uma rota, dentro do período que o extrato cobre, conta como zero
registrado na calibração, porque o extrato traz todas as atracações declaradas. Uma semana conta como
coberta quando alguma das oito séries tem registro nela. Isso vale só para calibrar: o observado publicado
continua sem linha, e toda saída deste módulo é ESTIMADO. Quando a ANTAQ publica a semana, a próxima rodada
passa a usar o observado e ``conferir`` mede o erro da estimativa que tinha sido publicada.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from nivon.hidrovia import rotas
from nivon.hidrovia.estimativas import percentil

SEMANA = timedelta(days=7)
JANELA_PERSISTENCIA = 4
JANELA_SAZONAL = 2       # semanas para cada lado, nos anos anteriores
COBERTURA_MIN_SINAL = 0.8
JANELA_COBERTURA = 104  # semanas de treino mais recentes em que o sinal precisa estar presente
N_MIN_TREINO = 20
N_MIN_SERIE = 26         # semanas cobertas para a série entrar
LAMBDA = 2.0             # encolhimento total (equivale a 2 semanas fictícias), com sinais padronizados
DEFASAGEM_PW = 1         # semanas
DEFASAGEM_COTA = 1       # semanas: só a última semana fechada, igual no backtest e na semana corrente
DIAS_MIN_COTA = 4        # dias com leitura na semana para a média da régua valer
DEFASAGEM_MDFE_DIAS = 45
DEFASAGENS_BACKTEST = (4, 13, 26, 52)

# Porto do PortWatch no destino de cada descida e município do MDF-e na origem (nomes da fonte).
PORTO_PW = {rotas.SANTAREM: "santarem", rotas.BARCARENA: "vila_do_conde_belem", rotas.ITACOATIARA: "itacoatiara"}
MUNICIPIO_MDFE = {rotas.ITAITUBA: "itaituba", rotas.PORTO_VELHO: "porto_velho"}
ROTA_POR_ROTULO = {rotas.rotulo_rota(o, d): (o, d) for o, d in rotas.ROTAS}
SINAIS_OPCIONAIS = ("pw", "cota", "mdfe")


def segunda(d: date) -> date:
    return d - timedelta(days=d.weekday())


# ---------------------------------------------------------------- leitura

def ler_semanal(linhas) -> tuple[dict, set[date], date | None]:
    """semanal.csv (só grupo TODOS) -> {(rota, sentido, operacao): {semana: (barcacas, toneladas)}},
    semanas cobertas e a última semana completa. Semana parcial não entra como observada."""
    series: dict = defaultdict(dict)
    cobertas: set[date] = set()
    ultima = None
    for r in linhas:
        if r["grupo"] != "TODOS":
            continue
        s = date.fromisoformat(r["semana_inicio"])
        if r["rota"] not in ROTA_POR_ROTULO:
            raise ValueError(f"rota desconhecida no semanal: {r['rota']!r}")
        if str(r.get("semana_parcial", "")).strip().lower() in ("true", "1", "sim"):
            continue
        series[(r["rota"], r["sentido_rio"], r["operacao"])][s] = (float(r["barcacas"]), float(r["toneladas"]))
        cobertas.add(s)
        ultima = s if ultima is None or s > ultima else ultima
    return dict(series), cobertas, ultima


def ler_sinais(linhas) -> dict[str, dict[date, tuple[float, int]]]:
    """CSV de scripts/hidrovia_sinais_semanais.sql -> {sinal: {periodo: (valor, dias)}}."""
    out: dict = defaultdict(dict)
    for r in linhas:
        try:
            v = float(r["valor"])
        except (TypeError, ValueError):
            continue
        out[r["sinal"]][date.fromisoformat(r["periodo"])] = (v, int(float(r.get("dias") or 0)))
    return dict(out)


# ---------------------------------------------------------------- variáveis

def _y(serie: dict, cobertas: set[date], s: date, alvo: int) -> float | None:
    if s in serie:
        return serie[s][alvo]
    return 0.0 if s in cobertas else None


def persistencia(serie, cobertas, s: date, defasagem: int, alvo: int) -> float | None:
    vals = [_y(serie, cobertas, s - SEMANA * (defasagem + k), alvo) for k in range(JANELA_PERSISTENCIA)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if len(vals) >= 2 else None


def sazonal(serie, cobertas, s: date, defasagem: int, alvo: int) -> float | None:
    limite = s - SEMANA * defasagem
    vals = []
    for anos in range(1, 17):
        centro = s - timedelta(days=364 * anos)
        for k in range(-JANELA_SAZONAL, JANELA_SAZONAL + 1):
            t = centro + SEMANA * k
            if t <= limite:
                v = _y(serie, cobertas, t, alvo)
                if v is not None:
                    vals.append(v)
    return sum(vals) / len(vals) if len(vals) >= 2 * JANELA_SAZONAL + 1 else None  # ao menos um ano


def _semanal(sinais, nome, s: date, dias_min: int) -> float | None:
    v = (sinais.get(nome) or {}).get(s)
    if v is None or v[1] < dias_min:
        return None
    return v[0]


def _mensal(sinais, nome, s: date) -> float | None:
    ref = s - timedelta(days=DEFASAGEM_MDFE_DIAS)
    v = (sinais.get(nome) or {}).get(ref.replace(day=1))
    return None if v is None else v[0]


def externos(rota: tuple[str, str], s: date, sinais: dict) -> dict[str, float | None]:
    """Sinais externos disponíveis na semana s (independem da defasagem da ANTAQ)."""
    o, d = rota
    a, b = (o, d) if rotas.sentido_rio(o, d) == "DESCIDA" else (d, o)
    pw = _semanal(sinais, f"pw_exportacao_granel_t|{PORTO_PW[b]}", s - SEMANA * DEFASAGEM_PW, 7)
    cota = _semanal(sinais, f"ana_cota|{rotas.REGUA_DA_ROTA[rota]}", s - SEMANA * DEFASAGEM_COTA, DIAS_MIN_COTA)
    mdfe = _mensal(sinais, f"mdfe_graos_t|{MUNICIPIO_MDFE[a]}:mes", s)
    return {"pw": pw, "cota": cota, "mdfe": mdfe}


def _media(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if len(vals) >= 2 else None


# ---------------------------------------------------------------- regressão

def _resolver(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise ValueError("sistema singular")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


class Ridge:
    def __init__(self, xs: list[list[float]], ys: list[float], lam: float = LAMBDA):
        n, k = len(xs), len(xs[0])
        self.mx = [sum(r[j] for r in xs) / n for j in range(k)]
        self.sx = []
        for j in range(k):
            var = sum((r[j] - self.mx[j]) ** 2 for r in xs) / n
            self.sx.append(var ** 0.5 if var > 1e-12 else 1.0)
        self.my = sum(ys) / n
        z = [[(r[j] - self.mx[j]) / self.sx[j] for j in range(k)] for r in xs]
        ata = [[sum(z[i][p] * z[i][q] for i in range(n)) + (lam if p == q else 0.0) for q in range(k)]
               for p in range(k)]
        aty = [sum(z[i][p] * (ys[i] - self.my) for i in range(n)) for p in range(k)]
        self.b = _resolver(ata, aty)
        self.residuos = [ys[i] - self.prever(xs[i]) for i in range(n)]

    def prever(self, x: list[float]) -> float:
        return self.my + sum(self.b[j] * (x[j] - self.mx[j]) / self.sx[j] for j in range(len(x)))


def _ext(rota, s, sinais, cache):
    if ("ext", s) not in cache:
        cache[("ext", s)] = externos(rota, s, sinais)
    return cache[("ext", s)]


def _linha(serie, cobertas, rota, s, defasagem, alvo, sinais, cache):
    """Variáveis da semana s sabendo a ANTAQ só até s - defasagem. O modelo explica o desvio em relação à
    persistência (y - P): mudança sazonal esperada entre a janela de referência e a semana, e quanto cada
    sinal externo mudou entre a janela e a semana (razão para volumes, diferença para cota)."""
    chave = (s, defasagem, alvo)
    if chave in cache:
        return cache[chave]
    p = persistencia(serie, cobertas, s, defasagem, alvo)
    x: dict = {"persistencia": p, "sazonal": None, "pw": None, "cota": None, "mdfe": None}
    if p is not None:
        janela = [s - SEMANA * (defasagem + k) for k in range(JANELA_PERSISTENCIA)]
        sz = sazonal(serie, cobertas, s, defasagem, alvo)
        refs = [sazonal(serie, cobertas, t, defasagem - (s - t).days // 7, alvo) for t in janela]
        if sz is not None and all(r is not None for r in refs):
            x["sazonal"] = sz - sum(refs) / len(refs)  # nível sazonal esperado na semana menos na janela
        agora = _ext(rota, s, sinais, cache)
        for nome in SINAIS_OPCIONAIS:
            v = agora[nome]
            m = _media([_ext(rota, t, sinais, cache)[nome] for t in janela])
            if v is None or m is None:
                continue
            if nome == "cota":
                x[nome] = v - m
            elif m > 0:
                x[nome] = p * (v / m - 1.0)
    cache[chave] = x
    return x


METODOS = ("modelo", "persistencia", "sazonal")


def estimar(serie: dict, cobertas: set[date], rota: tuple[str, str], s: date, defasagem: int, sinais: dict,
            alvo: int = 0, cache: dict | None = None, metodo: str = "modelo") -> dict | None:
    """Estimativa da semana s usando só observado até s - defasagem semanas. alvo 0 = barcaças, 1 = toneladas.

    metodo "persistencia": P; "sazonal": P + mudança sazonal esperada; "modelo": P + ridge sobre a mudança
    sazonal e os sinais externos. Sem amostra, o modelo cai para sazonal e depois persistência."""
    cache = {} if cache is None else cache
    limite = s - SEMANA * defasagem
    alvo_x = _linha(serie, cobertas, rota, s, defasagem, alvo, sinais, cache)
    p = alvo_x["persistencia"]
    if p is None:
        return None
    treino = [t for t in sorted(cobertas) if t <= limite]
    linhas = [(t, _linha(serie, cobertas, rota, t, defasagem, alvo, sinais, cache)) for t in treino]
    linhas = [(t, x) for t, x in linhas if x["persistencia"] is not None]

    recentes = linhas[-JANELA_COBERTURA:]

    def cobre(v):  # sinal que só existe há poucos anos (PortWatch 2019+, MDF-e 2024+) é julgado pelo recente
        if alvo_x[v] is None or not recentes:
            return False
        if v == "sazonal":  # só falta no começo da série (antes de um ano de histórico): basta amostra
            return sum(1 for _, x in linhas if x[v] is not None) >= N_MIN_TREINO
        return sum(1 for _, x in recentes if x[v] is not None) >= COBERTURA_MIN_SINAL * len(recentes)
    tem_saz = cobre("sazonal")
    if metodo == "modelo":
        tentativas = [[v for v in ("sazonal",) + SINAIS_OPCIONAIS if cobre(v)], "fixo_sazonal", []]
    elif metodo == "sazonal":
        tentativas = ["fixo_sazonal", []]
    else:
        tentativas = [[]]
    for usar in tentativas:
        if usar == "fixo_sazonal" and not tem_saz:
            continue
        cols = ["sazonal"] if usar == "fixo_sazonal" else usar
        rows = [(t, x) for t, x in linhas if all(x[v] is not None for v in cols)]
        if len(rows) < N_MIN_TREINO:
            continue
        ys = [_y(serie, cobertas, t, alvo) - x["persistencia"] for t, x in rows]
        if usar == "fixo_sazonal":
            desvio = alvo_x["sazonal"]
            residuos = [y - x["sazonal"] for y, (_, x) in zip(ys, rows)]
        elif usar:
            try:
                m = Ridge([[x[v] for v in usar] for _, x in rows], ys)
            except ValueError:
                continue
            desvio, residuos = m.prever([alvo_x[v] for v in usar]), m.residuos
        else:
            desvio, residuos = 0.0, ys
        est = p + desvio
        return {"estimativa": max(0.0, est), "p10": max(0.0, est + percentil(residuos, 0.1)),
                "p90": max(0.0, est + percentil(residuos, 0.9)), "sinais": ["persistencia"] + cols,
                "metodo": "modelo" if usar not in ([], "fixo_sazonal") else ("sazonal" if cols else "persistencia"),
                "n_treino": len(rows)}
    return {"estimativa": p, "p10": None, "p90": None, "sinais": ["persistencia"], "metodo": "persistencia",
            "n_treino": len(linhas), "situacao": "AMOSTRA_PEQUENA"}


# ---------------------------------------------------------------- backtest e estimativa corrente

def _wape(pares):
    soma = sum(y for y, _ in pares)
    return round(sum(abs(y - p) for y, p in pares) / soma, 3) if soma > 0 else None


def backtest(series: dict, cobertas: set[date], sinais: dict, inicio: date, fim: date | None = None,
             defasagens=DEFASAGENS_BACKTEST) -> dict:
    """Para cada semana observada desde ``inicio``, estima como se a ANTAQ só tivesse publicado até
    ``defasagem`` semanas antes e compara com o observado, para os três métodos. Erro = WAPE
    (soma dos erros absolutos / soma do observado); cobertura = fração dentro da faixa P10–P90."""
    res: dict = {"inicio": inicio.isoformat(), "natureza": "ESTIMADO", "series": {}, "agregado": {}}
    agg = defaultdict(lambda: {m: [] for m in METODOS} | {"dentro": 0, "com_faixa": 0})
    for (rotulo, sentido, op), serie in sorted(series.items()):
        rota = ROTA_POR_ROTULO[rotulo]
        semanas = [s for s in sorted(cobertas) if s >= inicio and (fim is None or s <= fim)]
        if sum(1 for s in cobertas if s < inicio) < N_MIN_SERIE or not semanas:
            res["series"][f"{rotulo} | {op}"] = {"situacao": "NAO_ESTIMAVEL"}
            continue
        out = {}
        for L in defasagens:
            cache: dict = {}
            pares = {m: [] for m in METODOS}
            dentro = faixa = 0
            for s in semanas:
                ests = {m: estimar(serie, cobertas, rota, s, L, sinais, 0, cache, m) for m in METODOS}
                if any(e is None for e in ests.values()):
                    continue
                y = _y(serie, cobertas, s, 0)
                for m, e in ests.items():
                    pares[m].append((y, e["estimativa"]))
                e = ests["modelo"]
                if e["p10"] is not None:
                    faixa += 1
                    dentro += e["p10"] <= y <= e["p90"]
            n = len(pares["modelo"])
            out[f"defasagem_{L}_semanas"] = {
                "semanas": n, "media_observada": round(sum(y for y, _ in pares["modelo"]) / n, 1) if n else None,
                **{f"wape_{m}": _wape(pares[m]) for m in METODOS},
                "cobertura_p10_p90_modelo": round(dentro / faixa, 2) if faixa else None}
            a = agg[L]
            for m in METODOS:
                a[m] += pares[m]
            a["dentro"] += dentro
            a["com_faixa"] += faixa
        res["series"][f"{rotulo} | {op}"] = out
    for L, a in sorted(agg.items()):
        res["agregado"][f"defasagem_{L}_semanas"] = {
            "semanas_serie": len(a["modelo"]), **{f"wape_{m}": _wape(a[m]) for m in METODOS},
            "cobertura_p10_p90_modelo": round(a["dentro"] / a["com_faixa"], 2) if a["com_faixa"] else None}
    return res


def metodo_escolhido(bt: dict | None, rotulo: str, op: str, defasagem: int) -> tuple[str, str]:
    """Método de menor erro no backtest da série, na menor defasagem testada que não seja menor que a pedida
    (ou na maior testada). Sem backtest, usa o modelo e diz que não foi testado."""
    serie = ((bt or {}).get("series") or {}).get(f"{rotulo} | {op}") or {}
    testadas = sorted(int(k.split("_")[1]) for k in serie if k.startswith("defasagem_"))
    if not testadas:
        return "modelo", "SEM_BACKTEST"
    L = next((x for x in testadas if x >= defasagem), testadas[-1])
    r = serie[f"defasagem_{L}_semanas"]
    erros = {m: r.get(f"wape_{m}") for m in METODOS if r.get(f"wape_{m}") is not None}
    if not erros:
        return "persistencia", f"BACKTEST_{L}S_SEM_ERRO"
    simples = {"persistencia": 0, "sazonal": 1, "modelo": 2}
    melhor = min(erros, key=lambda m: (erros[m], simples[m]))  # empate: o mais simples
    return melhor, f"BACKTEST_{L}S_WAPE_{erros[melhor]}"


def estimativa_corrente(series: dict, cobertas: set[date], ultima: date, sinais: dict, alvo: date,
                        bt: dict | None = None) -> list[dict]:
    """Uma linha por série e semana, da semana seguinte à última completa da ANTAQ até a semana de ``alvo``,
    com o método que errou menos no backtest para aquela defasagem."""
    linhas = []
    fim = segunda(alvo)
    r = lambda v: None if v is None else round(v, 1)
    for (rotulo, sentido, op), serie in sorted(series.items()):
        rota = ROTA_POR_ROTULO[rotulo]
        caches = ({}, {})
        s = ultima + SEMANA
        while s <= fim:
            L = (s - ultima).days // 7
            metodo, base = metodo_escolhido(bt, rotulo, op, L)
            eb = estimar(serie, cobertas, rota, s, L, sinais, 0, caches[0], metodo)
            et = estimar(serie, cobertas, rota, s, L, sinais, 1, caches[1], metodo)
            if eb is not None and et is not None:
                linhas.append({"semana_inicio": s.isoformat(), "rota": rotulo, "sentido_rio": sentido,
                               "operacao": op, "grupo": "TODOS", "barcacas_est": r(eb["estimativa"]),
                               "barcacas_p10": r(eb["p10"]), "barcacas_p90": r(eb["p90"]),
                               "toneladas_est": r(et["estimativa"]), "toneladas_p10": r(et["p10"]),
                               "toneladas_p90": r(et["p90"]), "defasagem_semanas": L,
                               "antaq_ate": ultima.isoformat(), "metodo": eb["metodo"], "escolha": base,
                               "sinais": "+".join(eb["sinais"]), "situacao": eb.get("situacao", "OK"),
                               "natureza": "ESTIMADO"})
            s += SEMANA
    return linhas


def conferir(anteriores, series: dict, cobertas: set[date]) -> list[dict]:
    """Estimativas publicadas antes (nowcast.csv anterior) x observado que a ANTAQ publicou depois."""
    out = []
    for r in anteriores:
        s = date.fromisoformat(r["semana_inicio"])
        k = (r["rota"], r["sentido_rio"], r["operacao"])
        if s not in cobertas:
            continue
        y = _y(series.get(k, {}), cobertas, s, 0)
        est = float(r["barcacas_est"])
        p10, p90 = r.get("barcacas_p10"), r.get("barcacas_p90")
        out.append({"semana_inicio": r["semana_inicio"], "rota": r["rota"], "sentido_rio": r["sentido_rio"],
                    "operacao": r["operacao"], "barcacas_est": est, "barcacas_observadas": y,
                    "erro": round(est - y, 1), "defasagem_semanas": r.get("defasagem_semanas"),
                    "dentro_p10_p90": (float(p10) <= y <= float(p90)) if p10 not in (None, "") and p90 not in (None, "") else None,
                    "natureza_observado": "INFORMADO", "natureza_estimativa": "ESTIMADO"})
    return out


# ---------------------------------------------------------------- CLI

CAMPOS = ["semana_inicio", "rota", "sentido_rio", "operacao", "grupo", "barcacas_est", "barcacas_p10", "barcacas_p90",
          "toneladas_est", "toneladas_p10", "toneladas_p90", "defasagem_semanas", "antaq_ate", "metodo", "escolha",
          "sinais", "situacao", "natureza"]


def _csv(caminho: Path):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--semanal", type=Path, required=True, help="semanal.csv do nivon.hidrovia.relatorio")
    ap.add_argument("--sinais", type=Path, required=True, help="saída de scripts/hidrovia_sinais_semanais.sql")
    ap.add_argument("--alvo", type=date.fromisoformat, default=datetime.now(timezone.utc).date(),
                    help="estimar até a semana desta data (padrão: hoje)")
    ap.add_argument("--backtest-inicio", type=date.fromisoformat)
    ap.add_argument("--defasagens", default=",".join(map(str, DEFASAGENS_BACKTEST)))
    ap.add_argument("--anterior", type=Path, help="nowcast.csv de uma rodada anterior, para conferir")
    ap.add_argument("--saida", type=Path, required=True)
    a = ap.parse_args(argv)
    series, cobertas, ultima = ler_semanal(_csv(a.semanal))
    if ultima is None:
        raise SystemExit("semanal sem semana completa")
    sinais = ler_sinais(_csv(a.sinais))
    a.saida.mkdir(parents=True, exist_ok=True)
    bt = None
    if a.backtest_inicio:
        bt = backtest(series, cobertas, sinais, a.backtest_inicio,
                      defasagens=[int(x) for x in a.defasagens.split(",") if x])
    linhas = estimativa_corrente(series, cobertas, ultima, sinais, a.alvo, bt)
    with open(a.saida / "nowcast.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(linhas)
    res: dict = {"gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "antaq_ultima_semana_completa": ultima.isoformat(), "alvo": a.alvo.isoformat(),
                 "semanas_estimadas": len({r["semana_inicio"] for r in linhas}),
                 "sinais_disponiveis": {k: max(v).isoformat() for k, v in sorted(sinais.items()) if v},
                 "natureza": "ESTIMADO"}
    sem_alvo = segunda(a.alvo).isoformat()
    res["semana_alvo"] = [{k: r[k] for k in ("rota", "operacao", "barcacas_est", "barcacas_p10", "barcacas_p90",
                                             "toneladas_est", "defasagem_semanas", "metodo", "escolha", "situacao")}
                          for r in linhas if r["semana_inicio"] == sem_alvo]
    if bt:
        res["backtest"] = bt
    if a.anterior:
        conf = conferir(_csv(a.anterior), series, cobertas)
        res["conferencia_estimativas_anteriores"] = {
            "semanas_serie": len(conf),
            "wape": _wape([(c["barcacas_observadas"], c["barcacas_est"]) for c in conf]),
            "dentro_p10_p90": round(sum(1 for c in conf if c["dentro_p10_p90"]) /
                                    max(1, sum(1 for c in conf if c["dentro_p10_p90"] is not None)), 2)}
        with open(a.saida / "nowcast_conferencia.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(conf[0]) if conf else ["semana_inicio"])
            w.writeheader()
            w.writerows(conf)
    (a.saida / "nowcast.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print("\n".join(resumo_texto(res)))
    return 0


def resumo_texto(res: dict) -> list[str]:
    """Resumo curto do nowcast.json para colar na conversa: só agregados, tudo marcado como estimativa."""
    out = [(f"Estimativa semanal (ESTIMADO, não observado): ANTAQ completa até a semana de "
            f"{res['antaq_ultima_semana_completa']}; {res['semanas_estimadas']} semana(s) estimadas até {res['alvo']}")]
    agg = (res.get("backtest") or {}).get("agregado") or {}
    if agg:
        out.append(f"Backtest desde {res['backtest']['inicio']} (WAPE: modelo | persistência | sazonal; "
                   "cobertura P10–P90 do modelo):")
        for k, r in agg.items():
            out.append(f"  {k.replace('_', ' ')}: {r['wape_modelo']} | {r['wape_persistencia']} | "
                       f"{r['wape_sazonal']}; cobertura {r['cobertura_p10_p90_modelo']} ({r['semanas_serie']} semanas-série)")
    if res.get("semana_alvo"):
        out.append("Semana-alvo, barcaças estimadas (P10–P90) e método:")
        for r in res["semana_alvo"]:
            faixa = (f" ({r['barcacas_p10']}–{r['barcacas_p90']})" if r.get("barcacas_p10") is not None else "")
            extra = f", {r['situacao']}" if r.get("situacao") not in (None, "OK") else ""
            out.append(f"  {r['rota']} | {r['operacao']}: {r['barcacas_est']}{faixa}, {r['metodo']}{extra}")
    conf = res.get("conferencia_estimativas_anteriores")
    if conf:
        out.append(f"Conferência da estimativa anterior com o que a ANTAQ publicou: {conf['semanas_serie']} "
                   f"semanas-série, WAPE {conf['wape']}, dentro de P10–P90 {conf['dentro_p10_p90']}")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
