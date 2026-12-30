"""Rotas, terminais, fusos e referências hidrológicas do módulo de inteligência hidroviária.

Escopo pedido pelo Bruno (18/12/2026): Miritituba ↔ Santarém, Miritituba ↔ Barcarena,
Porto Velho ↔ Itacoatiara e Porto Velho ↔ Barcarena, cada origem, destino e sentido separado.
Miritituba é distrito de Itaituba (PA): nos dados da ANTAQ os terminais de Miritituba aparecem no
município de Itaituba, e BRITB é o código UN/LOCODE municipal (não um terminal).

Sentido do rio: as quatro rotas descem o rio no sentido origem -> destino (Tapajós e Madeira correm
para o Amazonas, que corre para o Atlântico). Volta = subida, quase sempre vazia ou com fertilizante.
"""
from __future__ import annotations

from datetime import timedelta, timezone

ITAITUBA, SANTAREM, BARCARENA = "ITAITUBA", "SANTAREM", "BARCARENA"
PORTO_VELHO, ITACOATIARA = "PORTO VELHO", "ITACOATIARA"
MUNICIPIOS = (ITAITUBA, SANTAREM, BARCARENA, PORTO_VELHO, ITACOATIARA)

# Hora legal sem horário de verão (abolido em 2019; nenhum destes municípios o usava desde 2013).
# Pará = UTC-3; Rondônia e Amazonas (Itacoatiara) = UTC-4. Só Porto Velho <-> Barcarena cruza fuso.
FUSO = {
    ITAITUBA: timezone(timedelta(hours=-3)), SANTAREM: timezone(timedelta(hours=-3)),
    BARCARENA: timezone(timedelta(hours=-3)),
    PORTO_VELHO: timezone(timedelta(hours=-4)), ITACOATIARA: timezone(timedelta(hours=-4)),
}

# Rotas de descida (origem, destino). A volta de cada uma é a mesma dupla invertida.
ROTAS_DESCIDA = ((ITAITUBA, SANTAREM), (ITAITUBA, BARCARENA), (PORTO_VELHO, ITACOATIARA), (PORTO_VELHO, BARCARENA))
ROTAS = tuple(r for par in ROTAS_DESCIDA for r in (par, par[::-1]))


def sentido_rio(origem: str, destino: str) -> str:
    if (origem, destino) in ROTAS_DESCIDA:
        return "DESCIDA"
    if (destino, origem) in ROTAS_DESCIDA:
        return "SUBIDA"
    raise KeyError(f"rota fora do escopo: {origem} -> {destino}")


def rotulo_rota(origem: str, destino: str) -> str:
    nome = {ITAITUBA: "Miritituba (Itaituba)", SANTAREM: "Santarém", BARCARENA: "Barcarena",
            PORTO_VELHO: "Porto Velho", ITACOATIARA: "Itacoatiara"}
    return f"{nome[origem]} -> {nome[destino]}"


# Terminais (CDTUP da ANTAQ) vistos nos dados de 2025 da réplica, por município. Código fora desta
# lista não é descartado em silêncio: entra como "terminal não catalogado" no diagnóstico.
TERMINAIS = {
    "BRITB": ITAITUBA,  # código municipal UN/LOCODE, aparece como Origem em parte das cargas
    "BRPA038": ITAITUBA, "BRPA045": ITAITUBA, "BRPA046": ITAITUBA, "BRPA064": ITAITUBA, "BRPA091": ITAITUBA,
    "BRPA153": ITAITUBA, "BRPA214": ITAITUBA, "BRPA230": ITAITUBA, "BRPA248": ITAITUBA, "BRPA249": ITAITUBA,
    "BRSTM": SANTAREM, "BRPA017": SANTAREM, "BRPA028": SANTAREM, "BRPA237": SANTAREM, "BRPA297": SANTAREM,
    "BRVDC": BARCARENA, "BRPA005": BARCARENA, "BRPA006": BARCARENA, "BRPA018": BARCARENA, "BRPA043": BARCARENA,
    "BRPVH": PORTO_VELHO, "BRRO002": PORTO_VELHO, "BRRO003": PORTO_VELHO, "BRRO005": PORTO_VELHO,
    "BRRO006": PORTO_VELHO, "BRRO007": PORTO_VELHO, "BRRO009": PORTO_VELHO, "BRRO010": PORTO_VELHO,
    "BRRO011": PORTO_VELHO, "BRRO013": PORTO_VELHO, "BRRO014": PORTO_VELHO, "BRRO022": PORTO_VELHO,
    "BRRO025": PORTO_VELHO, "BRRO030": PORTO_VELHO,
    "BRAM014": ITACOATIARA, "BRAM025": ITACOATIARA, "BRAM091": ITACOATIARA,
}
CODIGOS_MUNICIPAIS = frozenset({"BRITB"})

