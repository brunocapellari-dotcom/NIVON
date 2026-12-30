"""ANTT Painel de Movimentação de Cargas (MDF-e + RNTRC): toneladas por origem, destino e produto.

Fonte: painel público da ANTT em
https://www.gov.br/antt/pt-br/assuntos/cargas/dadostrc/movimentacao-de-cargas, publicado com
"Publicar na Web" do Power BI. A ANTT não publica CSV desse dado (catálogo dados.antt.gov.br sem
MDF-e) e o painel público não oferece exportação.

Decisão do responsável (04/12/2026): ler o painel pela mesma consulta pública que o navegador faz
(`/public/reports/querydata`), identificada como NIVON. Limites desta leitura:
  - só a chave pública publicada pela ANTT na página acima (não é credencial; sem login, sem cookie);
  - só leitura, consultas agregadas pequenas (um mês por pedido), poucas vezes ao dia;
  - interface não documentada: qualquer mudança de modelo, tabela ou formato vira ErroFonte
    (fail-closed), nunca dado chutado. Se a ANTT tirar o painel do ar ou fechar o acesso, para.

Recorte (Bruno, 04/12/2026): 16 destinos (Santos e Guarujá somados), origem só em MT, RO e PA,
produtos soja, milho e farelo de soja. 11/12/2026 (Bruno): origem só MT, + Humaitá (AM) nos destinos,
+ etanol (NCM 2207, todo álcool etílico) e óleo de soja (1507); e fertilizantes (3102-3105) saindo de
Rondonópolis, Sorriso, Sinop e Itaituba (Miritituba), para todos os destinos.

Séries (toneladas, natureza INFORMADO: declarada pelo emitente do MDF-e):
  antt_mdfe.chegada_origem_t  código IBGE destino|ncm4|município de origem (detalhe, para análise)
  antt_mdfe.chegada_t         destino|ncm4 (soma das origens; principais origens no extra)
  antt_mdfe.rota_t            origem das rotas de frete|destino (soja+milho+farelo; por produto no extra)
  antt_mdfe.saida_t           UF origem>UF destino|ncm4 e UF origem|ncm4 (total, principais UFs no extra)
  antt_mdfe.fertilizante_od_t município origem|ncm4|município destino (detalhe)
  antt_mdfe.fertilizante_t    município origem|ncm4 (total; principais destinos no extra)
  antt_mdfe.mi_destino_t      MT>código IBGE destino (ou NI-UF / EX)|NCM 8 dígitos (mercado interno: todo
                              destino, milho, soja, farelo, óleo de soja e grupos 2302/2303/1515)
Limitações do dado (ANTT): MDF-e não cobre produtor rural com NF-e própria, MEI e outros
dispensados; NCM é opcional no MDF-e (carga sem NCM não entra no recorte por produto). É piso.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "antt_mdfe"
DATASET = "ANTT_PAINEL_MOVIMENTACAO_CARGAS"
HOST = "wabi-brazil-south-api.analysis.windows.net"
HOSTS = frozenset({HOST})
URL = f"https://{HOST}/public/reports/querydata?synchronous=true"
CHAVE_PUBLICA = "aca14cbd-f73c-48bd-8bed-900b102cc9f8"  # ?r= do link público na página da ANTT
MODELO = 9265286
SERIES = frozenset({"antt_mdfe.chegada_origem_t", "antt_mdfe.chegada_t", "antt_mdfe.rota_t", "antt_mdfe.saida_t",
                    "antt_mdfe.fertilizante_od_t", "antt_mdfe.fertilizante_t", "antt_mdfe.mi_destino_t"})
HISTORICO_MIN = date(2024, 7, 1)  # primeiro mês do painel
MESES_RECENTES = 3                 # coleta diária: o painel completa/revisa os últimos meses
PAUSA_S = 2
# O painel público divide capacidade com outros usuários: consulta pesada às vezes volta
# "CapacityLimitExceeded". O coletor tenta de novo depois de esperar (sem mudar a consulta).
RETENTATIVAS = 2
ESPERA_RETENTATIVA_S = 40
ORCAMENTO_RETENTATIVA_S = 300  # sem nova tentativa depois disso
PRAZO_S = 720                  # nenhum pedido novo começa depois disso (o coletor mata a etapa em 900 s)
MAX_LINHAS = 30000

# destino do boletim (ordem do Bruno) -> (nome, UF, códigos IBGE dos municípios somados)
DESTINOS_BOLETIM = {
    "rondonopolis": ("Rondonópolis", "MT", (5107602,)),
    "dom_aquino": ("Dom Aquino", "MT", (5103601,)),
    "alto_araguaia": ("Alto Araguaia", "MT", (5100300,)),
    "itiquira": ("Itiquira", "MT", (5104609,)),
    "itaituba": ("Itaituba (Miritituba)", "PA", (1503606,)),
    "santarem": ("Santarém", "PA", (1506807,)),
    "porto_velho": ("Porto Velho", "RO", (1100205,)),
    "humaita": ("Humaitá", "AM", (1301704,)),
    "rio_verde": ("Rio Verde", "GO", (5218805,)),
    "sao_simao": ("São Simão", "GO", (5220405,)),
    "araguari": ("Araguari", "MG", (3103504,)),
    "uberaba": ("Uberaba", "MG", (3170107,)),
    "santos_guaruja": ("Santos/Guarujá", "SP", (3548500, 3518701)),
    "paranagua": ("Paranaguá", "PR", (4118204,)),
    "sao_francisco_do_sul": ("São Francisco do Sul", "SC", (4216206,)),
    "barcarena": ("Barcarena", "PA", (1501303,)),
    "palmeirante": ("Palmeirante", "TO", (1715705,)),
}
DESTINOS = {cod: hub for hub, (_, _, cods) in DESTINOS_BOLETIM.items() for cod in cods}
UFS_ORIGEM = ("MT",)
# NCM (4 dígitos, subgrupo do painel) -> produto
PRODUTOS = {"1201": "Soja", "1005": "Milho", "2304": "Farelo de soja", "1507": "Óleo de soja", "2207": "Etanol"}
FERTILIZANTES = {"3102": "Nitrogenados", "3103": "Fosfatados", "3104": "Potássicos", "3105": "Mistos (NPK)"}
# origem dos fertilizantes (código IBGE -> nome); Itaituba fica fora do recorte de UF de origem
ORIGENS_FERT = {5107602: "Rondonópolis", 5107925: "Sorriso", 5107909: "Sinop", 1503606: "Itaituba (Miritituba)"}
TOP_DESTINOS_FERT = 8
# Mercado interno (Bruno, 11/12/2026): tudo o que sai de MT por município de destino (Brasil inteiro,
# inclusive MT) e NCM de 8 dígitos. Rótulos dos grupos amplos são os da NCM: 2303 não é "DDGS" e
# 1515 não é "óleo de milho" (o detalhe fica no NCM de 8 dígitos, quando informado).
MI_PRODUTOS = {"1005": "Milho", "1201": "Soja", "2304": "Farelo de soja", "1507": "Óleo de soja",
               "2302": "Farelos e resíduos de cereais (grupo NCM 2302)",
               "2303": "Resíduos de amido, cervejaria e destilaria (grupo NCM 2303)",
               "1515": "Outros óleos vegetais (grupo NCM 1515)"}
GRAOS_ROTA = ("1201", "1005", "2304")  # rota_t (volume da rota de frete de grãos): sem óleo/etanol (tanque)
RECORTE = "2026-12-11"  # marca gravada no extra; o boletim ignora chegadas gravadas no recorte antigo
EXTERIOR = 9999999      # código do painel para destino fora do Brasil
# prefixo do código IBGE do município -> UF (IBGE)
UF_IBGE = {11: "RO", 12: "AC", 13: "AM", 14: "RR", 15: "PA", 16: "AP", 17: "TO", 21: "MA", 22: "PI", 23: "CE",
           24: "RN", 25: "PB", 26: "PE", 27: "AL", 28: "SE", 29: "BA", 31: "MG", 32: "ES", 33: "RJ", 35: "SP",
           41: "PR", 42: "SC", 43: "RS", 50: "MS", 51: "MT", 52: "GO", 53: "DF"}
# origens das rotas da tabela de fretes (config/fretes_rotas.yaml, histórico do Bruno)
ROTA_ORIGENS = {5107925: "sorriso", 5107909: "sinop", 5107875: "sapezal", 5107065: "querencia",
                5107602: "rondonopolis"}
TOP_ORIGENS = 5

_TAB = {"Name": "m", "Entity": "MDFE_SAS_MOVIMENTACAO", "Type": 0}
_ORIG = {"Name": "o", "Entity": "MDFE_M_MUNICIPIOORIGEM", "Type": 0}
_DEST = {"Name": "d", "Entity": "MDFE_M_MUNICIPIODESTINO", "Type": 0}


def _c(src, prop):
    return {"Column": {"Expression": {"SourceRef": {"Source": src}}, "Property": prop}}


def _sel(src, prop):
    return {**_c(src, prop), "Name": f"{src}.{prop}"}


def _soma(src, prop):
    return {"Aggregation": {"Expression": _c(src, prop), "Function": 0}, "Name": f"Sum({src}.{prop})"}


def _em(src, prop, literais):
    return {"Condition": {"In": {"Expressions": [_c(src, prop)],
                                 "Values": [[{"Literal": {"Value": v}}] for v in literais]}}}


def _cmp(src, prop, tipo, literal):  # 2 = >=, 3 = <
    return {"Condition": {"Comparison": {"ComparisonKind": tipo, "Left": _c(src, prop),
                                         "Right": {"Literal": {"Value": literal}}}}}


def _proximo(m: date) -> date:
    return date(m.year + (m.month == 12), m.month % 12 + 1, 1)


def _corpo(de, select, where) -> bytes:
    q = {"Version": 2, "From": de, "Select": select, "Where": where}
    cmd = {"SemanticQueryDataShapeCommand": {"Query": q, "Binding": {
        "Primary": {"Groupings": [{"Projections": list(range(len(select)))}]},
        "DataReduction": {"DataVolume": 3, "Primary": {"Window": {"Count": MAX_LINHAS}}}, "Version": 1}}}
    return json.dumps({"version": "1.0.0", "queries": [{"Query": {"Commands": [cmd]}, "QueryId": ""}],
                       "cancelQueries": [], "modelId": MODELO}, separators=(",", ":")).encode()


def _filtros_mes(m: date, ncms=PRODUTOS) -> list:
    return [_cmp("m", "periodo", 2, f"datetime'{m.isoformat()}T00:00:00'"),
            _cmp("m", "periodo", 3, f"datetime'{_proximo(m).isoformat()}T00:00:00'"),
            _em("m", "NCMSUBGRUPO", [f"'{p}'" for p in ncms])]


SELECT_CHEGADAS = [_sel("m", "periodo"), _sel("m", "MUNCODDESTINO"), _sel("m", "MUNCODORIGEM"),
                   _sel("o", "municipioorigemdesc"), _sel("m", "SG_UFINI"), _sel("m", "NCMSUBGRUPO"),
                   _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]
SELECT_FERT = [_sel("m", "periodo"), _sel("m", "MUNCODORIGEM"), _sel("m", "MUNCODDESTINO"),
               _sel("d", "municipiodestinodesc"), _sel("m", "SG_UFFIM"), _sel("m", "NCMSUBGRUPO"),
               _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]
SELECT_MI = [_sel("m", "periodo"), _sel("m", "SG_UFINI"), _sel("m", "SG_UFFIM"), _sel("m", "MUNCODDESTINO"),
             _sel("d", "municipiodestinodesc"), _sel("m", "NCMSUBGRUPO"), _sel("m", "NCM"),
             _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]
SELECT_SAIDAS = [_sel("m", "periodo"), _sel("m", "SG_UFINI"), _sel("m", "SG_UFFIM"), _sel("m", "NCMSUBGRUPO"),
                 _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]


def _pedido(tipo: str, m: date) -> Pedido:
    origem = _em("m", "SG_UFINI", [f"'{u}'" for u in UFS_ORIGEM])
    if tipo == "chegadas":
        corpo = _corpo([_TAB, _ORIG], SELECT_CHEGADAS,
                       [_em("m", "MUNCODDESTINO", [f"{c}L" for c in DESTINOS]), origem, *_filtros_mes(m)])
    elif tipo == "mercado_interno":
        corpo = _corpo([_TAB, _DEST], SELECT_MI, [_em("m", "SG_UFINI", ["'MT'"]), *_filtros_mes(m, MI_PRODUTOS)])
    elif tipo == "fertilizantes":
        corpo = _corpo([_TAB, _DEST], SELECT_FERT,
                       [_em("m", "MUNCODORIGEM", [f"{c}L" for c in ORIGENS_FERT]), *_filtros_mes(m, FERTILIZANTES)])
    else:
        corpo = _corpo([_TAB], SELECT_SAIDAS, [origem, *_filtros_mes(m)])
    # o servidor responde JSON rotulado text/plain; o corpo é validado como JSON estrito
    return Pedido(f"{tipo}_{m:%Y-%m}", URL, ("application/json", "text/plain"), metodo="POST", corpo=corpo,
                  cabecalhos={"Content-Type": "application/json", "X-PowerBI-ResourceKey": CHAVE_PUBLICA},
                  contexto={"tipo": tipo, "mes": m.isoformat()})


def meses(agora: datetime, env=None) -> list[date]:
    hoje = agora.date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        m, fim = date(hist[0].year, hist[0].month, 1), hist[1]
    else:
        m, fim = date(hoje.year, hoje.month, 1), hoje
        for _ in range(MESES_RECENTES):
            m = date(m.year - (m.month == 1), (m.month - 2) % 12 + 1, 1)
    out = []
    while m <= fim:
        out.append(m)
        m = _proximo(m)
    return out


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [_pedido(t, m) for m in meses(agora, env) for t in ("chegadas", "saidas", "fertilizantes", "mercado_interno")]


def linhas_dsr(resp: dict, nomes_esperados: list[str]) -> list[list]:
    """Decodifica o formato DSR do Power BI (repetição R, nulos Ø, dicionários) com validação estrita."""
    try:
        erro = resp["results"][0]["result"].get("error")
    except (KeyError, TypeError, IndexError, AttributeError):
        erro = None
    if isinstance(erro, dict) and erro.get("errorCode") == "CapacityLimitExceeded":
        raise ErroFonte("painel ANTT: capacidade do Power BI esgotada (CapacityLimitExceeded)", codigo="TEMPORARIO")
    try:
        (res,) = resp["results"]
        data = res["result"]["data"]
        sel = [s["Name"] for s in data["descriptor"]["Select"]]
        (ds,) = data["dsr"]["DS"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ErroFonte(f"painel ANTT: resposta fora do formato esperado ({type(exc).__name__})") from exc
    if sel != nomes_esperados:
        raise ErroFonte(f"painel ANTT: colunas mudaram {sel}")
    if ds.get("IC") is not True or "RT" in ds:
        raise ErroFonte("painel ANTT: resposta incompleta (janela de linhas excedida)")
    ph = ds.get("PH") or [{}]
    rows = ph[0].get("DM0", [])
    if not rows:
        return []
    if len(rows) >= MAX_LINHAS:
        raise ErroFonte("painel ANTT: resposta no limite de linhas")
    schema = rows[0].get("S")
    if not isinstance(schema, list) or len(schema) != len(nomes_esperados):
        raise ErroFonte("painel ANTT: esquema DSR inesperado")
    dicts = ds.get("ValueDicts", {})
    out, prev = [], [None] * len(schema)
    for r in rows:
        valores = list(r.get("C", []))
        rep, nul = r.get("R", 0), r.get("Ø", 0)
        cur = []
        for i, s in enumerate(schema):
            if rep >> i & 1:
                cur.append(prev[i])
            elif nul >> i & 1:
                cur.append(None)
            else:
                if not valores:
                    raise ErroFonte("painel ANTT: linha DSR curta")
                v = valores.pop(0)
                if "DN" in s and isinstance(v, int):
                    try:
                        v = dicts[s["DN"]][v]
                    except (KeyError, IndexError) as exc:
                        raise ErroFonte("painel ANTT: dicionário DSR inválido") from exc
                cur.append(v)
        if valores:
            raise ErroFonte("painel ANTT: linha DSR longa")
        prev = cur
        out.append(cur)
    return out


def _mes_ms(v, mes: date) -> None:
    if not isinstance(v, int) or datetime.fromtimestamp(v / 1000, timezone.utc).date() != mes:
        raise ErroFonte(f"painel ANTT: período {v!r} fora do mês pedido {mes}")


def _ton(v) -> Decimal:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or v > 50_000_000:
        raise ErroFonte(f"painel ANTT: toneladas inválidas {v!r}")
    return Decimal(str(v)).quantize(Decimal("1"))


def _qtd(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ErroFonte(f"painel ANTT: quantidade de MDF-e inválida {v!r}")
    return v


def _ncm(v, recorte=PRODUTOS) -> str:
    if v not in recorte:
        raise ErroFonte(f"painel ANTT: NCM fora do recorte {v!r}")
    return v


def _uf(v) -> str:
    if not isinstance(v, str) or not re.fullmatch(r"[A-Z]{2}", v):
        raise ErroFonte(f"painel ANTT: UF inválida {v!r}")
    return v


EXTRA_BASE = {"origem": "ANTT Painel de Movimentação de Cargas (MDF-e + RNTRC), consulta pública Power BI",
              "painel": "https://www.gov.br/antt/pt-br/assuntos/cargas/dadostrc/movimentacao-de-cargas",
              "recorte": RECORTE}


def _top(itens, n=TOP_ORIGENS):
    return [{"nome": nome, **({"uf": uf} if uf else {}), "t": t}
            for t, nome, uf in sorted(itens, key=lambda x: (-x[0], x[1]))[:n]]


def ler_chegadas(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    regs, vistos = [], set()
    soma = defaultdict(lambda: [Decimal(0), 0, defaultdict(Decimal), {}])   # (hub, ncm)
    rota = defaultdict(lambda: [Decimal(0), 0, defaultdict(Decimal)])         # (origem, hub)
    for per, dest, orig, nome_orig, uf_orig, ncm, ton, qtd in linhas:
        _mes_ms(per, mes)
        if dest not in DESTINOS:
            raise ErroFonte(f"painel ANTT: destino fora do recorte {dest!r}")
        ncm, t, q = _ncm(ncm), _ton(ton), _qtd(qtd)
        uf = _uf(uf_orig)
        if uf not in UFS_ORIGEM:
            raise ErroFonte(f"painel ANTT: UF de origem fora do recorte {uf!r}")
        # -1 = município não identificado (UF conhecida)
        if orig == -1:
            cod, nome = f"NI-{uf}", f"(município não identificado, {uf})"
        elif isinstance(orig, int) and not isinstance(orig, bool) and 1100000 <= orig <= 5399999:
            cod, nome = str(orig), str(nome_orig or "(sem nome)")[:80]
        else:
            raise ErroFonte(f"painel ANTT: município de origem inválido {orig!r} ({uf_orig!r})")
        if (dest, ncm, cod) in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada {dest} {ncm} {cod}")
        vistos.add((dest, ncm, cod))
        hub = DESTINOS[dest]
        hnome, huf, _ = DESTINOS_BOLETIM[hub]
        extra = {**EXTRA_BASE, "destino": hnome, "uf_destino": huf, "municipio_destino": dest,
                 "origem_municipio": nome, "uf_origem": uf, "ncm4": ncm, "produto": PRODUTOS[ncm], "mdfes": q,
                 "data_coleta": agora.isoformat()}
        regs.append(obs(fonte=NOME, serie="antt_mdfe.chegada_origem_t", entidade=f"{dest}|{ncm}|{cod}",
                        referencia=mes, valor=t, unidade="t", natureza="INFORMADO", extra=extra))
        s = soma[(hub, ncm)]
        s[0] += t
        s[1] += q
        s[2][cod] += t
        s[3][cod] = (nome, uf)
        if orig in ROTA_ORIGENS and ncm in GRAOS_ROTA:
            r = rota[(ROTA_ORIGENS[orig], hub)]
            r[0] += t
            r[1] += q
            r[2][PRODUTOS[ncm]] += t
    for (hub, ncm), (t, q, por_cod, nomes) in soma.items():
        hnome, huf, _ = DESTINOS_BOLETIM[hub]
        top = _top([(v, *nomes[c]) for c, v in por_cod.items()])
        regs.append(obs(fonte=NOME, serie="antt_mdfe.chegada_t", entidade=f"{hub}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"{hnome} ({huf})", "uf": huf, "ncm4": ncm,
                               "produto": PRODUTOS[ncm], "mdfes": q, "origens": len(por_cod),
                               "principais": top, "data_coleta": agora.isoformat()}))
    for (orig, hub), (t, q, por_prod) in rota.items():
        hnome, huf, _ = DESTINOS_BOLETIM[hub]
        regs.append(obs(fonte=NOME, serie="antt_mdfe.rota_t", entidade=f"{orig}|{hub}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"{orig} → {hnome}", "mdfes": q,
                               "principais": _top([(v, p, None) for p, v in por_prod.items()]),
                               "data_coleta": agora.isoformat()}))
    return regs


def ler_saidas(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    regs, vistos = [], set()
    total = defaultdict(lambda: [Decimal(0), 0, []])   # (uf origem, ncm)
    for per, uf_ori, uf_dest, ncm, ton, qtd in linhas:
        _mes_ms(per, mes)
        ncm, t, q = _ncm(ncm), _ton(ton), _qtd(qtd)
        uo = _uf(uf_ori)
        if uo not in UFS_ORIGEM:
            raise ErroFonte(f"painel ANTT: UF de origem fora do recorte {uo!r}")
        ud = _uf(uf_dest) if uf_dest is not None else "NI"
        if (uo, ud, ncm) in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada {uo} {ud} {ncm}")
        vistos.add((uo, ud, ncm))
        regs.append(obs(fonte=NOME, serie="antt_mdfe.saida_t", entidade=f"{uo}>{ud}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"{uo} → {ud}", "uf": uo, "ncm4": ncm, "produto": PRODUTOS[ncm],
                               "mdfes": q, "data_coleta": agora.isoformat()}))
        s = total[(uo, ncm)]
        s[0] += t
        s[1] += q
        s[2].append((t, ud, None))
    for (uo, ncm), (t, q, ufs) in total.items():
        regs.append(obs(fonte=NOME, serie="antt_mdfe.saida_t", entidade=f"{uo}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"Saídas de {uo}", "uf": uo, "ncm4": ncm,
                               "produto": PRODUTOS[ncm], "mdfes": q, "principais": _top(ufs),
                               "data_coleta": agora.isoformat()}))
    return regs


def _municipio(v, campo: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not (v == -1 or 1100000 <= v <= 5399999):
        raise ErroFonte(f"painel ANTT: município de {campo} inválido {v!r}")
    return v


def ler_fertilizantes(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    """Fertilizantes (NCM 3102-3105) saindo de Rondonópolis, Sorriso, Sinop e Itaituba, por destino."""
    regs, vistos = [], set()
    total = defaultdict(lambda: [Decimal(0), 0, defaultdict(Decimal), {}])   # (origem, ncm)
    for per, orig, dest, nome_dest, uf_dest, ncm, ton, qtd in linhas:
        _mes_ms(per, mes)
        orig = _municipio(orig, "origem")
        dest = dest if dest == EXTERIOR else _municipio(dest, "destino")
        if orig not in ORIGENS_FERT:
            raise ErroFonte(f"painel ANTT: origem de fertilizante fora do recorte {orig!r}")
        ncm, t, q = _ncm(ncm, FERTILIZANTES), _ton(ton), _qtd(qtd)
        ud = "EX" if dest == EXTERIOR else _uf(uf_dest) if uf_dest is not None else "NI"
        if dest == EXTERIOR:
            cod, nome = "EX", "(exterior)"
        elif dest == -1:
            cod, nome = f"NI-{ud}", f"(município não identificado, {ud})"
        else:
            cod, nome = str(dest), str(nome_dest or "(sem nome)")[:80]
        if (orig, ncm, cod) in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada {orig} {ncm} {cod}")
        vistos.add((orig, ncm, cod))
        onome = ORIGENS_FERT[orig]
        regs.append(obs(fonte=NOME, serie="antt_mdfe.fertilizante_od_t", entidade=f"{orig}|{ncm}|{cod}",
                        referencia=mes, valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "origem_municipio": onome, "destino_municipio": nome, "uf_destino": ud,
                               "ncm4": ncm, "produto": FERTILIZANTES[ncm], "mdfes": q,
                               "data_coleta": agora.isoformat()}))
        s = total[(orig, ncm)]
        s[0] += t
        s[1] += q
        s[2][cod] += t
        s[3][cod] = (nome, None if ud in ("NI", "EX") else ud)
    for (orig, ncm), (t, q, por_cod, nomes) in total.items():
        regs.append(obs(fonte=NOME, serie="antt_mdfe.fertilizante_t", entidade=f"{orig}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": ORIGENS_FERT[orig], "ncm4": ncm, "produto": FERTILIZANTES[ncm],
                               "mdfes": q, "destinos": len(por_cod),
                               "principais": _top([(v, *nomes[c]) for c, v in por_cod.items()], TOP_DESTINOS_FERT),
                               "data_coleta": agora.isoformat()}))
    return regs


def ler_mercado_interno(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    """Origem MT -> cada município de destino (ou UF sem município / exterior), por NCM de 8 dígitos.

    Um registro por combinação, sem totais (UF e Brasil saem por soma no SQL, do mesmo grão).
    Carga sem NCM de 8 dígitos fica no subgrupo ("NCM8 não informado"), nunca rateada.
    Leitura correta: o mês inteiro da ÚLTIMA coleta (QUALIFY data_coleta = MAX(data_coleta) OVER
    (PARTITION BY serie, data_referencia)), não o mais recente por entidade: quando o painel revisa o mês,
    combinação que sumiu não pode sobrar de coleta antiga e ser somada em dobro."""
    regs, vistos = [], set()
    for per, uf_ori, uf_dest, dest, nome_dest, sub, ncm8, ton, qtd in linhas:
        _mes_ms(per, mes)
        if _uf(uf_ori) != "MT":
            raise ErroFonte(f"painel ANTT: UF de origem fora do recorte {uf_ori!r}")
        sub, t, q = _ncm(sub, MI_PRODUTOS), _ton(ton), _qtd(qtd)
        if ncm8 is not None and not (isinstance(ncm8, str) and re.fullmatch(r"\d{8}", ncm8) and ncm8[:4] == sub):
            raise ErroFonte(f"painel ANTT: NCM {ncm8!r} incoerente com o subgrupo {sub}")
        dest = dest if dest == EXTERIOR else _municipio(dest, "destino")
        ud = "EX" if dest == EXTERIOR else _uf(uf_dest) if uf_dest is not None else "NI"
        if dest not in (EXTERIOR, -1) and UF_IBGE.get(dest // 100000) != ud:
            raise ErroFonte(f"painel ANTT: UF {ud!r} incoerente com o município {dest}")
        if dest == EXTERIOR:
            cod, gran, nome = "EX", "exterior", "(exterior)"
        elif dest == -1:
            cod, gran, nome = f"NI-{ud}", "uf_sem_municipio", f"(município não identificado, {ud})"
        else:
            limpo = re.sub(r"[\x00-\x1f\x7f]", "", nome_dest) if isinstance(nome_dest, str) else ""
            cod, gran, nome = str(dest), "municipio", (limpo or "(sem nome)")[:80]
        chave = (cod, ncm8 or f"{sub}*")
        if chave in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada MT>{cod} {chave[1]}")
        vistos.add(chave)
        regs.append(obs(fonte=NOME, serie="antt_mdfe.mi_destino_t", entidade=f"MT>{cod}|{chave[1]}",
                        referencia=mes, valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "uf_origem": "MT", "uf_destino": ud,
                               "cod_ibge_destino": dest if gran == "municipio" else None,
                               "municipio_destino": nome, "granularidade_geografica": gran,
                               "ncm4": sub, "ncm8": ncm8, "nivel_ncm": 8 if ncm8 else 4,
                               "produto": MI_PRODUTOS[sub], "mdfes": q,
                               "carga_propria": "incluída (painel sem filtro)",
                               "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        resp = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErroFonte("painel ANTT: JSON inválido") from exc
    mes = date.fromisoformat(pedido.contexto["mes"])
    if pedido.contexto["tipo"] == "chegadas":
        return ler_chegadas(linhas_dsr(resp, [s["Name"] for s in SELECT_CHEGADAS]), mes, agora)
    if pedido.contexto["tipo"] == "mercado_interno":
        return ler_mercado_interno(linhas_dsr(resp, [s["Name"] for s in SELECT_MI]), mes, agora)
    if pedido.contexto["tipo"] == "fertilizantes":
        return ler_fertilizantes(linhas_dsr(resp, [s["Name"] for s in SELECT_FERT]), mes, agora)
    return ler_saidas(linhas_dsr(resp, [s["Name"] for s in SELECT_SAIDAS]), mes, agora)
