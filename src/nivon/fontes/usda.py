"""USDA: Export Sales (FAS ESR), WASDE (FAS PSD, mesma base do relatório) e Crop Progress (NASS).

Chaves vêm do Secret Manager como variáveis de ambiente, nunca do repositório:
  AGROBR_USDA_API_KEY  chave api.data.gov -> cabeçalho X-Api-Key (ESR e PSD). Sem chave (o deploy
                       só monta a chave que a API aceitou), usa DEMO_KEY, a chave pública do
                       api.data.gov (limite ~30 pedidos/h por IP): pede só o essencial.
  NIVON_NASS_API_KEY   chave QuickStats -> só aceita parâmetro `key` na URL; o executor
                       remove `key` da URL antes de gravar RAW/origem.
Sem chave, o pedido é feito sem ela e falha (401/403): a ausência aparece em saude_fontes.

Export Sales: soma de todos os destinos por semana (t). WASDE/PSD: oferta e demanda por
país (mil t), ESTIMADO para safras encerradas e PROJETADO para a safra corrente.
Crop Progress: % nacional por estágio e condição das lavouras (OBSERVADO, pesquisa NASS).
"""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import urlencode

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "usda"
DATASET = "USDA_ESR_PSD_CROP_PROGRESS"
HOSTS = frozenset({"api.fas.usda.gov", "quickstats.nass.usda.gov"})
SERIES = frozenset({"usda.export_sales", "usda.embarques_semana", "usda.compromissos_safra", "usda.vendas_pendentes",
                    "usda.vendas_proxima_safra", "usda.crop_progress", "usda.crop_condition",
                    *(f"usda.wasde_{a}" for a in ("area_colhida", "producao", "importacao", "exportacao", "esmagamento",
                                                  "consumo_domestico", "estoque_final", "produtividade"))})
FAS = "https://api.fas.usda.gov/api"
NASS = "https://quickstats.nass.usda.gov/api/api_GET/"
JSON = ("application/json",)

# código ESR -> (produto, mês de início do ano-safra; ano-safra ESR = ano em que termina)
ESR = {801: ("soja", 9), 401: ("milho", 9), 901: ("farelo_soja", 10), 902: ("oleo_soja", 10),
       107: ("trigo", 6)}
ESR_UNIDADE = {1: "t"}
PSD = {"2222000": "soja", "0440000": "milho", "0813100": "farelo_soja", "4232000": "oleo_soja",
       "0410000": "trigo"}
PSD_PAISES = {"US": "eua", "BR": "brasil", "AR": "argentina", "CH": "china", "world": "mundo"}
PSD_ATRIBUTOS = {4: "area_colhida", 28: "producao", 57: "importacao", 88: "exportacao", 7: "esmagamento",
                 125: "consumo_domestico", 176: "estoque_final", 184: "produtividade"}
PSD_UNIDADES = {4: "mil ha", 8: "mil t", 26: "t/ha"}
DEMO_KEY = "DEMO_KEY"  # chave pública do api.data.gov, sem cadastro
PSD_PAISES_DEMO = ("US", "BR", "AR", "world")  # 6 ESR + 20 PSD < 30 pedidos/h
NASS_PRODUTOS = {"SOYBEANS": "soja", "CORN": "milho", "WHEAT": "trigo"}
HISTORICO_MIN = date(2000, 1, 1)
PAUSA_S = 1


def _pedidos_historicos(agora: datetime, hist: tuple[date, date], fas: dict) -> list[Pedido]:
    """Carga histórica (exige chave própria: DEMO_KEY não comporta): ESR por ano-safra e PSD por
    safra, de NIVON_HISTORICO_DESDE até a safra corrente. Rodar em blocos de ~6 anos (limite de
    pedidos por execução)."""
    out = []
    for cod, (prod, inicio) in ESR.items():
        for my in range(hist[0].year, min(hist[1].year, _ano_safra_esr(agora, inicio) - 1) + 1):
            out.append(Pedido(f"esr_{prod}_{my}", f"{FAS}/esr/exports/commodityCode/{cod}/allCountries/marketYear/{my}",
                              JSON, cabecalhos=fas, contexto={"tipo": "esr", "produto": prod, "ano_safra": my}))
    corrente = _anos_psd(agora)[1]
    for cod, prod in PSD.items():
        for pais in PSD_PAISES:
            for ano in range(hist[0].year, min(hist[1].year, corrente - 1) + 1):
                url = (f"{FAS}/psd/commodity/{cod}/world/year/{ano}" if pais == "world"
                       else f"{FAS}/psd/commodity/{cod}/country/{pais}/year/{ano}")
                out.append(Pedido(f"psd_{prod}_{pais}_{ano}", url, JSON, cabecalhos=fas,
                                  contexto={"tipo": "psd", "produto": prod, "pais": PSD_PAISES[pais],
                                            "ano_safra": ano, "corrente": False}))
    return out


