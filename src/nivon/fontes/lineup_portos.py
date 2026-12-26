"""Line-up nos portos, por fluxo e produto.

Produtos do boletim:
  exportação  soja, milho, farelo de soja, DDG/DDGS (farelo de milho), açúcar
  importação  fertilizantes (ureia, KCl, MAP/DAP, sulfato/nitrato de amônio, NPK...) e diesel
Fila = navios ainda não atracados.

Fontes oficiais (autoridade portuária) -> séries portos.*:
  Santos (SPA, "navios esperados")      -> Operaç EMB = exportação, DESC = importação
  Paranaguá (APPA, line-up retroativo)  -> seções PROGRAMADOS, AO LARGO e ESPERADOS, Sentido Exp/Imp
  São Francisco do Sul (APSFS, PDF "Programação de Navios", URL fixa) -> seções Fundeados
                                           Internamente, Fundeados na Barra e Anunciados; Movimentação
                                           CARGA/DESCARGA; atracados e desatracados ficam fora. PDF com
                                           "Atualizado dia" há mais de 7 dias = desatualizado.
  Itaqui (EMAP, PDF "Mapa de Atracação") -> link "Mapa de Atracação" da página inicial do porto (o nome
                                           do arquivo muda a cada edição). Fila = FUNDEADO e ESPERADO;
                                           Operação C = exportação, D = importação (vazia = pelo produto);
                                           ETA/NOR vale como chegada só para FUNDEADO; navio com outra
                                           linha ATRACADO sai da fila. PDF com data de mais de
                                           ITAQUI_FRESCOR_DIAS dias = desatualizado.
Fonte de agência marítima (terceiro, uso interno) -> séries portos_agencia.*, nunca misturadas:
  Vila do Conde (complexo de Barcarena: berços públicos TGS da CDP e TUPs Hidrovias, Unitapajós,
  TGPM, Mega Logística), Santarém e Itacoatiara (Serveporto, line-up público; Itacoatiara vem da página
  de Manaus, só as linhas dos terminais de Itacoatiara, fluxo pelo produto). Data de atracação anterior à
  chegada é erro de digitação da agência: o navio só fica na fila se a chegada ainda for futura. Linhas de Outeiro (Belém) que
  aparecem na página de Vila do Conde viram o porto "outeiro". OPERATION LOADING/DISCHARGE; vazio =
  fluxo inferido pelo produto (grãos/açúcar = exportação; fertilizante/diesel = importação).
  Não atracado = BERTHING ainda no futuro. Line-up sem nenhuma data nos últimos 30 dias é tratado
  como desatualizado (consulta_disponivel = 0), nunca como fila vazia.
Carga mista gasolina/diesel conta o navio, mas não a tonelagem (o diesel não é separável).
Diesel só conta na importação (embarque de diesel em Santos é cabotagem/redistribuição).
Por porto, fluxo e produto: nº de navios, toneladas previstas e espera média (dias desde a
chegada à barra, só navios que já chegaram). Agregados calculados aqui -> INFERIDO.
Fila vazia é dado (0 navios); página sem as tabelas esperadas é falha (fail-closed).

Sem fonte utilizável em 2026-12 (não contornadas):
  CDP oficial (Vila do Conde/Santarém)  site em página temporária; consulta pública do SCAP aponta para
                                        IP em HTTP sem TLS (fora da política de transporte)
  Itaqui por agência                    Serveporto São Luís parada em 2017; APEM só lista atracados sem carga
  Vila do Conde oficial                 cdpport (relLineUp_008) só abre Santarém, Belém, Miramar e Outeiro;
                                        o resto do sistema exige login; portal novo cdp.com.br sem dados
  Agregadores                           DadoAgro (Cloudflare anti-robô: só com autorização), Seachios (termos
                                        proíbem extração), Intersec (sem carga/tonelagem), PORT2040 (lista fixa
                                        no código da página, não é dado)
  Rio Grande (Portos RS)                Portoweb rebaixa todo acesso HTTPS para HTTP (301), inclusive o
                                        usuário público; terminais e praticagem sem line-up público
"""
from __future__ import annotations

