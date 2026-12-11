"""Argentina: avance de siembra/cosecha nacional pelo Informe Semanal oficial do MAGyP
(Ministerio de Economía, Secretaría de Agricultura - Estimaciones Agrícolas).

Substitui a Bolsa de Cereales de Buenos Aires (403 a coletores identificados; não contornado).
Fluxo: página de informes -> PDF "Informe Semanal al dd_mm_aaaa.pdf" mais recente -> tabelas
"AVANCE DE LA SIEMBRA/COSECHA DE <CULTURA>" -> linha "TOTAL PAÍS <campanha>".
Referência = última data de coluna da tabela (data do informe). OBSERVADO (levantamento
oficial das delegações). Linha ausente/ambígua = ErroFonte, nunca chute.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "argentina"
DATASET = "MAGYP_ESTIMACIONES_SEMANAL"
HOSTS = frozenset({"www.magyp.gob.ar"})
SERIES = frozenset({"argentina.progresso_ar"})
INDICE = "https://www.magyp.gob.ar/sitio/areas/estimaciones/estimaciones/informes/"
RX_PDF = re.compile(r'href="([^"]*/_archivos/estimaciones/[^"]*Informe Semanal al (\d{2})_(\d{2})_(\d{4})\.pdf)"', re.I)
RX_TITULO = re.compile(r"AVANCE DE LA (SIEMBRA|COSECHA) DE ([A-Z ]+?)(?: \(CONT\))?(?:\s+\d{1,3})?\s*$")
RX_DATAS = re.compile(r"^\s*(?:AREA|ÁREA)?\s*((?:\d{2}/\d{2}\s+){5}\d{2}/\d{2})")
RX_TOTAL = re.compile(r"TOTAL PA[IÍ]S\s+(\d{2}/\d{2})\s+([\d.]+)\s+((?:[\d,]+\s+){5}[\d,]+)")
CULTURAS = {"SOJA": "soja", "MAIZ": "milho", "TRIGO": "trigo", "GIRASOL": "girassol", "SORGO": "sorgo",
            "ALGODON": "algodao", "ARROZ": "arroz", "MANI": "amendoim"}
PAGINAS_MAX = 60


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).upper()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("indice", INDICE, ("text/html",), contexto={"tipo": "indice"})]


def escolher_pdf(html: str, agora: datetime) -> tuple[str, date] | None:
    melhor = None
    for href, d, m, a in RX_PDF.findall(html):
        quando = date(int(a), int(m), int(d))
        if quando > agora.date():
            continue
        u = urlsplit(urljoin(INDICE, href))
        url = urlunsplit((u.scheme, u.netloc, quote(u.path), "", ""))
        if melhor is None or quando > melhor[1]:
            melhor = (url, quando)
    return melhor


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto["tipo"] != "indice":
        return []
    e = escolher_pdf(raw.decode("utf-8", errors="replace"), agora)
    if e is None:
        raise ErroFonte("MAGyP: nenhum Informe Semanal no índice")
    return [Pedido("informe_semanal", e[0], ("application/pdf",),
                   contexto={"tipo": "pdf", "data_informe": e[1].isoformat()})]


def _num(s: str) -> Decimal | None:
    return decimal(s, decimal_br=True)


def ler_texto(paginas: list[str], data_informe: date, agora: datetime) -> list[dict]:
    regs, vistos = [], set()
    cultura = operacao = datas = None
    for texto in paginas:
        for linha in texto.splitlines():
            t = _sem_acento(linha.strip())
            m = RX_TITULO.search(t)
            if m:
                novo = (m.group(1).lower(), CULTURAS.get(m.group(2).strip()))
                if novo != (operacao, cultura):
                    operacao, cultura, datas = novo[0], novo[1], None
                continue
            m = RX_DATAS.search(linha)
            if m and cultura:
                datas = m.group(1).split()
                continue
            m = RX_TOTAL.search(t)
            if not (m and cultura and datas):
                continue
            pcts = [_num(x) for x in m.group(3).split()]
            dia, mes = map(int, datas[-1].split("/"))
            ref = date(data_informe.year - (1 if mes > data_informe.month else 0), mes, dia)
            if ref != data_informe:
                raise ErroFonte(f"MAGyP {cultura}: última coluna {ref} difere do informe {data_informe}")
            if any(p is None or not Decimal(0) <= p <= Decimal(100) for p in pcts):
                raise ErroFonte(f"MAGyP {cultura}: percentual inválido {m.group(3)}")
            chave = (cultura, operacao)
            if chave in vistos:
                continue  # linha de subtipo (ex.: arroz LA) já coberta pela linha da campanha
            vistos.add(chave)
            regs.append(obs(fonte="argentina", serie="argentina.progresso_ar", entidade=f"{cultura}|{operacao}",
                            referencia=ref, valor=pcts[-1], unidade="%", publicacao=data_informe,
                            extra={"campanha": m.group(1), "area_ha": str(_num(m.group(2))),
                                   "semanas": dict(zip(datas, map(str, pcts))),
                                   "fonte": "MAGyP Estimaciones Agrícolas - Informe Semanal",
                                   "data_coleta": agora.isoformat()}))
    if not any(r["campos"]["entidade"].startswith("soja|") for r in regs):
        raise ErroFonte("MAGyP: tabela de soja não encontrada (layout mudou?)")
    return regs


def _paginas_pdf(raw: bytes) -> list[str]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ErroFonte("pypdf ausente (instalar extra pdf)") from exc
    r = PdfReader(io.BytesIO(raw))
    if len(r.pages) > PAGINAS_MAX:
        raise ErroFonte(f"MAGyP: PDF com {len(r.pages)} páginas (limite {PAGINAS_MAX})")
    return [p.extract_text(extraction_mode="layout") or "" for p in r.pages]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] != "pdf":
        return []
    return ler_texto(_paginas_pdf(raw), date.fromisoformat(pedido.contexto["data_informe"]), agora)
