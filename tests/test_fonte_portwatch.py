"""IMF PortWatch: navios graneleiros por porto e dia. Respostas ArcGIS artificiais."""
import json
import unittest
from datetime import UTC, datetime
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from nivon.carga import coletor, executar_fonte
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

    def test_cota_por_minuto_no_corpo_espera_e_tenta_de_novo(self):
        # O ArcGIS devolve HTTP 200 com o 429 dentro do JSON: baixar() não vê e a fonte falhava em 3 s.
        cota = json.dumps({"error": {"code": 429, "message": "Too many requests.",
                                     "details": ["Retry after 60 sec."]}}).encode()
        (p,) = pw.pedidos(AGORA)
        with self.assertRaises(ErroFonte) as c:
            pw.normalizar(p, cota, AGORA)
        self.assertEqual(c.exception.codigo, "TEMPORARIO")
        with self.assertRaises(ErroFonte) as c:
            pw.normalizar(p, json.dumps({"error": {"code": 400}}).encode(), AGORA)
        self.assertIsNone(c.exception.codigo)

        for respostas, falhou in (([cota, cota, resp(linha())], False), ([cota] * 20, True)):
            esperas = []
            with self.subTest(falhou=falhou), \
                    patch.object(executar_fonte, "baixar", side_effect=[(r, "application/json") for r in respostas]):
                out = executar_fonte.coletar(pw, agora=AGORA, env={}, espera=esperas.append)
            esperas = [e for e in esperas if e != pw.PAUSA_S]  # fora a pausa comum entre pedidos
            self.assertTrue(all(e >= 60 for e in esperas))
            if falhou:
                self.assertEqual(len(esperas), pw.RETENTATIVAS)
                self.assertIn("429", out["falhas"]["recente"])
                self.assertEqual(out["registros"], [])
            else:
                self.assertEqual((len(esperas), out["falhas"], len(out["registros"])), (2, {}, 2))

    def test_json_que_nao_e_objeto_aparece_na_mensagem(self):
        (p,) = pw.pedidos(AGORA)
        with self.assertRaisesRegex(ErroFonte, "manutencao"):
            pw.normalizar(p, b'["manutencao"]', AGORA)

    def test_retentativas_cabem_no_teto_da_etapa(self):
        # pior caso de um pedido em baixar(): 4 x 40 s + 3 esperas de 60 s; mais 60 s para a carga
        self.assertLessEqual(pw.PRAZO_S + pw.PAUSA_S + 340 + 60, coletor.TIMEOUT_ETAPA_S)
        self.assertLessEqual(pw.ORCAMENTO_RETENTATIVA_S, pw.PRAZO_S)

    def test_historico_com_cota_preserva_o_que_veio(self):
        env = {"NIVON_HISTORICO_DESDE": "2026-01-01"}
        cota = json.dumps({"error": {"code": 429}}).encode()

        def baixar(p, *_, **__):
            ok = p.contexto["ids"] == ["port2099"]
            return (resp(linha()) if ok else cota), "application/json"
        with patch.object(executar_fonte, "baixar", side_effect=baixar):
            out = executar_fonte.coletar(pw, agora=AGORA, env=env, espera=lambda s: None)
        self.assertEqual(len(out["registros"]), 2)
        self.assertEqual(len(out["falhas"]), len(pw.PORTOS) - 1)


if __name__ == "__main__":
    unittest.main()