import html as html_mod
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs
from nivon.fontes.html_tabelas import chave, registros, tabelas

NOME = "portos"
DATASET = "LINEUP_PORTOS_GRAOS_INSUMOS"
SP = ZoneInfo("America/Sao_Paulo")
# porto -> (url, origem)
URLS = {
    "santos": ("https://www.portodesantos.com.br/informacoes-operacionais/operacoes-portuarias/"
               "navegacao-e-movimento-de-navios/navios-esperados-carga/", "oficial"),
    "paranagua": ("https://www.appaweb.appa.pr.gov.br/appaweb/pesquisa.aspx?WCI=relLineUpRetroativo", "oficial"),
    # página inicial: o link "Mapa de Atracação" aponta para o PDF da edição atual
    "itaqui": ("https://www.portodoitaqui.com.br/home", "oficial"),
    "sao_francisco_do_sul": ("https://www.portosaofrancisco.com.br/public/uploads/pdfs/lineup.pdf", "oficial"),
    "vila_do_conde": ("https://serveporto.com.br/atuacao/vila-do-conde-pa/", "agencia"),
    # line-up oficial da CDP (sistema cdpport, unidade Santarém = 6): inclui o terminal da Cargill
    "santarem": ("https://cdpport.cdp.com.br/cdpport/pesquisa.aspx?WCI=relLineUp_008&Mv=Link&sqlCodDominio=6",
                 "oficial"),
    # página "Manaus" da agência: só as linhas dos terminais de Itacoatiara (Hermasa/Amaggi); o resto é
    # contêiner/combustível em Manaus, fora do boletim
    "itacoatiara": ("https://serveporto.com.br/atuacao/manaus-am/", "agencia"),
}
HOSTS = frozenset({"www.portodesantos.com.br", "www.appaweb.appa.pr.gov.br", "www.portodoitaqui.com.br",
                   "serveporto.com.br", "www.portosaofrancisco.com.br", "cdpport.cdp.com.br"})
SERIES = frozenset({f"{f}.{s}" for f in ("portos", "portos_agencia")
                    for s in ("consulta_disponivel", "navios", "tonelagem", "espera_media", "tonelagem_mes")})
MIME = {"sao_francisco_do_sul": ("application/pdf",)}
SFS_FRESCOR_DIAS = 7
SFS_PAGINAS_MAX = 20
ITAQUI_FRESCOR_DIAS = 3
ITAQUI_BASE = "https://www.portodoitaqui.com.br"
SERIE = {"oficial": "portos", "agencia": "portos_agencia"}
FRESCOR_DIAS = 30
PRODUTOS = {"exportacao": ("soja", "milho", "farelo_soja", "ddgs", "acucar"), "importacao": ("fertilizantes", "diesel")}
_FERT_SIGLAS = {"ureia", "map", "dap", "kcl", "npk", "nps", "tsp", "ssp", "superfosfato", "adubo", "adubos",
                "urea", "mop", "gmop", "sam", "amsul", "fertilizer", "fertilizers", "potash"}
_SOJA = {"soja", "soy", "soya", "soybean", "soybeans", "sojas", "sbs"}  # SBS = soybeans (agências)
_MILHO = {"milho", "corn", "maize"}
_FARELO = {"farelo", "meal"}
SECOES_APPA = {"PROGRAMADOS", "AO LARGO", "ESPERADOS"}
TONS_MAX = Decimal("400000")
ESPERA_MAX_DIAS = 90  # chegada mais antiga que isso é registro esquecido na página, não fila


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(p, u, MIME.get(p, ("text/html",)),
                   contexto={"porto": p, "origem": o, **({"indice": True} if p == "itaqui" else {})})
            for p, (u, o) in URLS.items()]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    """Itaqui: página inicial -> PDF do "Mapa de Atracação" (só arquivo em /_files/arquivos/ do próprio porto)."""
    if not pedido.contexto.get("indice"):
        return []
    html = raw.decode("utf-8", errors="replace")
    for href, texto in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html, flags=re.DOTALL | re.IGNORECASE):
        if chave(html_mod.unescape(re.sub(r"<[^>]+>", " ", texto))) != "mapa_de_atracacao":
            continue
        href = html_mod.unescape(href.strip())
        if href.startswith(ITAQUI_BASE + "/"):
            href = href[len(ITAQUI_BASE):]
        if not re.fullmatch(r"/_files/arquivos/[A-Za-z0-9_.%-]+\.pdf", href):
            raise ErroFonte(f"Itaqui: link do Mapa de Atracação fora do padrão ({href[:80]!r})")
        return [Pedido("itaqui_mapa", ITAQUI_BASE + href, ("application/pdf",),
                       contexto={"porto": "itaqui", "origem": "oficial"})]
    raise ErroFonte("Itaqui: link do Mapa de Atracação não encontrado na página inicial")


