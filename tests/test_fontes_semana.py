"""USDA (ESR, PSD, NASS), clima Open-Meteo e remoção de chave da URL (dados artificiais)."""
import json
import unittest
from datetime import datetime, timezone

from nivon.carga.executar_fonte import ADAPTADORES, coletar, origem_carga, url_publica
from nivon.fontes import bcb, usda
from nivon.fontes import clima_open_meteo as clima
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def por_id(regs):
    return {r["identidade"]: r for r in regs}


class Usda(unittest.TestCase):
    def test_pedidos_anos_safra_e_chaves(self):
        ps = {p.chave: p for p in usda.pedidos(AGORA, {"AGROBR_USDA_API_KEY": "k" * 40, "NIVON_NASS_API_KEY": "n"})}
        self.assertIn("esr_soja_2027", ps)            # safra 2026/27 começa em setembro
        self.assertIn("esr_trigo_2027", ps)           # trigo começa em junho
        self.assertIn("psd_soja_BR_2026", ps)
        self.assertIn("psd_soja_BR_2025", ps)
        self.assertEqual(ps["esr_soja_2027"].cabecalhos, {"X-Api-Key": "k" * 40})
        self.assertNotIn("k" * 40, ps["esr_soja_2027"].url)
        self.assertNotIn("key=", url_publica(ps["nass_soja_progress"].url))
        sem = {p.chave: p for p in usda.pedidos(AGORA, {})}
        # sem chave válida: DEMO_KEY pública, só safra corrente de EUA/BR/AR/mundo (< 30 pedidos/h)
        self.assertEqual(sem["esr_soja_2027"].cabecalhos, {"X-Api-Key": "DEMO_KEY"})
        self.assertIn("psd_soja_BR_2026", sem)
        self.assertNotIn("psd_soja_BR_2025", sem)
        self.assertNotIn("psd_soja_CH_2026", sem)
        self.assertNotIn("nass_soja_progress", sem)  # QuickStats sem chave pública
        self.assertLess(sum(1 for x in sem.values() if "api.fas.usda.gov" in x.url), 30)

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

    def test_nass_estagio_e_faixa(self):
        p = {p.chave: p for p in usda.pedidos(AGORA, {"NIVON_NASS_API_KEY": "n"})}["nass_soja_progress"]
        d = {"data": [{"short_desc": "SOYBEANS - PROGRESS, MEASURED IN PCT HARVESTED", "week_ending": "2026-11-22",
                       "Value": "95", "load_time": "2026-11-23 16:00:00", "reference_period_desc": "WEEK #47"}]}
        r = usda.normalizar(p, json.dumps(d).encode(), AGORA)
        self.assertEqual((r[0]["identidade"], r[0]["valor"], r[0]["publicacao"]),
                         ("usda.crop_progress|soja|harvested|2026-11-22", "95", "2026-11-23"))
        d["data"][0]["Value"] = "150"
        with self.assertRaises(ErroFonte):
            usda.normalizar(p, json.dumps(d).encode(), AGORA)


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
            pedidos = staticmethod(lambda agora, env: [p for p in usda.pedidos(agora, env) if p.chave.startswith("nass")][:1])
            normalizar = staticmethod(usda.normalizar)

        c = coletar(Mod, agora=AGORA, env={"NIVON_NASS_API_KEY": "SEGREDO123"}, abridor=Abridor())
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
