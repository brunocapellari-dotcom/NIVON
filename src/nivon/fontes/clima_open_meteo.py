"""Clima: previsão de chuva acumulada (7 e 15 dias) e dias secos nos polos produtores de MT.

Fonte: Open-Meteo Forecast API (modelos meteorológicos nacionais, sem chave), uma chamada
com todos os municípios. Previsão -> PROJETADO, referência = data de emissão (America/Sao_Paulo),
horizonte nos campos. Plano gratuito é para uso não comercial: distribuição externa paga exige
plano comercial da Open-Meteo (ver config/fontes.yaml).
"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "clima"
DATASET = "CLIMA_PREVISAO_MT"
HOSTS = frozenset({"api.open-meteo.com"})
SERIES = frozenset({"clima.chuva_7d", "clima.chuva_15d", "clima.dias_secos_7d"})
SP = ZoneInfo("America/Sao_Paulo")
# município -> (lat, lon) da sede (IBGE)
MUNICIPIOS = {
    "sorriso": (-12.5425, -55.7211), "sinop": (-11.8604, -55.5091), "lucas_do_rio_verde": (-13.0588, -55.9042),
    "nova_mutum": (-13.8374, -56.0743), "sapezal": (-13.5422, -58.8146), "campo_novo_do_parecis": (-13.6587, -57.8907),
    "primavera_do_leste": (-15.5439, -54.2811), "rondonopolis": (-16.4673, -54.6372),
    "querencia": (-12.6093, -52.1821), "diamantino": (-14.4037, -56.4466),
}
DIA_SECO_MM = Decimal("2")
DIAS = 16


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    lats = ",".join(str(v[0]) for v in MUNICIPIOS.values())
    lons = ",".join(str(v[1]) for v in MUNICIPIOS.values())
    q = urlencode({"latitude": lats, "longitude": lons, "daily": "precipitation_sum",
                   "forecast_days": DIAS, "timezone": "America/Sao_Paulo"})
    return [Pedido("previsao_mt", f"https://api.open-meteo.com/v1/forecast?{q}", ("application/json",))]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dados = json.loads(raw)
    if isinstance(dados, dict):
        dados = [dados]
    if len(dados) != len(MUNICIPIOS):
        raise ErroFonte(f"Open-Meteo: {len(dados)} locais para {len(MUNICIPIOS)} municípios")
    emissao = agora.astimezone(SP).date()
    regs = []
    for nome, loc in zip(MUNICIPIOS, dados):
        d = loc.get("daily") or {}
        dias, chuva = d.get("time") or [], d.get("precipitation_sum") or []
        if (loc.get("daily_units") or {}).get("precipitation_sum") != "mm" or len(dias) != len(chuva):
            raise ErroFonte(f"Open-Meteo: resposta inválida para {nome}")
        serie = [(dia, decimal(v)) for dia, v in zip(dias, chuva) if dia >= emissao.isoformat()]
        for v in (x for _, x in serie if x is not None):
            if not Decimal(0) <= v <= Decimal(500):
                raise ErroFonte(f"Open-Meteo: chuva diária implausível {v} em {nome}")
        base = {"municipio": nome, "lat": MUNICIPIOS[nome][0], "lon": MUNICIPIOS[nome][1],
                "emissao": emissao.isoformat(), "data_coleta": agora.isoformat(), "modelo": "open-meteo best_match"}
        for n in (7, 15):
            janela = serie[:n]
            completo = len(janela) == n and all(v is not None for _, v in janela)
            extra = {**base, "horizonte_dias": n, "inicio": janela[0][0] if janela else None,
                     "fim": janela[-1][0] if janela else None}
            regs.append(obs(fonte="clima", serie=f"clima.chuva_{n}d", entidade=nome, referencia=emissao,
                            valor=sum(v for _, v in janela) if completo else None, unidade="mm",
                            natureza="PROJETADO", extra=extra))
            if n == 7:
                regs.append(obs(fonte="clima", serie="clima.dias_secos_7d", entidade=nome, referencia=emissao,
                                valor=sum(1 for _, v in janela if v < DIA_SECO_MM) if completo else None,
                                unidade="dias", natureza="PROJETADO",
                                extra={**extra, "criterio": f"chuva diária < {DIA_SECO_MM} mm (janela operacional)"}))
    return regs
