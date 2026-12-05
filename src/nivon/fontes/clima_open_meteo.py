"""Clima nos polos produtores de MT: previsão de hoje (chuva, máxima e mínima), chuva acumulada (7 e 15
dias), próximos 7 dias e umidade do solo.

Fonte: Open-Meteo Forecast API (sem chave), uma chamada com todos os municípios, com
`past_days` para o acumulado. Acumulado passado e umidade do solo são estimativa de modelo
(ESTIMADO, não pluviômetro); próximos 7 dias é previsão (PROJETADO). Referência = data de
emissão (America/Sao_Paulo). Chuva e temperatura de hoje são previsão (PROJETADO). Plano gratuito é para uso não comercial: distribuição externa
paga exige plano comercial da Open-Meteo (ver config/fontes.yaml).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "clima"
DATASET = "CLIMA_PREVISAO_MT"
HOSTS = frozenset({"api.open-meteo.com", "archive-api.open-meteo.com"})
SERIES = frozenset({"clima.chuva_hoje", "clima.temp_max_hoje", "clima.temp_min_hoje", "clima.acum_7d",
                    "clima.acum_15d", "clima.chuva_7d", "clima.umidade_solo"})
TEMPERATURAS = (("temperature_2m_max", "clima.temp_max_hoje"), ("temperature_2m_min", "clima.temp_min_hoje"))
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
# Carga histórica (treino da IA): Open-Meteo Historical Weather (reanálise ERA5/ERA5-Land), um
# pedido por ano com todos os municípios. Camada de solo da reanálise é 7 a 28 cm (registrada no
# extra); a reanálise chega com ~5 dias de atraso. Previsão (chuva_7d) não tem histórico aqui.
ARQUIVO = "https://archive-api.open-meteo.com/v1/archive"
SOLO_ARQUIVO = "soil_moisture_7_to_28cm"
HORA_BOLETIM = "06:00"  # umidade do dia = leitura das 06h (hora do boletim)
HISTORICO_MIN = date(2015, 1, 1)
ATRASO_ARQUIVO = 6
PAUSA_S = 61  # carga histórica: 1 ano x 10 locais pesa ~260 chamadas no limite por minuto da Open-Meteo


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    lats = ",".join(str(v[0]) for v in MUNICIPIOS.values())
    lons = ",".join(str(v[1]) for v in MUNICIPIOS.values())
    hoje = agora.astimezone(SP).date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        fim_max = hoje - timedelta(days=ATRASO_ARQUIVO)
        out = []
        for ano in range(hist[0].year, min(hist[1], fim_max).year + 1):
            ini, fim = max(hist[0], date(ano, 1, 1)), min(hist[1], fim_max, date(ano, 12, 31))
            if ini > fim:
                continue
            q = urlencode({"latitude": lats, "longitude": lons, "daily": "precipitation_sum",
                           "hourly": SOLO_ARQUIVO, "start_date": (ini - timedelta(days=PASSADO)).isoformat(),
                           "end_date": fim.isoformat(), "timezone": "America/Sao_Paulo"})
            out.append(Pedido(f"arquivo_{ano}", f"{ARQUIVO}?{q}", ("application/json",),
                              contexto={"tipo": "arquivo", "inicio": ini.isoformat(), "fim": fim.isoformat()}))
        return out
    diario = ",".join(["precipitation_sum"] + [c for c, _ in TEMPERATURAS])
    q = urlencode({"latitude": lats, "longitude": lons, "daily": diario, "hourly": SOLO,
                   "past_days": PASSADO, "forecast_days": FUTURO + 1, "timezone": "America/Sao_Paulo"})
    return [Pedido("previsao_mt", f"https://api.open-meteo.com/v1/forecast?{q}", ("application/json",))]


def _chuva_diaria(loc: dict, nome: str) -> list[tuple[str, Decimal | None]]:
    d = loc.get("daily") or {}
    dias, chuva = d.get("time") or [], d.get("precipitation_sum") or []
    if (loc.get("daily_units") or {}).get("precipitation_sum") != "mm" or len(dias) != len(chuva):
        raise ErroFonte(f"Open-Meteo: resposta inválida para {nome}")
    serie = [(dia, decimal(v)) for dia, v in zip(dias, chuva)]
    for v in (x for _, x in serie if x is not None):
        if not Decimal(0) <= v <= Decimal(500):
            raise ErroFonte(f"Open-Meteo: chuva diária implausível {v} em {nome}")
    return serie


def _temperaturas_hoje(loc: dict, nome: str, hoje: str) -> dict[str, Decimal | None]:
    """Máxima e mínima previstas para hoje (°C), por série."""
    d = loc.get("daily") or {}
    dias, out = d.get("time") or [], {}
    for campo, serie in TEMPERATURAS:
        vals = d.get(campo) or []
        if (loc.get("daily_units") or {}).get(campo) != "°C" or len(vals) != len(dias):
            raise ErroFonte(f"Open-Meteo: temperatura inválida para {nome}")
        v = decimal(dict(zip(dias, vals)).get(hoje))
        if v is not None and not Decimal(-10) <= v <= Decimal(50):
            raise ErroFonte(f"Open-Meteo: temperatura implausível {v} em {nome}")
        out[serie] = v
    return out


def _umidade(v, nome) -> Decimal | None:
    if v is None:
        return None
    v = decimal(v)
    if not Decimal(0) <= v <= Decimal(1):
        raise ErroFonte(f"Open-Meteo: umidade do solo implausível {v} em {nome}")
    return (v * 100).quantize(Decimal("0.1"))


def _normalizar_arquivo(pedido: Pedido, dados: list, agora: datetime) -> list[dict]:
    """Um registro por município e dia do período, como se coletado às 06h daquele dia."""
    ini, fim = date.fromisoformat(pedido.contexto["inicio"]), date.fromisoformat(pedido.contexto["fim"])
    regs = []
    for nome, loc in zip(MUNICIPIOS, dados):
        chuva = dict(_chuva_diaria(loc, nome))
        h = loc.get("hourly") or {}
        horas, solo = h.get("time") or [], h.get(SOLO_ARQUIVO) or []
        if len(horas) != len(solo):
            raise ErroFonte(f"Open-Meteo arquivo: umidade do solo inválida para {nome}")
        solo_dia = {t[:10]: v for t, v in zip(horas, solo) if t[11:16] == HORA_BOLETIM}
        base = {"municipio": nome, "nome": NOMES[nome], "lat": MUNICIPIOS[nome][0], "lon": MUNICIPIOS[nome][1],
                "data_coleta": agora.isoformat(), "modelo": "open-meteo historical (reanálise ERA5)",
                "carga_historica": True}
        dia = ini
        while dia <= fim:
            for n in (7, 15):
                janela = [(dia - timedelta(days=k)).isoformat() for k in range(n, 0, -1)]
                vals = [chuva.get(x) for x in janela]
                valor = sum(vals) if all(v is not None for v in vals) else None
                regs.append(obs(fonte="clima", serie=f"clima.acum_{n}d", entidade=nome, referencia=dia,
                                valor=valor, unidade="mm", natureza="ESTIMADO",
                                extra={**base, "emissao": dia.isoformat(), "janela_dias": n,
                                       "inicio": janela[0], "fim": janela[-1]}))
            regs.append(obs(fonte="clima", serie="clima.umidade_solo", entidade=nome, referencia=dia,
                            valor=_umidade(solo_dia.get(dia.isoformat()), nome), unidade="%", natureza="ESTIMADO",
                            extra={**base, "emissao": dia.isoformat(), "camada": "7 a 28 cm (reanálise)",
                                   "hora": f"{dia.isoformat()}T{HORA_BOLETIM}",
                                   "unidade_origem": "m³/m³ (x100 = % volume)"}))
            dia += timedelta(days=1)
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dados = json.loads(raw)
    if isinstance(dados, dict):
        dados = [dados]
    if len(dados) != len(MUNICIPIOS):
        raise ErroFonte(f"Open-Meteo: {len(dados)} locais para {len(MUNICIPIOS)} municípios")
    if (pedido.contexto or {}).get("tipo") == "arquivo":
        return _normalizar_arquivo(pedido, dados, agora)
    agora_sp = agora.astimezone(SP)
    emissao, hoje = agora_sp.date(), agora_sp.date().isoformat()
    regs = []
    for nome, loc in zip(MUNICIPIOS, dados):
        serie = _chuva_diaria(loc, nome)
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
        hoje_v = futuro[0][1] if futuro and futuro[0][0] == hoje else None
        regs.append(obs(fonte="clima", serie="clima.chuva_hoje", entidade=nome, referencia=emissao,
                        valor=hoje_v, unidade="mm", natureza="PROJETADO", extra={**base, "dia": hoje}))
        for serie, v in _temperaturas_hoje(loc, nome, hoje).items():
            regs.append(obs(fonte="clima", serie=serie, entidade=nome, referencia=emissao, valor=v, unidade="°C",
                            natureza="PROJETADO", extra={**base, "dia": hoje}))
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
