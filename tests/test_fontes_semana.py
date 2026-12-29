"""USDA (ESR, PSD, Crop Progress/ESMIS), clima Open-Meteo e remoção de chave da URL (dados artificiais)."""
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

from nivon.carga.executar_fonte import ADAPTADORES, coletar, origem_carga
from nivon.fontes import bcb, usda
from nivon.fontes import clima_open_meteo as clima
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def por_id(regs):
    return {r["identidade"]: r for r in regs}


class Usda(unittest.TestCase):
    def test_temporada_crop_progress_preserva_fas(self):
        for mes, dia, ativo in [(3, 31, False), (4, 1, True), (12, 7, True), (12, 8, False)]:
            with self.subTest(mes=mes, dia=dia):
                ps = usda.pedidos(AGORA.replace(month=mes, day=dia))
                self.assertEqual([p.url for p in ps if "esmis." in p.url], [usda.ESMIS_LISTA] if ativo else [])
                self.assertTrue(any(p.chave.startswith("esr_soja_") for p in ps))
                self.assertTrue(any(p.chave.startswith("psd_soja_") for p in ps))

    def test_pedidos_anos_safra_e_chaves(self):
        ps = {p.chave: p for p in usda.pedidos(AGORA, {"AGROBR_USDA_API_KEY": "k" * 40})}
        self.assertIn("esr_soja_2027", ps)            # safra 2026/27 começa em setembro
        self.assertIn("esr_trigo_2027", ps)           # trigo começa em junho
        self.assertIn("psd_soja_BR_2026", ps)
        self.assertIn("psd_soja_BR_2025", ps)
        self.assertEqual(ps["esr_soja_2027"].cabecalhos, {"X-Api-Key": "k" * 40})
        self.assertNotIn("k" * 40, ps["esr_soja_2027"].url)
        self.assertIn("crop_progress_edicoes", ps)
        sem = {p.chave: p for p in usda.pedidos(AGORA, {})}
        # sem chave válida: DEMO_KEY pública, só safra corrente de EUA/BR/AR/mundo (< 30 pedidos/h)
        self.assertEqual(sem["esr_soja_2027"].cabecalhos, {"X-Api-Key": "DEMO_KEY"})
        self.assertIn("psd_soja_BR_2026", sem)
        self.assertNotIn("psd_soja_BR_2025", sem)
        self.assertNotIn("psd_soja_CH_2026", sem)
        self.assertIn("crop_progress_edicoes", sem)  # Crop Progress pelo ESMIS: não precisa de chave
        self.assertLess(sum(1 for x in sem.values() if urlsplit(x.url).hostname == "api.fas.usda.gov"), 30)

    def test_esr_soma_destinos_e_publicacao_so_na_ultima_semana(self):
        p = {p.chave: p for p in usda.pedidos(AGORA, {})}
        linhas = [{"commodityCode": 801, "countryCode": c, "weeklyExports": 10, "accumulatedExports": 0,
                   "outstandingSales": 5, "grossNewSales": 0, "currentMYNetSales": v,
                   "currentMYTotalCommitment": 100, "nextMYOutstandingSales": 0, "nextMYNetSales": 1,
                   "unitId": 1, "weekEndingDate": w}
                  for c, v, w in ((1, 300, "2026-11-26T00:00:00"), (2, -50, "2026-11-26T00:00:00"),
                                  (1, 70, "2026-11-19T00:00:00"))]
        regs = usda.normalizar(p["esr_soja_2027"], json.dumps(linhas).encode(), AGORA)
        datas = usda.normalizar(p["esr_divulgacoes"], json.dumps([
            {"commodityCode": 801, "marketYear": 2027, "releaseTimeStamp": "2026-12-03T08:33:09"}]).encode(), AGORA)
        r = por_id(usda.consolidar(regs + datas, AGORA))
        self.assertEqual(r["usda.export_sales|soja|2026-11-26"]["valor"], "250")
        self.assertEqual(r["usda.embarques_semana|soja|2026-11-26"]["valor"], "20")
        self.assertEqual(r["usda.export_sales|soja|2026-11-26"]["publicacao"], "2026-12-03")
        self.assertIsNone(r["usda.export_sales|soja|2026-11-19"]["publicacao"])
        with self.assertRaises(ErroFonte):
            usda.normalizar(p["esr_soja_2027"], json.dumps([{**linhas[0], "unitId": 9}]).encode(), AGORA)

    def test_esr_destinos_da_ultima_semana_com_nome_oficial(self):
        p = {p.chave: p for p in usda.pedidos(AGORA, {})}
        base = {"commodityCode": 801, "weeklyExports": 0, "accumulatedExports": 40, "outstandingSales": 5,
                "grossNewSales": 0, "nextMYOutstandingSales": 0, "nextMYNetSales": 0, "unitId": 1}
        linhas = [{**base, "countryCode": c, "currentMYNetSales": v, "currentMYTotalCommitment": t, "weekEndingDate": w}
                  for c, v, t, w in ((5700, 30, 900, "2026-11-26T00:00:00"), (9990, -10, 200, "2026-11-26T00:00:00"),
                                     (1220, 0, 0, "2026-11-26T00:00:00"),     # sem compra: sem linha
                                     (5700, 20, 870, "2026-11-19T00:00:00"))]  # semana anterior: sem destino
        regs = usda.normalizar(p["esr_soja_2027"], json.dumps(linhas).encode(), AGORA)
        paises = usda.normalizar(p["esr_paises"], json.dumps([
            {"countryCode": 5700, "countryName": "CHINA", "countryDescription": "PAIS A   ", "gencCode": "X"},
            {"countryCode": 9990, "countryName": "UNKNOWN", "countryDescription": "UNKNOWN", "gencCode": None}]).encode(),
            AGORA)
        datas = usda.normalizar(p["esr_divulgacoes"], json.dumps([
            {"commodityCode": 801, "marketYear": 2027, "releaseTimeStamp": "2026-12-03T08:33:09"}]).encode(), AGORA)
        r = por_id(usda.consolidar(regs + paises + datas, AGORA))
        self.assertFalse(any(k.startswith("usda.esr_pais") for k in r))  # tabela de nomes não é gravada
        pub = r["usda.vendas_destino|soja|5700|2026-11-26"]
        self.assertEqual((pub["publicacao"], pub["campos"]["data_publicacao"]), ("2026-12-03", "2026-12-03"))
        # sem a tabela de nomes: grava sem país, sem erro (nome nunca inventado)
        sem = por_id(usda.consolidar(regs, AGORA))["usda.vendas_destino|soja|5700|2026-11-26"]
        self.assertNotIn("pais", sem["campos"])
        d = r["usda.vendas_destino|soja|5700|2026-11-26"]
        self.assertEqual((d["valor"], d["campos"]["pais"], d["campos"]["vendas_semana"]), ("900", "PAIS A", "30"))
        self.assertEqual(r["usda.vendas_destino|soja|9990|2026-11-26"]["campos"]["vendas_semana"], "-10")
        self.assertEqual(sorted(k for k in r if k.startswith("usda.vendas_destino")),
                         ["usda.vendas_destino|soja|5700|2026-11-26", "usda.vendas_destino|soja|9990|2026-11-26"])

    def test_psd_projetado_safra_corrente(self):
        p = {p.chave: p for p in usda.pedidos(AGORA, {"AGROBR_USDA_API_KEY": "k"})}
        item = {"commodityCode": "2222000", "countryCode": "BR", "calendarYear": "2026", "month": "11",
                "attributeId": 28, "unitId": 8, "value": 186000.0}
        r = usda.normalizar(p["psd_soja_BR_2026"], json.dumps([item, {**item, "attributeId": 999}]).encode(), AGORA)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["identidade"], r[0]["natureza"], r[0]["unidade"]),
                         ("usda.wasde_producao|soja|brasil|2026|2026-11-01", "PROJETADO", "mil t"))
        antigo = usda.normalizar(p["psd_soja_BR_2025"], json.dumps([item]).encode(), AGORA)
        self.assertEqual(antigo[0]["natureza"], "ESTIMADO")

    def test_crop_progress_esmis_linha_nacional_e_condicao(self):
        import io
        import zipfile
        lista = {"results": [
            {"release_datetime": "2026-11-23T12:00:00+0000",
             "files": ["https://esmis.nal.usda.gov/sites/default/release-files/2/prog4726.zip"]},
            {"release_datetime": "2026-11-30T12:00:00+0000",
             "files": ["https://esmis.nal.usda.gov/sites/default/release-files/3/prog4826.pdf",
                       "https://esmis.nal.usda.gov/sites/default/release-files/3/prog4826.zip"]},
            {"release_datetime": "2026-12-01T12:00:00+0000", "files": ["https://evil.example/prog9.zip"]}]}
        p = {p.chave: p for p in usda.pedidos(AGORA, {})}["crop_progress_edicoes"]
        self.assertEqual(usda.normalizar(p, json.dumps(lista).encode(), AGORA), [])
        [z] = usda.seguintes(p, json.dumps(lista).encode(), AGORA)
        self.assertTrue(z.url.endswith("/3/prog4826.zip"))  # edição mais recente, só host do USDA
        linhas = [
            '6,"t","Crop Progress: Released November 23, 2026, by NASS."',
            '6,"t","Soybeans Harvested \x96 Selected States"',
            '6,"h","","Week ending","Week ending","Week ending",""',
            '6,"h","State","November 22,","November 15,","November 22,","2021-2025"',
            '6,"h","","2025","2026","2026","Average"',
            '6,"d","Iowa",99,90,95,98',
            '6,"d","18 States",97,91,95,96',
            '67,"t","Winter Wheat Condition - Selected States: Week Ending November 22, 2026"',
            '67,"h","State","Very poor","Poor","Fair","Good","Excellent"',
            '67,"d","18 States",3,-,32,46,11',
            '68,"t","Sorghum Harvested \x96 Selected States"',
            '68,"h","State","November 22,","November 15,","November 22,","2021-2025"',
            '68,"h","","2025","2026","2026","Average"',
            '68,"d","6 States",94,86,91,98']
        csv_txt = "\n".join(linhas)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("prog_all_tables.csv", csv_txt.encode("latin-1"))
        r = por_id(usda.normalizar(z, buf.getvalue(), AGORA))
        soja = r["usda.crop_progress|soja|harvested|2026-11-22"]
        self.assertEqual((soja["valor"], soja["publicacao"], soja["campos"]["semana_anterior"],
                          soja["campos"]["mesma_semana_ano_anterior"]), ("95", "2026-11-30", "91", "97"))
        self.assertEqual(r["usda.crop_condition|trigo_inverno|poor|2026-11-22"]["valor"], "0")  # "-" = zero
        self.assertEqual(r["usda.crop_condition|trigo_inverno|good|2026-11-22"]["valor"], "46")
        self.assertFalse(any("sorghum" in k or "|iowa" in k for k in r))  # só culturas do boletim, só nacional
        with self.assertRaises(ErroFonte):  # faixa
            usda.ler_crop_progress(csv_txt.replace(",97,91,95,96", ",97,91,150,96"), None, AGORA)


