"""Secex/ComexStat (API pública do MDIC): exportação mensal por produto do agro.

Valores mensais (kg e US$ FOB) são OBSERVADO. A média diária embarcada (t/dia útil)
é derivada com dias úteis = segunda a sexta do mês (feriados não descontados) e fica
INFERIDO. O ritmo semanal da Secex não está na API; fica para outra fonte.
"""
from __future__ import annotations

import calendar
import json
from datetime import date, datetime
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "secex"
DATASET = "SECEX_COMEXSTAT_EXPORTACAO"
HOSTS = frozenset({"api-comexstat.mdic.gov.br"})
SERIES = frozenset({"secex.media_diaria_embarque", "secex.exportacao_t", "secex.exportacao_usd",
                    "secex.importacao_fert_t", "secex.importacao_fert_cif_usd_t"})
BASE = "https://api-comexstat.mdic.gov.br"
PRODUTOS = {
    "12019000": "soja", "10059010": "milho", "23040010": "farelo_soja", "23040090": "farelo_soja",
    "52010020": "algodao", "17011400": "acucar", "09011110": "cafe", "15071000": "oleo_soja",
}
# Importação de fertilizantes (insumo da safra de MT): volume e preço médio CIF (US$/t = CIF / t).
FERTILIZANTES = {"31021010": "ureia", "31042090": "kcl", "31054000": "map", "31052000": "npk",
                 "31023000": "nitrato_amonio"}
MESES_HISTORICO = 13
PAUSA_S = 3  # API pública do Comex Stat limita a taxa de pedidos
HISTORICO_MIN = date(1997, 1, 1)  # início da série mensal do Comex Stat


def _mes_anterior(d: date, n: int) -> str:
    m = d.year * 12 + d.month - 1 - n
    return f"{m // 12:04d}-{m % 12 + 1:02d}"


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    """Um POST por ano civil: a API devolve só o primeiro ano quando o período cruza o ano.

    Diário: desde janeiro do ano anterior (acumulado do ano x ano anterior) ou 13 meses, o que vier
    antes. Carga histórica (uma vez, para comparação com a média dos anos e treino da IA):
    NIVON_HISTORICO_DESDE / NIVON_HISTORICO_ATE (base.periodo_historico)."""
    hoje = agora.date()
    inicio, fim = min(_mes_anterior(hoje, MESES_HISTORICO), f"{hoje.year - 1}-01"), _mes_anterior(hoje, 0)
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        inicio, fim = f"{hist[0]:%Y-%m}", f"{hist[1]:%Y-%m}"
    out = [Pedido("atualizacao", f"{BASE}/general/dates/updated", ("application/json",),
                  contexto={"tipo": "atualizacao"})]
    for ano in range(int(inicio[:4]), int(fim[:4]) + 1):
        de = inicio if ano == int(inicio[:4]) else f"{ano}-01"
        ate = fim if ano == int(fim[:4]) else f"{ano}-12"
        corpo = {"flow": "export", "monthDetail": True, "period": {"from": de, "to": ate},
                 "filters": [{"filter": "ncm", "values": sorted(PRODUTOS)}],
                 "details": ["ncm"], "metrics": ["metricFOB", "metricKG"]}
        out.append(Pedido(f"exportacao_{ano}", f"{BASE}/general?language=pt", ("application/json",),
                          metodo="POST", corpo=json.dumps(corpo).encode(),
                          cabecalhos={"Content-Type": "application/json"}, contexto={"tipo": "exportacao"}))
        corpo = {"flow": "import", "monthDetail": True, "period": {"from": de, "to": ate},
                 "filters": [{"filter": "ncm", "values": sorted(FERTILIZANTES)}],
                 "details": ["ncm"], "metrics": ["metricFOB", "metricKG", "metricCIF"]}
        out.append(Pedido(f"importacao_fert_{ano}", f"{BASE}/general?language=pt", ("application/json",),
                          metodo="POST", corpo=json.dumps(corpo).encode(),
                          cabecalhos={"Content-Type": "application/json"}, contexto={"tipo": "importacao_fert"}))
    return out


