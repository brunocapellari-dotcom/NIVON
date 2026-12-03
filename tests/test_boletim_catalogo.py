"""Integridade do catálogo de dados do Boletim Diário (sem rede)."""
import json
from pathlib import Path

CATALOGO = Path(__file__).resolve().parents[1] / "config" / "boletim_catalogo.v1.json"
MODULOS = {"resumo_mercado", "hidrologia", "meteorologia", "rodovias", "portos",
           "fretes_custos", "safra", "internacional", "especial_mensal"}
STATUS = {"gap", "parcial", "pronto"}


def _itens():
    dados = json.loads(CATALOGO.read_text(encoding="utf-8"))
    assert dados["schema"] == "nivon.boletim_catalogo.v1"
    return dados["itens"]


def test_ids_unicos_e_campos_obrigatorios():
    itens = _itens()
    ids = [x["id"] for x in itens]
    assert len(ids) == len(set(ids))
    for x in itens:
        assert x["modulo"] in MODULOS, x["id"]
        assert x["status"] in STATUS, x["id"]
        assert x["fonte"] and x["direitos"] and x["item"], x["id"]
        assert x["coleta_ate_brt"] < "07:30", x["id"]


def test_pronto_exige_codigo_e_direitos_resolvidos():
    for x in _itens():
        if x["status"] == "pronto":
            assert x["codigo_existente"], x["id"]
            assert not any(t in x["direitos"] for t in ("verificar", "nao_comercial", "licenca_paga")), x["id"]


def test_codigo_existente_aponta_para_arquivo_real():
    raiz = CATALOGO.parents[1]
    for x in _itens():
        if x["codigo_existente"]:
            caminho = x["codigo_existente"].split(" ")[0].rstrip(",;")
            if "*" not in caminho:
                assert (raiz / caminho).exists(), (x["id"], caminho)