def resposta_clima(chuva, solo=0.315):
    """15 dias passados (16/11..30/11 e 01/12, 02/12) + hoje (03/12) em diante."""
    from datetime import date, timedelta
    dias = [(date(2026, 12, 3) + timedelta(days=n - 15)).isoformat() for n in range(len(chuva))]
    horas = [f"{d}T{h:02d}:00" for d in dias for h in range(24)]
    tmax = [30 + n % 5 for n in range(len(chuva))]
    tmin = [19 + n % 3 for n in range(len(chuva))]
    return [{"daily_units": {"precipitation_sum": "mm", "temperature_2m_max": "°C", "temperature_2m_min": "°C"},
             "daily": {"time": dias, "precipitation_sum": chuva, "temperature_2m_max": tmax,
                       "temperature_2m_min": tmin},
             "hourly": {"time": horas, "soil_moisture_9_to_27cm": [solo] * len(horas)}}
            for _ in clima.MUNICIPIOS]


class Clima(unittest.TestCase):
    P = clima.pedidos(AGORA)[0]

    def test_acumulado_passado_proximos_dias_e_umidade(self):
        passado = [1] * 8 + [0, 1, 5, 10, 0, 3, 1]    # 15 dias até ontem (02/12)
        futuro = [2, 0, 4, 0, 6, 0, 8, 9]              # hoje (03/12) + 7
        r = por_id(clima.normalizar(self.P, json.dumps(resposta_clima(passado + futuro)).encode(), AGORA))
        self.assertEqual(r["clima.acum_7d|sorriso|2026-12-03"]["valor"], "20")
        self.assertEqual(r["clima.acum_15d|sorriso|2026-12-03"]["valor"], "28")
        self.assertEqual(r["clima.acum_7d|sorriso|2026-12-03"]["natureza"], "ESTIMADO")
        self.assertEqual(r["clima.chuva_7d|sorriso|2026-12-03"]["valor"], "20")  # 03/12 a 09/12
        self.assertEqual(r["clima.chuva_7d|sorriso|2026-12-03"]["natureza"], "PROJETADO")
        self.assertEqual(r["clima.umidade_solo|sorriso|2026-12-03"]["valor"], "31.5")
        # hoje (03/12, índice 15): chuva 2 mm, máxima 30 °C (15 % 5 = 0), mínima 19 °C (15 % 3 = 0); previsão
        self.assertEqual(r["clima.chuva_hoje|sorriso|2026-12-03"]["valor"], "2")
        self.assertEqual(r["clima.temp_max_hoje|sorriso|2026-12-03"]["valor"], "30")
        self.assertEqual(r["clima.temp_min_hoje|sorriso|2026-12-03"]["valor"], "19")
        self.assertEqual(r["clima.temp_max_hoje|sorriso|2026-12-03"]["natureza"], "PROJETADO")
        self.assertIn("temperature_2m_max", self.P.url)
        self.assertEqual(r["clima.umidade_solo|campo_novo_do_parecis|2026-12-03"]["campos"]["nome"],
                         "Campo Novo do Parecis")
        with self.assertRaises(ErroFonte):
            clima.normalizar(self.P, json.dumps(resposta_clima(passado + futuro, solo=1.5)).encode(), AGORA)

    def test_previsao_15_dias_dia_a_dia(self):
        self.assertIn("forecast_days=16", self.P.url)
        futuro = list(range(16))                        # hoje (03/12) + 15
        r = por_id(clima.normalizar(self.P, json.dumps(resposta_clima([0] * 15 + futuro)).encode(), AGORA))
        p = r["clima.previsao_15d|sorriso|2026-12-03"]
        self.assertEqual(p["valor"], str(sum(range(15))))  # 03/12 a 17/12
        self.assertEqual(p["natureza"], "PROJETADO")
        self.assertEqual(p["campos"]["diaria"][0], ["2026-12-03", 0.0])
        self.assertEqual(p["campos"]["diaria"][-1], ["2026-12-17", 14.0])
        self.assertEqual(len(p["campos"]["diaria"]), 15)
        # previsão curta (só 7 dias na resposta): total sem valor, dias que vieram preservados
        r = por_id(clima.normalizar(self.P, json.dumps(resposta_clima([0] * 15 + [1] * 7)).encode(), AGORA))
        self.assertIsNone(r["clima.previsao_15d|sorriso|2026-12-03"]["valor"])
        self.assertEqual(len(r["clima.previsao_15d|sorriso|2026-12-03"]["campos"]["diaria"]), 7)

    def test_temperatura_implausivel_ou_sem_unidade_recusa(self):
        dados = resposta_clima([1] * 23)
        dados[0]["daily"]["temperature_2m_max"][15] = 61
        with self.assertRaises(ErroFonte):
            clima.normalizar(self.P, json.dumps(dados).encode(), AGORA)
        dados = resposta_clima([1] * 23)
        dados[0]["daily_units"]["temperature_2m_min"] = "°F"
        with self.assertRaises(ErroFonte):
            clima.normalizar(self.P, json.dumps(dados).encode(), AGORA)

    def test_buraco_na_previsao_vira_none_e_numero_de_locais(self):
        chuva = [1] * 15 + [0, None] + [1] * 6
        r = por_id(clima.normalizar(self.P, json.dumps(resposta_clima(chuva)).encode(), AGORA))
        self.assertIsNone(r["clima.chuva_7d|sinop|2026-12-03"]["valor"])
        with self.assertRaises(ErroFonte):
            clima.normalizar(self.P, json.dumps(resposta_clima(chuva)[:3]).encode(), AGORA)


