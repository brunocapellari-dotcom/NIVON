"""Conab: Boletim Logístico mensal (gov.br/conab), tabelas "Preços de fretes praticados em <UF>".

Fonte: página pública do boletim (um PDF por mês, link .../boletim-logistico-<mes>-<ano>[...]/@@download/file).
Cada tabela estadual traz rota (origem, destino), distância (km) e o frete em R$ (por tonelada; café
em R$/saca) de 3 meses: mesmo mês do ano anterior, mês anterior e mês de referência, mais as variações
% (ANO e MÊS). O mês de referência é o anterior ao da edição (boletim de novembro = fretes de outubro).

Série `conab.frete_boletim` (distinta de `conab.frete`, do Frete.txt do portal: o boletim sai antes e
traz rotas nomeadas). Entidade = uf_tabela|produto|origem|destino; valor = frete do mês de referência,
OBSERVADO; os outros dois meses e as variações publicadas ficam no extra. "SI"/"SC" (sem informação /
sem cotação) não viram valor. Conferência: a variação publicada tem de bater com os valores (±1 p.p.).
Texto e nomes vindos do PDF são UNTRUSTED_EXTERNAL: só dados, nunca instrução.
Diário: a edição mais recente. Carga histórica: NIVON_HISTORICO_DESDE/ATE (edições desde jun/2024).
"""
from __future__ import annotations

import html
import io
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "conab_logistico"
DATASET = "CONAB_BOLETIM_LOGISTICO"
HOSTS = frozenset({"www.gov.br"})
SERIES = frozenset({"conab.frete_boletim"})
INDICE = "https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico"
RX_LINK = re.compile(r'href="(https://www\.gov\.br/conab/pt-br/atuacao/logistica/boletim-logistico/'
                     r'(?:\d{1,2}-)?boletim-logistico-([a-zç]+)-(20\d{2})[a-z0-9.-]*/@@download/file)"')
MESES = {m: i + 1 for i, m in enumerate(("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
                                          "agosto", "setembro", "outubro", "novembro", "dezembro"))}
MES3 = {m: i + 1 for i, m in enumerate(("jan", "fev", "mar", "abr", "mai", "jun",
                                         "jul", "ago", "set", "out", "nov", "dez"))}
HISTORICO_MIN = date(2024, 6, 1)
PDF_MIME = ("application/pdf", "application/octet-stream")
UFS = {"ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM", "BAHIA": "BA", "CEARA": "CE",
       "DISTRITO FEDERAL": "DF", "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA",
       "MATO GROSSO DO SUL": "MS", "MATO GROSSO": "MT", "MINAS GERAIS": "MG", "PARA": "PA",
       "PARAIBA": "PB", "PARANA": "PR", "PERNAMBUCO": "PE", "PIAUI": "PI", "RIO DE JANEIRO": "RJ",
       "RIO GRANDE DO NORTE": "RN", "RIO GRANDE DO SUL": "RS", "RONDONIA": "RO", "RORAIMA": "RR",
       "SANTA CATARINA": "SC", "SAO PAULO": "SP", "SERGIPE": "SE", "TOCANTINS": "TO"}
RX_TABELA = re.compile(r"PRECOS DE FRETES PRATICADOS (?:EM|NO|NA|NOS|NAS) (.+)$")
RX_SECAO = re.compile(r"^FRETE DE (.+)$")
RX_MES = re.compile(r"^([A-Z]{3})/(\d{2})$")
RX_KM = re.compile(r"^(?:\d{1,3}(?:\.\d{3})+|\d{1,5})(?:,0{1,2})?$")  # "1.961", "1100", "396,00"
RX_LOCAL = re.compile(r"^[A-Z][A-Z0-9 .,'/()-]{2,100}$")  # ex. "BALSAS (BATAVO) (MA)", "PORTO FRANCO"
RX_VAR = re.compile(r"^(-?\d{1,4}(?:,\d{1,2})?)%$")
SEM_VALOR = {"SI", "SC", "-"}
UNIDADES = {"R$ / TONELADA": "R$/t", "R$ / T": "R$/t", "R$ / SACA": "R$/saca"}
MAX_FRETE = Decimal(5000)
MIN_ROTAS = 20  # abaixo disso o layout mudou: falha (tabelas ambíguas saem inteiras, com diagnóstico)


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")