def produto(mercadoria: str, fluxo: str) -> str | None:
    """Classifica pela palavra inteira (evita BIODIESEL -> diesel; FARELO DE MILHO vai para ddgs)."""
    t = set(chave(mercadoria).split("_"))
    if fluxo == "exportacao":
        if (t & _SOJA and t & _FARELO) or "sbm" in t:
            return "farelo_soja"
        if t & _SOJA and not t & {"oleo", "oil"}:
            return "soja"
        if t & {"ddg", "ddgs"} or (t & _MILHO and t & _FARELO):
            return "ddgs"  # DDG/DDGS e farelo de milho
        if t & _MILHO:
            return "milho"
        if t & {"acucar", "acucares", "sugar"}:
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


def classificar(mercadoria: str, operacao: str = "") -> tuple[str, str] | None:
    """(fluxo, produto). Sem operação informada, o fluxo vem do produto (só os do boletim)."""
    fluxo = {"loading": "exportacao", "load": "exportacao", "discharge": "importacao",
             "discharging": "importacao"}.get(chave(operacao))
    for f in ((fluxo,) if fluxo else ("exportacao", "importacao")):
        p = produto(mercadoria, f)
        if p:
            return f, p
    return None


def _data(texto: str) -> datetime | None:
    t = (texto or "").strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d/%m/%y %H:%M"):
        try:
            d = datetime.strptime(t, fmt).replace(tzinfo=SP)
        except ValueError:
            continue
        return d if d.year >= 2000 else None  # ano digitado errado (ex.: 0206) não vira data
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
        if not any(exig <= {chave(c) for c in l} for l in t.linhas):
            raise ErroFonte(f"APPA: cabeçalho não reconhecido na seção {secao}")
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


def _navios_serveporto(html: str, agora: datetime, porto: str = "") -> list[dict] | None:
    """None = line-up desatualizado (nenhuma data nos últimos FRESCOR_DIAS dias nem futura)."""
    exig = {"vessel", "cargo", "quantity", "arrival", "berthing"}
    regs = next((r for r in (registros(t, exig) for t in tabelas(html)) if r), None)
    if regs is None:
        if any(exig <= {chave(c) for c in l} for t in tabelas(html) for l in t.linhas):
            regs = []
        else:
            raise ErroFonte("Serveporto: tabela de line-up não encontrada")
    hoje = agora.astimezone(SP).replace(hour=0, minute=0, second=0, microsecond=0)
    datas = [d for r in regs for d in (_data(r.get("arrival", "")), _data(r.get("berthing", "")),
                                         _data(r.get("sailing", ""))) if d]
    if not datas or max(datas) < hoje - timedelta(days=FRESCOR_DIAS):
        return None
    out = []
    for r in regs:
        terminal = r.get("port_berth", "")
        if porto == "itacoatiara" and not chave(terminal).startswith("itacoatiara"):
            continue
        # Itacoatiara: a agência marca grão embarcado como DISCHARGE (descarga das barcaças); fluxo pelo produto
        c = classificar(r["cargo"], "" if porto == "itacoatiara" else r.get("operation", ""))
        atracacao, chegada = _data(r["berthing"]), _data(r["arrival"])
        if atracacao is not None and chegada is not None and atracacao < chegada:
            # atracação antes da chegada = digitação errada; só a chegada futura garante que não atracou
            if chegada <= hoje:
                continue
            atracacao = None
        if c is None or not r["vessel"] or (atracacao is not None and atracacao <= hoje):
            continue  # fora do boletim, ou já atracado
        out.append({"navio": r["vessel"], "fluxo": c[0], "mercadoria": r["cargo"], "terminal": terminal,
                    "porto": "outeiro" if chave(terminal).startswith("outeiro") else None,
                    "toneladas": _toneladas_br(r["quantity"]), "chegada": chegada, "atracacao_prevista": atracacao,
                    "situacao": "esperado" if not r.get("operation") else chave(r["operation"])})
    return out