class ClimaReanalise(unittest.TestCase):
    """Temperatura e umidade do ar diárias (e solo 7 a 28 cm) da reanálise ERA5: base das colunas 2025 e média."""

    @staticmethod
    def _resposta(p, ur=60.0, unidade_ur="%"):
        ini, fim = date.fromisoformat(p.contexto["inicio"]), date.fromisoformat(p.contexto["fim"])
        dias = [(ini + timedelta(days=k)).isoformat() for k in range((fim - ini).days + 1)]
        horas = [f"{d}T{h:02d}:00" for d in dias for h in range(24)]
        return [{"daily_units": {"temperature_2m_max": "°C", "temperature_2m_min": "°C",
                                 "relative_humidity_2m_mean": unidade_ur, "relative_humidity_2m_min": unidade_ur},
                 "daily": {"time": dias, "temperature_2m_max": [32.0] * len(dias),
                           "temperature_2m_min": [20.0] * len(dias),
                           "relative_humidity_2m_mean": [ur] * len(dias),
                           "relative_humidity_2m_min": [None] + [40.0] * (len(dias) - 1)},
                 "hourly": {"time": horas, "soil_moisture_7_to_28cm": [0.25] * len(horas)}}
                for _ in p.contexto["municipios"]]

    def test_coleta_diaria_tem_previsao_e_reanalise_recente(self):
        ps = clima.pedidos(AGORA)
        self.assertEqual([p.chave for p in ps], ["previsao_mt", "reanalise_recente"])
        r = ps[1]
        self.assertEqual((r.contexto["inicio"], r.contexto["fim"]), ("2026-11-08", "2026-11-27"))  # 20 dias até hoje − 6
        self.assertIn("soil_moisture_7_to_28cm", r.url)
        self.assertTrue(r.url.startswith(clima.ARQUIVO))

    def test_normaliza_dia_a_dia_estimado_e_ausente_fica_none(self):
        p = clima.pedidos(AGORA)[1]
        r = por_id(clima.normalizar(p, json.dumps(self._resposta(p)).encode(), AGORA))
        t = r["clima.tmax_dia|sorriso|2026-11-27"]
        self.assertEqual((float(t["valor"]), t["unidade"], t["natureza"]), (32.0, "°C", "ESTIMADO"))
        self.assertIsNone(r["clima.ur_min_dia|sorriso|2026-11-08"]["valor"])  # nunca zero
        s = r["clima.solo_reanalise|sorriso|2026-11-27"]
        self.assertEqual(float(s["valor"]), 25.0)
        self.assertEqual(s["campos"]["camada"], "7 a 28 cm (reanálise)")

    def test_umidade_fora_de_0_100_ou_unidade_errada_recusa(self):
        p = clima.pedidos(AGORA)[1]
        quente = self._resposta(p)
        quente[0]["daily"]["temperature_2m_max"][0] = 61.0
        for dados in (self._resposta(p, ur=140.0), self._resposta(p, unidade_ur="fração"), quente):
            with self.assertRaises(ErroFonte):
                clima.normalizar(p, json.dumps(dados).encode(), AGORA)

    def test_carga_historica_tempo_um_pedido_por_ano_e_lote_sem_solo(self):
        env = {"NIVON_HISTORICO_DESDE": "2010-01-01", "NIVON_HISTORICO_ATE": "2011-12-31", "NIVON_CLIMA_HIST": "tempo"}
        ps = clima.pedidos(AGORA, env)
        lotes = -(-len(clima.MUNICIPIOS) // clima.LOTE_ARQUIVO)
        self.assertEqual(len(ps), 2 * lotes)
        self.assertTrue(all(p.contexto["tipo"] == "reanalise" and not p.contexto["solo"] for p in ps))
        self.assertNotIn("hourly", ps[0].url)
        self.assertEqual((ps[0].contexto["inicio"], ps[-1].contexto["fim"]), ("2010-01-01", "2011-12-31"))
        sem_tempo = clima.pedidos(AGORA, {k: v for k, v in env.items() if k != "NIVON_CLIMA_HIST"})
        self.assertTrue(all(p.contexto["tipo"] == "arquivo" for p in sem_tempo))


class ChaveNuncaNoRaw(unittest.TestCase):
    def test_coletar_grava_url_sem_key(self):
        class Resp:
            headers = {"Content-Type": "application/json"}

            def __init__(self, corpo):
                self.corpo = corpo

            def read(self, n):
                return self.corpo

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Abridor:
            def open(self, req, timeout):
                return Resp(b'{"data": []}')

        class Mod:
            HOSTS = usda.HOSTS
            pedidos = staticmethod(lambda agora, env: [Pedido("x", f"{usda.ESMIS_LISTA}&key={env['K']}", usda.JSON,
                                                              contexto={"tipo": "esmis_lista"})])
            normalizar = staticmethod(usda.normalizar)

        c = coletar(Mod, agora=AGORA, env={"K": "SEGREDO123"}, abridor=Abridor())
        self.assertNotIn("SEGREDO123", json.dumps(c["respostas"]))

    def test_rodovias_fora_e_argentina_pelo_magyp(self):
        self.assertNotIn("rodovias", ADAPTADORES)
        self.assertEqual(ADAPTADORES["argentina"], "nivon.fontes.argentina")  # MAGyP, não Bolsa de Cereales


if __name__ == "__main__":
    unittest.main()


class OrigemDaCarga(unittest.TestCase):
    def test_ptax_odata_sem_arroba_e_sem_consulta(self):
        url = bcb.pedidos(AGORA, {})[0].url
        self.assertIn("@", url)  # a URL do PTAX tem "@" no caminho (parâmetros OData)
        o = origem_carga(url)
        self.assertEqual(o, "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoDolarPeriodo")
        self.assertFalse(any(x in o for x in "@#?("))

    def test_credencial_e_usuario_nunca_vao_para_a_origem(self):
        o = origem_carga("https://u:s@api.exemplo.gov.br/v1/dados?api_key=SEGREDO&x=1#frag")
        self.assertEqual(o, "https://api.exemplo.gov.br/v1/dados")
