"""Coletor nivon-coletor: orquestração, fail-closed e saúde idempotente (offline)."""
import json
import os
import stat
import subprocess
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nivon.carga.coletor import (executar_fonte, fontes_vencidas, main, registrar_saude,
                                 ultimas_execucoes_ok)
from nivon.carga.registro_fontes import FONTES, Contexto

RAIZ = Path(__file__).resolve().parents[1]
ENV = {"NIVON_COLETOR_HABILITADO": "true", "NIVON_BQ_PROJECT": "nivon-data",
       "NIVON_BQ_DATASET": "nivon_raw", "NIVON_GCS_BUCKET": "nivon-data-raw-2026",
       "CLOUD_RUN_EXECUTION": "nivon-coletor-abc12", "NIVON_REVISAO": "deadbeef"}
_TMP = tempfile.TemporaryDirectory(prefix="nivon-teste-coletor-")
CTX = Contexto("nivon-data", "nivon_raw", "nivon-data-raw-2026", Path(_TMP.name), 2026)


class Runner:
    def __init__(self, falhar=()):
        self.falhar, self.cmds = set(falhar), []

    def __call__(self, cmd, env, timeout, check, stdout=None):
        self.cmds.append((cmd, env))
        if cmd[2] in self.falhar:
            return subprocess.CompletedProcess(cmd, 2)
        saida = b'{"status":"RAW_CONAB_IMUTAVEL_GCS_COM_READBACK"}' if stdout else None
        return subprocess.CompletedProcess(cmd, 0, stdout=saida)


BOLETIM = ("mercado", "b3", "noticias", "clima", "clima_grade", "portos", "secex", "anp", "usda", "bcb", "cepea", "imea", "imea_boletim", "conab_boletim", "antt_boletim", "argentina", "brent_eia", "enso", "cftc", "antt_mdfe", "anec", "noticias_agricolas", "ana_telemetria", "porto_santos", "porto_paranagua", "conab_dados", "conab_logistico", "conab_armazens", "anp_biocombustiveis", "ibge_sidra", "abiove", "portwatch", "wasde", "ons_hidrologia")


