"""DERAL/SEAB-PR: situação semanal das lavouras do Paraná (planilha oficial PC.xls).

Aba "Atual": por cultura da safra corrente, % de área plantada e colhida, condição
(ruim/média/boa) e fase. Levantamento de campo do DERAL -> OBSERVADO.
Referência = data no rodapé ("Referente a"), semana no campo `semana`.
O leitor .xls (xlrd) só é usado aqui; a interpretação da grade é pura e testável.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, obs
from nivon.fontes.html_tabelas import chave

NOME = "deral"
DATASET = "DERAL_SITUACAO_LAVOURAS_PR"
HOSTS = frozenset({"www.agricultura.pr.gov.br"})
SERIES = frozenset({f"deral.{s}" for s in ("plantada", "colhida", "cond_boa", "cond_media", "cond_ruim")})
URL = "https://www.agricultura.pr.gov.br/system/files/publico/Safras/PC.xls"
_CULTURA = re.compile(r"^(soja|milho|feijao|trigo)(?:_(\d)a?_safra)?$")
COLUNAS = {"plantada": "plantada", "colhida": "colhida", "ruim": "cond_ruim", "media": "cond_media",
           "boa": "cond_boa", "germinacao": "fase_germinacao", "des_vegetativo": "fase_des_vegetativo",
           "floracao": "fase_floracao", "frutificacao": "fase_frutificacao", "maturacao": "fase_maturacao"}


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("pc_atual", URL, ("application/vnd.ms-excel", "application/octet-stream"))]


def _data_excel(v) -> date | None:
    if isinstance(v, (int, float)) and 40000 < v < 80000:
        return date(1899, 12, 30) + timedelta(days=int(v))
    return None


def _pct(v) -> Decimal | None:
    if isinstance(v, (int, float)):
        d = Decimal(str(v))
    else:
        t = str(v).strip().replace(",", ".")
        if t in ("", "-"):
            return None
        d = Decimal(t)
    if not Decimal(0) <= d <= Decimal(100):
        raise ErroFonte(f"DERAL: percentual fora de 0..100: {v!r}")
    return d


def ler_grade(linhas: list[list], agora: datetime) -> list[dict]:
    cab = next((i for i, l in enumerate(linhas) if "plantada" in {chave(str(c)) for c in l}), None)
    if cab is None:
        raise ErroFonte("DERAL: cabeçalho 'Plantada' não encontrado")
    colunas = {j: COLUNAS[chave(str(c))] for j, c in enumerate(linhas[cab]) if chave(str(c)) in COLUNAS}
    ref, semana, safra = None, None, None
    for l in linhas[cab + 1:]:
        for j, c in enumerate(l):
            if "referente" in chave(str(c)) and ref is None:
                ref = next((d for d in (_data_excel(x) for x in l[j + 1:]) if d), None)
            m = re.search(r"semana\s*(\d+)", str(c), re.I)
            if m:
                semana = int(m.group(1))
    if ref is None:
        raise ErroFonte("DERAL: data de referência ausente")
    regs = []
    for l in linhas[cab + 1:]:
        nome = chave(str(l[0])) if l else ""
        m = re.match(r"safra_(\d{4})_(\d{2})", nome)
        if m:
            safra = f"{m.group(1)}/{m.group(2)}"
            continue
        mc = _CULTURA.match(nome)
        if mc is None:
            continue
        cultura = mc.group(1) + (f"_{mc.group(2)}" if mc.group(2) else "")
        for j, serie in colunas.items():
            valor = _pct(l[j]) if j < len(l) else None
            regs.append(obs(fonte="deral", serie=f"deral.{serie}", entidade=f"pr|{cultura}", referencia=ref,
                            valor=valor, unidade="%",
                            extra={"safra": safra, "semana": semana, "cultura_original": str(l[0])[:60],
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("DERAL: nenhuma cultura do boletim na planilha")
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    import xlrd  # extra "excel" da imagem do coletor

    try:
        aba = xlrd.open_workbook(file_contents=raw, on_demand=True).sheet_by_name("Atual")
    except (xlrd.XLRDError, ValueError) as exc:
        raise ErroFonte(f"DERAL: planilha inválida: {exc}") from exc
    linhas = [aba.row_values(r) for r in range(min(aba.nrows, 200))]
    return ler_grade(linhas, agora)
