"""Clima nos polos produtores de MT e em outras regiões (MATOPIBA, GO, MS, PR, RS e Argentina): previsão de hoje (chuva, máxima e mínima), chuva acumulada (7 e 15
dias), próximos 7 e 15 dias (com a chuva prevista dia a dia) e umidade do solo.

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

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "clima"
DATASET = "CLIMA_PREVISAO_MT"
HOSTS = frozenset({"api.open-meteo.com", "archive-api.open-meteo.com"})
SERIES = frozenset({"clima.chuva_hoje", "clima.temp_max_hoje", "clima.temp_min_hoje", "clima.acum_7d",
                    "clima.acum_15d", "clima.chuva_7d", "clima.previsao_15d", "clima.umidade_solo",
                    "clima.tmax_dia", "clima.tmin_dia", "clima.ur_media_dia", "clima.ur_min_dia",
                    "clima.solo_reanalise"})
# Reanálise ERA5 por dia (comparação do relatório de Clima com o mesmo período do ano anterior e a média
# 2010-2024): temperatura e umidade do ar diárias, e a umidade do solo na MESMA camada da média (7 a 28 cm).
DIARIO_REANALISE = (("temperature_2m_max", "clima.tmax_dia", "°C"), ("temperature_2m_min", "clima.tmin_dia", "°C"),
                    ("relative_humidity_2m_mean", "clima.ur_media_dia", "%"),
                    ("relative_humidity_2m_min", "clima.ur_min_dia", "%"))
RECENTE_DIAS = 20  # coleta diária: últimos dias da reanálise (chega com ~5 dias de atraso)
TEMPERATURAS = (("temperature_2m_max", "clima.temp_max_hoje"), ("temperature_2m_min", "clima.temp_min_hoje"))
SP = ZoneInfo("America/Sao_Paulo")
# município -> (lat, lon) da sede (IBGE)
MUNICIPIOS = {
    "sorriso": (-12.5425, -55.7211), "sinop": (-11.8604, -55.5091), "lucas_do_rio_verde": (-13.0588, -55.9042),
    "nova_mutum": (-13.8374, -56.0743), "sapezal": (-13.5422, -58.8146), "campo_novo_do_parecis": (-13.6587, -57.8907),
    "primavera_do_leste": (-15.5439, -54.2811), "rondonopolis": (-16.4673, -54.6372),
    "querencia": (-12.6093, -52.1821), "diamantino": (-14.4037, -56.4466),
    # outras regiões produtoras (sede do município; Argentina: cidade-polo da zona núcleo)
    "rio_verde": (-17.7923, -50.9192), "dourados": (-22.2231, -54.8118), "cascavel": (-24.9555, -53.4552),
    "cruz_alta": (-28.6386, -53.6063), "luis_eduardo_magalhaes": (-12.0956, -45.7866),
    "balsas": (-7.5325, -46.0356), "urucui": (-7.2294, -44.5561), "campos_lindos": (-7.9897, -46.8645),
    "santarem": (-2.4431, -54.7083), "miritituba": (-4.2889, -55.9633), "uberlandia": (-18.9186, -48.2772),
    "ribeirao_preto": (-21.1775, -47.8103), "chapeco": (-27.1004, -52.6152),
    "pergamino_ar": (-33.8899, -60.5736), "marcos_juarez_ar": (-32.6973, -62.1063),
    "pehuajo_ar": (-35.8108, -61.8968),
}
# nome de exibição (com acento e espaço); a chave técnica fica na entidade
NOMES = {"sorriso": "Sorriso", "sinop": "Sinop", "lucas_do_rio_verde": "Lucas do Rio Verde",
         "nova_mutum": "Nova Mutum", "sapezal": "Sapezal", "campo_novo_do_parecis": "Campo Novo do Parecis",
         "primavera_do_leste": "Primavera do Leste", "rondonopolis": "Rondonópolis",
         "querencia": "Querência", "diamantino": "Diamantino",
         "rio_verde": "Rio Verde (GO)", "dourados": "Dourados (MS)", "cascavel": "Cascavel (PR)",
         "cruz_alta": "Cruz Alta (RS)", "luis_eduardo_magalhaes": "Luís Eduardo Magalhães (BA)",
         "santarem": "Santarém (PA)", "miritituba": "Miritituba (Itaituba, PA)",
         "uberlandia": "Uberlândia (MG)", "ribeirao_preto": "Ribeirão Preto (SP)", "chapeco": "Chapecó (SC)",
         "balsas": "Balsas (MA)", "urucui": "Uruçuí (PI)", "campos_lindos": "Campos Lindos (TO)",
         "pergamino_ar": "Pergamino (BA, Arg.)", "marcos_juarez_ar": "Marcos Juárez (Cór., Arg.)",
         "pehuajo_ar": "Pehuajó (BA, Arg.)"}
PASSADO = 15
FUTURO = 7
FUTURO_LONGO = 15  # previsão dia a dia (hoje + 14) para o gráfico e o alerta de dias secos
SOLO = "soil_moisture_9_to_27cm"  # m³/m³, camada de raiz
# Carga histórica (treino da IA): Open-Meteo Historical Weather (reanálise ERA5/ERA5-Land), um
# pedido por ano com todos os municípios. Camada de solo da reanálise é 7 a 28 cm (registrada no
# extra); a reanálise chega com ~5 dias de atraso. Previsão (chuva_7d) não tem histórico aqui.
ARQUIVO = "https://archive-api.open-meteo.com/v1/archive"
SOLO_ARQUIVO = "soil_moisture_7_to_28cm"
HORA_BOLETIM = "06:00"  # umidade do dia = leitura das 06h (hora do boletim)
HISTORICO_MIN = INICIO_HISTORICO  # ERA5 vai até 1940; o NIVON só carrega de 2010 em diante
ATRASO_ARQUIVO = 6
PAUSA_S = 61  # carga histórica: 1 ano x 21 locais pesa ~550 chamadas no limite (600/min) da Open-Meteo
LOTE_ARQUIVO = 20  # locais por pedido da carga histórica (abaixo do limite por minuto)


def _so_alguns(env) -> list[str]:
    """Carga histórica de municípios novos: NIVON_CLIMA_MUNICIPIOS=a,b (vazio = todos)."""
    txt = str((env or {}).get("NIVON_CLIMA_MUNICIPIOS") or "").strip()
    if not txt:
        return list(MUNICIPIOS)
    nomes = [x.strip() for x in txt.split(",") if x.strip()]
    if fora := [x for x in nomes if x not in MUNICIPIOS]:
        raise ErroFonte(f"NIVON_CLIMA_MUNICIPIOS com município desconhecido: {', '.join(fora)}")
    return nomes


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.astimezone(SP).date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    nomes = _so_alguns(env) if hist else list(MUNICIPIOS)
    if hist and str((env or {}).get("NIVON_CLIMA_HIST") or "").strip() == "tempo":
        # carga histórica só de temperatura e umidade do ar (diárias, leves): um pedido por ano e lote
        fim_max = hoje - timedelta(days=ATRASO_ARQUIVO)
        out = []
        for ano in range(hist[0].year, min(hist[1], fim_max).year + 1):
            ini, fim = max(hist[0], date(ano, 1, 1)), min(hist[1], fim_max, date(ano, 12, 31))
            if ini > fim:
                continue
            for k in range(0, len(nomes), LOTE_ARQUIVO):
                parte = nomes[k:k + LOTE_ARQUIVO]
                out.append(_pedido_reanalise(f"tempo_{ano}_{k // LOTE_ARQUIVO}", parte, ini, fim, solo=False))
        return out
    if hist:
        fim_max = hoje - timedelta(days=ATRASO_ARQUIVO)
        out = []
        for ano in range(hist[0].year, min(hist[1], fim_max).year + 1):
            ini, fim = max(hist[0], date(ano, 1, 1)), min(hist[1], fim_max, date(ano, 12, 31))
            if ini > fim:
                continue
            for k in range(0, len(nomes), LOTE_ARQUIVO):  # lote menor que o limite por minuto
                parte = nomes[k:k + LOTE_ARQUIVO]
                q = urlencode({"latitude": ",".join(str(MUNICIPIOS[x][0]) for x in parte),
                               "longitude": ",".join(str(MUNICIPIOS[x][1]) for x in parte),
                               "daily": "precipitation_sum", "hourly": SOLO_ARQUIVO,
                               "start_date": max(HISTORICO_MIN, ini - timedelta(days=PASSADO)).isoformat(),
                               "end_date": fim.isoformat(), "timezone": "America/Sao_Paulo"})
                chave = f"arquivo_{ano}" if len(nomes) <= LOTE_ARQUIVO else f"arquivo_{ano}_{k // LOTE_ARQUIVO}"
                out.append(Pedido(chave, f"{ARQUIVO}?{q}", ("application/json",),
                                  contexto={"tipo": "arquivo", "inicio": ini.isoformat(), "fim": fim.isoformat(),
                                            "municipios": parte}))
        return out
    lats = ",".join(str(MUNICIPIOS[n][0]) for n in nomes)
    lons = ",".join(str(MUNICIPIOS[n][1]) for n in nomes)
    diario = ",".join(["precipitation_sum"] + [c for c, _ in TEMPERATURAS])
    q = urlencode({"latitude": lats, "longitude": lons, "daily": diario, "hourly": SOLO,
                   "past_days": PASSADO, "forecast_days": FUTURO_LONGO + 1, "timezone": "America/Sao_Paulo"})
    fim = hoje - timedelta(days=ATRASO_ARQUIVO)
    return [Pedido("previsao_mt", f"https://api.open-meteo.com/v1/forecast?{q}", ("application/json",)),
            _pedido_reanalise("reanalise_recente", nomes, fim - timedelta(days=RECENTE_DIAS - 1), fim, solo=True)]


def _pedido_reanalise(chave: str, nomes: list[str], ini: date, fim: date, *, solo: bool) -> Pedido:
    """Reanálise ERA5 por dia: temperatura e umidade do ar (e, com solo, a umidade do solo 7 a 28 cm às 06h)."""
    params = {"latitude": ",".join(str(MUNICIPIOS[x][0]) for x in nomes),
              "longitude": ",".join(str(MUNICIPIOS[x][1]) for x in nomes),
              "daily": ",".join(c for c, _, _ in DIARIO_REANALISE),
              "start_date": ini.isoformat(), "end_date": fim.isoformat(), "timezone": "America/Sao_Paulo"}
    if solo:
        params["hourly"] = SOLO_ARQUIVO
    return Pedido(chave, f"{ARQUIVO}?{urlencode(params)}", ("application/json",),
                  contexto={"tipo": "reanalise", "solo": solo, "inicio": ini.isoformat(), "fim": fim.isoformat(),
                            "municipios": nomes})


def _normalizar_reanalise(pedido: Pedido, dados: list, agora: datetime) -> list[dict]:
    """Um registro por município, dia e variável da reanálise (ESTIMADO). Valor ausente fica None, nunca zero."""
    ctx = pedido.contexto
    ini, fim = ctx["inicio"], ctx["fim"]
    regs = []
    for nome, loc in zip(ctx["municipios"], dados):
        d = loc.get("daily") or {}
        dias = d.get("time") or []
        un = loc.get("daily_units") or {}
        base = {"municipio": nome, "nome": NOMES[nome], "lat": MUNICIPIOS[nome][0], "lon": MUNICIPIOS[nome][1],
                "data_coleta": agora.isoformat(), "modelo": "open-meteo historical (reanálise ERA5)"}
        for campo, serie, unidade in DIARIO_REANALISE:
            vals = d.get(campo) or []
            if len(vals) != len(dias) or (vals and un.get(campo) != unidade):
                raise ErroFonte(f"Open-Meteo reanálise: {campo} inválido para {nome}")
            for dia, v in zip(dias, vals):
                if not ini <= dia <= fim:
                    continue
                x = None if v is None else decimal(v)
                faixa = (Decimal(0), Decimal(100)) if unidade == "%" else (Decimal(-30), Decimal(55))  # °C
                if x is not None and not faixa[0] <= x <= faixa[1]:
                    raise ErroFonte(f"Open-Meteo reanálise: {campo} implausível {x} em {nome}")
                regs.append(obs(fonte="clima", serie=serie, entidade=nome, referencia=date.fromisoformat(dia),
                                valor=x, unidade=unidade, natureza="ESTIMADO", extra={**base, "dia": dia}))
        if ctx.get("solo"):
            h = loc.get("hourly") or {}
            horas, solo = h.get("time") or [], h.get(SOLO_ARQUIVO) or []
            if len(horas) != len(solo):
                raise ErroFonte(f"Open-Meteo reanálise: umidade do solo inválida para {nome}")
            for t, v in zip(horas, solo):
                if t[11:16] != HORA_BOLETIM or not ini <= t[:10] <= fim:
                    continue
                regs.append(obs(fonte="clima", serie="clima.solo_reanalise", entidade=nome,
                                referencia=date.fromisoformat(t[:10]), valor=_umidade(v, nome), unidade="%",
                                natureza="ESTIMADO",
                                extra={**base, "camada": "7 a 28 cm (reanálise)", "hora": t,
                                       "unidade_origem": "m³/m³ (x100 = % volume)"}))
    return regs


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
    ini = max(HISTORICO_MIN, date.fromisoformat(pedido.contexto["inicio"]))
    fim = date.fromisoformat(pedido.contexto["fim"])
    regs = []
    for nome, loc in zip(pedido.contexto.get("municipios") or MUNICIPIOS, dados):
        chuva = {dia: valor for dia, valor in _chuva_diaria(loc, nome)
                 if dia >= HISTORICO_MIN.isoformat()}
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
    esperados = (pedido.contexto or {}).get("municipios") or list(MUNICIPIOS)
    if len(dados) != len(esperados):
        raise ErroFonte(f"Open-Meteo: {len(dados)} locais para {len(esperados)} municípios")
    if (pedido.contexto or {}).get("tipo") == "arquivo":
        return _normalizar_arquivo(pedido, dados, agora)
    if (pedido.contexto or {}).get("tipo") == "reanalise":
        return _normalizar_reanalise(pedido, dados, agora)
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
            extra = {**base, "janela_dias": n, "inicio": janela[0][0] if janela else None,
                     "fim": janela[-1][0] if janela else None}
            if n == PASSADO:  # dia a dia do passado recente, para o gráfico passado x previsão
                extra["diaria"] = [[dia, None if v is None else float(v)] for dia, v in janela]
            regs.append(obs(fonte="clima", serie=f"clima.acum_{n}d", entidade=nome, referencia=emissao,
                            valor=soma(janela, n), unidade="mm", natureza="ESTIMADO", extra=extra))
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
        longa = futuro[:FUTURO_LONGO]
        regs.append(obs(fonte="clima", serie="clima.previsao_15d", entidade=nome, referencia=emissao,
                        valor=soma(longa, FUTURO_LONGO), unidade="mm", natureza="PROJETADO",
                        extra={**base, "horizonte_dias": FUTURO_LONGO,
                               "inicio": longa[0][0] if longa else None, "fim": longa[-1][0] if longa else None,
                               "diaria": [[dia, None if v is None else float(v)] for dia, v in longa]}))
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
