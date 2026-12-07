"""Históricos enviados (entrada/historico/<assunto>/): leitura estrita da planilha CEPEA e carga.

Linhas SINTÉTICAS no layout da exportação "consulta" do site do CEPEA (nenhum preço real versionado)."""
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

from nivon.carga import historico_informado as h
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
PRE = lambda **k: {"tabela_validada": True, "bucket_existe": True}  # noqa: E731


def planilha(titulo="Soja | INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUÁ", dias=30, cab=("Data", "À vista R$", "À vista US$"),
             valor=lambda n: f"{100 + n},{n % 100:02d}", usd=lambda n: f"{20 + n % 5},50"):
    linhas = [[titulo, "", ""], ["Nota", "por saca de 60 kg", ""], ["Fonte", "Cepea", ""], list(cab)]
    d0 = date(2020, 1, 2)
    for n in range(dias):
        linhas.append([(d0 + timedelta(days=n)).strftime("%d/%m/%Y"), valor(n), usd(n)][:len(cab)])
    return linhas


class Leitura(unittest.TestCase):
    def test_soja_paranagua_mesma_identidade_do_coletor_diario(self):
        regs = h.registros_cepea(planilha(), sha256="x", arquivo="a.xls", agora=AGORA)
        self.assertEqual(len(regs), 30)
        r = regs[0]
        self.assertEqual(r["identidade"], "cepea.soja_paranagua|paranagua|2020-01-02")
        self.assertEqual((r["valor"], r["unidade"], r["natureza"]), ("100.00", "R$/sc 60 kg", "OBSERVADO"))
        self.assertEqual(r["campos"]["valor_usd"], "20.50")
        self.assertEqual(r["campos"]["fonte"], "cepea")

    def test_indicadores_reconhecidos_e_colunas_variantes(self):
        algodao = planilha("Algodão | Indicador do Algodão em Pluma CEPEA/ESALQ - Prazo de 8 dias",
                           cab=("Data", "Valor Real", "Valor Dólar", "8 dias R$", "15 dias R$", "30 dias R$"))
        self.assertEqual(h.registros_cepea(algodao, sha256="x", arquivo="a", agora=AGORA)[0]["campos"]["serie"],
                         "cepea.algodao_pluma")
        dolar = planilha("Dólar | Dólar", cab=("Data", "À vista R$"), valor=lambda n: "5,10")
        r = h.registros_cepea(dolar, sha256="x", arquivo="a", agora=AGORA)[0]
        self.assertEqual((r["campos"]["serie"], r["campos"]["valor_usd"]), ("cepea.dolar", None))
        parana = planilha("Soja | INDICADOR DA SOJA CEPEA/ESALQ - PARANÁ")
        self.assertEqual(h.registros_cepea(parana, sha256="x", arquivo="a", agora=AGORA)[0]["campos"]["serie"],
                         "cepea.soja_parana")   # Paraná não se confunde com Paranaguá

    def test_celula_vazia_e_pulada_nunca_vira_zero(self):
        p = planilha()
        p[10][1] = ""
        regs = h.registros_cepea(p, sha256="x", arquivo="a", agora=AGORA)
        self.assertEqual(len(regs), 29)

    def test_formato_errado_aborta(self):
        ruins = [planilha("Café | INDICADOR DO CAFÉ ARÁBICA"),                    # indicador desconhecido
                 planilha(cab=("Dia", "À vista R$", "À vista US$")),              # cabeçalho mudou
                 planilha(dias=5),                                                # curta demais
                 planilha(valor=lambda n: "9.999,00" if n == 3 else "100,00")]   # fora de faixa
        repetida = planilha()
        repetida[6][0] = repetida[5][0]
        futura = planilha()
        futura[-1][0] = "31/12/2030"
        sem_fonte = planilha()
        sem_fonte[2] = ["Fonte", "Outra", ""]
        for p in ruins + [repetida, futura, sem_fonte]:
            with self.assertRaises(ErroFonte):
                h.registros_cepea(p, sha256="x", arquivo="a", agora=AGORA)

    def test_arquivo_que_nao_e_xls_recusado(self):
        for raw in (b"<html>tabela</html>", b"PK\x03\x04 xlsx"):
            with self.assertRaises(ErroFonte):
                h.linhas_xls(raw)


def cbot_json(dias=30, preco=900):
    """Resposta sintética do Yahoo chart ZS=F: um fechamento por dia (12h em Chicago) desde 02/01/2020."""
    import json
    t0 = int(datetime(2020, 1, 2, 18, 0, tzinfo=timezone.utc).timestamp())
    return json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/Chicago"},
                                             "timestamp": [t0 + 86400 * n for n in range(dias)],
                                             "indicators": {"quote": [{"close": [preco] * dias}]}}]}}).encode()


URL_CBOT = "https://query1.finance.yahoo.com/v8/finance/chart/ZS%3DF?period1=1&period2=2&interval=1d"


