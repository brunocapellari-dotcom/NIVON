"""Históricos enviados (raiz ou entrada/ do bucket privado, reconhecidos pelo conteúdo): leitura estrita da planilha CEPEA e carga.

Linhas SINTÉTICAS no layout da exportação "consulta" do site do CEPEA (nenhum preço real versionado)."""
import hashlib
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from nivon.carga import historico_informado as h
from nivon.fontes.base import ErroFonte
from nivon.ingestao_fontes_reais import gravar_lote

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
    def test_cepea_descarta_dias_anteriores_ao_inicio(self):
        linhas = planilha()
        linhas[4:4] = [["31/12/2009", "99,00", "20,50"], ["01/01/2010", "100,00", "20,50"]]
        regs = h.registros_cepea(linhas, sha256="x", arquivo="a.xls", agora=AGORA)
        self.assertEqual(len(regs), 31)
        self.assertEqual(regs[0]["referencia"], "2010-01-01")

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
    def rodar(self, arquivos, carregar, cbot=lambda a, b: (URL_CBOT, cbot_json()), **marcas):
        abrir_original = h.LEITORES["cepea"]
        h.LEITORES["cepea"] = (lambda raw: planilha() if raw == b"ok" else planilha("x | y"),) + abrir_original[1:]
        try:
            return h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA,
                              ler=lambda b: arquivos, carregar=carregar, preflight=PRE, cbot=cbot, **marcas)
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

    @staticmethod
    def chave(raw, sufixo=""):
        import hashlib
        return f"p.d/v{h.VERSAO_LEITOR}/{hashlib.sha256(raw).hexdigest()}{sufixo}"

    def test_planilha_ja_carregada_nao_recarrega_e_nova_fica_marcada(self):
        marcados, carregados = [], []
        abrir_original = h.LEITORES["cepea"]
        h.LEITORES["cepea"] = (lambda raw: planilha("Dólar | Dólar", cab=("Data", "À vista R$"),
                                                    valor=lambda n: "5,10"),) + abrir_original[1:]
        try:
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                           ler=lambda b: [("entrada/cepea/velha.xls", b"v"), ("entrada/cepea/nova.xls", b"n")],
                           carregar=lambda **k: carregados.append(k["origem"]) or {"ok": 1},
                           feitos=lambda b: {self.chave(b"v")},
                           marcar=lambda b, chave, nome: marcados.append((chave, nome)))
        finally:
            h.LEITORES["cepea"] = abrir_original
        self.assertEqual((r["status"], r["arquivos"], r["ja_carregados"]), ("OK", 1, 1))
        self.assertEqual(marcados, [(self.chave(b"n"), "entrada/cepea/nova.xls")])
        self.assertEqual(len(carregados), 1)

    def test_marca_de_outro_destino_ou_versao_do_leitor_nao_vale(self):
        carregados = []
        import hashlib
        sha = hashlib.sha256(b"ok").hexdigest()
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: carregados.append(1) or {"ok": 1},
                       feitos=lambda b: {f"p.outro/v{h.VERSAO_LEITOR}/{sha}", f"p.d/v{h.VERSAO_LEITOR - 1}/{sha}"})
        self.assertEqual((r["status"], len(carregados)), ("OK", 2))

    def test_carga_que_falha_nao_marca(self):
        from nivon.fontes.base import ErroFonte as E
        marcados = []

        def falha(**k):
            raise E("MERGE BigQuery não confirmado")
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], falha,
                       marcar=lambda b, chave, nome: marcados.append(chave))
        self.assertEqual((r["status"], marcados), ("FALHA", []))

    def test_premio_que_falha_marca_so_pendencia_e_proxima_rodada_refaz_so_o_premio(self):
        from nivon.fontes.base import ErroFonte as E
        marcados, vistos = [], []

        def fora(a, b):
            raise E("falha ao baixar ZS=F: HTTP 503")
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: vistos.append(k) or {"ok": 1},
                       cbot=fora, marcar=lambda b, chave, nome: marcados.append(chave))
        self.assertEqual((r["status"], marcados), ("PARCIAL", [self.chave(b"ok", ".sem_premio")]))
        vistos.clear()
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: vistos.append(k) or {"ok": 1},
                       feitos=lambda b: set(marcados), marcar=lambda b, chave, nome: marcados.append(chave))
        self.assertEqual(r["status"], "OK")
        self.assertEqual([v["dataset_id"] for v in vistos], [h.DATASET_PREMIO])   # planilha não é recarregada
        self.assertEqual(marcados[-1], self.chave(b"ok"))

    def test_planilha_corrigida_com_mesmo_nome_carrega_e_marca_o_sha_novo(self):
        marcados = []
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: {"ok": 1},
                       feitos=lambda b: {self.chave(b"versao_antiga")},
                       marcar=lambda b, chave, nome: marcados.append(chave))
        self.assertEqual((r["status"], marcados[-1]), ("OK", self.chave(b"ok")))

    def test_falha_ao_marcar_nao_derruba_a_rodada(self):
        def quebra(b, chave, nome):
            raise RuntimeError("503 GCS")
        r = self.rodar([("entrada/historico/cepea/soja.xls", b"ok")], lambda **k: {"ok": 1}, marcar=quebra)
        self.assertEqual((r["status"], r["arquivos"]), ("PARCIAL", 2))
        self.assertIn("entrada/historico/cepea/soja.xls#marca", r["falhas"])

    def test_alarme_interrompe_carga_e_coletor_registra_parcial_sem_recarregar(self):
        import os
        import signal
        import subprocess
        import time
        from unittest.mock import patch
        from nivon.carga import cadeia_observacoes, coletor

        chamadas = []
        def travar(**kwargs):
            chamadas.append(kwargs["raw"])
            try:
                time.sleep(4)
            except Exception:
                self.fail("o alarme foi capturado pelo tratamento de erros de rede")

        anterior = signal.getsignal(signal.SIGALRM)
        arquivos = [("feito.xls", b"feito"), ("novo.xls", b"novo")]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, NIVON_FONTES_BOLETIM_WRITE_APPROVED="true",
                       NIVON_BQ_PROJECT="p", NIVON_BQ_DATASET="d", NIVON_GCS_BUCKET="b"),
            patch.object(coletor, "TIMEOUT_ETAPA_S", 61),
            patch.object(cadeia_observacoes, "preflight", PRE),
            patch.object(h, "feitos_gcs", return_value={self.chave(b"feito")}),
            patch.object(h, "objetos_entrada", return_value=arquivos),
            patch.object(h, "identificar", return_value=("cepea", planilha())),
            patch.object(cadeia_observacoes, "carregar", travar),
            patch.object(h, "marcar_gcs") as marcar,
            patch.object(h, "baixar_cbot", side_effect=ErroFonte("offline")),
        ):
            inicio = time.monotonic()
            codigo = h.main(["--base", tmp, "--executar"])
            self.assertLess(time.monotonic() - inicio, 3)
            self.assertEqual(codigo, 75)
            self.assertEqual(chamadas, [b"novo"])
            marcar.assert_not_called()
            self.assertEqual(signal.getsignal(signal.SIGALRM), anterior)
            ctx = coletor.Contexto("p", "d", "b", Path(tmp), 2026)
            r = coletor.executar_fonte(coletor.FONTES[h.NOME], ctx,
                runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, codigo))
            self.assertEqual((r["status"], r["codigo_saida"]), ("PARCIAL", 75))

    def test_prazo_esgotado_diz_qual_arquivo_e_fase_travaram(self):
        import contextlib
        import io
        import os
        import time
        from unittest.mock import patch
        from nivon.carga import cadeia_observacoes, coletor

        def travar(**kwargs):
            time.sleep(4)

        saida = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, NIVON_FONTES_BOLETIM_WRITE_APPROVED="true",
                       NIVON_BQ_PROJECT="p", NIVON_BQ_DATASET="d", NIVON_GCS_BUCKET="b"),
            patch.object(coletor, "TIMEOUT_ETAPA_S", 61),
            patch.object(cadeia_observacoes, "preflight", PRE),
            patch.object(h, "feitos_gcs", return_value=set()),
            patch.object(h, "objetos_entrada", return_value=[("entrada/grande.xls", b"grande")]),
            patch.object(h, "identificar", return_value=("cepea", planilha())),
            patch.object(cadeia_observacoes, "carregar", travar),
            patch.object(h, "marcar_gcs"),
            contextlib.redirect_stdout(saida),
        ):
            self.assertEqual(h.main(["--base", tmp, "--executar"]), 75)
        r = json.loads(saida.getvalue().strip().splitlines()[-1])
        self.assertEqual(r["status"], "PARCIAL")
        self.assertEqual(r["falhas"], {"adiados": "prazo da etapa esgotado"})
        self.assertEqual(r["em_andamento"], {"arquivo": "entrada/grande.xls", "fase": "carga"})

    def test_orcamento_de_tempo_adia_o_resto_e_a_rodada_sai_parcial(self):
        tempos = iter([0, 0, 700, 700])
        r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                       ler=lambda b: [("outra/a.csv", b"a"), ("outra/b.csv", b"b")],
                       carregar=lambda **k: self.fail("não carrega"), relogio=lambda: next(tempos))
        self.assertEqual((r["status"], r["adiados"], r["n_adiados"]), ("PARCIAL", ["outra/b.csv"], 1))
        self.assertIn("adiados", r["falhas"])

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


