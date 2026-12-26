"""Auditoria offline com histórico Git e evento de PR inventados."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


AUDITOR = Path(__file__).resolve().parents[1] / "scripts/auditar_pr.py"


class AuditorPR(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.repo = self.raiz / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.escrever("src/antigo.py", "vercel\nroles/exemplo\n")
        self.escrever("antigo.csv", "a\n")
        self.base = self.versao()

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Teste", "-c", "user.email=t@example.invalid", *args],
            cwd=self.repo, text=True,
        ).strip()

    def escrever(self, nome, texto):
        caminho = self.repo / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")

    def versao(self, *pais):
        self.git("add", "-A", "-f")
        return self.git("commit-tree", self.git("write-tree"), *pais, "-m", "teste")

    def auditar(self, codigo, corpo="Frente: F5", labels=(), resumo=True):
        evento = self.raiz / "evento.json"
        pr = {"body": corpo, "labels": [{"name": nome} for nome in labels]}
        evento.write_text(json.dumps({"pull_request": pr}), encoding="utf-8")
        env = dict(os.environ, BASE_SHA=self.base, HEAD_SHA=self.versao("-p", self.base),
                   GITHUB_EVENT_PATH=str(evento))
        saida = self.raiz / "resumo"
        if resumo:
            saida.write_text("", encoding="utf-8")
            env["GITHUB_STEP_SUMMARY"] = str(saida)
        else:
            env.pop("GITHUB_STEP_SUMMARY", None)
        resultado = subprocess.run(
            [sys.executable, str(AUDITOR)], cwd=self.repo, env=env, text=True,
            capture_output=True,
        )
        self.assertEqual(resultado.returncode, codigo, resultado.stderr + resultado.stdout)
        if resumo:
            self.assertEqual(saida.read_text(encoding="utf-8"), resultado.stdout)
        if codigo:
            self.assertIn("BLOQUEIO", resultado.stdout)
        else:
            self.assertEqual(resultado.stdout.count("PASS"), 5)
        return resultado.stdout

    def test_frente(self):
        modelo = "- Frente: `F1 / F2 / F3 / F4 / F5`"
        self.auditar(0, modelo, ["agente:codex", "frente:F3"], resumo=False)
        self.auditar(0, "Descrição\r\n- Frente: `F2`\r\n")
        for corpo, labels in [(modelo, []), (None, ["frente:F6"]),
                              ("", ["frente:F1", "frente:F2"]),
                              ("Frente: F1\nFrente: F4", [])]:
            with self.subTest(corpo=corpo):
                self.assertIn("Frente | BLOQUEIO", self.auditar(1, corpo, labels))

    def test_so_adicoes_e_excecoes(self):
        self.escrever("src/antigo.py", "pass\n")
        for nome in ("docs/guia.md", "scripts/auditar_pr.py", "tests/test_auditar_pr.py"):
            self.escrever(nome, "vercel roles/exemplo\n")
        self.escrever("tests/fixtures/dados.csv", "b\n")
        self.escrever("antigo.csv", "b\n")
        self.auditar(0)

    def test_vercel_em_linha_com_mais_e_caminho_especial(self):
        self.escrever("config/a|b\n[novo](link)", "++ VeRcEl texto-privado")
        tabela = self.auditar(1)
        self.assertIn("Vercel | BLOQUEIO", tabela)
        self.assertIn("config/", tabela)
        self.assertNotIn("texto-privado", tabela)
        self.assertNotIn("a|b", tabela)
        self.assertNotIn("[novo](link)", tabela)

    def test_iam(self):
        for i, termo in enumerate(("add-iam-policy-binding", "remove-iam-policy-binding",
                                   "set-iam-policy", "setIamPolicy", "--member=", "roles/")):
            self.escrever(f"infra/{i}", termo)
        tabela = self.auditar(1)
        self.assertIn("IAM | BLOQUEIO", tabela)
        self.assertIn("revisão explícita do Bruno", tabela)
        for i in range(6):
            self.assertIn(f"infra/{i}", tabela)

    def test_fonte_nova_e_modificada_exigem_testes(self):
        self.escrever("src/novo.py", "pass")
        self.escrever("src/antigo.py", "pass")
        tabela = self.auditar(1)
        for trecho in ("src/novo.py", "src/antigo.py", "teste sintético não comprova produção"):
            self.assertIn(trecho, tabela)
        self.escrever("tests/test_novo.py", "pass")
        self.auditar(0)

    def test_dados_adicionados_inclusive_em_docs(self):
        extensoes = "xlsx xls csv parquet PDF zip sqlite db".split()
        for ext in extensoes:
            self.escrever(f"docs/dados.{ext}", "inventado")
        tabela = self.auditar(1)
        for ext in extensoes:
            self.assertIn(f"docs/dados.{ext}", tabela)
