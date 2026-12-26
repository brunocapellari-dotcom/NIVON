"""Portos do Paraná (APPA, Paranaguá e Antonina): estatística mensal, "RESUMO POR MERCADORIA".

Fonte: documentador público de estatísticas (portosdoparana.pr.gov.br/webservices/documentador/
estatisticas), uma pasta por ano ("Estatísticas 2026", "Estatisticas 2016"...). A página lista as
pastas e os arquivos por POST (rota=estatisticas, pasta=<nome>); cada arquivo é um PDF mensal
servido por www.documentador.pr.gov.br. O bloco "RESUMO POR MERCADORIA" traz, por mercadoria, o mês
do ano anterior, o mês corrente, %, acumulados e % — exportação e depois importação, com totais.

Série `porto_paranagua.movimento_mensal`, entidade = produto|sentido; valor = mês corrente (t).
Mesmo mês do ano anterior e acumulados vão no extra. Totais conferidos (soma das mercadorias =
total publicado, tolerância de arredondamento). OBSERVADO.
Diário: os 2 últimos meses da pasta do ano (e do ano anterior em jan/fev). Carga histórica:
NIVON_HISTORICO_DESDE/ATE.
"""
from __future__ import annotations

import html
import io
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import urlencode

from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "porto_paranagua"
DATASET = "PORTO_PARANAGUA_ESTATISTICA_MENSAL"
HOSTS = frozenset({"www.portosdoparana.pr.gov.br", "www.documentador.pr.gov.br"})
SERIES = frozenset({"porto_paranagua.movimento_mensal"})
BASE = "https://www.portosdoparana.pr.gov.br/webservices/documentador/estatisticas"
RX_PASTA = re.compile(r'id="(Estat[ií]sticas (20\d{2}))"')
RX_ARQ = re.compile(r'<a title="([^"]{1,120})" href="(https://www\.documentador\.pr\.gov\.br/documentador/pub\.do\?'
                    r'action=d&(?:amp;)?uuid=@gtf-escriba-appa@[0-9a-f-]{36})"')
# Histórico desde 2017: os PDFs de 2013-2015 não têm o bloco RESUMO POR MERCADORIA (recusados,
# fail-closed). O formato de 3 colunas (mês, acumulado do ano e do ano anterior) de set/2016 a out/2020
# é lido por RX_LINHA_3; 2020-2026 conferido em 78 PDFs reais (08/12/2026, só out/2022 recusado).
HISTORICO_MIN = date(2017, 1, 1)
# PDF publicado sem o bloco RESUMO POR MERCADORIA (conferido em 08/12/2026): ausência conhecida, não
# é baixado na carga histórica (sem isso toda carga que passa por out/2022 sai com falha).
SEM_RESUMO = frozenset({"2022-10-01"})
MESES_DIARIO = 2
# extensões que não são o PDF do mês (lista fechada: "Jan.17" e "Abril.20" não são extensão)
RX_EXTENSAO = re.compile(r"\.(xlsx?|xlsm|csv|zip|rar|docx?|ods|odt|txt|html?)$", re.I)
PDF_MIME = ("application/pdf", "application/octet-stream", "application/x-download",
            "application/force-download", "binary/octet-stream")
MESES = ("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO",
         "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO")
_ABREV = {m[:3]: i + 1 for i, m in enumerate(MESES)}
# rótulo (sem acento, maiúsculo) -> produto; o sentido vem da seção (antes/depois do total de exportação)
PRODUTOS = {"MILHO": "milho", "SOJA": "soja", "FARELOS": "farelo_soja", "FARELO": "farelo_soja",
            "ACUCAR (GR. + SC.)": "acucar", "ACUCAR": "acucar", "OLEOS VEGETAIS": "oleo_vegetal",
            "CARGA GERAL": "carga_geral", "DERIV. PETROLEO": "derivados_petroleo", "OUTROS": "outros",
            "TRIGO": "trigo", "ADUBO": "adubo", "FERTILIZANTES": "adubo", "METANOL": "metanol",
            "CEVADA/MALTE": "cevada_malte", "MALTE/CEVADA": "cevada_malte", "SAL": "sal",
            "FARELO DE SOJA": "farelo_soja", "OLEO DE SOJA": "oleo_soja", "FERTILIZANTE": "adubo",
            # Carga Geral muda de recorte: fev-abr/2023 sem açúcar ensacado e celulose; desde mai/2023
            # também sem contêiner (linha própria). Nome estável por recorte; o rótulo vai no extra.
            "CARGA GERAL (- ACUCAR SC / - CELULOSE)": "carga_geral_sem_acucar_sc_celulose",
            "CARGA GERAL (SEM CELULOSE, ACUCAR (SC.) E CONTEINER)": "carga_geral_sem_celulose_acucar_conteiner",
            "CARGA GERAL (SEM CELULOSE,": "carga_geral_sem_celulose_acucar_conteiner",  # rótulo em 2 linhas
            "CARGA GERAL (SEM CONTEINER)": "carga_geral_sem_conteiner"}
