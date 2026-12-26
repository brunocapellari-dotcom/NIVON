"""Resumo curto do resumo.json do módulo hidroviário, para colar na conversa ou na PR.

    python -m nivon.hidrovia.relatorio_curto resultado/resumo.json [manifesto.json]

Só agregados (contagens, percentis, erros de backtest); nenhuma inscrição de barcaça ou ID da ANTAQ.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def _p(r: dict | None) -> str:
    if not r:
        return "-"
    if r.get("situacao") == "NAO_ESTIMAVEL":
        return f"n={r.get('n', 0)} não estimável"
    marca = " (amostra pequena)" if r.get("situacao") == "AMOSTRA_PEQUENA" else ""
    return f"n={r['n']} P10 {r['p10']} | P50 {r['p50']} | P90 {r['p90']}{marca}"


def linhas(res: dict, manifesto: dict | None = None) -> list[str]:
    out = []
    if manifesto:
        anos = manifesto.get("anos", {})
        ok = [a for a, r in anos.items() if r.get("situacao") == "OK"]
        out.append(f"Réplica ANTAQ revisão {manifesto.get('revisao', '?')[:10]}: {len(ok)}/{len(anos)} anos OK")
        for a, r in anos.items():
            if r.get("situacao") != "OK":
                out.append(f"  {a}: {r.get('motivo', 'falhou')}")
        ultimos = [(a, r) for a, r in sorted(anos.items()) if r.get("situacao") == "OK" and r.get("ultima_data")]
        if ultimos:  # ano mais recente com dado: mostra até que dia a fonte vai (ano corrente sai aos poucos)
            a, r = ultimos[-1]
            out.append(f"  ano mais recente: {a}, de {r.get('primeira_data')} até {r['ultima_data']}")
        prova = (anos.get("2025") or {}).get("mesmo_arquivo_da_prova_de_conceito")
        if prova is not None:
            out.append(f"  2025 igual ao arquivo da prova de conceito: {prova}")
    de, dv = res.get("diagnostico_eventos", {}), res.get("diagnostico_vinculos", {})
    out.append(f"Eventos {de.get('eventos')} (sem capitania {de.get('sem_capitania')}, terminais não catalogados "
               f"{len(de.get('terminal_nao_catalogado', {}))}); vínculos {dv.get('vinculos')} "
               f"(ambíguos descartados {dv.get('ambiguos_descartados')}, tempo curto {dv.get('inconsistentes_tempo_curto')})")
    out.append("Vínculos por rota: " + "; ".join(f"{k} {v}" for k, v in res.get("vinculos_por_rota", {}).items()))
    out.append("Viagem da barcaça, saída -> chegada (h, INFERIDO/ESTIMADO):")
    out += [f"  {k}: {_p(v)}" for k, v in res.get("viagem_barcaca_saida_ate_chegada_h", {}).items()]
    out.append("Comboios (navegação = limite superior; formação na origem):")
    for k, v in res.get("comboios", {}).items():
        out.append(f"  {k}: {v['comboios']} comboios; navegação {_p(v['navegacao_limite_superior_h'])}; "
                   f"formação P50 {v['formacao_h'].get('p50', '-')}")
    out.append("Carga por barcaça na descida, por fase do rio (t):")
    out += [f"  {k}: {_p(v)}" for k, v in res.get("carga_por_barcaca_por_fase_do_rio_t", {}).items()]
    if res.get("navegacao_por_chuva_7d_na_origem_h"):
        out.append(f"Navegação por chuva de 7 dias na origem (tercis {res.get('tercis_chuva_7d_mm')}):")
        out += [f"  {k}: {_p(v)}" for k, v in res["navegacao_por_chuva_7d_na_origem_h"].items()
                if not k.endswith("SEM_REFERENCIA")]
    bt = res.get("backtest_chegadas")
    if bt:
        out.append(f"Backtest de chegada (corte {bt['corte'][:10]}, treino {bt['n_treino']}, teste {bt['n_teste']}): "
                   "erro mediano h / cobertura P10-P90")
        nomes = [k for k in bt if isinstance(bt[k], dict)]
        chaves = sorted({c for n in nomes for c in bt[n]})
        for c in chaves:
            partes = []
            for n in nomes:
                r = bt[n].get(c)
                if r and r["n_teste"]:
                    partes.append(f"{n} {r['erro_abs_mediano_h']}/{r['cobertura_p10_p90']}")
            n_teste = next((bt[n][c]["n_teste"] for n in nomes if c in bt[n]), 0)
            out.append(f"  {c} (n={n_teste}): " + "; ".join(partes))
    for r in res.get("retratos_retrospectivos", []):
        disp = r["disponibilidade"]["por_volta"]
        txt = "; ".join(f"{k} esperadas {v['barcacas_esperadas']} x vistas {v['observadas_depois']}"
                        for k, v in disp.items() if v.get("barcacas_esperadas") is not None)
        out.append(f"Disponibilidade {r['instante'][:10]} (volta vazia em 14 dias): {txt}")
    sem = res.get("movimentacao_semanal_recente") or []
    if sem:
        out.append(f"Semana a semana (INFORMADO, barcaças por atracação; fonte até {res.get('ultima_data_na_fonte')}; "
                   "* = semana parcial; semana sem registro não aparece):")
        por = defaultdict(list)
        for r in sem:
            lado = "saíram carregadas" if r["operacao"] == "EMBARQUE" else "chegaram carregadas"
            por[f"{r['rota']} {lado}"].append(f"{r['semana_inicio'][5:]} {r['barcacas']}{'*' if r['semana_parcial'] else ''}")
        out += [f"  {k}: " + ", ".join(v[-4:]) for k, v in sorted(por.items())]
    out.append(f"Semanas com pressão sinalizada: {len(res.get('pressao_semanas_sinalizadas', []))} de "
               f"{res.get('pressao_semanas_total')}")
    return out


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    res = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    man = json.loads(Path(args[1]).read_text(encoding="utf-8")) if len(args) > 1 else None
    print("\n".join(linhas(res, man)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
