"""IBGE SIDRA (API /values): safra, estoques e capacidade de armazenagem de Mato Grosso.

  6588  LSPA, estimativa mensal da safra do ano (área plantada/colhida, produção, rendimento) para
        Brasil e MT. Cada mês é uma nova estimativa (vintage) do mesmo ano: referência = mês do
        levantamento, natureza ESTIMADO; o ano da safra fica no extra. Não sobrescreve a anterior.
  255   Pesquisa de Estoques: estoque no último dia do semestre por produto, Brasil, MT e cada
        município de MT (N6). OBSERVADO (declarado pelos informantes).
  259   Pesquisa de Estoques: capacidade útil de armazéns e silos a granel, mesma abrangência.
        Substitui o SICARM (aplicação sem API documentada). Capacidade estática ≠ espaço livre.
  8885  PIM-PF, índice mensal de produção física (2022=100), Brasil: CNAE 10.41 óleos vegetais em
        bruto (proxy oficial do esmagamento de soja; inclui outras oleaginosas, exceto milho), 10.42
        refinados e 10.4 total. Índice, não toneladas; sem corte por UF nessa abertura.

Símbolos do IBGE: "-" é zero absoluto (vira 0); "..", "..." e "X" (sigilo) viram None, com o símbolo
no extra. Cabeçalho, variável e unidade conferidos (fail-closed).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import quote

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

from nivon.nucleo.periodo import INICIO_HISTORICO

NOME = "ibge_sidra"
DATASET = "IBGE_SIDRA_SAFRA_ESTOQUES_MT"
HOSTS = frozenset({"apisidra.ibge.gov.br"})
SERIES = frozenset({"ibge.lspa", "ibge.estoque_t", "ibge.capacidade_armazenagem_t", "ibge.pim_oleos_indice"})
BASE = "https://apisidra.ibge.gov.br/values"
JSON = ("application/json",)
UF = "51"  # Mato Grosso (código IBGE)
NIVEIS = f"n1/all/n3/{UF}"
# variável SIDRA -> (nome no NIVON, unidade esperada)
LSPA_VAR = {"109": ("area_plantada", "Hectares", "ha"), "216": ("area_colhida", "Hectares", "ha"),
            "35": ("producao", "Toneladas", "t"), "36": ("rendimento", "Quilogramas por Hectare", "kg/ha")}
LSPA_PROD = {"39429": "algodao_herbaceo", "39441": "milho_1a_safra", "39442": "milho_2a_safra", "39443": "soja",
             "39444": "sorgo", "39445": "trigo"}
ESTOQUE_PROD = {"118423": "total", "3047": "soja", "3045": "milho", "3034": "algodao_pluma",
                "3036": "caroco_algodao"}
PIM_OLEOS = {"129181": "oleos_gorduras_total", "129182": "oleos_vegetais_bruto", "129183": "oleos_vegetais_refinados"}
ARMAZEM = {"114626": "total", "114627": "graneleiros_granelizados", "114628": "silos"}
TABELAS = {
    "lspa": ("6588", NIVEIS, {"109", "216", "35", "36"}, "c48", LSPA_PROD, "mensal", INICIO_HISTORICO),
    "estoque": ("255", f"{NIVEIS}/n6/in n3 {UF}", {"2173"}, "c162", ESTOQUE_PROD, "semestral", INICIO_HISTORICO),
    "capacidade": ("259", f"{NIVEIS}/n6/in n3 {UF}", {"153"}, "c12687", ARMAZEM, "semestral", INICIO_HISTORICO),
    "pim_oleos": ("8885", "n1/all", {"12606"}, "c542", PIM_OLEOS, "mensal", INICIO_HISTORICO),
}
CABECALHO = {"NC", "NN", "MC", "MN", "V", "D1C", "D1N", "D2C", "D2N", "D3C", "D3N", "D4C", "D4N"}
SIMBOLOS_NULOS = {"..", "...", "X"}


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    """Diário: últimos 13 meses (LSPA) e 2 semestres (estoques); histórico via NIVON_HISTORICO_*
    (cada tabela começa no próprio início quando o pedido é anterior a ele)."""
    hoje = agora.date()
    hist = periodo_historico(env, min(t[6] for t in TABELAS.values()), hoje)
    out = []
    for tipo, (tab, niveis, variaveis, cls, cats, freq, minimo) in TABELAS.items():
        if hist:
            de, ate = max(hist[0], minimo), hist[1]
            if freq == "mensal":
                p = f"{de:%Y%m}-{ate:%Y%m}"
            else:
                p = f"{de.year:04d}{1 if de.month <= 6 else 2:02d}-{ate.year:04d}02"
        else:
            p = "last 13" if freq == "mensal" else "last 2"
        caminho = f"t/{tab}/{niveis}/v/{','.join(sorted(variaveis))}/p/{p}/{cls}/{','.join(sorted(cats))}"
        out.append(Pedido(tipo, f"{BASE}/{quote(caminho, safe='/,-')}", JSON, contexto={"tipo": tipo}))
    return out


def _ref_semestre(cod: str) -> date:
    ano, s = int(cod[:4]), int(cod[4:])
    if s not in (1, 2):
        raise ErroFonte(f"semestre inválido: {cod}")
    return date(ano, 6, 30) if s == 1 else date(ano, 12, 31)


def _entidade(r: dict) -> tuple[str, dict]:
    nivel, cod, nome = r["NC"], r["D1C"], r["D1N"]
    if nivel == "1":
        return "BR", {"nivel": "brasil"}
    if nivel == "3" and cod == UF:
        return "MT", {"nivel": "uf"}
    if nivel == "6" and re.fullmatch(rf"{UF}\d{{5}}", cod):
        return cod, {"nivel": "municipio", "municipio": re.sub(r"\s*\(MT\)$", "", nome), "cod_ibge": cod}
    raise ErroFonte(f"território fora de MT/BR: {nivel} {cod}")


def _valor(txt: str):
    t = txt.strip()
    if t == "-":
        return 0, "-"
    if t in SIMBOLOS_NULOS:
        return None, t
    return decimal(t), None


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    tipo = pedido.contexto["tipo"]
    tab, _, variaveis, _, cats, _, _ = TABELAS[tipo]
    try:
        d = json.loads(raw)
    except ValueError as exc:
        raise ErroFonte("SIDRA: JSON inválido") from exc
    if not isinstance(d, list) or not d or not CABECALHO <= set(d[0]):
        raise ErroFonte("SIDRA: cabeçalho mudou")
    regs, vistos = [], set()
    for r in d[1:]:
        if r["D2C"] not in variaveis or r["D4C"] not in cats:
            raise ErroFonte(f"SIDRA {tab}: variável/categoria não pedida ({r['D2C']}, {r['D4C']})")
        entidade, extra_t = _entidade(r)
        valor, simbolo = _valor(r["V"])
        extra = {"data_coleta": agora.isoformat(), "tabela_sidra": tab, "variavel_sidra": r["D2N"],
                 "categoria": r["D4N"], **extra_t}
        if simbolo:
            extra["simbolo_ibge"] = simbolo
        if tipo == "pim_oleos":
            if r["MN"] != "Número-índice" or entidade != "BR" or not re.fullmatch(r"\d{6}", r["D3C"]):
                raise ErroFonte(f"SIDRA 8885: unidade, território ou mês inesperado ({r['MN']}, {r['D3C']})")
            rec = obs(fonte=NOME, serie="ibge.pim_oleos_indice", entidade=f"BR|{cats[r['D4C']]}",
                      referencia=f"{r['D3C'][:4]}-{r['D3C'][4:]}", valor=valor, unidade="índice 2022=100",
                      extra={**extra, "nota": "produção física industrial (índice), não toneladas esmagadas"})
        elif tipo == "lspa":
            nome, mn, unidade = LSPA_VAR[r["D2C"]]
            if r["MN"] != mn:
                raise ErroFonte(f"SIDRA 6588: unidade mudou ({r['MN']})")
            if not re.fullmatch(r"\d{6}", r["D3C"]):
                raise ErroFonte(f"SIDRA 6588: mês inválido {r['D3C']}")
            ref = f"{r['D3C'][:4]}-{r['D3C'][4:]}"
            rec = obs(fonte=NOME, serie="ibge.lspa", entidade=f"{entidade}|{cats[r['D4C']]}|{nome}", referencia=ref,
                      valor=valor, unidade=unidade, natureza="ESTIMADO",
                      extra={**extra, "ano_safra": int(r["D3C"][:4]),
                             "nota": "estimativa do ano feita no mês de referência (vintage)"})
        else:
            if r["MN"] != "Toneladas":
                raise ErroFonte(f"SIDRA {tab}: unidade mudou ({r['MN']})")
            serie = "ibge.estoque_t" if tipo == "estoque" else "ibge.capacidade_armazenagem_t"
            rec = obs(fonte=NOME, serie=serie, entidade=f"{entidade}|{cats[r['D4C']]}",
                      referencia=_ref_semestre(r["D3C"]), valor=valor, unidade="t",
                      extra={**extra, "semestre": r["D3N"]})
        if rec["identidade"] in vistos:
            raise ErroFonte(f"SIDRA {tab}: linha repetida {rec['identidade']}")
        vistos.add(rec["identidade"])
        regs.append(rec)
    if not regs:
        raise ErroFonte(f"SIDRA {tab}: sem linhas")
    return regs