# 2026: "Total Exportações" sem "(t)" (o título do quadro passou a dizer "(Ton)")
TOTAIS = {"TOTAL EXPORTACOES (T)": "exportacao", "TOTAL IMPORTACOES (T)": "importacao",
          "TOTAL GERAL (T)": "total", "TOTAL EXPORTACOES": "exportacao",
          "TOTAL IMPORTACOES": "importacao", "TOTAL GERAL": "total"}
OBRIGATORIOS = {"milho|exportacao", "soja|exportacao", "farelo_soja|exportacao", "adubo|importacao",
                "total|exportacao", "total|importacao", "total|total"}
_N = r"(-|\d{1,3}(?:\.\d{3})*)"
# % não é usado; nov/2021 traz "#REF!" (erro da planilha da APPA) na coluna de % do acumulado
_P = r"(?:-|-?\d[\d.,]*\s?%|#(?:REF|DIV/0|N/D|N/A|VALOR|VALUE)!?)"
# Fim da linha ou, em 2026, o quadro vizinho na mesma linha ("... -45% Carga Geral 1.073.662 ...").
RX_LINHA = re.compile(rf"^(.*?[A-Za-z)].*?)\s+{_N}\s+{_N}\s+{_P}\s+{_N}\s+{_N}\s+{_P}(?=$|\s+[^\W\d_])")
# Até out/2020 (e set/2016): só mês, acumulado do ano, acumulado do ano anterior e % (sem o mesmo mês
# do ano anterior). Cabeçalho "MERCADORIA Abril.20(T) Acum. 2020 (t) Acum. 2019 (t) %".
RX_LINHA_3 = re.compile(rf"^(.*?[A-Za-z)].*?)\s+{_N}\s+{_N}\s+{_N}\s+{_P}(?=$|\s+[^\W\d_])")
# 2017: "MERCADORIA Jan.17 (t) Acum. 2017 (t)" (espaço antes do "(t)")
RX_CAB_3 = re.compile(r"MERCADORIA\s+(?:\S+(?:\s+\(T\))?\s+)?ACUM\b")
# A linha residual Outros traz ajustes negativos com o sinal separado do número.
_AJUSTE = r"((?:-\s*)?\d{1,3}(?:\.\d{3})*|-)"
RX_OUTROS = re.compile(rf"^(OUTROS)\s+{_AJUSTE}\s+{_AJUSTE}\s+{_AJUSTE}\s+{_P}$", re.I)
MAX_LINHA_T = Decimal(150_000_000)  # acumulado anual do total geral passa de 60 Mt


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")[:40]


def _t(x: str) -> Decimal:
    return Decimal(0) if x == "-" else Decimal(x.replace(".", ""))


def _post(chave: str, tipo: str, pasta: str, **ctx) -> Pedido:
    return Pedido(chave, f"{BASE}/{tipo}/", ("application/json",), metodo="POST",
                  corpo=urlencode({"rota": "estatisticas", "pasta": pasta}).encode(),
                  cabecalhos={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                              "X-Requested-With": "XMLHttpRequest"},
                  contexto={"tipo": tipo, **ctx})


def _html(raw: bytes) -> str:
    v = json.loads(raw)
    if not isinstance(v, str):
        raise ErroFonte("Paranaguá: resposta do documentador não é HTML em JSON")
    return v


