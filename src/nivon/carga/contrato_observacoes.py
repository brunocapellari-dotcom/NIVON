"""Contrato de qualidade dos registros de nivon_observacoes (pandera), aplicado pelo coletor antes
de gravar qualquer coisa (RAW, stage ou BigQuery).

É a fonte única das regras de qualidade por registro. Registro que viola o contrato não é gravado;
os demais seguem, e a fonte sai PARCIAL com o motivo em `falhas["contrato"]`. Nada é corrigido
aqui: dado errado não vira dado certo por palpite, só é barrado e relatado.

Regras:
- datas: referência AAAA-MM-DD válida; competência = AAAA-MM da referência; publicação, se houver,
  é data ou data-hora ISO válida.
- identidade começa por "serie|" e termina em "|referência" (chave do MERGE; séries-resumo como
  b3.di_futuro|AAAA-MM-DD omitem a entidade).
- natureza ∈ NATUREZAS (fontes/base.py); unidade não vazia; valor ausente (None) ou número finito
  em texto ("NaN", "inf" e vazio são barrados: ausência é None, nunca zero nem texto).
- nada OBSERVADO/INFORMADO com referência depois da coleta (tolerância de 2 dias para fuso e
  pregão que fecha à noite); publicação depois da coleta idem. Previsão é PROJETADO.
- mesma identidade duas vezes no lote só se o valor for igual; valores diferentes = conflito,
  as duas cópias são barradas (não se escolhe uma em silêncio).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import pandera.pandas as pa

from nivon.fontes.base import NATUREZAS

TOLERANCIA_DIAS = 2
COLUNAS = ("identidade", "referencia", "competencia", "publicacao", "natureza", "unidade", "valor",
           "serie", "entidade")


def _data_ok(txt) -> bool:
    try:
        return len(txt) == 10 and date.fromisoformat(txt) is not None
    except (TypeError, ValueError):
        return False


def _publicacao_ok(txt) -> bool:
    if txt is None or (isinstance(txt, float) and pd.isna(txt)):
        return True
    try:
        datetime.fromisoformat(str(txt))
        return True
    except ValueError:
        return False


def _valor_ok(txt) -> bool:
    if txt is None or (isinstance(txt, float) and pd.isna(txt)):
        return True
    if not isinstance(txt, str) or not txt.strip():
        return False
    try:
        return pd.notna(float(txt)) and abs(float(txt)) != float("inf")
    except ValueError:
        return False


def _dia(txt) -> date | None:
    if txt is None or (isinstance(txt, float) and pd.isna(txt)):
        return None
    try:
        return datetime.fromisoformat(str(txt)).date()
    except ValueError:
        return None


def esquema(coletado_em: datetime) -> pa.DataFrameSchema:
    limite = coletado_em.date() + timedelta(days=TOLERANCIA_DIAS)
    medido = {"OBSERVADO", "INFORMADO"}

    def futuro_observado(df: pd.DataFrame) -> pd.Series:
        ref = df["referencia"].map(_dia)
        return ~(df["natureza"].isin(medido) & ref.map(lambda d: d is not None and d > limite))

    def publicacao_futura(df: pd.DataFrame) -> pd.Series:
        pub = df["publicacao"].map(_dia)
        return ~pub.map(lambda d: d is not None and d > limite)

    def competencia(df: pd.DataFrame) -> pd.Series:
        return df["competencia"] == df["referencia"].str.slice(0, 7)

    def identidade(df: pd.DataFrame) -> pd.Series:
        return pd.Series([i.startswith(s + "|") and i.endswith("|" + r) for i, s, r in
                          zip(df["identidade"], df["serie"], df["referencia"])], index=df.index)

    def sem_conflito(df: pd.DataFrame) -> pd.Series:
        valores = df["valor"].fillna("<ausente>").astype(str)
        distintos = valores.groupby(df["identidade"]).transform("nunique")
        return distintos == 1

    return pa.DataFrameSchema(
        {
            "identidade": pa.Column(str, pa.Check.str_length(1, 180)),
            "referencia": pa.Column(str, pa.Check(lambda s: s.map(_data_ok), element_wise=False,
                                                  error="referência não é AAAA-MM-DD válida")),
            "competencia": pa.Column(str),
            "publicacao": pa.Column(object, pa.Check(lambda s: s.map(_publicacao_ok),
                                                     error="publicação não é data ISO"), nullable=True),
            "natureza": pa.Column(str, pa.Check.isin(NATUREZAS)),
            "unidade": pa.Column(str, pa.Check.str_length(min_value=1)),
            "valor": pa.Column(object, pa.Check(lambda s: s.map(_valor_ok),
                                                error="valor não é número finito em texto"), nullable=True),
            "serie": pa.Column(str, pa.Check.str_length(min_value=1)),
            "entidade": pa.Column(str),
        },
        checks=[
            pa.Check(competencia, error="competência diferente do mês da referência"),
            pa.Check(identidade, error="identidade não é serie|...|referência"),
            pa.Check(futuro_observado, error="observado/informado com referência depois da coleta"),
            pa.Check(publicacao_futura, error="publicação depois da coleta"),
            pa.Check(sem_conflito, error="mesma identidade com valores diferentes no lote"),
        ],
        strict=True,
        coerce=False,
    )


def _tabela(registros: list[dict]) -> pd.DataFrame:
    linhas = []
    for r in registros:
        campos = r.get("campos") or {}
        linhas.append({"identidade": r.get("identidade"), "referencia": r.get("referencia"),
                       "competencia": r.get("competencia"), "publicacao": r.get("publicacao"),
                       "natureza": r.get("natureza"), "unidade": r.get("unidade"),
                       "valor": r.get("valor"), "serie": campos.get("serie"),
                       "entidade": campos.get("entidade")})
    df = pd.DataFrame(linhas, columns=list(COLUNAS), dtype=object)
    for c in ("identidade", "referencia", "competencia", "natureza", "unidade", "serie", "entidade"):
        df[c] = df[c].map(lambda v: v if isinstance(v, str) else "").astype(str)
    return df


def validar(registros: list[dict], *, coletado_em: datetime) -> tuple[list[int], list[str]]:
    """Índices dos registros que violam o contrato e motivos resumidos (sem valores da fonte)."""
    if not registros:
        return [], []
    df = _tabela(registros)
    try:
        esquema(coletado_em).validate(df, lazy=True)
        return [], []
    except pa.errors.SchemaErrors as exc:
        casos = exc.failure_cases
    ruins: set[int] = set()
    motivos: dict[str, int] = {}
    for _, caso in casos.iterrows():
        idx = caso.get("index")
        motivo = f"{caso.get('column') or 'registro'}: {caso.get('check')}"
        if idx is None or pd.isna(idx):  # falha de estrutura (coluna/tipo): o lote inteiro cai
            ruins.update(range(len(registros)))
        else:
            ruins.add(int(idx))
        motivos[motivo] = motivos.get(motivo, 0) + 1
    resumo = [f"{m} ({n})" for m, n in sorted(motivos.items())]
    return sorted(ruins), resumo
