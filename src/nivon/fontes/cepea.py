"""CEPEA/ESALQ: soja Paranaguá, milho (Indicador ESALQ/B3, Campinas), açúcar cristal (SP)
e prêmio implícito de exportação em Paranaguá.

Licença CC BY-NC 4.0 -> direito_uso = uso_interno_ia (nunca no modo externo).
Lê as tabelas públicas das páginas de indicador (sem login, sem contornar bloqueio).
Tabela identificada pelo título do indicador; mudança de layout = ErroFonte, nunca chute.

Prêmio Paranaguá (INFERIDO): indicador CEPEA Paranaguá em US$/sc 60 kg convertido para
US¢/bu (1 bu de soja = 27,2155 kg) menos o fechamento CBOT do contrato contínuo (ZS=F) no
mesmo dia. É um prêmio implícito do mercado físico no porto, não cotação de prêmio FOB.
"""
from __future__ import annotations

import json
import unicodedata
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs
from nivon.fontes.html_tabelas import tabelas

NOME = "cepea"
DATASET = "CEPEA_INDICADORES_BOLETIM"
HOSTS = frozenset({"www.cepea.org.br", "query1.finance.yahoo.com"})
SERIES = frozenset({"cepea.soja_paranagua", "cepea.milho_campinas", "cepea.acucar_cristal", "cepea.premio_paranagua"})
SP = ZoneInfo("America/Sao_Paulo")
HTML = ("text/html",)
BASE = "https://www.cepea.org.br/br/indicador/{}.aspx"
KG_BUSHEL_SOJA = Decimal("27.2155")
# pagina -> [(titulo do indicador na página, serie, entidade, unidade, faixa R$)]
INDICADORES = {
    "soja": [("INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUA", "cepea.soja_paranagua", "paranagua",
              "R$/sc 60 kg", (Decimal(30), Decimal(600)))],
    "milho": [("INDICADOR DO MILHO ESALQ/BM&FBOVESPA", "cepea.milho_campinas", "campinas",
               "R$/sc 60 kg", (Decimal(10), Decimal(300)))],
    "acucar": [("INDICADOR DO ACUCAR CRISTAL BRANCO CEPEA/ESALQ - SAO PAULO", "cepea.acucar_cristal", "sao_paulo",
                "R$/sc 50 kg", (Decimal(30), Decimal(600)))],
}


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).upper()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    out = [Pedido(p, BASE.format(p), HTML, contexto={"tipo": "cepea", "pagina": p}) for p in INDICADORES]
    out.append(Pedido("ZS=F", "https://query1.finance.yahoo.com/v8/finance/chart/ZS%3DF?range=1mo&interval=1d",
                      ("application/json",), contexto={"tipo": "cbot"}))
    return out


def _tabela(html: str, titulo: str):
    """Primeira tabela cujo contexto termina no título do indicador (o título precede a tabela)."""
    for t in tabelas(html):
        ctx = _sem_acento(t.contexto)
        if ctx.rstrip().endswith(titulo):
            return t
    raise ErroFonte(f"CEPEA: tabela '{titulo}' não encontrada (layout mudou?)")


def ler_pagina(pagina: str, html: str, agora: datetime) -> list[dict]:
    hoje = agora.astimezone(SP).date()
    regs = []
    for titulo, serie, entidade, unidade, (lo, hi) in INDICADORES[pagina]:
        t = _tabela(html, titulo)
        cab = [_sem_acento(c) for c in t.linhas[0]]
        if len(cab) < 5 or "VALOR R$" not in cab[1] or "VALOR US$" not in cab[4]:
            raise ErroFonte(f"CEPEA {pagina}: cabeçalho inesperado {t.linhas[0]}")
        for linha in t.linhas[1:]:
            try:
                d = datetime.strptime(linha[0].strip(), "%d/%m/%Y").date()
            except ValueError:
                continue
            if d > hoje:
                raise ErroFonte(f"CEPEA {pagina}: data futura {d}")
            brl, usd = decimal(linha[1], decimal_br=True), decimal(linha[4], decimal_br=True)
            if brl is not None and not lo <= brl <= hi:
                raise ErroFonte(f"CEPEA {pagina}: valor fora de faixa {brl}")
            regs.append(obs(fonte="cepea", serie=serie, entidade=entidade, referencia=d, valor=brl,
                            unidade=unidade,
                            extra={"valor_usd": None if usd is None else str(usd), "indicador": titulo,
                                   "licenca": "CC BY-NC 4.0", "url": BASE.format(pagina),
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"CEPEA {pagina}: nenhuma linha com data")
    return regs


def _cbot(raw: bytes, agora: datetime) -> list[dict]:
    d = json.loads(raw)
    r = ((d.get("chart") or {}).get("result") or [None])[0]
    if not r:
        raise ErroFonte("Yahoo ZS=F sem resultado")
    fuso = ZoneInfo((r.get("meta") or {}).get("exchangeTimezoneName") or "America/Chicago")
    hoje = agora.astimezone(fuso).date()
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    out = []
    for t, p in zip(r.get("timestamp") or [], q.get("close") or []):
        dia = datetime.fromtimestamp(t, fuso).date()
        if dia < hoje and p is not None:
            # registro auxiliar (não é série do catálogo): só alimenta o prêmio no consolidar
            out.append({"_cbot": True, "dia": dia.isoformat(), "preco": decimal(p)})
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] == "cbot":
        return _cbot(raw, agora)
    return ler_pagina(pedido.contexto["pagina"], raw.decode("utf-8", errors="replace"), agora)


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    cbot = {r["dia"]: r["preco"] for r in registros if r.get("_cbot")}
    out = [r for r in registros if not r.get("_cbot")]
    for r in list(out):
        c = r["campos"]
        if c["serie"] != "cepea.soja_paranagua" or c.get("valor_usd") is None:
            continue
        futuro = cbot.get(r["referencia"])
        if futuro is None:
            continue  # sem fechamento CBOT no mesmo dia (feriado nos EUA): prêmio ausente
        usd_bu = Decimal(c["valor_usd"]) * KG_BUSHEL_SOJA / Decimal(60)
        premio = (usd_bu * 100 - futuro).quantize(Decimal("0.1"))
        out.append(obs(fonte="cepea", serie="cepea.premio_paranagua", entidade="paranagua",
                       referencia=r["referencia"], valor=premio, unidade="US¢/bu", natureza="INFERIDO",
                       extra={"metodo": "CEPEA Paranaguá US$/sc60 -> US¢/bu (27,2155 kg/bu) - CBOT ZS=F",
                              "cepea_usd_sc": c["valor_usd"], "cbot_cents_bu": str(futuro),
                              "nota": "prêmio implícito do físico no porto, não cotação de prêmio FOB",
                              "data_coleta": agora.isoformat()}))
    return out
