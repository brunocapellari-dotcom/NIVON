"""ABIOVE: balanço mensal do complexo soja pelo painel público (Power BI). Respostas DSR artificiais."""
import json
import unittest
from datetime import UTC, datetime

from nivon.fontes import abiove
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def resposta(linhas, nomes=None):
    nomes = nomes or abiove.NOMES
    rows = [{"S": [{"N": f"G{i}"} for i in range(len(nomes))], "C": linhas[0]}] if linhas else []
    rows += [{"C": linha} for linha in linhas[1:]]
    # linhas com None viram bit de nulo (Ø), como o servidor faz
    for r in rows:
        c = r["C"]
        nul = sum(1 << i for i, v in enumerate(c) if v is None)
        if nul:
            r["Ø"] = nul
            r["C"] = [v for v in c if v is not None]
    data = {"descriptor": {"Select": [{"Name": n} for n in nomes]},
            "dsr": {"DS": [{"IC": True, "PH": [{"DM0": rows}]}]}}
    return json.dumps({"results": [{"result": {"data": data}}]}).encode()


class Abiove(unittest.TestCase):
    def pedido(self, env=None):
        (p,) = abiove.pedidos(AGORA, env)
        return p

    def test_pedido_consulta_publica_com_chave_da_pagina(self):
        p = self.pedido()
        self.assertTrue(p.url.startswith(f"https://{abiove.HOST}/public/reports/querydata"))
        self.assertEqual(p.cabecalhos["X-PowerBI-ResourceKey"], abiove.CHAVE_PUBLICA)
        corpo = json.loads(p.corpo)
        self.assertEqual(corpo["modelId"], abiove.MODELO)
        self.assertIn('"2025L"', json.dumps(corpo))  # diário: ano anterior e corrente
        self.assertEqual(self.pedido({"NIVON_HISTORICO_DESDE": "2007-01-01"}).contexto["ano_inicial"], 2010)  # piso 2010

    def test_ajustado_e_reportado_separados_em_toneladas(self):
        raw = resposta([["2025-03", "1. Soja", "1.3. - Processamento", "5000.5", None],
                        ["2026-09", "1. Soja", "1.3. - Processamento", None, 4500.25],
                        ["2026-09", "3. Óleo", "3.2. - Produção", None, "900"]])
        r = {x["identidade"]: x for x in abiove.normalizar(self.pedido(), raw, AGORA)}
        aj = r["abiove.balanco_mensal|soja|processamento|ajustado|2025-03-01"]
        self.assertEqual((aj["valor"], aj["unidade"], aj["natureza"]), ("5000500.0", "t", "ESTIMADO"))
        rep = r["abiove.balanco_mensal|soja|processamento|reportado|2026-09-01"]
        self.assertEqual((rep["valor"], rep["natureza"]), ("4500250.00", "INFORMADO"))
        self.assertIn("abiove.balanco_mensal|oleo|producao|reportado|2026-09-01", r)
        self.assertEqual(len(r), 3)  # medida ausente não vira zero

    def test_rotulo_novo_ou_trocado_falha(self):
        casos = [["2026-09", "4. Casca", "4.1. - Produção", None, 1],
                 ["2026-09", "2. Farelo", "1.3. - Processamento", None, 1],
                 ["2026-13", "1. Soja", "1.3. - Processamento", None, 1],
                 ["2020-01", "1. Soja", "1.3. - Processamento", 1, None],
                 ["2026-09", "1. Soja", "1.3. - Processamento", None, 9e9]]
        for c in casos:
            with self.subTest(c=c), self.assertRaises(ErroFonte):
                abiove.normalizar(self.pedido(), resposta([c]), AGORA)

    def test_colunas_mudadas_ou_vazio_falham(self):
        with self.assertRaises(ErroFonte):
            abiove.normalizar(self.pedido(), resposta([["2026-09", "1. Soja", "x", 1, 1]], ["a", "b", "c", "d", "e"]),
                              AGORA)
        with self.assertRaises(ErroFonte):
            abiove.normalizar(self.pedido(), resposta([]), AGORA)


if __name__ == "__main__":
    unittest.main()
