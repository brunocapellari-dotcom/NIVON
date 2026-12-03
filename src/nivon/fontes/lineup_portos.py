"""Line-up nos portos (páginas oficiais da autoridade portuária), por fluxo e produto.

Produtos do boletim:
  exportação  soja, milho, farelo de soja, DDG/DDGS (farelo de milho), açúcar
  importação  fertilizantes (ureia, KCl, MAP/DAP, sulfato/nitrato de amônio, NPK...) e diesel
Fila = navios ainda não atracados:
  Santos (SPA, "navios esperados")      -> Operaç EMB = exportação, DESC = importação
  Paranaguá (APPA, line-up retroativo)  -> seções PROGRAMADOS, AO LARGO e ESPERADOS, Sentido Exp/Imp
Diesel só conta na importação (embarque de diesel em Santos é cabotagem/redistribuição).
Por porto, fluxo e produto: nº de navios, toneladas previstas e espera média (dias desde a
chegada à barra, só navios que já chegaram). Agregados calculados aqui -> INFERIDO.
Fila vazia é dado (0 navios); página sem as tabelas esperadas é falha (fail-closed).

Indisponíveis em 2026-12 (não contornados, ficam fora dos pedidos até voltarem):
  Itaqui (EMAP)            "A consulta de navios voltará em breve" (portodoitaqui.com.br)
  Vila do Conde/Santarém   site da CDP em página temporária; programação de navios retirada
  Rio Grande (Portos RS)   relatório exige sessão do Portoweb e redireciona para HTTP sem TLS
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs
from nivon.fontes.html_tabelas import chave, registros, tabelas

NOME = "portos"
DATASET = "LINEUP_PORTOS_GRAOS_INSUMOS"
SP = ZoneInfo("America/Sao_Paulo")
URLS = {
    "santos": ("https://www.portodesantos.com.br/informacoes-operacionais/operacoes-portuarias/"
               "navegacao-e-movimento-de-navios/navios-esperados-carga/"),
    "paranagua": "https://www.appaweb.appa.pr.gov.br/appaweb/pesquisa.aspx?WCI=relLineUpRetroativo",
}
HOSTS = frozenset({"www.portodesantos.com.br", "www.appaweb.appa.pr.gov.br"})
INDISPONIVEIS = ("itaqui", "vila_do_conde", "santarem", "rio_grande")
PRODUTOS = {"exportacao": ("soja", "milho", "farelo_soja", "ddgs", "acucar"), "importacao": ("fertilizantes", "diesel")}
_FERT_SIGLAS = {"ureia", "map", "dap", "kcl", "npk", "tsp", "ssp", "superfosfato", "adubo", "adubos"}
SECOES_APPA = {"PROGRAMADOS", "AO LARGO", "ESPERADOS"}
TONS_MAX = Decimal("400000")
ESPERA_MAX_DIAS = 90  # chegada mais antiga que isso é registro esquecido na página, não fila


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(p, u, ("text/html",), contexto={"porto": p}) for p, u in URLS.items()]


def produto(mercadoria: str, fluxo: str) -> str | None:
    """Classifica pela palavra inteira (evita BIODIESEL -> diesel; FARELO DE MILHO vai para ddgs)."""
    t = set(chave(mercadoria).split("_"))
    if fluxo == "exportacao":
        if "soja" in t and "farelo" in t:
            return "farelo_soja"
        if "soja" in t and not t & {"oleo", "farelo"}:
            return "soja"
        if t & {"ddg", "ddgs"} or ("milho" in t and "farelo" in t):
            return "ddgs"  # DDG/DDGS e farelo de milho
        if "milho" in t:
            return "milho"
        if t & {"acucar", "acucares"}:
            return "acucar"
        return None
    if fluxo == "importacao":
        if "diesel" in t:
            return "diesel"
        if (t & _FERT_SIGLAS or any(x.startswith("fertiliz") or x.startswith("fosfat") for x in t)
                or (t & {"cloreto", "cloretos"} and "potassio" in t)
                or (t & {"sulfato", "nitrato"} and "amonio" in t)):
            return "fertilizantes"
    return None


def _data(texto: str) -> datetime | None:
    t = (texto or "").strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, fmt).replace(tzinfo=SP)
        except ValueError:
            continue
    return None


def _toneladas(texto: str) -> Decimal | None:
    t = (texto or "").replace("Tons.", "").strip()
    if not t or "Movs" in t:
        return None
    v = decimal(t, decimal_br="," in t or t.count(".") > 1)
    if v is not None and not Decimal(0) <= v <= TONS_MAX:
        raise ErroFonte(f"tonelagem fora da faixa: {texto!r}")
    return v


def _navios_santos(html: str) -> list[dict]:
    exig = {"navio_ship", "cheg_arrival_d_m_y", "operac_operat", "mercadoria_goods", "peso_weight"}
    out, achou = [], False
    for t in tabelas(html):
        regs = registros(t, exig)
        if not regs and not any(exig <= {chave(c) for c in l} for l in t.linhas):
            continue
        achou = True
        for r in regs:
            fluxo = {"EMB": "exportacao", "DESC": "importacao"}.get(r["operac_operat"].strip().upper())
            if fluxo is None:
                continue  # "EMB DESC" junta mercadorias/pesos de operações distintas: não separável
            out.append({"navio": r["navio_ship"], "fluxo": fluxo, "mercadoria": r["mercadoria_goods"],
                        "toneladas": _toneladas(r["peso_weight"]), "chegada": _data(r["cheg_arrival_d_m_y"]),
                        "situacao": "esperado"})
    if not achou:
        raise ErroFonte("Santos: tabela de navios esperados não encontrada")
    return out


def _navios_appa(html: str) -> list[dict]:
    exig = {"embarcacao", "sentido", "mercadoria", "previsto"}
    out, secoes = [], set()
    for t in tabelas(html):
        if not t.linhas or len(t.linhas[0]) != 1:
            continue
        secao = t.linhas[0][0].strip().upper()
        if secao not in SECOES_APPA:
            continue
        secoes.add(secao)
        for r in registros(t, exig):
            fluxo = {"exp": "exportacao", "imp": "importacao"}.get(r["sentido"].strip().lower())
            if fluxo is None or not r["embarcacao"]:
                continue  # "Imp/Exp" = contêineres, fora do boletim
            out.append({"navio": r["embarcacao"], "fluxo": fluxo, "mercadoria": r["mercadoria"],
                        "toneladas": _toneladas(r["previsto"]), "chegada": _data(r.get("chegada", "")),
                        "situacao": secao.lower()})
    if secoes != SECOES_APPA:
        raise ErroFonte(f"APPA: seções ausentes {sorted(SECOES_APPA - secoes)}")
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    porto = pedido.contexto["porto"]
    html = raw.decode("utf-8", errors="replace")
    navios = _navios_santos(html) if porto == "santos" else _navios_appa(html)
    agora_sp = agora.astimezone(SP)
    ref = agora_sp.date()
    grupos: dict[tuple[str, str], list[dict]] = {(f, p): [] for f, ps in PRODUTOS.items() for p in ps}
    for n in navios:
        p = produto(n["mercadoria"], n["fluxo"])
        if p:
            grupos[(n["fluxo"], p)].append(n)
    regs = []
    for (fluxo, prod), ns in grupos.items():
        tons = [n["toneladas"] for n in ns if n["toneladas"] is not None]
        esperas = [Decimal((agora_sp - n["chegada"]).total_seconds()) / 86400
                   for n in ns if n["chegada"] and n["chegada"] <= agora_sp]
        esperas = [e for e in esperas if e <= ESPERA_MAX_DIAS]
        extra = {"porto": porto, "fluxo": fluxo, "produto": prod, "data_coleta": agora.isoformat(),
                 "mercadorias": sorted({n["mercadoria"][:60] for n in ns}),
                 "navios_com_peso": len(tons), "navios_chegados": len(esperas),
                 "situacoes": sorted({n["situacao"] for n in ns}),
                 "metodo": "fila não atracada na página oficial",
                 "conteudo": "UNTRUSTED_EXTERNAL"}
        ent = f"{porto}|{fluxo}|{prod}"
        regs.append(obs(fonte="portos", serie="portos.navios", entidade=ent, referencia=ref,
                        valor=len(ns), unidade="navios", natureza="INFERIDO", extra=extra))
        regs.append(obs(fonte="portos", serie="portos.tonelagem", entidade=ent, referencia=ref,
                        valor=sum(tons) if tons else (0 if not ns else None), unidade="t",
                        natureza="INFERIDO", extra=extra))
        regs.append(obs(fonte="portos", serie="portos.espera_media", entidade=ent, referencia=ref,
                        valor=(sum(esperas) / len(esperas)).quantize(Decimal("0.1")) if esperas else None,
                        unidade="dias", natureza="INFERIDO", extra=extra))
    return regs
