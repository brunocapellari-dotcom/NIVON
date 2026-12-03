"""Fretes do boletim: piso mínimo ANTT e pedágio em R$/t por rota, veículo e carroceria.

Cálculo em `nivon.nucleo.referencias` a partir de config/fretes_rotas.yaml (coeficientes da
portaria ANTT vigente, distâncias e tarifas por eixo). A cada execução o texto oficial da
portaria (anttlegis) é baixado e os coeficientes CCD/CC dos 3 veículos são conferidos: se a
portaria sair do ar ou o número divergir, falha (config desatualizada nunca vira dado).

Natureza = classe mais fraca dos insumos (capacidade de carga é ESTIMADO). Referência = início
da vigência da tabela ANTT. Pedágio sem tarifa cadastrada = None (pendente, nunca 0).
Frete de mercado: IMEA (`imea.frete_graos`, 4 das 6 rotas) e CSV informado pelo Bruno.
"""
from __future__ import annotations

import html
import re
from datetime import datetime

from nivon.fontes.base import ErroFonte, Pedido, obs
from nivon.nucleo import referencias

NOME = "fretes"
DATASET = "FRETES_PISO_ANTT_PEDAGIO"
HOSTS = frozenset({"anttlegis.antt.gov.br"})
SERIES = frozenset({"fretes.piso_antt", "fretes.pedagio_t"})


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    ref = referencias.fretes()
    return [Pedido("portaria_antt", ref["piso_antt"]["url"], ("text/html",), contexto={"tipo": "portaria"})]


def conferir_portaria(texto: str, ref: dict) -> None:
    corpo = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", texto)))
    for nome, v in ref["veiculos_antt"].items():
        for campo in ("ccd_rs_km", "cc_rs"):
            alvo = f"{v[campo]:.4f}".rstrip("0") if campo == "ccd_rs_km" else f"{v[campo]:.2f}"
            alvo = alvo.rstrip(".").replace(".", ",")
            if alvo not in corpo:
                raise ErroFonte(f"portaria ANTT não contém {campo}={alvo} ({nome}): tabela mudou?")


def calcular(ref: dict, agora: datetime) -> list[dict]:
    p = ref["piso_antt"]
    regs = []
    for rota in sorted(ref["rotas"]):
        r = ref["rotas"][rota]
        for veiculo, por_carroceria in referencias.custos_rota(rota, ref).items():
            for carroceria, c in por_carroceria.items():
                base = {"rota": rota, "origem": r["origem"], "destino": r["destino"], "distancia_km": r["distancia_km"],
                        "veiculo": veiculo, "carroceria": carroceria, "portaria": p["resolucao"],
                        "url_portaria": p["url"], "data_coleta": agora.isoformat()}
                ent = f"{rota}|{veiculo}|{carroceria}"
                regs.append(obs(fonte="fretes", serie="fretes.piso_antt", entidade=ent,
                                referencia=p["vigencia_desde"], valor=c["piso_antt_rs_t"], unidade="R$/t",
                                natureza=c["classe_piso"], publicacao=p["data_documento"], extra=base))
                regs.append(obs(fonte="fretes", serie="fretes.pedagio_t", entidade=ent,
                                referencia=p["vigencia_desde"], valor=c["pedagio_rs_t"], unidade="R$/t",
                                natureza=c["classe_pedagio"],
                                extra={**base, "pedagio_rs_eixo": r["pedagio_rs_eixo"],
                                       "fonte_pedagio": r.get("fonte_pedagio")}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    ref = referencias.fretes()
    conferir_portaria(raw.decode("latin-1"), ref)
    return calcular(ref, agora)