CDP_NAVIO_MIN_T = Decimal(10000)  # abaixo disso é barcaça/comboio fluvial (2-3 mil t), não navio da fila
CDP_ATRASO_MAX_DIAS = 3  # "Confirmado" com ETA mais antiga que isso e sem chegada = programação velha
_CDP_FORA = {"atracado", "desatracado", "cancelado", "concluido", "finalizado"}


def _celulas(linha: str) -> list[str]:
    return [re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", "", c))).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, flags=re.DOTALL | re.IGNORECASE)]


def _navios_cdp(texto: str, agora: datetime) -> list[dict]:
    """Relatório LINE-UP do cdpport (CDP). HTML com tabelas não fechadas: lido por berço e linha.

    Linha de 12 células = programação (navio, agente, ETA, chegada, atracação, desatracação, status,
    mercadoria, quantidade, cliente, operador); linha de 4 = mais uma mercadoria do mesmo navio.
    Fila = não atracado: "Fundeado" (já chegou) ou programado com ETA recente/futura; barcaças fluviais
    (carga total < CDP_NAVIO_MIN_T) ficam fora."""
    if "RELAT" not in texto.upper() or "LINE" not in texto.upper():
        raise ErroFonte("CDP: relatório de line-up não encontrado")
    hoje = agora.astimezone(SP).replace(hour=0, minute=0, second=0, microsecond=0)
    blocos = re.split(r"<th[^>]*colspan=.?12[^>]*>", texto, flags=re.IGNORECASE)[1:]
    if not blocos and "berços cadastrados" not in texto:
        raise ErroFonte("CDP: nenhum berço no relatório (layout mudou?)")
    navios: list[dict] = []
    for bloco in blocos:
        berco = re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", bloco.split("</th>", 1)[0])))
        berco = berco.split("-LOA", 1)[0].replace("BERÇO", "").strip()
        atual = None
        for linha in re.split(r"<tr[^>]*>", bloco, flags=re.IGNORECASE)[1:]:  # HTML do CDP nem sempre fecha </tr>
            c = _celulas(linha)
            if len(c) == 12 and c[1]:
                atual = {"navio": c[1], "eta": _data(c[3]), "chegada": _data(c[4]), "atracacao": _data(c[5]),
                         "saida": _data(c[6]),
                         "status": chave(c[7]),
                         "terminal": berco, "cargas": []}
                navios.append(atual)
                carga = (c[8], c[9])
            elif len(c) == 4 and atual is not None:
                carga = (c[0], c[1])
            else:
                continue
            if carga[0] or carga[1]:
                tons = _toneladas_br(carga[1]) if carga[1] else None
                atual["cargas"].append((carga[0], tons.quantize(Decimal(1)) if tons is not None else None))
    out = []
    for n in navios:
        total = sum(t for _, t in n["cargas"] if t is not None)
        if n["status"] in _CDP_FORA or total < CDP_NAVIO_MIN_T:
            continue
        ref = max((d for d in (n["eta"], n["saida"]) if d is not None), default=None)
        if n["status"] != "fundeado" and n["chegada"] is None and (
                ref is None or ref < hoje - timedelta(days=CDP_ATRASO_MAX_DIAS)):
            continue  # programação antiga (ETA e saída prevista vencidas) que ficou no sistema
        for merc, tons in n["cargas"]:
            c = classificar(merc)
            if c is None:
                continue
            out.append({"navio": n["navio"], "fluxo": c[0], "mercadoria": merc, "terminal": n["terminal"],
                        "toneladas": tons, "chegada": n["chegada"],
                        "atracacao_prevista": n["atracacao"] if n["atracacao"] and n["atracacao"] >= hoje else None,
                        "situacao": n["status"] or "programado"})
    return out


# Produto pode ter dígitos ("NPK 04-14-08"): a tonelagem final tem milhar com ponto ou 4+ dígitos.
# Navio ainda sem IMO aparece como "TBN" (to be nominated).
_ITAQUI_LINHA = re.compile(
    r"(?P<status>ATRACADO|FUNDEADO|ESPERADO)\s+(?P<imo>\d{7}|TBN)\s+(?P<navio>.+?)\s+[\d,. -]+?"
    r"(?P<eta>\d{1,2}/\d{1,2}/\d{2} \d{1,2}:\d{2})\s+\d{1,2}/\d{1,2}\s+\d{1,2}/\d{1,2}\s+"
    r"(?:(?P<op>[CD])\s+)?(?P<produto>\S.*?)\s+(?P<t>\d{1,3}(?:\.\d{3})+|\d{4,})(?:\s|$)")
# linha de navio = status seguido de IMO/TBN em qualquer ponto (há prefixo "BERÇO 100 Loa:")
_ITAQUI_STATUS = re.compile(r"\b(ATRACADO|FUNDEADO|ESPERADO|AGUARDANDO|PROGRAMADO|DESATRACADO)\s+(\d{7}|TBN)\b")


def ler_texto_itaqui(texto: str, agora: datetime) -> tuple[list[dict], date, int] | None:
    """Texto do PDF "Programação - LINE UP" da EMAP -> (navios na fila, data do PDF, linhas de navio não
    lidas). None = PDF desatualizado. Mesmo navio e produto em mais de uma linha (2ª atracação = parcela)
    conta um navio com as toneladas somadas; navio atracado sai só da operação em que está no cais."""
    # a EMAP já pôs a data depois do título e, desde 15/12/2026, antes dele (linha acima)
    m = (re.search(r"Programa\w+ - LINE UP\s+(\d{2})/(\d{2})/(\d{4})", texto)
         or re.search(r"(\d{2})/(\d{2})/(\d{4})\s+Programa\w+ - LINE UP", texto))
    if not m:
        raise ErroFonte("Itaqui: cabeçalho 'Programação - LINE UP' com data ausente no PDF")
    d, mes, a = map(int, m.groups())
    data_pdf = date(a, mes, d)
    if data_pdf < (agora.astimezone(SP) - timedelta(days=ITAQUI_FRESCOR_DIAS)).date():
        return None
    linhas, nao_lidas = [], 0
    for bruta in texto.splitlines():
        ln = " ".join(bruta.split())
        r = _ITAQUI_LINHA.search(ln)
        if r:
            linhas.append(r)
        elif _ITAQUI_STATUS.search(ln.upper()):  # manutenção de berço não é navio
            nao_lidas += 1  # linha de navio fora do padrão: contada, nunca descartada em silêncio
    if not linhas:
        raise ErroFonte("Itaqui: nenhuma linha de navio reconhecida no PDF (layout mudou?)")

    def classe(r):
        return classificar(r["produto"].strip(" /"), {"C": "loading", "D": "discharge"}.get(r["op"] or "", ""))
    atracados = {(r["imo"], classe(r)) for r in linhas if r["status"] == "ATRACADO" and r["imo"] != "TBN"}
    por_navio: dict[tuple, dict] = {}
    for i, r in enumerate(linhas):
        c = classe(r)
        if r["status"] == "ATRACADO" or c is None or (r["imo"], c) in atracados:
            continue  # atracado, ou parcela de navio que já está no cais na mesma operação
        merc = r["produto"].strip(" /")
        navio = re.sub(r"\s*[*¹²⚓].*$", "", r["navio"]).strip()
        chave_n = (r["imo"], c) if r["imo"] != "TBN" else ("TBN", i)
        chegada = _data(r["eta"]) if r["status"] == "FUNDEADO" else None
        n = por_navio.get(chave_n)
        if n is None:
            por_navio[chave_n] = {"navio": navio, "fluxo": c[0], "mercadoria": merc,
                                  "toneladas": _toneladas_br(r["t"]), "chegada": chegada,
                                  "situacao": r["status"].lower()}
        else:
            n["toneladas"] += _toneladas_br(r["t"])
            if chegada and (n["chegada"] is None or chegada < n["chegada"]):
                n["chegada"], n["situacao"] = chegada, "fundeado"
    return list(por_navio.values()), data_pdf, nao_lidas


_SFS_SECOES = (("desatracados", "fora"), ("atracados", "fora"), ("fundeados internamente", "fundeado_interno"),
               ("fundeados na barra", "fundeado_barra"), ("anunciados", "anunciado"))
_SFS_LINHA = re.compile(r"^(?:\d{5}\s+)?(?P<navio>.+?)\s+(?P<imo>\d{7})\s+(?P<meio>.*)\s"
                        r"(?P<mov>DESCARGA|CARGA)\s+(?P<produto>.+?)\s+(?P<t>[\d.]+,\d{3})\s*$")
_DATAHORA = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}")


