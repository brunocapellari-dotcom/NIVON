"""Cotações internacionais pelo endpoint público de gráficos do Yahoo Finance (uso próprio).

- CBOT soja/milho/trigo e ICE café/algodão/açúcar: 1º e 2º contratos (fechamento diário).
  Pede os 3 próximos vencimentos listados; 1º = o mais próximo que negociou nas últimas
  sessões; 2º = o seguinte. Vencimento já expirado (404/sem negócios) não é falha.
- Brent (BZ=F, contrato contínuo) e USD/BRL às 17h de Brasília (BRL=X, barra horária
  das 16h às 17h). O dólar 17h NÃO é PTAX: a PTAX vem do BCB.
- Só sessões encerradas (data < hoje no fuso da bolsa) viram dado.
direito_uso = uso_interno_ia (config/fontes.yaml): oculto no modo externo.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "mercado"
DATASET = "MERCADO_YAHOO_FUTUROS"
HOSTS = frozenset({"query1.finance.yahoo.com", "query2.finance.yahoo.com"})
PAUSA_S = 2  # Yahoo devolve 429 com rajadas; 20 pedidos espaçados ~40 s
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range={r}&interval={i}"
MESES = "FGHJKMNQUVXZ"
SP = ZoneInfo("America/Sao_Paulo")

# fonte, produto, raiz Yahoo, sufixo da bolsa, meses listados, unidade
CONTRATOS = {
    "soja": ("cbot", "ZS", "CBT", "FHKNQUX", "US¢/bu"),
    "milho": ("cbot", "ZC", "CBT", "HKNUZ", "US¢/bu"),
    "trigo": ("cbot", "ZW", "CBT", "HKNUZ", "US¢/bu"),
    "cafe": ("ice", "KC", "NYB", "HKNUZ", "US¢/lb"),
    "algodao": ("ice", "CT", "NYB", "HKNVZ", "US¢/lb"),
    "acucar": ("ice", "SB", "NYB", "HKNV", "US¢/lb"),
}
# Séries do catálogo (config/fontes.yaml) gravadas por este adaptador; conferidas em tests/test_cobertura_boletim.py.
SERIES = frozenset({f"{f}.{p}_c{n}" for p, (f, *_r) in CONTRATOS.items() for n in (1, 2)}
                   | {"brent.brent_c1", "dolar_fechamento.usd_brl_17h"})


def proximos_vencimentos(hoje: date, listados: str, n: int = 3) -> list[tuple[str, int]]:
    """(letra, ano) dos n próximos meses listados a partir do mês corrente (inclusive)."""
    out, ano, mes = [], hoje.year, hoje.month
    while len(out) < n:
        letra = MESES[mes - 1]
        if letra in listados:
            out.append((letra, ano))
        mes += 1
        if mes == 13:
            mes, ano = 1, ano + 1
    return out


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.astimezone(SP).date()
    out = []
    for produto, (fonte, raiz, bolsa, listados, unidade) in CONTRATOS.items():
        for ordem, (letra, ano) in enumerate(proximos_vencimentos(hoje, listados)):
            simbolo = f"{raiz}{letra}{ano % 100:02d}.{bolsa}"
            out.append(Pedido(simbolo, URL.format(s=simbolo, r="1mo", i="1d"), ("application/json",),
                              contexto={"tipo": "contrato", "fonte": fonte, "produto": produto,
                                        "unidade": unidade, "vencimento": f"{ano}-{MESES.index(letra) + 1:02d}",
                                        "ordem": ordem, "opcional": True}))
    out.append(Pedido("BZ=F", URL.format(s="BZ%3DF", r="1mo", i="1d"), ("application/json",),
                      contexto={"tipo": "continuo", "serie": "brent.brent_c1", "fonte": "brent",
                                "unidade": "US$/bbl"}))
    out.append(Pedido("BRL=X", URL.format(s="BRL%3DX", r="5d", i="60m"), ("application/json",),
                      contexto={"tipo": "dolar17h"}))
    return out


def _resultado(raw: bytes) -> dict:
    d = json.loads(raw)
    ch = d.get("chart") or {}
    if ch.get("error"):
        raise ErroFonte(f"Yahoo erro: {str(ch['error'])[:120]}")
    res = ch.get("result") or []
    if len(res) != 1:
        raise ErroFonte("Yahoo sem resultado único")
    return res[0]


def _barras(r: dict):
    ts = r.get("timestamp") or []
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    fech, vol = q.get("close") or [], q.get("volume") or []
    if len(fech) != len(ts):
        raise ErroFonte("Yahoo: séries de tempo e preço com tamanhos diferentes")
    for i, t in enumerate(ts):
        v = vol[i] if i < len(vol) else None
        # Yahoo serializa float32 (270.3500061...): 4 casas cobrem o tick de todos os contratos
        p = fech[i]
        yield datetime.fromtimestamp(t, timezone.utc), (None if p is None else decimal(round(float(p), 4))), v


def _diarias(r: dict, agora: datetime) -> list[tuple[date, object, object]]:
    fuso = ZoneInfo(r.get("meta", {}).get("exchangeTimezoneName") or "America/Chicago")
    hoje = agora.astimezone(fuso).date()
    out = {}
    for quando, preco, vol in _barras(r):
        dia = quando.astimezone(fuso).date()
        if dia < hoje and preco is not None:
            out[dia] = (preco, vol)
    return [(d, p, v) for d, (p, v) in sorted(out.items())]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    ctx, r = pedido.contexto, _resultado(raw)
    pub = agora.isoformat()
    if ctx["tipo"] == "dolar17h":
        regs = []
        for quando, preco, _ in _barras(r):
            local = quando.astimezone(SP)
            # barra 16h-17h encerrada: o fechamento dela é a cotação das 17h
            if local.hour == 16 and local.minute == 0 and preco is not None \
                    and quando + timedelta(hours=1) <= agora:
                regs.append(obs(fonte="dolar_fechamento", serie="dolar_fechamento.usd_brl_17h", entidade="BRL=X",
                                referencia=local.date(), valor=preco, unidade="BRL/USD",
                                extra={"horario": "17:00 America/Sao_Paulo (fechamento da barra 16h-17h)",
                                       "fonte_cotacao": "Yahoo Finance BRL=X, mercado à vista; não é PTAX",
                                       "data_coleta": pub}))
        return regs
    if ctx["tipo"] == "continuo":
        return [obs(fonte=ctx["fonte"], serie=ctx["serie"], entidade=pedido.chave, referencia=d, valor=p,
                    unidade=ctx["unidade"], extra={"volume": v, "data_coleta": pub,
                                                   "fonte_cotacao": "Yahoo Finance, contrato contínuo"})
                for d, p, v in _diarias(r, agora)]
    # Contrato com vencimento: registros intermediários; `consolidar` escolhe 1º e 2º.
    return [obs(fonte=ctx["fonte"], serie=f"{ctx['fonte']}.{ctx['produto']}_contrato", entidade=pedido.chave,
                referencia=d, valor=p, unidade=ctx["unidade"],
                extra={"vencimento": ctx["vencimento"], "volume": v, "data_coleta": pub,
                       "fonte_cotacao": "Yahoo Finance, contrato com vencimento"})
            for d, p, v in _diarias(r, agora)]


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Mantém a curva por contrato e acrescenta as séries do boletim *_c1 e *_c2."""
    por_produto: dict[str, dict[str, list[dict]]] = {}
    for r in registros:
        s = r["campos"]["serie"]
        if s.endswith("_contrato"):
            por_produto.setdefault(s, {}).setdefault(r["campos"]["entidade"], []).append(r)
    extras = []
    for serie, contratos in por_produto.items():
        # vivo = negociou na sessão mais recente do produto (vencido para de ter barras)
        ultima = max(x["referencia"] for rs in contratos.values() for x in rs)
        vivos = sorted((c for c, rs in contratos.items() if any(x["referencia"] == ultima for x in rs)),
                       key=lambda c: contratos[c][0]["campos"]["vencimento"])
        base = serie[: -len("_contrato")]
        for ordem, contrato in enumerate(vivos[:2], start=1):
            for x in contratos[contrato]:
                extras.append({**x, "identidade": f"{base}_c{ordem}|{x['referencia']}",
                               "campos": {**x["campos"], "serie": f"{base}_c{ordem}",
                                          "contrato": contrato, "regra_contrato":
                                          "1º = vencimento mais próximo com negócio na última sessão"}})
    return registros + extras
