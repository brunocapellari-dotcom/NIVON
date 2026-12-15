"""CFTC Commitments of Traders (desagregado, só futuros): posição dos fundos (managed money).

Dado oficial do governo dos EUA (domínio público), API Socrata pública sem chave (dataset 72hh-3qpy).
A posição é a da terça-feira (`report_date_as_yyyy_mm_dd`), publicada pela CFTC na sexta seguinte
às 15h30 de Washington: o boletim de segunda mostra a posição da terça anterior.

Séries, em contratos, entidade = mercado:
  cftc.fundos_comprado   managed money long
  cftc.fundos_vendido    managed money short
  cftc.fundos_liquido    comprado − vendido (calculado aqui: INFERIDO)
Spread (comprado e vendido ao mesmo tempo) fica no extra; não entra no líquido.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from urllib.parse import quote

from nivon.nucleo.periodo import INICIO_HISTORICO
from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "cftc"
DATASET = "CFTC_COT_DESAGREGADO_BOLETIM"
HOSTS = frozenset({"publicreporting.cftc.gov"})
SERIES = frozenset({"cftc.fundos_comprado", "cftc.fundos_vendido", "cftc.fundos_liquido"})
API = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
# código CFTC do contrato -> (entidade, nome exibido)
MERCADOS = {
    "005602": ("soja", "Soja CBOT"),
    "026603": ("farelo_soja", "Farelo de soja CBOT"),
    "007601": ("oleo_soja", "Óleo de soja CBOT"),
    "002602": ("milho", "Milho CBOT"),
    "001602": ("trigo", "Trigo SRW CBOT"),
    "033661": ("algodao", "Algodão ICE"),
    "080732": ("acucar", "Açúcar nº 11 ICE"),
    "083731": ("cafe", "Café arábica ICE"),
}
JANELA_DIAS = 35  # ~5 relatórios: cobre revisões e semana com feriado
HISTORICO_MIN = INICIO_HISTORICO  # piso do NIVON
CAMPOS = ("cftc_contract_market_code", "report_date_as_yyyy_mm_dd", "futonly_or_combined", "open_interest_all",
          "m_money_positions_long_all", "m_money_positions_short_all", "m_money_positions_spread",
          "change_in_m_money_long_all", "change_in_m_money_short_all", "contract_units")
MAX_LINHAS = 5000


def _url(desde: date, ate: date | None) -> str:
    codigos = ",".join(f"'{c}'" for c in MERCADOS)
    filtro = f"cftc_contract_market_code in({codigos}) and report_date_as_yyyy_mm_dd >= '{desde.isoformat()}'"
    if ate:
        filtro += f" and report_date_as_yyyy_mm_dd <= '{ate.isoformat()}'"
    return (f"{API}?$select={','.join(CAMPOS)}&$where={quote(filtro)}"
            f"&$order=report_date_as_yyyy_mm_dd%20DESC&$limit={MAX_LINHAS}")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        return [Pedido(f"cot_{a}", _url(max(hist[0], date(a, 1, 1)), min(hist[1], date(a, 12, 31))),
                       ("application/json",), contexto={"tipo": "cot"})
                for a in range(hist[0].year, hist[1].year + 1)]
    return [Pedido("cot", _url(hoje - timedelta(days=JANELA_DIAS), None), ("application/json",),
                   contexto={"tipo": "cot"})]


def _inteiro(linha: dict, campo: str, *, sinal: bool = False) -> int:
    txt = str(linha.get(campo, "")).strip()
    if not (txt.lstrip("-") if sinal else txt).isdigit():
        raise ErroFonte(f"CFTC: campo {campo} inválido: {txt!r}")
    return int(txt)


def ler_cot(linhas, agora: datetime) -> list[dict]:
    if not isinstance(linhas, list):
        raise ErroFonte("CFTC: resposta não é lista")
    if len(linhas) >= MAX_LINHAS:
        raise ErroFonte("CFTC: resposta truncada no limite de linhas")
    hoje = agora.date()
    vistos, regs = set(), []
    for ln in linhas:
        if not isinstance(ln, dict):
            raise ErroFonte("CFTC: linha não é objeto")
        cod = ln.get("cftc_contract_market_code")
        if cod not in MERCADOS:
            raise ErroFonte(f"CFTC: mercado não pedido {cod!r}")
        if ln.get("futonly_or_combined") != "FutOnly":
            raise ErroFonte(f"CFTC: relatório não é só futuros: {ln.get('futonly_or_combined')!r}")
        try:
            ref = date.fromisoformat(str(ln.get("report_date_as_yyyy_mm_dd", ""))[:10])
        except ValueError as exc:
            raise ErroFonte("CFTC: data de referência inválida") from exc
        if ref > hoje or ref.weekday() not in (0, 1, 2):  # terça; feriado nos EUA desloca para seg/qua
            raise ErroFonte(f"CFTC: data de posição inesperada {ref}")
        if (cod, ref) in vistos:
            raise ErroFonte(f"CFTC: linha duplicada {cod} {ref}")
        vistos.add((cod, ref))
        oi = _inteiro(ln, "open_interest_all")
        comprado = _inteiro(ln, "m_money_positions_long_all")
        vendido = _inteiro(ln, "m_money_positions_short_all")
        spread = _inteiro(ln, "m_money_positions_spread")
        if oi <= 0 or comprado + vendido > 2 * oi or spread > oi:
            raise ErroFonte(f"CFTC: posição incoerente com o open interest {cod} {ref}")
        entidade, nome = MERCADOS[cod]
        extra = {"nome": nome, "codigo_cftc": cod, "open_interest": oi, "spread": spread,
                 "unidade_contrato": str(ln.get("contract_units", ""))[:80],
                 "publicacao_prevista": (ref + timedelta(days=3)).isoformat(),
                 "origem": "CFTC COT desagregado, só futuros (Socrata 72hh-3qpy), managed money",
                 "data_coleta": agora.isoformat()}
        for campo in ("change_in_m_money_long_all", "change_in_m_money_short_all"):
            if ln.get(campo) not in (None, ""):
                extra[campo] = _inteiro(ln, campo, sinal=True)
        for serie, valor, natureza in (("cftc.fundos_comprado", comprado, "OBSERVADO"),
                                       ("cftc.fundos_vendido", vendido, "OBSERVADO"),
                                       ("cftc.fundos_liquido", comprado - vendido, "INFERIDO")):
            regs.append(obs(fonte=NOME, serie=serie, entidade=entidade, referencia=ref, valor=valor,
                            unidade="contratos", natureza=natureza, extra=extra))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        linhas = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErroFonte("CFTC: JSON inválido") from exc
    return ler_cot(linhas, agora)
