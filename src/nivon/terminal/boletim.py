"""Montador do Boletim Diário (lógica pura, sem rede nem nuvem).

Regras (config/fontes.yaml e decisões de 03/12/2026):
- grade por dia útil + edição especial mensal;
- modo "externo" oculta séries com direito_uso = uso_interno_ia;
- fonte que não coletou OK hoje -> último dado válido com "Atualizado em DD/MM";
- ausência é None (nunca 0); variação sem base comparável é None;
- variação > 0 verde, < 0 vermelho.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from nivon.nucleo import config

_DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")


def dia_util(d: date, feriados=frozenset()) -> bool:
    return d.weekday() < 5 and d not in feriados


def proximo_dia_util(d: date, feriados=frozenset()) -> date:
    while not dia_util(d, feriados):
        d += timedelta(days=1)
    return d


def data_especial_mensal(ano: int, mes: int, *, data_conab: date | None = None,
                         feriados=frozenset(), dados=None) -> date:
    """Dia 15 (ou próximo dia útil); se o levantamento Conab sair depois, 1º dia útil seguinte."""
    dia = (dados or config.carregar())["boletim"]["especial_mensal"]["dia"]
    base = proximo_dia_util(date(ano, mes, dia), feriados)
    if data_conab and data_conab >= base:
        base = proximo_dia_util(data_conab + timedelta(days=1), feriados)
    return base


def modulos_do_dia(d: date, *, feriados=frozenset(), data_conab: date | None = None, dados=None) -> list[str]:
    dados = dados or config.carregar()
    if not dia_util(d, feriados):
        return []
    sigla = _DIAS[d.weekday()]
    mods = [n for n, m in dados["boletim"]["modulos"].items() if sigla in m["dias"]]
    if d == data_especial_mensal(d.year, d.month, data_conab=data_conab, feriados=feriados, dados=dados):
        mods.append("especial_mensal")
    return mods


def _num(v):
    if v is None:
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))


def cor(variacao) -> str | None:
    if variacao is None:
        return None
    return "verde" if variacao > 0 else "vermelho" if variacao < 0 else "neutro"


def _variacao(atual, anterior):
    a, b = _num(atual), _num(anterior)
    if a is None or b is None or b == 0:
        return None
    return ((a - b) / b * 100).quantize(Decimal("0.01"))


def _ultimas(observacoes, serie, ate: date):
    validas = [o for o in observacoes if o["serie"] == serie and o["data_referencia"] <= ate
               and o.get("situacao", "VALIDO") == "VALIDO" and o.get("valor") is not None]
    return sorted(validas, key=lambda o: o["data_referencia"], reverse=True)[:2]


def montar(d: date, observacoes: list[dict], *, fontes_ok_hoje: set[str], modo: str | None = None,
           feriados=frozenset(), data_conab: date | None = None, dados=None) -> list[dict]:
    """Itens exibíveis da edição `d`. observacoes: {serie, data_referencia, valor, situacao?}."""
    dados = dados or config.carregar()
    modo = modo or config.modo_distribuicao(dados)
    todas = config.series(dados)
    etiqueta = dados["boletim"]["etiqueta_contingencia"]
    itens = []
    for modulo in modulos_do_dia(d, feriados=feriados, data_conab=data_conab, dados=dados):
        bloco = (dados["boletim"]["especial_mensal"] if modulo == "especial_mensal"
                 else dados["boletim"]["modulos"][modulo])
        for serie in config.expandir(bloco["itens"], dados):
            meta = todas[serie]
            if not config.exibivel(serie, modo, dados):
                continue
            ult = _ultimas(observacoes, serie, d)
            atual = ult[0] if ult else None
            contingencia = atual is not None and meta["fonte"] not in fontes_ok_hoje
            exibida, meta_exibida, reserva = serie, meta, False
            fb = meta.get("fallback")
            if fb and (atual is None or contingencia) and config.exibivel(fb, modo, dados):
                # Reserva identificada: só quando a primária falta hoje e a reserva é mais recente.
                ult_fb = _ultimas(observacoes, fb, d)
                if ult_fb and (atual is None or ult_fb[0]["data_referencia"] > atual["data_referencia"]):
                    ult, atual, exibida, meta_exibida, reserva = ult_fb, ult_fb[0], fb, todas[fb], True
                    contingencia = True
            variacao = _variacao(atual["valor"], ult[1]["valor"]) if len(ult) == 2 else None
            ref = atual["data_referencia"] if atual else None
            rotulo_etq = (f"Reserva: {meta_exibida['rotulo']} de {ref.day:02d}/{ref.month:02d}" if reserva
                          else etiqueta.format(dd=f"{ref.day:02d}", mm=f"{ref.month:02d}") if contingencia
                          else None)
            itens.append({
                "data_edicao": d, "modulo": modulo, "item": serie, "rotulo": meta["rotulo"],
                "valor": _num(atual["valor"]) if atual else None, "unidade": meta["unidade"],
                "variacao_pct": variacao, "cor": cor(variacao),
                "data_referencia": ref,
                "contingencia": contingencia,
                "etiqueta": rotulo_etq,
                "serie_exibida": exibida, "reserva": reserva,
                "fonte": meta_exibida["fonte"], "direito_uso": meta_exibida["direito_uso"],
            })
    return itens


def texto(itens: list[dict]) -> str:
    """Renderização simples em texto (canal de entrega definido depois)."""
    linhas, modulo = [], None
    for i in itens:
        if i["modulo"] != modulo:
            modulo = i["modulo"]
            linhas.append(f"\n== {modulo.replace('_', ' ').upper()} ==")
        valor = "sem dado" if i["valor"] is None else f"{i['valor']} {i['unidade'] or ''}".strip()
        var = "" if i["variacao_pct"] is None else f" ({'+' if i['variacao_pct'] > 0 else ''}{i['variacao_pct']}% {i['cor']})"
        tag = f" [{i['etiqueta']}]" if i["etiqueta"] else ""
        linhas.append(f"- {i['rotulo']}: {valor}{var}{tag}")
    return "\n".join(linhas).strip() + "\n"