def mes_do_nome(nome: str, ano: int) -> str | None:
    """'01 Janeiro 2026.pdf', 'Abril16.pdf', 'estatisticas_2012_fev.pdf' -> AAAA-MM-01 (ano da pasta)."""
    n = _norm(nome)
    for i, m in enumerate(MESES):
        if m in n:
            return f"{ano}-{i + 1:02d}-01"
    for ab, i in _ABREV.items():
        if re.search(rf"(?<![A-Z]){ab}(?![A-Z])", n.replace("_", " ")):
            return f"{ano}-{i:02d}-01"
    return None


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    ctx = {"desde": f"{hist[0]:%Y-%m}-01", "ate": f"{hist[1]:%Y-%m}-01"} if hist else {}
    return [_post("pastas", "pasta", "", **ctx)]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    c = pedido.contexto
    if c["tipo"] == "pasta":
        pastas = {int(a): html.unescape(n) for n, a in RX_PASTA.findall(_html(raw))}
        if not pastas:
            raise ErroFonte("Paranaguá: nenhuma pasta anual no documentador")
        if "desde" in c:
            anos = range(int(c["desde"][:4]), int(c["ate"][:4]) + 1)
        else:
            anos = [agora.year - 1, agora.year] if agora.month <= 2 else [agora.year]
        if not any(a in pastas for a in anos):
            raise ErroFonte(f"Paranaguá: pasta 'Estatísticas {max(anos)}' ausente no documentador da APPA "
                            f"(há {min(pastas)}-{max(pastas)}); meses já carregados seguem no BigQuery")
        extra = {k: c[k] for k in ("desde", "ate") if k in c}
        return [_post(f"arquivos_{a}", "arquivo", pastas[a], ano=a, **extra) for a in anos if a in pastas]
    if c["tipo"] == "arquivo":
        arqs = []
        for nome, url in RX_ARQ.findall(_html(raw)):
            nome = html.unescape(nome)
            if RX_EXTENSAO.search(nome):
                continue  # 2012 ainda tem .xls; o PDF do mesmo mês cobre
            arqs.append((mes_do_nome(nome, c["ano"]), nome, html.unescape(url)))
        # Nome sem extensão ("Julho2018", "06 Junho 2025": 7 arquivos de 2018-2025) também é o PDF do
        # mês (texto_pdf confere o %PDF); se o mesmo mês tiver um ".pdf", fica só o ".pdf".
        com_pdf = {a[0] for a in arqs if a[0] and a[1].lower().endswith(".pdf")}
        arqs = [a for a in arqs if a[1].lower().endswith(".pdf") or a[0] not in com_pdf]
        if "desde" in c:
            escolha = [a for a in arqs if a[0] is None or (c["desde"] <= a[0] <= c["ate"] and a[0] not in SEM_RESUMO)]
        else:
            escolha = sorted((a for a in arqs if a[0]), key=lambda a: a[0])[-MESES_DIARIO:]
        # arquivo sem mês no nome: o mês vem do cabeçalho e é conferido contra o recorte e contra os meses
        # que já têm arquivo nomeado (normalizar), para não gravar fora do pedido nem duplicar mês
        nomeados = sorted({a[0] for a in arqs if a[0]})
        recorte = {k: c[k] for k in ("desde", "ate") if k in c}
        return [Pedido(f"estatistica_{ref[:7] if ref else _slug(nome)}", url, PDF_MIME,
                       contexto={"tipo": "pdf", "referencia": ref, "arquivo": nome,
                                 **({} if ref else {"meses_nomeados": nomeados, **recorte})})
                for ref, nome, url in escolha]
    return []


