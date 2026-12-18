"""Fase hidrológica do trecho a partir da cota diária da ANA (e vazão do ONS, quando houver).

Sem vazamento de futuro: a fase de um dia compara a cota daquele dia só com os MESMOS dias do ano
(janela de ±15 dias) dos ANOS ANTERIORES. Com menos de ANOS_MIN anos de referência: SEM_REFERENCIA.
Fase e tendência são ESTIMADO (classificação nossa sobre dado observado da ANA).

O que isto não é: não é calado autorizado (a Marinha/DNIT publicam restrições em avisos, sem série
aberta estruturada) nem correnteza (vazão alta não diz a velocidade da água no canal). É o indicador
de "rio alto x rio baixo para a época", que é o que muda a carga por barcaça e o tempo de viagem.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from decimal import Decimal

JANELA_DIAS = 15
ANOS_MIN = 5
TENDENCIA_DIAS = 7
TENDENCIA_CM = Decimal(10)
FAIXAS = ((10, "MUITO_BAIXA"), (30, "BAIXA"), (70, "NORMAL"), (90, "ALTA"), (101, "MUITO_ALTA"))


def _dia_do_ano(d: date) -> int:
    return min(d.timetuple().tm_yday, 365)  # 29/02 junto com 28/02


def _distancia_circular(a: int, b: int) -> int:
    x = abs(a - b)
    return min(x, 365 - x)


def percentil_historico(serie: dict[date, Decimal], dia: date) -> tuple[float, int] | None:
    """Percentil (0-100) da cota do dia entre os mesmos dias do ano em anos anteriores; e nº de anos."""
    v = serie.get(dia)
    if v is None:
        return None
    alvo = _dia_do_ano(dia)
    ref = sorted(x for d, x in serie.items()
                 if d.year < dia.year and _distancia_circular(_dia_do_ano(d), alvo) <= JANELA_DIAS)
    anos = len({d.year for d in serie if d.year < dia.year and _distancia_circular(_dia_do_ano(d), alvo) <= JANELA_DIAS})
    if anos < ANOS_MIN:
        return None
    abaixo, ate = bisect_left(ref, v), bisect_right(ref, v)
    return 100.0 * (abaixo + (ate - abaixo) / 2) / len(ref), anos


def fase(serie: dict[date, Decimal], dia: date) -> dict:
    p = percentil_historico(serie, dia)
    if p is None:
        return {"fase": "SEM_REFERENCIA", "percentil": None, "anos_referencia": None, "natureza": "ESTIMADO"}
    pct, anos = p
    nome = next(n for lim, n in FAIXAS if pct < lim)
    return {"fase": nome, "percentil": round(pct, 1), "anos_referencia": anos, "natureza": "ESTIMADO"}


def tendencia(serie: dict[date, Decimal], dia: date) -> str | None:
    a, b = serie.get(dia - timedelta(days=TENDENCIA_DIAS)), serie.get(dia)
    if a is None or b is None:
        return None
    if b - a >= TENDENCIA_CM:
        return "SUBINDO"
    if a - b >= TENDENCIA_CM:
        return "DESCENDO"
    return "ESTAVEL"


def ler_cotas(linhas) -> dict[str, dict[date, Decimal]]:
    """Linhas (estacao, data AAAA-MM-DD, cota_cm) -> {estacao: {data: cota}}. Cota repetida no mesmo dia
    com valor diferente é erro (a fonte guarda uma leitura por dia)."""
    out: dict[str, dict[date, Decimal]] = {}
    for est, dia, valor in linhas:
        d, v = date.fromisoformat(str(dia)[:10]), Decimal(str(valor))
        atual = out.setdefault(str(est), {}).get(d)
        if atual is not None and atual != v:
            raise ValueError(f"cota repetida com valores diferentes: {est} {d}")
        out[str(est)][d] = v
    return out