def indice(raw: bytes) -> dict[str, str]:
    """{AAAA-MM-01 da edição: url do PDF}."""
    t = raw.decode("utf-8", errors="replace")
    out = {}
    for m in RX_LINK.finditer(t):
        mes = MESES.get(_norm(m.group(2)).lower())
        if mes:
            out[f"{m.group(3)}-{mes:02d}-01"] = html.unescape(m.group(1))
    if not out:
        raise ErroFonte("Conab logístico: nenhum link de boletim na página")
    return out


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    ctx = {"tipo": "indice"}
    if hist:
        ctx.update(desde=f"{hist[0]:%Y-%m}-01", ate=f"{hist[1]:%Y-%m}-01")
    return [Pedido("indice", INDICE, ("text/html",), contexto=ctx)]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto["tipo"] != "indice":
        return []
    ed = indice(raw)
    if "desde" in pedido.contexto:
        escolha = [m for m in sorted(ed) if pedido.contexto["desde"] <= m <= pedido.contexto["ate"]]
    else:
        escolha = sorted(ed)[-1:]
    return [Pedido(f"boletim_{m[:7]}", ed[m], PDF_MIME, contexto={"tipo": "pdf", "edicao": m})
            for m in escolha]


def tabelas_pdf(raw: bytes) -> list[list]:
    """Títulos ['#TXT', linha] e linhas cruas das tabelas (None = continuação de célula mesclada,
    '' = célula vazia), na ordem das páginas."""
    if not raw.startswith(b"%PDF"):
        raise ErroFonte("Conab logístico: resposta não é PDF")
    import pdfplumber  # extra [pdf] da imagem do coletor
    out = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for pg in pdf.pages:
            for ln in (pg.extract_text() or "").splitlines():
                if RX_TABELA.search(_norm(ln)):
                    out.append(["#TXT", ln])
            for tab in pg.extract_tables():
                for r in tab:
                    linha = [None if c is None else str(c).strip() for c in r]
                    if any(linha):
                        out.append(linha)
    return out


def _mes(rotulo: str) -> str | None:
    m = RX_MES.match(_norm(rotulo))
    if not m or m.group(1).lower() not in MES3:
        return None
    return f"20{m.group(2)}-{MES3[m.group(1).lower()]:02d}-01"


def _valor(x: str) -> Decimal | None:
    if _norm(x) in SEM_VALOR:
        return None
    if not re.fullmatch(r"\d{1,3}(?:\.\d{3})*(?:,\d+)?", x):
        raise ErroFonte(f"Conab logístico: valor ilegível {x!r}")
    try:
        return Decimal(x.replace(".", "").replace(",", "."))
    except InvalidOperation as e:
        raise ErroFonte(f"Conab logístico: valor ilegível {x!r}") from e


def _confere(base: Decimal | None, atual: Decimal | None, pub: str) -> bool:
    """Variação publicada (inteiro %) bate com os valores, ±1 p.p.; '-' só quando falta valor."""
    m = RX_VAR.match(pub.strip())
    if base is None or atual is None or base == 0:
        return m is None
    if m is None:
        return False
    return abs((atual / base - 1) * 100 - Decimal(m.group(1).replace(",", "."))) <= Decimal("1.0")


def _mes_seguinte(ref: str) -> str:
    a, m = int(ref[:4]), int(ref[5:7])
    return f"{a + m // 12}-{m % 12 + 1:02d}-01"


def _bloco(cel: list[str]) -> str:
    """Tipo da linha: titulo, secao, rotas, meses, rota, ambigua (célula mesclada) ou outra."""
    if cel[0] == "#TXT":
        return "titulo"
    n0 = _norm(cel[0])
    if len(cel) == 1 and RX_SECAO.match(n0):
        return "secao"
    if n0 == "ROTAS":
        return "rotas"
    if n0 == "ORIGEM-UF":
        return "meses"
    if len(cel) >= 4 and (RX_VAR.match(cel[-1]) or cel[-1] == "-"):
        return "rota"
    if len(cel) == 1 and (n0 == "DESTINO-UF" or re.search(r"\([A-Z]{2}\)$", n0)):
        return "ambigua"  # nome solto: o PDF mesclou células e a rota não é recuperável com segurança
    return "outra"


