import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from nivon.nucleo import referencias as r


class Cotas(unittest.TestCase):
    def test_quatro_estacoes_sem_valor_inventado(self):
        d = r.cotas_ana()
        self.assertEqual(set(d["estacoes"]), {"16030000", "15400000", "17730000", "17900000"})

    def test_valor_sem_fonte_recusado(self):
        d = r.cotas_ana()
        d["estacoes"]["16030000"]["cotas"]["estiagem"]["cota_cm"] = 300
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.yaml"
            p.write_text(json.dumps(d))
            with self.assertRaises(r.ErroReferencia):
                r.cotas_ana(p)


class Fretes(unittest.TestCase):
    def test_seis_rotas(self):
        self.assertEqual(set(r.fretes()["rotas"]), {"sorriso_rondonopolis", "sorriso_santos", "sorriso_paranagua",
                                                    "sorriso_uberaba", "sinop_miritituba", "sapezal_porto_velho"})

    def test_tres_veiculos_antt(self):
        v = r.fretes()["veiculos_antt"]
        self.assertEqual({k: x["eixos"] for k, x in v.items()},
                         {"carreta_6_eixos": 6, "bitrem_7_eixos": 7, "rodotrem_9_eixos": 9})

    def test_rodotrem_carga_liquida_informada(self):
        v = r.fretes()["veiculos_antt"]["rodotrem_9_eixos"]
        self.assertEqual((v["pbtc_t"], v["capacidade_liquida_t"]), (74, {"cacamba": 47, "graneleiro": 49}))
        self.assertEqual(v["fonte_capacidade"]["fonte"], "informado_bruno")
        self.assertEqual(v["fonte_capacidade"]["classe"], "INFORMADO")

    def test_coeficientes_portaria_suroc_22_2026(self):
        ref = r.fretes()
        self.assertIn("SUROC/ANTT nº 22", ref["piso_antt"]["resolucao"])
        self.assertEqual({k: (x["ccd_rs_km"], x["cc_rs"]) for k, x in ref["veiculos_antt"].items()},
                         {"carreta_6_eixos": (7.5641, 680.01), "bitrem_7_eixos": (8.2316, 820.34),
                          "rodotrem_9_eixos": (9.4318, 908.91)})

    def test_piso_real_e_pedagio_pendente(self):
        # (9,4318 × 2006 + 908,91) / 49 = 404,68 ; / 47 = 421,90
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro"), Decimal("404.68"))
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "cacamba"), Decimal("421.90"))
        c = r.custos_rota("sorriso_santos")["rodotrem_9_eixos"]["graneleiro"]
        self.assertEqual(c["classe_piso"], "ESTIMADO")  # distância OSRM é estimada
        self.assertIsNone(c["pedagio_rs_t"])

    def test_calculo_com_insumos(self):
        ref = r.fretes()
        ref["rotas"]["sorriso_santos"].update(distancia_km=2000, pedagio_rs_eixo=100)
        ref["veiculos_antt"]["rodotrem_9_eixos"].update(ccd_rs_km=7.5, cc_rs=500)
        # (7,5 × 2000 + 500) / 49 t = 316,33 ; / 47 t = 329,79 ; pedágio 100 × 9 / 49 = 18,37
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro", ref), Decimal("316.33"))
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "cacamba", ref), Decimal("329.79"))
        self.assertEqual(r.pedagio_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro", ref), Decimal("18.37"))
        ref["rotas"]["sorriso_santos"]["distancia_km"] = None
        self.assertIsNone(r.piso_antt_rs_t("sorriso_santos", "bitrem_7_eixos", "graneleiro", ref))
        with self.assertRaises(r.ErroReferencia):
            r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "sider", ref)

    def test_coeficiente_sem_resolucao_recusado(self):
        import json, tempfile
        d = r.fretes()
        for mudar in (lambda d: d["piso_antt"].update(url=None),
                      lambda d: d["veiculos_antt"]["bitrem_7_eixos"]["fonte_capacidade"].update(classe=None),
                      lambda d: d["rotas"]["sorriso_santos"].update(fonte_distancia=None),
                      lambda d: d["rotas"]["sorriso_santos"].update(pedagio_rs_eixo=50),
                      lambda d: d["veiculos_antt"]["rodotrem_9_eixos"]["capacidade_liquida_t"].update(graneleiro=74)):
            d = r.fretes()
            mudar(d)
            with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
                json.dump(d, f)
            with self.subTest(), self.assertRaises(r.ErroReferencia):
                r.fretes(f.name)

    def test_entrada_csv_vazio_vira_none(self):
        csv = b"rota_id,data_referencia,frete_mercado_rs_t,informante\n" \
              b"sorriso_santos,2026-12-08,\"345,50\",Bruno\nsinop_miritituba,2026-12-08,,Bruno\n"
        obs = r.ler_entrada_fretes(csv)
        self.assertEqual(obs[0]["valor"], Decimal("345.50"))
        self.assertIsNone(obs[1]["valor"])
        self.assertEqual(obs[0]["classe"], "INFORMADO")
        self.assertEqual(obs[0]["data_referencia"], date(2026, 12, 8))

    def test_entrada_invalida(self):
        cab = b"rota_id,data_referencia,frete_mercado_rs_t,informante\n"
        for corpo in (b"x,2026-12-08,10,B\n", b"sorriso_santos,08/12/2026,10,B\n",
                      b"sorriso_santos,2026-12-08,0,B\n", b"sorriso_santos,2026-12-08,10,B\nsorriso_santos,2026-12-08,11,B\n"):
            with self.assertRaises(r.ErroReferencia):
                r.ler_entrada_fretes(cab + corpo)


if __name__ == "__main__":
    unittest.main()