CAB_IMEA = ["Cadeia", "Indicador", "Estado", "Macrorregião", "Cidade", "Data", "Valor", "Unidade", "Safra", "Status",
            "Estado Destino", "Macrorregião Destino", "Cidade Destino"]


def imea_linhas():
    """Linhas SINTÉTICAS no layout da exportação do datahub IMEA (texto, como o xlrd devolve; nenhum valor real)."""
    def L(cad, ind, macro, cid, dia, v, un, safra="", status="", ufd="", cidd=""):
        return [cad, ind, "Mato Grosso", macro, cid, f"{dia}.0", str(v), un, safra, status, ufd, "", cidd]
    out = [list(CAB_IMEA)]
    for n in range(10):
        d = 45299 + n                                                    # 08/01/2024 em diante
        out += [L("Soja", "Preço soja disponível compra", "Médio-Norte", "Sorriso", d, 110.456 + n, "Reais por saca"),
                L("Soja", "Preço soja disponível compra", "Nordeste", "Canarana", d, 105 + n, "Reais por saca"),
                L("Soja", "Arrendamento", "", "", d, 900, "Reais por hectare", "23/24")]
    out += [L("Soja", "Preço disponível do Frete de Grãos", "Médio-Norte", "Sorriso", 45299, 155.4321, "Reais por tonelada",
              ufd="Mato Grosso", cidd="Rondonópolis"),
            L("Soja", "Preço disponível do Frete de Grãos", "Médio-Norte", "Sorriso", 45299, 300, "Reais por tonelada",
              ufd="Pará", cidd="Miritituba"),
            L("Algodão", "Preço do frete de pluma de algodão", "Oeste", "Sapezal", 45299, 420, "Reais por tonelada",
              ufd="São Paulo", cidd="Santos"),
            L("Soja", "Comercialização de soja", "", "", 45322, 48.294, "Percentual", "23/24", "Previsão"),
            L("Soja", "Comercialização de soja", "Médio-Norte", "", 45322, 50, "Percentual", "23/24", "Previsão"),
            L("Soja", "Preço de soja paridade contrato de maio", "", "", 45300, 120.5, "Reais por saca"),
            L("Soja", "Semeadura de soja", "Oeste", "", 45200, 30.5, "Percentual", "23/24", "Consolidado"),
            L("Algodão", "Preço de pluma disponível", "", "", 45300, 150, "Reais por arroba"),   # repetida com outro valor
            L("Algodão", "Preço de pluma disponível", "", "", 45300, 151, "Reais por arroba"),
            L("Soja", "Preço soja disponível compra", "Sudeste", "Campo Verde", 45301, 1399.01, "Reais por saca")]  # digitação
    return out


