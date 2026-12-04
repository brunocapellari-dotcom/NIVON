"""ANTT/SIADE ferroviário: toneladas úteis (TU) mensais Rondonópolis <-> Baixada Santista.

Fonte: dados abertos ANTT, conjunto "Produção Origem Destino" (CKAN, CSV anual atualizado
mensalmente pela concessionária via SIADE). Descoberta pelo package_show; o CSV do ano
corrente e do anterior são baixados (janeiro ainda revisa dezembro).

Série `antt.tu_rondonopolis_santos`, entidade = fluxo|produto|polo:
  exportacao = origem Rondonópolis/MT -> estações da Baixada Santista (soja, milho, farelo, açúcar)
  importacao = estações da Baixada Santista -> Rondonópolis (fertilizantes) e Replan/Paulínia ->
               Rondonópolis (diesel; polo "paulinia", nunca somado à Baixada)
Série `antt.tu_terminal`, entidade = terminal: TU mensal de grãos (soja, milho, farelo de soja,
açúcar) que SAI de cada terminal ferroviário de carga do interior, para qualquer destino
(Rondonópolis, Alto Araguaia, Itiquira, Uberaba, Araguari, Rio Verde, São Simão, Porto Nacional,
Porto Franco, Palmeirante, Dom Aquino); composição por produto nos campos.
Soma por mês de estações/mercadorias = INFERIDO (agregado calculado aqui); linhas brutas
preservadas no RAW. TU não é viagem nem embarque marítimo.
"""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "antt_ferrovia"
DATASET = "ANTT_SIADE_FERROVIA_BOLETIM"
HOSTS = frozenset({"dados.antt.gov.br"})
SERIES = frozenset({"antt.tu_rondonopolis_santos", "antt.tu_terminal"})
PACOTE = "438a5184-09db-49a3-88c8-0bad418b4409"
CATALOGO = f"https://dados.antt.gov.br/api/3/action/package_show?id={PACOTE}"
RX_CSV = re.compile(rf"^https://dados\.antt\.gov\.br/dataset/{PACOTE}/resource/[0-9a-f-]{{36}}/download/"
                    r"producao_origem_destino_(20\d{2})\.csv$")
COLUNAS = ["Mes_Ano", "Ferrovia", "Mercadoria_ANTT", "Estacao_Origem", "UF_Origem",
           "Estacao_Destino", "UF_Destino", "TU", "TKU"]
ORIGEM_MT = "RONDONOPOLIS"
# Estações ferroviárias de terminais portuários/fertilizantes da Baixada Santista (SIADE).
BAIXADA = {"SANTOS", "CONCEICAOZINHA", "CUBATAO", "PIACAGUERA", "ESTACAO TUF"}
REFINARIA = {"REPLAN"}
EXPORTACAO = {"SOJA": "soja", "GRAOS - MILHO": "milho", "FARELO DE SOJA": "farelo_soja", "ACUCAR": "acucar"}
IMPORTACAO = {"CLORETO DE POTASSIO": "fertilizantes", "UREIA": "fertilizantes", "FOSFATO": "fertilizantes",
              "ADUBO ORGANICO A GRANEL": "fertilizantes", "ADUBO FERT EM GERAL A GRANEL - PERIGOSO": "fertilizantes",
              "ADUBO FERT EM GERAL ACOND - PERIGOSO": "fertilizantes", "OLEO DIESEL": "diesel"}


# estação de origem (SIADE, normalizada) -> (terminal, nome, UF)
TERMINAIS = {"RONDONOPOLIS": ("rondonopolis", "Rondonópolis", "MT"),
             "ALTO ARAGUAIA": ("alto_araguaia", "Alto Araguaia", "MT"),
             "ITIQUIRA": ("itiquira", "Itiquira", "MT"),
             "DOM AQUINO": ("dom_aquino", "Dom Aquino", "MT"),
             "TERMINAL INTEGRADOR UBERABA": ("uberaba", "Uberaba", "MG"),
             "UBERABA": ("uberaba", "Uberaba", "MG"),
             "ARAGUARI": ("araguari", "Araguari", "MG"),
             "RIO VERDE": ("rio_verde", "Rio Verde", "GO"),
             "SAO SIMAO": ("sao_simao", "São Simão", "GO"),
             "PORTO NACIONAL": ("porto_nacional", "Porto Nacional", "TO"),
             "PALMEIRANTE": ("palmeirante", "Palmeirante", "TO"),
             "PORTO FRANCO": ("porto_franco", "Porto Franco", "MA")}


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido("catalogo", CATALOGO, ("application/json",), contexto={"tipo": "catalogo"})]


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto["tipo"] != "catalogo":
        return []
    d = json.loads(raw)
    if not d.get("success"):
        raise ErroFonte("ANTT CKAN: package_show sem sucesso")
    anos = {agora.year, agora.year - 1}
    out = {}
    for r in d["result"].get("resources", []):
        m = RX_CSV.match(str(r.get("url") or ""))
        if m and int(m.group(1)) in anos:
            out[int(m.group(1))] = r["url"]
    if agora.year - 1 not in out:
        raise ErroFonte("ANTT CKAN: CSV do ano anterior ausente")
    return [Pedido(f"od_{a}", u, ("text/csv", "application/octet-stream"), contexto={"tipo": "csv", "ano": a})
            for a, u in sorted(out.items())]


