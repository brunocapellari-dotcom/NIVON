"""ENSO: Oceanic Niño Index (ONI) da NOAA/CPC, anomalia trimestral móvel da TSM no Niño 3.4.

Dado oficial do governo dos EUA (domínio público), texto fixo sem chave. Cada linha é uma estação
de 3 meses (DJF, JFM, ..., NDJ) com o ano do mês central; a referência gravada é o 1º dia do mês
central (DJF 2026 -> 2026-01-01; NDJ 2025 -> 2025-12-01). As últimas estações são revisadas pela
NOAA (ERSST); a identidade serie|entidade|referência faz a revisão sobrescrever o valor anterior.

Classificação da NOAA: anomalia >= +0,5 °C El Niño; <= -0,5 °C La Niña; entre elas, neutro.
O boletim mostra só a última estação, como linha de contexto no módulo de clima.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "enso"
DATASET = "NOAA_CPC_ONI_BOLETIM"
HOSTS = frozenset({"www.cpc.ncep.noaa.gov"})
SERIES = frozenset({"enso.oni"})
URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
ESTACOES = ("DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ")
RECENTES = 24  # coleta diária: últimas 24 estações (cobre revisões da NOAA)
HISTORICO_MIN = INICIO_HISTORICO  # piso do NIVON: estações anteriores são validadas, mas não gravadas
INICIO_ONI = date(1950, 1, 1)  # a série da NOAA começa em DJF 1950; antes disso é linha inválida
FAIXA_TOTAL = (Decimal(20), Decimal(35))  # TSM absoluta Niño 3.4 (°C)
FAIXA_ANOM = (Decimal(-4), Decimal(4))
LIMIAR = Decimal("0.5")


def fase(anom: Decimal) -> str:
    if anom >= LIMIAR:
        return "el_nino"
    if anom <= -LIMIAR:
        return "la_nina"
    return "neutro"


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    ctx = {"tipo": "oni"}
    if hist:
        ctx.update(desde=hist[0].isoformat(), ate=hist[1].isoformat())
    return [Pedido("oni", URL, ("text/plain",), contexto=ctx)]


def ler_oni(raw: bytes, agora: datetime, *, desde: date | None = None, ate: date | None = None) -> list[dict]:
    linhas = [ln.split() for ln in raw.decode("ascii").splitlines() if ln.strip()]
    if not linhas or linhas[0] != ["SEAS", "YR", "TOTAL", "ANOM"]:
        raise ErroFonte(f"ONI: cabeçalho inesperado {linhas[:1]}")
    hoje = agora.date()
    vistos: set[date] = set()
    regs = []
    for campos in linhas[1:]:
        if len(campos) != 4 or campos[0] not in ESTACOES or not campos[1].isdigit():
            raise ErroFonte(f"ONI: linha inesperada {campos}")
        ref = date(int(campos[1]), ESTACOES.index(campos[0]) + 1, 1)
        total, anom = decimal(campos[2]), decimal(campos[3])
        if total is None or anom is None:
            raise ErroFonte(f"ONI: valor ausente {campos}")
        if ref > hoje or ref < INICIO_ONI or ref in vistos:
            raise ErroFonte(f"ONI: estação fora de ordem/futura {campos}")
        if not (FAIXA_TOTAL[0] <= total <= FAIXA_TOTAL[1] and FAIXA_ANOM[0] <= anom <= FAIXA_ANOM[1]):
            raise ErroFonte(f"ONI: valor fora de faixa {campos}")
        vistos.add(ref)
        regs.append((ref, campos[0], total, anom))
    if not regs:
        raise ErroFonte("ONI: arquivo sem estações")
    if [r[0] for r in regs] != sorted(r[0] for r in regs):
        raise ErroFonte("ONI: estações fora de ordem")
    regs = [r for r in regs if r[0] >= HISTORICO_MIN]
    if not regs:
        raise ErroFonte(f"ONI: arquivo sem estações desde {HISTORICO_MIN.isoformat()}")
    if desde or ate:
        sel = [r for r in regs if (desde is None or r[0] >= desde) and (ate is None or r[0] <= ate)]
    else:
        sel = regs[-RECENTES:]
    return [obs(fonte=NOME, serie="enso.oni", entidade="nino34", referencia=ref, valor=anom, unidade="°C",
                extra={"estacao": f"{seas} {ref.year}", "tsm_total_c": total, "fase": fase(anom),
                       "origem": "NOAA CPC ONI (ERSST v5), média móvel de 3 meses",
                       "data_coleta": agora.isoformat()})
            for ref, seas, total, anom in sel]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    ctx = pedido.contexto or {}
    desde = date.fromisoformat(ctx["desde"]) if ctx.get("desde") else None
    ate = date.fromisoformat(ctx["ate"]) if ctx.get("ate") else None
    return ler_oni(raw, agora, desde=desde, ate=ate)
