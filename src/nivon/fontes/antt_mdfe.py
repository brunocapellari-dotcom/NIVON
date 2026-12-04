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

Séries (toneladas, natureza INFORMADO: declarada pelo emitente do MDF-e):
  antt_mdfe.chegada_origem_t  destino|ncm4|município de origem (detalhe, para análise)
  antt_mdfe.chegada_t         destino|ncm4 (soma das origens; principais origens no extra)
  antt_mdfe.saida_mt_t        UF de destino|ncm4 e total|ncm4, origem em MT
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
SERIES = frozenset({"antt_mdfe.chegada_origem_t", "antt_mdfe.chegada_t", "antt_mdfe.saida_mt_t"})
HISTORICO_MIN = date(2024, 7, 1)  # primeiro mês do painel
MESES_RECENTES = 3                 # coleta diária: o painel completa/revisa os últimos meses
PAUSA_S = 2
MAX_LINHAS = 30000

# código IBGE do município de destino -> (nome, UF): terminais ferroviários, hidroviários e portos
DESTINOS = {
    5107602: ("Rondonópolis", "MT"), 5100300: ("Alto Araguaia", "MT"), 5100607: ("Alto Taquari", "MT"),
    5104609: ("Itiquira", "MT"), 1503606: ("Itaituba (Miritituba)", "PA"), 1100205: ("Porto Velho", "RO"),
    1506807: ("Santarém", "PA"), 1501303: ("Barcarena", "PA"), 1301902: ("Itacoatiara", "AM"),
    1600600: ("Santana", "AP"), 2111300: ("São Luís", "MA"), 1715705: ("Palmeirante", "TO"),
    1718204: ("Porto Nacional", "TO"), 5220405: ("São Simão", "GO"), 3548500: ("Santos", "SP"),
    3518701: ("Guarujá", "SP"), 4118204: ("Paranaguá", "PR"),
}
# NCM (4 dígitos, subgrupo do painel) -> produto
PRODUTOS = {
    "1201": "Soja", "1005": "Milho", "2304": "Farelo de soja", "1507": "Óleo de soja", "5201": "Algodão",
    "1701": "Açúcar", "2207": "Etanol", "1001": "Trigo", "1007": "Sorgo", "2303": "DDG e resíduos",
    "3102": "Fertilizantes nitrogenados", "3103": "Fertilizantes fosfatados", "3104": "Fertilizantes potássicos",
    "3105": "Fertilizantes NPK/MAP", "2710": "Combustíveis (diesel etc.)",
}
TOP_ORIGENS = 5

_TAB = {"Name": "m", "Entity": "MDFE_SAS_MOVIMENTACAO", "Type": 0}
_ORIG = {"Name": "o", "Entity": "MDFE_M_MUNICIPIOORIGEM", "Type": 0}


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


def _filtros_mes(m: date) -> list:
    return [_cmp("m", "periodo", 2, f"datetime'{m.isoformat()}T00:00:00'"),
            _cmp("m", "periodo", 3, f"datetime'{_proximo(m).isoformat()}T00:00:00'"),
            _em("m", "NCMSUBGRUPO", [f"'{p}'" for p in PRODUTOS])]


SELECT_CHEGADAS = [_sel("m", "periodo"), _sel("m", "MUNCODDESTINO"), _sel("m", "MUNCODORIGEM"),
                   _sel("o", "municipioorigemdesc"), _sel("m", "SG_UFINI"), _sel("m", "NCMSUBGRUPO"),
                   _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]
SELECT_SAIDAS = [_sel("m", "periodo"), _sel("m", "SG_UFFIM"), _sel("m", "NCMSUBGRUPO"),
                 _soma("m", "CARGAEMTON"), _soma("m", "CONTCHAVESMDFE")]


def _pedido(tipo: str, m: date) -> Pedido:
    if tipo == "chegadas":
        corpo = _corpo([_TAB, _ORIG], SELECT_CHEGADAS,
                       [_em("m", "MUNCODDESTINO", [f"{c}L" for c in DESTINOS]), *_filtros_mes(m)])
    else:
        corpo = _corpo([_TAB], SELECT_SAIDAS, [_em("m", "SG_UFINI", ["'MT'"]), *_filtros_mes(m)])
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
    return [_pedido(t, m) for m in meses(agora, env) for t in ("chegadas", "saidas")]


def linhas_dsr(resp: dict, nomes_esperados: list[str]) -> list[list]:
    """Decodifica o formato DSR do Power BI (repetição R, nulos Ø, dicionários) com validação estrita."""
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


def _ncm(v) -> str:
    if v not in PRODUTOS:
        raise ErroFonte(f"painel ANTT: NCM fora do recorte {v!r}")
    return v


def _uf(v) -> str:
    if not isinstance(v, str) or not re.fullmatch(r"[A-Z]{2}", v):
        raise ErroFonte(f"painel ANTT: UF inválida {v!r}")
    return v