def _ano_safra_esr(agora: datetime, inicio: int) -> int:
    return agora.year + 1 if agora.month >= inicio else agora.year


def _anos_psd(agora: datetime) -> tuple[int, int]:
    """A safra nova entra no WASDE de maio."""
    y = agora.year if agora.month >= 5 else agora.year - 1
    return y - 1, y


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    env = env or {}
    demo = not env.get("AGROBR_USDA_API_KEY")
    fas = {"X-Api-Key": DEMO_KEY if demo else env["AGROBR_USDA_API_KEY"]}
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    if hist:
        if demo:
            raise ErroFonte("carga histórica da USDA exige AGROBR_USDA_API_KEY (DEMO_KEY: ~30 pedidos/h)")
        return _pedidos_historicos(agora, hist, fas)
    out = [Pedido("esr_divulgacoes", f"{FAS}/esr/datareleasedates", JSON, cabecalhos=fas,
                  contexto={"tipo": "esr_datas"})]
    for cod, (prod, inicio) in ESR.items():
        my = _ano_safra_esr(agora, inicio)
        out.append(Pedido(f"esr_{prod}_{my}", f"{FAS}/esr/exports/commodityCode/{cod}/allCountries/marketYear/{my}",
                          JSON, cabecalhos=fas, contexto={"tipo": "esr", "produto": prod, "ano_safra": my}))
    anos = _anos_psd(agora)
    for cod, prod in PSD.items():
        for pais in PSD_PAISES:
            if demo and pais not in PSD_PAISES_DEMO:
                continue
            for ano in (anos[1:] if demo else anos):  # DEMO_KEY: só a safra corrente
                url = (f"{FAS}/psd/commodity/{cod}/world/year/{ano}" if pais == "world"
                       else f"{FAS}/psd/commodity/{cod}/country/{pais}/year/{ano}")
                out.append(Pedido(f"psd_{prod}_{pais}_{ano}", url, JSON, cabecalhos=fas,
                                  contexto={"tipo": "psd", "produto": prod, "pais": PSD_PAISES[pais],
                                            "ano_safra": ano, "corrente": ano == anos[1]}))
    if not env.get("NIVON_NASS_API_KEY"):
        return out  # QuickStats não tem chave pública: sem chave válida, Crop Progress fica de fora
    ano_cp = agora.year if agora.month >= 4 else agora.year - 1
    for com, prod in NASS_PRODUTOS.items():
        for cat in ("PROGRESS", "CONDITION"):
            q = urlencode({"key": env.get("NIVON_NASS_API_KEY", ""), "source_desc": "SURVEY",
                           "sector_desc": "CROPS", "commodity_desc": com, "statisticcat_desc": cat,
                           "agg_level_desc": "NATIONAL", "year": ano_cp, "format": "JSON"})
            out.append(Pedido(f"nass_{prod}_{cat.lower()}", f"{NASS}?{q}", JSON,
                              contexto={"tipo": "nass", "produto": prod, "categoria": cat.lower()}))
    return out


def _esr(p: Pedido, dados, agora) -> list[dict]:
    semanas: dict[str, dict[str, Decimal]] = {}
    for x in dados:
        if x.get("unitId") not in ESR_UNIDADE:
            raise ErroFonte(f"ESR: unidade inesperada {x.get('unitId')}")
        s = semanas.setdefault(x["weekEndingDate"][:10], {"liq": Decimal(0), "emb": Decimal(0), "comp": Decimal(0),
                                                           "pend": Decimal(0), "prox": Decimal(0), "paises": 0})
        s["liq"] += decimal(x["currentMYNetSales"]) or 0
        s["emb"] += decimal(x["weeklyExports"]) or 0
        s["comp"] += decimal(x["currentMYTotalCommitment"]) or 0
        s["pend"] += decimal(x["outstandingSales"]) or 0
        s["prox"] += decimal(x["nextMYNetSales"]) or 0
        s["paises"] += 1
    prod, my = p.contexto["produto"], p.contexto["ano_safra"]
    regs = []
    for semana, s in sorted(semanas.items()):
        extra = {"ano_safra_esr": my, "destinos": s["paises"], "data_coleta": agora.isoformat(),
                 "metodo": "soma de todos os destinos do relatório semanal"}
        for serie, k in (("usda.export_sales", "liq"), ("usda.embarques_semana", "emb"),
                         ("usda.compromissos_safra", "comp"), ("usda.vendas_pendentes", "pend"),
                         ("usda.vendas_proxima_safra", "prox")):
            regs.append(obs(fonte="usda", serie=serie, entidade=prod, referencia=semana, valor=s[k],
                            unidade="t", extra=extra))
    return regs


