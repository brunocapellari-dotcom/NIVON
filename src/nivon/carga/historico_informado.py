"""Históricos enviados pelo Bruno (planilhas baixadas das fontes) -> nivon_observacoes.

Arquivos na raiz ou em entrada/ do bucket privado (nunca em nivon/ ou boletim/; nunca no
GitHub), reconhecidos pelo conteúdo. Cada assunto tem um leitor estrito; arquivo fora do formato aborta só aquele arquivo (os demais seguem) e
a execução sai PARCIAL, visível em saude_fontes.

Assunto "cepea": exportação "consulta" do site do CEPEA (.xls, aba "Plan 1"): título
"Produto | INDICADOR ...", linhas Nota/Fonte, cabeçalho "Data | À vista R$ | À vista US$" (algodão:
"Valor Real | Valor Dólar | 8/15/30 dias R$"; dólar: só R$) e uma linha por dia (dd/mm/aaaa, número
com vírgula). As séries do boletim mantêm a mesma identidade do coletor diário (serie|entidade|dia):
o histórico completa o passado e a coleta diária segue a partir dele.

Prêmio Paranaguá: não existe série pública de prêmio; o boletim usa o prêmio implícito (INFERIDO) do
coletor diário (CEPEA Paranaguá US$/sc -> US¢/bu menos CBOT ZS=F do mesmo dia). O histórico é
reconstruído com o MESMO cálculo (`cepea.consolidar`) a partir da planilha de soja Paranaguá e do
fechamento diário ZS=F (Yahoo, mesmo host do coletor diário), em carga própria cuja evidência RAW é o
JSON do Yahoo e cujos campos apontam o arquivo CEPEA usado.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import signal
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from nivon.fontes.base import ErroFonte, decimal, obs
from nivon.nucleo.periodo import INICIO_HISTORICO

NOME = "historico_informado"
MAX_ARQUIVO = 20_000_000
MIN_LINHAS = 20

# título normalizado (sem acento, maiúsculo) -> (série, entidade, unidade, faixa do valor em R$)
CEPEA = {
    "SOJA | INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUA":
        ("cepea.soja_paranagua", "paranagua", "R$/sc 60 kg", (20, 600)),
    "SOJA | INDICADOR DA SOJA CEPEA/ESALQ - PARANA":
        ("cepea.soja_parana", "parana", "R$/sc 60 kg", (20, 600)),
    "MILHO | INDICADOR DO MILHO ESALQ/BM&FBOVESPA":
        ("cepea.milho_campinas", "campinas", "R$/sc 60 kg", (8, 300)),
    "ACUCAR | INDICADOR DO ACUCAR CRISTAL BRANCO CEPEA/ESALQ - SAO PAULO":
        ("cepea.acucar_cristal", "sao_paulo", "R$/sc 50 kg", (20, 600)),
    "ACUCAR | INDICADOR ACUCAR CRISTAL - SANTOS (FOB)":
        ("cepea.acucar_santos_fob", "santos", "R$/sc 50 kg", (20, 600)),
    "TRIGO | PRECO MEDIO DO TRIGO CEPEA/ESALQ - PARANA":
        ("cepea.trigo_parana", "parana", "R$/t", (200, 5000)),
    "ALGODAO | INDICADOR DO ALGODAO EM PLUMA CEPEA/ESALQ - PRAZO DE 8 DIAS":
        ("cepea.algodao_pluma", "8_dias", "centavos de R$/lp", (50, 1500)),
    "DOLAR | DOLAR":
        ("cepea.dolar", "cepea", "R$/US$", (1, 20)),
}
DATASET = "CEPEA_HISTORICO_INFORMADO_XLS"


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def ler_cepea(linhas: list[list[str]], *, hoje: date) -> tuple[tuple, list[tuple[date, Decimal, Decimal | None]]]:
    """Linhas da planilha (texto) -> (definição da série, [(dia, R$, US$)]). Fail-closed."""
    if len(linhas) < 4 + MIN_LINHAS:
        raise ErroFonte("CEPEA histórico: planilha curta demais")
    titulo = _norm(linhas[0][0])
    if titulo not in CEPEA:
        raise ErroFonte(f"CEPEA histórico: indicador não reconhecido: {titulo[:80]}")
    serie, entidade, unidade, (lo, hi) = CEPEA[titulo]
    cab = [_norm(c) for c in linhas[3]]
    if cab[0] != "DATA" or not (cab[1] in ("A VISTA R$", "VALOR REAL")):
        raise ErroFonte(f"CEPEA histórico: cabeçalho inesperado {linhas[3][:3]}")
    col_usd = next((i for i, c in enumerate(cab) if c in ("A VISTA US$", "VALOR DOLAR")), None)
    if _norm(linhas[2][0]) != "FONTE" or _norm(linhas[2][1]) != "CEPEA":
        raise ErroFonte("CEPEA histórico: linha 'Fonte | Cepea' ausente")
    out, vistos, descartadas = [], set(), 0
    for n, lin in enumerate(linhas[4:], start=5):
        if not any(str(c).strip() for c in lin):
            continue
        try:
            dia = datetime.strptime(str(lin[0]).strip(), "%d/%m/%Y").date()
        except ValueError as exc:
            raise ErroFonte(f"CEPEA histórico: data inválida na linha {n}: {str(lin[0])[:20]}") from exc
        if dia < INICIO_HISTORICO:
            descartadas += bool(str(lin[1]).strip())
            continue
        if dia > hoje:
            raise ErroFonte(f"CEPEA histórico: data fora do intervalo na linha {n}: {dia}")
        if dia in vistos:
            raise ErroFonte(f"CEPEA histórico: dia repetido {dia}")
        vistos.add(dia)
        brl = decimal(str(lin[1]), decimal_br=True) if str(lin[1]).strip() else None
        usd = (decimal(str(lin[col_usd]), decimal_br=True)
               if col_usd is not None and str(lin[col_usd]).strip() else None)
        if brl is None:
            continue
        if not Decimal(lo) <= brl <= Decimal(hi):
            raise ErroFonte(f"CEPEA histórico: {serie} fora de faixa em {dia}: {brl}")
        out.append((dia, brl, usd))
    if len(out) + descartadas < MIN_LINHAS:
        raise ErroFonte("CEPEA histórico: poucas linhas com valor")
    return CEPEA[titulo], out


def linhas_xls(raw: bytes) -> list[list[str]]:
    """Primeira aba do .xls do CEPEA. O site grava o arquivo com a tabela de setores fora do padrão;
    xlrd aceita com ignore_workbook_corruption (só pula a checagem dessa tabela, o conteúdo é lido)."""
    if not raw.startswith(b"\xd0\xcf\x11\xe0") or len(raw) > MAX_ARQUIVO:
        raise ErroFonte("histórico: arquivo não é .xls (Excel 97-2003) ou acima do limite")
    import xlrd  # extra [excel] da imagem do coletor
    with contextlib.redirect_stdout(io.StringIO()):
        wb = xlrd.open_workbook(file_contents=raw, ignore_workbook_corruption=True, logfile=io.StringIO(),
                                on_demand=True)
    sh = wb.sheet_by_index(0)
    return [[str(c.value) for c in sh.row(r)] for r in range(sh.nrows)]


def registros_cepea(linhas, *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    (serie, entidade, unidade, _), dias = ler_cepea(linhas, hoje=agora.date())
    titulo = str(linhas[0][0]).split("|", 1)[-1].strip()
    return [obs(fonte="cepea", serie=serie, entidade=entidade, referencia=dia, valor=brl, unidade=unidade,
                extra={"valor_usd": None if usd is None else str(usd), "indicador": titulo,
                       "licenca": "CC BY-NC 4.0", "origem_arquivo": "planilha CEPEA enviada pelo Bruno",
                       "arquivo": arquivo, "arquivo_sha256": sha256})
            for dia, brl, usd in dias]


YAHOO_ZS = "https://query1.finance.yahoo.com/v8/finance/chart/ZS%3DF?period1={a}&period2={b}&interval=1d"
DATASET_PREMIO = "CEPEA_PREMIO_HISTORICO_INFERIDO"


def baixar_cbot(inicio: date, fim: date) -> tuple[str, bytes]:
    """Fechamentos diários ZS=F cobrindo [inicio, fim] (host permitido do coletor CEPEA)."""
    from nivon.fontes import base, cepea
    a = int(datetime(inicio.year, inicio.month, inicio.day, tzinfo=timezone.utc).timestamp())
    b = int(datetime(fim.year, fim.month, fim.day, tzinfo=timezone.utc).timestamp()) + 2 * 86400
    url = YAHOO_ZS.format(a=a, b=b)
    raw, _ = base.baixar(base.Pedido("ZS=F", url, ("application/json",)), cepea.HOSTS)
    return url, raw


def registros_premio(regs: list[dict], raw_cbot: bytes, *, agora: datetime, arquivo: str, sha256: str) -> list[dict]:
    """Prêmio implícito Paranaguá pelo mesmo cálculo do coletor diário; exige cobertura CBOT."""
    from nivon.fontes import cepea
    soja = [r for r in regs if r["campos"]["serie"] == "cepea.soja_paranagua"]
    out = [r for r in cepea.consolidar(soja + cepea._cbot(raw_cbot, agora), agora)
           if r["campos"]["serie"] == "cepea.premio_paranagua"]
    com_usd = sum(1 for r in soja if r["campos"].get("valor_usd") is not None)
    if com_usd and len(out) < 0.9 * com_usd:   # feriados nos EUA tiram poucos dias; mais que isso = série CBOT curta
        raise ErroFonte(f"prêmio: CBOT cobre só {len(out)} de {com_usd} dias da planilha")
    for r in out:
        r["campos"].pop("data_coleta", None)
        r["campos"].update({"origem_cepea_arquivo": arquivo, "origem_cepea_sha256": sha256,
                            "reconstrucao_historica": True})
    return out


# ---------------------------------------------------------------- IMEA
# Exportação do datahub do IMEA (formato que o IMEA envia): .xls com aba "Dados" em formato longo
# (Cadeia, Indicador, Estado, Macrorregião, Cidade, Data, Valor, Unidade, Safra, Status, destino...),
# quebrada em vários arquivos pelo limite de 65.536 linhas do .xls; aceita os .xls soltos ou um .zip.
# Os nomes de indicador são os mesmos da API do app usada pelo coletor diário; conferido em 07/12/2026
# (soja/milho Sorriso, pluma MT e as 28 rotas de frete com o mesmo valor no mesmo dia), então preço,
# paridade, comercialização MT e frete de grãos usam a MESMA identidade do coletor diário (valor em 2
# casas, como a API). Praças, regiões, subprodutos, frete de pluma e safra ficam em séries próprias.
# Custos de produção (R$/ha) e preço médio mensal não são gravados (listados em nao_mapeados).
DATASET_IMEA = "IMEA_HISTORICO_INFORMADO_XLS"
IMEA_CAB = ("CADEIA", "INDICADOR", "ESTADO", "MACRORREGIAO", "CIDADE", "DATA", "VALOR", "UNIDADE", "SAFRA",
            "STATUS", "ESTADO DESTINO", "MACRORREGIAO DESTINO", "CIDADE DESTINO")
_UN = {"REAIS POR SACA": "R$/sc", "REAIS POR ARROBA": "R$/@", "REAIS POR TONELADA": "R$/t", "PERCENTUAL": "%",
       "HECTARE": "ha", "TONELADA": "t"}
_FAIXA = {"R$/sc": (5, 500), "R$/@": (30, 600), "R$/t": (5, 30000), "%": (0, Decimal("100.01")),
          "ha": (0, 20_000_000), "t": (0, 500_000_000)}
# indicador normalizado -> (tipo, cadeia do boletim, unidade esperada)
IMEA_IND = {
    "PRECO SOJA DISPONIVEL COMPRA": ("preco", "soja", "R$/sc"),
    "PRECO MILHO DISPONIVEL COMPRA": ("preco", "milho", "R$/sc"),
    "PRECO DE PLUMA DISPONIVEL": ("preco", "pluma", "R$/@"),
    "PRECO DE SOJA PARIDADE CONTRATO DE *": ("paridade", "soja", "R$/sc"),
    "PRECO DE MILHO PARIDADE CONTRATO DE *": ("paridade", "milho", "R$/sc"),
    "PRECO DE PLUMA PARIDADE CONTRATO DE *": ("paridade", "pluma", "R$/@"),
    "COMERCIALIZACAO DE SOJA": ("comercializacao", "soja", "%"),
    "COMERCIALIZACAO DE MILHO": ("comercializacao", "milho", "%"),
    "COMERCIALIZACAO DE PLUMA DE ALGODAO": ("comercializacao", "algodao", "%"),
    "COMERCIALIZACAO DE CAROCO DE ALGODAO": ("comercializacao", "caroco", "%"),
    "PRECO DISPONIVEL DO FRETE DE GRAOS": ("frete_graos", "", "R$/t"),
    "PRECO DO FRETE DE PLUMA DE ALGODAO": ("frete_pluma", "", "R$/t"),
    "PRECO DISPONIVEL DE FARELO DE SOJA": ("subproduto", "farelo_de_soja", "R$/t"),
    "PRECO DISPONIVEL DE OLEO DE SOJA": ("subproduto", "oleo_de_soja", "R$/t"),
    "PRECO DE CAROCO DE ALGODAO DISPONIVEL": ("subproduto", "caroco_de_algodao", "R$/t"),
    "PRECO DE TORTA DE ALGODAO": ("subproduto", "torta_de_algodao", "R$/t"),
    "PRECO DE OLEO DE ALGODAO DISPONIVEL": ("subproduto", "oleo_de_algodao", "R$/t"),
    "SEMEADURA DE SOJA": ("semeadura", "soja", "%"), "SEMEADURA DE MILHO": ("semeadura", "milho", "%"),
    "SEMEADURA DE ALGODAO": ("semeadura", "algodao", "%"),
    "COLHEITA DE SOJA": ("colheita", "soja", "%"), "COLHEITA DE MILHO": ("colheita", "milho", "%"),
    "COLHEITA DE ALGODAO": ("colheita", "algodao", "%"),
    "AREA DE SOJA": ("area", "soja", "ha"), "AREA DE MILHO": ("area", "milho", "ha"),
    "AREA DE ALGODAO 1° SAFRA": ("area", "algodao_1a_safra", "ha"),
    "AREA DE ALGODAO 2° SAFRA": ("area", "algodao_2a_safra", "ha"),
    "AREA DE ALGODAO TOTAL": ("area", "algodao", "ha"),
    "PRODUCAO DE SOJA": ("producao", "soja", "t"), "PRODUCAO DE MILHO": ("producao", "milho", "t"),
    "PRODUCAO DE ALGODAO EM CAROCO": ("producao", "algodao_caroco", "t"),
    "ESMAGAMENTO DE SOJA": ("esmagamento", "soja", "t"),
}
# séries do coletor diário (mesma identidade) e séries só do histórico
_DIARIA = {("preco", "soja", "sorriso"): "imea.soja_sorriso", ("preco", "milho", "sorriso"): "imea.milho_sorriso",
           ("preco", "pluma", "mato_grosso"): "imea.algodao_pluma",
           ("paridade", "soja", "mato_grosso"): "imea.paridade_soja_mt"}
IMEA_SERIES = frozenset({"imea.preco_praca_soja", "imea.preco_praca_milho", "imea.preco_praca_pluma",
                         "imea.paridade_praca_soja", "imea.paridade_praca_milho", "imea.paridade_praca_pluma",
                         "imea.comercializacao_regiao", "imea.subprodutos", "imea.frete_pluma", "imea.semeadura",
                         "imea.colheita", "imea.safra_area", "imea.safra_producao", "imea.esmagamento_soja"})
SERIES = frozenset(s for s, *_ in CEPEA.values()) | IMEA_SERIES
MAX_ZIP_MEMBROS, MAX_ZIP_TOTAL = 20, 200_000_000


def _ind(nome: str):
    n = _norm(nome)
    if n in IMEA_IND:
        return IMEA_IND[n]
    m = re.fullmatch(r"(PRECO DE (?:SOJA|MILHO|PLUMA) PARIDADE CONTRATO DE )\w+", n)
    return IMEA_IND.get(m.group(1) + "*") if m else None


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9/]+", "_", _norm(s).lower()).strip("_")


def _excel_dia(v: str, hoje: date) -> date:
    try:
        n = float(v)
    except ValueError as exc:
        raise ErroFonte(f"IMEA histórico: data inválida {str(v)[:20]}") from exc
    if not 30000 < n < 80000 or n != int(n):
        raise ErroFonte(f"IMEA histórico: data inválida {str(v)[:20]}")
    d = date.fromordinal(date(1899, 12, 30).toordinal() + int(n))
    if d > hoje:
        raise ErroFonte(f"IMEA histórico: data no futuro {d}")
    return d


def linhas_imea(raw: bytes) -> list[list[str]]:
    """Linhas de um .xls do datahub, ou de todos os .xls de um .zip (limites contra zip bomba)."""
    if not raw.startswith(b"PK\x03\x04"):
        return linhas_xls(raw)
    import zipfile
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        membros = [m for m in z.infolist() if not m.is_dir()]
        if not membros or len(membros) > MAX_ZIP_MEMBROS or sum(m.file_size for m in membros) > MAX_ZIP_TOTAL:
            raise ErroFonte("IMEA histórico: zip vazio, com arquivos demais ou grande demais")
        if any(not m.filename.lower().endswith(".xls") or "/" in m.filename.strip("/") for m in membros):
            raise ErroFonte("IMEA histórico: zip deve conter só .xls na raiz")
        out = []
        for m in sorted(membros, key=lambda m: m.filename):
            linhas = linhas_xls(z.read(m))
            out += linhas if not out else linhas[1:] if linhas and [_norm(c) for c in linhas[0]] == list(IMEA_CAB) else linhas
        return out


_STATUS_IMEA = {
    "EM ANDAMENTO": "ESTIMADO",
    "REALIZADO": "INFORMADO",
    "REALIZADA": "INFORMADO",
    "CONSOLIDADO": "INFORMADO",
    "DEFINITIVO": "INFORMADO",
}


def _natureza_imea(serie: str, status: str | None) -> tuple[str, bool]:
    chave = _norm(status or "")
    if re.search(r"\bPROJECAO\b", chave):
        return "PROJETADO", False
    if re.search(r"\b(?:PREVISAO|ESTIMATIVA)\b", chave):
        return "ESTIMADO", False
    if chave in _STATUS_IMEA:
        return _STATUS_IMEA[chave], False
    # Sem confirmação de realização, área e produção de safra são estimativas.
    if serie in ("imea.safra_area", "imea.safra_producao") and chave in ("", "SAFRA EM ANDAMENTO"):
        return "ESTIMADO", False
    return "ESTIMADO", True


def ler_imea(linhas: list[list[str]], *, hoje: date) -> tuple[list[tuple], dict]:
    """Linhas do datahub -> [(série, entidade, referência, valor, unidade, extra)] + resumo. Fail-closed."""
    if not linhas or [_norm(c) for c in linhas[0]][:len(IMEA_CAB)] != list(IMEA_CAB):
        raise ErroFonte(f"IMEA histórico: cabeçalho inesperado {[str(c)[:15] for c in (linhas[0] if linhas else [])][:6]}")
    brutos, nao, fora, mapeadas = {}, Counter(), [], 0
    for n, lin in enumerate(linhas[1:], start=2):
        if not any(str(c).strip() for c in lin):
            continue
        if [_norm(c) for c in lin][:len(IMEA_CAB)] == list(IMEA_CAB):
            continue   # cabeçalho repetido (arquivos concatenados)
        cadeia, ind, uf, macro, cidade, data, valor, un, safra, status, _ufd, _macrod, cidd = (str(c).strip() for c in lin[:13])
        tipo = _ind(ind)
        if tipo is None:
            nao[f"{cadeia}|{ind}"] += 1
            continue
        tipo, item, unidade = tipo
        mapeadas += 1
        if _UN.get(_norm(un)) != unidade:
            raise ErroFonte(f"IMEA histórico: unidade inesperada para {ind}: {un} (linha {n})")
        dia = _excel_dia(data, hoje)
        if dia < INICIO_HISTORICO:
            continue
        try:
            v = Decimal(valor)
        except ArithmeticError as exc:
            raise ErroFonte(f"IMEA histórico: valor inválido na linha {n}") from exc
        lo, hi = _FAIXA[unidade]
        if not Decimal(lo) <= v <= Decimal(hi):
            fora.append(f"{ind}|{cidade or macro or uf}|{dia}|{v}")   # erro de digitação isolado: não grava
            continue
        local = _slug(cidade or macro or uf)
        if not local:
            raise ErroFonte(f"IMEA histórico: localidade vazia na linha {n}")
        if safra and not re.fullmatch(r"\d{2}/\d{2}", safra):
            raise ErroFonte(f"IMEA histórico: safra inválida {safra[:10]} (linha {n})")
        extra = {"indicador": ind, "status": status or None, "safra": safra or None}
        ref, casas = dia, None
        if tipo in ("preco", "paridade"):
            serie = _DIARIA.get((tipo, item, local)) or f"imea.{tipo}_praca_{item}"
            ent, casas = local, (2 if (tipo, item, local) in _DIARIA else None)
        elif tipo == "comercializacao":
            if not safra:
                raise ErroFonte(f"IMEA histórico: comercialização sem safra (linha {n})")
            ref = dia.replace(day=1)   # coletor diário: mês da publicação
            if local == "mato_grosso" and item != "caroco":
                serie, ent, casas = "imea.comercializacao", f"{item}|{safra}", 2
            else:
                serie, ent = "imea.comercializacao_regiao", f"{item}|{safra}|{local}"
        elif tipo == "frete_graos":
            rota = _norm(f"{cidade} - {cidd}")
            if not cidade or not cidd:
                raise ErroFonte(f"IMEA histórico: frete sem origem/destino (linha {n})")
            from nivon.fontes import imea as _imea
            serie, ent, casas = "imea.frete_graos", _imea.ROTAS_BOLETIM.get(rota, "imea_" + _imea._slug(rota)), 2
            extra["rota_imea"] = f"{cidade} - {cidd}"
        elif tipo == "frete_pluma":
            if not cidade or not cidd:
                raise ErroFonte(f"IMEA histórico: frete sem origem/destino (linha {n})")
            serie, ent = "imea.frete_pluma", f"{local}|{_slug(cidd)}"
        elif tipo == "subproduto":
            serie, ent = "imea.subprodutos", f"{item}|{local}"
        elif tipo in ("semeadura", "colheita"):
            serie, ent = f"imea.{tipo}", f"{item}|{safra or '-'}|{local}"
        elif tipo == "esmagamento":
            serie, ent, ref = "imea.esmagamento_soja", local, dia.replace(day=1)
        else:  # area / producao: estimativas datadas (cada publicação é uma vintage)
            serie, ent = f"imea.safra_{tipo}", f"{item}|{safra or '-'}|{local}"
        if casas:
            v = v.quantize(Decimal("0.01"))
        brutos.setdefault((serie, ent, ref), []).append((v, unidade, extra))
    if len(fora) > max(5, mapeadas // 200):   # mais de 0,5%: não é digitação isolada, é formato/escala errada
        raise ErroFonte(f"IMEA histórico: {len(fora)} valores fora de faixa (ex.: {fora[:3]})")
    out, conflitos = [], 0
    for (serie, ent, ref), vs in brutos.items():
        valores = sorted({x[0] for x in vs})
        if valores[-1] - valores[0] > Decimal("0.01"):
            conflitos += 1   # o IMEA repete a linha com valores diferentes: não escolhe, descarta
            continue
        v, unidade, extra = max(vs, key=lambda x: len(str(x[0])))
        out.append((serie, ent, ref, v, unidade, extra))
    desconhecidos = Counter(extra["status"] or "(vazio)" for serie, _, _, _, _, extra in out
                            if _natureza_imea(serie, extra["status"])[1])
    resumo = {"status_desconhecidos": dict(desconhecidos), "linhas_lidas": len(linhas) - 1,
              "registros": len(out), "conflitos_descartados": conflitos,
              "fora_de_faixa_descartados": fora[:10],
              "nao_mapeados": dict(nao.most_common(8)), "indicadores_nao_mapeados": len(nao)}
    return out, resumo


def registros_imea(linhas, *, sha256: str, arquivo: str, agora: datetime,
                   resumo: dict | None = None) -> list[dict]:
    dados, resumo_leitura = ler_imea(linhas, hoje=agora.date())
    if resumo is not None:
        resumo.update(resumo_leitura)
    return [obs(fonte="imea", serie=serie, entidade=ent, referencia=ref, valor=v, unidade=unidade,
                natureza=_natureza_imea(serie, extra["status"])[0],
                extra={**{k: x for k, x in extra.items() if x is not None},
                       "origem_arquivo": "planilha IMEA enviada pelo Bruno", "arquivo": arquivo,
                       "arquivo_sha256": sha256})
            for serie, ent, ref, v, unidade, extra in dados]


LEITORES = {"cepea": (lambda raw: linhas_xls(raw), registros_cepea, "application/vnd.ms-excel", (".xls",)),
            # .zip não está na lista fechada de MIME do ledger: guardado como binário (como o PDF de fretes)
            "imea": (linhas_imea, registros_imea, "application/octet-stream", (".xls", ".zip"))}
DATASETS = {"cepea": DATASET, "imea": DATASET_IMEA}


# Descoberta automática: o Bruno larga a planilha na RAIZ do bucket privado ou em entrada/ (e subpastas).
# Só essas duas áreas são listadas e baixadas; qualquer outra pasta nunca é lida (SEG-007, auditoria 15/12/2026). As áreas que o próprio sistema grava continuam excluídas. O assunto é
# decidido pelo CONTEÚDO (título CEPEA ou cabeçalho do datahub IMEA), não pelo nome do arquivo.
PREFIXOS_SISTEMA = ("nivon/", "boletim/")
PREFIXO_ENTRADA = "entrada/"   # área de envio do Bruno (além da raiz)
EXT_HISTORICO = (".xls", ".xlsx", ".zip")
DICAS = ("cepea", "imea", "historico")   # caminho com estas palavras: formato não reconhecido é falha visível


def objetos_entrada(bucket: str, extensoes: tuple[str, ...], limite: int, *, cliente=None, saldo=None, falha_rede=None):
    """(nome, bytes | None) dos objetos enviados pelo Bruno; None = acima do limite (não baixa).

    Lista só a raiz do bucket e a área de entrada (`entrada/`, inclusive subpastas como entrada/fretes/).
    Nenhuma outra pasta é lida nem baixada (SEG-007); as áreas do sistema ficam sempre fora.
    """
    if cliente is None:
        from google.cloud import storage
        cliente = storage.Client()
    vistos = set()
    for b in [*cliente.list_blobs(bucket, delimiter="/"), *cliente.list_blobs(bucket, prefix=PREFIXO_ENTRADA)]:
        n = b.name
        permitido = "/" not in n or (n.startswith(PREFIXO_ENTRADA) and not n.endswith("/"))
        if (n in vistos or not permitido or n.startswith(PREFIXOS_SISTEMA)
                or not n.lower().endswith(extensoes)):
            continue
        vistos.add(n)
        restante = saldo(n) if saldo else None
        if restante is not None and restante <= 0:
            continue
        if (b.size or 0) > limite:
            yield n, None
            continue
        if restante is None:
            yield n, b.download_as_bytes()
            continue
        # O SDK pode repetir o download além do saldo. A próxima rodada retoma sem marca.
        try:
            raw = b.download_as_bytes(timeout=min(60, restante), retry=None)
        except OSError as exc:
            if saldo(n) > 0:
                if falha_rede is None:
                    raise
                falha_rede(n, exc)
            continue
        yield n, raw


RECONHECE = {"cepea": lambda linhas: bool(linhas and linhas[0] and _norm(linhas[0][0]) in CEPEA),
             "imea": lambda linhas: bool(linhas and [_norm(c) for c in linhas[0]][:len(IMEA_CAB)] == list(IMEA_CAB))}


def identificar(raw: bytes):
    """(assunto, linhas) pelo conteúdo, ou (None, None)."""
    for assunto, (abrir, *_) in LEITORES.items():
        try:
            linhas = abrir(raw)
        except ErroFonte:
            continue
        if RECONHECE[assunto](linhas):
            return assunto, linhas
    return None, None


# Planilha já carregada fica marcada no bucket e não é recarregada a cada rodada: até 15/12/2026 toda rodada
# recarregava todo o histórico e passava do limite de 900 s do coletor. A marca vale para um destino
# (projeto.dataset) e uma versão dos leitores: mudou o parser (ex.: passou a aceitar linhas antes descartadas),
# suba VERSAO_LEITOR e tudo é relido. Planilha CEPEA de soja com prêmio pendente fica com a marca
# "<sha>.sem_premio": a próxima rodada só refaz o prêmio, sem recarregar a planilha.
PREFIXO_FEITOS = "nivon/historico_informado/carregados/"
VERSAO_LEITOR = 2   # 2: natureza do IMEA por status e data de coleta fora do conteúdo (PR #358)
ORCAMENTO_S = 600   # o resto fica para a próxima rodada, e a rodada sai PARCIAL (visível em saude_fontes)


def feitos_gcs(bucket: str) -> set[str]:
    from google.cloud import storage
    return {b.name[len(PREFIXO_FEITOS):] for b in storage.Client().list_blobs(bucket, prefix=PREFIXO_FEITOS)}


def marcar_gcs(bucket: str, chave: str, nome: str) -> None:
    from google.cloud import storage
    storage.Client().bucket(bucket).blob(PREFIXO_FEITOS + chave).upload_from_string(
        json.dumps({"arquivo": nome}), content_type="application/json")


def executar(*, base, projeto, dataset, bucket, agora=None, ler=None, carregar=None, preflight=None,
             cbot=None, feitos=lambda b: set(), marcar=lambda b, chave, nome: None, relogio=time.monotonic,
             orcamento_s=ORCAMENTO_S, andamento=None) -> dict:
    """`andamento` (dict opcional) recebe o arquivo e a fase em curso, para a saída do prazo esgotado."""
    from nivon.carga import cadeia_observacoes
    from nivon.carga.fretes_informados import _origem
    agora = agora or datetime.now(timezone.utc)
    andamento = {} if andamento is None else andamento

    def fase(nome, etapa):
        andamento.update(arquivo=nome, fase=etapa)

    fase(None, "preflight")
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket, checker=preflight, erro=ErroFonte)
    cargas, falhas, vazios, ignorados, ja_carregados, adiados = [], {}, [], [], 0, []
    t0, prontos = relogio(), feitos(bucket)

    def marca(chave, nome):  # falha ao marcar não derruba a rodada: a carga já foi confirmada e o MERGE é idempotente
        fase(nome, "marca")
        try:
            marcar(bucket, chave, nome)
        except Exception as exc:  # noqa: BLE001
            falhas[nome + "#marca"] = f"marca não gravada ({type(exc).__name__}); o arquivo volta na próxima rodada"

    def saldo(nome):
        fase(nome, "download")
        restante = orcamento_s - (relogio() - t0)
        if restante <= 0:
            adiados.append(nome)
        return restante

    def falha_rede(nome, exc):
        falhas[nome] = f"download GCS interrompido ({type(exc).__name__})"

    # Conferir antes do download e de novo se ele consumir o tempo restante.
    arquivos = ler(bucket) if ler else objetos_entrada(bucket, EXT_HISTORICO, MAX_ARQUIVO, saldo=saldo,
                                                       falha_rede=falha_rede)
    def listar(itens):   # entre um arquivo e outro, o tempo é da listagem/download do próximo
        itens = iter(itens)
        while True:
            fase(None, "listagem")
            try:
                yield next(itens)
            except StopIteration:
                return

    for i, (nome, raw) in enumerate(listar(arquivos)):
        if saldo(nome) <= 0:
            continue
        fase(nome, "leitura")
        com_dica = any(d in nome.lower() for d in DICAS)
        if raw is None:
            (falhas.__setitem__(nome, "acima do limite de tamanho") if com_dica else ignorados.append(nome))
            continue
        sha = hashlib.sha256(raw).hexdigest()
        chave = f"{projeto}.{dataset}/v{VERSAO_LEITOR}/{sha}"
        if chave in prontos:   # antes de abrir a planilha: reler xls/zip grande também custa tempo
            ja_carregados += 1
            continue
        so_premio = f"{chave}.sem_premio" in prontos
        assunto, linhas = identificar(raw)
        if assunto is None:
            if com_dica:
                falhas[nome] = "formato não reconhecido (nem planilha CEPEA nem exportação do datahub IMEA)"
            else:
                ignorados.append(nome)
            continue
        _, montar, tipo, _ = LEITORES[assunto]
        try:
            metadados = {"resumo": {}} if assunto == "imea" else {}
            regs = montar(linhas, sha256=sha, arquivo=nome.rsplit("/", 1)[-1], agora=agora, **metadados)
            series = Counter(r["campos"]["serie"] for r in regs)
            if not regs:   # só cabeçalho (o IMEA quebra em arquivos de 65.536 linhas) ou tudo antes de 2010
                vazios.append(nome)
                marca(chave, nome)   # mesmo sha + mesma versão do leitor = continua vazio: não reabrir a cada rodada
                continue
            if not so_premio:
                fase(nome, "carga")
                r = (carregar or cadeia_observacoes.carregar)(
                    base=Path(base) / f"arq{i}", projeto=projeto, dataset=dataset, bucket=bucket,
                    dataset_id=DATASETS[assunto], origem=_origem(bucket, nome), raw=raw, tipo=tipo, registros=regs,
                    coletado_em=agora, nome_stage=f"historico_{assunto}.jsonl", erro=ErroFonte)
                cargas.append({"arquivo": nome, "sha256": sha, "series": dict(series), "carga": r, **metadados})
        except ErroFonte as exc:
            falhas[nome] = str(exc)[:300]
            continue
        if "cepea.soja_paranagua" not in series:
            marca(chave, nome)
            continue
        if not so_premio:
            marca(f"{chave}.sem_premio", nome)
        try:
            fase(nome, "premio")
            refs = sorted(x["referencia"] for x in regs)
            url, raw_cbot = (cbot or baixar_cbot)(date.fromisoformat(refs[0]), date.fromisoformat(refs[-1]))
            premios = registros_premio(regs, raw_cbot, agora=agora, arquivo=nome.rsplit("/", 1)[-1], sha256=sha)
            r = (carregar or cadeia_observacoes.carregar)(
                base=Path(base) / f"arq{i}_premio", projeto=projeto, dataset=dataset, bucket=bucket,
                dataset_id=DATASET_PREMIO, origem=url, raw=raw_cbot, tipo="application/json", registros=premios,
                coletado_em=agora, nome_stage="historico_cepea_premio.jsonl", erro=ErroFonte)
            cargas.append({"arquivo": nome + "#premio", "sha256": hashlib.sha256(raw_cbot).hexdigest(),
                           "series": {"cepea.premio_paranagua": len(premios)}, "carga": r})
            marca(chave, nome)
        except ErroFonte as exc:
            falhas[nome + "#premio"] = str(exc)[:300]
    if adiados:   # fica visível em saude_fontes até a fila zerar
        falhas["adiados"] = f"{len(adiados)} arquivo(s) para a próxima rodada (orçamento de {orcamento_s} s)"
    status = "PARCIAL" if falhas and cargas else "FALHA" if falhas else "OK" if cargas else "SEM_DADO_NOVO"
    if adiados and not cargas and set(falhas) == {"adiados"}:
        status = "PARCIAL"
    return {"fonte": NOME, "status": status, "arquivos": len(cargas), "cargas": cargas, "falhas": falhas,
            "vazios": vazios, "ignorados": ignorados[:20], "ja_carregados": ja_carregados,
            "adiados": adiados[:20], "n_adiados": len(adiados)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: históricos enviados (planilhas no bucket) -> nivon_observacoes")
    p.add_argument("--base", required=True)
    p.add_argument("--executar", action="store_true")
    p.add_argument("--arquivo", nargs="*", help="planilhas locais para conferir a leitura (não grava nada)")
    a = p.parse_args(argv)
    if a.arquivo:
        agora = datetime.now(timezone.utc)
        for f in a.arquivo:
            raw = Path(f).read_bytes()
            linhas = linhas_imea(raw)
            if linhas and [_norm(c) for c in linhas[0]][:len(IMEA_CAB)] == list(IMEA_CAB):
                dados, resumo = ler_imea(linhas, hoje=agora.date())
                por = {}
                for serie, ent, ref, *_ in dados:
                    x = por.setdefault(serie, [0, ref, ref, set()])
                    x[0] += 1
                    x[1], x[2] = min(x[1], ref), max(x[2], ref)
                    x[3].add(ent)
                print(json.dumps({"arquivo": Path(f).name, **resumo}, ensure_ascii=False, default=str))
                for serie, (n, de, ate, ents) in sorted(por.items()):
                    print(f"{serie:28} {n:6} linhas  {de} .. {ate}  {len(ents)} entidades")
                continue
            regs = registros_cepea(linhas_xls(raw), sha256="-", arquivo=Path(f).name, agora=agora)
            refs = sorted(r["referencia"] for r in regs)
            print(json.dumps({"arquivo": Path(f).name, "serie": regs[0]["campos"]["serie"], "dias": len(regs),
                              "de": refs[0], "ate": refs[-1]}, ensure_ascii=False))
        return 0
    if not a.executar:
        print(json.dumps({"status": "PLANO_SEM_REDE", "fonte": NOME, "gcs": "raiz ou entrada/ do bucket"}))
        return 0
    env = os.environ
    if env.get("NIVON_FONTES_BOLETIM_WRITE_APPROVED") != "true":
        raise PermissionError("gate de escrita das fontes do boletim fechado")
    Path(a.base).mkdir(parents=True, exist_ok=True)
    from nivon.carga.coletor import SAIDA_HISTORICO_PARCIAL, TIMEOUT_ETAPA_S

    class PrazoEsgotado(BaseException):
        """Escapa dos tratamentos de Exception que repetem operações de rede."""

    def interromper(sinal, quadro):
        raise PrazoEsgotado

    anterior = signal.signal(signal.SIGALRM, interromper)
    andamento = {}
    try:
        signal.alarm(TIMEOUT_ETAPA_S - 60)
        r = executar(base=a.base, projeto=env.get("NIVON_BQ_PROJECT"), dataset=env.get("NIVON_BQ_DATASET"),
                     bucket=env.get("NIVON_GCS_BUCKET"), feitos=feitos_gcs, marcar=marcar_gcs,
                     andamento=andamento)
    except PrazoEsgotado:
        # Diz no log qual arquivo e fase consumiram o prazo (rodadas presas no alarme, 21/12/2026).
        r = {"fonte": NOME, "status": "PARCIAL", "falhas": {"adiados": "prazo da etapa esgotado"},
             "em_andamento": dict(andamento)}
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, anterior)
    print(json.dumps(r, ensure_ascii=False, default=str))
    if r["status"] == "PARCIAL":
        return SAIDA_HISTORICO_PARCIAL
    return 0 if r["status"] in ("OK", "SEM_DADO_NOVO") else 1


if __name__ == "__main__":
    raise SystemExit(main())
