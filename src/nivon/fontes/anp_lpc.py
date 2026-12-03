"""ANP, levantamento semanal de preços (dados abertos, últimas 4 semanas): diesel S-10 e S-500.

Média simples do preço de revenda por UF e semana (domingo a sábado, como a ANP),
para MT, PA, RO, MS, GO, MG, SP e PR. Agregado calculado aqui -> INFERIDO, com nº de postos.
No arquivo, "DIESEL" sem sufixo é o S-500.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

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


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("ultimas_4_semanas", URL, ("text/csv", "application/octet-stream"))]


def fim_semana(d: date) -> date:
    """Sábado da semana ANP (domingo a sábado)."""
    return d + timedelta(days=(5 - d.weekday()) % 7)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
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
                               "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("ANP: nenhuma semana completa para as UFs do boletim")
    return regs
