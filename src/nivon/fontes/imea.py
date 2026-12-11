"""IMEA (Instituto Mato-grossense de Economia Agropecuária): preços, paridade,
comercialização e frete de grãos de MT, pela API pública do app IMEA (sem login).

Uso autorizado por decisão do Bruno em 03/12/2026 (config/fontes.yaml, direito_uso=autorizado).
Indicadores são identificados pelo NOME publicado (o id do indicador de paridade muda quando o
contrato de referência rola); nome ausente = ErroFonte, nunca chute.

Datas: a API só informa DataPublicacao. Para preço diário a referência é o dia publicado;
para comercialização (mensal, por safra) a referência é o mês publicado. Marcado em
`tipo_referencia` para a camada Silver não confundir publicação com competência.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "imea"
DATASET = "IMEA_INDICADORES_BOLETIM"
HOSTS = frozenset({"api1.imea.com.br"})
SERIES = frozenset({"imea.soja_sorriso", "imea.milho_sorriso", "imea.algodao_pluma", "imea.paridade_soja_mt",
                    "imea.comercializacao", "imea.frete_graos"})
API = "https://api1.imea.com.br/api/v2/mobile/cadeias/{cadeia}/{recurso}"
CADEIAS = {"soja": "4", "milho": "3", "algodao": "1"}
JSON = ("application/json",)

# (cadeia, regex do nome normalizado, localidade, serie, unidade esperada, faixa)
PRECOS = [
    ("soja", r"^PRECO SOJA DISPONIVEL COMPRA$", "Sorriso", "imea.soja_sorriso", "R$/sc", (20, 500)),
    ("milho", r"^PRECO MILHO DISPONIVEL COMPRA$", "Sorriso", "imea.milho_sorriso", "R$/sc", (5, 300)),
    ("algodao", r"^PRECO DE PLUMA DISPONIVEL$", "Mato Grosso", "imea.algodao_pluma", "R$/@", (30, 600)),
    ("soja", r"^PRECO DE SOJA PARIDADE CONTRATO DE \w+$", "Mato Grosso", "imea.paridade_soja_mt", "R$/sc",
     (20, 500)),
]
COMERCIALIZACAO = {"soja": r"^COMERCIALIZACAO DE SOJA$", "milho": r"^COMERCIALIZACAO DE MILHO$",
                   "algodao": r"^COMERCIALIZACAO DE PLUMA DE ALGODAO$"}
FRETE = r"^PRECO DISPONIVEL DO FRETE DE GRAOS$"
# rota IMEA (normalizada) -> rota do boletim (config/fretes_rotas.yaml); demais rotas IMEA ficam
# com entidade própria (imea_<origem>_<destino>), nunca atribuídas a outra rota.
ROTAS_BOLETIM = {"SORRISO - RONDONOPOLIS": "sorriso_rondonopolis", "SORRISO - SANTOS": "sorriso_santos",
                 "SORRISO - PARANAGUA": "sorriso_paranagua", "SAPEZAL - PORTO VELHO": "sapezal_porto_velho"}


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    out = []
    for nome, cid in CADEIAS.items():
        for rec in ("indicadores", "cotacoes"):
            out.append(Pedido(f"{nome}_{rec}", API.format(cadeia=cid, recurso=rec), JSON,
                              contexto={"tipo": rec, "cadeia": nome}))
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    """Guarda as linhas cruas validadas; o cruzamento nome x cotação acontece no consolidar."""
    dados = json.loads(raw)
    if not isinstance(dados, list) or not dados:
        raise ErroFonte(f"IMEA {pedido.chave}: resposta vazia ou inesperada")
    return [{"_imea": pedido.contexto["tipo"], "cadeia": pedido.contexto["cadeia"], "linhas": dados}]


def _data(x) -> str | None:
    p = x.get("DataPublicacao")
    return str(p)[:10] if p else None


def ler(cadeias: dict[str, tuple[list, list]], agora: datetime) -> list[dict]:
    """cadeias: {cadeia: (indicadores, cotacoes)} -> registros do catálogo."""
    hoje = agora.date().isoformat()
    regs = []
    for cadeia, (inds, cots) in cadeias.items():
        nomes = {str(i["Id"]): _norm(i.get("Nome")) for i in inds}

        def linhas(rx):
            ids = {k for k, n in nomes.items() if re.match(rx, n)}
            return [x for x in cots if str(x.get("IndicadorFinalId")) in ids]

        for cad, rx, local, serie, unidade, (lo, hi) in PRECOS:
            if cad != cadeia:
                continue
            xs = [x for x in linhas(rx) if _norm(x.get("Localidade")) == _norm(local)]
            if not xs:
                raise ErroFonte(f"IMEA {serie}: indicador/localidade não encontrado")
            for x in xs:
                d, v = _data(x), decimal(x.get("Valor"))
                if not d or d > hoje or x.get("UnidadeSigla") != unidade:
                    raise ErroFonte(f"IMEA {serie}: data/unidade inválida ({d}, {x.get('UnidadeSigla')})")
                if v is not None and not Decimal(lo) <= v <= Decimal(hi):
                    raise ErroFonte(f"IMEA {serie}: valor fora de faixa {v}")
                regs.append(obs(fonte="imea", serie=serie, entidade=_slug(local), referencia=d, valor=v,
                                unidade=unidade, publicacao=d, natureza="INFORMADO",
                                extra={"indicador": nomes.get(str(x["IndicadorFinalId"])), "variacao": x.get("Variacao"),
                                       "tipo_referencia": "data_publicacao", "data_coleta": agora.isoformat()}))
        for x in (y for y in linhas(COMERCIALIZACAO[cadeia]) if _norm(y.get("Localidade")) == "MATO GROSSO"):
            d, v, safra = _data(x), decimal(x.get("Valor")), x.get("Safra")
            if not d or not safra or x.get("UnidadeSigla") != "%":
                raise ErroFonte("IMEA comercialização: safra/data/unidade ausente")
            if v is not None and not Decimal(0) <= v <= Decimal(100):
                raise ErroFonte(f"IMEA comercialização fora de 0..100: {v}")
            regs.append(obs(fonte="imea", serie="imea.comercializacao", entidade=f"{cadeia}|{safra}",
                            referencia=d[:7] + "-01", valor=v, unidade="%", publicacao=d, natureza="INFORMADO",
                            extra={"safra": safra, "localidade": "Mato Grosso",
                                   "tipo_referencia": "mes_da_publicacao", "data_coleta": agora.isoformat()}))
        if cadeia == "soja":
            for x in linhas(FRETE):
                d, v = _data(x), decimal(x.get("Valor"))
                if not d or d > hoje or x.get("UnidadeSigla") != "R$/t":
                    raise ErroFonte("IMEA frete: data/unidade inválida")
                if v is not None and not Decimal(1) <= v <= Decimal(2000):
                    raise ErroFonte(f"IMEA frete fora de faixa: {v}")
                rota = _norm(x.get("Localidade"))
                regs.append(obs(fonte="imea", serie="imea.frete_graos",
                                entidade=ROTAS_BOLETIM.get(rota, "imea_" + _slug(rota)), referencia=d, valor=v,
                                unidade="R$/t", publicacao=d, natureza="INFORMADO",
                                extra={"rota_imea": x.get("Localidade"), "rota_boletim": ROTAS_BOLETIM.get(rota),
                                       "tipo_referencia": "data_publicacao", "data_coleta": agora.isoformat()}))
    return regs


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    partes: dict[str, dict[str, list]] = {}
    for r in registros:
        partes.setdefault(r["cadeia"], {})[r["_imea"]] = r["linhas"]
    completas = {c: (p["indicadores"], p["cotacoes"]) for c, p in partes.items()
                 if "indicadores" in p and "cotacoes" in p}
    return ler(completas, agora)