def texto_pdf(raw: bytes) -> tuple[str, list[str]]:
    """(texto da 1ª página com o cabeçalho, linhas do bloco RESUMO POR MERCADORIA)."""
    if not raw.startswith(b"%PDF"):
        raise ErroFonte("Paranaguá: resposta não é PDF")
    import pdfplumber  # extra [pdf] da imagem do coletor
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        cabecalho = ""
        for pg in pdf.pages[:10]:
            t = pg.extract_text() or ""
            cabecalho = cabecalho or t
            ws = pg.extract_words()
            for i, w in enumerate(ws):
                if (w["text"].upper() == "RESUMO" and i + 2 < len(ws)
                        and _norm(ws[i + 1]["text"]) == "POR" and _norm(ws[i + 2]["text"]) == "MERCADORIA"):
                    # recorte dentro da caixa da página (PDFs de 2026 têm origem deslocada)
                    x0, y0, x1, y1 = pg.bbox
                    # 2026: "RESUMO POR NATUREZA" ao lado, na mesma altura -> o quadro termina antes dele
                    direita = [v["x0"] for j, v in enumerate(ws[:-2]) if v["text"].upper() == "RESUMO"
                               and _norm(ws[j + 2]["text"]) == "NATUREZA" and v["x0"] > w["x0"] + 100
                               and abs(v["top"] - w["top"]) < 6]
                    # 2024-2025: quadro "Natureza / Exportação / Importação" colado à direita, com o
                    # cabeçalho na mesma linha de "Mercadoria" -> o resumo termina antes de "Natureza"
                    direita += [v["x0"] for v in ws if _norm(v["text"]) == "NATUREZA"
                                and v["x0"] > w["x0"] + 100 and 0 < v["top"] - w["top"] < 30]
                    x1 = min([x1, *(d - 2 for d in direita)])
                    # borda esquerda = coluna dos rótulos (MILHO/SOJA logo abaixo do título); em 2024
                    # o título fica deslocado à direita e "título - 120" cortava "MILHO" em "HO"
                    rotulos = [v["x0"] for v in ws if _norm(v["text"]) in ("MILHO", "SOJA")
                               and w["top"] < v["top"] < w["top"] + 80 and w["x0"] - 300 < v["x0"] < w["x0"] + 60]
                    esquerda = min(rotulos) - 4 if rotulos else w["x0"] - 120
                    corte = pg.crop((max(x0, esquerda), max(y0, w["top"] - 2), x1, y1))
                    return t, (corte.extract_text() or "").splitlines()
        _diagnostico("sem_resumo", cabecalho.splitlines())
    raise ErroFonte("Paranaguá: layout mudou, bloco RESUMO POR MERCADORIA não encontrado")


def _diagnostico(motivo: str, linhas: list[str], arquivo: str = "") -> None:
    """Layout novo: linhas públicas do PDF no log (stderr -> Cloud Logging) para ajustar o leitor."""
    print(json.dumps({"diagnostico": "porto_paranagua", "motivo": motivo, "arquivo": arquivo,
                      "linhas": [ln[:160] for ln in linhas[:70]]}, ensure_ascii=False), file=sys.stderr)


_RX_MES_ANO = re.compile(r"(?<![A-Z])(" + "|".join(MESES) + r")\W{0,3}(20\d{2}|\d{2})(?!\d)")
# 2017: "ESTATÍSTICA JAN/2017", "MERCADORIA Jan.17 (t)"; só no título ou no cabeçalho do quadro, e só
# quando não há mês por extenso na página ("Atualizado em FEV/2017" no rodapé não decide o mês)
_ABREV_ANO = r"(?:" + "|".join(_ABREV) + r")\W{1,3}(?:20\d{2}|\d{2})(?!\d)"
_RX_TRECHO_ABREV = re.compile(rf"(?:ESTATISTICA|MERCADORIA)((?:\s+{_ABREV_ANO}(?:\s*\(T\))?)+)")
_RX_MES_ABREV_UM = re.compile(r"(" + "|".join(_ABREV) + r")\W{1,3}(20\d{2}|\d{2})(?!\d)")


def referencia_cabecalho(texto: str) -> str | None:
    """Mês da estatística: o mais recente "<MÊS>/<ANO>", "<MÊS> 2026" ou "<Mês>.26(T)" da página.
    Até 2021 o título dizia "ESTATÍSTICA JANEIRO/2021"; em 2026 o título saiu, mas o mês segue nas
    colunas do resumo ("Outubro.25(T) Outubro.26(T)") e nos quadros ("TEUs Outubro 2026")."""
    achados = set()
    t = _norm(texto)
    abrev = [par for trecho in _RX_TRECHO_ABREV.findall(t) for par in _RX_MES_ABREV_UM.findall(trecho)]
    for pares, mes_num in ((_RX_MES_ANO.findall(t), lambda m: MESES.index(m) + 1), (abrev, _ABREV.get)):
        for mes, ano in pares:
            a = int(ano) if len(ano) == 4 else 2000 + int(ano)
            if 2010 <= a <= 2100:
                achados.add((a, mes_num(mes)))
        if achados:
            break
    if not achados:
        return None
    a, m = max(achados)
    return f"{a}-{m:02d}-01"


