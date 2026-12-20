"""ANP, levantamento semanal de preços (dados abertos, últimas 4 semanas): diesel S-10 e S-500.

Média simples do preço de revenda por UF e semana (domingo a sábado, como a ANP),
para MT, PA, RO, MS, GO, MG, SP e PR, por cidade nos polos do agro (CIDADES) e a média
nacional (entidade "BR": todas as revendas pesquisadas no país na semana).
Agregado calculado aqui -> INFERIDO, com nº de postos.
No arquivo, "DIESEL" sem sufixo é o S-500.
"""
from __future__ import annotations

import csv
import json
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "anp"
DATASET = "ANP_LPC_DIESEL_UF"
HOSTS = frozenset({"www.gov.br"})
SERIES = frozenset({"anp.diesel_s10", "anp.diesel_s500", "anp.diesel_s10_cidade", "anp.diesel_s500_cidade"})
URL = ("https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/qus/"
       "ultimas-4-semanas-diesel-gnv.csv")
UFS = ("MT", "PA", "RO", "MS", "GO", "MG", "SP", "PR")
PRODUTOS = {"DIESEL S10": "anp.diesel_s10", "DIESEL": "anp.diesel_s500"}
COLUNAS = ("Estado - Sigla", "Produto", "Data da Coleta", "Valor de Venda", "Unidade de Medida")
MIN_POSTOS = 5
MIN_POSTOS_CIDADE = 3  # cidade: menos revendas pesquisadas por semana (Sorriso ~5)
# Polos do agro com revendas na pesquisa da ANP (conferido em 11/2026). Entidade "UF|MUNICIPIO" (como no arquivo).
CIDADES = {("MT", "SORRISO"), ("MT", "SINOP"), ("MT", "RONDONOPOLIS"), ("MT", "CUIABA"), ("GO", "RIO VERDE"),
           ("MS", "DOURADOS"), ("BA", "BARREIRAS"), ("MA", "BALSAS"), ("TO", "ARAGUAINA"), ("PR", "CASCAVEL"),
           ("RS", "CRUZ ALTA"), ("MG", "UBERLANDIA"), ("RO", "VILHENA"), ("PA", "PARAGOMINAS")}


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
        serie, uf = PRODUTOS.get((lin["Produto"] or "").strip()), (lin["Estado - Sigla"] or "").strip()
        cidade = (uf, _sem_acento(lin.get("Municipio") or ""))
        if serie is None:
            continue
        if uf in UFS or cidade in CIDADES:
            preco, dia = _ler(lin)  # UF/polo acompanhado: linha ruim derruba a coleta (ErroFonte)
            if preco is None:
                continue
            grupos.setdefault((serie, "BR", fim_semana(dia)), []).append(preco)
            if uf in UFS:
                grupos.setdefault((serie, uf, fim_semana(dia)), []).append(preco)
            if cidade in CIDADES:
                grupos.setdefault((f"{serie}_cidade", "|".join(cidade), fim_semana(dia)), []).append(preco)
            continue
        # demais UFs só entram na média nacional: linha ilegível ou implausível sai da média, sem derrubar a coleta
        try:
            preco, dia = _ler(lin)
        except (ErroFonte, ValueError, AttributeError, TypeError):
            continue
        if preco is not None:
            grupos.setdefault((serie, "BR", fim_semana(dia)), []).append(preco)
    return grupos


def _ler(lin: dict) -> tuple[Decimal | None, date | None]:
    if (lin["Unidade de Medida"] or "").replace(" ", "") != "R$/litro":
        raise ErroFonte(f"ANP: unidade inesperada {lin['Unidade de Medida']!r}")
    preco = decimal(lin["Valor de Venda"], decimal_br=True)
    if preco is None:
        return None, None
    if not Decimal("2") <= preco <= Decimal("20"):
        raise ErroFonte(f"ANP: preço fora da faixa plausível {preco}")
    return preco, datetime.strptime(lin["Data da Coleta"].strip(), "%d/%m/%Y").date()


def _sem_acento(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper().strip()


def _registros(grupos, agora: datetime, extra_comum: dict | None = None) -> list[dict]:
    regs = []
    for (serie, uf, sabado), precos in sorted(grupos.items()):
        if sabado > agora.date() or len(precos) < (MIN_POSTOS_CIDADE if serie.endswith("_cidade") else MIN_POSTOS):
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
        return [{"_anp": "grupos", "grupos": _grupos(raw), "mes": pedido.contexto["mes"],
                 "periodo": pedido.contexto["periodo"]}]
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
    # Só contam arquivos normalizados. Uma semana pode atravessar dois meses.
    recebidos = {r["mes"] for r in parciais}

    def coberta(sabado):
        domingo = sabado - timedelta(days=6)
        return (ini <= domingo and sabado <= fim
                and domingo.strftime("%Y-%m") in recebidos and sabado.strftime("%Y-%m") in recebidos)

    juntos = {k: v for k, v in juntos.items() if coberta(k[2])}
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
    if not achados:
        raise ErroFonte("ANP: nenhum CSV mensal de diesel no período")
    if faltam:  # mês sem arquivo na página da ANP (ex.: 04/2026): fica como buraco, registrado no log
        print(json.dumps({"aviso": "ANP_MES_AUSENTE", "meses": [f"{m:%m/%Y}" for m in faltam]}))
    return [Pedido(f"diesel_{m:%Y_%m}", achados[m], ("text/csv", "application/octet-stream"),
                   contexto={"tipo": "mensal", "mes": f"{m:%Y-%m}",
                             "periodo": pedido.contexto["periodo"]}) for m in sorted(achados)]


def _meses(ini: date, fim: date) -> list[date]:
    out, m = [], date(ini.year, ini.month, 1)
    while m <= fim:
        out.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out