class Carga(unittest.TestCase):
    def rodar(self, arquivos, carregar, cbot=lambda a, b: (URL_CBOT, cbot_json())):
        abrir_original = h.LEITORES["cepea"]
        h.LEITORES["cepea"] = (lambda raw: planilha() if raw == b"ok" else planilha("x | y"),) + abrir_original[1:]
        try:
            return h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA,
                              ler=lambda b: arquivos, carregar=carregar, preflight=PRE, cbot=cbot)
        finally:
            h.LEITORES["cepea"] = abrir_original

    def test_cadeia_real_com_ledger_e_arquivo_ruim_nao_derruba_os_outros(self):
        from nivon.carga import cadeia_observacoes as c
        ok = lambda **k: {"executado": True, "manifesto_sha256": "x", "amostras_bigquery_confirmadas": 1}  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok"), ("entrada/historico/cepea/ruim.xls", b"ruim")],
                           lambda **k: c.carregar(**{**k, "base": f"{tmp}/{k['base'].name}"}, raw_upload=ok,
                                                  stage_upload=ok, bq_load=ok, verificacao=ok))
        self.assertEqual(r["status"], "PARCIAL")
        self.assertEqual(r["cargas"][0]["series"], {"cepea.soja_paranagua": 30})
        self.assertEqual(r["cargas"][1]["series"], {"cepea.premio_paranagua": 30})
        self.assertEqual(r["cargas"][1]["carga"]["dataset_id"], h.DATASET_PREMIO)
        self.assertIn("entrada/historico/cepea/ruim.xls", r["falhas"])

    def test_origem_https_e_mime_da_lista_do_ledger(self):
        vistos = []
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: vistos.append(k) or {"ok": 1})
        self.assertEqual(r["status"], "OK")
        self.assertEqual((vistos[0]["origem"], vistos[0]["tipo"]),
                         ("https://storage.googleapis.com/b/entrada/historico/cepea/soja.xls", "application/vnd.ms-excel"))

    def test_premio_historico_pelo_mesmo_calculo_do_coletor_diario(self):
        vistos = []
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: vistos.append(k) or {"ok": 1})
        self.assertEqual((r["status"], r["arquivos"]), ("OK", 2))
        soja, premio = vistos
        self.assertEqual((premio["origem"], premio["tipo"]), (URL_CBOT, "application/json"))   # evidência = JSON CBOT
        p = premio["registros"][0]
        # 20,50 US$/sc60 * 27,2155/60 = 9,2986 US$/bu = 929,9 US¢/bu; menos CBOT 900 = 29,9
        self.assertEqual((p["identidade"], p["valor"], p["natureza"], p["unidade"]),
                         ("cepea.premio_paranagua|paranagua|2020-01-02", "29.9", "INFERIDO", "US¢/bu"))
        self.assertEqual(p["campos"]["origem_cepea_sha256"], soja["registros"][0]["campos"]["arquivo_sha256"])

    def test_cbot_curto_ou_fora_do_ar_nao_derruba_a_carga_da_soja(self):
        from nivon.fontes.base import ErroFonte as E

        def fora(a, b):
            raise E("falha ao baixar ZS=F: HTTP 503")
        for cbot in (lambda a, b: (URL_CBOT, cbot_json(dias=10)), fora):
            vistos = []
            r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")],
                           lambda **k: vistos.append(k) or {"ok": 1}, cbot=cbot)
            self.assertEqual(r["status"], "PARCIAL")
            self.assertEqual([v["dataset_id"] for v in vistos], [h.DATASET])          # soja carregada, prêmio não
            self.assertIn("entrada/historico/cepea/soja.xls#premio", r["falhas"])

    def test_outros_indicadores_nao_buscam_cbot(self):
        abrir_original = h.LEITORES["cepea"]
        h.LEITORES["cepea"] = (lambda raw: planilha("Dólar | Dólar", cab=("Data", "À vista R$"),
                                                    valor=lambda n: "5,10"),) + abrir_original[1:]
        try:
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                           ler=lambda b: [("entrada/historico/cepea/dolar.xls", b"x")],
                           carregar=lambda **k: {"ok": 1}, cbot=lambda a, b: self.fail("não deveria buscar CBOT"))
        finally:
            h.LEITORES["cepea"] = abrir_original
        self.assertEqual((r["status"], r["arquivos"]), ("OK", 1))

    def test_sem_arquivo_e_sem_dado_novo(self):
        self.assertEqual(self.rodar([], None)["status"], "SEM_DADO_NOVO")

    def test_gate_de_escrita_fechado_recusa(self):
        import os
        antes = os.environ.pop("NIVON_FONTES_BOLETIM_WRITE_APPROVED", None)
        try:
            with self.assertRaises(PermissionError):
                h.main(["--base", "/tmp/x", "--executar"])
        finally:
            if antes is not None:
                os.environ["NIVON_FONTES_BOLETIM_WRITE_APPROVED"] = antes


