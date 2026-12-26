"""Referências estáticas versionadas: cotas ANA, rotas de frete e cadastro agroindustrial de MT
(config/*.yaml, JSON válido).

Regras: valor numérico só com fonte oficial; ausência é None; nada estimado.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from .periodo import anterior_ao_inicio

from nivon.nucleo.config import RAIZ

COTAS = RAIZ / "config" / "cotas_referencia_ana.yaml"
FRETES = RAIZ / "config" / "fretes_rotas.yaml"
CADASTRO = RAIZ / "config" / "cadastro_agroindustrial_mt.yaml"


class ErroReferencia(ValueError):
    pass


def _ler(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def cotas_ana(caminho=COTAS) -> dict:
    d = _ler(caminho)
    for est, e in d["estacoes"].items():
        for tipo, c in e["cotas"].items():
            if c["cota_cm"] is not None and not (c["fonte_oficial"] and c["url"] and c["data_documento"]):
                raise ErroReferencia(f"{est}/{tipo}: cota sem fonte oficial, URL e data")
    return d


VEICULOS = {"carreta_6_eixos", "bitrem_7_eixos", "rodotrem_9_eixos"}
# rotas prioritárias do boletim (decisão do dono, 16/12/2026): fixas no código para a config não encolher a
# lista; rotas além destas são aceitas (históricas), nenhuma é descartada
ROTAS_PRIORITARIAS = ("sorriso_rondonopolis", "sorriso_dom_aquino", "sorriso_itiquira", "sorriso_alto_araguaia",
                      "sorriso_uberaba", "sorriso_paranagua", "sorriso_santos", "sinop_miritituba",
                      "sapezal_porto_velho")
CARROCERIAS = ("cacamba", "graneleiro")


def fretes(caminho=FRETES) -> dict:
    d = _ler(caminho)
    prio = (d.get("rotas_prioritarias") or {}).get("ids")
    if not isinstance(prio, list) or prio != list(ROTAS_PRIORITARIAS):
        raise ErroReferencia(f"rotas_prioritarias deve ser exatamente {ROTAS_PRIORITARIAS}")
    faltam = [x for x in ROTAS_PRIORITARIAS if x not in d["rotas"]]
    if faltam:
        raise ErroReferencia(f"rotas prioritárias ausentes: {faltam}")
    if set(d["veiculos_antt"]) != VEICULOS:
        raise ErroReferencia("o piso ANTT cobre exatamente carreta 6, bitrem 7 e rodotrem 9 eixos")
    p = d["piso_antt"]
    for nome, v in d["veiculos_antt"].items():
        if set(v["capacidade_liquida_t"]) != set(CARROCERIAS):
            raise ErroReferencia(f"{nome}: capacidade por carroceria deve ter {CARROCERIAS}")
        caps = [c for c in v["capacidade_liquida_t"].values() if c is not None]
        if caps and not _fonte_ok(v["fonte_capacidade"]):
            raise ErroReferencia(f"{nome}: capacidade sem fonte, data e classe")
        if v["pbtc_t"] is not None and any(c >= v["pbtc_t"] for c in caps):
            raise ErroReferencia(f"{nome}: carga líquida não pode igualar ou passar o PBTC")
        if (v["ccd_rs_km"] is not None or v["cc_rs"] is not None) and not (
                p["resolucao"] and p["url"] and p["data_documento"]):
            raise ErroReferencia("coeficientes ANTT sem resolução, URL e data")
    for rid, r in d["rotas"].items():
        if r["distancia_km"] is not None and not _fonte_ok(r.get("fonte_distancia")):
            raise ErroReferencia(f"{rid}: distância sem fonte, data e classe")
        if r["pedagio_rs_eixo"] is not None and not _fonte_ok(r.get("fonte_pedagio")):
            raise ErroReferencia(f"{rid}: pedágio sem fonte, data e classe")
        if not r.get("origem") or not r.get("destino"):
            raise ErroReferencia(f"{rid}: rota sem origem e destino")
        pg = r.get("pedagio")
        if not isinstance(pg, dict) or not pg.get("trajeto"):
            raise ErroReferencia(f"{rid}: pedágio sem trajeto")
        if pg.get("pracas") is None:
            # trajeto ainda não levantado: praça e tarifa pendentes (nunca lista vazia, que diria "sem praça")
            if r["pedagio_rs_eixo"] is not None:
                raise ErroReferencia(f"{rid}: pedágio com valor e praças não levantadas")
            continue
        if not isinstance(pg["pracas"], list):
            raise ErroReferencia(f"{rid}: pedágio sem lista de praças")
        ids = [x["id_sem_parar"] for x in pg["pracas"]]
        if len(ids) != len(set(ids)):
            raise ErroReferencia(f"{rid}: praça de pedágio repetida no trajeto")
        for x in pg["pracas"]:
            if x["concessao"] == "artesp":
                if x["praca"] is not None:
                    raise ErroReferencia(f"{rid}: praça ARTESP sem tarifa automática deve ter praca=None")
            elif x["concessao"] not in d["pedagio"]["concessoes"] or not isinstance(x["praca"], int):
                raise ErroReferencia(f"{rid}: praça {x['id_sem_parar']} sem concessão ANTT/número válidos")
    return d


CLASSES = ("OBSERVADO", "INFORMADO", "ESTIMADO")


def _fonte_ok(f) -> bool:
    return bool(isinstance(f, dict) and f.get("fonte") and f.get("data") and f.get("classe") in CLASSES)


def _classe(*fontes) -> str:
    """Classe do resultado = a mais fraca entre os insumos (ESTIMADO > INFORMADO > OBSERVADO)."""
    cls = [f["classe"] for f in fontes if f]
    return max(cls, key=CLASSES.index) if cls else "OBSERVADO"


def _dec(x):
    return Decimal(str(x))


def _capacidade(v, carroceria):
    if carroceria not in CARROCERIAS:
        raise ErroReferencia(f"carroceria desconhecida: {carroceria}")
    return v["capacidade_liquida_t"][carroceria]


def piso_antt_rs_t(rota_id: str, veiculo: str, carroceria: str, ref: dict | None = None) -> Decimal | None:
    """Piso mínimo (R$/t) = (CCD × km + CC) / carga líquida usual. None se algum insumo faltar."""
    ref = ref or fretes()
    km = ref["rotas"][rota_id]["distancia_km"]
    v = ref["veiculos_antt"][veiculo]
    cap = _capacidade(v, carroceria)
    if None in (km, v["ccd_rs_km"], v["cc_rs"], cap):
        return None
    total = _dec(v["ccd_rs_km"]) * _dec(km) + _dec(v["cc_rs"])
    return (total / _dec(cap)).quantize(Decimal("0.01"))


def pedagio_rs_t(rota_id: str, veiculo: str, carroceria: str, ref: dict | None = None) -> Decimal | None:
    """Pedágio (R$/t) = tarifa por eixo da rota × eixos / carga líquida usual. None se faltar insumo."""
    ref = ref or fretes()
    tarifa = ref["rotas"][rota_id]["pedagio_rs_eixo"]
    v = ref["veiculos_antt"][veiculo]
    cap = _capacidade(v, carroceria)
    if None in (tarifa, cap):
        return None
    return (_dec(tarifa) * v["eixos"] / _dec(cap)).quantize(Decimal("0.01"))


def custos_rota(rota_id: str, ref: dict | None = None) -> dict[str, dict]:
    """Piso ANTT e pedágio em R$/t por veículo e carroceria, com a classe de cada número."""
    ref = ref or fretes()
    r = ref["rotas"][rota_id]
    out = {}
    for v in sorted(VEICULOS):
        cap = ref["veiculos_antt"][v]["fonte_capacidade"]
        out[v] = {c: {"piso_antt_rs_t": piso_antt_rs_t(rota_id, v, c, ref),
                      "classe_piso": _classe(cap, r.get("fonte_distancia")),
                      "pedagio_rs_t": pedagio_rs_t(rota_id, v, c, ref),
                      "classe_pedagio": _classe(cap, r.get("fonte_pedagio"))} for c in CARROCERIAS}
    return out


def ler_entrada_fretes(conteudo: bytes, ref: dict | None = None) -> list[dict]:
    """CSV informado pelo Bruno -> observações INFORMADO. Célula vazia = None (nunca 0)."""
    ref = ref or fretes()
    leitor = csv.DictReader(io.StringIO(conteudo.decode("utf-8-sig")))
    if leitor.fieldnames != ref["entrada_fretes"]["colunas"]:
        raise ErroReferencia("colunas do CSV de fretes divergentes do contrato")
    out, vistos = [], set()
    for lin in leitor:
        rota = lin["rota_id"].strip()
        if rota not in ref["rotas"]:
            raise ErroReferencia(f"rota desconhecida: {rota}")
        try:
            d = date.fromisoformat(lin["data_referencia"].strip())
        except ValueError as exc:
            raise ErroReferencia("data_referencia inválida") from exc
        if (rota, d) in vistos:
            raise ErroReferencia(f"linha duplicada: {rota} {d}")
        vistos.add((rota, d))
        bruto = (lin["frete_mercado_rs_t"] or "").strip().replace(",", ".")
        try:
            valor = Decimal(bruto) if bruto else None
        except InvalidOperation as exc:
            raise ErroReferencia(f"valor inválido em {rota}") from exc
        if valor is not None and valor <= 0:
            raise ErroReferencia(f"frete não positivo em {rota}")
        out.append({"serie": "fretes_informados.frete_mercado", "entidade": rota, "data_referencia": d,
                    "valor": valor, "unidade": "R$/t", "classe": "INFORMADO",
                    "direito_uso": "informado_bruno", "informante": (lin["informante"] or "").strip() or None})
    return out


# --- Cadastro agroindustrial de MT -------------------------------------------------------------
CLASSES_CADASTRO = ("HOMOLOGADO_OPERACIONAL", "HOMOLOGADO_HISTORICO", "HOMOLOGADO_PROJETADO", "REALIZADO",
                    "PENDENTE", "DIVERGENTE", "QUARENTENA", "ABAIXO_DO_CORTE")
_TIPO_POR_CLASSE = {"HOMOLOGADO_OPERACIONAL": {"instalada"}, "HOMOLOGADO_HISTORICO": {"instalada", "historica"},
                    "HOMOLOGADO_PROJETADO": {"projetada"}, "REALIZADO": {"realizada"}}
PUBLICAVEIS = frozenset(_TIPO_POR_CLASSE)          # fixo no código: a config não pode alargar
_MEDIDAS = {"t/dia", "t/ano", "t/safra", "t", "m3", "m3/dia"}
_MEDIDAS_HOMOLOGAVEIS = {"t/dia", "t/ano", "t/safra", "m3", "m3/dia"}  # "t" sem período nunca homologa
_TEXTO_MAX, _URL_MAX = 300, 500
ARQUIVO_CSV = "NIVON_agroindustrial_evidencias_2026-12-11.csv"


def _data_ok(x) -> bool:
    if x is None:
        return True
    try:
        date.fromisoformat(x)
    except (TypeError, ValueError):
        return False
    return True


def _texto_ok(x, n=_TEXTO_MAX) -> bool:
    """Texto vindo de pesquisa externa: sem caracteres de controle/formatação (bidi) e com teto."""
    return x is None or (isinstance(x, str) and len(x) <= n
                         and not any(unicodedata.category(c) in ("Cc", "Cf") for c in x))


def _url_ok(u) -> bool:
    if u is None:
        return True
    if not (isinstance(u, str) and len(u) <= _URL_MAX and _texto_ok(u, _URL_MAX)):
        return False
    p = urlsplit(u)
    return p.scheme == "https" and bool(p.hostname) and p.username is None and p.password is None


def natureza_cadastro(e: dict) -> str:
    """Natureza NIVON da evidência: projeção = PROJETADO; demais = INFORMADO (declarado pela empresa/órgão)."""
    return "PROJETADO" if e["tipo_capacidade"] == "projetada" else "INFORMADO"


def cadastro_agroindustrial(caminho=CADASTRO) -> dict:
    """Valida o cadastro: classe coerente com fonte/data/conferência, nada de zero no lugar de ausência,
    corte de 500 t/dia só em t/dia, divergências simétricas, sem duplicata e toda linha do CSV rastreada.
    Texto externo sem caractere de controle e com teto; URL só https, sem usuário/senha."""
    d = _ler(caminho)
    if not (isinstance(d.get("versao"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d+", d["versao"])):
        raise ErroReferencia("versao do cadastro fora do formato AAAA-MM-DD.N")
    versao_em = date.fromisoformat(d["versao"][:10])
    rg = d["regras"]
    if (tuple(rg["classes"]) != CLASSES_CADASTRO or rg["converter_t_ano_para_t_dia"] is not False
            or set(rg["publicavel"]) != PUBLICAVEIS):
        raise ErroReferencia("regras do cadastro divergentes do contrato")
    corte = _dec(rg["corte_t_dia"])
    limite_operacional = versao_em.replace(year=versao_em.year - int(rg["janela_operacional_anos"]))
    unid = d["unidades"]
    for uid, u in unid.items():
        if not (re.fullmatch(r"[a-z0-9_]{1,80}", uid)
                and all(_texto_ok(u[k], 120) for k in ("nome", "empresa", "municipio", "tipo_planta"))):
            raise ErroReferencia(f"{uid}: identificador ou texto da unidade inválido")
        for c in u["cnpj_anp"] + u["cnpj_csv"]:
            if not (isinstance(c, str) and len(c) == 14 and c.isdigit()):
                raise ErroReferencia(f"{uid}: CNPJ inválido")
    ev = {e["id"]: e for e in d["evidencias"]}
    if len(ev) != len(d["evidencias"]):
        raise ErroReferencia("id de evidência repetido")
    linhas = [e["linha_csv"] for e in d["evidencias"]] + [x["linha_csv"] for x in d["lacunas"]]
    if sorted(linhas) != list(range(d["origem"]["linhas_evidencias"])):
        raise ErroReferencia("linhas do CSV sem rastreio, repetidas ou fora do arquivo")
    for x in d["lacunas"]:
        if not (_url_ok(x["fonte_url"]) and _texto_ok(x["indicador"], 80) and _texto_ok(x["observacao"])):
            raise ErroReferencia(f"lacuna da linha {x['linha_csv']}: texto ou URL inválidos")
        if x["unidade"] not in unid:
            raise ErroReferencia(f"lacuna de unidade desconhecida: {x['unidade']}")
    vistos = set()
    for i, e in ev.items():
        cl = e["classificacao"]
        if cl not in CLASSES_CADASTRO:
            raise ErroReferencia(f"{i}: classe desconhecida {cl}")
        if e["unidade"] not in unid:
            raise ErroReferencia(f"{i}: unidade desconhecida")
        if not (_url_ok(e["fonte_url"]) and _texto_ok(e["verificacao"]["como"])
                and all(_texto_ok(e[k]) for k in ("indicador", "fonte_nome", "trecho", "motivo", "periodo"))):
            raise ErroReferencia(f"{i}: texto externo ou URL inválidos")
        ref, pub = e["data_referencia"], e["data_publicacao"]
        if not (_data_ok(ref) and _data_ok(pub) and _data_ok(e["verificacao"]["em"])):
            raise ErroReferencia(f"{i}: data inválida")
        if ref and pub and ref > pub and e["tipo_capacidade"] != "projetada":
            raise ErroReferencia(f"{i}: referência depois da publicação")
        if e["valor"] is None:
            if cl != "QUARENTENA":
                raise ErroReferencia(f"{i}: sem valor só em QUARENTENA")
        else:
            try:
                v = Decimal(e["valor"])
            except (InvalidOperation, TypeError) as exc:
                raise ErroReferencia(f"{i}: valor inválido") from exc
            if not v.is_finite() or v <= 0:
                raise ErroReferencia(f"{i}: valor não positivo (ausência é null, nunca zero)")
            if e["unidade_medida"] not in _MEDIDAS:
                raise ErroReferencia(f"{i}: unidade de medida desconhecida")
        if cl in _TIPO_POR_CLASSE:
            ver = e["verificacao"]
            if ver["status"] != "conferida" or not ver["em"] or not ver["como"]:
                raise ErroReferencia(f"{i}: {cl} exige conferência registrada")
            if e["fonte_nivel"] not in ("a", "b") or not e["fonte_url"]:
                raise ErroReferencia(f"{i}: {cl} exige fonte nível a/b com URL https")
            if not (ref or pub or e["periodo"]):
                raise ErroReferencia(f"{i}: {cl} exige data ou período")
            if e["tipo_capacidade"] not in _TIPO_POR_CLASSE[cl]:
                raise ErroReferencia(f"{i}: {cl} incompatível com tipo {e['tipo_capacidade']}")
            if e["unidade_medida"] not in _MEDIDAS_HOMOLOGAVEIS:
                raise ErroReferencia(f"{i}: {cl} exige período explícito na unidade")
        if cl == "HOMOLOGADO_OPERACIONAL" and not (ref or pub) or (
                cl == "HOMOLOGADO_OPERACIONAL" and date.fromisoformat(ref or pub) < limite_operacional):
            raise ErroReferencia(f"{i}: operacional exige data dentro da janela de {rg['janela_operacional_anos']} anos")
        if cl == "ABAIXO_DO_CORTE" and not (e["unidade_medida"] == "t/dia" and Decimal(e["valor"]) < corte):
            raise ErroReferencia(f"{i}: corte de {corte} t/dia só se aplica a valor em t/dia abaixo dele")
        if (cl == "DIVERGENTE") != bool(e["divergente_com"]):
            raise ErroReferencia(f"{i}: DIVERGENTE exige par e só DIVERGENTE tem par")
        for j in e["divergente_com"]:
            o = ev.get(j)
            if (not o or i not in o["divergente_com"] or (o["unidade"], o["indicador"]) != (e["unidade"], e["indicador"])
                    or Decimal(o["valor"]) == Decimal(e["valor"])):
                raise ErroReferencia(f"{i}: divergência com {j} não é simétrica, do mesmo indicador e de valor diferente")
        for c in e["correcoes"]:
            if c.get("campo") not in e or e[c["campo"]] != c["para"] or not c.get("motivo"):
                raise ErroReferencia(f"{i}: correção não aplicada ou sem motivo")
        chave = (e["unidade"], e["indicador"], None if e["valor"] is None else Decimal(e["valor"]),
                 e["unidade_medida"], e["tipo_capacidade"], e["fonte_url"])
        if chave in vistos:
            raise ErroReferencia(f"{i}: evidência duplicada")
        vistos.add(chave)
    return d


def capacidades_por_unidade(d: dict | None = None) -> dict[str, dict[str, list[dict]]]:
    """Unidade -> classe publicável -> evidências. Nunca soma nem converte; datas e período separados."""
    d = d or cadastro_agroindustrial()
    out: dict[str, dict[str, list[dict]]] = {}
    for e in d["evidencias"]:
        if e["classificacao"] in PUBLICAVEIS and not anterior_ao_inicio(e["data_referencia"]):
            out.setdefault(e["unidade"], {}).setdefault(e["classificacao"], []).append(
                {"id": e["id"], "indicador": e["indicador"], "valor": Decimal(e["valor"]),
                 "unidade_medida": e["unidade_medida"], "tipo_capacidade": e["tipo_capacidade"],
                 "natureza": natureza_cadastro(e), "data_referencia": e["data_referencia"],
                 "data_publicacao": e["data_publicacao"], "periodo": e["periodo"], "motivo": e["motivo"]})
    return out


def sha256_cadastro(caminho=CADASTRO) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def linhas_cadastro_bq(d: dict, *, carregado_em: str, sha256: str) -> list[dict]:
    """Uma linha por linha do CSV dentro do período para nivon_silver.cadastro_agroindustrial_evidencias (lacuna = valor NULL).
    A tabela acumula versões (append); a vigente é a de config_sha256 carregada por último."""
    u = d["unidades"]

    def base(x):
        un = u[x["unidade"]]
        return {"unidade_id": x["unidade"], "unidade": un["nome"], "municipio": un["municipio"],
                "tipo_planta": un["tipo_planta"], "cnpj_anp": ",".join(un["cnpj_anp"]) or None,
                "indicador": x["indicador"], "arquivo_csv": ARQUIVO_CSV, "linha_csv": x["linha_csv"],
                "fonte_url": x["fonte_url"], "versao_config": d["versao"], "config_sha256": sha256,
                "carregado_em": carregado_em}
    out = [{**base(e), "evidencia_id": e["id"], "valor": e["valor"], "unidade_medida": e["unidade_medida"],
            "tipo_capacidade": e["tipo_capacidade"], "natureza": natureza_cadastro(e),
            "data_referencia": e["data_referencia"], "data_publicacao": e["data_publicacao"], "periodo": e["periodo"],
            "fonte_nome": e["fonte_nome"], "fonte_nivel": e["fonte_nivel"], "trecho": e["trecho"],
            "classificacao": e["classificacao"], "motivo": e["motivo"],
            "verificacao": e["verificacao"]["status"], "verificado_em": e["verificacao"]["em"],
            "verificacao_como": e["verificacao"]["como"],
            "correcoes": json.dumps(e["correcoes"], ensure_ascii=False) if e["correcoes"] else None,
            "divergente_com": ",".join(e["divergente_com"]) or None} for e in d["evidencias"]
           if not anterior_ao_inicio(e["data_referencia"])]
    out += [{**base(x), "evidencia_id": f"L{x['linha_csv']:03d}", "valor": None, "unidade_medida": None,
             "tipo_capacidade": None, "natureza": None, "data_referencia": None, "data_publicacao": None,
             "periodo": None, "fonte_nome": None, "fonte_nivel": None, "trecho": None, "classificacao": "LACUNA",
             "motivo": x["observacao"] or "NÃO ENCONTRADO na pesquisa", "verificacao": "nao_conferida",
             "verificado_em": None, "verificacao_como": None, "correcoes": None, "divergente_com": None}
            for x in d["lacunas"]]
    return out


if __name__ == "__main__":  # rodada do dono no Cloud Shell
    import sys
    from datetime import datetime, timezone
    a = sys.argv[1:]
    if a == ["cadastro-sha256"]:  # valida antes de devolver o hash usado na decisão de recarga
        cadastro_agroindustrial()
        print(sha256_cadastro())
    elif len(a) == 2 and a[0] == "cadastro":  # NDJSON da versão cujo SHA-256 foi conferido antes
        d = cadastro_agroindustrial()
        if sha256_cadastro() != a[1]:
            raise SystemExit("config mudou entre a conferência e a carga")
        agora = datetime.now(timezone.utc).isoformat()
        print("\n".join(json.dumps(x, ensure_ascii=False) for x in linhas_cadastro_bq(d, carregado_em=agora, sha256=a[1])))
    else:
        raise SystemExit("uso: python3 -m nivon.nucleo.referencias cadastro-sha256 | cadastro <sha256>")
