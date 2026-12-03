"""Fretes do boletim: piso mínimo ANTT e pedágio em R$/t por rota, veículo e carroceria.

Cálculo em `nivon.nucleo.referencias` a partir de config/fretes_rotas.yaml (coeficientes da
portaria ANTT vigente, distâncias e tarifas por eixo). A cada execução o texto oficial da
portaria (anttlegis) é baixado e os coeficientes CCD/CC dos 3 veículos são conferidos: se a
portaria sair do ar ou o número divergir, falha (config desatualizada nunca vira dado).

Natureza = classe mais fraca dos insumos (capacidade de carga é ESTIMADO). Referência = início
da vigência da tabela ANTT. Frete de mercado: IMEA (`imea.frete_graos`) e CSV informado.

Pedágio (R$/eixo por rota): praças de cada trajeto em config/fretes_rotas.yaml (base aberta Sem
Parar, CC BY 4.0, cruzada com o trajeto pelo tronco BR-163/364). A cada execução:
  - a base Sem Parar confirma que cada praça configurada segue ativa (senão falha);
  - a página oficial de tarifas da ANTT de cada concessão dá a tarifa do caminhão de 6 eixos
    (rodagem dupla, multiplicador 6,0) por praça; tarifa por eixo = valor ÷ 6.
Rota com praça sem tarifa automática (SP/ARTESP bloqueia coletores) ou sem praça mapeada =
pedágio None, nunca 0 nem soma parcial; a soma conhecida vai só no extra.
"""
from __future__ import annotations

import csv
import html
import io
import re
from datetime import datetime
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs
from nivon.fontes.html_tabelas import tabelas
from nivon.nucleo import referencias

NOME = "fretes"
DATASET = "FRETES_PISO_ANTT_PEDAGIO"
HOSTS = frozenset({"anttlegis.antt.gov.br", "www.gov.br", "raw.githubusercontent.com"})
SERIES = frozenset({"fretes.piso_antt", "fretes.pedagio_t"})


RX_ABA = re.compile(r'data-url="(https://www\.gov\.br/antt/pt-br/assuntos/rodovias/concessionarias/'
                    r'lista-de-concessoes/[a-z0-9-]+/tarifas-de-pedagio(?:/tarifas-de-pedagio)+)"')
RX_PRACA = re.compile(r"^(?:PRA[CÇ]A\s*|P)0?(\d{1,2})$")
RX_FAIXA = re.compile(r"^(?:PRA[CÇ]AS\s*)?P0?(\d{1,2})\s+A\s+P0?(\d{1,2})$")


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    ref = referencias.fretes()
    pg = ref["pedagio"]
    out = [Pedido("portaria_antt", ref["piso_antt"]["url"], ("text/html",), contexto={"tipo": "portaria"}),
           Pedido("sem_parar", pg["sem_parar_csv"], ("text/plain", "text/csv"), contexto={"tipo": "sem_parar"})]
    for slug, c in pg["concessoes"].items():
        out.append(Pedido(f"tarifa_{slug}", c["url"], ("text/html",), contexto={"tipo": "tarifa", "concessao": slug}))
    return out


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    """Páginas da ANTT que carregam a tabela numa aba (data-url) em vez de no corpo."""
    if pedido.contexto["tipo"] != "tarifa" or _tem_tabela(raw.decode("utf-8", errors="replace")):
        return []
    abas = sorted(set(RX_ABA.findall(raw.decode("utf-8", errors="replace"))), key=len)
    abas = [u for u in abas if len(u) > len(pedido.url.rstrip("/"))]
    if not abas:
        raise ErroFonte(f"ANTT {pedido.contexto['concessao']}: página sem tabela de tarifas nem aba")
    return [Pedido(f"{pedido.chave}_aba", abas[0], ("text/html",), contexto=dict(pedido.contexto))]


def _tem_tabela(texto: str) -> bool:
    return any(_linha_6_eixos(t.linhas) for t in tabelas(texto))


def _linha_6_eixos(linhas):
    for ln in linhas:
        cel = [c.strip() for c in ln]
        for i in range(len(cel) - 2):
            if cel[i] == "6" and cel[i + 1].upper() == "DUPLA" and cel[i + 2] in ("6,0", "6"):
                return [c for c in cel[i + 3:] if c]
    return None


def ler_tarifas(texto: str, concessao: str) -> dict[int, Decimal]:
    """Tarifa por eixo (R$) por número de praça, da linha 6 eixos / rodagem dupla da tabela ANTT."""
    for t in tabelas(texto):
        valores = _linha_6_eixos(t.linhas)
        if valores is None:
            continue
        rotulos = [c.strip().upper() for ln in t.linhas for c in ln
                   if RX_PRACA.match(c.strip().upper()) or RX_FAIXA.match(c.strip().upper())]
        if len(rotulos) == 1 and RX_FAIXA.match(rotulos[0]) and len(valores) == 1:
            a, b = map(int, RX_FAIXA.match(rotulos[0]).groups())
            nums = list(range(a, b + 1))
            valores = valores * len(nums)
        else:
            nums = [int(RX_PRACA.match(r).group(1)) for r in rotulos if RX_PRACA.match(r)]
        if not nums or len(nums) != len(valores) or len(set(nums)) != len(nums):
            raise ErroFonte(f"ANTT {concessao}: {len(nums)} praças x {len(valores)} valores na linha de 6 eixos")
        out = {}
        for n, v in zip(nums, valores):
            if v == "-":
                continue  # praça que não cobra caminhão de 6 eixos: sem tarifa, nunca zero
            d = decimal(v, decimal_br=True)
            if d is None or not Decimal(6) <= d <= Decimal(3000):
                raise ErroFonte(f"ANTT {concessao}: tarifa 6 eixos fora de faixa na praça {n}: {v}")
            out[n] = (d / 6).quantize(Decimal("0.0001"))
        return out
    raise ErroFonte(f"ANTT {concessao}: tabela de tarifas sem linha de 6 eixos (layout mudou?)")


