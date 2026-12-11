"""IMEA Boletim Semanal (soja e milho): prêmio portuário de Santos, dia a dia, da tabela "DIÁRIO".

O IMEA não publica o prêmio na API pública (nivon.fontes.imea) e a planilha de indicadores diários
exige login (não usada). O Boletim Semanal é PDF público (lista da API do site com IsPublico=true,
sem login): a tabela DIÁRIO traz segunda a sexta da semana anterior, com a linha
"Prêmio portuário - Santos" (fonte original Esalq): soja em ₵US$/bu, milho em US$/bu.

Fluxo: lista de arquivos da cadeia (API do site) -> boletim semanal mais recente marcado como
público -> PDF (link assinado do armazenamento do IMEA) -> tabela lida pela POSIÇÃO das colunas.
Datas: o cabeçalho traz uma data por dia útil; o IMEA já publicou data com erro de digitação
(02/03/2026 numa quarta de dezembro). A semana é ancorada na segunda-feira e cada coluna é
segunda + n dias; a coluna cujo texto diverge disso fica marcada `data_corrigida`. Menos de 3
datas coerentes, linha ausente, unidade diferente ou valor fora de faixa = ErroFonte, nunca chute.
Uso autorizado do IMEA por decisão do Bruno em 03/12/2026 (config/fontes.yaml).
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "imea_boletim"
DATASET = "IMEA_BOLETIM_SEMANAL"
HOSTS = frozenset({"api1.imea.com.br", "bucket-xiruexterno-2.s3.sa-east-1.amazonaws.com"})
SERIES = frozenset({"imea.premio_santos_soja", "imea.premio_santos_milho"})
LISTA = ("https://api1.imea.com.br/api/arquivo?cadeia={c}&tipo=809881640863047681&page=1&pageSize=8"
         "&nome=&sort=1")
# cadeia -> (id na API, nome do boletim, série, unidade publicada, unidade da série, faixa)
CADEIAS = {
    "soja": ("4", "BOLETIM SEMANAL - SOJA", "imea.premio_santos_soja", "₵US$/BU", "US¢/bu",
             (Decimal(-300), Decimal(500))),
    "milho": ("3", "BOLETIM SEMANAL - MILHO", "imea.premio_santos_milho", "US$/BU", "US$/bu",
              (Decimal(-3), Decimal(5))),
}
RX_DATA = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
RX_NUM = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}$")
TOLERANCIA_X = 30  # pt entre o centro do número e o centro da data da coluna


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))
    return " ".join(s.split()).upper()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(f"lista_{n}", LISTA.format(c=c[0]), ("application/json",), contexto={"tipo": "lista", "cadeia": n})
            for n, c in CADEIAS.items()]


def escolher(lista: dict, cadeia: str) -> dict:
    """Boletim semanal mais recente, público e liberado (a API ordena do mais novo para o mais antigo)."""
    nome = CADEIAS[cadeia][1]
    itens = [r for r in (lista.get("Result") or []) if isinstance(r, dict)
             and _norm(r.get("Nome")) == nome and r.get("IsPublico") is True and r.get("Liberado") is True
             and str(r.get("MimeType")) == "application/pdf" and str(r.get("Path", "")).startswith("https://")]
    if not itens:
        raise ErroFonte(f"IMEA {cadeia}: nenhum boletim semanal público na lista")
    return max(itens, key=lambda r: str(r.get("Data")))


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto["tipo"] != "lista":
        return []
    cadeia = pedido.contexto["cadeia"]
    r = escolher(json.loads(raw), cadeia)
    return [Pedido(f"pdf_{cadeia}", r["Path"], ("application/pdf", "application/octet-stream", "binary/octet-stream"),
                   contexto={"tipo": "pdf", "cadeia": cadeia, "publicacao": str(r.get("Data"))[:10],
                             "url_publica": r.get("UrlCompleto"), "id_arquivo": r.get("Id")})]


def _linhas(palavras: list[dict]) -> list[list[dict]]:
    linhas: list[list[dict]] = []
    for w in sorted(palavras, key=lambda w: (round(w["top"]), w["x0"])):
        if linhas and abs(linhas[-1][0]["top"] - w["top"]) <= 3:
            linhas[-1].append(w)
        else:
            linhas.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in linhas]


def ler_tabela(palavras: list[dict], cadeia: str) -> list[tuple[date, Decimal, bool]]:
    """(dia, prêmio, data_corrigida) da linha "Prêmio portuário - Santos" da tabela DIÁRIO."""
    _, _, _, un_pub, _, (lo, hi) = CADEIAS[cadeia]
    linhas = _linhas(palavras)
    cab = None
    for ln in linhas:
        datas = [(w, RX_DATA.match(w["text"])) for w in ln]
        datas = [(w, m) for w, m in datas if m]
        if len(datas) >= 4:
            cab = datas
            break
    if not cab:
        raise ErroFonte(f"IMEA {cadeia}: cabeçalho de datas da tabela DIÁRIO não encontrado")
    lidas = []
    for w, m in cab:
        try:
            lidas.append(date(int(m[3]), int(m[2]), int(m[1])))
        except ValueError:
            lidas.append(None)
    # âncora: segunda-feira coerente com o maior número de colunas
    candidatas = {d - timedelta(days=i) for i, d in enumerate(lidas) if d}
    seg = max((c for c in candidatas if c.weekday() == 0),
              key=lambda c: sum(1 for i, d in enumerate(lidas) if d == c + timedelta(days=i)), default=None)
    if seg is None or sum(1 for i, d in enumerate(lidas) if d == seg + timedelta(days=i)) < 3:
        raise ErroFonte(f"IMEA {cadeia}: datas do cabeçalho incoerentes {[w['text'] for w, _ in cab]}")
    colunas = [((w["x0"] + w["x1"]) / 2, seg + timedelta(days=i), lidas[i] != seg + timedelta(days=i))
               for i, (w, _) in enumerate(cab)]

    alvo = None
    for ln in linhas:
        texto = _norm(" ".join(w["text"] for w in ln))
        if texto.startswith("PREMIO PORTUARIO - SANTOS"):
            alvo = ln
            break
    if alvo is None:
        raise ErroFonte(f"IMEA {cadeia}: linha 'Prêmio portuário - Santos' não encontrada")
    if un_pub not in _norm(" ".join(w["text"] for w in alvo)).replace(" ", ""):
        raise ErroFonte(f"IMEA {cadeia}: unidade do prêmio diferente de {un_pub}")
    out = []
    for w in alvo:
        if not RX_NUM.match(w["text"]):
            continue
        cx = (w["x0"] + w["x1"]) / 2
        col = min(colunas, key=lambda c: abs(c[0] - cx))
        if abs(col[0] - cx) > TOLERANCIA_X:
            raise ErroFonte(f"IMEA {cadeia}: número {w['text']} fora das colunas de data")
        v = decimal(w["text"], decimal_br=True)
        if not lo <= v <= hi:
            raise ErroFonte(f"IMEA {cadeia}: prêmio fora de faixa {v}")
        out.append((col[1], v, col[2]))
    if not out:
        raise ErroFonte(f"IMEA {cadeia}: linha do prêmio sem valores")
    if len({d for d, _, _ in out}) != len(out):
        raise ErroFonte(f"IMEA {cadeia}: dois valores na mesma coluna")
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] == "lista":
        escolher(json.loads(raw), pedido.contexto["cadeia"])  # valida; o PDF vem em `seguintes`
        return []
    import pdfplumber
    cadeia = pedido.contexto["cadeia"]
    _, _, serie, _, unidade, _ = CADEIAS[cadeia]
    if not raw.startswith(b"%PDF"):
        raise ErroFonte(f"IMEA {cadeia}: resposta não é PDF")
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        valores = None
        for p in pdf.pages:
            palavras = p.extract_words()
            if any(_norm(w["text"]) == "PORTUARIO" for w in palavras):
                valores = ler_tabela(palavras, cadeia)
                break
    if valores is None:
        raise ErroFonte(f"IMEA {cadeia}: tabela com o prêmio não encontrada no PDF")
    hoje = agora.date()
    regs = []
    for dia, v, corrigida in valores:
        if dia > hoje:
            raise ErroFonte(f"IMEA {cadeia}: data futura {dia}")
        regs.append(obs(fonte="imea", serie=serie, entidade="santos", referencia=dia, valor=v, unidade=unidade,
                        extra={"fonte_original": "Esalq (via IMEA Boletim Semanal)", "data_corrigida": corrigida,
                               "publicacao": pedido.contexto.get("publicacao"),
                               "url": pedido.contexto.get("url_publica"), "data_coleta": agora.isoformat()}))
    return regs
