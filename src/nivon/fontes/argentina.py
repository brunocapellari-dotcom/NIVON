"""Argentina: avance de siembra/cosecha nacional pelo Informe Semanal oficial do MAGyP
(Ministerio de Economía, Secretaría de Agricultura - Estimaciones Agrícolas).

Substitui a Bolsa de Cereales de Buenos Aires (403 a coletores identificados; não contornado).
Fluxo: página de informes -> PDF "Informe Semanal al dd_mm_aaaa.pdf" mais recente -> tabelas
"AVANCE DE LA SIEMBRA/COSECHA DE <CULTURA>" -> linha "TOTAL PAÍS <campanha>".
Desde 17/12/2026 também lê as linhas de província com subtotal (Buenos Aires, Córdoba, Entre Ríos, La Pampa,
Santa Fe: "<PROVÍNCIA> 26/27 área %...") e, em cada subtotal e no TOTAL PAÍS, a linha seguinte da campanha
anterior ("25/26 área %..."), que vira `mesma_semana_ano_anterior`/`semanas_anterior`. Províncias só com
linhas de delegação (1ª/2ª, células vazias ambíguas) não entram: não se soma nem se chuta.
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
SERIES = frozenset({"argentina.progresso_ar", "argentina.progresso_provincia"})
INDICE = "https://www.magyp.gob.ar/sitio/areas/estimaciones/estimaciones/informes/"
RX_PDF = re.compile(r'href="([^"]*/_archivos/estimaciones/[^"]*Informe Semanal al (\d{2})_(\d{2})_(\d{4})\.pdf)"', re.I)
RX_TITULO = re.compile(r"AVANCE DE LA (SIEMBRA|COSECHA) DE ([A-Z ]+?)(?: \(CONT\))?(?:\s+\d{1,3})?\s*$")
RX_DATAS = re.compile(r"^\s*(?:AREA|ÁREA)?\s*((?:\d{2}/\d{2}\s+){5}\d{2}/\d{2})")
# 6 percentuais seguidos; cada um termina em espaço/fim de linha (célula em branco não puxa o começo da coluna
# de área seguinte, ex. "12.350" -> "12")
_PCT = r"\d{1,3}(?:,\d+)?"
_SEIS = rf"((?:{_PCT}\s+){{5}}{_PCT})(?=\s|$)"
RX_TOTAL = re.compile(rf"TOTAL PA[IÍ]S\s+(\d{{2}}/\d{{2}})\s+([\d.]+)\s+{_SEIS}")
# subtotal de província (texto já sem acento): nome em maiúsculas + campanha + área + 6 semanas
RX_PROV = re.compile(rf"^\s*([A-Z][A-Z .]*[A-Z])\s+(\d{{2}}/\d{{2}})\s+([\d.]+)\s+{_SEIS}")
# linha da campanha anterior logo abaixo de um subtotal/TOTAL PAÍS
RX_ANT = re.compile(rf"^\s*(\d{{2}}/\d{{2}})\s+([\d.]+)\s+{_SEIS}")
# só províncias de verdade viram série (rótulo de subtipo/subtotal em maiúsculas não vira "província")
PROVINCIAS = frozenset({"BUENOS AIRES", "CATAMARCA", "CHACO", "CHUBUT", "CORDOBA", "CORRIENTES", "ENTRE RIOS",
                        "FORMOSA", "JUJUY", "LA PAMPA", "LA RIOJA", "MENDOZA", "MISIONES", "NEUQUEN", "RIO NEGRO",
                        "SALTA", "SAN JUAN", "SAN LUIS", "SANTA CRUZ", "SANTA FE", "SANTIAGO DEL ESTERO",
                        "STGO. ESTERO", "TIERRA DEL FUEGO", "TUCUMAN"})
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


def _pcts(txt: str, cultura: str) -> list[Decimal]:
    pcts = [_num(x) for x in txt.split()]
    if any(p is None or not Decimal(0) <= p <= Decimal(100) for p in pcts):
        raise ErroFonte(f"MAGyP {cultura}: percentual inválido {txt}")
    return pcts


def _campanha_menos_um(c: str) -> str | None:
    try:
        a, b = (int(x) for x in c.split("/"))
    except ValueError:
        return None
    return f"{(a - 1) % 100:02d}/{(b - 1) % 100:02d}"


def _campanha_anterior(reg: dict, m: re.Match, datas: list[str], cultura: str) -> None:
    """Completa o registro (TOTAL PAÍS ou província) com a linha da campanha anterior (só a imediatamente
    anterior, ex. 25/26 para 26/27; percentual fora de 0-100 deixa o campo ausente, sem derrubar a coleta)."""
    if m.group(1) != _campanha_menos_um(reg["campos"]["campanha"]):
        return
    try:
        pcts = _pcts(m.group(3), cultura)
    except ErroFonte:
        return
    reg["campos"].update({"campanha_anterior": m.group(1), "area_ha_anterior": str(_num(m.group(2))),
                          "semanas_anterior": dict(zip(datas, map(str, pcts))),
                          "mesma_semana_ano_anterior": str(pcts[-1])})


def ler_texto(paginas: list[str], data_informe: date, agora: datetime) -> list[dict]:
    regs, vistos = [], set()
    cultura = operacao = datas = None
    pendente = None  # registro que espera a linha da campanha anterior (linha seguinte)
    for texto in paginas:
        for linha in texto.splitlines():
            t = _sem_acento(linha.strip())
            if pendente is not None:
                if not t or t.isdigit():  # linha vazia ou número de página entre o subtotal e a campanha anterior
                    continue
                reg, pendente = pendente, None
                if m := RX_ANT.search(t):
                    _campanha_anterior(reg, m, datas, cultura)
                    continue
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
            mp = None if m else RX_PROV.search(t)
            if not ((m or mp) and cultura and datas):
                continue
            dia, mes = map(int, datas[-1].split("/"))
            ref = date(data_informe.year - (1 if mes > data_informe.month else 0), mes, dia)
            if ref != data_informe:
                raise ErroFonte(f"MAGyP {cultura}: última coluna {ref} difere do informe {data_informe}")
            if mp:
                prov = " ".join(mp.group(1).split())
                chave = (cultura, operacao, prov)
                if prov not in PROVINCIAS or chave in vistos:
                    continue
                try:
                    pcts = _pcts(mp.group(4), cultura)
                except ErroFonte:
                    continue  # linha de província ambígua: fica ausente, não derruba o total do país
                vistos.add(chave)
                pendente = obs(fonte="argentina", serie="argentina.progresso_provincia",
                               entidade=f"{cultura}|{operacao}|{prov}", referencia=ref, valor=pcts[-1], unidade="%",
                               publicacao=data_informe,
                               extra={"campanha": mp.group(2), "area_ha": str(_num(mp.group(3))), "provincia": prov,
                                      "semanas": dict(zip(datas, map(str, pcts))),
                                      "fonte": "MAGyP Estimaciones Agrícolas - Informe Semanal",
                                      "data_coleta": agora.isoformat()})
                regs.append(pendente)
                continue
            pcts = _pcts(m.group(3), cultura)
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
            pendente = regs[-1]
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
