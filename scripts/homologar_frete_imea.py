"""Compara o XLSX privado à visão de uso interno, no intervalo da planilha."""
import argparse
import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from nivon.carga import fretes_informados as fretes
from nivon.carga.edicao_boletim import LIMITE_BYTES
from nivon.fontes.base import ErroFonte


def consultar(inicio, fim):
    from google.cloud import bigquery as bq

    cliente = bq.Client(project="nivon-data", location="southamerica-east1")
    cfg = bq.QueryJobConfig(query_parameters=[bq.ScalarQueryParameter("inicio", "DATE", inicio),
                                             bq.ScalarQueryParameter("fim", "DATE", fim)],
                            maximum_bytes_billed=LIMITE_BYTES)
    sql = ("SELECT * FROM `nivon-data.nivon_core.frete_imea` "
           "WHERE data BETWEEN @inicio AND @fim ORDER BY data, origem, destino")
    return cliente.query(sql, job_config=cfg).result()


def comparar(planilha, linhas):
    esperados = {(r["campos"]["entidade"], r["referencia"]): r for r in planilha}
    vistos, erros = set(), []
    total = 0
    for total, linha in enumerate(linhas, 1):
        chave = (f"{linha['origem']}|{linha['destino']}", linha["data"].isoformat())
        nome = " ".join(chave)
        if chave in vistos:
            erros.append(f"{nome} duplicado no core")
        vistos.add(chave)
        registro = esperados.get(chave)
        if registro is None:
            erros.append(f"{nome} ausente na planilha")
            continue
        campos = registro["campos"]
        spread = campos["spread_rs_t"]
        esperado = {k: campos[k] for k in ("semana_iso", "ano_iso", "mes", "ano", "regra", "tipo_registro")}
        esperado.update(valor=Decimal(registro["valor"]), unidade=registro["unidade"],
                        natureza=registro["natureza"], spread=Decimal(spread) if spread else None)
        if linha["fonte"] == "fretes_informados":
            esperado["valor_original"] = None
            esperado["valor_arredondado"] = esperado["valor"] - (esperado["spread"] or 0)
        else:
            esperado["valor_arredondado"] = fretes.frete_arredondado(linha["valor_original"])
            if linha["origem"] == "sapezal":  # a planilha não diz a origem usada; o core usa Campo Novo do Parecis
                esperado.update(natureza="ESTIMADO", tipo_registro="referencia_outra_origem")
        diferentes = [k for k, v in esperado.items() if linha[k] != v]
        if linha["valor_arredondado"] is None or linha["valor_arredondado"] + (linha["spread"] or 0) != linha["valor"]:
            diferentes.append("cálculo")
        if diferentes:
            erros.append(f"{nome} diverge em {', '.join(diferentes)}")
    for rota, dia in sorted(esperados.keys() - vistos):
        erros.append(f"{rota} {dia} ausente no core")
    return total, erros


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("planilha", type=Path)
    args = parser.parse_args()
    try:
        with args.planilha.open("rb") as arquivo:
            raw = arquivo.read(fretes.MAX_XLSX + 1)
        registros = fretes.registros_xlsx(raw, sha256=hashlib.sha256(raw).hexdigest(),
                                          arquivo=args.planilha.name, agora=datetime.now(timezone.utc))
    except (ErroFonte, OSError) as exc:
        print("Planilha inválida ou inacessível", str(exc) if isinstance(exc, ErroFonte) else type(exc).__name__)
        return 2
    datas = [r["referencia"] for r in registros]
    total, erros = comparar(registros, consultar(min(datas), max(datas)))
    print(f"Planilha {len(registros)} | core {total} | divergências {len(erros)}")
    for erro in erros:
        print(erro)
    return int(bool(erros))


if __name__ == "__main__":
    raise SystemExit(main())