class Fingerprint(unittest.TestCase):
    def test_cepea_e_imea_repetem_sem_duplicar_e_preservam_revisao(self):
        for dataset, montar, linhas, indice, coluna, valor in [
            (h.DATASET, h.registros_cepea, planilha(), 4, 1, "101,25"),
            (h.DATASET_IMEA, h.registros_imea, imea_linhas(), 1, 6, "111.25"),
        ]:
            with self.subTest(dataset=dataset), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                inicial = json.dumps(linhas).encode()
                linhas[indice][coluna] = valor
                revisado = json.dumps(linhas).encode()
                for dia, raw in enumerate((inicial, inicial, revisado)):
                    agora = AGORA + timedelta(days=dia)
                    regs = montar(json.loads(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                  arquivo="sintetico.xls", agora=agora)
                    lote = gravar_lote(banco=base / "ledger.sqlite", diretorio_bruto=base / "raw",
                                      dataset_id=dataset, origem="https://example.test/sintetico.xls",
                                      raw=raw, tipo="application/vnd.ms-excel", coletado_em=agora, registros=regs)
                    self.assertEqual(lote["novas_observacoes"], (len(regs), 0, 1)[dia])


class Descoberta(unittest.TestCase):
    """O assunto vem do conteúdo, não do nome; a listagem do GCS só entrega a raiz e entrada/ (SEG-007)."""
    def test_reconhece_pelo_conteudo_e_ignora_o_que_nao_e_historico(self):
        orig = dict(h.LEITORES)
        abre = {b"cepea": planilha(), b"imea": imea_linhas()}
        h.LEITORES["cepea"] = (lambda raw: abre[raw] if raw in abre else (_ for _ in ()).throw(ErroFonte("x")),) + orig["cepea"][1:]
        h.LEITORES["imea"] = (lambda raw: abre[raw] if raw in abre else (_ for _ in ()).throw(ErroFonte("x")),) + orig["imea"][1:]
        vistos = []
        try:
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                           ler=lambda b: [("entrada/imea/dados (5).zip", b"imea"),        # pasta sem "historico"
                                          ("soja.xls", b"cepea"),                         # raiz do bucket
                                          ("planilhas/orcamento.xlsx", b"outra"),          # não é histórico
                                          ("entrada/cepea/nova.xls", b"outra"),            # pasta CEPEA, formato estranho
                                          ("entrada/imea/grande.zip", None)],              # acima do limite
                           carregar=lambda **k: vistos.append(k) or {"ok": 1}, cbot=lambda a, b: ("https://x", b"{}"))
        finally:
            h.LEITORES.update(orig)
        self.assertEqual([v["dataset_id"] for v in vistos][:2], [h.DATASET_IMEA, h.DATASET])
        self.assertEqual(r["ignorados"], ["planilhas/orcamento.xlsx"])
        self.assertEqual(set(r["falhas"]) - {"soja.xls#premio"}, {"entrada/cepea/nova.xls", "entrada/imea/grande.zip"})

    def test_download_final_respeita_saldo_e_adiamento_sem_marca(self):
        import sys
        import types
        from unittest import mock

        primeiro, segundo = mock.Mock(size=10), mock.Mock(size=10)
        primeiro.name, segundo.name = "entrada/imea.xlsx", "entrada/cepea.xls"
        primeiro.download_as_bytes.side_effect = TimeoutError("indisponível")
        cliente = mock.Mock()
        cliente.list_blobs.side_effect = [[], [primeiro, segundo]]
        cloud = types.SimpleNamespace(storage=types.SimpleNamespace(Client=lambda: cliente))
        marca = mock.Mock()
        with mock.patch.dict(sys.modules, {"google.cloud": cloud}):
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA,
                           preflight=PRE, marcar=marca, relogio=mock.Mock(side_effect=[0, 598] + [600] * 10))
        primeiro.download_as_bytes.assert_called_once_with(timeout=2, retry=None)
        segundo.download_as_bytes.assert_not_called()
        marca.assert_not_called()
        self.assertEqual((r["status"], r["n_adiados"]), ("PARCIAL", 2))

    def test_falha_antes_do_prazo_deixa_proximo_download_seguir(self):
        from unittest import mock

        a, b = mock.Mock(size=10), mock.Mock(size=10)
        a.name, b.name = "a.xlsx", "b.xlsx"
        a.download_as_bytes.side_effect = TimeoutError()
        b.download_as_bytes.return_value = b"ok"
        cliente = mock.Mock()
        cliente.list_blobs.side_effect = [[a, b], []]
        erros = []
        lidos = list(h.objetos_entrada("b", h.EXT_HISTORICO, 100, cliente=cliente,
                                       saldo=lambda n: 500, falha_rede=lambda n, e: erros.append(n)))
        self.assertEqual(erros, ["a.xlsx"])
        self.assertEqual(lidos, [("b.xlsx", b"ok")])
        b.download_as_bytes.assert_called_once_with(timeout=60, retry=None)

    def test_apos_prazo_conta_pendentes_sem_baixar(self):
        import sys
        import types
        from unittest import mock

        blobs = [mock.Mock(size=10) for _ in range(2)]
        for i, b in enumerate(blobs):
            b.name = f"entrada/arquivo{i}.xlsx"
        cliente = mock.Mock()
        cliente.list_blobs.side_effect = [[], blobs]
        cloud = types.SimpleNamespace(storage=types.SimpleNamespace(Client=lambda: cliente))
        with mock.patch.dict(sys.modules, {"google.cloud": cloud}):
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA,
                           preflight=PRE, relogio=mock.Mock(side_effect=[0] + [601] * 10))
        for b in blobs:
            b.download_as_bytes.assert_not_called()
        self.assertEqual((r["status"], r["n_adiados"]), ("PARCIAL", 2))

    def test_so_raiz_e_entrada_sao_lidas_nunca_outra_pasta_nem_area_do_sistema(self):
        """SEG-007: só a raiz e entrada/; outra pasta (inclusive nivon/ e boletim/) nunca é lida nem baixada."""
        from unittest import mock
        nomes = ["nivon/raw/v1/X/abc.raw.xls", "boletim/2026-12-07/a.zip", "entrada/imea/", "entrada/imea/d.zip",
                 "pasta/x.xlsx", "entrada/fretes/t.pdf", "x.xlsx", "soja.XLS", "notas.txt", "t.pdf"]
        baixados = []

        def blob(n):
            b = mock.Mock(size=10, download_as_bytes=lambda: baixados.append(n) or b"x")
            b.name = n
            return b

        class Cliente:  # cliente falso do GCS; `respeita` = honra delimiter="/" como o GCS real
            def __init__(self, respeita):
                self.respeita, self.chamadas = respeita, []

            def list_blobs(self, bucket, delimiter=None, prefix=None):
                self.chamadas.append((bucket, delimiter, prefix))
                if not self.respeita:   # cliente que ignora delimiter/prefix: o filtro local barra o resto
                    return [blob(n) for n in nomes]
                return [blob(n) for n in nomes if (not prefix or n.startswith(prefix))
                        and not (delimiter and delimiter in n[len(prefix or ""):])]

        for respeita in (True, False):  # sem delimiter honrado, o filtro local ainda barra subpastas
            baixados.clear()
            cli = Cliente(respeita)
            lidos = [n for n, _ in h.objetos_entrada("b", h.EXT_HISTORICO, 100, cliente=cli)]
            esperado = ["x.xlsx", "soja.XLS", "entrada/imea/d.zip"]
            ordem = (lambda x: x) if respeita else sorted   # cliente sem filtro devolve na ordem do bucket
            self.assertEqual(ordem(lidos), ordem(esperado), respeita)
            self.assertEqual(cli.chamadas, [("b", "/", None), ("b", None, "entrada/")])
            self.assertEqual(ordem(baixados), ordem(esperado))       # pasta fora de raiz/entrada nem é baixada
            self.assertEqual(ordem([n for n, _ in h.objetos_entrada("b", (".pdf",), 100, cliente=cli)]),
                             ordem(["t.pdf", "entrada/fretes/t.pdf"]))
            self.assertIsNone(next(h.objetos_entrada("b", (".pdf",), 5, cliente=cli))[1])  # acima do limite
        # sem cliente injetado: usa google.cloud.storage.Client() com a mesma regra
        import sys
        import types
        storage = types.SimpleNamespace(Client=lambda: Cliente(False))
        cloud = types.SimpleNamespace(storage=storage)
        with mock.patch.dict(sys.modules, {"google": types.SimpleNamespace(cloud=cloud), "google.cloud": cloud,
                                           "google.cloud.storage": storage}):
            self.assertEqual(sorted(n for n, _ in h.objetos_entrada("b", h.EXT_HISTORICO, 100)),
                             sorted(["x.xlsx", "soja.XLS", "entrada/imea/d.zip"]))