def dias_uteis(ano: int, mes: int) -> int:
    return sum(1 for d in range(1, calendar.monthrange(ano, mes)[1] + 1) if date(ano, mes, d).weekday() < 5)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    d = json.loads(raw)
    if d.get("success") is not True:
        raise ErroFonte("ComexStat sem success=true")
    if pedido.contexto["tipo"] == "atualizacao":
        u = d["data"]
        return [obs(fonte="secex", serie="secex.atualizacao", entidade="comexstat",
                    referencia=f"{int(u['year']):04d}-{int(u['monthNumber']):02d}", valor=None, unidade=None,
                    publicacao=u["updated"], extra={"data_coleta": agora.isoformat()})]
    if pedido.contexto["tipo"] == "importacao_fert":
        return _importacao(d["data"]["list"], agora)
    soma: dict[tuple[str, int, int], list[Decimal]] = {}
    for item in d["data"]["list"]:
        produto = PRODUTOS.get(str(item["coNcm"]))
        if produto is None:
            raise ErroFonte(f"NCM fora da lista: {item['coNcm']}")
        ano, mes = int(item["year"]), int(item["monthNumber"])
        kg, fob = decimal(item.get("metricKG")), decimal(item.get("metricFOB"))
        acc = soma.setdefault((produto, ano, mes), [Decimal(0), Decimal(0), 0])
        if kg is not None:
            acc[0] += kg
        if fob is not None:
            acc[1] += fob
        acc[2] += 1
    regs = []
    for (produto, ano, mes), (kg, fob, _) in sorted(soma.items()):
        ref = f"{ano:04d}-{mes:02d}-01"
        t = kg / 1000
        extra = {"competencia": ref[:7], "data_coleta": agora.isoformat(), "ncms":
                 sorted(k for k, v in PRODUTOS.items() if v == produto)}
        regs.append(obs(fonte="secex", serie="secex.exportacao_t", entidade=produto, referencia=ref,
                        valor=t, unidade="t", extra=extra))
        regs.append(obs(fonte="secex", serie="secex.exportacao_usd", entidade=produto, referencia=ref,
                        valor=fob, unidade="US$ FOB", extra=extra))
        du = dias_uteis(ano, mes)
        regs.append(obs(fonte="secex", serie="secex.media_diaria_embarque", entidade=produto, referencia=ref,
                        valor=(t / du).quantize(Decimal("0.1")), unidade="t/dia útil", natureza="INFERIDO",
                        extra={**extra, "dias_uteis": du, "metodo": "t do mês / dias de seg a sex (sem feriados)"}))
    return regs


def _importacao(lista: list[dict], agora: datetime) -> list[dict]:
    regs = []
    for item in lista:
        produto = FERTILIZANTES.get(str(item["coNcm"]))
        if produto is None:
            raise ErroFonte(f"NCM de fertilizante fora da lista: {item['coNcm']}")
        ano, mes = int(item["year"]), int(item["monthNumber"])
        kg, cif = decimal(item.get("metricKG")), decimal(item.get("metricCIF"))
        ref = f"{ano:04d}-{mes:02d}-01"
        extra = {"competencia": ref[:7], "data_coleta": agora.isoformat(), "ncm": str(item["coNcm"]),
                 "fob_usd": str(decimal(item.get("metricFOB"))), "cif_usd": str(cif), "fluxo": "importacao"}
        t = kg / 1000 if kg is not None else None
        regs.append(obs(fonte="secex", serie="secex.importacao_fert_t", entidade=produto, referencia=ref,
                        valor=t, unidade="t", extra=extra))
        preco = (cif / t).quantize(Decimal("0.01")) if cif is not None and t else None
        if preco is not None and not Decimal(20) <= preco <= Decimal(5000):
            raise ErroFonte(f"Preço CIF implausível {preco} US$/t em {produto} {ref[:7]}")
        regs.append(obs(fonte="secex", serie="secex.importacao_fert_cif_usd_t", entidade=produto, referencia=ref,
                        valor=preco, unidade="US$/t CIF", natureza="INFERIDO",
                        extra={**extra, "metodo": "CIF do mês / toneladas do mês"}))
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Propaga a data de publicação do ComexStat para o mês que ela cobre."""
    pub = {r["referencia"][:7]: r["publicacao"] for r in registros if r["campos"]["serie"] == "secex.atualizacao"}
    out = []
    for r in registros:
        p = pub.get(r["referencia"][:7])
        if p and r["campos"]["serie"] != "secex.atualizacao":
            r = {**r, "publicacao": p, "campos": {**r["campos"], "data_publicacao": p}}
        out.append(r)
    return out
