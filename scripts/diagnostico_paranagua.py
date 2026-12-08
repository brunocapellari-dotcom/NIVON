"""Diagnóstico do leitor de Paranaguá (só leitura, nada vai para a nuvem):
    python scripts/diagnostico_paranagua.py [ano_inicial] [ano_final]

Baixa os PDFs públicos de estatística da APPA ano a ano, passa cada um pelo mesmo leitor do coletor
(nivon.fontes.porto_paranagua) e mostra, por ano, os meses aceitos e o motivo de cada recusa. Para cada
motivo diferente imprime uma amostra das linhas do quadro RESUMO POR MERCADORIA, para ajustar o leitor
sem afrouxar as conferências. Conteúdo do PDF é dado externo não confiável: só é exibido, nunca executado.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from nivon.fontes import porto_paranagua as pp  # noqa: E402
from nivon.fontes.base import ErroFonte, baixar  # noqa: E402


def main(argv: list[str]) -> int:
    agora = datetime.now(timezone.utc)
    ini = int(argv[0]) if argv else pp.HISTORICO_MIN.year
    fim = int(argv[1]) if len(argv) > 1 else agora.year
    env = {"NIVON_HISTORICO_DESDE": f"{ini}-01-01", "NIVON_HISTORICO_ATE": f"{min(fim, agora.year)}-12-01"}
    if date(fim, 12, 1) > agora.date():
        env["NIVON_HISTORICO_ATE"] = f"{agora:%Y-%m}-01"
    fila = list(pp.pedidos(agora, env))
    por_ano: dict[int, dict] = {}
    amostras: dict[str, tuple[str, list[str]]] = {}
    while fila:
        p = fila.pop(0)
        tipo = p.contexto.get("tipo")
        try:
            raw, _ = baixar(p, pp.HOSTS)
        except Exception as exc:  # noqa: BLE001 - diagnóstico: registra e segue
            print(f"[download falhou] {p.chave}: {type(exc).__name__}: {str(exc)[:160]}")
            continue
        if tipo != "pdf":
            try:
                fila.extend(pp.seguintes(p, raw, agora))
            except ErroFonte as exc:
                print(f"[índice] {p.chave}: {exc}")
            continue
        ref = p.contexto.get("referencia") or "?"
        arq = p.contexto.get("arquivo", "")
        ano = int(ref[:4]) if ref[:4].isdigit() else 0
        d = por_ano.setdefault(ano, {"ok": [], "falha": []})
        try:
            with contextlib.redirect_stderr(io.StringIO()):  # o leitor já despeja JSON de diagnóstico
                regs = pp.normalizar(p, raw, agora)
            d["ok"].append(f"{ref[5:7]}({len(regs)})")
        except (ErroFonte, ValueError, KeyError, IndexError, TypeError) as exc:
            motivo = str(exc)
            d["falha"].append((ref[:7], arq, motivo))
            tipo_motivo = _tipo(motivo)
            if tipo_motivo not in amostras:
                try:
                    with contextlib.redirect_stderr(io.StringIO()):
                        cab, linhas = pp.texto_pdf(raw)
                except Exception as e2:  # noqa: BLE001
                    cab, linhas = f"(sem texto: {e2})", []
                amostras[tipo_motivo] = (f"{ref[:7]} {arq}", (cab.splitlines()[:6] + ["--- quadro ---"] + linhas[:40]))
    print()
    for ano in sorted(por_ano):
        d = por_ano[ano]
        print(f"== {ano}: aceitos {len(d['ok'])} [{' '.join(d['ok'])}]  recusados {len(d['falha'])}")
        for ref, arq, motivo in d["falha"]:
            print(f"   x {ref} {arq[:50]}: {motivo[:150]}")
    print("\n#### AMOSTRAS (uma por tipo de recusa) ####")
    for tipo_motivo, (qual, linhas) in amostras.items():
        print(f"\n--- {tipo_motivo} | {qual}")
        for ln in linhas:
            print("   " + ln[:150])
    return 0


def _tipo(motivo: str) -> str:
    import re
    return re.sub(r"\d{4}-\d{2}(-\d{2})?|\d[\d.,]*", "N", motivo)[:90]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