class Imea(unittest.TestCase):
    def test_natureza_da_producao_depende_do_status(self):
        estados = [("Previsão", "ESTIMADO"), ("Realizado", "INFORMADO"),
                   ("Estimativa", "ESTIMADO"), ("Projeção", "PROJETADO"),
                   ("Em andamento", "ESTIMADO"), ("Rótulo novo", "ESTIMADO")]
        linhas = [CAB_IMEA] + [
            ["Soja", "Produção de soja", "Mato Grosso", "", "", str(45299 + n),
             "1000000", "Tonelada", "23/24", status, "", "", ""]
            for n, (status, _) in enumerate(estados)
        ]
        linhas.append(["Soja", "Área de soja", "Mato Grosso", "", "", "45299",
                       "1000000", "Hectare", "23/24", "Safra em andamento", "", "", ""])
        resumo = {}
        regs = h.registros_imea(linhas, sha256="s", arquivo="1.xls", agora=AGORA, resumo=resumo)
        self.assertEqual([(r["campos"]["status"], r["natureza"]) for r in regs[:-1]], estados)
        self.assertEqual((regs[-1]["campos"]["serie"], regs[-1]["natureza"]), ("imea.safra_area", "ESTIMADO"))
        self.assertEqual(resumo["status_desconhecidos"], {"Rótulo novo": 1})

    def test_imea_descarta_dias_anteriores_ao_inicio(self):
        linhas = imea_linhas()
        epoch = date(1899, 12, 30)
        antiga = list(linhas[1])
        antiga[5] = str((date(2009, 12, 31) - epoch).days)
        limite = list(linhas[1])
        limite[5] = str((date(2010, 1, 1) - epoch).days)
        regs = h.registros_imea([linhas[0], antiga, limite], sha256="x", arquivo="a.xls", agora=AGORA)
        self.assertEqual([r["referencia"] for r in regs], ["2010-01-01"])

    def test_mesma_identidade_do_coletor_diario_e_series_proprias(self):
        regs = {r["identidade"]: r for r in h.registros_imea(imea_linhas(), sha256="s", arquivo="1.xls", agora=AGORA)}
        self.assertEqual(regs["imea.soja_sorriso|sorriso|2024-01-08"]["valor"], "110.46")       # 2 casas, como a API
        self.assertEqual(regs["imea.preco_praca_soja|canarana|2024-01-08"]["valor"], "105")
        self.assertEqual(regs["imea.frete_graos|sorriso_rondonopolis|2024-01-08"]["valor"], "155.43")
        self.assertIn("imea.frete_graos|imea_sorriso_miritituba|2024-01-08", regs)
        self.assertIn("imea.frete_pluma|sapezal|santos|2024-01-08", regs)
        self.assertEqual(regs["imea.comercializacao|soja|23/24|2024-01-01"]["valor"], "48.29")  # mês, como o coletor
        self.assertIn("imea.comercializacao_regiao|soja|23/24|medio_norte|2024-01-01", regs)
        self.assertIn("imea.paridade_soja_mt|mato_grosso|2024-01-09", regs)                      # qualquer contrato
        self.assertIn("imea.semeadura|soja|23/24|oeste|2023-10-01", regs)
        self.assertFalse(any(k.startswith("imea.algodao_pluma") for k in regs))                 # conflito: descarta
        self.assertFalse(any("campo_verde" in k for k in regs))                                 # 1399,01: descarta
        self.assertFalse(any("arrendamento" in k.lower() for k in regs))                        # custo: não grava
        _, resumo = h.ler_imea(imea_linhas(), hoje=AGORA.date())
        self.assertEqual((resumo["conflitos_descartados"], len(resumo["fora_de_faixa_descartados"])), (1, 1))
        self.assertEqual(resumo["nao_mapeados"], {"Soja|Arrendamento": 10})

    def test_formato_errado_aborta(self):
        cab = imea_linhas()
        cab[0][5] = "Dia"
        unidade = imea_linhas()
        unidade[1][7] = "Dólares por saca"
        data = imea_linhas()
        data[1][5] = "08/01/2024"
        muitos = imea_linhas() + [imea_linhas()[1][:6] + ["9999", "Reais por saca"] + [""] * 5] * 6
        for linhas in (cab, unidade, data, muitos):
            with self.assertRaises(ErroFonte):
                h.ler_imea(linhas, hoje=AGORA.date())

    def test_zip_com_varios_xls_e_limites(self):
        import io
        import zipfile
        orig = h.linhas_xls
        h.linhas_xls = lambda raw: [list(CAB_IMEA)] + ([] if raw == b"vazio" else imea_linhas()[1:4])
        try:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("1.xls", b"a")
                z.writestr("3.xls", b"vazio")
            self.assertEqual(len(h.linhas_imea(buf.getvalue())), 4)                 # um cabeçalho só
            ruim = io.BytesIO()
            with zipfile.ZipFile(ruim, "w") as z:
                z.writestr("x.exe", b"a")
            with self.assertRaises(ErroFonte):
                h.linhas_imea(ruim.getvalue())
        finally:
            h.linhas_xls = orig

    def test_arquivo_so_com_cabecalho_nao_e_falha_e_carga_no_dataset_proprio(self):
        vistos, marcados, original = [], [], h.LEITORES["imea"]
        h.LEITORES["imea"] = (lambda raw: [list(CAB_IMEA)] if raw == b"vazio" else imea_linhas(),) + original[1:]
        try:
            r = h.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                           ler=lambda b: [("entrada/historico/imea/1.xls", b"x"), ("entrada/historico/imea/3.xls", b"vazio")],
                           carregar=lambda **k: vistos.append(k) or {"ok": 1},
                           cbot=lambda a, b: self.fail("IMEA não busca CBOT"),
                           marcar=lambda b, chave, nome: marcados.append(nome))
        finally:
            h.LEITORES["imea"] = original
        self.assertEqual((r["status"], r["vazios"]), ("OK", ["entrada/historico/imea/3.xls"]))
        # vazio (só cabeçalho ou tudo antes de 2010) também fica marcado: não é reaberto a cada rodada
        self.assertEqual(sorted(marcados), ["entrada/historico/imea/1.xls", "entrada/historico/imea/3.xls"])
        self.assertEqual([(v["dataset_id"], v["tipo"]) for v in vistos], [(h.DATASET_IMEA, "application/octet-stream")])


if __name__ == "__main__":
    unittest.main()