def ler_texto_sfs(texto: str, agora: datetime) -> list[dict] | None:
    """Texto do PDF da APSFS -> navios na fila. None = PDF desatualizado."""
    m = re.search(r"Atualizado dia (\d{2}) - (\d{2}) - (\d{4}) - (\d{2}):(\d{2})", texto)
    if not m:
        raise ErroFonte("São Francisco do Sul: data de atualização ausente no PDF")
    d, mes, a, h, mi = map(int, m.groups())
    atualizado = datetime(a, mes, d, h, mi, tzinfo=SP)
    if atualizado < agora.astimezone(SP) - timedelta(days=SFS_FRESCOR_DIAS):
        return None
    secao, fora, fila, viu = None, set(), {}, set()
    for bruta in texto.splitlines():
        linha = " ".join(bruta.split())
        baixa = chave(linha).replace("_", " ")
        for marca, nome in _SFS_SECOES:
            if baixa.startswith("navios " + marca):
                secao = nome
                viu.add(nome)
                break
        else:
            r = _SFS_LINHA.match(linha)
            if not r or secao is None:
                continue
            navio = r["navio"].strip()
            if secao == "fora":
                fora.add(navio)
                continue
            datas = [_data(x) for x in _DATAHORA.findall(r["meio"])]
            chegada = {"fundeado_interno": datas[0] if datas else None,
                       "fundeado_barra": datas[1] if len(datas) > 1 else None,
                       "anunciado": datas[1] if len(datas) > 1 else None}[secao]
            fluxo = "exportacao" if r["mov"] == "CARGA" else "importacao"
            fila.setdefault(navio, {"navio": navio, "fluxo": fluxo, "mercadoria": r["produto"],
                                    "toneladas": _toneladas_br(r["t"]), "chegada": chegada,
                                    "situacao": secao})
    if not {"fundeado_barra", "anunciado"} <= viu:
        raise ErroFonte(f"São Francisco do Sul: seções ausentes no PDF (vistas: {sorted(viu)})")
    return [n for nome, n in fila.items() if nome not in fora]  # atracado/desatracado sai da fila