# Mercadoria (SH4 da ANTAQ) -> grupo. Fertilizantes = capítulo 31 (31.02 a 31.05).
GRUPOS = {"1201": "SOJA", "1005": "MILHO", "2304": "FARELO_SOJA",
          "3102": "FERTILIZANTES", "3103": "FERTILIZANTES", "3104": "FERTILIZANTES", "3105": "FERTILIZANTES"}

# Pisos de plausibilidade da prova de conceito (ChatGPT, 17/12/2026): vínculo mais rápido que isto é
# marcado INCONSISTENTE_TEMPO_CURTO. NÃO calibrados, NÃO são tempo de viagem; só barram absurdos.
PISO_HORAS = {(ITAITUBA, BARCARENA): 48, (ITAITUBA, SANTAREM): 12, (PORTO_VELHO, ITACOATIARA): 36,
              (PORTO_VELHO, BARCARENA): 72}
PISO_HORAS.update({(d, o): h for (o, d), h in list(PISO_HORAS.items())})
JANELA_VINCULO_H = (1, 30 * 24)  # saída -> chegada aceita no vínculo candidato
TOLERANCIA_PESO = 0.01           # |peso embarcado - peso desembarcado| / peso embarcado

# Régua da ANA (cota diária, já coletada por ana_telemetria) e usina do ONS (ons_hidrologia) que
# representam cada trecho. Itaituba é a régua do próprio porto de Miritituba; Santarém e Itacoatiara
# medem o Amazonas na foz do Tapajós e logo abaixo da foz do Madeira. Barcarena não tem régua da ANA
# coletada (estuário com maré): o trecho baixo usa Santarém como indicador do Amazonas.
REGUA_ANA = {ITAITUBA: "17730000", SANTAREM: "17900000", PORTO_VELHO: "15400000", ITACOATIARA: "16030000"}
REGUA_DA_ROTA = {  # régua que mais limita o calado de cada rota (trecho de origem no rio menor)
    (ITAITUBA, SANTAREM): "17730000", (ITAITUBA, BARCARENA): "17730000",
    (PORTO_VELHO, ITACOATIARA): "15400000", (PORTO_VELHO, BARCARENA): "15400000",
}
REGUA_DA_ROTA.update({(d, o): e for (o, d), e in list(REGUA_DA_ROTA.items())})
USINA_ONS_DA_ROTA = {
    (ITAITUBA, SANTAREM): "amusma", (ITAITUBA, BARCARENA): "amusma",
    (PORTO_VELHO, ITACOATIARA): "amussn", (PORTO_VELHO, BARCARENA): "amussn",
}
USINA_ONS_DA_ROTA.update({(d, o): e for (o, d), e in list(USINA_ONS_DA_ROTA.items())})

# Chuva acumulada em 7 dias (série clima.acum_7d da fonte clima já coletada, natureza ESTIMADO, desde
# 2010) nos polos que o NIVON já calcula. Só existe polo para o Tapajós: Porto Velho e Itacoatiara não
# têm polo de chuva, então as rotas do Madeira ficam SEM_REFERENCIA (lacuna registrada).
POLO_CHUVA = {ITAITUBA: "miritituba", SANTAREM: "santarem"}
