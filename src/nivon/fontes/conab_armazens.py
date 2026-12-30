"""Conab, cadastro de armazéns (SICARM) do Portal de Informações: ArmazensCadastrados.txt.

Um arquivo com todos os armazéns cadastrados no Brasil (cerca de 19 mil), com coordenadas, tipo,
capacidade estática, de recepção e de expedição. Atualizado pela Conab sem data fixa.

Recorte (Bruno, 11/12/2026): mapa dos armazéns de MT e capacidade instalada num raio de 150 km das
usinas de etanol de milho e esmagadoras; por isso entram MT e as UFs vizinhas (RO, AM, PA, TO, GO, MS).

Privacidade: até 11/2026 a Conab publicava "PESSOA FÍSICA" no lugar do nome do armazenador pessoa física;
o layout de 12/2026 traz o nome da pessoa física, que nunca entra (vira rótulo fixo). E-mail
e endereço NÃO entram no BigQuery (descartados na leitura). Nome só de pessoa jurídica, sem sequência de
CPF/CNPJ (firma individual usa nome + CPF na razão social). Tipo de pessoa fora de {PF, PJ} derruba o
arquivo. O RAW no GCS (bucket privado do projeto) guarda o arquivo público original da Conab inteiro,
como todo RAW do NIVON (prova da coleta, SHA exato); o arquivo já é público no portal da Conab.

Série conab.armazem_capacidade_t (t, INFORMADO: declarado ao cadastro), entidade = identificação do
armazém, referência = 1º dia do mês da coleta (retrato mensal do cadastro). Sem data de coleta no
extra: coletas repetidas no mesmo mês geram o mesmo registro (o MERGE não duplica).
Recepção/expedição em branco ficam ausentes (null), nunca 0: ausência não é zero.
Colunas conferidas (fail-closed); capacidade fora de faixa ou identificação repetida derruba o arquivo
inteiro. Coordenada ilegível ou fora da UF (erro de cadastro: 3 em ~6 mil em 12/2026) fica ausente, com
diagnóstico no log; mais de 1% assim derruba o arquivo.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from nivon.fontes.base import ErroFonte, Pedido, obs

NOME = "conab_armazens"
DATASET = "CONAB_CADASTRO_ARMAZENS"
HOSTS = frozenset({"portaldeinformacoes.conab.gov.br"})
SERIES = frozenset({"conab.armazem_capacidade_t"})
URL = "https://portaldeinformacoes.conab.gov.br/downloads/arquivos/ArmazensCadastrados.txt"
COLUNAS = ["identificacao_armazem", "dsc_especie_armazem", "dsc_tipo_armazem", "dsc_tipo_entidade",
           "dsc_tipo_pessoa", "nom_municipio", "cod_ibge", "uf", "qtd_capacidade_estatica(t)",
           "qtd_capacidade_expedicao(t)", "qtd_capacidade_recepcao(t)", "latitude", "longitude",
           "nome_armazenador", "endereco", "email"]
# Layout publicado a partir de 12/2026: mesmas 16 colunas, mesma ordem e conteúdo, só os nomes mudaram
# (conferido no arquivo real de 15/12/2026). Recepção/expedição passaram a declarar t/h, que é o que o
# valor sempre foi (vazão); as chaves capacidade_recepcao_t/expedicao_t ficam por compatibilidade.
COLUNAS_2026_12 = ["identificacao_armazem", "EspecieArmazem", "Tipo Armazem", "Tipo Entidade", "Tipo Pessoa",
                   "Municipio", "CodigoIBGE", "UF", "Qtd Capacidade Estatica (T)", "Qtd Capacidade Expeicao(t/h)",
                   "Qtd Capacidade Recepcao(t/h)", "Latitude", "Longitude", "Nome Armazem", "Endereco", "Email"]
LAYOUTS = (COLUNAS, COLUNAS_2026_12)  # qualquer outro cabeçalho derruba o arquivo (fail-closed)
UFS = ("MT", "RO", "AM", "PA", "TO", "GO", "MS")
# caixa aproximada de cada UF (lat mín, lat máx, lon mín, lon máx), com folga de ~0,5°
CAIXA = {"MT": (-18.6, -7.3, -61.9, -50.1), "RO": (-14.0, -7.4, -66.9, -59.7), "AM": (-9.9, 2.8, -74.0, -56.0),
         "PA": (-10.0, 2.7, -59.0, -46.0), "TO": (-13.5, -5.1, -50.8, -45.7), "GO": (-19.6, -12.3, -53.3, -45.9),
         "MS": (-24.2, -17.1, -58.3, -50.9)}
MAX_CAPACIDADE = Decimal(3_000_000)   # t por armazém
MAX_SEM_COORDENADA = Decimal("0.01")  # acima de 1% sem coordenada válida = arquivo com problema
MIN_LINHAS_MT = 1000                  # o cadastro de MT tem ~3 mil armazéns; muito menos = arquivo truncado
PF, PJ = "PESSOA FISICA", "PESSOA JURIDICA"  # comparados sem acento e em caixa alta
MAX_TEXTO = 80


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("armazens", URL, ("text/plain", "application/octet-stream"), contexto={"tipo": "armazens"})]


def _dec(v: str, campo: str, ident: str) -> Decimal:
    s = (v or "").strip().replace(",", ".")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ErroFonte(f"Conab armazéns: {campo} inválido {v!r} ({ident})") from exc
    if not d.is_finite():
        raise ErroFonte(f"Conab armazéns: {campo} inválido {v!r} ({ident})")
    return d


def _dec_opcional(v: str, campo: str, ident: str) -> Decimal | None:
    """Campo em branco é ausência (None), nunca zero (ED-10, auditoria 15/12/2026); presente é validado."""
    return None if not (v or "").strip() else _dec(v, campo, ident)


def _canon(d: Decimal | None) -> Decimal | None:
    """Forma canônica em `campos` ("500" e "500,0" = 500): mudança só de escrita na Conab não vira versão nova."""
    if d is None:
        return None
    return d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize()


def _coordenada(ln: dict, uf: str) -> tuple[Decimal | None, Decimal | None]:
    """Coordenada dentro da caixa da UF; ilegível ou fora dela (erro de cadastro) vira ausente."""
    try:
        lat = Decimal(ln["latitude"].strip().replace(",", "."))
        lon = Decimal(ln["longitude"].strip().replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None, None
    la0, la1, lo0, lo1 = CAIXA[uf]
    if not (lat.is_finite() and lon.is_finite() and la0 <= lat <= la1 and lo0 <= lon <= lo1):
        return None, None
    return lat, lon


def _texto(v: str, limite: int = MAX_TEXTO) -> str:
    """Texto externo: sem caracteres de controle/formatação (Cc/Cf), espaços juntos, tamanho limitado."""
    s = "".join(ch for ch in (v or "") if unicodedata.category(ch) not in ("Cc", "Cf"))
    return re.sub(r"\s+", " ", s).strip()[:limite]


def _sem_acento(v: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", v) if not unicodedata.combining(c)).upper()


def _nome_pj(v: str) -> str:
    """Razão social sem CPF/CNPJ (firma individual e MEI levam o CPF do dono no nome)."""
    s = re.sub(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{11,14}", "", _texto(v, 160))
    return re.sub(r"\s+", " ", s).strip(" -–,;")[:120] or "(sem nome)"


def ler(raw: bytes) -> list[dict]:
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("latin-1")
    # cabeçalho conferido contra os layouts conhecidos; as linhas ganham os nomes canônicos (COLUNAS)
    leitor = csv.DictReader(io.StringIO(txt.lstrip("﻿")), fieldnames=COLUNAS, delimiter=";")
    cab = [c.strip() for c in next(leitor.reader, [])]
    if cab not in LAYOUTS:
        # sem repetir o conteúdo: se a Conab tirar o cabeçalho, a 1ª linha (nome/e-mail de pessoa física) iria ao log
        difere = [i for i, c in enumerate(cab) if i >= len(COLUNAS_2026_12) or c != COLUNAS_2026_12[i]]
        raise ErroFonte(f"Conab armazéns: colunas mudaram ({len(cab)} colunas, esperadas {len(COLUNAS)}; "
                        f"posições diferentes do layout 12/2026: {difere[:16]})")
    return list(leitor)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    linhas = ler(raw)
    ref = date(agora.year, agora.month, 1)
    regs, vistos, n_mt, sem_coord = [], set(), 0, []
    for ln in linhas:
        if None in ln or None in ln.values():
            raise ErroFonte("Conab armazéns: linha com número de campos diferente do cabeçalho")
        ln = {k.strip(): v for k, v in ln.items()}
        uf = _texto(ln["uf"])
        if uf not in UFS:
            continue
        ident = _texto(ln["identificacao_armazem"])
        if not re.fullmatch(r"\d{2}\.[0-9A-Z]{4}\.\d{4}-\d", ident):
            raise ErroFonte(f"Conab armazéns: identificação inválida {ident!r}")
        if ident in vistos:
            raise ErroFonte(f"Conab armazéns: identificação repetida {ident}")
        vistos.add(ident)
        cod = _texto(ln["cod_ibge"])
        if not re.fullmatch(r"\d{7}", cod):
            raise ErroFonte(f"Conab armazéns: código IBGE inválido {cod!r} ({ident})")
        lat, lon = _coordenada(ln, uf)
        if lat is None:
            sem_coord.append(ident)
        cap = _dec(ln["qtd_capacidade_estatica(t)"], "capacidade", ident)
        if not 0 <= cap <= MAX_CAPACIDADE:
            raise ErroFonte(f"Conab armazéns: capacidade fora de faixa {cap} ({ident})")
        pessoa = _sem_acento(_texto(ln["dsc_tipo_pessoa"]))
        if pessoa not in (PF, PJ):
            raise ErroFonte(f"Conab armazéns: tipo de pessoa desconhecido {pessoa!r} ({ident})")
        nome = _nome_pj(ln["nome_armazenador"]) if pessoa == PJ else "Armazém de produtor (pessoa física)"
        recep = _dec_opcional(ln["qtd_capacidade_recepcao(t)"], "recepção", ident)
        exped = _dec_opcional(ln["qtd_capacidade_expedicao(t)"], "expedição", ident)
        if any(x is not None and not 0 <= x <= MAX_CAPACIDADE for x in (recep, exped)):
            raise ErroFonte(f"Conab armazéns: recepção/expedição fora de faixa ({ident})")
        municipio = re.sub(r"-[A-Z]{2}$", "", _texto(ln["nom_municipio"]))
        extra = {"nome": nome, "municipio": municipio, "cod_ibge": cod, "uf": uf,
                 "latitude": lat, "longitude": lon,
                 "tipo": _texto(ln["dsc_tipo_armazem"]), "especie": _texto(ln["dsc_especie_armazem"]),
                 "entidade_tipo": _texto(ln["dsc_tipo_entidade"]),
                 "pessoa": "pessoa física" if pessoa == PF else "pessoa jurídica",
                 # capacidade estática também em campos: revisão do valor no mês vira versão nova (fingerprint)
                 "capacidade_estatica_t": _canon(cap),
                 "capacidade_recepcao_t": _canon(recep), "capacidade_expedicao_t": _canon(exped),
                 "unidade_recepcao_expedicao": "t/h",   # vazão (a Conab declara t/h); a chave _t foi mantida
                 "origem": "Conab, Portal de Informações: ArmazensCadastrados.txt (SICARM)"}
        regs.append(obs(fonte=NOME, serie="conab.armazem_capacidade_t", entidade=ident, referencia=ref,
                        valor=cap, unidade="t", natureza="INFORMADO", extra=extra))
        n_mt += uf == "MT"
    if n_mt < MIN_LINHAS_MT:
        raise ErroFonte(f"Conab armazéns: só {n_mt} armazéns de MT (arquivo truncado?)")
    if len(sem_coord) > MAX_SEM_COORDENADA * len(regs):
        raise ErroFonte(f"Conab armazéns: {len(sem_coord)} de {len(regs)} com coordenada inválida")
    if sem_coord:  # fica sem ponto no mapa; a capacidade conta no município
        print(json.dumps({"diagnostico": NOME, "coordenada_invalida": sem_coord}), file=sys.stderr)
    return regs
