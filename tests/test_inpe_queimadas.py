import io
import unittest
import zipfile
from datetime import date, datetime, timezone

from nivon.carga import edicao_boletim as eb
from nivon.fontes import inpe_queimadas as q
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


def _zip(csv_txt: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("focos.csv", csv_txt)
    return b.getvalue()


class Adaptador(unittest.TestCase):
    def test_dia_conta_so_satelite_de_referencia_e_preenche_ufs(self):
        csv_txt = ("id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais\n"
                   "1,0,0,2026-12-08 17:00:00,AQUA_M-T,SORRISO,MATO GROSSO,Brasil\n"
                   "2,0,0,2026-12-08 17:00:00,AQUA_M-T,X,MATO GROSSO,Brasil\n"
                   "3,0,0,2026-12-08 17:00:00,NOAA-20,X,MATO GROSSO,Brasil\n"
                   "4,0,0,2026-12-08 17:00:00,AQUA_M-T,X,PARÁ,Brasil\n")
        r = {x["campos"]["entidade"]: x["valor"] for x in q.ler_dia(csv_txt.encode(), date(2026, 12, 8), AGORA)}
        self.assertEqual(len(r), 27)
        self.assertEqual((r["MT"], r["PA"], r["SP"]), ("2", "1", "0"))

    def test_dia_vazio_falha(self):
        with self.assertRaises(ErroFonte):
            q.ler_dia(b"data_hora_gmt,satelite,estado\n", date(2026, 12, 8), AGORA)

    def test_ano_por_dia_com_zeros_no_periodo(self):
        raw = _zip("id_bdq,data_pas,estado\n1,2025-01-02 16:00:00,MATO GROSSO\n2,2025-01-02 16:10:00,GOIÁS\n"
                   "3,2025-03-01 16:00:00,MATO GROSSO\n")
        r = q.ler_ano(raw, 2025, date(2025, 1, 1), date(2025, 1, 3), AGORA)
        self.assertEqual(len(r), 27 * 3)
        mt = {x["referencia"]: x["valor"] for x in r if x["campos"]["entidade"] == "MT"}
        self.assertEqual(mt, {"2025-01-01": "0", "2025-01-02": "1", "2025-01-03": "0"})

    def test_pedidos_historico_zip_por_ano_e_dias_do_ano_corrente(self):
        p = q.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2024-01-01", "NIVON_HISTORICO_ATE": "2026-01-03"})
        self.assertEqual([x.contexto["tipo"] for x in p], ["ano", "ano", "dia", "dia", "dia"])
        self.assertEqual(len(q.pedidos(AGORA)), q.DIAS_RECENTES)


def _linha(uf, ano, s7, sano, n7=7, nano=343):
    return {"uf": uf, "ano": ano, "fim": date(2026, 12, 8), "s7": s7, "n7": n7, "sano": sano, "nano": nano}


class Relatorio(unittest.TestCase):
    def test_media_so_de_anos_completos_e_secao(self):
        linhas = [_linha("MT", 2026, 30, 9000), _linha("MT", 2025, 10, 6000), _linha("MT", 2024, 20, 12000),
                  _linha("MT", 2023, 99, 99, n7=5, nano=200)]
        dados = eb.queimadas(linhas, 2026)
        self.assertEqual((dados["MT"]["media7"], dados["MT"]["anos7"], dados["MT"]["media_ano"]), (15, 2, 9000))
        html = eb._secao_queimadas([{"item": "inpe.focos_ref", "queimadas": dados}], eb.html.escape)
        self.assertIn("Mato Grosso", html)
        self.assertIn("200%", html)  # 30 contra média 15
        self.assertIn("02/12–08/12", html)
        self.assertNotIn("MATOPIBA", html)  # grupo sem todas as UFs fica de fora

    def test_falha_na_consulta_nao_derruba(self):
        itens = [{"item": "inpe.focos_ref"}]

        def falha():
            raise RuntimeError("x")
        eb.anexar_queimadas(itens, falha, 2026)
        self.assertNotIn("queimadas", itens[0])
        self.assertEqual(eb._secao_queimadas(itens, eb.html.escape), "")


class Diaria(unittest.TestCase):
    def test_interpola_semanas_e_respeita_buraco(self):
        from decimal import Decimal
        from nivon.carga import grafico_rios as g
        d0 = date(2026, 1, 3)
        r = g.diaria({d0: Decimal("7"), date(2026, 1, 10): Decimal("7.7"), date(2026, 3, 1): Decimal("8")}, max_gap=21)
        self.assertAlmostEqual(r[date(2026, 1, 5)], 7.2)
        self.assertNotIn(date(2026, 2, 1), r)  # 50 dias sem leitura: fica buraco


if __name__ == "__main__":
    unittest.main()