def _texto_pdf(raw: bytes, modo: str = "layout") -> str:
    import pypdf  # extra "pdf" da imagem do coletor

    try:
        leitor = pypdf.PdfReader(io.BytesIO(raw))
        if len(leitor.pages) > SFS_PAGINAS_MAX:
            raise ErroFonte("PDF com páginas demais")
        return "\n".join(p.extract_text(extraction_mode=modo) for p in leitor.pages)
    except pypdf.errors.PdfReadError as exc:
        raise ErroFonte(f"PDF inválido: {exc}") from exc


def _toneladas_br(texto: str) -> Decimal | None:
    """Quantidade em formato brasileiro ('71.423' = 71.423 t; vírgula = decimal)."""
    t = (texto or "").lower().replace("tons.", "").replace("t", "").strip()
    v = decimal(t, decimal_br=True) if t else None
    if v is not None and not Decimal(0) <= v <= TONS_MAX:
        raise ErroFonte(f"tonelagem fora da faixa: {texto!r}")
    return v


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    porto, origem = pedido.contexto["porto"], pedido.contexto["origem"]
    html = raw.decode("utf-8", errors="replace")
    fonte = SERIE[origem]
    publicado, nao_lidas = None, 0  # data do PDF e linhas não lidas (Itaqui)
    if porto == "santos":
        navios = _navios_santos(html)
    elif porto == "paranagua":
        navios = _navios_appa(html)
    elif porto == "itaqui" and pedido.contexto.get("indice"):
        return []  # página inicial: só leva ao PDF (seguintes)
    elif porto == "itaqui":
        texto = _texto_pdf(raw)
        if "LINE UP" not in texto:  # PDF da EMAP de 15/12/2026: texto girado some no modo layout
            texto = _texto_pdf(raw, "plain")
        lido = ler_texto_itaqui(texto, agora)
        navios, publicado, nao_lidas = lido if lido else (None, None, 0)
    elif porto == "sao_francisco_do_sul":
        navios = ler_texto_sfs(_texto_pdf(raw), agora)
    elif porto == "santarem":
        navios = _navios_cdp(html, agora)
    else:
        navios = _navios_serveporto(html, agora, porto)
    agora_sp = agora.astimezone(SP)
    ref = agora_sp.date()
    # Retrato publicado num dia anterior (PDF da EMAP): espera medida até o fim daquele dia, não até agora
    base_espera = agora_sp if publicado is None else min(
        agora_sp, datetime.combine(publicado, datetime.max.time(), tzinfo=SP))
    sobre_pdf = {} if publicado is None else {"data_pdf": publicado.isoformat(), "linhas_nao_lidas": nao_lidas}
    disponivel = obs(fonte=fonte, serie=f"{fonte}.consulta_disponivel", entidade=porto, referencia=ref,
                     valor=0 if navios is None else 1, unidade="0/1", publicacao=publicado,
                     extra={"porto": porto, "url": pedido.url, "data_coleta": agora.isoformat(),
                            "motivo": None if navios is not None else "line-up desatualizado", **sobre_pdf})
    if navios is None:
        return [disponivel]  # ausência registrada; nunca vira fila vazia
    portos = [porto] + sorted({n["porto"] for n in navios if n.get("porto")} - {porto})
    grupos: dict[tuple[str, str, str], list[dict]] = {
        (pt, f, p): [] for pt in portos for f, ps in PRODUTOS.items() for p in ps}
    for n in navios:
        p = produto(n["mercadoria"], n["fluxo"])
        if p:
            grupos[(n.get("porto") or porto, n["fluxo"], p)].append(n)
    regs = [disponivel]
    espera_porto: dict[str, list[Decimal]] = {}
    for (porto_n, _f, _p), ns in grupos.items():
        espera_porto.setdefault(porto_n, []).extend(_esperas(ns, base_espera))
    for (porto_n, fluxo, prod), ns in grupos.items():
        # carga mista gasolina/diesel: o navio conta, a tonelagem não (diesel não separável)
        tons = [n["toneladas"] for n in ns if n["toneladas"] is not None
                and not (prod == "diesel" and set(chave(n["mercadoria"]).split("_")) & {"gasolina", "gasoline"})]
        esperas = _esperas(ns, base_espera)
        extra = {"porto": porto_n, "fluxo": fluxo, "produto": prod, "data_coleta": agora.isoformat(),
                 "mercadorias": sorted({n["mercadoria"][:60] for n in ns}),
                 "terminais": sorted({n["terminal"][:40] for n in ns if n.get("terminal")}),
                 "navios_com_peso": len(tons), "navios_chegados": len(esperas),
                 "situacoes": sorted({n["situacao"] for n in ns}),
                 "origem": origem, "url": pedido.url,
                 "metodo": "fila não atracada no line-up publicado",
                 "conteudo": "UNTRUSTED_EXTERNAL", **sobre_pdf}
        ent = f"{porto_n}|{fluxo}|{prod}"
        regs.append(obs(fonte=fonte, serie=f"{fonte}.navios", entidade=ent, referencia=ref, publicacao=publicado,
                        valor=len(ns), unidade="navios", natureza="INFERIDO", extra=extra))
        regs.append(obs(fonte=fonte, serie=f"{fonte}.tonelagem", entidade=ent, referencia=ref, publicacao=publicado,
                        valor=sum(tons) if tons else (0 if not ns else None), unidade="t",
                        natureza="INFERIDO", extra=extra))
        regs.append(obs(fonte=fonte, serie=f"{fonte}.espera_media", entidade=ent, referencia=ref, publicacao=publicado,
                        valor=(sum(esperas) / len(esperas)).quantize(Decimal("0.1")) if esperas else None,
                        unidade="dias", natureza="INFERIDO", extra=extra))
        # programação por mês previsto de carregamento (atracação publicada ou chegada + espera média)
        media = (sum(esperas) / len(esperas)) if esperas else (
            sum(espera_porto[porto_n]) / len(espera_porto[porto_n]) if espera_porto.get(porto_n) else None)
        meses: dict[str, dict] = {}
        for n in ns:
            dia, como = mes_previsto(n, base_espera, media)
            m = meses.setdefault(f"{dia:%Y-%m}" if dia else "sem_data", {"t": [], "navios": 0, "como": set()})
            m["navios"] += 1
            m["como"].add(como)
            if n["toneladas"] is not None and not (prod == "diesel" and set(chave(n["mercadoria"]).split("_"))
                                                   & {"gasolina", "gasoline"}):
                m["t"].append(n["toneladas"])
        for mes, m in sorted(meses.items()):
            regs.append(obs(fonte=fonte, serie=f"{fonte}.tonelagem_mes", entidade=f"{ent}|{mes}", referencia=ref,
                            publicacao=publicado, valor=sum(m["t"]) if m["t"] else None, unidade="t",
                            natureza="ESTIMADO" if "estimado" in m["como"] else "INFERIDO",
                            extra={**extra, "mes_previsto": mes, "navios_mes": m["navios"],
                                   "navios_com_peso_mes": len(m["t"]), "base_mes": sorted(m["como"]),
                                   "espera_usada_dias": float(round(media, 1)) if media is not None else None,
                                   "metodo": "mês da atracação prevista publicada; sem ela, chegada (ou a "
                                             "coleta, se já chegou) + espera média atual do porto/produto"}))
    return regs


