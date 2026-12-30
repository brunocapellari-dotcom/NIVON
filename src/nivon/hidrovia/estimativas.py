"""Estatísticas, line-up por terminal, chegadas estimadas, disponibilidade de barcaças e pressão.

Naturezas (nunca misturadas):
  INFORMADO  contagem/soma/estado reconstruído direto dos carimbos declarados à ANTAQ;
  INFERIDO   vínculo de viagem, comboio, retorno vazio;
  ESTIMADO   percentis, chegada prevista, disponibilidade futura, índice de pressão.
Toda estatística sai com o n; com menos de N_MIN_ESTIMAR casos: NAO_ESTIMAVEL; abaixo de
N_AMOSTRA_BOA: AMOSTRA_PEQUENA (sai, mas marcada).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from nivon.hidrovia import hidrologia, rotas
from nivon.hidrovia.eventos import Evento, por_atracacao
from nivon.hidrovia.vinculos import STATUS_OK, Vinculo, por_viagem

N_MIN_ESTIMAR = 5
N_AMOSTRA_BOA = 30
ESPERA_LONGA_H = 120  # chegada -> atracação acima disto no destino: barcaça parada como pulmão (INFERIDO)


def percentil(valores: list[float], q: float) -> float:
    """Interpolação linear (mesma convenção do pandas/numpy padrão)."""
    xs = sorted(valores)
    if not xs:
        raise ValueError("lista vazia")
    pos = (len(xs) - 1) * q
    i = int(pos)
    f = pos - i
    return xs[i] if i + 1 >= len(xs) else xs[i] + (xs[i + 1] - xs[i]) * f


def resumo(valores: list[float]) -> dict:
    vs = [v for v in valores if v is not None]
    n = len(vs)
    if n < N_MIN_ESTIMAR:
        return {"n": n, "situacao": "NAO_ESTIMAVEL", "natureza": "ESTIMADO"}
    return {"n": n, "situacao": "OK" if n >= N_AMOSTRA_BOA else "AMOSTRA_PEQUENA", "natureza": "ESTIMADO",
            "p10": round(percentil(vs, 0.1), 1), "p50": round(percentil(vs, 0.5), 1),
            "p90": round(percentil(vs, 0.9), 1)}


# ---------------------------------------------------------------- fase do rio por evento

_CACHE_FASE: dict = {}


def fase_na_data(cotas: dict[str, dict[date, Decimal]], rota: tuple[str, str], instante: datetime) -> str:
    """Fase do rio na régua da rota, no dia local da origem (cache por régua e dia: muitos eventos
    caem no mesmo dia)."""
    est = rotas.REGUA_DA_ROTA.get(rota)
    serie = cotas.get(est or "", {})
    dia = instante.astimezone(rotas.FUSO[rota[0]]).date()
    if not serie:
        return "SEM_REFERENCIA"
    chave = (id(cotas), len(serie), est, dia)
    if chave not in _CACHE_FASE:
        _CACHE_FASE[chave] = hidrologia.fase(serie, dia)["fase"]
    return _CACHE_FASE[chave]


def limites_vazao(ons: dict[str, dict[date, Decimal]], ate: date) -> dict[str, tuple[float, float]]:
    """Tercis climatológicos da vazão defluente de cada usina, só com dias ANTES de `ate`."""
    out = {}
    for usina, serie in ons.items():
        vs = [float(v) for d, v in serie.items() if d < ate]
        if len(vs) >= 365:
            out[usina] = (percentil(vs, 1 / 3), percentil(vs, 2 / 3))
    return out


def faixa_vazao(ons, limites, rota: tuple[str, str], instante: datetime) -> str:
    """VAZAO_BAIXA / VAZAO_MEDIA / VAZAO_ALTA na usina do ONS da rota, no dia local da saída."""
    usina = rotas.USINA_ONS_DA_ROTA.get(rota)
    q = (ons.get(usina) or {}).get(instante.astimezone(rotas.FUSO[rota[0]]).date())
    if q is None or usina not in limites:
        return "SEM_REFERENCIA"
    lo, hi = limites[usina]
    return "VAZAO_BAIXA" if float(q) < lo else ("VAZAO_ALTA" if float(q) > hi else "VAZAO_MEDIA")


def agrupar_fase(fase: str) -> str:
    """Faixas largas para não picotar amostra: BAIXA (muito baixa + baixa), NORMAL, ALTA (alta + muito alta)."""
    return {"MUITO_BAIXA": "BAIXA", "BAIXA": "BAIXA", "NORMAL": "NORMAL", "ALTA": "ALTA",
            "MUITO_ALTA": "ALTA"}.get(fase, "SEM_REFERENCIA")


# ---------------------------------------------------------------- chegada estimada e backtest

def classificador_fase(cotas):
    return lambda rota, instante: agrupar_fase(fase_na_data(cotas, rota, instante))


def classificador_vazao(ons, limites):
    return lambda rota, instante: faixa_vazao(ons, limites, rota, instante)


def linhas_base_viagem(vinculos: list[Vinculo], classificar=None) -> dict:
    """Horas saída da origem -> chegada declarada no destino, por (rota, grupo, faixa) e também com
    grupo TODOS e faixa TODAS (recuos quando a combinação tem pouca amostra)."""
    por = defaultdict(list)
    ok = [v for v in vinculos if v.status == STATUS_OK]
    # uma observação por viagem e grupo; no recuo TODOS, uma por viagem (parcelas de SH4 não contam a mais)
    for vs, grupo_de in ((por_viagem(ok), lambda v: v.embarque.grupo),
                         (por_viagem(ok, por_grupo=False), lambda v: "TODOS")):
        for v in vs:
            fx = classificar(v.rota, v.embarque.desatracacao) if classificar else "TODAS"
            for f in {fx, "TODAS"}:
                por[(v.rota, grupo_de(v), f)].append(v.horas)
    return {k: resumo(vs) for k, vs in por.items()}


def chegada_estimada(embarque: Evento, base: dict, classificar=None) -> dict:
    """Chegada prevista ao destino de uma barcaça que saiu carregada. ESTIMADO, com faixa P10-P90.
    Ordem de recuo: (grupo, faixa do rio) -> (grupo, todas) -> (todos os grupos, faixa) -> (todos, todas)."""
    fx = classificar(embarque.rota, embarque.desatracacao) if classificar else "TODAS"
    g = embarque.grupo
    for chave in ((embarque.rota, g, fx), (embarque.rota, g, "TODAS"), (embarque.rota, "TODOS", fx),
                  (embarque.rota, "TODOS", "TODAS")):
        r = base.get(chave)
        if r and r["situacao"] != "NAO_ESTIMAVEL":
            s = embarque.desatracacao
            return {"natureza": "ESTIMADO", "base": f"{chave[1]}|{chave[2]}", "n_base": r["n"],
                    "p10": s + timedelta(hours=r["p10"]), "p50": s + timedelta(hours=r["p50"]),
                    "p90": s + timedelta(hours=r["p90"])}
    return {"natureza": "ESTIMADO", "situacao": "NAO_ESTIMAVEL"}


def backtest_chegadas(vinculos: list[Vinculo], corte: datetime, classificadores: dict | None = None) -> dict:
    """Treina a base com vínculos que CHEGARAM antes do corte e testa nos que SAÍRAM depois dele.
    Mede o erro absoluto da P50 e a cobertura da faixa P10-P90 (ideal ~80%), sem e com cada
    classificador do rio (fase da cota ANA, faixa de vazão ONS)."""
    treino = [v for v in vinculos if v.desembarque.chegada < corte]
    teste = por_viagem([v for v in vinculos if v.embarque.desatracacao >= corte and v.status == STATUS_OK])
    out = {}
    for nome, classificar in {"sem_rio": None, **(classificadores or {})}.items():
        base = linhas_base_viagem(treino, classificar)
        por_rota = defaultdict(lambda: {"erros": [], "dentro": 0, "n": 0, "sem_base": 0})
        for v in teste:
            est = chegada_estimada(v.embarque, base, classificar)
            acc = por_rota[(v.rota, v.embarque.grupo)]
            if "p50" not in est:
                acc["sem_base"] += 1
                continue
            real = v.desembarque.chegada
            acc["n"] += 1
            acc["erros"].append(abs((real - est["p50"]).total_seconds()) / 3600)
            acc["dentro"] += est["p10"] <= real <= est["p90"]
        out[nome] = {
            f"{rotas.rotulo_rota(*rota)} | {grupo}": {
                "natureza": "ESTIMADO", "n_teste": a["n"], "sem_base": a["sem_base"],
                "erro_abs_mediano_h": round(percentil(a["erros"], 0.5), 1) if a["erros"] else None,
                "cobertura_p10_p90": round(a["dentro"] / a["n"], 3) if a["n"] else None}
            for (rota, grupo), a in sorted(por_rota.items())}
    out["corte"] = corte.isoformat()
    out["n_treino"], out["n_teste"] = len(treino), len(teste)
    return out


# ---------------------------------------------------------------- line-up hidroviário por terminal

def lineup(eventos: list[Evento], instante: datetime) -> dict[str, dict]:
    """Retrato do terminal num instante, pelos carimbos declarados (realizado reconstruído, INFORMADO;
    NÃO é line-up programado). fila = chegou e não atracou; atracadas = entre atracação e desatracação."""
    out = defaultdict(lambda: {"fila": 0, "fila_t": Decimal(0), "atracadas": 0, "atracadas_t": Decimal(0),
                               "natureza": "INFORMADO"})
    na_fila, atracadas = defaultdict(set), defaultdict(set)  # barcaça = atracação distinta, não parcela
    for e in eventos:
        if e.chegada and e.chegada <= instante and (e.atracacao is None or instante < e.atracacao):
            if e.atracacao is None:
                continue  # sem atracação declarada não dá para dizer até quando esteve na fila
            na_fila[e.cdtup].add(e.id)
            out[e.cdtup]["fila_t"] += e.peso_t
        elif e.atracacao and e.desatracacao and e.atracacao <= instante < e.desatracacao:
            atracadas[e.cdtup].add(e.id)
            out[e.cdtup]["atracadas_t"] += e.peso_t
    for tup, ids in na_fila.items():
        out[tup]["fila"] = len(ids)
    for tup, ids in atracadas.items():
        out[tup]["atracadas"] = len(ids)
    return dict(out)


def a_caminho(vinculos: list[Vinculo], instante: datetime, base: dict, classificar=None) -> list[dict]:
    """Barcaças vinculadas que já tinham saído da origem e ainda não tinham chegado no instante, com a
    chegada estimada (o que um line-up de chegadas mostraria). Retrospectivo: só vale para validar o
    método enquanto a ANTAQ publica com defasagem."""
    viagens = defaultdict(list)  # uma barcaça a caminho por par de atracações, não uma por SH4
    for v in vinculos:
        if v.status == STATUS_OK and v.embarque.desatracacao <= instante < v.desembarque.chegada:
            viagens[(v.embarque.id, v.desembarque.id)].append(v)
    out = []
    for vs in viagens.values():
        v = max(vs, key=lambda x: x.embarque.peso_t)  # a estimativa usa o grupo da maior parcela
        est = chegada_estimada(v.embarque, base, classificar)
        out.append({"terminal_destino": v.desembarque.cdtup, "rota": v.rota,
                    "grupo": "+".join(sorted({x.embarque.grupo for x in vs})),
                    "toneladas": sum((x.embarque.peso_t for x in vs), Decimal(0)), "estimativa": est,
                    "chegada_real": v.desembarque.chegada})
    return out


# ---------------------------------------------------------------- barcaças-pulmão e espera

def esperas_destino(eventos: list[Evento], praticas: dict) -> dict:
    """Espera chegada -> atracação no destino, por terminal, separando a prática de declaração."""
    por = defaultdict(list)
    for e in por_atracacao(eventos, por_rota=False):  # presença física no terminal
        if e.operacao != "DESEMBARQUE":
            continue
        h = e.duracoes_h()["espera_atracacao"]
        if h is not None:
            por[e.cdtup].append(h)
    out = {}
    for tup, hs in sorted(por.items()):
        r = resumo(hs)
        r["pratica_declaracao"] = praticas.get((tup, "DESEMBARQUE"), {}).get("pratica")
        r["fracao_espera_longa"] = round(sum(h > ESPERA_LONGA_H for h in hs) / len(hs), 3)
        r["natureza_fracao"] = "INFERIDO"
        out[tup] = r
    return out


# ---------------------------------------------------------------- ciclo da barcaça e disponibilidade

def ciclos(eventos: list[Evento]) -> list[dict]:
    """Depois de descarregar no destino, o que a mesma barcaça fez a seguir (INFERIDO):
       RETORNO_COM_CARGA   próximo evento é embarque no mesmo município do destino (ex.: fertilizante),
                           inclusive na própria atracação da descarga (aí 0 h);
                           ou desembarque com carga declarada na origem da viagem (voltou carregada,
                           mesmo sem o embarque no destino registrado);
       RETORNO_VAZIO       próximo evento é embarque na origem da viagem, sem carga declarada no meio;
       OUTRO               próximo evento em outro lugar.
    Horas de retorno = desatracação no destino -> chegada na origem do próximo embarque lá.
    O "próximo evento" é a próxima ATRACAÇÃO física distinta da barcaça, nunca outra parcela da mesma
    descarga: uma descarga com cargas de rotas diferentes vira uma entrada por rota, e cada uma é
    comparada com a mesma atracação seguinte, sem depender da ordem das linhas."""
    parcelas = defaultdict(list)  # descargas por rota (o lado "ida" do ciclo)
    visitas: dict[str, dict[str, dict]] = defaultdict(dict)  # capitania -> id da atracação -> visita física
    for e in por_atracacao(eventos):
        if not e.capitania or not (e.chegada or e.desatracacao):
            continue
        parcelas[e.capitania].append(e)
        v = visitas[e.capitania].setdefault(e.id, {"id": e.id, "inicio": e.chegada or e.desatracacao,
                                                   "chegada": e.chegada, "municipio": e.municipio,
                                                   "embarque_grupos": set(), "embarque_inicio": None,
                                                   "desembarque_grupos": set()})
        if e.operacao == "DESEMBARQUE":
            v["desembarque_grupos"].update(e.grupo.split("+"))
        if e.operacao == "EMBARQUE":
            v["embarque_grupos"].update(e.grupo.split("+"))
            ini = e.inicio or e.atracacao or e.chegada  # quando o carregamento começou (melhor carimbo disponível)
            if ini and (v["embarque_inicio"] is None or ini < v["embarque_inicio"]):
                v["embarque_inicio"] = ini
    out = []
    for cap, evs in parcelas.items():
        ordem = sorted(visitas[cap].values(), key=lambda v: (v["inicio"], v["id"]))
        seguinte = {a["id"]: b for a, b in zip(ordem, ordem[1:])}
        for a in evs:
            if a.operacao != "DESEMBARQUE" or not a.desatracacao:
                continue
            propria = visitas[cap][a.id]["embarque_grupos"]
            if propria:  # recarregou na própria atracação: saiu carregada, desfecho já conhecido, 0 h de espera
                out.append({"capitania": cap, "id_descarga": a.id, "rota": a.rota, "grupo_ida": a.grupo,
                            "tipo": "RETORNO_COM_CARGA", "grupo_volta": "+".join(sorted(propria)), "horas": 0.0,
                            "saida_destino": a.desatracacao, "desfecho_conhecido_em": a.desatracacao,
                            "natureza": "INFERIDO"})
                continue
            b = seguinte.get(a.id)
            if not b or not b["chegada"] or b["chegada"] <= a.desatracacao:
                continue
            embarque = bool(b["embarque_grupos"])
            chegou_carregada = bool(b["desembarque_grupos"]) and b["municipio"] == a.origem_mun
            grupo_volta = None
            if embarque and b["municipio"] == a.municipio:
                tipo, grupo_volta = "RETORNO_COM_CARGA", b["embarque_grupos"]
            elif chegou_carregada:
                # desembarcou carga na origem: voltou carregada, mesmo sem o embarque no destino registrado
                tipo, grupo_volta = "RETORNO_COM_CARGA", b["desembarque_grupos"]
            elif embarque and b["municipio"] == a.origem_mun:
                tipo = "RETORNO_VAZIO"
            else:
                tipo = "OUTRO"
            out.append({"capitania": cap, "id_descarga": a.id, "rota": a.rota, "grupo_ida": a.grupo, "tipo": tipo,
                        "grupo_volta": "+".join(sorted(grupo_volta)) if grupo_volta else None,
                        "horas": (b["chegada"] - a.desatracacao).total_seconds() / 3600,
                        "saida_destino": a.desatracacao,
                        # quando o desfecho passa a ser conhecido: volta carregada = início do carregamento
                        # (chegar ao terminal ainda não diz se vai carregar); vazia ou outro lugar = chegada
                        # (chegada à origem com carga declarada já mostra que voltou carregada)
                        "desfecho_conhecido_em": (b["embarque_inicio"] or b["chegada"])
                        if tipo == "RETORNO_COM_CARGA" and not chegou_carregada else b["chegada"],
                        "natureza": "INFERIDO"})
    return out


def disponibilidade(ciclos_lista: list[dict], descargas: list[Evento], instante: datetime,
                    horizonte_dias: int = 14) -> dict:
    """Barcaças que descarregaram no destino nos últimos 30 dias e devem voltar vazias à origem nos
    próximos `horizonte_dias` (ESTIMADO). Só usa o que já tinha acontecido até o instante:
      - tempo de volta = P50 dos retornos vazios da rota já concluídos;
      - taxa de volta vazia = fração das descargas de 30 a 120 dias antes que voltaram vazias à origem
        (parte das barcaças volta com carga, vai para outro lugar ou some do registro).
    barcacas_esperadas = descargas cuja volta prevista cai no horizonte x taxa; descarga cujo ciclo já se
    encerrou antes do instante sai da previsão: voltou vazia (ja_voltaram) ou voltou carregada / foi a outro
    lugar (ja_seguiram_outro_ciclo). Conferência
    retrospectiva (observadas_depois): retornos vazios que de fato aconteceram no horizonte.
    Não cobre empurradores: não há dado aberto deles."""
    descargas = por_atracacao(descargas)  # dois SH4 ou dois terminais do mesmo município = uma descarga
    vazios = [c for c in ciclos_lista if c["tipo"] == "RETORNO_VAZIO"]
    concluidos = [c for c in vazios if c["saida_destino"] + timedelta(hours=c["horas"]) <= instante]
    base = defaultdict(list)
    for c in concluidos:
        base[c["rota"]].append(c["horas"])
    res = {r: resumo(hs) for r, hs in base.items()}
    voltou = {(c["id_descarga"], c["rota"]) for c in concluidos}  # a rota na chave: a volta de uma rota não conta para outra
    # ciclo já encerrado de outro jeito (voltou carregada, foi a outro lugar): não volta vazia no horizonte
    # (volta carregada só conta quando o carregamento começou, não na chegada ao terminal)
    encerrou_outro = {(c["id_descarga"], c["rota"]) for c in ciclos_lista if c["tipo"] != "RETORNO_VAZIO"
                      and (c.get("desfecho_conhecido_em")
                           or c["saida_destino"] + timedelta(hours=c["horas"])) <= instante}
    taxa_n, taxa_ok = defaultdict(int), defaultdict(int)
    for d in descargas:
        if (d.operacao == "DESEMBARQUE" and d.desatracacao
                and instante - timedelta(days=120) <= d.desatracacao < instante - timedelta(days=30)):
            taxa_n[d.rota] += 1
            taxa_ok[d.rota] += (d.id, d.rota) in voltou
    taxa = {r: taxa_ok[r] / n for r, n in taxa_n.items() if n >= N_MIN_ESTIMAR}
    previstas = defaultdict(lambda: {"descargas_com_volta_no_horizonte": 0, "sem_base": 0,
                                     "taxa_volta_vazia": None, "barcacas_esperadas": None,
                                     "observadas_depois": 0, "ja_voltaram": 0,
                                     "ja_seguiram_outro_ciclo": 0})
    limite = instante + timedelta(days=horizonte_dias)
    for d in descargas:
        if d.operacao != "DESEMBARQUE" or not d.desatracacao or not (instante - timedelta(days=30) <= d.desatracacao <= instante):
            continue
        chave = (d.destino_mun, d.origem_mun)  # volta = destino -> origem
        if (d.id, d.rota) in voltou or (d.id, d.rota) in encerrou_outro:  # desfecho já conhecido no instante
            previstas[chave]["ja_voltaram" if (d.id, d.rota) in voltou else "ja_seguiram_outro_ciclo"] += 1
            r = res.get(d.rota)
            if r and r["situacao"] != "NAO_ESTIMAVEL" and d.rota in taxa:
                previstas[chave]["taxa_volta_vazia"] = round(taxa[d.rota], 3)
            continue
        r = res.get(d.rota)
        if not r or r["situacao"] == "NAO_ESTIMAVEL" or d.rota not in taxa:
            previstas[chave]["sem_base"] += 1
            continue
        previstas[chave]["taxa_volta_vazia"] = round(taxa[d.rota], 3)
        if instante < d.desatracacao + timedelta(hours=r["p50"]) <= limite:
            previstas[chave]["descargas_com_volta_no_horizonte"] += 1
    for chave, p in previstas.items():
        if p["taxa_volta_vazia"] is not None:
            p["barcacas_esperadas"] = round(p["descargas_com_volta_no_horizonte"] * p["taxa_volta_vazia"])
    # conferência retrospectiva: retornos que de fato aconteceram no horizonte, das mesmas descargas
    for c in vazios:
        s = c["saida_destino"]
        if instante - timedelta(days=30) <= s <= instante and instante < s + timedelta(hours=c["horas"]) <= limite:
            previstas[(c["rota"][1], c["rota"][0])]["observadas_depois"] += 1
    return {"natureza": "ESTIMADO", "horizonte_dias": horizonte_dias,
            "por_volta": {rotas.rotulo_rota(*k): v for k, v in previstas.items()},
            "ciclo_retorno_vazio": {rotas.rotulo_rota(*k): v for k, v in res.items()}}


# ---------------------------------------------------------------- pressão / gargalo

def pressao_semanal(eventos: list[Evento]) -> list[dict]:
    """Por terminal de destino e semana: chegadas, atracações e espera P50 contra a espera P50 do próprio
    terminal no período todo (índice > 1,5 com fila crescendo = pressão). ESTIMADO."""
    base, semana = defaultdict(list), defaultdict(lambda: {"chegadas": 0, "atracacoes": 0, "esperas": []})
    eventos = por_atracacao(eventos, por_rota=False)  # presença física no terminal
    for e in eventos:
        if e.operacao != "DESEMBARQUE" or not e.chegada:
            continue
        h = e.duracoes_h()["espera_atracacao"]
        if h is not None:
            base[e.cdtup].append(h)
        local = e.chegada.astimezone(rotas.FUSO[e.municipio]).date()
        seg = local - timedelta(days=local.weekday())
        s = semana[(e.cdtup, seg)]
        s["chegadas"] += 1
        if h is not None:
            s["esperas"].append(h)
        if e.atracacao:
            al = e.atracacao.astimezone(rotas.FUSO[e.municipio]).date()
            semana[(e.cdtup, al - timedelta(days=al.weekday()))]["atracacoes"] += 1
    p50 = {t: percentil(hs, 0.5) for t, hs in base.items() if len(hs) >= N_AMOSTRA_BOA}
    # borda do recorte: chegada antes do início do extrato só entra se atracou dentro dele, o que
    # infla a espera das primeiras semanas; elas ficam de fora
    atr = sorted(e.atracacao for e in eventos if e.atracacao)
    inicio = (atr[len(atr) // 100] + timedelta(days=7)).date() if atr else None  # 1º percentil: ignora avulsos
    out = []
    for (tup, seg), s in sorted(semana.items()):
        if inicio and seg < inicio:
            continue
        idx = None
        if tup in p50 and len(s["esperas"]) >= N_MIN_ESTIMAR and p50[tup] > 0:
            idx = round(percentil(s["esperas"], 0.5) / p50[tup], 2)
        out.append({"terminal": tup, "semana": seg.isoformat(), "chegadas": s["chegadas"],
                    "atracacoes": s["atracacoes"], "saldo_fila": s["chegadas"] - s["atracacoes"],
                    "indice_espera": idx, "pressao": bool(idx and idx > 1.5 and s["chegadas"] > s["atracacoes"]),
                    "natureza": "ESTIMADO"})
    return out
