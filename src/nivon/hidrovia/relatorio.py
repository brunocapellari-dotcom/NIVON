"""Roda o módulo hidroviário sobre um extrato de eventos ANTAQ e grava só AGREGADOS.

    python -m nivon.hidrovia.relatorio --eventos eventos.csv --cotas cotas_ana.csv \\
        [--ons DADOS_HIDROLOGICOS_RES_2025.csv ...] [--corte 2025-07-01] --saida pasta/

  --eventos  CSV com as colunas oficiais da ANTAQ (Atracacao + TemposAtracacao + Carga unidas), uma
             linha por registro de carga; ex.: extrato das 4 rotas gerado da réplica.
  --cotas    CSV sem cabeçalho "estacao,AAAA-MM-DD,cota_cm" (cota diária da ANA já no BigQuery).
  --ons      CSV anual do ONS (opcional): acrescenta a vazão defluente da usina da rota na saída.
  --chuva    CSV sem cabeçalho "polo,AAAA-MM-DD,mm_7d" (opcional; série clima.acum_7d do BigQuery):
             navegação e carga por faixa de chuva (tercis) na origem, só onde há polo (Tapajós).

Saída: resumo.json (tudo agregado, com natureza e n) e vinculos.csv / comboios.csv para auditoria
local. Esses dois CSVs têm inscrição de barcaça e IDs da ANTAQ: ficam fora do repositório público.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from nivon.hidrovia import comboios, estimativas, eventos, hidrologia, rotas, vinculos
from nivon.hidrovia.estimativas import resumo


def _r(rota):
    return rotas.rotulo_rota(*rota)


def ler_ons(caminhos) -> dict[str, dict[date, Decimal]]:
    alvo = set(rotas.USINA_ONS_DA_ROTA.values())
    out: dict[str, dict[date, Decimal]] = defaultdict(dict)
    for c in caminhos or ():
        with open(c, encoding="utf-8-sig", newline="") as f:
            for ln in csv.DictReader(f, delimiter=";"):
                rid = (ln.get("id_reservatorio") or "").strip().lower()
                v = (ln.get("val_vazaodefluente") or "").strip()
                if rid in alvo and v and Decimal(v) > 0:
                    out[rid][date.fromisoformat(ln["din_instante"][:10])] = Decimal(v)
    return dict(out)


def ler_chuva(linhas) -> dict[str, dict[date, float]]:
    """polo -> dia -> mm acumulados em 7 dias. Valor vazio é ausência; duplicata divergente é erro."""
    out: dict[str, dict[date, float]] = defaultdict(dict)
    for ln in linhas:
        if len(ln) < 3 or not ln[2].strip():
            continue
        polo, dia, mm = ln[0].strip(), date.fromisoformat(ln[1].strip()), float(ln[2])
        if mm < 0:
            raise ValueError(f"chuva negativa em {polo} {dia}")
        if out[polo].get(dia, mm) != mm:
            raise ValueError(f"chuva divergente em {polo} {dia}")
        out[polo][dia] = mm
    return dict(out)


def tercis_chuva(chuva: dict, ate: date | None = None) -> dict[str, tuple[float, float]]:
    """Tercis (P33, P67) de cada polo, só com dias anteriores a `ate` (sem olhar o futuro do teste)."""
    lim = {}
    for polo, serie in chuva.items():
        vals = [v for d, v in serie.items() if ate is None or d < ate]
        if len(vals) >= 365:
            lim[polo] = (estimativas.percentil(vals, 1 / 3), estimativas.percentil(vals, 2 / 3))
    return lim


def faixa_chuva(chuva: dict, lim: dict, municipio: str, instante: datetime) -> str:
    polo = rotas.POLO_CHUVA.get(municipio)
    if polo is None or polo not in lim:
        return "SEM_REFERENCIA"
    mm = (chuva.get(polo) or {}).get(instante.astimezone(rotas.FUSO[municipio]).date())
    if mm is None:
        return "SEM_DADO"
    p33, p67 = lim[polo]
    return "SECO" if mm <= p33 else ("CHUVOSO" if mm > p67 else "MEDIO")


def movimentacao_semanal(evs: list[eventos.Evento]) -> tuple[list[dict], date | None]:
    """Barcaças e toneladas por semana (segunda a domingo, na hora local do terminal), rota, lado e grupo (INFORMADO: registro
    declarado à ANTAQ, contado por atracação). Embarque entra na semana da desatracação (saiu carregada);
    desembarque, na semana da chegada (chegou carregada). Grupo TODOS conta a barcaça uma vez só, mesmo com
    dois grupos na mesma atracação. A última semana é marcada parcial quando passa da última data da fonte;
    semana sem linha é semana sem registro no extrato (não é zero confirmado)."""
    def quando(e):
        t = e.desatracacao if e.operacao == "EMBARQUE" else e.chegada
        return t.astimezone(rotas.FUSO[e.municipio]) if t else None
    datas = [quando(e).date() for e in evs if quando(e)]
    ultima = max(datas) if datas else None
    acc = defaultdict(lambda: [0, Decimal(0)])
    for por_grupo in (True, False):
        for e in eventos.por_atracacao(evs, por_grupo=por_grupo):
            t = quando(e)
            if not t:
                continue
            d = t.date()
            semana = d - timedelta(days=d.weekday())
            k = (semana, _r(e.rota), e.sentido_rio, e.operacao, e.grupo if por_grupo else "TODOS")
            acc[k][0] += 1
            acc[k][1] += e.peso_t
    linhas = [{"semana_inicio": k[0].isoformat(), "rota": k[1], "sentido_rio": k[2], "operacao": k[3],
               "grupo": k[4], "barcacas": v[0], "toneladas": float(round(v[1], 1)),
               "semana_parcial": ultima is not None and k[0] + timedelta(days=6) > ultima,
               "natureza": "INFORMADO"} for k, v in sorted(acc.items())]
    return linhas, ultima


def analisar(evs: list[eventos.Evento], cotas: dict, ons: dict | None = None, corte: datetime | None = None,
             diag_eventos: dict | None = None, chuva: dict | None = None) -> tuple[dict, list, list]:
    praticas = comboios.praticas_declaracao(evs)
    vincs, diag_v = vinculos.vincular(evs)
    combs = comboios.reconstruir(vincs, praticas)
    ok = [v for v in vincs if v.status == vinculos.STATUS_OK]
    res: dict = {"gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "diagnostico_eventos": diag_eventos or {}, "diagnostico_vinculos": diag_v}

    # volume declarado por lado (INFORMADO): nunca somar embarque com desembarque
    vol = defaultdict(lambda: {"atracacoes": 0, "toneladas": Decimal(0)})
    estados = Counter()
    for e in eventos.por_atracacao(evs, por_grupo=True):  # parcelas de SH4 do mesmo grupo = uma atracação
        k = (_r(e.rota), e.sentido_rio, e.operacao, e.grupo)
        vol[k]["atracacoes"] += 1
        vol[k]["toneladas"] += e.peso_t
        estados[(e.sentido_rio, e.grupo, e.estado_na_saida)] += 1
    res["volume_declarado_por_lado"] = [
        {"rota": k[0], "sentido_rio": k[1], "operacao": k[2], "grupo": k[3], "atracacoes": v["atracacoes"],
         "toneladas": float(round(v["toneladas"], 1)), "natureza": "INFORMADO"} for k, v in sorted(vol.items())]
    semanal, ultima = movimentacao_semanal(evs)
    res["ultima_data_na_fonte"] = ultima.isoformat() if ultima else None
    if ultima:  # últimas 8 semanas no resumo (série inteira vai para semanal.csv)
        corte_sem = ultima - timedelta(days=ultima.weekday() + 7 * 7)
        res["movimentacao_semanal_recente"] = [r for r in semanal if r["grupo"] == "TODOS"
                                               and r["semana_inicio"] >= corte_sem.isoformat()]
    res["estado_barcaca_na_saida"] = [{"sentido_rio": a, "grupo": b, "estado": c, "eventos": n}
                                      for (a, b, c), n in sorted(estados.items())]
    res["pratica_declaracao"] = {f"{t}|{op}": p for (t, op), p in sorted(praticas.items())}

    # viagem por barcaça (INFERIDO) -> estatística (ESTIMADO)
    por_rota = defaultdict(list)
    for v in vinculos.por_viagem(ok):  # uma observação por viagem e grupo, não por SH4
        por_rota[(_r(v.rota), v.embarque.grupo)].append(v.horas)
    res["viagem_barcaca_saida_ate_chegada_h"] = {f"{a} | {b}": resumo(hs) for (a, b), hs in sorted(por_rota.items())}
    res["vinculos_por_rota"] = dict(sorted(Counter(_r(v.rota) for v in vincs).items()))
    por_ano = defaultdict(list)
    for v in vinculos.por_viagem(ok, por_grupo=False):
        por_ano[(_r(v.rota), v.embarque.desatracacao.year)].append(v.horas)
    res["viagem_barcaca_por_ano_h"] = {f"{a} | {y}": resumo(hs) for (a, y), hs in sorted(por_ano.items())}

    # comboios: formação x navegação
    comb = defaultdict(lambda: {"nav": [], "form": [], "barc": [], "t": []})
    for c in combs:
        k = (_r(c.rota), c.terminal_destino)
        comb[k]["nav"].append(c.navegacao_max_h)
        comb[k]["form"].append(c.formacao_h)
        comb[k]["barc"].append(c.barcacas)
        comb[k]["t"].append(float(c.toneladas))
    res["comboios"] = {f"{a} | destino {t}": {
        "comboios": len(v["nav"]), "natureza_comboio": "INFERIDO",
        "navegacao_limite_superior_h": resumo(v["nav"]), "formacao_h": resumo(v["form"]),
        "barcacas_vinculadas_por_comboio": resumo(v["barc"]), "toneladas_vinculadas_por_comboio": resumo(v["t"])}
        for (a, t), v in sorted(comb.items())}

    # navegação por fase do rio (régua ANA da rota, dia da última saída)
    por_fase = defaultdict(list)
    for c in combs:
        fx = estimativas.agrupar_fase(estimativas.fase_na_data(cotas, c.rota, c.ultima_saida))
        por_fase[(_r(c.rota), fx)].append(c.navegacao_max_h)
    res["navegacao_por_fase_do_rio_h"] = {f"{a} | {f}": resumo(hs) for (a, f), hs in sorted(por_fase.items())}
    viag_fase = defaultdict(list)
    for v in vinculos.por_viagem(ok):
        fx = estimativas.agrupar_fase(estimativas.fase_na_data(cotas, v.rota, v.embarque.desatracacao))
        viag_fase[(_r(v.rota), v.embarque.grupo, fx)].append(v.horas)
    res["viagem_barcaca_por_fase_do_rio_h"] = {f"{a} | {g} | {f}": resumo(hs)
                                              for (a, g, f), hs in sorted(viag_fase.items())}
    peso_fase = defaultdict(list)
    for e in eventos.por_atracacao(evs):  # carga da barcaça = soma das parcelas de SH4 da atracação
        if e.operacao == "EMBARQUE" and e.sentido_rio == "DESCIDA" and e.desatracacao:
            fx = estimativas.agrupar_fase(estimativas.fase_na_data(cotas, e.rota, e.desatracacao))
            peso_fase[(_r(e.rota), fx)].append(float(e.peso_t))
    res["carga_por_barcaca_por_fase_do_rio_t"] = {f"{a} | {f}": resumo(ps) for (a, f), ps in sorted(peso_fase.items())}
    if ons:
        vaz = defaultdict(list)
        for c in combs:
            usina = rotas.USINA_ONS_DA_ROTA.get(c.rota)
            d = c.ultima_saida.astimezone(rotas.FUSO[c.rota[0]]).date()
            q = (ons.get(usina) or {}).get(d)
            if q is not None:
                vaz[_r(c.rota)].append((float(q), c.navegacao_max_h))
        res["navegacao_x_vazao_ons"] = {}
        for rota, pares in sorted(vaz.items()):
            if len(pares) < 2 * estimativas.N_MIN_ESTIMAR:
                res["navegacao_x_vazao_ons"][rota] = {"n": len(pares), "situacao": "NAO_ESTIMAVEL"}
                continue
            pares.sort()
            meio = len(pares) // 2
            res["navegacao_x_vazao_ons"][rota] = {
                "vazao_mediana_m3s": round(estimativas.percentil([p[0] for p in pares], 0.5)),
                "navegacao_vazao_baixa_h": resumo([p[1] for p in pares[:meio]]),
                "navegacao_vazao_alta_h": resumo([p[1] for p in pares[meio:]]), "natureza": "ESTIMADO"}

    if chuva:
        lim = tercis_chuva(chuva, corte.date() if corte else None)
        res["tercis_chuva_7d_mm"] = {p: [round(x, 1) for x in v] for p, v in sorted(lim.items())}
        nav_ch, peso_ch = defaultdict(list), defaultdict(list)
        for c in combs:
            nav_ch[(_r(c.rota), faixa_chuva(chuva, lim, c.rota[0], c.ultima_saida))].append(c.navegacao_max_h)
        for e in eventos.por_atracacao(evs):
            if e.operacao == "EMBARQUE" and e.sentido_rio == "DESCIDA" and e.desatracacao:
                peso_ch[(_r(e.rota), faixa_chuva(chuva, lim, e.rota[0], e.desatracacao))].append(float(e.peso_t))
        res["navegacao_por_chuva_7d_na_origem_h"] = {f"{a} | {f}": resumo(hs) for (a, f), hs in sorted(nav_ch.items())}
        res["carga_por_barcaca_por_chuva_7d_na_origem_t"] = {f"{a} | {f}": resumo(ps)
                                                            for (a, f), ps in sorted(peso_ch.items())}
        res["natureza_chuva"] = "ESTIMADO (clima.acum_7d); Madeira sem polo de chuva = SEM_REFERENCIA"

    res["espera_destino_h"] = estimativas.esperas_destino(evs, praticas)
    op = defaultdict(list)
    for e in eventos.por_atracacao(evs, por_grupo=True, por_rota=False):  # duração é da atracação
        h = e.duracoes_h()["operacao"]
        if h is not None:
            op[(e.cdtup, e.operacao, e.grupo)].append(h)
    res["operacao_no_terminal_h"] = {f"{t}|{o}|{g}": resumo(hs) for (t, o, g), hs in sorted(op.items())}

    cic = estimativas.ciclos(evs)
    tipos = Counter((_r(c["rota"]), c["tipo"], c["grupo_volta"]) for c in cic)
    res["ciclo_pos_descarga"] = [{"rota_ida": a, "tipo": b, "grupo_volta": g, "casos": n, "natureza": "INFERIDO"}
                                 for (a, b, g), n in sorted(tipos.items(), key=lambda x: (x[0][0], x[0][1], x[0][2] or ""))]
    ret = defaultdict(list)
    for c in cic:
        if c["tipo"] != "OUTRO":
            ret[(_r(c["rota"]), c["tipo"])].append(c["horas"])
    res["retorno_apos_descarga_h"] = {f"{a} | {t}": resumo(hs) for (a, t), hs in sorted(ret.items())}

    pres = estimativas.pressao_semanal(evs)
    res["pressao_semanas_sinalizadas"] = [p for p in pres if p["pressao"]]
    res["pressao_semanas_total"] = len(pres)

    if corte:
        classif = {"fase_cota_ana": estimativas.classificador_fase(cotas)}
        if ons:
            lim = estimativas.limites_vazao(ons, corte.date())
            res["tercis_vazao_ons_antes_do_corte_m3s"] = {u: [round(x) for x in v] for u, v in lim.items()}
            classif["vazao_ons"] = estimativas.classificador_vazao(ons, lim)
        res["backtest_chegadas"] = estimativas.backtest_chegadas(vincs, corte, classif)
        melhor = classif.get("vazao_ons")
        base = estimativas.linhas_base_viagem([v for v in vincs if v.desembarque.chegada < corte], melhor)
        amostra = []
        for dia in (corte + timedelta(days=30 * k) for k in range(1, 6)):
            lu = estimativas.lineup(evs, dia)
            caminho = estimativas.a_caminho(vincs, dia, base, melhor)
            disp = estimativas.disponibilidade(cic, evs, dia)
            amostra.append({"instante": dia.isoformat(),
                            "lineup": {t: {"fila": v["fila"], "atracadas": v["atracadas"],
                                           "fila_t": float(v["fila_t"]), "natureza": v["natureza"]}
                                       for t, v in sorted(lu.items())},
                            "a_caminho_vinculadas": len(caminho),
                            "a_caminho_dentro_p10_p90": sum(1 for x in caminho if "p10" in x["estimativa"]
                                                           and x["estimativa"]["p10"] <= x["chegada_real"] <= x["estimativa"]["p90"]),
                            "disponibilidade": disp})
        res["retratos_retrospectivos"] = amostra
    return res, vincs, combs


def _json(o):
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eventos", type=Path, nargs="+", required=True)
    ap.add_argument("--terminais", type=Path, help="JSON CDTUP -> município (soma-se ao catálogo de rotas.py)")
    ap.add_argument("--cotas", type=Path, required=True)
    ap.add_argument("--ons", type=Path, nargs="*", default=[])
    ap.add_argument("--chuva", type=Path, help='CSV sem cabeçalho "polo,AAAA-MM-DD,mm_7d"')
    ap.add_argument("--corte", type=date.fromisoformat)
    ap.add_argument("--saida", type=Path, required=True)
    a = ap.parse_args(argv)
    terminais = dict(rotas.TERMINAIS)
    if a.terminais:
        extra = json.loads(a.terminais.read_text(encoding="utf-8"))
        for cod, mun in extra.items():
            if mun not in rotas.MUNICIPIOS or terminais.get(cod, mun) != mun:
                raise SystemExit(f"terminal {cod!r} com município inválido ou conflitante: {mun!r}")
            terminais[cod] = mun

    def linhas():
        for caminho in a.eventos:
            with open(caminho, encoding="utf-8-sig", newline="") as f:
                yield from csv.DictReader(f)
    evs, diag = eventos.ler_eventos(linhas(), terminais)
    with open(a.cotas, encoding="utf-8", newline="") as f:
        cotas = hidrologia.ler_cotas(csv.reader(f))
    corte = datetime.combine(a.corte, datetime.min.time(), timezone.utc) if a.corte else None
    chuva = None
    if a.chuva:
        with open(a.chuva, encoding="utf-8", newline="") as f:
            chuva = ler_chuva(csv.reader(f))
    res, vincs, combs = analisar(evs, cotas, ler_ons(a.ons), corte, diag, chuva)
    semanal, _ = movimentacao_semanal(evs)
    a.saida.mkdir(parents=True, exist_ok=True)
    (a.saida / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=_json))
    with open(a.saida / "vinculos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["capitania", "rota", "grupo", "id_embarque", "id_desembarque", "tup_origem", "tup_destino",
                    "saida_utc", "chegada_utc", "horas", "dif_peso", "status", "natureza"])
        for v in vincs:
            w.writerow([v.capitania, _r(v.rota), v.embarque.grupo, v.embarque.id, v.desembarque.id,
                        v.embarque.cdtup, v.desembarque.cdtup, v.embarque.desatracacao.isoformat(),
                        v.desembarque.chegada.isoformat(), f"{v.horas:.3f}", f"{v.dif_peso:.5f}", v.status,
                        v.natureza])
    with open(a.saida / "comboios.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rota", "terminal_destino", "chegada_utc", "barcacas", "toneladas", "formacao_h",
                    "navegacao_max_h", "grupos", "terminais_origem", "status", "natureza"])
        for c in combs:
            w.writerow([_r(c.rota), c.terminal_destino, c.chegada.isoformat(), c.barcacas, c.toneladas,
                        f"{c.formacao_h:.1f}", f"{c.navegacao_max_h:.1f}", "+".join(c.grupos),
                        "+".join(c.terminais_origem), vinculos.STATUS_OK, c.natureza])
    with open(a.saida / "semanal.csv", "w", newline="", encoding="utf-8") as f:  # só agregados, sem barcaça
        w = csv.DictWriter(f, fieldnames=["semana_inicio", "rota", "sentido_rio", "operacao", "grupo", "barcacas",
                                          "toneladas", "semana_parcial", "natureza"])
        w.writeheader()
        w.writerows(semanal)
    print(json.dumps({"eventos": len(evs), "vinculos": len(vincs), "comboios": len(combs),
                      "saida": str(a.saida)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