class Fontes(unittest.TestCase):
    def test_fontes_do_coletor(self):
        self.assertEqual(set(FONTES), {"ptax", "antt_ferrovia", "conab", "fretes_informados", "historico_informado", *BOLETIM})

    def test_legados_substituidos_pelos_adaptadores(self):
        # selic/cepea/imea legados deram lugar aos adaptadores bcb/cepea/imea (séries do catálogo)
        self.assertNotIn("selic", FONTES)
        for n in ("cepea", "imea"):
            self.assertEqual(FONTES[n].etapas(CTX)[0][2], "nivon.carga.executar_fonte")

    def test_modulos_existem_no_repositorio(self):
        for f in FONTES.values():
            for cmd in f.etapas(CTX):
                mod = cmd[2]
                base = RAIZ / (mod.replace(".", "/") + ".py") if mod.startswith("scripts.") \
                    else RAIZ / "src" / (mod.replace(".", "/") + ".py")
                self.assertTrue(base.is_file(), mod)

    def test_conab_nunca_cria_tabela_e_antt_usa_ano_corrente(self):
        conab = [c for c in FONTES["conab"].etapas(CTX) if c[2] == "nivon.conab_gcp_schema"][0]
        self.assertNotIn("--aplicar", conab)
        antt = FONTES["antt_ferrovia"].etapas(CTX)[0]
        self.assertEqual(antt[antt.index("--inicio") + 1:antt.index("--fim") + 2],
                         ["2025", "--fim", "2026"])
        self.assertNotIn("--permitir-criar-tabela", antt)


    def test_conab_cria_pasta_raw_privada_antes_das_etapas(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = Contexto("nivon-data", "nivon_raw", "nivon-data-raw-2026", Path(tmp), 2026)
            etapas = FONTES["conab"].etapas(ctx)
            raw = Path(tmp) / "conab_raw"
            self.assertTrue(raw.is_dir() and not raw.is_symlink())
            self.assertEqual(stat.S_IMODE(raw.stat().st_mode), 0o700)
            self.assertIn(str(raw), etapas[1])  # --pasta-raw do conab_incremental
            os.chmod(raw, 0o755)  # pasta já existente com modo aberto volta a 0700
            FONTES["conab"].etapas(ctx)
            self.assertEqual(stat.S_IMODE(raw.stat().st_mode), 0o700)

    def test_conab_pasta_passa_na_verificacao_do_modulo(self):
        from nivon.conab_execucao_edicao import _privado
        with tempfile.TemporaryDirectory() as tmp:
            ctx = Contexto("nivon-data", "nivon_raw", "nivon-data-raw-2026", Path(tmp), 2026)
            FONTES["conab"].etapas(ctx)
            _privado(Path(tmp) / "conab_raw")  # não levanta ErroExecucaoConab

    def test_gates_de_carga_so_na_ptax(self):
        gates = {"NIVON_GCP_WRITE_APPROVED": "true", "NIVON_GCP_COST_REVIEWED": "true"}
        self.assertEqual(FONTES["ptax"].env, gates)
        for nome in ("antt_ferrovia", "conab", *BOLETIM):
            self.assertFalse(set(gates) & set(FONTES[nome].env), nome)


class Execucao(unittest.TestCase):
    def test_conab_com_readback_segue_ate_carga(self):
        runner = Runner()
        resultado = executar_fonte(FONTES["conab"], CTX, runner=runner)
        self.assertEqual(resultado["status"], "OK")
        self.assertEqual([cmd[2] for cmd, _ in runner.cmds], [
            "nivon.conab_gcp_schema", "nivon.conab_incremental", "nivon.conab_gcs_archive",
            "nivon.agro_bigquery_stage", "nivon.agro_bigquery_loader"])

    def test_para_na_primeira_etapa_com_falha(self):
        r = Runner(falhar={"nivon.conab_incremental"})
        out = executar_fonte(FONTES["conab"], CTX, runner=r)
        self.assertEqual(out["status"], "FALHA")
        self.assertEqual(out["etapa_falha"], "2:nivon.conab_incremental")
        self.assertEqual(len(r.cmds), 2)  # não arquiva nem carrega após a falha

    def test_timeout_vira_falha(self):
        def lento(cmd, env, timeout, check):
            raise subprocess.TimeoutExpired(cmd, timeout)
        out = executar_fonte(FONTES["ptax"], CTX, runner=lento)
        self.assertEqual((out["status"], out["codigo_saida"]), ("FALHA", 124))
        self.assertEqual(out["motivo"], "tempo esgotado")

    def test_causa_preserva_diagnostico(self):
        from nivon.carga.executar_fonte import _causa

        for mensagem in (
            "ESMIS: edição mais recente do WASDE (2026-12-10) sem XML",
            "ESMIS: nenhuma edição do Crop Progress com ZIP na lista",
            "falha ao baixar esmis: ConnectionResetError",
            "Crop Progress: ZIP sem prog_all_tables.csv",
        ):
            with self.subTest(mensagem=mensagem):
                self.assertEqual(_causa("ErroFonte: " + mensagem), mensagem)
        self.assertEqual(_causa("ErroFonte: " + "x" * 200), "x" * 160)
        self.assertEqual(_causa("RuntimeError: HTTP 403 TimeoutError privado"), "RuntimeError")
        self.assertEqual(_causa("3 registro(s) barrado(s): privado"),
                         "3 registros barrados pelo contrato")

    def test_causa_remove_conteudo_sensivel(self):
        from nivon.carga.executar_fonte import _causa

        for trecho in (
            "https://teste.invalid/privado?q=oculto", "Authorization: Basic privado",
            "Bearer privado", "token=privado", "KEY: privado", "api_key = privado",
            "token='valor privado' senha: privado", "'privado\\",
            "senha=privado", "secret=privado", "password=privado",
            "access_token=privado", "X-Api-Key: privado", "client_secret=privado",
            r"'valor com \'aspas\' privado'", '"valor privado"', "'privado truncado",
        ):
            with self.subTest(trecho=trecho):
                self.assertEqual(_causa("ErroFonte: falha\nna leitura " + trecho), "falha na leitura")

    def test_motivo_antt_ferrovia(self):
        from nivon import antt_gcp_pipeline as antt

        def rodar(cmd, **kwargs):
            erro = antt.ErroTransporte("catalogo CKAN invalido token=privado")
            with unittest.mock.patch("sys.argv", cmd[2:]), \
                    unittest.mock.patch.object(antt, "executar_pipeline", side_effect=erro):
                return subprocess.CompletedProcess(cmd, antt.main())

        out = executar_fonte(FONTES["antt_ferrovia"], CTX, runner=rodar)
        self.assertEqual((out["status"], out["codigo_saida"], out["motivo"]),
                         ("FALHA", 2, "catalogo CKAN invalido"))

    def test_antt_sem_motivo_mantem_etapa_e_codigo(self):
        def rodar(cmd, **kwargs):
            if vazio:
                Path(cmd[cmd.index("--arquivo-motivo") + 1]).touch()
            return subprocess.CompletedProcess(cmd, codigo)

        for codigo, vazio in ((2, False), (2, True), (75, True)):
            out = executar_fonte(FONTES["antt_ferrovia"], CTX, runner=rodar)
            self.assertEqual(out["status"], "FALHA")
            self.assertEqual(out["motivo"], f"1:nivon.antt_gcp_pipeline (código {codigo})")

    def test_motivo_adaptador_sem_alterar_log(self):
        from nivon.carga import executar_fonte as adaptador

        def rodar(cmd, env, **kwargs):
            with unittest.mock.patch.dict(os.environ, env), \
                    unittest.mock.patch.object(adaptador, "executar", return_value=resultado), \
                    unittest.mock.patch("builtins.print") as log:
                codigo = adaptador.main(cmd[3:])
                log.assert_called_once_with(json.dumps(resultado, ensure_ascii=False, default=str))
            return subprocess.CompletedProcess(cmd, codigo)

        for status in ("FALHA", "PARCIAL", "OK"):
            falhas = {"https://teste.invalid/?senha=oculta":
                      "ErroFonte: falha ao baixar x: HTTP 403\nAuthorization: Bearer privado",
                      "outra": "KeyError: corpo externo token=secreto"} if status != "OK" else {}
            resultado = {"status": status, "falhas": falhas, "registros": 1}
            out = executar_fonte(FONTES["bcb"], CTX, runner=rodar)
            self.assertEqual(out["status"], status)
            self.assertEqual(out["motivo"], "falha ao baixar x: HTTP 403 | KeyError" if falhas else None)

        falhas = {"a": "ErroFonte: tabela ausente", "b": "ErroFonte: tabela ausente"}
        falhas.update({str(i): f"ErroFonte: falha ao baixar x: HTTP {i}" for i in range(400, 480)})
        resultado = {"status": "PARCIAL", "falhas": falhas, "registros": 1}
        out = executar_fonte(FONTES["bcb"], CTX, runner=rodar)
        self.assertEqual(len(out["motivo"]), 500)
        self.assertTrue(out["motivo"].startswith("tabela ausente | falha ao baixar x: HTTP 400"))
        with unittest.mock.patch.object(Path, "write_text", side_effect=OSError):
            out = executar_fonte(FONTES["bcb"], CTX, runner=rodar)
        self.assertEqual(out["status"], "PARCIAL")
        self.assertEqual(out["motivo"], "1:nivon.carga.executar_fonte (código 75)")

    def test_parcial_sem_registro_e_falha(self):
        from nivon.carga import executar_fonte as adaptador
        r = {"status": "PARCIAL", "registros": 0, "falhas": {"zip": "ErroFonte: falha ao baixar zip: HTTP 403"}}

        def rodar(cmd, env, **kwargs):
            with unittest.mock.patch.dict(os.environ, env), \
                    unittest.mock.patch.object(adaptador, "executar", return_value=r):
                return subprocess.CompletedProcess(cmd, adaptador.main(cmd[3:]))
        out = executar_fonte(FONTES["bcb"], CTX, runner=rodar)
        self.assertEqual((out["status"], out["motivo"]), ("FALHA", "falha ao baixar zip: HTTP 403"))
        self.assertTrue(out["etapa_falha"])

    def test_excecao_fora_dos_pedidos_grava_motivo(self):
        from nivon.carga import executar_fonte as adaptador

        def rodar(cmd, env, **kwargs):
            with unittest.mock.patch.dict(os.environ, env), \
                    unittest.mock.patch.object(adaptador, "executar", side_effect=erro):
                try:
                    adaptador.main(cmd[3:])
                except type(erro):
                    return subprocess.CompletedProcess(cmd, 1)
            self.fail("a exceção deveria subir")
        for erro, motivo in ((adaptador.ErroFonte("credencial ausente token=privado"), "credencial ausente"),
                             (RuntimeError("corpo externo privado"), "RuntimeError")):
            out = executar_fonte(FONTES["bcb"], CTX, runner=rodar)
            self.assertEqual((out["status"], out["motivo"]), ("FALHA", motivo))

    def test_sem_resumo_so_etapa_e_codigo(self):
        out = executar_fonte(FONTES["bcb"], CTX, runner=Runner(["nivon.carga.executar_fonte"]))
        self.assertEqual(out["motivo"], "1:nivon.carga.executar_fonte (código 2)")

    def test_env_do_adaptador_so_tem_o_gate_do_boletim(self):
        r = Runner()
        executar_fonte(FONTES["imea"], CTX, runner=r)
        self.assertEqual(r.cmds[0][1]["NIVON_FONTES_BOLETIM_WRITE_APPROVED"], "true")
        self.assertNotIn("NIVON_AGRO_STAGING_BIGQUERY_APPROVED", r.cmds[0][1])


AGORA = datetime(2026, 10, 28, 17, 15, tzinfo=timezone.utc)


def sem_historico(projeto):
    return {}


class Main(unittest.TestCase):
    def setUp(self):
        self.registros = []

    def registrar(self, resultados, **kw):
        self.registros.append((resultados, kw))

    def todos(self):
        """Resultados de todas as gravações; cada gravação é de exatamente uma fonte."""
        for resultados, _ in self.registros:
            self.assertEqual(len(resultados), 1)
        return [r for resultados, _ in self.registros for r in resultados]

    def rodar(self, argv, env=ENV, runner=None, consultar=sem_historico):
        return main(argv, env=env, runner=runner or Runner(), registrar=self.registrar,
                    consultar_ultimas=consultar, agora=lambda: AGORA)

    def test_fail_closed_sem_habilitacao(self):
        r = Runner()
        self.assertEqual(main([], env={**ENV, "NIVON_COLETOR_HABILITADO": ""}, runner=r,
                              registrar=self.registrar), 3)
        self.assertEqual(r.cmds, [])

    def test_projeto_errado_nao_executa(self):
        r = Runner()
        self.assertEqual(main([], env={**ENV, "NIVON_BQ_PROJECT": "outro"}, runner=r,
                              registrar=self.registrar), 3)
        self.assertEqual(r.cmds, [])

    def test_falha_de_uma_fonte_nao_bloqueia_as_outras(self):
        r = Runner(falhar={"scripts.ptax_bcb_bigquery_direto"})
        code = self.rodar([], runner=r)
        self.assertEqual(code, 1)
        resultados, kw = self.todos(), self.registros[0][1]
        self.assertEqual([x["status"] for x in resultados], ["FALHA"] + ["OK"] * (len(FONTES) - 1))
        self.assertEqual(kw["execucao_id"], "nivon-coletor-abc12")
        self.assertEqual(kw["revisao"], "deadbeef")

    def test_tudo_ok_retorna_zero_e_subconjunto(self):
        self.assertEqual(self.rodar(["--fontes", "ptax,imea"]), 0)
        self.assertEqual([x["fonte"] for x in self.todos()], ["ptax", "imea"])

    def test_fontes_invalidas_ou_duplicadas(self):
        for f in ("inexistente", "ptax,ptax", ""):
            with self.subTest(f=f), self.assertRaises(SystemExit):
                self.rodar(["--fontes", f])

    def test_plano_nao_executa(self):
        r = Runner()
        self.assertEqual(main(["--plano"], env={}, runner=r, registrar=self.registrar), 0)
        self.assertEqual((r.cmds, self.registros), ([], []))


    def test_so_roda_fontes_vencidas(self):
        ultimas = {"ptax": AGORA - timedelta(hours=6, minutes=1),     # 11:14 -> vencida
                   "imea": AGORA - timedelta(hours=2),                # não vencida
                   "conab": AGORA - timedelta(hours=23),              # não vencida
                   "antt_ferrovia": AGORA - timedelta(days=8),        # vencida
                   "ana_telemetria": AGORA - timedelta(hours=1),      # não vencida
                   "cepea": AGORA - timedelta(hours=1),               # não vencida
                   "fretes_informados": AGORA - timedelta(hours=3),   # não vencida
                   "historico_informado": AGORA - timedelta(hours=3)}  # não vencida
        ultimas.update({n: AGORA for n in BOLETIM if n not in ultimas})  # acabaram de rodar
        r = Runner()
        self.assertEqual(self.rodar([], runner=r, consultar=lambda p: ultimas), 0)
        self.assertEqual([x["fonte"] for x in self.todos()], ["ptax", "antt_ferrovia"])
        self.assertEqual({c[0][2] for c in r.cmds},
                         {"scripts.ptax_bcb_bigquery_direto", "nivon.antt_gcp_pipeline"})

    def test_nada_vencido_nao_executa_nem_registra(self):
        ultimas = {n: AGORA for n in FONTES}
        r = Runner()
        self.assertEqual(self.rodar([], runner=r, consultar=lambda p: ultimas), 0)
        self.assertEqual((r.cmds, self.registros), ([], []))

    def test_consulta_falha_roda_todas(self):
        def quebrada(projeto):
            raise RuntimeError("BigQuery indisponível")
        self.assertEqual(self.rodar([], consultar=quebrada), 0)
        self.assertEqual(len(self.todos()), len(FONTES))

    def test_carga_historica_exige_fontes_e_ignora_intervalo(self):
        env = {**ENV, "NIVON_HISTORICO_DESDE": "2015-01-01"}
        with self.assertRaises(SystemExit):
            self.rodar([], env=env)
        ultimas = {n: AGORA for n in FONTES}
        self.assertEqual(self.rodar([], env={**env, "NIVON_COLETOR_FONTES": "secex,bcb"},
                                    consultar=lambda p: ultimas), 0)
        self.assertEqual(len(self.todos()), 2)  # as duas, mesmo coletadas "agora"

    def test_historico_nao_dispensa_coleta_operacional(self):
        env = {**ENV, "NIVON_HISTORICO_DESDE": "2023-01-01", "NIVON_COLETOR_FONTES": "anp"}
        self.assertEqual(self.rodar([], env=env), 0)
        ultimas = {r["fonte"]: AGORA for r in self.todos()}
        self.assertEqual(fontes_vencidas(["anp"], ultimas, AGORA), ["anp"])
        self.assertEqual(set(ultimas), {"historico:anp"})

    def test_forcar_ignora_intervalo(self):
        ultimas = {n: AGORA for n in FONTES}
        self.assertEqual(self.rodar(["--forcar"], consultar=lambda p: ultimas), 0)
        self.assertEqual(len(self.todos()), len(FONTES))

    def test_saude_gravada_por_fonte_antes_de_morrer_no_meio(self):
        # 3ª fonte derruba o processo (ex.: job morto): as duas primeiras já têm saúde gravada.
        class Morre(Runner):
            def __call__(self, cmd, env, timeout, check):
                if cmd[2] == "nivon.carga.executar_fonte" and "bcb" in cmd:
                    raise RuntimeError("job interrompido")
                return super().__call__(cmd, env, timeout, check)
        with self.assertRaises(RuntimeError):
            self.rodar(["--fontes", "ptax,imea,bcb"], runner=Morre())
        self.assertEqual([x["fonte"] for x in self.todos()], ["ptax", "imea"])
        self.assertTrue(all(x["status"] == "OK" for x in self.todos()))

    def test_timeout_da_terceira_registra_as_tres(self):
        def lento_na_bcb(cmd, env, timeout, check):
            if "bcb" in cmd:
                raise subprocess.TimeoutExpired(cmd, timeout)
            return subprocess.CompletedProcess(cmd, 0)
        self.assertEqual(self.rodar(["--fontes", "ptax,imea,bcb"], runner=lento_na_bcb), 1)
        self.assertEqual([(x["fonte"], x["status"], x["codigo_saida"]) for x in self.todos()],
                         [("ptax", "OK", 0), ("imea", "OK", 0), ("bcb", "FALHA", 124)])

    def test_falha_ao_gravar_saude_nao_bloqueia_as_outras(self):
        chamadas = []

        def registrar(resultados, **kw):
            chamadas.append([r["fonte"] for r in resultados])
            if resultados[0]["fonte"] == "ptax":
                raise RuntimeError("BigQuery indisponível: token=segredo")
        r = Runner()
        with unittest.mock.patch("builtins.print") as impresso:
            code = main(["--fontes", "ptax,imea"], env=ENV, runner=r, registrar=registrar,
                        consultar_ultimas=sem_historico, agora=lambda: AGORA)
        self.assertEqual(code, 1)  # todas as fontes OK, mas a saúde da ptax não foi gravada
        self.assertEqual(chamadas, [["ptax"], ["imea"]])
        self.assertIn("nivon.carga.executar_fonte", {c[0][2] for c in r.cmds})  # imea rodou
        saida = " ".join(str(a) for c in impresso.call_args_list for a in c.args)
        self.assertIn("SAUDE_NAO_REGISTRADA", saida)
        self.assertNotIn("segredo", saida)  # aviso só com o tipo do erro

    def test_reexecucao_registra_uma_vez_por_fonte(self):
        for _ in range(2):
            self.assertEqual(self.rodar(["--fontes", "ptax,imea"]), 0)
        self.assertEqual([x["fonte"] for x in self.todos()], ["ptax", "imea"] * 2)
        self.assertEqual({kw["execucao_id"] for _, kw in self.registros}, {"nivon-coletor-abc12"})


class Vencimento(unittest.TestCase):
    def test_intervalos_pedidos(self):
        self.assertEqual({n: f.intervalo for n, f in FONTES.items()},
                         {"ptax": timedelta(hours=6), "imea": timedelta(hours=24), "imea_boletim": timedelta(hours=24), "cepea": timedelta(hours=24),
                          "conab": timedelta(hours=24), "antt_ferrovia": timedelta(days=7),
                          "ana_telemetria": timedelta(hours=6), "bcb": timedelta(hours=6),
                          "conab_boletim": timedelta(hours=24), "antt_boletim": timedelta(days=7),
                          "argentina": timedelta(hours=24), "brent_eia": timedelta(hours=24), "enso": timedelta(hours=24), "cftc": timedelta(hours=24), "antt_mdfe": timedelta(hours=24), "fretes_informados": timedelta(hours=24), "historico_informado": timedelta(hours=24), "anec": timedelta(hours=24), "noticias_agricolas": timedelta(hours=1),
                          "porto_santos": timedelta(hours=24), "porto_paranagua": timedelta(hours=24),
                          "conab_dados": timedelta(hours=168), "conab_logistico": timedelta(hours=24), "conab_armazens": timedelta(hours=168),
                          "anp_biocombustiveis": timedelta(hours=168), "ibge_sidra": timedelta(hours=24),
                          "abiove": timedelta(hours=24), "portwatch": timedelta(hours=24), "wasde": timedelta(hours=24), "ons_hidrologia": timedelta(hours=24),
                          "mercado": timedelta(hours=5), "b3": timedelta(hours=5), "noticias": timedelta(hours=1),
                          "clima": timedelta(hours=12), "clima_grade": timedelta(hours=24), "portos": timedelta(hours=12),
                          "secex": timedelta(hours=24), "anp": timedelta(hours=24),
                          "usda": timedelta(hours=24)})

    def test_fretes_informados_so_le_o_bucket_com_gate(self):
        cmd = FONTES["fretes_informados"].etapas(CTX)
        self.assertEqual(len(cmd), 1)
        self.assertEqual(cmd[0][2], "nivon.carga.fretes_informados")
        self.assertEqual(cmd[0][-1], "--executar")
        self.assertEqual(FONTES["fretes_informados"].env, {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "true"})

    def test_historico_informado_so_le_o_bucket_com_gate(self):
        cmd = FONTES["historico_informado"].etapas(CTX)
        self.assertEqual([c[2] for c in cmd], ["nivon.carga.historico_informado"])
        self.assertEqual(cmd[0][-1], "--executar")
        self.assertEqual(FONTES["historico_informado"].env, {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "true"})

    def test_fontes_do_boletim_usam_executor_com_gate(self):
        for n in BOLETIM:
            cmd = FONTES[n].etapas(CTX)[0]
            self.assertEqual(cmd[2:5], ["nivon.carga.executar_fonte", "--fonte", n])
            self.assertEqual(cmd[-1], "--executar")
            self.assertEqual(FONTES[n].env, {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "true"})

    def test_folga_da_agenda_tres_vezes_ao_dia(self):
        # Execução anterior começou 11:15:40; a próxima checagem é 17:15:10.
        anterior = datetime(2026, 10, 28, 11, 15, 40, tzinfo=timezone.utc)
        agora = datetime(2026, 10, 28, 17, 15, 10, tzinfo=timezone.utc)
        self.assertEqual(fontes_vencidas(["ptax"], {"ptax": anterior}, agora), ["ptax"])
        self.assertEqual(fontes_vencidas(["ptax"], {"ptax": agora - timedelta(hours=5)}, agora), [])

    def test_sucesso_futuro_nao_suprime_coleta(self):
        futuro = AGORA + timedelta(days=1)
        self.assertEqual(fontes_vencidas(["ptax"], {"ptax": futuro}, AGORA), ["ptax"])

    def test_consulta_de_ultimas_limitada(self):
        class Cfg:
            def __init__(self, maximum_bytes_billed):
                self.limite = maximum_bytes_billed

        class SDK:
            QueryJobConfig = Cfg

        class Cliente:
            def query(self, sql, job_config):
                self.sql, self.cfg = sql, job_config
                return type("J", (), {"result": lambda _: [{"fonte": "ptax", "ultima": AGORA}]})()

        c = Cliente()
        self.assertEqual(ultimas_execucoes_ok("nivon-data", cliente=c, sdk=SDK), {"ptax": AGORA})
        self.assertIn("status = 'OK'", c.sql)
        self.assertIn("INTERVAL 8 DAY", c.sql)
        self.assertIn("inicio <= CURRENT_TIMESTAMP()", c.sql)
        self.assertLessEqual(c.cfg.limite, 100_000_000)


class Saude(unittest.TestCase):
    def test_merge_parametrizado_por_execucao_e_fonte(self):
        class Job:
            def result(self):
                return []

        class Cliente:
            def __init__(self):
                self.chamadas = []

            def query(self, sql, job_config):
                self.chamadas.append((sql, job_config))
                return Job()

        class SDK:
            class ScalarQueryParameter:
                def __init__(self, nome, tipo, valor):
                    self.nome, self.tipo, self.valor = nome, tipo, valor

            class QueryJobConfig:
                def __init__(self, query_parameters, maximum_bytes_billed):
                    self.params = {p.nome: p.valor for p in query_parameters}
                    self.limite = maximum_bytes_billed

        agora = datetime(2026, 10, 28, 12, tzinfo=timezone.utc).isoformat()
        res = [{"fonte": "ptax", "status": "OK", "etapa_falha": None, "codigo_saida": 0,
                "inicio": agora, "fim": agora, "duracao_s": 1.0}]
        c = Cliente()
        self.assertEqual(registrar_saude(res, execucao_id="e1", revisao="r", projeto="nivon-data",
                                         cliente=c, sdk=SDK), 1)
        sql, cfg = c.chamadas[0]
        self.assertIn("MERGE `nivon-data.nivon_core.saude_fontes`", sql)
        self.assertIn("ON T.execucao_id = S.execucao_id AND T.fonte = S.fonte", sql)
        self.assertNotIn("ptax", sql)  # valores só por parâmetro
        self.assertEqual(cfg.params["fonte"], "ptax")
        self.assertIsNone(cfg.params["motivo"])
        self.assertEqual(sql.count("@motivo"), 2)
        res[0].update(status="FALHA", codigo_saida=1, motivo="HTTP 403")
        with unittest.mock.patch.object(c, "query", side_effect=[ValueError("coluna motivo ausente"), Job()]) as consulta:
            registrar_saude(res, execucao_id="e1", revisao="r", projeto="nivon-data", cliente=c, sdk=SDK)
        primeira, segunda = consulta.call_args_list
        self.assertEqual(primeira.kwargs["job_config"].params["motivo"], "HTTP 403")
        self.assertNotIn("motivo", segunda.args[0])
        self.assertNotIn("motivo", segunda.kwargs["job_config"].params)
        self.assertEqual(segunda.kwargs["job_config"].params["status"], "FALHA")
        self.assertLessEqual(cfg.limite, 100_000_000)


class Artefatos(unittest.TestCase):
    def test_dockerfile_nao_root_e_entrypoint(self):
        t = (RAIZ / "infra/google_cloud/Dockerfile.coletor").read_text()
        self.assertIn("USER 65532:65532", t)
        self.assertIn("COPY scripts ./scripts", t)
        self.assertIn('"nivon.carga.coletor"', t)
        self.assertIn("fonts-dejavu-core fonts-lato", t)  # PDF do boletim: Lato com DejaVu de reserva

    def test_deploy_privado_sem_iam_amplo(self):
        t = (RAIZ / "scripts/deploy_coletor_job.sh").read_text()
        for proibido in ("allUsers", "allAuthenticatedUsers", "roles/owner", "roles/editor",
                         "projects add-iam-policy-binding"):
            self.assertNotIn(proibido, t)
        self.assertIn("NIVON_COLETOR_HABILITADO=true", t)
        self.assertIn("TABELA_SAUDE_AUSENTE", t)
        self.assertIn("motivo STRING", (RAIZ / "database/bigquery/nivon_saude_fontes.sql").read_text())
        self.assertLess(t.index("ADD COLUMN IF NOT EXISTS motivo STRING"), t.index("gcloud run jobs deploy"))
        self.assertIn('CRON="${NIVON_COLETOR_CRON:-15 6,8,9,17,23 * * *}"', t)
        # credencial só por Secret Manager, nunca em --set-env-vars
        self.assertIn("--set-secrets=", t)
        self.assertNotIn("--clear-secrets", t)  # nunca apaga segredos já montados no job
        env_linha = [l for l in t.splitlines() if "--set-env-vars" in l][0]
        self.assertNotIn("SENHA", env_linha)

    def test_agenda_termina_antes_do_boletim(self):
        # Boletim às 07:30 Brasília (10:30 UTC): ao menos uma execução até 09:30 UTC.
        t = (RAIZ / "scripts/deploy_coletor_job.sh").read_text()
        cron = t.split('NIVON_COLETOR_CRON:-')[1].split('}')[0].split()
        minuto, horas = int(cron[0]), [int(h) for h in cron[1].split(",")]
        self.assertTrue(any(h * 60 + minuto <= 9 * 60 + 30 for h in horas))

    def test_preparacao_minima_e_idempotente(self):
        t = (RAIZ / "scripts/preparar_coletor_gcp.sh").read_text()
        self.assertIn("set -euo pipefail", t)
        for proibido in ("allUsers", "allAuthenticatedUsers", "roles/owner", "roles/editor"):
            self.assertNotIn(proibido, t)
        papeis_projeto = [l.split("--role=")[1].split()[0] for l in t.splitlines()
                          if "--role=" in l and "projects add-iam-policy-binding" in
                          t.splitlines()[t.splitlines().index(l) - 1]]
        self.assertEqual(sorted(papeis_projeto), ["roles/bigquery.jobUser", "roles/logging.logWriter"])
        self.assertIn("DATASETS=(nivon_core nivon_raw)", t)
        self.assertIn('"keepCount": 3', t)
        for recurso in ("repositories describe", "service-accounts describe"):
            self.assertIn(recurso, t)  # consulta antes de criar
        self.assertIn("run.googleapis.com cloudbuild.googleapis.com", t)
        self.assertIn("cloudscheduler.googleapis.com bigquery.googleapis.com", t)
        self.assertIn("bash scripts/deploy_coletor_job.sh", t)
        # datasets ausentes (ex.: nivon_core) criados na localização lida do nivon_raw
        self.assertIn('bq show --format=json "$P:nivon_raw"', t)
        self.assertIn('bq mk --dataset --location="$LOCAL_BQ"', t)
        self.assertIn('bq query --project_id="$P" --location="$LOCAL_BQ"', t)
        self.assertLess(t.index("bq mk --dataset"), t.index("roles/bigquery.dataEditor"))
        self.assertNotIn("bq add-iam-policy-binding", t)
        self.assertIn("GRANT \\`roles/bigquery.dataEditor\\` ON SCHEMA", t)
        for sql, tabela in (("database/bigquery/nivon_saude_fontes.sql", "nivon_core.saude_fontes"),
                            ("database/bigquery/nivon_ptax_schema.sql", "nivon_core.ptax_quotes"),
                            ("sql/bigquery/002_agro_fontes_staging.sql", "nivon_raw.agro_fonte_stage")):
            self.assertIn(f"criar_tabela {sql} {tabela}", t)
            self.assertTrue((RAIZ / sql).is_file(), sql)

    def test_fontes_fica_vazio_para_a_f2(self):
        self.assertEqual((RAIZ / "src/nivon/fontes/__init__.py").read_text(), "")


if __name__ == "__main__":
    unittest.main()
