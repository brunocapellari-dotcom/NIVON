"""Política global dos workflows do GitHub Actions (Relatório de Alinhamento, 03/12/2026).

Produção roda no Cloud Run Job + Cloud Scheduler; o GitHub fica com CI e verificações.
Estas regras valem para TODO workflow do repositório, inclusive os que vierem depois.
"""
from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
WF_DIR = ROOT / ".github" / "workflows"
WIF = (ROOT / "scripts/verificar_wif_github.sh").read_text(encoding="utf-8")
LIMITE_WORKFLOWS = 6
LIMITE_VARIAVEIS = 8


def _workflows():
    return sorted(WF_DIR.glob("*.yml")) + sorted(WF_DIR.glob("*.yaml"))


def _gatilhos(dados):
    on = dados.get(True, dados.get("on"))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {k: None for k in on}
    return on or {}


class PoliticaWorkflows(unittest.TestCase):
    def test_no_maximo_seis_workflows(self):
        self.assertLessEqual(len(_workflows()), LIMITE_WORKFLOWS, [p.name for p in _workflows()])

    def test_no_maximo_oito_variaveis(self):
        nomes = set()
        for p in _workflows():
            nomes |= set(re.findall(r"vars\.([A-Z0-9_]+)", p.read_text(encoding="utf-8")))
        self.assertLessEqual(len(nomes), LIMITE_VARIAVEIS, sorted(nomes))

    def test_permissao_raiz_somente_leitura(self):
        for p in _workflows():
            with self.subTest(workflow=p.name):
                dados = yaml.safe_load(p.read_text(encoding="utf-8"))
                self.assertEqual(dados.get("permissions"), {"contents": "read"})

    def test_sem_gatilhos_perigosos(self):
        for p in _workflows():
            with self.subTest(workflow=p.name):
                gat = _gatilhos(yaml.safe_load(p.read_text(encoding="utf-8")))
                for proibido in ("pull_request_target", "workflow_run", "repository_dispatch"):
                    self.assertNotIn(proibido, gat)

    def test_oidc_nunca_em_pull_request(self):
        for p in _workflows():
            dados = yaml.safe_load(p.read_text(encoding="utf-8"))
            for nome, job in (dados.get("jobs") or {}).items():
                perms = job.get("permissions") or {}
                if perms.get("id-token") != "write":
                    continue
                with self.subTest(workflow=p.name, job=nome):
                    cond = str(job.get("if", ""))
                    self.assertIn("refs/heads/main", cond)
                    self.assertTrue("!= 'pull_request'" in cond or
                                    "== 'workflow_dispatch'" in cond or
                                    "== 'schedule'" in cond, cond)

    def test_checkout_sem_credencial_persistida(self):
        for p in _workflows():
            texto = p.read_text(encoding="utf-8")
            with self.subTest(workflow=p.name):
                for bloco in texto.split("uses: actions/checkout@")[1:]:
                    self.assertIn("persist-credentials: false", bloco.split("- ", 1)[0] + bloco[:200])

    def test_actions_de_terceiros_fixadas_por_sha(self):
        for p in _workflows():
            for ref in re.findall(r"uses:\s*([\w.-]+/[\w./-]+)@(\S+)", p.read_text(encoding="utf-8")):
                if ref[0].startswith(("actions/", "google-github-actions/")):
                    continue
                with self.subTest(workflow=p.name, action=ref[0]):
                    self.assertRegex(ref[1], r"^[0-9a-f]{40}$")

    def test_sem_vazamento_de_segredo(self):
        for p in _workflows():
            texto = p.read_text(encoding="utf-8")
            with self.subTest(workflow=p.name):
                for proibido in ("set -x", "printenv", "echo $", "${{ secrets.GITHUB_TOKEN }}"):
                    self.assertNotIn(proibido, texto)
                if "secrets." in texto:
                    self.assertNotIn("actions/upload-artifact", texto)


class PoliticaWIF(unittest.TestCase):
    """Mesmas exigências do antigo bootstrap: WIF restrito a repositório + main, sem criação."""

    def test_wif_restringe_repo_e_main(self):
        self.assertIn('PROVIDER="github-actions"', WIF)
        self.assertIn('SA_NAME="nivon-coletor-de-dados"', WIF)
        self.assertIn("NIVON_GCP_PROVIDER=$WIF_NAME", WIF)
        self.assertIn("assertion.repository", WIF)
        self.assertIn("assertion.ref", WIF)
        self.assertIn("refs/heads/main", WIF)
        self.assertIn("PROVEDOR_EXISTENTE_SEM_ESCOPO_VERIFICAVEL", WIF)

    def test_wif_somente_leitura(self):
        for proibido in ("providers create-oidc", "service-accounts create", "iam.workloadIdentityUser",
                         "add-iam-policy-binding", "services enable", " update", " create "):
            self.assertNotIn(proibido, WIF)


if __name__ == "__main__":
    unittest.main()