def _psd(p: Pedido, dados, agora) -> list[dict]:
    c = p.contexto
    regs = []
    for x in dados:
        atr = PSD_ATRIBUTOS.get(int(x["attributeId"]))
        if atr is None:
            continue
        unidade = PSD_UNIDADES.get(int(x["unitId"]))
        if unidade is None:
            raise ErroFonte(f"PSD: unidade {x['unitId']} sem tradução")
        ref = f"{int(x['calendarYear']):04d}-{int(x['month']):02d}-01"  # mês do relatório
        regs.append(obs(fonte="usda", serie=f"usda.wasde_{atr}", entidade=f"{c['produto']}|{c['pais']}|{c['ano_safra']}",
                        referencia=ref, valor=decimal(x.get("value")), unidade=unidade,
                        natureza="PROJETADO" if c["corrente"] else "ESTIMADO",
                        extra={"ano_safra_psd": c["ano_safra"], "pais": c["pais"], "produto": c["produto"],
                               "competencia_relatorio": ref[:7], "data_coleta": agora.isoformat()}))
    return regs


def _nass(p: Pedido, dados, agora) -> list[dict]:
    regs = []
    for x in dados.get("data", []):
        desc = x.get("short_desc", "")
        if "MEASURED IN PCT" not in desc or not x.get("week_ending"):
            continue
        estagio = desc.split("MEASURED IN PCT", 1)[1].strip().lower().replace(" ", "_")
        valor = decimal(x.get("Value"), decimal_br=False) if x.get("Value", "").strip() not in ("(D)", "(NA)") else None
        if valor is not None and not Decimal(0) <= valor <= Decimal(100):
            raise ErroFonte(f"NASS: percentual fora de 0..100: {valor}")
        regs.append(obs(fonte="usda", serie=f"usda.crop_{p.contexto['categoria']}",
                        entidade=f"{p.contexto['produto']}|{estagio}", referencia=x["week_ending"][:10],
                        valor=valor, unidade="%", publicacao=(x.get("load_time") or "")[:10] or None,
                        extra={"semana": x.get("reference_period_desc"), "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    dados = json.loads(raw)
    tipo = pedido.contexto["tipo"]
    if tipo == "esr_datas":
        return [obs(fonte="usda", serie="usda.esr_divulgacao", entidade=f"{x['commodityCode']}|{x['marketYear']}",
                    referencia=x["releaseTimeStamp"][:10], valor=None, unidade=None,
                    publicacao=x["releaseTimeStamp"][:10], extra={"data_coleta": agora.isoformat()})
                for x in dados if int(x["commodityCode"]) in ESR]
    if not isinstance(dados, (list, dict)):
        raise ErroFonte("USDA: JSON inesperado")
    return {"esr": _esr, "psd": _psd, "nass": _nass}[tipo](pedido, dados, agora)


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Data de publicação do ESR (releaseTimeStamp) vale só para a semana mais recente da safra;
    semanas anteriores foram publicadas antes e ficam sem data (nunca inventada)."""
    pub, ultima = {}, {}
    for r in registros:
        c = r["campos"]
        if "ano_safra_esr" in c:
            k = (c["entidade"], c["ano_safra_esr"])
            ultima[k] = max(ultima.get(k, ""), r["referencia"])
    for r in registros:
        if r["campos"]["serie"] == "usda.esr_divulgacao":
            cod, my = r["campos"]["entidade"].split("|")
            pub[(ESR[int(cod)][0], int(my))] = r["publicacao"]
    out = []
    for r in registros:
        c = r["campos"]
        k = (c.get("entidade"), c.get("ano_safra_esr"))
        if "ano_safra_esr" in c and k in pub and r["referencia"] == ultima[k]:
            p = pub[k]
            r = {**r, "publicacao": p, "campos": {**c, "data_publicacao": p}}
        out.append(r)
    return out