def _classificar(x) -> tuple[str, str, str] | None:
    o, d, m = _norm(x["Estacao_Origem"]), _norm(x["Estacao_Destino"]), _norm(x["Mercadoria_ANTT"])
    if o == ORIGEM_MT and x["UF_Origem"] == "MT" and d in BAIXADA and m in EXPORTACAO:
        return "exportacao", EXPORTACAO[m], "baixada_santista"
    if d == ORIGEM_MT and x["UF_Destino"] == "MT" and m in IMPORTACAO:
        if o in BAIXADA and IMPORTACAO[m] == "fertilizantes":
            return "importacao", "fertilizantes", "baixada_santista"
        if o in REFINARIA and IMPORTACAO[m] == "diesel":
            return "importacao", "diesel", "paulinia"
    return None


def ler_csv(raw: bytes, ano: int, agora: datetime) -> list[dict]:
    texto = raw.decode("latin-1")
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    if leitor.fieldnames is None or [c.strip() for c in leitor.fieldnames] != COLUNAS:
        raise ErroFonte(f"ANTT {ano}: colunas inesperadas {leitor.fieldnames}")
    soma: dict[tuple, Decimal] = defaultdict(Decimal)
    detalhe: dict[tuple, dict] = defaultdict(lambda: defaultdict(Decimal))
    terminal: dict[tuple, dict] = defaultdict(lambda: defaultdict(Decimal))  # (ref, terminal) -> produto -> TU
    for x in leitor:
        m = re.fullmatch(r"(\d{2})/(\d{4})", x["Mes_Ano"].strip())
        if not m or int(m.group(2)) != ano:
            raise ErroFonte(f"ANTT {ano}: competência inválida {x['Mes_Ano']!r}")
        c = _classificar(x)
        t = TERMINAIS.get(_norm(x["Estacao_Origem"]))
        prod_t = EXPORTACAO.get(_norm(x["Mercadoria_ANTT"]))
        if c is None and not (t and prod_t and x["UF_Origem"] == t[2]):
            continue
        tu = decimal(x["TU"], decimal_br=True)
        if tu is None or tu < 0 or tu > Decimal(5_000_000):
            raise ErroFonte(f"ANTT {ano}: TU inválida {x['TU']!r}")
        if t and prod_t and x["UF_Origem"] == t[2]:
            terminal[(f"{ano}-{m.group(1)}-01", t)][prod_t] += tu
        if c is None:
            continue
        k = (f"{ano}-{m.group(1)}-01", *c)
        soma[k] += tu
        detalhe[k][f"{x['Estacao_Origem']}->{x['Estacao_Destino']}|{x['Mercadoria_ANTT']}"] += tu
    regs = []
    for (ref, fluxo, produto, polo), tu in sorted(soma.items()):
        regs.append(obs(fonte="antt", serie="antt.tu_rondonopolis_santos", entidade=f"{fluxo}|{produto}|{polo}",
                        referencia=ref, valor=tu, unidade="t", natureza="INFERIDO",
                        extra={"fluxo": fluxo, "produto": produto, "polo": polo, "ferrovia": "Rumo (RMN/RMP)",
                               "composicao": {k: str(v) for k, v in sorted(detalhe[(ref, fluxo, produto, polo)].items())},
                               "metodo": "soma SIADE por mês, estações e mercadorias mapeadas",
                               "data_coleta": agora.isoformat()}))
    for (ref, (ent, nome, uf)), por_produto in sorted(terminal.items()):
        regs.append(obs(fonte="antt", serie="antt.tu_terminal", entidade=ent, referencia=ref,
                        valor=sum(por_produto.values()), unidade="t", natureza="INFERIDO",
                        extra={"nome": nome, "uf": uf, "por_produto": {k: str(v) for k, v in sorted(por_produto.items())},
                               "metodo": "soma SIADE por mês da TU de grãos/açúcar com origem no terminal, "
                                         "qualquer destino",
                               "data_coleta": agora.isoformat()}))
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] == "catalogo":
        return []
    return ler_csv(raw, pedido.contexto["ano"], agora)
