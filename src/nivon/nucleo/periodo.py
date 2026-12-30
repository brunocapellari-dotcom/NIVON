"""Limite de data de referência adotado pelo NIVON."""
import re
from datetime import date

INICIO_HISTORICO = date(2010, 1, 1)
MES_INICIO_HISTORICO = INICIO_HISTORICO.isoformat()[:7]


def anterior_ao_inicio(referencia: str | None) -> bool:
    """Compara referências ISO em granularidade diária ou mensal."""
    return (isinstance(referencia, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", referencia)
            is not None and referencia[:7] < MES_INICIO_HISTORICO)


def observacao_anterior_ao_inicio(registro: dict) -> bool:
    """Confere o campo canônico e a referência informada no payload."""
    campos = registro.get("campos")
    return anterior_ao_inicio(registro.get("referencia")) or (
        isinstance(campos, dict) and anterior_ao_inicio(campos.get("data_referencia"))
    )
