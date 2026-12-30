"""Comboios reconstruídos e decomposição do tempo de viagem (formação x navegação). Tudo INFERIDO.

Descoberta da validação de 18/12/2026: a prática de declaração muda de terminal para terminal.
Alguns terminais de destino (ex.: BRPA018 em Barcarena, BRAM014 e BRAM091 em Itacoatiara) declaram a
MESMA "Data Chegada" para todas as barcaças de um comboio; outros (ex.: BRPA043 Vila do Conde, BRSTM)
declaram a chegada de cada barcaça ao berço. Consequências:
  - "espera para atracar" não é comparável entre terminais com práticas diferentes (a diferença de
    45 h x 0,1 h da prova de conceito é, em boa parte, a prática de declaração, não a fila);
  - só nos terminais que declaram por comboio dá para agrupar barcaças no mesmo comboio.

Num comboio reconstruído (barcaças vinculadas com a mesma chegada no mesmo terminal de destino):
  formação  = última saída da origem - primeira saída da origem (barcaças esperando o comboio fechar,
              inclusive barcaças-pulmão no fundeio de origem);
  navegação = chegada - última saída: LIMITE SUPERIOR da navegação (inclui parada no caminho).
As barcaças vinculadas são um piso da composição real (só entram as que passaram nas regras do vínculo).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from nivon.hidrovia.eventos import Evento
from nivon.hidrovia.vinculos import STATUS_OK, Vinculo

POR_COMBOIO, POR_BARCACA, MISTA, POUCOS_DADOS = "POR_COMBOIO", "POR_BARCACA", "MISTA", "POUCOS_DADOS"
MIN_EVENTOS_PRATICA = 20
LIMIAR_COMBOIO, LIMIAR_BARCACA = 0.8, 0.2
MIN_BARCACAS = 3  # grupo menor que isto não entra nas estatísticas de comboio


def praticas_declaracao(eventos: list[Evento]) -> dict[tuple[str, str], dict]:
    """(terminal, operação) -> fração de atracações cuja Data Chegada é compartilhada com outra atracação.
    Conta atracações distintas (IDAtracacao): uma barcaça com dois SH4 gera dois eventos, uma atracação."""
    vistos = defaultdict(set)
    for e in eventos:
        if e.chegada:
            vistos[(e.cdtup, e.operacao)].add((e.id, e.chegada))
    grupos = defaultdict(Counter)
    for chave, atrs in vistos.items():
        for _, chegada in atrs:
            grupos[chave][chegada] += 1
    out = {}
    for chave, cont in grupos.items():
        n = sum(cont.values())
        compart = sum(v for v in cont.values() if v > 1)
        frac = compart / n
        if n < MIN_EVENTOS_PRATICA:
            pratica = POUCOS_DADOS
        elif frac >= LIMIAR_COMBOIO:
            pratica = POR_COMBOIO
        elif frac <= LIMIAR_BARCACA:
            pratica = POR_BARCACA
        else:
            pratica = MISTA
        tamanhos = sorted(v for v in cont.values() if v > 1)
        out[chave] = {"eventos": n, "fracao_chegada_compartilhada": round(frac, 3), "pratica": pratica,
                      "mediana_grupo": tamanhos[len(tamanhos) // 2] if tamanhos else None,
                      "maior_grupo": tamanhos[-1] if tamanhos else None}
    return out


@dataclass(frozen=True)
class Comboio:
    rota: tuple[str, str]
    terminal_destino: str
    chegada: datetime
    vinculos: tuple[Vinculo, ...]
    natureza: str = "INFERIDO"

    @property
    def barcacas(self) -> int:
        """Barcaças físicas distintas (inscrição): uma barcaça com dois SH4 tem dois vínculos, uma barcaça."""
        return len({v.capitania for v in self.vinculos})

    @property
    def toneladas(self) -> Decimal:
        return sum((v.embarque.peso_t for v in self.vinculos), Decimal(0))

    @property
    def primeira_saida(self) -> datetime:
        return min(v.embarque.desatracacao for v in self.vinculos)

    @property
    def ultima_saida(self) -> datetime:
        return max(v.embarque.desatracacao for v in self.vinculos)

    @property
    def formacao_h(self) -> float:
        return (self.ultima_saida - self.primeira_saida).total_seconds() / 3600

    @property
    def navegacao_max_h(self) -> float:
        return (self.chegada - self.ultima_saida).total_seconds() / 3600

    @property
    def grupos(self) -> tuple[str, ...]:
        return tuple(sorted({v.embarque.grupo for v in self.vinculos}))

    @property
    def terminais_origem(self) -> tuple[str, ...]:
        return tuple(sorted({v.embarque.cdtup for v in self.vinculos}))


def reconstruir(vinculos: list[Vinculo], praticas: dict, minimo: int = MIN_BARCACAS) -> list[Comboio]:
    """Agrupa barcaças vinculadas pela chegada no terminal de destino que declara por comboio."""
    grupos = defaultdict(list)
    for v in vinculos:
        if v.status != STATUS_OK:
            continue
        d = v.desembarque
        if praticas.get((d.cdtup, "DESEMBARQUE"), {}).get("pratica") != POR_COMBOIO:
            continue
        grupos[(v.rota, d.cdtup, d.chegada)].append(v)
    return sorted((Comboio(rota, tup, cheg, tuple(vs)) for (rota, tup, cheg), vs in grupos.items()
                   if len({v.capitania for v in vs}) >= minimo), key=lambda c: (c.chegada, c.terminal_destino))