def _rotulo(txt: str) -> str:
    r = _norm(txt)
    toks = r.split()
    if len(toks) >= 8 and sum(len(t) == 1 for t in toks) * 2 > len(toks):  # letras embaralhadas
        for longo in ROTULOS_LONGOS:
            if _letras(r) == _letras(longo):
                return longo
    for k in sorted({*PRODUTOS, *TOTAIS}, key=len, reverse=True):
        if r == k or r.endswith(" " + k):
            composto = re.search(rf"([A-Z/.]+ D[AEO]S? {re.escape(k)})$", r)
            if composto and composto.group(1) not in PRODUTOS:  # "ÓLEO DE MILHO" não é milho
                return composto.group(1)
            return k
    return re.sub(r"^[^A-Z]+\s+", "", r)  # sobra de coluna vizinha (ex.: "6 ", "% ")


_RX_DIGITOS_SOLTOS = re.compile(r"(?<![\d.,])\d(?: [\d.]{1,2}){3,}(?![\d.])")
# Mesma linha com texto sobreposto em duas linhas da célula (2024-2025): só a ordem das letras muda.
ROTULOS_LONGOS = ("CARGA GERAL (SEM CELULOSE, ACUCAR (SC.) E CONTEINER)",)


def _juntar_digitos(ln: str) -> str:
    """PDF de set/2025 extrai "2 7 . 9 3 2" (um caractere por vez): volta a "27.932". Só junta
    sequência de dígitos/pontos isolados; a soma conferida contra o total publicado pega qualquer erro."""
    def junta(m):
        # dois números colados ("5 8 6 . 8 0 3 3 0 9 . 1 7 5", dez/2024): separa pelo milhar
        return " ".join(re.findall(r"\d{1,3}(?:\.\d{3})*", m.group(0).replace(" ", "")))
    return _RX_DIGITOS_SOLTOS.sub(junta, ln)


def _letras(s: str) -> str:
    return "".join(sorted(c for c in _norm(s) if c.isalnum()))


