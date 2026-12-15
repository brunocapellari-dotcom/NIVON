from collections import Counter
import base64
import gzip
import hashlib
import io
import unittest
import zipfile
from datetime import date, datetime, timezone
from urllib.error import HTTPError

from nivon.carga import edicao_boletim as eb
from nivon.carga.executar_fonte import coletar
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

    def test_pedidos_historico_zip_por_ano_e_mensal_do_ano_corrente(self):
        p = q.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2024-01-01", "NIVON_HISTORICO_ATE": "2026-01-03"})
        self.assertEqual([x.contexto["tipo"] for x in p], ["ano", "ano", "mes"])
        self.assertEqual(len(q.pedidos(AGORA)), q.DIAS_RECENTES)


CABECALHO = b"data_hora_gmt,satelite,estado\n"


def _csv(*linhas):
    return CABECALHO + b"".join(f"{dia} 17:00:00,{sat},MATO GROSSO\n".encode() for dia, sat in linhas)


class _Abridor:
    def __init__(self, arquivos):
        self.arquivos = arquivos
        self.pedidos = []

    def open(self, pedido, timeout):
        nome = pedido.full_url.rsplit("/", 1)[-1]
        self.pedidos.append(nome)
        raw = self.arquivos.get(nome)
        if raw is None:
            raise HTTPError(pedido.full_url, 404, "Não encontrado", {}, None)
        resposta = io.BytesIO(raw)
        resposta.headers = {"Content-Type": "text/csv"}
        return resposta


class Mensal(unittest.TestCase):
    @staticmethod
    def coletar(arquivos, desde, ate, agora=AGORA):
        abridor = _Abridor(arquivos)
        resultado = coletar(q, agora=agora, env={"NIVON_HISTORICO_DESDE": desde, "NIVON_HISTORICO_ATE": ate},
                           abridor=abridor, espera=lambda _: None)
        return resultado, abridor.pedidos

    def test_historico_particiona_por_mes_e_limita_o_intervalo(self):
        mensal = _csv(("2026-11-28", q.SATELITE_REF), ("2026-11-29", "GOES-19"),
                      ("2026-11-30", q.SATELITE_REF))
        diario = _csv(("2026-12-01", q.SATELITE_REF))
        r, pedidos = self.coletar({"focos_mensal_br_202611.csv": mensal, "focos_diario_br_20261201.csv": diario},
                                  "2026-11-29", "2026-12-01")
        self.assertEqual(pedidos, ["focos_mensal_br_202611.csv", "focos_diario_br_20261201.csv"])
        self.assertEqual(r["falhas"], {})
        self.assertEqual(len({x["identidade"] for x in r["registros"]}), len(r["registros"]))
        mt = {x["referencia"]: x["valor"] for x in r["registros"] if x["campos"]["entidade"] == "MT"}
        self.assertEqual(mt, {"2026-11-29": "0", "2026-11-30": "1", "2026-12-01": "1"})
        resposta = r["respostas"][0]
        self.assertEqual(resposta["sha256_original"], hashlib.sha256(mensal).hexdigest())
        guardado = gzip.decompress(base64.b64decode(resposta["base64"]))
        self.assertIn(b"2026-11-30", guardado)
        self.assertNotIn(b"2026-11-28", guardado)
        self.assertNotIn(b"GOES-19", guardado)

    def test_mes_fechado_sem_publicacao_faz_fallback_para_diarios(self):
        r, pedidos = self.coletar({"focos_diario_br_20261130.csv": _csv(("2026-11-30", q.SATELITE_REF))},
                                  "2026-11-30", "2026-11-30")
        self.assertEqual(pedidos, ["focos_mensal_br_202611.csv", "focos_diario_br_20261130.csv"])
        self.assertEqual(r["falhas"], {})
        self.assertEqual(len(r["registros"]), 27)

    def test_diario_404_usa_mensal_existente_sem_marcar_falha(self):
        raw = _csv(("2026-12-06", q.SATELITE_REF), ("2026-12-07", q.SATELITE_REF))
        r, pedidos = self.coletar({"focos_mensal_br_202612.csv": raw}, "2026-12-07", "2026-12-07")
        self.assertEqual(pedidos, ["focos_diario_br_20261207.csv", "focos_mensal_br_202612.csv"])
        self.assertEqual(r["falhas"], {})
        diario = q.ler_dia(raw, date(2026, 12, 7), AGORA)
        self.assertEqual(r["registros"], diario)

    def test_mensal_parcial_sem_o_dia_nao_inventa_zeros(self):
        raw = _csv(("2026-12-06", q.SATELITE_REF))
        r, _ = self.coletar({"focos_mensal_br_202612.csv": raw}, "2026-12-07", "2026-12-07")
        self.assertEqual(r["registros"], [])
        self.assertIn("sem dados publicados", r["falhas"]["mes_para_20261207"])

    def test_mensal_fechado_sem_os_ultimos_dias_deixa_lacuna_e_nao_zero(self):
        mensal = _csv(("2026-11-27", q.SATELITE_REF), ("2026-11-28", "GOES-19"))   # publicado só até 28/11
        r, _ = self.coletar({"focos_mensal_br_202611.csv": mensal}, "2026-11-27", "2026-11-30")
        refs = sorted({x["referencia"] for x in r["registros"]})
        self.assertEqual(refs, ["2026-11-27", "2026-11-28"])   # 29 e 30/11 sem registro, nunca 0 inventado

    def test_nada_antes_de_2010_mesmo_com_linhas_de_2009_no_arquivo(self):
        regs = q._registros(Counter({(date(2009, 12, 31), "MT"): 3, (date(2010, 1, 1), "MT"): 1}),
                            [date(2009, 12, 31), date(2010, 1, 1)])
        self.assertEqual({x["referencia"] for x in regs}, {"2010-01-01"})

    def test_mensal_e_diario_ausentes_registram_falha(self):
        r, _ = self.coletar({}, "2026-11-30", "2026-11-30")
        self.assertEqual(r["registros"], [])
        self.assertIn("HTTP 404", r["falhas"]["dia_20261130"])

    def test_janela_recente_consulta_mensal_e_diarios_sem_sobreposicao(self):
        agora = datetime(2026, 12, 3, tzinfo=timezone.utc)
        pedidos = q.pedidos(agora)
        self.assertEqual([p.chave for p in pedidos], ["mes_202611", "dia_20261202", "dia_20261201"])
        self.assertEqual((pedidos[0].contexto["desde"], pedidos[0].contexto["ate"]), ("2026-11-29", "2026-11-30"))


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