def conferir_pracas(csv_bytes: bytes, ref: dict) -> None:
    linhas = {r["id_praca"]: r for r in csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig")))}
    for rid, r in ref["rotas"].items():
        for p in r["pedagio"]["pracas"]:
            x = linhas.get(p["id_sem_parar"])
            if x is None or x.get("situacao") != "ativa":
                raise ErroFonte(f"pedágio {rid}: praça {p['id_sem_parar']} ({p['nome']}) não está ativa na base Sem Parar")


def pedagio_por_rota(ref: dict, tarifas: dict[str, dict[int, Decimal]], agora: datetime) -> dict[str, dict]:
    """{rota: {valor (R$/eixo) ou None, soma_conhecida, pracas, faltando}}."""
    out = {}
    for rid, r in ref["rotas"].items():
        cfg = r["pedagio"]
        soma, faltando, itens = Decimal(0), [], []
        for p in cfg["pracas"]:
            v = tarifas.get(p["concessao"], {}).get(p["praca"]) if p["praca"] is not None else None
            if v is None:
                faltando.append(p["nome"])
            else:
                soma += v
                itens.append({"praca": p["nome"], "concessao": p["concessao"], "rs_eixo": str(v)})
        valor = soma.quantize(Decimal("0.01")) if cfg["pracas"] and not faltando else None
        out[rid] = {"valor": valor, "soma_conhecida": str(soma.quantize(Decimal("0.01"))), "pracas": itens,
                    "faltando": faltando, "trajeto": cfg["trajeto"],
                    "rodovias_estaduais_sem_cobertura": cfg["rodovias_estaduais_sem_cobertura"],
                    "revisao": cfg["revisao"], "data": agora.date().isoformat()}
    return out


def conferir_portaria(texto: str, ref: dict) -> None:
    corpo = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", texto)))
    for nome, v in ref["veiculos_antt"].items():
        for campo in ("ccd_rs_km", "cc_rs"):
            alvo = f"{v[campo]:.4f}".rstrip("0") if campo == "ccd_rs_km" else f"{v[campo]:.2f}"
            alvo = alvo.rstrip(".").replace(".", ",")
            if alvo not in corpo:
                raise ErroFonte(f"portaria ANTT não contém {campo}={alvo} ({nome}): tabela mudou?")


def calcular(ref: dict, agora: datetime, pedagio: dict[str, dict] | None = None) -> list[dict]:
    p = ref["piso_antt"]
    regs = []
    if pedagio is not None:  # tarifas do dia substituem o valor estático da config
        ref = {**ref, "rotas": {rid: {**r, "pedagio_rs_eixo": pedagio[rid]["valor"],
                                      "fonte_pedagio": ({"fonte": "tarifas ANTT por praça (6 eixos ÷ 6) + praças Sem Parar",
                                                         "data": pedagio[rid]["data"], "classe": "OBSERVADO"}
                                                        if pedagio[rid]["valor"] is not None else None)}
                                for rid, r in ref["rotas"].items()}}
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
                                extra={**base, "pedagio_rs_eixo": (None if r["pedagio_rs_eixo"] is None
                                                                    else str(r["pedagio_rs_eixo"])),
                                       "fonte_pedagio": r.get("fonte_pedagio"),
                                       "detalhe_pedagio": (pedagio or {}).get(rota)}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    ref = referencias.fretes()
    tipo = pedido.contexto["tipo"]
    if tipo == "portaria":
        conferir_portaria(raw.decode("latin-1"), ref)
        return [{"_fretes": "portaria"}]
    if tipo == "sem_parar":
        conferir_pracas(raw, ref)
        return [{"_fretes": "sem_parar"}]
    texto = raw.decode("utf-8", errors="replace")
    if not _tem_tabela(texto):
        return []  # página-mãe com aba: a tabela vem pelo pedido seguinte
    return [{"_fretes": "tarifa", "concessao": pedido.contexto["concessao"],
             "tarifas": ler_tarifas(texto, pedido.contexto["concessao"])}]


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Piso só com portaria conferida; pedágio só com praças conferidas e tarifa de cada concessão."""
    marcas = {r["_fretes"] for r in registros}
    if "portaria" not in marcas:
        return []
    ref = referencias.fretes()
    tarifas = {r["concessao"]: r["tarifas"] for r in registros if r["_fretes"] == "tarifa"}
    pedagio = pedagio_por_rota(ref, tarifas if "sem_parar" in marcas else {}, agora)
    return calcular(ref, agora, pedagio)
