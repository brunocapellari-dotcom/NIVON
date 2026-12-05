"""ANP, levantamento semanal de preços (dados abertos, últimas 4 semanas): diesel S-10 e S-500.

Média simples do preço de revenda por UF e semana (domingo a sábado, como a ANP),
para MT, PA, RO, MS, GO, MG, SP e PR. Agregado calculado aqui -> INFERIDO, com nº de postos.
No arquivo, "DIESEL" sem sufixo é o S-500.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "anp"
DATASET = "ANP_LPC_DIESEL_UF"
HOSTS = frozenset({"www.gov.br"})
SERIES = frozenset({"anp.diesel_s10", "anp.diesel_s500"})
URL = ("https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/qus/"
       "ultimas-4-semanas-diesel-gnv.csv")
UFS = ("MT", "PA", "RO", "MS", "GO", "MG", "SP", "PR")
PRODUTOS = {"DIESEL S10": "anp.diesel_s10", "DIESEL": "anp.diesel_s500"}
COLUNAS = ("Estado - Sigla", "Produto", "Data da Coleta", "Valor de Venda", "Unidade de Medida")
MIN_POSTOS = 5


INDICE = ("https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
          "serie-historica-de-precos-de-combustiveis")
# CSV mensal por revenda (mesmas colunas da coleta semanal); antes de 2023 só há arquivos
# semestrais com todos os combustíveis (centenas de MB), fora do limite do coletor.
RX_MENSAL = re.compile(r'href="(https://www\.gov\.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/'
                       r'dsan/(20\d{2})/(?:(\d{2})-[^"/]*diesel-gnv|precos-diesel-gnv-(\d{2}))\.csv)"')
HISTORICO_MIN = date(2023, 1, 1)
PAUSA_S = 2


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    if hist:
        return [Pedido("serie_historica", INDICE, ("text/html",),
                       contexto={"tipo": "indice", "periodo": [hist[0].isoformat(), hist[1].isoformat()]})]
    return [Pedido("ultimas_4_semanas", URL, ("text/csv", "application/octet-stream"))]


def fim_semana(d: date) -> date:
    """Sábado da semana ANP (domingo a sábado)."""
    return d + timedelta(days=(5 - d.weekday()) % 7)


def _grupos(raw: bytes) -> dict[tuple[str, str, date], list[Decimal]]:
    texto = raw.decode("utf-8-sig")
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    faltam = [c for c in COLUNAS if c not in (leitor.fieldnames or [])]
    if faltam:
        raise ErroFonte(f"ANP: colunas ausentes {faltam}")
    grupos: dict[tuple[str, str, date], list[Decimal]] = {}
    for lin in leitor:
        serie, uf = PRODUTOS.get(lin["Produto"].strip()), lin["Estado - Sigla"].strip()
        if serie is None or uf not in UFS:
            continue
        if lin["Unidade de Medida"].replace(" ", "") != "R$/litro":
            raise ErroFonte(f"ANP: unidade inesperada {lin['Unidade de Medida']!r}")
        preco = decimal(lin["Valor de Venda"], decimal_br=True)
        if preco is None:
            continue
        if not Decimal("2") <= preco <= Decimal("20"):
            raise ErroFonte(f"ANP: preço fora da faixa plausível {preco}")
        dia = datetime.strptime(lin["Data da Coleta"].strip(), "%d/%m/%Y").date()
        grupos.setdefault((serie, uf, fim_semana(dia)), []).append(preco)
    return grupos


def _registros(grupos, agora: datetime, extra_comum: dict | None = None) -> list[dict]:
    regs = []
    for (serie, uf, sabado), precos in sorted(grupos.items()):
        if sabado > agora.date() or len(precos) < MIN_POSTOS:
            continue  # semana em andamento ou amostra pequena demais: não publica
        media = (sum(precos) / len(precos)).quantize(Decimal("0.001"))
        regs.append(obs(fonte="anp", serie=serie, entidade=uf, referencia=sabado, valor=media,
                        unidade="R$/L", natureza="INFERIDO",
                        extra={"semana_inicio": (sabado - timedelta(days=6)).isoformat(), "postos": len(precos),
                               "minimo": str(min(precos)), "maximo": str(max(precos)),
                               "metodo": "média simples das revendas pesquisadas na semana",
                               "data_coleta": agora.isoformat(), **(extra_comum or {})}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    tipo = (pedido.contexto or {}).get("tipo")
    if tipo == "indice":
        return []
    if tipo == "mensal":  # semana que cruza o mês está em dois arquivos: junta no consolidar
        return [{"_anp": "grupos", "grupos": _grupos(raw), "periodo": pedido.contexto["periodo"]}]
    regs = _registros(_grupos(raw), agora)
    if not regs:
        raise ErroFonte("ANP: nenhuma semana completa para as UFs do boletim")
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Carga histórica: soma as revendas de todos os meses antes da média semanal; só semanas
    inteiramente dentro do período pedido (a das bordas sairia com amostra parcial)."""
    parciais = [r for r in registros if r.get("_anp") == "grupos"]
    normais = [r for r in registros if r.get("_anp") is None]
    if not parciais:
        return normais
    ini, fim = (date.fromisoformat(x) for x in parciais[0]["periodo"])
    juntos: dict = {}
    for r in parciais:
        for k, v in r["grupos"].items():
            juntos.setdefault(k, []).extend(v)
    juntos = {k: v for k, v in juntos.items() if k[2] - timedelta(days=6) >= ini and k[2] <= fim}
    return normais + _registros(juntos, agora, {"carga_historica": True})


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    """Página da série histórica -> CSV mensal de diesel de cada mês do período (2023+)."""
    if (pedido.contexto or {}).get("tipo") != "indice":
        return []
    ini, fim = (date.fromisoformat(x) for x in pedido.contexto["periodo"])
    achados = {}
    for url, ano, m1, m2 in RX_MENSAL.findall(raw.decode("utf-8", errors="replace")):
        mes = date(int(ano), int(m1 or m2), 1)
        if date(ini.year, ini.month, 1) <= mes <= fim:
            achados[mes] = url
    faltam = [m for m in _meses(ini, fim) if m not in achados]
    if faltam:
        raise ErroFonte(f"ANP: CSV mensal de diesel ausente para {', '.join(f'{m:%m/%Y}' for m in faltam)}")
    return [Pedido(f"diesel_{m:%Y_%m}", achados[m], ("text/csv", "application/octet-stream"),
                   contexto={"tipo": "mensal", "periodo": pedido.contexto["periodo"]}) for m in sorted(achados)]


def _meses(ini: date, fim: date) -> list[date]:
    out, m = [], date(ini.year, ini.month, 1)
    while m <= fim:
        out.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out
