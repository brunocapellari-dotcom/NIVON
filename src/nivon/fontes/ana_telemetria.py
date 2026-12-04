"""ANA telemetria (serviço público, sem login): cota diária das 4 estações do boletim.

`telemetriaws1.ana.gov.br/ServiceANA.asmx/DadosHidrometeorologicos` devolve as leituras
telemétricas (a cada 15 min/1 h) de nível (cm), vazão e chuva. Dado bruto, NÃO consistido
(a série consistida fica no HidroWebService, que exige login: `nivon.ana_gcp`).

Cota do dia = última leitura válida daquele dia (hora local da estação informada pela ANA).
Cada coleta regrava os últimos JANELA_DIAS dias (MERGE idempotente por série|estação|dia),
para o relatório de Rios comparar a semana. Leitura fora de faixa derruba a estação, nunca
vira número.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs

NOME = "ana_telemetria"
DATASET = "ANA_TELEMETRIA_BOLETIM"
BASE = "https://telemetriaws1.ana.gov.br/ServiceANA.asmx/DadosHidrometeorologicos"
HOSTS = frozenset({"telemetriaws1.ana.gov.br"})
ESTACOES = {"16030000": ("Itacoatiara", "Amazonas"), "15400000": ("Porto Velho", "Madeira"),
            "17730000": ("Itaituba", "Tapajós"), "17900000": ("Santarém", "Tapajós/Amazonas")}
SERIES = frozenset({f"ana.cota_{e}" for e in ESTACOES})
SP = ZoneInfo("America/Sao_Paulo")
JANELA_DIAS = 10
FAIXA_CM = (Decimal(-500), Decimal(3500))
PAUSA_S = 2
_LINHA = re.compile(r"<DadosHidrometereologicos\b[^>]*>(.*?)</DadosHidrometereologicos>", re.S)


def _campo(bloco: str, nome: str) -> str:
    m = re.search(rf"<{nome}>([^<]*)</{nome}>", bloco)
    return m.group(1).strip() if m else ""


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.astimezone(SP).date()
    ini = hoje - timedelta(days=JANELA_DIAS)
    return [Pedido(est, f"{BASE}?codEstacao={est}&dataInicio={ini:%d/%m/%Y}&dataFim={hoje:%d/%m/%Y}",
                   ("text/xml", "application/xml"), contexto={"estacao": est})
            for est in ESTACOES]


def ler(raw: bytes, estacao: str) -> dict[date, tuple[datetime, Decimal]]:
    """{dia: (hora da última leitura, nível cm)}; XML com DOCTYPE/ENTITY é recusado."""
    if b"<!DOCTYPE" in raw[:4096].upper() or b"<!ENTITY" in raw.upper():
        raise ErroFonte("ANA telemetria: XML com DOCTYPE/ENTITY recusado")
    texto = raw.decode("utf-8", errors="replace")
    if "<DataTable" not in texto[:2000]:
        raise ErroFonte(f"ANA telemetria {estacao}: resposta não é a tabela esperada")
    dias: dict[date, tuple[datetime, Decimal]] = {}
    for bloco in _LINHA.findall(texto):
        if _campo(bloco, "CodEstacao") != estacao:
            raise ErroFonte(f"ANA telemetria: estação inesperada na resposta de {estacao}")
        nivel = _campo(bloco, "Nivel")
        if not nivel:
            continue  # leitura sem nível (sensor parado): ignora, nunca vira zero
        quando = datetime.strptime(_campo(bloco, "DataHora")[:19], "%Y-%m-%d %H:%M:%S")
        v = decimal(nivel)
        if not FAIXA_CM[0] <= v <= FAIXA_CM[1]:
            raise ErroFonte(f"ANA telemetria {estacao}: nível fora de faixa {v}")
        atual = dias.get(quando.date())
        if atual is None or quando > atual[0]:
            dias[quando.date()] = (quando, v)
    if not dias:
        raise ErroFonte(f"ANA telemetria {estacao}: nenhuma leitura de nível na janela")
    return dias


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    est = pedido.contexto["estacao"]
    nome, rio = ESTACOES[est]
    hoje = agora.astimezone(SP).date()
    regs = []
    for dia, (quando, v) in sorted(ler(raw, est).items()):
        if dia > hoje:
            raise ErroFonte(f"ANA telemetria {est}: leitura com data futura {dia}")
        regs.append(obs(fonte=NOME, serie=f"ana.cota_{est}", entidade=est, referencia=dia, valor=v,
                        unidade="cm", extra={"estacao": est, "nome": nome, "rio": rio,
                                             "hora_leitura": quando.strftime("%H:%M"),
                                             "dia_parcial": dia == hoje, "dado": "telemetria bruta (não consistida)",
                                             "data_coleta": agora.isoformat()}))
    return regs
