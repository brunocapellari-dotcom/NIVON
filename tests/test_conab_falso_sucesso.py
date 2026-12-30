import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from nivon.carga.coletor import executar_fonte
from nivon.carga.registro_fontes import Contexto, FONTES
from nivon.conab_gcs_archive import ErroArquivoConabGCS, preparar_lote
from nivon.conab_incremental import atualizar_conab_lote
from nivon.conab_quarentena_real import _SCHEMA as ESQUEMA_QUARENTENA
from nivon.conab_indice_progresso import ErroIndiceConab, extrair_edicoes_indice, INDICE

PAGINA_SEM_SEMANAS = b'''<html><head><title>Conab</title></head>
<body><h1>Conab - Acompanhamento de safra</h1>
<p>Pagina sem nenhum link de acompanhamento semanal.</p></body></html>'''


class TestFalsoSucessoConab(unittest.TestCase):
    def test_indice_sem_nenhuma_semana_nao_e_sucesso(self):
        with self.assertRaises(ErroIndiceConab):
            extrair_edicoes_indice(PAGINA_SEM_SEMANAS, origem=INDICE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = Contexto("p", "d", "bucket-teste", Path(tmp.name), 2026)
        self.banco = self.ctx.trabalho / "conab.sqlite"
        self.raw = self.ctx.trabalho / "conab_raw"
        self.etapas = []

    def rodar(self, pagina, *, anexo=False):
        def runner(cmd, **kwargs):
            modulo = cmd[2]
            self.etapas.append(modulo)
            saida = None
            try:
                if modulo == "nivon.conab_incremental":
                    atualizar_conab_lote(banco=self.banco, raw_dir=self.raw, executar=True,
                        direitos_consulta=True, direitos_coleta=True, direitos_armazenamento=True,
                        buscar_indice=lambda **kw: extrair_edicoes_indice(pagina) if pagina is not None
                        else {"edicoes_candidatas": []})
                    if pagina is None:
                        self.historico(anexo)
                elif modulo == "nivon.conab_gcs_archive":
                    plano = preparar_lote(banco=self.banco, raw_dir=self.raw, bucket=self.ctx.bucket)
                    self.assertEqual(plano["ultimo_ok"], "2026-10-16")
                    saida = json.dumps(plano).encode()
            except (ErroIndiceConab, ErroArquivoConabGCS):
                return subprocess.CompletedProcess(cmd, 1)
            return subprocess.CompletedProcess(cmd, 0, stdout=saida)

        return executar_fonte(FONTES["conab"], self.ctx, runner=runner)

    def historico(self, anexo):
        semana = INDICE + "/acompanhamento-das-lavouras-12-10-a-18-10-26"
        base = semana + "/plantio-e-colheita-10-10-a-16-10"
        coleta = "2026-10-20T12:00:00+00:00"
        with closing(sqlite3.connect(self.banco)) as db, db:
            db.executescript(ESQUEMA_QUARENTENA)
            db.execute("""INSERT INTO conab_real_edicoes_quarentena VALUES
                       (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       ("CONAB_PROG_2026_10_18", "b" * 64, semana, base + "/@@download/file",
                        "2026-10-19", "2026-10-16", coleta, 1, "teste",
                        "QUARENTENA_DADO_REAL_NAO_HOMOLOGADO"))
            db.execute("INSERT INTO conab_semanas_descobertas VALUES (?,?,?,?,?)",
                       (semana, "Conab", "12/10 a 18/10/26", coleta, coleta))
            if anexo:
                db.execute("INSERT INTO conab_anexos_resolvidos VALUES (?,?,?,?,?,?,?)",
                           (semana, base + "/view", base + "/@@download/file", "2026-10-19",
                            "a" * 64, coleta, "LINK_XLSX_DESCOBERTO_NAO_BAIXADO"))

    def test_indice_invalido_para_antes_do_arquivo(self):
        for pagina in (b"", b"<html>Access denied</html>", PAGINA_SEM_SEMANAS):
            with self.subTest(pagina=pagina):
                self.etapas.clear()
                resultado = self.rodar(pagina)
                self.assertEqual(resultado["status"], "FALHA")
                self.assertEqual(self.etapas, ["nivon.conab_gcp_schema", "nivon.conab_incremental"])

    def test_semana_antiga_sem_novidade_dispensa_carga(self):
        self.assertEqual(self.rodar(None)["status"], "OK")
        self.assertEqual(self.etapas, ["nivon.conab_gcp_schema", "nivon.conab_incremental",
                                       "nivon.conab_gcs_archive"])

    def test_anexo_resolvido_sem_arquivo_impede_carga(self):
        resultado = self.rodar(None, anexo=True)
        self.assertEqual(resultado["status"], "FALHA")
        self.assertEqual(resultado["etapa_falha"], "3:nivon.conab_gcs_archive")
        self.assertEqual(len(self.etapas), 3)
