import unittest

from nivon.maritime import sonda_ais as s


def pos(mmsi, lat, lon, sog=0.2, st=1):
    return {"MessageType": "PositionReport", "MetaData": {"MMSI": mmsi, "latitude": lat, "longitude": lon},
            "Message": {"PositionReport": {"Sog": sog, "NavigationalStatus": st}}}


class SondaAis(unittest.TestCase):
    def test_portos_e_sobreposicao(self):
        self.assertEqual(s.porto_de(-25.55, -48.40), "Paranaguá")
        self.assertEqual(s.porto_de(-26.25, -48.50), "São Francisco do Sul")
        self.assertEqual(s.porto_de(-3.14, -58.44), "Itacoatiara")
        self.assertIsNone(s.porto_de(-15.6, -56.1))

    def test_contagem_parados_e_carga(self):
        c = s.Contagem()
        c.registrar(pos(1, -23.98, -46.30))                     # Santos, fundeado
        c.registrar(pos(1, -23.98, -46.30))                     # repetido: mesmo navio
        c.registrar(pos(2, -23.95, -46.32, sog=11.0, st=0))     # Santos, navegando
        c.registrar(pos(3, -2.41, -54.74, sog=0.0, st=0))       # Santarém, parado por velocidade
        c.registrar({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 1},
                     "Message": {"ShipStaticData": {"Type": 70}}})
        self.assertEqual(len(c.navios["Santos"]), 2)
        self.assertEqual(len(c.parados["Santos"]), 1)
        self.assertEqual(len(c.parados["Santarém"]), 1)
        r = c.relatorio(15)
        self.assertIn("Mensagens recebidas em 15 min: 5", r)
        self.assertIn(f"{'Santos':<22}{2:>8}{1:>9}{1:>10}", r)

    def test_assinatura_exige_chave_e_nao_vaza(self):
        with self.assertRaises(ValueError):
            s.assinatura("")
        a = s.assinatura("x" * 40)
        self.assertEqual(len(a["BoundingBoxes"]), len(s.PORTOS))
        self.assertNotIn("x" * 40, s.Contagem().relatorio(1))


if __name__ == "__main__":
    unittest.main()