EXTRA_BASE = {"origem": "ANTT Painel de Movimentação de Cargas (MDF-e + RNTRC), consulta pública Power BI",
              "painel": "https://www.gov.br/antt/pt-br/assuntos/cargas/dadostrc/movimentacao-de-cargas"}


def ler_chegadas(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    regs, soma = [], defaultdict(lambda: [Decimal(0), 0, []])
    vistos = set()
    for per, dest, orig, nome_orig, uf_orig, ncm, ton, qtd in linhas:
        _mes_ms(per, mes)
        if dest not in DESTINOS:
            raise ErroFonte(f"painel ANTT: destino fora do recorte {dest!r}")
        ncm, t, q = _ncm(ncm), _ton(ton), _qtd(qtd)
        uf = _uf(uf_orig) if uf_orig is not None else "--"
        # -1 = município não identificado (UF conhecida); 9999999 = exterior (UF "EX")
        if orig == -1:
            cod, nome = f"NI-{uf}", f"(município não identificado, {uf})"
        elif orig == 9999999 and uf == "EX":
            cod, nome = "EX", "(exterior)"
        elif isinstance(orig, int) and not isinstance(orig, bool) and 1100000 <= orig <= 5399999:
            cod, nome = str(orig), str(nome_orig or "(sem nome)")[:80]
        else:
            raise ErroFonte(f"painel ANTT: município de origem inválido {orig!r} ({uf_orig!r})")
        if (dest, ncm, cod) in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada {dest} {ncm} {cod}")
        vistos.add((dest, ncm, cod))
        dnome, duf = DESTINOS[dest]
        extra = {**EXTRA_BASE, "destino": dnome, "uf_destino": duf, "origem_municipio": nome, "uf_origem": uf,
                 "ncm4": ncm, "produto": PRODUTOS[ncm], "mdfes": q, "data_coleta": agora.isoformat()}
        regs.append(obs(fonte=NOME, serie="antt_mdfe.chegada_origem_t", entidade=f"{dest}|{ncm}|{cod}",
                        referencia=mes, valor=t, unidade="t", natureza="INFORMADO", extra=extra))
        s = soma[(dest, ncm)]
        s[0] += t
        s[1] += q
        s[2].append((t, nome, uf))
    for (dest, ncm), (t, q, origens) in soma.items():
        dnome, duf = DESTINOS[dest]
        top = [{"nome": n, "uf": u, "t": v} for v, n, u in sorted(origens, key=lambda x: (-x[0], x[1]))[:TOP_ORIGENS]]
        regs.append(obs(fonte=NOME, serie="antt_mdfe.chegada_t", entidade=f"{dest}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"{dnome} ({duf})", "uf": duf, "ncm4": ncm,
                               "produto": PRODUTOS[ncm], "mdfes": q, "origens": len(origens),
                               "principais": top, "data_coleta": agora.isoformat()}))
    return regs


def ler_saidas(linhas: list[list], mes: date, agora: datetime) -> list[dict]:
    regs, total, vistos = [], defaultdict(lambda: [Decimal(0), 0, []]), set()
    for per, uf_dest, ncm, ton, qtd in linhas:
        _mes_ms(per, mes)
        ncm, t, q = _ncm(ncm), _ton(ton), _qtd(qtd)
        uf = _uf(uf_dest) if uf_dest is not None else "NI"
        if (uf, ncm) in vistos:
            raise ErroFonte(f"painel ANTT: linha duplicada {uf} {ncm}")
        vistos.add((uf, ncm))
        regs.append(obs(fonte=NOME, serie="antt_mdfe.saida_mt_t", entidade=f"{uf}|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": f"MT → {uf}", "uf": uf, "ncm4": ncm, "produto": PRODUTOS[ncm],
                               "mdfes": q, "data_coleta": agora.isoformat()}))
        s = total[ncm]
        s[0] += t
        s[1] += q
        s[2].append((t, uf))
    for ncm, (t, q, ufs) in total.items():
        top = [{"nome": u, "t": v} for v, u in sorted(ufs, key=lambda x: (-x[0], x[1]))[:TOP_ORIGENS]]
        regs.append(obs(fonte=NOME, serie="antt_mdfe.saida_mt_t", entidade=f"total|{ncm}", referencia=mes,
                        valor=t, unidade="t", natureza="INFORMADO",
                        extra={**EXTRA_BASE, "nome": "Saídas de MT (total)", "ncm4": ncm, "produto": PRODUTOS[ncm],
                               "mdfes": q, "principais": top, "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        resp = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErroFonte("painel ANTT: JSON inválido") from exc
    mes = date.fromisoformat(pedido.contexto["mes"])
    if pedido.contexto["tipo"] == "chegadas":
        return ler_chegadas(linhas_dsr(resp, [s["Name"] for s in SELECT_CHEGADAS]), mes, agora)
    return ler_saidas(linhas_dsr(resp, [s["Name"] for s in SELECT_SAIDAS]), mes, agora)