def ler(cabecalho: str, linhas: list[str], *, referencia: str | None, agora: datetime,
        arquivo: str = "", url: str = "") -> list[dict]:
    # Glifos sobrepostos no título de julho/2017. Exigir repetição uniforme, inclusive dos dígitos.
    titulo = cabecalho.split("\n", 1)[0]
    if titulo.startswith("EEEESSSS") and all(
            len(g) == 4 and len(set(g)) == 1 for g in re.findall(r"\S{1,4}", titulo)):
        cabecalho = re.sub(r"(\S)\1{3}", r"\1", titulo) + cabecalho[len(titulo):]
    ref = referencia_cabecalho(cabecalho + "\n" + "\n".join(linhas))
    if ref is None:
        raise ErroFonte(f"Paranaguá {arquivo}: mês/ano da estatística não encontrado no PDF")
    if referencia and ref != referencia:
        raise ErroFonte(f"Paranaguá: PDF de {ref} no arquivo de {referencia} ({arquivo})")
    if ref > f"{agora:%Y-%m}-01":
        raise ErroFonte(f"Paranaguá: mês futuro {ref}")
    sentido, itens, totais = "exportacao", {}, {}
    tres = any(RX_CAB_3.search(_norm(ln)) for ln in linhas[:6])
    for ln in linhas:
        linha = _juntar_digitos(ln.strip())
        m = (RX_OUTROS.match(linha) or RX_LINHA_3.match(linha)) if tres else RX_LINHA.match(linha)
        if not m:
            continue
        rot = _rotulo(m.group(1))
        if tres and rot == "TOTAL (T)":  # até 2020: "Total (t)" fecha exportação e depois importação
            rot = "TOTAL IMPORTACOES (T)" if "exportacao" in totais else "TOTAL EXPORTACOES (T)"
        if tres:  # mês, acumulado do ano, acumulado do ano anterior
            ant = None
            atual, acum, acum_ant = (_t(x.replace(" ", "")) for x in m.groups()[1:])
        else:
            ant, atual, acum_ant, acum = (_t(x) for x in m.groups()[1:])
        if max(abs(v) for v in (ant, atual, acum_ant, acum) if v is not None) > MAX_LINHA_T:
            raise ErroFonte(f"Paranaguá {ref}: {rot} fora de faixa")
        if rot in TOTAIS:
            if TOTAIS[rot] in totais:  # total repetido (quadro vizinho na extração)
                if totais[TOTAIS[rot]] != (ant, atual, acum_ant, acum):
                    raise ErroFonte(f"Paranaguá {ref}: {rot} repetido com outro valor no RESUMO POR MERCADORIA")
                continue  # mesmo total repetido: ignorado
            totais[TOTAIS[rot]] = (ant, atual, acum_ant, acum)
            if TOTAIS[rot] == "exportacao":
                sentido = "importacao"
            continue
        if sentido in totais:  # linha depois do total de importação: fora do bloco
            continue
        prod = PRODUTOS.get(rot) or _slug(rot)
        if not prod:
            continue
        chave = f"{prod}|{sentido}"
        if chave in itens:
            raise ErroFonte(f"Paranaguá {ref}: {chave} duplicado")
        itens[chave] = (rot, ant, atual, acum_ant, acum)
    for s in ("exportacao", "importacao"):
        if s not in totais:
            continue
        for k, col in ((1, "mês anterior"), (2, "mês"), (4, "acumulado")):
            pub = totais[s][k - 1]
            if pub is None:  # layout de 3 colunas: sem o mesmo mês do ano anterior
                continue
            soma = sum(v[k] for c, v in itens.items() if c.endswith("|" + s))
            if abs(soma - pub) > max(Decimal(10), pub * Decimal("0.0005")):
                raise ErroFonte(f"Paranaguá {ref}: soma de {s} ({col}) {soma} != total {pub}")
    if ({"total", "exportacao", "importacao"} <= set(totais)
            and abs(totais["exportacao"][1] + totais["importacao"][1] - totais["total"][1]) > 10):
        raise ErroFonte(f"Paranaguá {ref}: exportação + importação != total geral")
    for s, v in totais.items():
        itens[f"total|{s}"] = ("TOTAL", *v)
    faltam = OBRIGATORIOS - set(itens)
    if faltam:
        raise ErroFonte(f"Paranaguá {ref}: layout mudou, faltam {sorted(faltam)}")
    regs = []
    for chave, (rot, ant, atual, acum_ant, acum) in sorted(itens.items()):
        prod, sentido = chave.split("|")
        regs.append(obs(fonte="porto_paranagua", serie="porto_paranagua.movimento_mensal",
                        entidade=chave, referencia=ref, valor=atual, unidade="t", natureza="OBSERVADO",
                        extra={"produto": prod, "sentido": sentido, "rotulo_pdf": rot,
                               **({} if ant is None else {"mesmo_mes_ano_anterior": str(ant)}),
                               "acumulado_ano": str(acum),
                               "acumulado_ano_anterior": str(acum_ant), "portos": "Paranaguá e Antonina",
                               "arquivo": arquivo, "url": url, "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] != "pdf":
        return []
    cab, linhas = texto_pdf(raw)
    c = pedido.contexto
    try:
        regs = ler(cab, linhas, referencia=c.get("referencia"), agora=agora,
                   arquivo=c.get("arquivo", ""), url=pedido.url)
        if c.get("referencia") is None and regs:
            ref = regs[0]["referencia"]
            if ref in c.get("meses_nomeados", ()):
                _diagnostico("mes_repetido", [f"{c.get('arquivo', '')} = {ref}, que já tem arquivo próprio"])
                return []  # o arquivo nomeado do mês é a fonte daquele mês
            if ref in SEM_RESUMO:
                raise ErroFonte(f"Paranaguá: {c.get('arquivo', '')} é de {ref}, mês sem RESUMO conhecido")
            if not c.get("desde", ref) <= ref <= c.get("ate", ref):
                _diagnostico("fora_do_recorte", [f"{c.get('arquivo', '')} = {ref}, fora de "
                                                 f"{c.get('desde')}..{c.get('ate')}"])
                return []  # pertence a outra carga; não grava fora do pedido nem derruba esta
        return regs
    except ErroFonte:
        _diagnostico("leitura", cab.splitlines()[:8] + linhas, pedido.contexto.get("arquivo", ""))
        raise
