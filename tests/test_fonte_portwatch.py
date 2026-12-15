"""IMF PortWatch: navios graneleiros por porto e dia. Respostas ArcGIS artificiais."""
import json
import unittest
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from nivon.fontes import portwatch as pw
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def linha(pid="port2099", nome="Itacoatiara", dia="2026-11-26", escalas=2, exp=61234.6):
    return {"attributes": {"date": dia, "portid": pid, "portname": nome,
                           "portcalls_dry_bulk": escalas, "export_dry_bulk": exp}}


def resp(*feats, **extra):
    return json.dumps({"features": list(feats), **extra}).encode()


class PortWatch(unittest.TestCase):
    def test_pedido_diario_cobre_todos_os_portos_na_janela(self):
        (p,) = pw.pedidos(AGORA)
        q = parse_qs(urlsplit(p.url).query)
        self.assertEqual(urlsplit(p.url).hostname, pw.HOST)
        self.assertIn("DATE '2026-10-24'", q["where"][0])
        self.assertEqual(sorted(p.contexto["ids"]), sorted(pw.PORTOS))
        self.assertLessEqual(len(pw.PORTOS) * (pw.JANELA_DIAS + 1), pw.MAX_REGISTROS)

    def test_historico_um_pedido_por_porto_e_ano(self):
        ps = pw.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2019-01-01"})
        self.assertEqual(len(ps), len(pw.PORTOS) * 8)
        self.assertTrue(all(len(p.contexto["ids"]) == 1 for p in ps))

    def test_normaliza_estimado_com_nota_de_realizado(self):
        (p,) = pw.pedidos(AGORA)
        regs = {r["identidade"]: r for r in pw.normalizar(p, resp(linha()), AGORA)}
        e = regs["portwatch.escalas_granel|itacoatiara|2026-11-26"]
        t = regs["portwatch.exportacao_granel_t|itacoatiara|2026-11-26"]
        self.assertEqual((e["valor"], e["natureza"], e["unidade"]), ("2", "ESTIMADO", "navios"))
        self.assertEqual(t["valor"], "61235")
        self.assertIn("não line-up", e["campos"]["nota"])

    def test_minerio_marcado_em_itaqui(self):
        (p,) = pw.pedidos(AGORA)
        (r, _) = pw.normalizar(p, resp(linha("port506", "Itaqui")), AGORA)
        self.assertIn("minério", r["campos"]["nota"])

    def test_fail_closed(self):
        (p,) = pw.pedidos(AGORA)
        casos = {"truncado": resp(linha(), exceededTransferLimit=True),
                 "nome_trocado": resp(linha(nome="Outro")),
                 "porto_fora": resp(linha(pid="port1", nome="X")),
                 "fora_do_periodo": resp(linha(dia="2025-01-01")),
                 "repetido": resp(linha(), linha()),
                 "negativo": resp(linha(escalas=-1)),
                 "escalas_fracionadas": resp(linha(escalas=1.5)),
                 "vazio": resp(),
                 "erro": json.dumps({"error": {"code": 400}}).encode(),
                 "html": b"<html>"}
        for nome, raw in casos.items():
            with self.subTest(nome), self.assertRaises(ErroFonte):
                pw.normalizar(p, raw, AGORA)


if __name__ == "__main__":
    unittest.main()
