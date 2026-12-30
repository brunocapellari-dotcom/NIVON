"""Leitura do catálogo único `config/fontes.yaml` (JSON válido como YAML 1.2).

Fonte única de verdade para fontes, direitos de uso, grade do boletim e
`modo_distribuicao`. A variável de ambiente NIVON_MODO_DISTRIBUICAO, se
presente, sobrepõe o arquivo (só aceita "interno" ou "externo").
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
CATALOGO = RAIZ / "config" / "fontes.yaml"
MODOS = ("interno", "externo")
DIREITOS = ("aberto_oficial", "autorizado", "uso_interno_ia", "informado_bruno")
SITUACOES = ("ativa", "em_construcao", "pendente", "pausada")
# Nunca exibíveis no modo externo: licença sem redistribuição e dados próprios do dono (fretes de
# transportadoras, planilhas enviadas por ele; SEG-007, auditoria 15/12/2026).
NUNCA_EXTERNO = ("uso_interno_ia", "informado_bruno")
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


def series_intermediarias(dados: dict | None = None) -> dict[str, dict]:
    """Séries que o coletor grava no BigQuery só para derivar séries do catálogo (curva por vencimento,
    contrato, data de publicação, item de notícia). Fora de `series()`: o boletim nunca as expande."""
    dados = dados or carregar()
    return {f"{fid}.{sid}": {**s, "fonte": fid, "direito_uso": fonte["direito_uso"], "situacao": fonte["situacao"]}
            for fid, fonte in dados["fontes"].items() for sid, s in (fonte.get("series_intermediarias") or {}).items()}


def series_descontinuadas(dados: dict | None = None) -> dict[str, dict]:
    """Séries que existem no BigQuery, mas sem coletor atual (dados antigos preservados)."""
    return dict((dados or carregar()).get("series_descontinuadas") or {})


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
    if modo == "interno":
        return True
    return direito not in NUNCA_EXTERNO and direito in dados["direitos_exibiveis_externo"]


def validar(dados: dict) -> None:
    if dados.get("modo_distribuicao") not in MODOS:
        raise ErroCatalogo("modo_distribuicao deve ser 'interno' ou 'externo'")
    exib = dados.get("direitos_exibiveis_externo", [])
    for direito in NUNCA_EXTERNO:
        if direito in exib:
            raise ErroCatalogo(f"{direito} nunca é exibível no modo externo")
    for fid, f in dados["fontes"].items():
        if f["direito_uso"] not in DIREITOS:
            raise ErroCatalogo(f"{fid}: direito_uso inválido")
        if f["situacao"] not in SITUACOES:
            raise ErroCatalogo(f"{fid}: situacao inválida")
        if f["situacao"] == "ativa" and not f.get("coletor"):
            raise ErroCatalogo(f"{fid}: fonte ativa sem coletor")
    todas = series(dados)
    _validar_intermediarias_e_descontinuadas(dados, todas)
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


def _validar_intermediarias_e_descontinuadas(dados: dict, todas: dict) -> None:
    from datetime import date
    inter = series_intermediarias(dados)
    for sid, s in inter.items():
        fid = s["fonte"]
        if sid in todas:
            raise ErroCatalogo(f"{sid}: intermediária repetida em series")
        if "unidade" not in s or not s.get("rotulo"):
            raise ErroCatalogo(f"{sid}: intermediária sem unidade/rotulo")
        alimenta = s.get("alimenta")
        if not alimenta or any(f"{fid}.{a}" not in todas for a in alimenta):
            raise ErroCatalogo(f"{sid}: 'alimenta' deve listar séries da mesma fonte")
    for sid, s in series_descontinuadas(dados).items():
        if not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", sid):
            raise ErroCatalogo(f"series_descontinuadas: id inválido {sid!r}")
        if sid in todas or sid in inter:
            raise ErroCatalogo(f"{sid}: descontinuada, mas ainda no catálogo ativo")
        if "unidade" not in s or not s.get("rotulo") or not s.get("nota"):
            raise ErroCatalogo(f"{sid}: descontinuada sem unidade/rotulo/nota")
        try:
            date.fromisoformat(s.get("desde") or "")
        except (TypeError, ValueError) as exc:
            raise ErroCatalogo(f"{sid}: descontinuada sem data 'desde' válida") from exc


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
