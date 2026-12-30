"""Vínculo embarque -> desembarque da mesma barcaça: a viagem INFERIDA, nunca confirmada.

Regras (prova de conceito do ChatGPT, revalidadas e corrigidas em 18/12/2026):
  1. mesma inscrição na Capitania, mesma rota (origem e destino municipais) e mesma mercadoria (SH4);
  2. |peso embarcado - peso desembarcado| <= 1% do embarcado;
  3. mesmo código de destino; mesmo código de origem, ou origem BRITB (código municipal de Itaituba)
     no desembarque contra terminal de Itaituba no embarque;
  4. saída da origem (desatracação) -> chegada ao destino entre 1 h e 30 dias, em UTC (correção: a prova
     de conceito subtraía horas locais; Porto Velho UTC-4 x Barcarena UTC-3);
  5. candidato único dos dois lados (ambíguo é descartado, não escolhido);
  6. nenhuma outra chegada da mesma barcaça entre a saída e a chegada (em todas as atracações que o
     chamador fornecer; com só as das rotas, a checagem é mais fraca e isso vai no diagnóstico);
  7. abaixo do piso de plausibilidade da rota = INCONSISTENTE_TEMPO_CURTO (fica, marcado).

O tempo saída -> chegada NÃO é tempo de navegação: inclui espera de formação do comboio no fundeio de
origem, a navegação, e eventual parada no caminho. A decomposição está em comboios.py.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from nivon.hidrovia import rotas
from nivon.hidrovia.eventos import Evento

STATUS_OK = "CANDIDATO_NAO_CONFIRMADO"
STATUS_CURTO = "INCONSISTENTE_TEMPO_CURTO"


@dataclass(frozen=True)
class Vinculo:
    embarque: Evento
    desembarque: Evento
    horas: float
    dif_peso: float
    status: str
    natureza: str = "INFERIDO"

    @property
    def rota(self):
        return self.embarque.rota

    @property
    def capitania(self):
        return self.embarque.capitania


def _origem_compativel(e: Evento, d: Evento) -> bool:
    if e.origem == d.origem:
        return True
    return d.origem in rotas.CODIGOS_MUNICIPAIS and rotas.TERMINAIS.get(d.origem) == e.origem_mun


def vincular(eventos: list[Evento], chegadas_por_capitania: dict[str, list[tuple[str, datetime]]] | None = None
             ) -> tuple[list[Vinculo], dict]:
    """Vínculos candidatos. `chegadas_por_capitania`: todas as atracações conhecidas da barcaça
    (id, chegada UTC), de qualquer terminal ou carga; sem isso usa só os eventos recebidos."""
    emb = defaultdict(list)
    des = defaultdict(list)
    for ev in eventos:
        if ev.capitania is None:
            continue
        chave = (ev.capitania, ev.origem_mun, ev.destino_mun, ev.sh4)
        if ev.operacao == "EMBARQUE" and ev.desatracacao:
            emb[chave].append(ev)
        elif ev.operacao == "DESEMBARQUE" and ev.chegada:
            des[chave].append(ev)
    if chegadas_por_capitania is None:
        chegadas_por_capitania = defaultdict(list)
        for ev in eventos:
            if ev.capitania and ev.chegada:
                chegadas_por_capitania[ev.capitania].append((ev.id, ev.chegada))
        fonte_checagem = "so_eventos_das_rotas"
    else:
        fonte_checagem = "atracacoes_completas"
    pares = []
    for chave, saidas in emb.items():
        for e in saidas:
            for d in des.get(chave, ()):
                horas = (d.chegada - e.desatracacao).total_seconds() / 3600
                if not rotas.JANELA_VINCULO_H[0] <= horas <= rotas.JANELA_VINCULO_H[1]:
                    continue
                if e.destino != d.destino or not _origem_compativel(e, d):
                    continue
                dif = float(abs(e.peso_t - d.peso_t) / e.peso_t)
                if dif > rotas.TOLERANCIA_PESO:
                    continue
                pares.append((e, d, horas, dif))
    usos_e, usos_d = defaultdict(int), defaultdict(int)
    for e, d, _, _ in pares:
        usos_e[(e.id, e.sh4)] += 1
        usos_d[(d.id, d.sh4)] += 1
    unicos = [p for p in pares if usos_e[(p[0].id, p[0].sh4)] == 1 and usos_d[(p[1].id, p[1].sh4)] == 1]
    diag = {"pares_compativeis": len(pares), "ambiguos_descartados": len(pares) - len(unicos),
            "checagem_chegada_intermediaria": fonte_checagem, "chegada_intermediaria_descartados": 0,
            "embarques_elegiveis": sum(len(v) for v in emb.values()),
            "desembarques_elegiveis": sum(len(v) for v in des.values())}
    vinculos = []
    for e, d, horas, dif in unicos:
        outras = [c for i, c in chegadas_por_capitania.get(e.capitania, ())
                  if i not in (e.id, d.id) and e.desatracacao < c < d.chegada]
        if outras:
            diag["chegada_intermediaria_descartados"] += 1
            continue
        status = STATUS_CURTO if horas < rotas.PISO_HORAS[e.rota] else STATUS_OK
        vinculos.append(Vinculo(e, d, horas, dif, status))
    diag["vinculos"] = len(vinculos)
    diag["inconsistentes_tempo_curto"] = sum(1 for v in vinculos if v.status == STATUS_CURTO)
    return vinculos, diag


def toneladas(vinculos: list[Vinculo]) -> Decimal:
    return sum((v.embarque.peso_t for v in vinculos), Decimal(0))


def por_viagem(vinculos: list[Vinculo], por_grupo: bool = True) -> list[Vinculo]:
    """Uma observação por viagem física: o par (atracação de embarque, atracação de desembarque),
    e também por grupo de carga quando por_grupo. vincular() guarda um vínculo por SH4, então uma barcaça
    com três fertilizantes daria três "viagens" iguais nas estatísticas sem isto. Horas e status são os do
    par (as datas são da atracação, iguais em todas as parcelas)."""
    vistos, out = set(), []
    for v in vinculos:
        chave = (v.embarque.id, v.desembarque.id) + ((v.embarque.grupo,) if por_grupo else ())
        if chave not in vistos:
            vistos.add(chave)
            out.append(v)
    return out
