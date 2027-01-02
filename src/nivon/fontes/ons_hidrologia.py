"""ONS: dados hidrológicos diários dos reservatórios (dados abertos, sem chave).

Arquivo anual em CSV (separador `;`) no bucket público de dados abertos do ONS, atualizado todo dia
(o do ano corrente traz até o dia anterior). Licença CC-BY 4.0 do Portal de Dados Abertos do ONS.

Uso no NIVON (módulo de inteligência hidroviária): vazão e nível das usinas a fio d'água nos rios das
rotas de barcaças. Não substitui a cota da ANA (régua do porto), complementa:
  - Madeira: Santo Antônio (AMUSSN) fica logo a montante de Porto Velho; a vazão defluente dela é,
    na prática, a vazão do rio em Porto Velho. Jirau (AMUHJI) é a usina de cima.
  - Tapajós (via Teles Pires): São Manoel (AMUSMA) e Teles Pires (AMUHTP) são as usinas mais a
    jusante da bacia; medem só parte da água que chega a Itaituba (sem Juruena/Jamanxim). Proxy parcial.
  - Tocantins: Tucuruí (TOTUCU) é contexto para o estuário do rio Pará (acesso a Barcarena).

A vazão natural (reconstituída pelo ONS, sem efeito das usinas) existe desde 2010 para as cinco
usinas, inclusive antes de cada uma operar: é a série longa comparável entre anos.

Natureza: nível (m) medido na usina = OBSERVADO; vazões (m³/s) são calculadas e publicadas pelo ONS
(balanço do reservatório, revisáveis) = INFORMADO. Vazão não é correnteza: velocidade da água não sai
destes dados.

Coleta diária: arquivo do ano corrente, últimos RECENTES dias (o ONS revisa os dias recentes; a
identidade serie|entidade|referência faz a revisão sobrescrever). Nos primeiros dias de janeiro o
arquivo do ano novo pode ainda não existir: pedido opcional (404 não é falha) e o do ano anterior
também é lido. Ele também pode nascer só com parte das usinas: até CARENCIA_VIRADA de janeiro, usina
ausente nele não é falha. Histórico (NIVON_HISTORICO_DESDE/ATE): um arquivo por ano, desde 2010.
O RAW guardado é o cabeçalho + as linhas das usinas lidas (bytes originais); o sha256 do arquivo
inteiro fica na resposta.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "ons_hidrologia"
DATASET = "ONS_HIDROLOGIA_RESERVATORIOS"
HOSTS = frozenset({"ons-aws-prod-opendata.s3.amazonaws.com"})
URL = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_{ano}.csv"
ACEITAR = ("binary/octet-stream", "application/octet-stream", "text/csv", "text/plain")
MAX_BYTES_ANO = 40_000_000  # arquivo anual tem ~10 MB; folga para o ONS acrescentar usinas
RECENTES = 45
CARENCIA_VIRADA = 7  # último dia de janeiro em que o arquivo do ano novo pode vir sem todas as usinas
HISTORICO_MIN = INICIO_HISTORICO

# id_reservatorio do ONS -> (rio, papel na rota). Ordem = ordem de exibição.
RESERVATORIOS = {
    "AMUSSN": ("madeira", "Santo Antônio — a montante de Porto Velho"),
    "AMUHJI": ("madeira", "Jirau — a montante de Santo Antônio"),
    "AMUSMA": ("teles_pires", "São Manoel — mais a jusante do Teles Pires (proxy parcial do Tapajós)"),
    "AMUHTP": ("teles_pires", "Teles Pires — a montante de São Manoel"),
    "TOTUCU": ("tocantins", "Tucuruí — contexto do estuário do rio Pará (Barcarena)"),
}
# coluna do CSV -> (sufixo da série, unidade, natureza, faixa plausível)
VARIAVEIS = {
    "val_vazaodefluente": ("vazao_defluente", "m3/s", "INFORMADO", (Decimal(0), Decimal(150000))),
    "val_vazaoafluente": ("vazao_afluente", "m3/s", "INFORMADO", (Decimal(0), Decimal(150000))),
    "val_vazaonatural": ("vazao_natural", "m3/s", "INFORMADO", (Decimal(0), Decimal(150000))),
    "val_nivelmontante": ("nivel_montante", "m", "OBSERVADO", (Decimal(-10), Decimal(1500))),
    "val_niveljusante": ("nivel_jusante", "m", "OBSERVADO", (Decimal(-10), Decimal(1500))),
}
SERIES = frozenset(f"ons.{v[0]}" for v in VARIAVEIS.values())
COLUNAS = ("id_reservatorio", "nom_reservatorio", "nom_bacia", "din_instante", *VARIAVEIS)


def _pedido(ano: int, hist: tuple[date, date] | None, opcional: bool = False) -> Pedido:
    ctx = {"ano": ano}
    if hist:
        ctx.update(desde=hist[0].isoformat(), ate=hist[1].isoformat())
    if opcional:
        ctx["opcional"] = True
    return Pedido(f"res_{ano}", URL.format(ano=ano), ACEITAR, contexto=ctx, max_bytes=MAX_BYTES_ANO)


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        return [_pedido(a, hist) for a in range(hist[0].year, hist[1].year + 1)]
    inicio = hoje - timedelta(days=RECENTES)
    janela = (inicio, hoje)
    if inicio.year < hoje.year:
        return [_pedido(inicio.year, janela), _pedido(hoje.year, janela, opcional=True)]
    return [_pedido(hoje.year, janela)]


def _linhas(raw: bytes) -> csv.DictReader:
    texto = raw.decode("utf-8-sig")
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    faltam = [c for c in COLUNAS if c not in (leitor.fieldnames or ())]
    if faltam:
        raise ErroFonte(f"ONS: colunas ausentes {faltam}")
    return leitor


def _dia(txt: str) -> date:
    try:
        return date.fromisoformat(txt.strip()[:10])
    except ValueError as exc:
        raise ErroFonte(f"ONS: data inválida {txt!r}") from exc


def ler(raw: bytes, agora: datetime, *, ano: int, desde: date | None = None,
        ate: date | None = None) -> list[dict]:
    hoje = agora.date()
    regs, vistos, achados = [], set(), set()
    for ln in _linhas(raw):
        rid = (ln["id_reservatorio"] or "").strip()
        if rid not in RESERVATORIOS:
            continue
        # linha truncada (DictReader preenche com None) ou com colunas a mais (chave None) é erro de
        # estrutura, não ausência: célula vazia vem como "" e só ela é ausência.
        if None in ln or any(ln.get(c) is None for c in COLUNAS):
            raise ErroFonte(f"ONS: linha com número de colunas diferente do cabeçalho ({rid})")
        dia = _dia(ln["din_instante"])
        if dia.year != ano or dia > hoje:
            raise ErroFonte(f"ONS: data fora do arquivo {ano}: {dia.isoformat()} ({rid})")
        if (rid, dia) in vistos:
            raise ErroFonte(f"ONS: dia repetido {rid} {dia.isoformat()}")
        vistos.add((rid, dia))
        achados.add(rid)
        if dia < HISTORICO_MIN or (desde and dia < desde) or (ate and dia > ate):
            continue
        rio, papel = RESERVATORIOS[rid]
        for col, (suf, unid, natureza, (lo, hi)) in VARIAVEIS.items():
            v = decimal(ln[col])
            if v is None or (v == 0 and unid == "m3/s"):
                # ausência é ausência (ex.: nível de jusante só em parte dos dias). Vazão 0 numa usina a
                # fio d'água é marcador de "antes da operação" (Santo Antônio em 2010, São Manoel em 2015),
                # não água parada: também é ausência.
                continue
            if not lo <= v <= hi:
                raise ErroFonte(f"ONS: {col} fora de faixa em {rid} {dia.isoformat()}: {v}")
            regs.append(obs(fonte=NOME, serie=f"ons.{suf}", entidade=rid.lower(), referencia=dia, valor=v,
                            unidade=unid, natureza=natureza,
                            extra={"reservatorio": (ln["nom_reservatorio"] or "").strip(), "rio": rio,
                                   "papel": papel, "bacia_ons": (ln["nom_bacia"] or "").strip(),
                                   "coluna_ons": col, "origem": "ONS dados abertos, dados hidrológicos diários",
                                   "data_coleta": agora.isoformat()}))
    faltam = sorted(set(RESERVATORIOS) - achados)
    if faltam:
        if hoje > date(ano, 1, CARENCIA_VIRADA):
            raise ErroFonte(f"ONS: usinas ausentes no arquivo {ano}: {faltam}")
        print(json.dumps({"aviso": "ONS_USINAS_AUSENTES_NA_VIRADA", "ano": ano, "usinas": faltam}), file=sys.stderr)
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    ctx = pedido.contexto or {}
    desde = date.fromisoformat(ctx["desde"]) if ctx.get("desde") else None
    ate = date.fromisoformat(ctx["ate"]) if ctx.get("ate") else None
    return ler(raw, agora, ano=int(ctx["ano"]), desde=desde, ate=ate)


def reduzir_raw(pedido: Pedido, raw: bytes) -> bytes:
    """Cabeçalho + linhas das usinas lidas, com os bytes originais (o arquivo inteiro tem ~10 MB)."""
    linhas = raw.splitlines(keepends=True)
    if not linhas:
        return raw
    alvo = tuple(f";{rid};".encode() for rid in RESERVATORIOS)
    return b"".join([linhas[0], *(ln for ln in linhas[1:] if any(a in ln for a in alvo))])
