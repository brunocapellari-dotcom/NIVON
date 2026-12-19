"""Banco Central: PTAX venda (Olinda/PTAX), meta Selic Copom (SGS 432) e Focus para o boletim.

Focus (Olinda/Expectativas, ExpectativasMercadoAnuais, baseCalculo 0): mediana do mercado para o
dólar no fim do ano corrente e do próximo e para a Selic no fim do próximo ano. Referência = data
da pesquisa (sexta); é expectativa -> natureza PROJETADO.

PTAX: boletim de fechamento do dia (CotacaoDolarPeriodo), referência = data da cotação.
Selic: SGS 432 publica a meta vigente por dia e pode trazer dias à frente (meta já
decidida); só entram dias até hoje (America/Sao_Paulo), nunca datas futuras.
O coletor legado `ptax` (nivon_core.ptax_quotes) continua para seus consumidores; este
adaptador grava as séries do catálogo `bcb.ptax_venda` e `bcb.selic_meta`.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "bcb"
DATASET = "BCB_PTAX_SELIC_BOLETIM"
HOSTS = frozenset({"olinda.bcb.gov.br", "api.bcb.gov.br"})
SERIES = frozenset({"bcb.ptax_venda", "bcb.selic_meta", "bcb.focus_cambio_ano", "bcb.focus_cambio_prox",
                    "bcb.focus_selic_prox"})
FOCUS = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoAnuais"
FOCUS_JANELA_DIAS = 21
# (indicador Olinda, anos à frente do ano da pesquisa) -> série; faixa de plausibilidade da mediana
FOCUS_SERIES = {("Câmbio", 0): "bcb.focus_cambio_ano", ("Câmbio", 1): "bcb.focus_cambio_prox",
                ("Selic", 1): "bcb.focus_selic_prox"}
FOCUS_FAIXA = {"Câmbio": (Decimal("0.5"), Decimal("50")), "Selic": (Decimal(0), Decimal(100))}
SP = ZoneInfo("America/Sao_Paulo")
JANELA_DIAS = 10
SELIC_JANELA_DIAS = 20  # SGS 432 é diário (todo dia corrido): cobre os 20 últimos pontos de antes
OLINDA = "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata"


PAUSA_S = 1  # carga histórica: dezenas de pedidos ao mesmo provedor
HISTORICO_MIN = INICIO_HISTORICO


def _ptax_url(ini: date, fim: date) -> str:
    return (f"{OLINDA}/CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
            f"?@dataInicial='{ini:%m-%d-%Y}'&@dataFinalCotacao='{fim:%m-%d-%Y}'&$format=json")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.astimezone(SP).date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:  # carga histórica: PTAX e Selic por ano (SGS limita a janela de séries diárias)
        out = []
        for ano in range(hist[0].year, hist[1].year + 1):
            ini, fim = max(hist[0], date(ano, 1, 1)), min(hist[1], date(ano, 12, 31))
            out.append(Pedido(f"ptax_{ano}", _ptax_url(ini, fim), ("application/json",), contexto={"tipo": "ptax"}))
            if ano < 1999:  # SGS 432 começa em 1999
                continue
            out.append(Pedido(f"selic_meta_{ano}", "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados?formato="
                              f"json&dataInicial={ini:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}", ("application/json",),
                              contexto={"tipo": "selic"}))
        return out
    ini = hoje - timedelta(days=JANELA_DIAS)
    # Janela por datas (como na carga histórica): /dados/ultimos/N passou a devolver HTTP 304 sem
    # corpo a GET sem cabeçalho condicional (16/12/2026), e a execução inteira saía PARCIAL.
    ini_selic = hoje - timedelta(days=SELIC_JANELA_DIAS)
    selic = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados?formato="
             f"json&dataInicial={ini_selic:%d/%m/%Y}&dataFinal={hoje:%d/%m/%Y}")
    return [Pedido("ptax", _ptax_url(ini, hoje), ("application/json",), contexto={"tipo": "ptax"}),
            Pedido("selic_meta", selic, ("application/json",), contexto={"tipo": "selic"}),
            Pedido("focus", _focus_url(hoje - timedelta(days=FOCUS_JANELA_DIAS)), ("application/json",),
                   contexto={"tipo": "focus"})]


def _focus_url(desde: date) -> str:
    filtro = quote(f"(Indicador eq 'Câmbio' or Indicador eq 'Selic') and baseCalculo eq 0 and Data ge '{desde}'")
    return f"{FOCUS}?$filter={filtro}&$orderby=Data%20desc&$top=200&$format=json"


def _focus(dados, agora) -> list[dict]:
    regs = []
    for x in (dados or {}).get("value", []):
        ind, data = x.get("Indicador"), date.fromisoformat(str(x.get("Data")))
        try:
            frente = int(x.get("DataReferencia")) - data.year
        except (TypeError, ValueError):
            continue  # referência não anual (ex.: trimestre): fora do boletim
        serie = FOCUS_SERIES.get((ind, frente))
        if serie is None:
            continue
        v = decimal(x.get("Mediana"))
        lo, hi = FOCUS_FAIXA[ind]
        if v is None or not lo <= v <= hi:
            raise ErroFonte(f"Focus {ind} fora de faixa: {x.get('Mediana')}")
        regs.append(obs(fonte="bcb", serie=serie, entidade="mercado", referencia=data, valor=v,
                        unidade="BRL/USD" if ind == "Câmbio" else "% a.a.", natureza="PROJETADO",
                        extra={"ano_referencia": int(x["DataReferencia"]), "media": str(decimal(x.get("Media"))),
                               "desvio_padrao": str(decimal(x.get("DesvioPadrao"))),
                               "respondentes": x.get("numeroRespondentes"), "estatistica": "mediana",
                               "data_coleta": agora.isoformat()}))
    return regs


def _ptax(dados, agora) -> list[dict]:
    regs = []
    for x in (dados or {}).get("value", []):
        quando = datetime.fromisoformat(str(x["dataHoraCotacao"])[:19])
        venda = decimal(x.get("cotacaoVenda"))
        if venda is None or not Decimal("0.5") <= venda <= Decimal("50"):
            raise ErroFonte(f"PTAX fora de faixa: {x.get('cotacaoVenda')}")
        regs.append(obs(fonte="bcb", serie="bcb.ptax_venda", entidade="USD", referencia=quando.date(),
                        valor=venda, unidade="BRL/USD", publicacao=quando.date(),
                        extra={"cotacao_compra": str(decimal(x.get("cotacaoCompra"))),
                               "data_hora_cotacao": str(x["dataHoraCotacao"]),
                               "boletim": "fechamento PTAX", "data_coleta": agora.isoformat()}))
    return regs


def _selic(dados, agora) -> list[dict]:
    hoje = agora.astimezone(SP).date()
    regs = []
    for x in dados:
        d = datetime.strptime(x["data"], "%d/%m/%Y").date()
        if d > hoje:
            continue  # meta vigente informada para dias futuros: não é observação ainda
        v = decimal(x.get("valor"))
        if v is None or not Decimal(0) <= v <= Decimal(100):
            raise ErroFonte(f"Selic meta fora de faixa: {x.get('valor')}")
        regs.append(obs(fonte="bcb", serie="bcb.selic_meta", entidade="copom", referencia=d, valor=v,
                        unidade="% a.a.", natureza="INFORMADO",
                        extra={"codigo_sgs": 432, "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dados = json.loads(raw)
    if pedido.contexto["tipo"] == "focus":
        if not isinstance(dados, dict):
            raise ErroFonte("Focus: JSON inesperado")
        return _focus(dados, agora)
    if pedido.contexto["tipo"] == "ptax":
        if not isinstance(dados, dict):
            raise ErroFonte("PTAX: JSON inesperado")
        return _ptax(dados, agora)
    if not isinstance(dados, list):
        raise ErroFonte("SGS 432: JSON inesperado")
    return _selic(dados, agora)
