"""Contrato de delegação local. CLI simulada e repositório temporário."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/delegar_codex.sh"


class Delegacao(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.repo = self.raiz / "repo"
        self.repo.mkdir()
        self.log = self.raiz / "exec"
        self.env = dict(HOME=str(self.raiz), PATH=f"{self.raiz}:/usr/bin:/bin",
                        LOG=str(self.log), GIT_CONFIG_NOSYSTEM="1")
        cli = self.raiz / "codex"
        cli.write_text("""#!/bin/sh
if [ "$1 $2" = "login status" ]; then exit "${LOGIN:-0}"; fi
echo "$@" >>"$LOG"
cat >>"$LOG"
echo "${RESPOSTA:-NIVON_OK}"
exit "${RESULTADO:-0}"
""")
        cli.chmod(0o700)
        for nome in ("CLAUDE.md", "AGENTS.md"):
            (self.repo / nome).touch()
        for args in (["init", "-q", "-b", "codex/366-teste"], ["add", "."],
                     ["-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "base"]):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True)

    def chamar(self, *args, escopo="teste", **env):
        return subprocess.run(["bash", str(SCRIPT), *args], input=escopo, capture_output=True,
                              timeout=8, text=True, cwd=self.repo, env={**self.env, **env})

    def test_preflight_exige_resposta_e_codigo(self):
        self.assertEqual(self.chamar("--teste").returncode, 0)
        self.assertIn("-s read-only", self.log.read_text())
        self.assertNotEqual(self.chamar("--teste", RESPOSTA="incerto").returncode, 0)
        self.assertNotEqual(self.chamar("--teste", RESULTADO="4").returncode, 0)

    def test_rejeita_sem_execucao(self):
        for args, opcoes in [(("366", "low"), dict(LOGIN="1")), (("367", "low"), {}),
                             (("366", "high"), {}), (("366", "medium"), dict(escopo="  "))]:
            self.assertNotEqual(self.chamar(*args, **opcoes).returncode, 0)
        (self.repo / "pendente").touch()
        self.assertNotEqual(self.chamar("366", "low").returncode, 0)
        self.assertFalse(self.log.exists())

    def test_escopo_literal_e_codigo_do_executor(self):
        for nivel in ("low", "medium"):
            r = self.chamar("366", nivel, escopo="texto $HOME", RESULTADO="7")
            self.assertEqual(r.returncode, 7)
            log = self.log.read_text()
            self.assertIn("texto $HOME", log)
            self.assertIn("-s workspace-write", log)
            self.assertIn(f'model_reasoning_effort="{nivel}"', log)

    def test_nao_repete_delegacao_ativa(self):
        import fcntl
        with (self.repo / ".git/nivon-delegar.lock").open("a") as trava:
            fcntl.flock(trava, fcntl.LOCK_EX)
            r = self.chamar("366", "medium")
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse(self.log.exists())
        self.assertEqual(self.chamar("366", "medium").returncode, 0)