def _esperas(ns: list[dict], base: datetime) -> list[Decimal]:
    out = [Decimal((base - n["chegada"]).total_seconds()) / 86400 for n in ns if n["chegada"] and n["chegada"] <= base]
    return [e for e in out if e <= ESPERA_MAX_DIAS]


def mes_previsto(n: dict, base: datetime, espera_media: Decimal | None) -> tuple[datetime | None, str]:
    """Data prevista de carregamento de um navio na fila e como foi obtida.

    1. atracação prevista publicada pelo porto -> "publicado";
    2. sem ela: chegada + espera média atual do porto/produto; se essa data já passou (navio esperando há mais
       que a média), carrega a partir da coleta; navio fundeado sem data de chegada: coleta + espera média
       -> "estimado";
    3. sem chegada e sem espera de referência -> (None, "sem_data") (nunca um mês chutado)."""
    if n.get("atracacao_prevista"):
        return max(n["atracacao_prevista"], base), "publicado"
    if espera_media is None:
        return None, "sem_data"
    if n.get("chegada"):
        return max(n["chegada"] + timedelta(days=float(espera_media)), base), "estimado"
    if any(x in chave(n.get("situacao") or "") for x in ("fundeado", "ao_largo", "largo")):
        return base + timedelta(days=float(espera_media)), "estimado"  # já na barra, sem data de chegada
    return None, "sem_data"
