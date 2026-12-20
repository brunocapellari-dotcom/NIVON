"""Brent spot FOB Europa (RBRTE diário, EIA API v2, domínio público).

Publicação com atraso de 1-2 dias úteis. Reserva identificada do Brent BZ=F
no boletim, sempre em série própria, nunca gravada como brent.brent_c1.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from nivon.fontes.base import ErroFonte, Pedido, obs

NOME = "brent_eia"
DATASET = "EIA_BRENT_SPOT_BOLETIM"
HOSTS = frozenset({"api.eia.gov"})
SERIES = frozenset({"brent_eia.brent_spot"})
JANELA_DIAS = 30
FAIXA = (Decimal(5), Decimal(300))


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    chave = (env or {}).get("NIVON_EIA_API_KEY", "").strip()
    if not chave:
        raise ErroFonte("brent_eia exige NIVON_EIA_API_KEY")
    consulta = urlencode({
        "frequency": "daily", "data[0]": "value", "facets[series][]": "RBRTE",
        "start": agora.date() - timedelta(days=JANELA_DIAS),
        "sort[0][column]": "period", "sort[0][direction]": "asc",
    })
    url = f"https://api.eia.gov/v2/petroleum/pri/spt/data/?{consulta}&api_key=***"
    return [Pedido("RBRTE", url, ("application/json",), parametros_secretos={"api_key": chave})]


def normalizar_e_reduzir(pedido: Pedido, raw: bytes, agora: datetime) -> tuple[list[dict], bytes]:
    try:
        linhas = json.loads(raw, parse_float=Decimal)["response"]["data"]
    except (ValueError, KeyError, TypeError, InvalidOperation, RecursionError):
        raise ErroFonte("EIA RBRTE: JSON inesperado") from None
    if not isinstance(linhas, list):
        raise ErroFonte("EIA RBRTE: response.data inválido")
    hoje = agora.date()
    inicio = hoje - timedelta(days=JANELA_DIAS)
    regs, dados = [], []
    for linha in linhas:
        if not isinstance(linha, dict) or linha.get("series") != "RBRTE":
            raise ErroFonte("EIA RBRTE: série inesperada")
        periodo = linha.get("period")
        try:
            d = date.fromisoformat(periodo)
        except (TypeError, ValueError):
            raise ErroFonte("EIA RBRTE: período inválido") from None
        if periodo != d.isoformat():
            raise ErroFonte("EIA RBRTE: período fora de AAAA-MM-DD")
        if d > hoje:
            raise ErroFonte("EIA RBRTE: data futura")
        texto = str(linha.get("value"))
        if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", texto):
            raise ErroFonte("EIA RBRTE: valor inválido")
        try:
            v = Decimal(texto)
        except InvalidOperation:
            raise ErroFonte("EIA RBRTE: valor inválido") from None
        if not FAIXA[0] <= v <= FAIXA[1]:
            raise ErroFonte("EIA RBRTE: valor fora de faixa")
        if d < inicio:
            continue
        # A EIA pode ecoar parâmetros da requisição. Só os campos validados vão ao RAW.
        dados.append({"period": periodo, "series": "RBRTE", "value": texto})
        regs.append(obs(fonte=NOME, serie="brent_eia.brent_spot", entidade="RBRTE", referencia=d,
                        valor=v, unidade="US$/bbl",
                        extra={"origem": "EIA Europe Brent Spot Price FOB (RBRTE)", "via": "EIA API v2",
                               "papel": "reserva do Brent BZ=F; spot, não contrato futuro",
                               "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("EIA RBRTE: nenhuma cotação na janela")
    return regs, json.dumps({"response": {"data": dados}}).encode()


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    return normalizar_e_reduzir(pedido, raw, agora)[0]
