"""ABIOVE, painel "Estatísticas mensais do complexo soja": balanço mensal da indústria (Brasil).

Fonte: painel público da ABIOVE em https://abiove.org.br/estatisticas-cadeia-da-soja-mensal/,
publicado com "Publicar na Web" do Power BI. A ABIOVE não publica esse balanço em arquivo (os XLSX
abertos da página de estatísticas repetem Secex e ANP).

Decisão do responsável (07/12/2026): uso dos dados e leitura automática do painel autorizados pela
ABIOVE. Lê pela mesma consulta pública que o navegador faz (`/public/reports/querydata`), como o
coletor antt_mdfe: só a chave publicada na página (não é credencial; sem login, sem cookie), uma
consulta agregada por execução, identificada como NIVON. Interface não documentada: mudança de
modelo, colunas ou rótulos vira ErroFonte (fail-closed), nunca dado chutado.

Duas medidas do painel, nunca misturadas (Brasil, mil t convertidas para t):
  ajustado   "Valor do balanço mensal da indústria": anos fechados, expandido para 100% da
             indústria pela ABIOVE -> ESTIMADO
  reportado  "Valor mensal reportado": ano corrente, só as empresas que reportaram (cobertura
             parcial, piso) -> INFORMADO
Sem corte por UF no painel. Série: abiove.balanco_mensal, entidade produto|indicador|medida.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from nivon.fontes.antt_mdfe import _cmp, _sel, linhas_dsr
from nivon.nucleo.periodo import INICIO_HISTORICO

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "abiove"
DATASET = "ABIOVE_BALANCO_MENSAL_COMPLEXO_SOJA"
HOST = "wabi-brazil-south-b-primary-api.analysis.windows.net"
HOSTS = frozenset({HOST})
URL = f"https://{HOST}/public/reports/querydata?synchronous=true"
CHAVE_PUBLICA = "b3c012bf-3c44-425e-b64b-7f6a4f563712"  # ?r= do iframe da página da ABIOVE
MODELO = 8446637
SERIES = frozenset({"abiove.balanco_mensal"})
HISTORICO_MIN = INICIO_HISTORICO
MAX_LINHAS = 30000

PRODUTOS = {"1. Soja": "soja", "2. Farelo": "farelo", "3. Óleo": "oleo"}
INDICADORES = {
    "1.1. - Estoque Inicial da Indústria": "estoque_inicial", "1.2. - Aquisição de grãos": "aquisicao",
    "1.3. - Processamento": "processamento", "1.4. - Exportação da indústria": "exportacao",
    "1.5. - Consumo interno": "consumo_interno", "1.6. - Estoque final da Indústria": "estoque_final",
    "2.1. - Estoque Inicial": "estoque_inicial", "2.2. - Produção": "producao", "2.3. - Importação": "importacao",
    "2.4. - Exportação": "exportacao", "2.5. - Consumo interno": "consumo_interno",
    "2.6. - Estoque Final": "estoque_final",
    "3.1. - Estoque Inicial": "estoque_inicial", "3.2. - Produção": "producao", "3.3. - Importação": "importacao",
    "3.4. - Exportação": "exportacao", "3.5. - Consumo interno": "consumo_interno",
    "3.6. - Estoque Final": "estoque_final",
}
MEDIDAS = (("ajustado", "f", "Medida - Valor do balanço mensal da indústria", "ESTIMADO"),
           ("reportado", "r", "Medida - Valor mensal reportado", "INFORMADO"))
_DE = [{"Name": "f", "Entity": "Fato - Balanço mensal da indústria", "Type": 0},
       {"Name": "r", "Entity": "Fato - Balanço mensal reportado", "Type": 0},
       {"Name": "c", "Entity": "Dim - Calendário", "Type": 0},
       {"Name": "i", "Entity": "Dim - Indicadores - correção", "Type": 0}]


def _medida(src, prop):
    return {"Measure": {"Expression": {"SourceRef": {"Source": src}}, "Property": prop}, "Name": f"{src}.{prop}"}


SELECT = [_sel("c", "AnoMes"), _sel("i", "Produto do Indicador - correção"),
          _sel("i", "Código e descrição do indicador - correção"),
          *(_medida(src, prop) for _, src, prop, _ in MEDIDAS)]
NOMES = [s["Name"] for s in SELECT]


def _corpo(ano_inicial: int) -> bytes:
    q = {"Version": 2, "From": _DE, "Select": SELECT, "Where": [_cmp("c", "Ano", 2, f"{ano_inicial}L")]}
    cmd = {"SemanticQueryDataShapeCommand": {"Query": q, "Binding": {
        "Primary": {"Groupings": [{"Projections": list(range(len(SELECT)))}]},
        "DataReduction": {"DataVolume": 3, "Primary": {"Window": {"Count": MAX_LINHAS}}}, "Version": 1}}}
    return json.dumps({"version": "1.0.0", "queries": [{"Query": {"Commands": [cmd]}, "QueryId": ""}],
                       "cancelQueries": [], "modelId": MODELO}, separators=(",", ":")).encode()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    """Diário: ano anterior e corrente (a ABIOVE revisa e troca reportado por ajustado ao fechar o ano).
    Carga histórica: NIVON_HISTORICO_DESDE (fonte desde 2007; o NIVON carrega de 2010 em diante)."""
    hist = periodo_historico(env, HISTORICO_MIN, agora.date())
    ano = hist[0].year if hist else agora.year - 1
    return [Pedido(f"balanco_desde_{ano}", URL, ("application/json", "text/plain"), metodo="POST",
                   corpo=_corpo(ano), cabecalhos={"Content-Type": "application/json",
                                                  "X-PowerBI-ResourceKey": CHAVE_PUBLICA},
                   contexto={"ano_inicial": ano, "ate": f"{hist[1]:%Y-%m}" if hist else None})]


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        resp = json.loads(raw)
    except ValueError as exc:
        raise ErroFonte("painel ABIOVE: JSON inválido") from exc
    linhas = linhas_dsr(resp, NOMES)
    if not linhas:
        raise ErroFonte("painel ABIOVE: sem linhas")
    ate = pedido.contexto.get("ate")
    regs, vistos = [], set()
    for anomes, produto, indicador, *valores in linhas:
        if not isinstance(anomes, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", anomes):
            raise ErroFonte(f"painel ABIOVE: mês inválido {anomes!r}")
        if int(anomes[:4]) < pedido.contexto["ano_inicial"]:
            raise ErroFonte(f"painel ABIOVE: mês fora do filtro {anomes}")
        if ate and anomes > ate:
            continue
        p, ind = PRODUTOS.get(produto), INDICADORES.get(indicador)
        if p is None or ind is None or not indicador.startswith(produto[0]):
            raise ErroFonte(f"painel ABIOVE: rótulo novo ou trocado ({produto!r}, {indicador!r})")
        for (medida, _, _, natureza), v in zip(MEDIDAS, valores, strict=True):
            mil_t = decimal(v)
            if mil_t is None:
                continue  # medida sem valor neste mês: ausência, nunca zero
            if not -1 <= mil_t <= 200_000:
                raise ErroFonte(f"painel ABIOVE: valor implausível {mil_t} mil t em {anomes} {indicador}")
            rec = obs(fonte=NOME, serie="abiove.balanco_mensal", entidade=f"{p}|{ind}|{medida}", referencia=anomes,
                      valor=mil_t * 1000, unidade="t", natureza=natureza,
                      extra={"data_coleta": agora.isoformat(), "competencia": anomes, "abrangencia": "Brasil",
                             "produto_abiove": produto, "indicador_abiove": indicador, "medida": medida,
                             "nota": ("expandido para 100% da indústria pela ABIOVE" if medida == "ajustado"
                                      else "só empresas que reportaram (cobertura parcial)")})
            if rec["identidade"] in vistos:
                raise ErroFonte(f"painel ABIOVE: linha repetida {rec['identidade']}")
            vistos.add(rec["identidade"])
            regs.append(rec)
    return regs
