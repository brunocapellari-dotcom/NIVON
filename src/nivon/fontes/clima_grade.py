"""Open-Meteo em grade de 1° sobre o Brasil: base dos mapas de clima do relatório (chuva, temperatura, solo).

Mesmo provedor e mesmo modelo (best_match) do adaptador `clima`, que cobre as cidades de referência; aqui os
pontos são os nós de uma grade regular de 1° de latitude/longitude, só os que caem dentro do Brasil ou a uma
célula da fronteira (para o mapa interpolar até a borda). Lista gerada uma vez a partir da malha de UFs do IBGE
(nivon.carga.mapa_br); não muda.

Por execução, um registro por variável com a grade inteira em `grade` = [[lat, lon, valor], ...]; `valor` é a
média simples dos nós com dado (resumo). Variáveis:
  clima.grade_acum_15d      chuva dos 15 dias anteriores à emissão (mm)                       ESTIMADO
  clima.grade_previsao_15d  chuva prevista de hoje a +14 dias (mm)                              PROJETADO
  clima.grade_tmax_7d       média das máximas previstas de hoje a +6 dias (°C)                  PROJETADO
  clima.grade_tmin_7d       média das mínimas previstas de hoje a +6 dias (°C)                  PROJETADO
  clima.grade_umidade_solo  umidade do solo 9 a 27 cm no momento da coleta (% do volume)        ESTIMADO
  clima.grade_ur_7d         umidade relativa do ar média prevista, hoje a +6 dias (%)          PROJETADO
  clima.grade_ur_min_7d     média das umidades relativas mínimas diárias, hoje a +6 dias (%)   PROJETADO

Nó no mar (elevação 0 na resposta) fica sem dado: o mapa usa só nós em terra.

Limite de taxa: cada nó pesa ~2,2 chamadas (31 dias); lotes de 100 nós com PAUSA_S entre eles ficam abaixo de
600 chamadas/min. Uma coleta por dia (~2 mil chamadas) cabe no limite diário gratuito junto com `clima`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "clima_grade"
DATASET = "CLIMA_GRADE_BRASIL"  # dataset_id em nivon_observacoes (cluster)
HOSTS = frozenset({"api.open-meteo.com"})
SP = ZoneInfo("America/Sao_Paulo")
PASSADO, FUTURO, TEMP_DIAS = 15, 15, 7
SOLO = "soil_moisture_9_to_27cm"
DIARIAS = ("precipitation_sum", "temperature_2m_max", "temperature_2m_min", "relative_humidity_2m_mean",
           "relative_humidity_2m_min")
LOTE = 100
PAUSA_S = 25
SERIES = frozenset({"clima.grade_acum_15d", "clima.grade_previsao_15d", "clima.grade_tmax_7d",
                    "clima.grade_tmin_7d", "clima.grade_umidade_solo", "clima.grade_ur_7d",
                    "clima.grade_ur_min_7d"})
# latitude -> faixas de longitude (inclusivas, passo 1°) dos nós da grade
FAIXAS = {
    5.5: [(-61, -59)],
    4.5: [(-64, -59), (-52, -50)],
    3.5: [(-64, -59), (-52, -50)],
    2.5: [(-70, -66), (-64, -49)],
    1.5: [(-70, -49)],
    0.5: [(-70, -47)],
    -0.5: [(-70, -44)],
    -1.5: [(-70, -43)],
    -2.5: [(-70, -38)],
    -3.5: [(-70, -37)],
    -4.5: [(-73, -34)],
    -5.5: [(-74, -34)],
    -6.5: [(-74, -34)],
    -7.5: [(-74, -34)],
    -8.5: [(-74, -34)],
    -9.5: [(-74, -34)],
    -10.5: [(-73, -34)],
    -11.5: [(-71, -35)],
    -12.5: [(-66, -36)],
    -13.5: [(-65, -36)],
    -14.5: [(-63, -37)],
    -15.5: [(-61, -37)],
    -16.5: [(-60, -37)],
    -17.5: [(-60, -37)],
    -18.5: [(-59, -38)],
    -19.5: [(-58, -38)],
    -20.5: [(-58, -38)],
    -21.5: [(-58, -39)],
    -22.5: [(-58, -39)],
    -23.5: [(-58, -40)],
    -24.5: [(-56, -41)],
    -25.5: [(-55, -44)],
    -26.5: [(-54, -46)],
    -27.5: [(-55, -47)],
    -28.5: [(-56, -47)],
    -29.5: [(-57, -47)],
    -30.5: [(-57, -48)],
    -31.5: [(-57, -49)],
    -32.5: [(-56, -49)],
    -33.5: [(-55, -51)],
    -34.5: [(-53, -51)],
}
NOS = [(lat, float(lon)) for lat, faixas in FAIXAS.items() for a, b in faixas for lon in range(a, b + 1)]


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    out = []
    for k in range(0, len(NOS), LOTE):
        lote = NOS[k:k + LOTE]
        q = urlencode({"latitude": ",".join(str(a) for a, _ in lote), "longitude": ",".join(str(b) for _, b in lote),
                       "daily": ",".join(DIARIAS), "current": SOLO,
                       "past_days": PASSADO, "forecast_days": FUTURO + 1, "timezone": "America/Sao_Paulo"})
        out.append(Pedido(f"grade_{k // LOTE:02d}", f"https://api.open-meteo.com/v1/forecast?{q}",
                          ("application/json",), contexto={"inicio": k, "fim": k + len(lote)}))
    return out


def _faixa(v, lo, hi, nome):
    if v is not None and not Decimal(lo) <= v <= Decimal(hi):
        raise ErroFonte(f"Open-Meteo grade: {nome} implausível ({v})")
    return v


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    """Valores de cada nó do lote (registro intermediário; `consolidar` monta as observações)."""
    dados = json.loads(raw)
    dados = [dados] if isinstance(dados, dict) else dados
    nos = NOS[pedido.contexto["inicio"]:pedido.contexto["fim"]]
    if len(dados) != len(nos):
        raise ErroFonte(f"Open-Meteo grade: {len(dados)} locais para {len(nos)} nós")
    hoje = agora.astimezone(SP).date()
    fim_prev = (hoje + timedelta(days=FUTURO - 1)).isoformat()
    fim_temp = (hoje + timedelta(days=TEMP_DIAS - 1)).isoformat()
    ini_pass = (hoje - timedelta(days=PASSADO)).isoformat()
    out = []
    for (lat, lon), loc in zip(nos, dados):
        d, u = loc.get("daily") or {}, loc.get("daily_units") or {}
        dias = d.get("time") or []
        if u.get("precipitation_sum") != "mm" or u.get("temperature_2m_max") != "°C":
            raise ErroFonte("Open-Meteo grade: unidade inesperada")
        col = {k: [decimal(x) for x in (d.get(k) or [])] for k in DIARIAS}
        if any(len(v) != len(dias) for v in col.values()):
            raise ErroFonte("Open-Meteo grade: série diária incompleta")

        def janela(campo, ini, fim, dias=dias, col=col):
            vals = [v for dia, v in zip(dias, col[campo]) if ini <= dia <= fim]
            return vals if vals and all(v is not None for v in vals) else None

        passado = janela("precipitation_sum", ini_pass, (hoje - timedelta(days=1)).isoformat())
        futuro = janela("precipitation_sum", hoje.isoformat(), fim_prev)
        tmax = janela("temperature_2m_max", hoje.isoformat(), fim_temp)
        tmin = janela("temperature_2m_min", hoje.isoformat(), fim_temp)
        ur = janela("relative_humidity_2m_mean", hoje.isoformat(), fim_temp)
        ur_min = janela("relative_humidity_2m_min", hoje.isoformat(), fim_temp)

        def media7(x, lo, hi, nome):
            return _faixa(sum(x) / len(x) if x and len(x) == TEMP_DIAS else None, lo, hi, nome)

        if loc.get("elevation") == 0:  # nó no mar: a Open-Meteo devolve solo 0 e clima oceânico; fica sem dado
            out.append({"no": (lat, lon), **dict.fromkeys(v for v, *_ in _META)})
            continue
        solo = decimal((loc.get("current") or {}).get(SOLO))
        out.append({"no": (lat, lon),
                    "acum_15d": _faixa(sum(passado) if passado and len(passado) == PASSADO else None, 0, 3000,
                                       "chuva"),
                    "previsao_15d": _faixa(sum(futuro) if futuro and len(futuro) == FUTURO else None, 0, 3000,
                                           "chuva"),
                    "tmax_7d": _faixa(sum(tmax) / len(tmax) if tmax and len(tmax) == TEMP_DIAS else None, -15, 50,
                                      "temperatura"),
                    "tmin_7d": _faixa(sum(tmin) / len(tmin) if tmin and len(tmin) == TEMP_DIAS else None, -25, 45,
                                      "temperatura"),
                    "umidade_solo": None if solo is None else _faixa(solo, 0, 1, "umidade do solo") * 100,
                    "ur_7d": media7(ur, 0, 100, "umidade do ar"), "ur_min_7d": media7(ur_min, 0, 100, "umidade do ar")})
    return out


_META = (("acum_15d", "mm", "ESTIMADO", f"{PASSADO} dias anteriores à emissão"),
         ("previsao_15d", "mm", "PROJETADO", f"hoje a +{FUTURO - 1} dias"),
         ("tmax_7d", "°C", "PROJETADO", f"média das máximas, hoje a +{TEMP_DIAS - 1} dias"),
         ("tmin_7d", "°C", "PROJETADO", f"média das mínimas, hoje a +{TEMP_DIAS - 1} dias"),
         ("umidade_solo", "%", "ESTIMADO", "camada de 9 a 27 cm, no momento da coleta (m³/m³ x100)"),
         ("ur_7d", "%", "PROJETADO", f"umidade relativa média, hoje a +{TEMP_DIAS - 1} dias"),
         ("ur_min_7d", "%", "PROJETADO", f"média das mínimas diárias de umidade relativa, hoje a +{TEMP_DIAS - 1} dias"))


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Um registro por variável com a grade inteira. Lote que falhou fica de fora (nós sem dado)."""
    if not registros:
        return []
    emissao = agora.astimezone(SP).date()
    out = []
    for var, unidade, natureza, janela in _META:
        grade = [[lat, lon, float(round(r[var], 1))] for r in registros if r[var] is not None
                 for lat, lon in [r["no"]]]
        media = (sum(Decimal(str(g[2])) for g in grade) / len(grade)).quantize(Decimal("0.1")) if grade else None
        out.append(obs(fonte="clima", serie=f"clima.grade_{var}", entidade="brasil", referencia=emissao,
                       valor=media, unidade=unidade, natureza=natureza,
                       extra={"grade": grade, "passo_graus": 1, "nos": len(grade), "nos_esperados": len(NOS),
                              "janela": janela, "emissao": emissao.isoformat(), "data_coleta": agora.isoformat(),
                              "modelo": "open-meteo best_match", "resumo_valor": "média simples dos nós"}))
    return out
