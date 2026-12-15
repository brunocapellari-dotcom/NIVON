"""Brent spot FOB Europa (EIA, série RBRTE) via FRED (DCOILBRENTEU): fonte reserva do Brent.

Dado oficial do governo dos EUA (domínio público), CSV sem chave. Publica com ~1-2 dias úteis
de atraso. É Brent SPOT, não o 1º contrato futuro (BZ=F): série própria `brent_eia.brent_spot`,
nunca gravada como `brent.brent_c1`. O boletim só a exibe como reserva identificada quando o
Brent do Yahoo falta (ver `fallback` em config/fontes.yaml e nivon.terminal.boletim).
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "brent_eia"
DATASET = "EIA_BRENT_SPOT_BOLETIM"
HOSTS = frozenset({"fred.stlouisfed.org"})
SERIES = frozenset({"brent_eia.brent_spot"})
SERIE_FRED = "DCOILBRENTEU"
JANELA_DIAS = 30
FAIXA = (Decimal(5), Decimal(300))


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    ini = agora.date() - timedelta(days=JANELA_DIAS)
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={SERIE_FRED}&cosd={ini.isoformat()}"
    return [Pedido(SERIE_FRED, url, ("application/csv", "text/csv"), contexto={"tipo": "csv"})]


def ler_csv(raw: bytes, agora: datetime) -> list[dict]:
    leitor = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    cab = next(leitor, None)
    if cab is None or [c.strip() for c in cab] != ["observation_date", SERIE_FRED]:
        raise ErroFonte(f"FRED {SERIE_FRED}: cabeçalho inesperado {cab}")
    hoje = agora.date()
    regs = []
    for linha in leitor:
        if len(linha) != 2:
            raise ErroFonte(f"FRED {SERIE_FRED}: linha inesperada {linha}")
        d = date.fromisoformat(linha[0].strip())
        if d > hoje:
            raise ErroFonte(f"FRED {SERIE_FRED}: data futura {d}")
        v = None if linha[1].strip() == "." else decimal(linha[1])  # "." = sem pregão (feriado)
        if v is None:
            continue
        if not FAIXA[0] <= v <= FAIXA[1]:
            raise ErroFonte(f"FRED {SERIE_FRED}: valor fora de faixa {v}")
        regs.append(obs(fonte="brent_eia", serie="brent_eia.brent_spot", entidade="RBRTE", referencia=d,
                        valor=v, unidade="US$/bbl",
                        extra={"origem": "EIA Europe Brent Spot Price FOB (RBRTE)", "via": f"FRED {SERIE_FRED}",
                               "papel": "reserva do Brent BZ=F; spot, não contrato futuro",
                               "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"FRED {SERIE_FRED}: nenhuma cotação na janela")
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    return ler_csv(raw, agora)