def ler(linhas: list[list], *, edicao: str, agora: datetime, url: str = "") -> list[dict]:
    """Fail-closed por tabela: bloco (UF + seção) com linha ambígua é descartado inteiro."""
    uf = secao = unidade = None
    meses: list[str] | None = None
    origem = None
    brutos, divergentes, refs = [], 0, set()
    bloco: list[dict] = []
    descartados: list[str] = []
    ambiguo = False

    def fechar():
        nonlocal bloco, ambiguo
        if ambiguo:
            descartados.append(f"{uf}/{secao}")
        else:
            brutos.extend(bloco)
        bloco, ambiguo = [], False

    for crua in linhas:
        cel = crua if crua[0] == "#TXT" else [c for c in crua if c]
        tipo = _bloco(cel)
        if tipo == "titulo":
            fechar()
            m = RX_TABELA.search(_norm(cel[1]))
            nome = re.sub(r"[^A-Z ]", "", m.group(1)).strip()
            uf = UFS.get(nome)
            if uf is None:
                raise ErroFonte(f"Conab logístico: estado desconhecido na tabela: {nome[:40]!r}")
            secao, unidade, meses, origem = "graos", None, None, None
        elif uf is None:
            continue
        elif tipo == "secao":
            fechar()
            secao, unidade, meses, origem = _slug(RX_SECAO.match(_norm(cel[0])).group(1)), None, None, None
        elif tipo == "rotas":
            unidade = next((UNIDADES[_norm(c)] for c in cel if _norm(c) in UNIDADES), None)
            if unidade is None:
                raise ErroFonte(f"Conab logístico {uf}: unidade do frete ausente no cabeçalho")
        elif tipo == "meses":
            ms = [_mes(c) for c in cel if _mes(c)]
            variacoes = [_norm(c) for c in cel if _norm(c) in ("ANO", "MES")]
            # 3 meses (ano anterior, mês anterior, atual) + ANO/MÊS, ou 2 meses (anterior, atual) + MÊS
            if not ((len(ms) == 3 and variacoes == ["ANO", "MES"]) or (len(ms) == 2 and variacoes == ["MES"])) \
                    or ms != sorted(set(ms)):
                meses, ambiguo = None, True  # cabeçalho com erro (ex.: "mar/26 fev/26 mar/26"): tabela fora
                continue
            meses, origem = ms, None
            refs.add(ms[-1])  # cada tabela tem o seu mês (estado sem atualização repete o anterior)
            if "DESTINO-UF" not in [_norm(c) for c in cel]:  # cabeçalho mesclado: rotas não confiáveis
                ambiguo = True
        elif tipo == "ambigua":
            ambiguo = True
        elif tipo == "rota":
            if meses is None or unidade is None:
                ambiguo = True
                continue
            n = 1 + len(meses) + len(meses) - 1  # km + valores + variações
            if len(cel) <= n or not RX_KM.match(cel[-n]):
                ambiguo = True
                continue
            # nomes antes do km, na linha crua: 1ª célula = origem (None = célula mesclada com a linha de
            # cima; só aí a origem anterior vale) + exatamente um destino. Célula vazia no lugar da origem,
            # várias cidades numa célula ou outro arranjo = linha ambígua (tabela descartada).
            pos = [i for i, c in enumerate(crua) if c][-n]
            area = crua[:pos]
            outros = [c for c in area[1:] if c]
            if not area or len(outros) != 1 or any(
                    len(re.findall(r"\([A-Z]{2}\)", c)) > 1 and "\n" in c for c in [*outros, area[0] or ""]):
                ambiguo = True
                continue
            if area[0]:
                origem = _norm(area[0])
            elif area[0] is not None or not origem:
                ambiguo = True
                continue
            destino = _norm(outros[0])
            if any(b["origem"] == origem and b["destino"] == destino for b in bloco):
                ambiguo = True  # rota repetida na tabela: nome de origem perdido na extração
                continue
            if not (RX_LOCAL.match(origem) and RX_LOCAL.match(destino)):
                ambiguo = True
                continue
            try:
                vals = [_valor(x) for x in cel[-n + 1:-n + 1 + len(meses)]]
            except ErroFonte:
                ambiguo = True
                continue
            ano_ant, (mes_ant, atual) = (vals[0] if len(vals) == 3 else None), vals[-2:]
            var_ano = cel[-2] if len(vals) == 3 else None
            if not ((var_ano is None or _confere(ano_ant, atual, var_ano)) and _confere(mes_ant, atual, cel[-1])):
                divergentes += 1  # variação publicada não bate: coluna trocada ou erro na fonte -> tabela fora
                ambiguo = True
                continue
            if atual is None:
                continue
            if not (Decimal(0) < atual <= MAX_FRETE):
                raise ErroFonte(f"Conab logístico {uf}: frete fora de faixa")
            bloco.append({"uf": uf, "secao": secao, "unidade": unidade, "origem": origem, "destino": destino,
                          "km": int(Decimal(cel[-n].replace(".", "").replace(",", "."))), "ano_ant": ano_ant,
                          "mes_ant": mes_ant, "atual": atual, "meses": meses, "var_ano": var_ano,
                          "var_mes": cel[-1]})
    fechar()
    if descartados:
        print(json.dumps({"diagnostico": "conab_logistico", "edicao": edicao,
                          "tabelas_descartadas": descartados, "rotas_com_variacao_divergente": divergentes}),
              file=sys.stderr)
    if len(brutos) < MIN_ROTAS:
        raise ErroFonte(f"Conab logístico {edicao}: layout mudou ({len(brutos)} rotas legíveis)")
    ref_doc = max(refs)
    if _mes_seguinte(ref_doc) != edicao:
        raise ErroFonte(f"Conab logístico: edição {edicao} com fretes de {ref_doc}")
    if ref_doc > f"{agora:%Y-%m}-01":
        raise ErroFonte(f"Conab logístico: mês futuro {ref_doc}")
    regs = []
    for b in brutos:
        regs.append(obs(fonte="conab_logistico", serie="conab.frete_boletim",
                        entidade=f"{b['uf']}|{b['secao']}|{b['origem']}|{b['destino']}"[:150],
                        referencia=b["meses"][-1], valor=b["atual"], unidade=b["unidade"], natureza="OBSERVADO",
                        extra={"uf_tabela": b["uf"], "produto": b["secao"], "origem": b["origem"],
                               "destino": b["destino"], "km": b["km"],
                               "valor_mesmo_mes_ano_anterior": b["ano_ant"],
                               "mes_ano_anterior": b["meses"][0] if len(b["meses"]) == 3 else None,
                               "valor_mes_anterior": b["mes_ant"], "mes_anterior": b["meses"][-2],
                               "variacao_ano_publicada": b["var_ano"], "variacao_mes_publicada": b["var_mes"],
                               "edicao": edicao, "url": url, "conteudo": "UNTRUSTED_EXTERNAL",
                               "data_coleta": agora.isoformat()}))
    return _sem_conflito(regs, edicao)


def _sem_conflito(regs: list[dict], edicao: str) -> list[dict]:
    """Rota repetida igual vira uma; com valores diferentes sai inteira, nunca escolhida."""
    por: dict[str, list[dict]] = {}
    for r in regs:
        por.setdefault(r["identidade"], []).append(r)
    out = [g[0] for g in por.values() if len({r["valor"] for r in g}) == 1]
    if len(por) - len(out) > max(3, len(por) // 20):
        raise ErroFonte(f"Conab logístico {edicao}: {len(por) - len(out)} rotas repetidas com valores diferentes")
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] != "pdf":
        return []
    return ler(tabelas_pdf(raw), edicao=pedido.contexto["edicao"], agora=agora, url=pedido.url)
