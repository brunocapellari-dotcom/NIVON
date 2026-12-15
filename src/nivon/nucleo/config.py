"""Leitura do catálogo único `config/fontes.yaml` (JSON válido como YAML 1.2).

Fonte única de verdade para fontes, direitos de uso, grade do boletim e
`modo_distribuicao`. A variável de ambiente NIVON_MODO_DISTRIBUICAO, se
presente, sobrepõe o arquivo (só aceita "interno" ou "externo").
"""
from __future__ import annotations

import fnmatch
import json
import os
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
CATALOGO = RAIZ / "config" / "fontes.yaml"
MODOS = ("interno", "externo")
DIREITOS = ("aberto_oficial", "autorizado", "uso_interno_ia", "informado_bruno")
SITUACOES = ("ativa", "em_construcao", "pendente")
DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")


class ErroCatalogo(ValueError):
    pass


@lru_cache(maxsize=4)
def carregar(caminho: str | None = None) -> dict:
    texto = Path(caminho or CATALOGO).read_text(encoding="utf-8")
    try:
        dados = json.loads(texto)
    except ValueError as exc:
        raise ErroCatalogo("config/fontes.yaml deve ser JSON válido") from exc
    validar(dados)
    return dados


def modo_distribuicao(dados: dict | None = None, env=None) -> str:
    env = os.environ if env is None else env
    modo = env.get("NIVON_MODO_DISTRIBUICAO") or (dados or carregar())["modo_distribuicao"]
    if modo not in MODOS:
        raise ErroCatalogo(f"modo_distribuicao inválido: {modo!r}")
    return modo


def series(dados: dict | None = None) -> dict[str, dict]:
    """{'fonte.serie': {..., 'fonte': id, 'direito_uso': ...}}"""
    dados = dados or carregar()
    out = {}
    for fid, fonte in dados["fontes"].items():
        for sid, s in fonte["series"].items():
            out[f"{fid}.{sid}"] = {**s, "fonte": fid, "direito_uso": fonte["direito_uso"],
                                   "situacao": fonte["situacao"]}
    return out


def expandir(padroes: list[str], dados: dict | None = None) -> list[str]:
    todas = series(dados)
    out = []
    for p in padroes:
        achadas = [k for k in todas if fnmatch.fnmatchcase(k, p)]
        if not achadas:
            raise ErroCatalogo(f"item do boletim sem série no catálogo: {p}")
        out.extend(k for k in achadas if k not in out)
    return out


def exibivel(serie_id: str, modo: str, dados: dict | None = None) -> bool:
    dados = dados or carregar()
    direito = series(dados)[serie_id]["direito_uso"]
    return modo == "interno" or direito in dados["direitos_exibiveis_externo"]


def validar(dados: dict) -> None:
    if dados.get("modo_distribuicao") not in MODOS:
        raise ErroCatalogo("modo_distribuicao deve ser 'interno' ou 'externo'")
    if "uso_interno_ia" in dados.get("direitos_exibiveis_externo", []):
        raise ErroCatalogo("uso_interno_ia nunca é exibível no modo externo")
    for fid, f in dados["fontes"].items():
        if f["direito_uso"] not in DIREITOS:
            raise ErroCatalogo(f"{fid}: direito_uso inválido")
        if f["situacao"] not in SITUACOES:
            raise ErroCatalogo(f"{fid}: situacao inválida")
        if f["situacao"] == "ativa" and not f.get("coletor"):
            raise ErroCatalogo(f"{fid}: fonte ativa sem coletor")
    todas = series(dados)
    for sid, s in todas.items():
        fb = s.get("fallback")
        if fb is None:
            continue
        if fb not in todas or fb == sid:
            raise ErroCatalogo(f"{sid}: fallback {fb!r} não é série do catálogo")
        if todas[fb]["fonte"] == s["fonte"] or todas[fb]["unidade"] != s["unidade"]:
            raise ErroCatalogo(f"{sid}: fallback deve ser de outra fonte e mesma unidade")
        if todas[fb].get("fallback"):
            raise ErroCatalogo(f"{sid}: fallback em cadeia não permitido ({fb})")
    bol = dados["boletim"]
    for nome, m in bol["modulos"].items():
        # "especial_mensal": o módulo sai junto com a edição especial do mês (dia 15 ou após a Conab)
        if not m["dias"] or any(d not in DIAS + ("especial_mensal",) for d in m["dias"]):
            raise ErroCatalogo(f"módulo {nome}: dias inválidos")
        expandir(m["itens"], dados)
    expandir(bol["especial_mensal"]["itens"], dados)
    feriados(dados)


def feriados(dados: dict | None = None) -> frozenset:
    """Datas sem edição (repete o último dia útil). Lista ordenada, sem repetição, datas ISO válidas."""
    from datetime import date
    datas = ((dados or carregar())["boletim"].get("feriados") or {}).get("datas") or []
    try:
        lista = [date.fromisoformat(x) for x in datas]
    except (TypeError, ValueError) as exc:
        raise ErroCatalogo("boletim.feriados: data inválida") from exc
    if lista != sorted(set(lista)):
        raise ErroCatalogo("boletim.feriados: datas fora de ordem ou repetidas")
    return frozenset(lista)