def abas_imea():
    """Abas SINTÉTICAS no layout da planilha IMEA (cabeçalho por nome; nenhum valor real)."""
    cab = ("DATA", "SEMANA", "MÊS", "ANO", "PRODUTO", "INFORMAÇÃO", "LOCAL", "UNIDADE", "FONTE", "DADO")
    d0 = datetime(2024, 1, 8)
    diario = [cab]
    for n in range(25):
        d = d0 + timedelta(days=n)
        diario += [(d, 2, 1, 2024, "SOJA", "PREÇO MÉDIO SOJA DISPONÍVEL", "MT", "R$/sc", "IMEA", 110.5 + n),
                   (d, 2, 1, 2024, "MILHO", "PRÊMIO PORTUÁRIO - SANTOS MILHO", "Santos", "US$/bu", "Esalq", 0.53),
                   (d, 2, 1, 2024, "SOJA", "SOJA - CONTRATO CORRENTE", "Chicago", "US$/bu", "CME", 12.1)]
    diario.append((d0, 2, 1, 2024, "SOJA", "NOVO INDICADOR", "MT", "R$/sc", "IMEA", 1))
    frete = [("DATA", "SEMANA", "MÊS", "ANO", "PRODUTO", "TIPO_FRETE", "ORIGEM", "DESTINO", "FRETE", "UNIDADE"),
             (45299, 2, 1, 2024, "GRÃOS", "FRETE GRÃOS", "Sorriso", "Rondonópolis", 155.4, "R$/t")]
    sem = [("DATA", "SEMANA", "MÊS", "ANO", "PRODUTO", "SAFRA", "CENTRO-SUL", "MÉDIO-NORTE", "TOTAL MT", "FONTE"),
           (datetime(2023, 10, 6), 40, 10, 2023, "SOJA", "23/24", 0.25, None, 0.3051, "IMEA")]
    return {"INDICADORES DIARIOS": diario, "FRETE": frete, "SEMEADURA": sem, "RESUMO": [("x",)]}


class Imea(unittest.TestCase):
    def test_series_proprias_conversoes_e_outras_fontes_puladas(self):
        linhas, resumo = h.ler_imea(abas_imea(), hoje=AGORA.date())
        regs = {r["identidade"]: r for r in h.registros_imea(abas_imea(), sha256="s", arquivo="i.xlsx", agora=AGORA)}
        self.assertEqual(regs["imea.preco_mt_soja|mt|2024-01-08"]["valor"], "110.5000")   # média MT, nunca Sorriso
        self.assertEqual(regs["imea.premio_santos_milho|santos|2024-01-08"]["valor"], "53.0000")  # US$/bu -> US¢/bu
        self.assertEqual(regs["imea.frete_rota|sorriso|rondonopolis|graos|2024-01-08"]["valor"], "155.4")  # data Excel
        self.assertEqual(regs["imea.semeadura|soja|23/24|total_mt|2023-10-06"]["valor"], "30.51")
        self.assertNotIn("imea.semeadura|soja|23/24|medio_norte|2023-10-06", regs)        # vazio não vira zero
        self.assertFalse(any(k.startswith(("imea.soja_sorriso", "imea.frete_graos")) for k in regs))
        self.assertEqual((resumo["outras_fontes"], resumo["abas_desconhecidas"]), (25, ["RESUMO"]))
        self.assertEqual(resumo["nao_mapeados"], {"SOJA|NOVO INDICADOR|R$/SC": 1})

    def test_formato_errado_aborta(self):
        sem_coluna = abas_imea()
        sem_coluna["FRETE"] = [("DATA", "ORIGEM", "DESTINO", "FRETE")] + sem_coluna["FRETE"][1:]
        unidade = abas_imea()
        unidade["INDICADORES DIARIOS"][1] = unidade["INDICADORES DIARIOS"][1][:7] + ("US$/sc", "IMEA", 20)
        faixa = abas_imea()
        faixa["SEMEADURA"][1] = faixa["SEMEADURA"][1][:6] + (1.7, None, 0.3, "IMEA")
        conflito = abas_imea()
        conflito["INDICADORES DIARIOS"].append(conflito["INDICADORES DIARIOS"][1][:9] + (999,))
        for abas in (sem_coluna, unidade, faixa, conflito, {"OUTRA": [("x",)]}):
            with self.assertRaises(ErroFonte):
                h.ler_imea(abas, hoje=AGORA.date())
        with self.assertRaises(ErroFonte):
            h.abas_xlsx(b"\xd0\xcf\x11\xe0 xls antigo")

    def test_carga_no_dataset_proprio_sem_buscar_cbot(self):
        vistos, original = [], h.LEITORES["imea"]
        h.LEITORES["imea"] = (lambda raw: abas_imea(),) + original[1:]
        try:
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                           ler=lambda b: [("entrada/historico/imea/imea.xlsx", b"PK")],
                           carregar=lambda **k: vistos.append(k) or {"ok": 1},
                           cbot=lambda a, b: self.fail("IMEA não busca CBOT"))
        finally:
            h.LEITORES["imea"] = original
        self.assertEqual(r["status"], "OK")
        self.assertEqual((vistos[0]["dataset_id"], vistos[0]["tipo"]), (h.DATASET_IMEA, "application/octet-stream"))


if __name__ == "__main__":
    unittest.main()
