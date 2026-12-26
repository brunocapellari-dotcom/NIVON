"""Manutenção de branches em um origin local descartável."""

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from unittest.mock import patch

from scripts import organizar_github as org

AGORA = 1_800_000_000
LIMITE = AGORA - 14 * 86400


def git(*args, **kwargs):
    return subprocess.check_output(["git", *args], text=True, **kwargs).strip()


class TestConsultaPRs(unittest.TestCase):
    def test_inclui_todas_as_paginas(self):
        dados = b'[[{"head":{"ref":"primeira"}}],[{"head":{"ref":"outra"}}]]'
        with patch.object(subprocess, "check_output", return_value=dados) as consulta:
            self.assertEqual(org.branches_com_pr(), {"primeira", "outra"})
        self.assertIn("--paginate", consulta.call_args.args[0])


class TestOrganizarGithub(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(pasta))
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull))
        git("init", "-q", "-b", "main")
        git("init", "-q", "--bare", "-b", "main", "remoto.git")
        git("remote", "add", "origin", os.path.abspath("remoto.git"))
        self.arvore = git("mktree", input="")
        self.raiz = self.commit("raiz", LIMITE - 10)
        self.feat = self.commit("feat", LIMITE - 5, self.raiz)
        self.antiga = self.commit("antiga", LIMITE - 1, self.raiz)
        self.ref("main", self.raiz)
        self.ref(org.BASES[1], self.commit("base", AGORA, self.feat))
        self.ref("integrada-main", self.raiz)
        self.ref("integrada-feat", self.feat)
        self.ref("com-pr", self.feat)
        self.ref("dev/antiga", self.antiga)
        self.ref("limite", self.commit("limite", LIMITE, self.raiz))
        self.enterContext(patch.object(org.time, "time", return_value=AGORA))
        self.prs = self.enterContext(patch.object(org, "branches_com_pr", return_value={"com-pr"}))

    def commit(self, nome, data, *pais):
        env = dict(os.environ, GIT_AUTHOR_DATE=f"{data} +0000", GIT_COMMITTER_DATE=f"{data} +0000")
        return git("-c", "user.name=Teste", "-c", "user.email=teste@example.org",
                   "commit-tree", self.arvore, "-m", nome, *(["-p", *pais] if pais else []), env=env)

    def ref(self, nome, sha, tipo="heads"):
        git("push", "-q", "origin", f"{sha}:refs/{tipo}/{nome}")

    def executar(self, simular=False):
        with redirect_stdout(io.StringIO()) as saida:
            org.organizar(simular)
        return saida.getvalue()

    def test_simulacao_manutencao_e_repeticao(self):
        antes = git("ls-remote", "origin")
        previa = self.executar(True)
        self.assertEqual(antes, git("ls-remote", "origin"))
        self.assertIn("Apagadas (2): integrada-feat, integrada-main", previa)
        self.assertIn("Arquivadas (1): dev/antiga", previa)
        self.assertEqual(previa.replace("Simulação", "Resumo"), self.executar())
        depois = git("ls-remote", "--refs", "origin")
        refs = {ref: sha for sha, ref in (linha.split() for linha in depois.splitlines())}
        self.assertEqual(set(refs), {f"refs/heads/{nome}" for nome in (*org.BASES, "com-pr", "limite")}
                         | {"refs/tags/arquivo/dev/antiga"})
        self.assertEqual(refs["refs/tags/arquivo/dev/antiga"], self.antiga)
        self.executar()
        self.assertEqual(depois, git("ls-remote", "--refs", "origin"))

    def test_tag_divergente_preserva_branch_e_tag(self):
        self.ref("arquivo/dev/antiga", self.raiz, "tags")
        with self.assertRaisesRegex(RuntimeError, "dev/antiga"):
            self.executar()
        self.assertEqual(git("ls-remote", "origin", "refs/heads/dev/antiga").split()[0], self.antiga)
        self.assertEqual(git("ls-remote", "origin", "refs/tags/arquivo/dev/antiga").split()[0], self.raiz)

    def test_retomada_com_tag_confirmada(self):
        self.ref("arquivo/dev/antiga", self.antiga, "tags")
        self.executar()
        self.assertFalse(git("ls-remote", "origin", "refs/heads/dev/antiga"))

    def test_atualizacao_concorrente_impede_exclusao(self):
        def atualizar():
            self.ref("integrada-main", self.antiga)
            return {"com-pr"}

        self.prs.side_effect = atualizar
        with self.assertRaisesRegex(RuntimeError, "integrada-main"):
            self.executar()
        self.assertEqual(git("ls-remote", "origin", "refs/heads/integrada-main").split()[0], self.antiga)

    def test_falha_ao_listar_prs_interrompe_antes_de_escrever(self):
        antes = git("ls-remote", "origin")
        self.prs.side_effect = subprocess.CalledProcessError(1, "gh")
        with self.assertRaises(subprocess.CalledProcessError):
            self.executar()
        self.assertEqual(antes, git("ls-remote", "origin"))


if __name__ == "__main__":
    unittest.main()
