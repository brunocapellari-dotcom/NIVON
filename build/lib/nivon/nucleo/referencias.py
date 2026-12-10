"""Referências estáticas versionadas: cotas ANA e rotas de frete (config/*.yaml, JSON válido).

Regras: valor numérico só com fonte oficial; ausência é None; nada estimado.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from nivon.nucleo.config import RAIZ

COTAS = RAIZ / "config" / "cotas_referencia_ana.yaml"
FRETES = RAIZ / "config" / "fretes_rotas.yaml"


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
CARROCERIAS = ("cacamba", "graneleiro")


def fretes(caminho=FRETES) -> dict:
    d = _ler(caminho)
    if len(d["rotas"]) != 6:
        raise ErroReferencia("o boletim exige exatamente 6 rotas")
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
        pg = r.get("pedagio")
        if not isinstance(pg, dict) or not pg.get("trajeto") or not isinstance(pg.get("pracas"), list):
            raise ErroReferencia(f"{rid}: pedágio sem trajeto e lista de praças")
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
