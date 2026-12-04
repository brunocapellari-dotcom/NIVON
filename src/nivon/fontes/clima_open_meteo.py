"""Clima nos polos produtores de MT: chuva acumulada (7 e 15 dias), próximos 7 dias e umidade do solo.

Fonte: Open-Meteo Forecast API (sem chave), uma chamada com todos os municípios, com
`past_days` para o acumulado. Acumulado passado e umidade do solo são estimativa de modelo
(ESTIMADO, não pluviômetro); próximos 7 dias é previsão (PROJETADO). Referência = data de
emissão (America/Sao_Paulo). Plano gratuito é para uso não comercial: distribuição externa
paga exige plano comercial da Open-Meteo (ver config/fontes.yaml).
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
SERIES = frozenset({"clima.acum_7d", "clima.acum_15d", "clima.chuva_7d", "clima.umidade_solo"})
SP = ZoneInfo("America/Sao_Paulo")
# município -> (lat, lon) da sede (IBGE)
MUNICIPIOS = {
    "sorriso": (-12.5425, -55.7211), "sinop": (-11.8604, -55.5091), "lucas_do_rio_verde": (-13.0588, -55.9042),
    "nova_mutum": (-13.8374, -56.0743), "sapezal": (-13.5422, -58.8146), "campo_novo_do_parecis": (-13.6587, -57.8907),
    "primavera_do_leste": (-15.5439, -54.2811), "rondonopolis": (-16.4673, -54.6372),
    "querencia": (-12.6093, -52.1821), "diamantino": (-14.4037, -56.4466),
}
# nome de exibição (com acento e espaço); a chave técnica fica na entidade
NOMES = {"sorriso": "Sorriso", "sinop": "Sinop", "lucas_do_rio_verde": "Lucas do Rio Verde",
         "nova_mutum": "Nova Mutum", "sapezal": "Sapezal", "campo_novo_do_parecis": "Campo Novo do Parecis",
         "primavera_do_leste": "Primavera do Leste", "rondonopolis": "Rondonópolis",
         "querencia": "Querência", "diamantino": "Diamantino"}
PASSADO = 15
FUTURO = 7
SOLO = "soil_moisture_9_to_27cm"  # m³/m³, camada de raiz


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    lats = ",".join(str(v[0]) for v in MUNICIPIOS.values())
    lons = ",".join(str(v[1]) for v in MUNICIPIOS.values())
    q = urlencode({"latitude": lats, "longitude": lons, "daily": "precipitation_sum", "hourly": SOLO,
                   "past_days": PASSADO, "forecast_days": FUTURO + 1, "timezone": "America/Sao_Paulo"})
    return [Pedido("previsao_mt", f"https://api.open-meteo.com/v1/forecast?{q}", ("application/json",))]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dados = json.loads(raw)
    if isinstance(dados, dict):
        dados = [dados]
    if len(dados) != len(MUNICIPIOS):
        raise ErroFonte(f"Open-Meteo: {len(dados)} locais para {len(MUNICIPIOS)} municípios")
    agora_sp = agora.astimezone(SP)
    emissao, hoje = agora_sp.date(), agora_sp.date().isoformat()
    regs = []
    for nome, loc in zip(MUNICIPIOS, dados):
        d = loc.get("daily") or {}
        dias, chuva = d.get("time") or [], d.get("precipitation_sum") or []
        if (loc.get("daily_units") or {}).get("precipitation_sum") != "mm" or len(dias) != len(chuva):
            raise ErroFonte(f"Open-Meteo: resposta inválida para {nome}")
        serie = [(dia, decimal(v)) for dia, v in zip(dias, chuva)]
        for v in (x for _, x in serie if x is not None):
            if not Decimal(0) <= v <= Decimal(500):
                raise ErroFonte(f"Open-Meteo: chuva diária implausível {v} em {nome}")
        passado = [x for x in serie if x[0] < hoje]
        futuro = [x for x in serie if x[0] >= hoje]
        base = {"municipio": nome, "nome": NOMES[nome], "lat": MUNICIPIOS[nome][0], "lon": MUNICIPIOS[nome][1],
                "emissao": emissao.isoformat(), "data_coleta": agora.isoformat(), "modelo": "open-meteo best_match"}

        def soma(janela, n):
            return sum(v for _, v in janela) if len(janela) == n and all(v is not None for _, v in janela) else None

        for n in (7, 15):
            janela = passado[-n:]
            regs.append(obs(fonte="clima", serie=f"clima.acum_{n}d", entidade=nome, referencia=emissao,
                            valor=soma(janela, n), unidade="mm", natureza="ESTIMADO",
                            extra={**base, "janela_dias": n, "inicio": janela[0][0] if janela else None,
                                   "fim": janela[-1][0] if janela else None}))
        janela = futuro[:FUTURO]
        regs.append(obs(fonte="clima", serie="clima.chuva_7d", entidade=nome, referencia=emissao,
                        valor=soma(janela, FUTURO), unidade="mm", natureza="PROJETADO",
                        extra={**base, "horizonte_dias": FUTURO, "inicio": janela[0][0] if janela else None,
                               "fim": janela[-1][0] if janela else None}))
        h = loc.get("hourly") or {}
        horas, solo = h.get("time") or [], h.get(SOLO) or []
        if len(horas) != len(solo):
            raise ErroFonte(f"Open-Meteo: umidade do solo inválida para {nome}")
        agora_txt = agora_sp.strftime("%Y-%m-%dT%H:%M")
        atual = [(t, v) for t, v in zip(horas, solo) if t <= agora_txt and v is not None]
        umidade = None
        if atual:
            v = decimal(atual[-1][1])
            if not Decimal(0) <= v <= Decimal(1):
                raise ErroFonte(f"Open-Meteo: umidade do solo implausível {v} em {nome}")
            umidade = (v * 100).quantize(Decimal("0.1"))
        regs.append(obs(fonte="clima", serie="clima.umidade_solo", entidade=nome, referencia=emissao,
                        valor=umidade, unidade="%", natureza="ESTIMADO",
                        extra={**base, "camada": "9 a 27 cm", "hora": atual[-1][0] if atual else None,
                               "unidade_origem": "m³/m³ (x100 = % volume)"}))
    return regs
