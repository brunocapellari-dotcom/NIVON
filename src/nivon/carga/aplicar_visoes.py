"""Publica apenas as visões autorizadas na imagem do coletor."""
import os
from pathlib import Path
import re

PASTA = Path(__file__).resolve().parents[3] / "sql" / "bigquery"
VISOES = {"050_frete_imea.sql": "nivon_core.frete_imea"}


def aplicar_visoes(cliente, projeto: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", projeto):
        raise ValueError("Projeto inválido")
    for arquivo, destino in VISOES.items():
        sql = (PASTA / arquivo).read_text(encoding="utf-8").replace("${PROJECT_ID}", projeto)
        nome = f"{projeto}.{destino}"
        # Aceita comentários de linha iniciais e só um terminador, no fim.
        if not re.fullmatch(
            rf"\s*(?:--[^\n;]*\n\s*)*CREATE OR REPLACE VIEW `{re.escape(nome)}` "
            r"AS\s+(?:WITH|SELECT)\s+[^;]+;?\s*", sql
        ):
            raise ValueError(f"SQL não autorizado em {arquivo}")
        cliente.query(sql).result()
        if cliente.get_table(nome).table_type != "VIEW":
            raise RuntimeError(f"Visão não confirmada: {nome}")


def main() -> None:
    from google.cloud import bigquery

    projeto = os.environ["NIVON_BQ_PROJECT"]
    aplicar_visoes(bigquery.Client(project=projeto), projeto)


if __name__ == "__main__":
    main()
