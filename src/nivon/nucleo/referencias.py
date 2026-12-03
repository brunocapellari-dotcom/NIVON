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


def fretes(caminho=FRETES) -> dict:
    d = _ler(caminho)
    if len(d["rotas"]) != 6:
        raise ErroReferencia("o boletim exige exatamente 6 rotas")
    if set(d["veiculos_antt"]) != VEICULOS:
        raise ErroReferencia("o piso ANTT cobre exatamente carreta 6, bitrem 7 e rodotrem 9 eixos")
    preenchido = any(v[k] is not None for v in d["veiculos_antt"].values() for k in ("ccd_rs_km", "cc_rs"))
    p = d["piso_antt"]
    if preenchido and not (p["resolucao"] and p["url"] and p["data_documento"]):
        raise ErroReferencia("coeficientes ANTT sem resolução, URL e data")
    return d


VEICULOS = {"carreta_6_eixos", "bitrem_7_eixos", "rodotrem_9_eixos"}


def _dec(x):
    return Decimal(str(x))


def piso_antt_rs_t(rota_id: str, veiculo: str, ref: dict | None = None) -> Decimal | None:
    """Piso mínimo (R$/t) = (CCD × km + CC) / capacidade do veículo. None se algum insumo oficial faltar."""
    ref = ref or fretes()
    km = ref["rotas"][rota_id]["distancia_km"]
    v = ref["veiculos_antt"][veiculo]
    if None in (km, v["ccd_rs_km"], v["cc_rs"], v["capacidade_t"]):
        return None
    total = _dec(v["ccd_rs_km"]) * _dec(km) + _dec(v["cc_rs"])
    return (total / _dec(v["capacidade_t"])).quantize(Decimal("0.01"))


def pedagio_rs_t(rota_id: str, veiculo: str, ref: dict | None = None) -> Decimal | None:
    """Pedágio (R$/t) = tarifa por eixo da rota × eixos / capacidade. None se faltar insumo."""
    ref = ref or fretes()
    tarifa = ref["rotas"][rota_id]["pedagio_rs_eixo"]
    v = ref["veiculos_antt"][veiculo]
    if None in (tarifa, v["capacidade_t"]):
        return None
    return (_dec(tarifa) * v["eixos"] / _dec(v["capacidade_t"])).quantize(Decimal("0.01"))


def custos_rota(rota_id: str, ref: dict | None = None) -> dict[str, dict]:
    """Piso ANTT e pedágio em R$/t para os 3 veículos da rota."""
    ref = ref or fretes()
    return {v: {"piso_antt_rs_t": piso_antt_rs_t(rota_id, v, ref),
                "pedagio_rs_t": pedagio_rs_t(rota_id, v, ref)} for v in sorted(VEICULOS)}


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
        out.append({"serie": "fretes.frete_mercado", "entidade": rota, "data_referencia": d,
                    "valor": valor, "unidade": "R$/t", "classe": "INFORMADO",
                    "direito_uso": "informado_bruno", "informante": (lin["informante"] or "").strip() or None})
    return out
