"""USDA: Export Sales (FAS ESR), WASDE (FAS PSD, mesma base do relatório) e Crop Progress (NASS).

Chaves vêm do Secret Manager como variáveis de ambiente, nunca do repositório:
  AGROBR_USDA_API_KEY  chave api.data.gov -> cabeçalho X-Api-Key (ESR e PSD). Sem chave (o deploy
                       só monta a chave que a API aceitou), usa DEMO_KEY, a chave pública do
                       api.data.gov (limite ~30 pedidos/h por IP): pede só o essencial.
Crop Progress NÃO usa chave: vem do arquivo público do USDA (ESMIS, publicação "CropProg"), o mesmo
relatório semanal do NASS em CSV dentro do ZIP de cada edição. A rotina diária só consulta o
Crop Progress de 1º de abril a 7 de dezembro, inclusive.

Export Sales: soma de todos os destinos por semana (t). Desde 18/12/2026 também os destinos da semana mais
recente de cada ano-safra (usda.vendas_destino, entidade produto|código do país no ESR; nome oficial do país
pela tabela /esr/countries, juntado em consolidar(); "UNKNOWN" é destino ainda não informado, categoria
oficial do relatório). WASDE/PSD: oferta e demanda por
país (mil t), ESTIMADO para safras encerradas e PROJETADO para a safra corrente.
Crop Progress: % nacional ("N States") por estágio e condição das lavouras (OBSERVADO, pesquisa NASS),
da edição mais recente; a própria edição traz semana anterior, mesmo período do ano anterior e média 5 anos.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal

from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "usda"
DATASET = "USDA_ESR_PSD_CROP_PROGRESS"
HOSTS = frozenset({"api.fas.usda.gov", "esmis.nal.usda.gov"})
SERIES = frozenset({"usda.export_sales", "usda.vendas_destino", "usda.embarques_semana", "usda.compromissos_safra", "usda.vendas_pendentes",
                    "usda.vendas_proxima_safra", "usda.crop_progress", "usda.crop_condition",
                    *(f"usda.wasde_{a}" for a in ("area_colhida", "producao", "importacao", "exportacao", "esmagamento",
                                                  "consumo_domestico", "estoque_final", "produtividade"))})
FAS = "https://api.fas.usda.gov/api"
ESMIS_LISTA = "https://esmis.nal.usda.gov/api/v1/release/findByIdentifier/CropProg?latest=true"
RX_ESMIS_ZIP = re.compile(r"^https://esmis\.nal\.usda\.gov/sites/default/release-files/\d+/prog\d+\.zip$")
JSON = ("application/json",)
ZIP = ("application/zip", "application/x-zip-compressed", "application/octet-stream")
ZIP_MAX = 2_000_000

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
# título da tabela (começo) -> produto; trigo separado por classe (inverno/primavera nunca somados)
CP_PRODUTOS = (("Winter Wheat", "trigo_inverno"), ("Spring Wheat", "trigo_primavera"), ("Soybeans", "soja"),
               ("Corn", "milho"), ("Cotton", "algodao"))
CP_CONDICAO = ("very_poor", "poor", "fair", "good", "excellent")
MESES_EN = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                         "september", "october", "november", "december"), 1)}
HISTORICO_MIN = INICIO_HISTORICO
PAUSA_S = 1


def _pedidos_historicos(agora: datetime, hist: tuple[date, date], fas: dict) -> list[Pedido]:
    """Carga histórica (exige chave própria: DEMO_KEY não comporta): ESR por ano-safra e PSD por
    safra, de NIVON_HISTORICO_DESDE até a safra corrente. Rodar em blocos de ~6 anos (limite de
    pedidos por execução)."""
    out = [Pedido("esr_paises", f"{FAS}/esr/countries", JSON, cabecalhos=fas, contexto={"tipo": "esr_paises"})]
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
                  contexto={"tipo": "esr_datas"}),
           Pedido("esr_paises", f"{FAS}/esr/countries", JSON, cabecalhos=fas, contexto={"tipo": "esr_paises"})]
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
    if (4, 1) <= (agora.month, agora.day) <= (12, 7):
        out.append(Pedido("crop_progress_edicoes", ESMIS_LISTA, JSON, contexto={"tipo": "esmis_lista"}))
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
    ultima = max(semanas, default=None)
    for x in dados:  # destinos só da semana mais recente (o acumulado do ano-safra já está nela)
        if x["weekEndingDate"][:10] != ultima:
            continue
        comp = decimal(x["currentMYTotalCommitment"])
        if comp is None or (comp == 0 and not decimal(x["currentMYNetSales"])):
            continue  # destino sem compra no ano-safra: não grava linha de zero
        regs.append(obs(fonte="usda", serie="usda.vendas_destino", entidade=f"{prod}|{int(x['countryCode'])}",
                        referencia=ultima, valor=comp, unidade="t",
                        extra={"ano_safra_esr": my, "pais_codigo": int(x["countryCode"]),
                               "vendas_semana": decimal(x["currentMYNetSales"]),
                               "embarques_acumulados": decimal(x["accumulatedExports"]),
                               "data_coleta": agora.isoformat(),
                               "metodo": "compromissos do ano-safra (embarcado + a embarcar) por destino"}))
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


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    """Lista de edições do Crop Progress (ESMIS) -> ZIP da edição mais recente."""
    if pedido.contexto.get("tipo") != "esmis_lista":
        return []
    eds = [(r.get("release_datetime") or "", f) for r in (json.loads(raw).get("results") or [])
           for f in (r.get("files") or []) if RX_ESMIS_ZIP.match(str(f))]
    if not eds:
        raise ErroFonte("ESMIS: nenhuma edição do Crop Progress com ZIP na lista")
    quando, url = max(eds)
    return [Pedido("crop_progress_zip", url, ZIP, max_bytes=ZIP_MAX,
                   contexto={"tipo": "esmis_zip", "publicacao": quando[:10]})]


def _data_en(texto: str) -> date | None:
    m = re.search(r"([A-Za-z]+) (\d{1,2}),? (\d{4})", texto)
    if not m or m.group(1).lower() not in MESES_EN:
        return None
    return date(int(m.group(3)), MESES_EN[m.group(1).lower()], int(m.group(2)))


def _pct(c: str) -> Decimal | None:
    c = (c or "").strip()
    if c == "-":
        return Decimal(0)  # "-" = zero, pela nota do próprio relatório
    if c in ("", "(NA)", "(D)", "(X)"):
        return None
    v = decimal(c, decimal_br=False)
    if v is not None and not Decimal(0) <= v <= Decimal(100):
        raise ErroFonte(f"Crop Progress: percentual fora de 0..100: {v}")
    return v


def ler_crop_progress(csv_txt: str, publicacao: str | None, agora: datetime) -> list[dict]:
    """prog_all_tables.csv: tabelas por id; linhas t(título)/h(cabeçalho)/u(unidade)/d(dados).
    Progresso: colunas = ano anterior, semana anterior, semana atual, média 5 anos (a semana atual vale).
    Condição: muito ruim..excelente da semana do título. Só a linha nacional ("N States")."""
    tabelas: dict[str, dict] = {}
    for r in csv.reader(io.StringIO(csv_txt)):
        if len(r) < 3:
            continue
        t = tabelas.setdefault(r[0], {"titulos": [], "h": [], "d": []})
        {"t": t["titulos"], "h": t["h"], "d": t["d"]}.get(r[1], []).append(r[2:])
    regs = []
    for t in tabelas.values():
        titulo = next((x[0] for x in t["titulos"] if x and not x[0].startswith(("Crop Progress:", "["))), "")
        titulo = titulo.replace("\x96", "-").replace("\u2013", "-")
        prod = next((p for nome, p in CP_PRODUTOS if titulo.startswith(nome + " ")), None)
        nac = next((x for x in t["d"] if re.fullmatch(r"\d+ States", (x[0] if x else "").strip())), None)
        if prod is None or nac is None:
            continue
        resto = titulo[len(next(n for n, p in CP_PRODUTOS if p == prod)):].split(" - ", 1)[0].strip()
        if resto.lower().startswith("condition"):
            semana = _data_en(titulo)
            if semana is None or len(nac) < 6:
                raise ErroFonte(f"Crop Progress: condição sem semana ou colunas ({titulo})")
            pares = [(CP_CONDICAO[i], _pct(nac[i + 1])) for i in range(5)]
            serie, extra_ant = "usda.crop_condition", {}
        else:
            estagio = re.sub(r"[^a-z]+", "_", resto.lower()).strip("_")
            cab = next((h for h in t["h"] if h and h[0].strip() == "State"), None)
            anos = t["h"][t["h"].index(cab) + 1] if cab and t["h"].index(cab) + 1 < len(t["h"]) else None
            semana = _data_en(f"{cab[3]} {anos[3]}") if cab and anos and len(cab) > 3 and len(anos) > 3 else None
            if not estagio or semana is None or len(nac) < 5:
                raise ErroFonte(f"Crop Progress: tabela sem semana ou colunas ({titulo})")
            pares = [(estagio, _pct(nac[3]))]
            extra_ant = {"semana_anterior": nac[2].strip() or None, "mesma_semana_ano_anterior": nac[1].strip() or None,
                         "media_5_anos": nac[4].strip() or None}
            serie = "usda.crop_progress"
        if semana > agora.date():
            raise ErroFonte(f"Crop Progress: semana futura {semana}")
        for nome, v in pares:
            regs.append(obs(fonte="usda", serie=serie, entidade=f"{prod}|{nome}", referencia=semana,
                            valor=v, unidade="%", publicacao=publicacao or None,
                            extra={**extra_ant, "abrangencia": nac[0].strip(), "origem": "USDA NASS Crop Progress (ESMIS)",
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte("Crop Progress: nenhuma tabela de soja/milho/algodão/trigo reconhecida (layout mudou?)")
    return regs


def _crop_progress_zip(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        info = z.getinfo("prog_all_tables.csv")
        if info.file_size > ZIP_MAX * 10:
            raise ErroFonte("Crop Progress: CSV grande demais")
        txt = z.read(info).decode("latin-1")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ErroFonte("Crop Progress: ZIP sem prog_all_tables.csv") from exc
    return ler_crop_progress(txt, pedido.contexto.get("publicacao"), agora)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    tipo = pedido.contexto["tipo"]
    if tipo == "esmis_zip":
        return _crop_progress_zip(pedido, raw, agora)
    dados = json.loads(raw)
    if tipo == "esmis_lista":
        return []  # índice: o ZIP vem em seguintes()
    if tipo == "esr_paises":  # tabela de nomes: usada em consolidar(), não é gravada
        return [{"identidade": f"usda.esr_pais|{int(x['countryCode'])}", "referencia": None,
                 "campos": {"serie": "usda.esr_pais", "codigo": int(x["countryCode"]),
                            "nome": " ".join(str(x.get("countryDescription") or x.get("countryName") or "").split())}}
                for x in dados if isinstance(x, dict) and x.get("countryCode") is not None]
    if tipo == "esr_datas":
        return [obs(fonte="usda", serie="usda.esr_divulgacao", entidade=f"{x['commodityCode']}|{x['marketYear']}",
                    referencia=x["releaseTimeStamp"][:10], valor=None, unidade="evento",
                    publicacao=x["releaseTimeStamp"][:10], extra={"data_coleta": agora.isoformat()})
                for x in dados if int(x["commodityCode"]) in ESR]
    if not isinstance(dados, (list, dict)):
        raise ErroFonte("USDA: JSON inesperado")
    return {"esr": _esr, "psd": _psd}[tipo](pedido, dados, agora)


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Data de publicação do ESR (releaseTimeStamp) vale só para a semana mais recente da safra;
    semanas anteriores foram publicadas antes e ficam sem data (nunca inventada)."""
    nomes = {r["campos"]["codigo"]: r["campos"]["nome"] for r in registros
             if r["campos"].get("serie") == "usda.esr_pais" and r["campos"].get("nome")}
    registros = [r for r in registros if r["campos"].get("serie") != "usda.esr_pais"]
    registros = [{**r, "campos": {**r["campos"], "pais": nomes[r["campos"]["pais_codigo"]]}}
                 if r["campos"].get("serie") == "usda.vendas_destino" and r["campos"].get("pais_codigo") in nomes
                 else r for r in registros]
    pub, ultima = {}, {}
    for r in registros:
        c = r["campos"]
        if "ano_safra_esr" in c:
            k = (c["entidade"].split("|")[0], c["ano_safra_esr"])
            ultima[k] = max(ultima.get(k, ""), r["referencia"])
    for r in registros:
        if r["campos"]["serie"] == "usda.esr_divulgacao":
            cod, my = r["campos"]["entidade"].split("|")
            pub[(ESR[int(cod)][0], int(my))] = r["publicacao"]
    out = []
    for r in registros:
        c = r["campos"]
        k = (str(c.get("entidade") or "").split("|")[0], c.get("ano_safra_esr"))
        if "ano_safra_esr" in c and k in pub and r["referencia"] == ultima[k]:
            p = pub[k]
            r = {**r, "publicacao": p, "campos": {**c, "data_publicacao": p}}
        out.append(r)
    return out
