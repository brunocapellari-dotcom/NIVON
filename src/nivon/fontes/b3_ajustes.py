"""B3: ajuste do dia anterior dos futuros DI1, etanol hidratado (ETH), milho (CCM), café arábica (ICF) e soja (SJC).

Fonte: API pública de cotações do site da B3 (cotacao.b3.com.br, a mesma da página
de cotações). Usa `prvsDayAdjstmntPric` (ajuste do último pregão), que é o preço
oficial de referência. Depois do fechamento (carimbo `Msg.dtTm` a partir de HORA_AJUSTE, horário
de Brasília) o campo já traz o ajuste do próprio dia: a referência é o dia do carimbo. Antes disso,
é o último dia útil anterior. Feriado da B3 não é conhecido aqui, por isso a data fica marcada
como `data_referencia_inferida`. (Coletas das 20h15 confirmam: o ajuste do dia já está no campo;
às 14h15 ainda é o do pregão anterior.)
direito_uso = uso_interno_ia.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "b3"
DATASET = "B3_AJUSTES_FUTUROS"
HOSTS = frozenset({"cotacao.b3.com.br"})
SERIES = frozenset({"b3.etanol", "b3.di_futuro", "b3.milho_b3", "b3.cafe_b3", "b3.soja_b3"})
URL = "https://cotacao.b3.com.br/mds/api/v1/DerivativeQuotation/{a}"
ATIVOS = {
    "DI1": ("di", "% a.a."),
    "ETH": ("etanol", "R$/m³"),
    "CCM": ("milho_b3", "R$/sc"),
    "ICF": ("cafe_b3", "US$/sc"),  # café arábica 4/5, saca de 60 kg
    "SJC": ("soja_b3", "US$/sc"),  # soja cross listed CME, saca de 60 kg
}


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(a, URL.format(a=a), ("application/json",), contexto={"ativo": a}) for a in ATIVOS]


HORA_AJUSTE = 18


def referencia(carimbo: datetime) -> date:
    """Pregão do ajuste em `prvsDayAdjstmntPric` para o carimbo da B3 (horário de Brasília)."""
    if carimbo.hour >= HORA_AJUSTE and carimbo.weekday() < 5:
        return carimbo.date()
    return dia_util_anterior(carimbo.date())


def dia_util_anterior(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    d = json.loads(raw)
    if (d.get("BizSts") or {}).get("cd") != "OK":
        raise ErroFonte("B3 respondeu sem status OK")
    carimbo = datetime.strptime(d["Msg"]["dtTm"], "%Y-%m-%d %H:%M:%S")
    ref = referencia(carimbo)
    ativo = pedido.contexto["ativo"]
    nome, unidade = ATIVOS[ativo]
    regs = []
    for s in d.get("Scty") or []:
        if (s.get("mkt") or {}).get("cd") != "FUT":
            continue
        q, resumo = s.get("SctyQtn") or {}, (s.get("asset") or {}).get("AsstSummry") or {}
        ajuste = decimal(q.get("prvsDayAdjstmntPric"))
        if ajuste is None:
            continue
        regs.append(obs(fonte="b3", serie=f"b3.{nome}_curva", entidade=s["symb"], referencia=ref,
                        valor=ajuste, unidade=unidade,
                        extra={"vencimento": resumo.get("mtrtyCode"), "contratos_abertos": resumo.get("opnCtrcts"),
                               "data_referencia_inferida": True, "carimbo_b3": d["Msg"]["dtTm"],
                               "preco": "ajuste do pregão anterior", "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"B3 {ativo}: nenhum futuro com ajuste")
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Séries do boletim: DI = contrato com mais posições em aberto; demais = vencimento mais próximo."""
    extras = []
    grupos: dict[tuple[str, str], list[dict]] = {}
    for r in registros:
        grupos.setdefault((r["campos"]["serie"], r["referencia"]), []).append(r)
    for (serie, ref), rs in grupos.items():
        if serie == "b3.di_curva":
            esc, alvo, regra = max(rs, key=lambda x: x["campos"]["contratos_abertos"] or 0), "b3.di_futuro", \
                "contrato DI1 com mais posições em aberto"
        else:
            vivos = [x for x in rs if (x["campos"]["vencimento"] or "") >= ref]
            if not vivos:
                continue
            esc = min(vivos, key=lambda x: x["campos"]["vencimento"])
            alvo = serie.removesuffix("_curva")
            regra = "vencimento mais próximo ainda não vencido"
        extras.append({**esc, "identidade": f"{alvo}|{ref}",
                       "campos": {**esc["campos"], "serie": alvo, "contrato": esc["campos"]["entidade"],
                                  "regra_contrato": regra}})
    return registros + extras
