import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import yaml

RAIZ = Path(__file__).resolve().parents[1]
FLUXO = yaml.safe_load((RAIZ / ".github/workflows/publicar.yml").read_text())
POOL = "projects/123/locations/global/workloadIdentityPools/nivon-github"
REPO = "brunocapellari-dotcom/NIVON"
CONTA = "nivon-publicador@nivon-data.iam.gserviceaccount.com"


class Publicar(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.env = dict(os.environ, PATH=f"{self.raiz}:/usr/bin:/bin", REFERENCIA="refs/heads/main",
                        GITHUB_STEP_SUMMARY=str(self.raiz / "resumo"),
                        API=json.dumps({"protection_rules": [
                            {"type": "required_reviewers", "reviewers": [{"type": "User"}]}]}))
        self.falso("curl", 'printf "%s" "$API"; exit "${ERRO_API:-0}"')
        self.falso("git", 'if [[ $1 == rev-parse ]]; then echo 123456789abcdef; fi')
        self.falso("docker", 'if [[ $1 == build ]]; then cat >/dev/null; fi')
        self.falso("gcloud", '''
case "$*" in
  "run jobs describe "*)
    rev=aaaaaaaaaaaa
    cmd='[]'
    if [[ $4 == nivon-boletim ]]; then rev=bbbbbbbbbbbb; cmd='["python"]'; fi
    printf '{"spec":{"template":{"spec":{"template":{"spec":{"containers":[{"image":"repo/%s:antiga","command":%s,"env":[{"name":"NIVON_REVISAO","value":"%s"},{"value":"PRIVADO"}]}]}}}}}}' "$4" "$cmd" "$rev";;
  "config get-value project") echo nivon-data;;
  "projects describe "*) echo 123;;
  "iam workload-identity-pools describe "*) echo "$POOL";;
  "iam workload-identity-pools providers describe "*) echo "$PROVEDOR";;
  "iam service-accounts list "*) echo "$EXISTENTE";;
  "run jobs execute "*|"run jobs update "*|"auth "*) echo PRIVADO >&2;;
esac''')

    def falso(self, nome, corpo):
        arq = self.raiz / nome
        arq.write_text('''#!/bin/bash
echo "$*" >> chamadas
if [[ $* == *"${FALHA:-nenhuma}"* || $* == *"${OUTRA:-nenhuma}"* ]]; then exit 9; fi
''' + corpo)
        arq.chmod(0o755)

    def rodar(self, *args, **env):
        (self.raiz / "chamadas").write_text("")
        (self.raiz / "resumo").write_text("")
        r = subprocess.run(["bash", *args], cwd=self.raiz, env=self.env | env,
                           capture_output=True, text=True)
        self.chamadas = (self.raiz / "chamadas").read_text()
        self.resumo = (self.raiz / "resumo").read_text()
        self.assertNotIn("PRIVADO", r.stdout + r.stderr + self.resumo)
        return r.returncode

    def test_politica(self):
        self.assertEqual(FLUXO[True], {"workflow_dispatch": None})
        self.assertEqual(FLUXO["permissions"], {"contents": "read"})
        self.assertIs(FLUXO["concurrency"]["cancel-in-progress"], False)
        jobs = FLUXO["jobs"]
        self.assertEqual(set(jobs), {"guarda", "publicar"})
        self.assertNotIn("permissions", jobs["guarda"])
        job = jobs["publicar"]
        self.assertEqual(job["needs"], "guarda")
        self.assertEqual(job["environment"], "producao")
        self.assertEqual(job["permissions"], {"contents": "read", "id-token": "write"})
        self.assertEqual(job["if"], "github.ref == 'refs/heads/main' && github.event_name == 'workflow_dispatch'")
        checkout, auth, script = job["steps"]
        for passo in (checkout, auth):
            self.assertRegex(passo["uses"], r"@[a-f0-9]{40}$")
        self.assertEqual(checkout["with"], {"ref": "feat/refatoracao-arquitetura-nivon",
                                           "persist-credentials": False})
        self.assertEqual(auth["with"]["service_account"], CONTA)
        self.assertEqual(auth["with"]["workload_identity_provider"], "${{ vars.NIVON_GCP_PROVIDER }}")
        self.assertEqual(script["run"], "bash scripts/publicar_jobs.sh")

    def test_guarda(self):
        passo = FLUXO["jobs"]["guarda"]["steps"][0]
        self.assertEqual(passo["env"]["REFERENCIA"], "${{ github.ref }}")
        self.assertEqual(self.rodar("-c", passo["run"]), 0)
        for env in (dict(REFERENCIA="refs/heads/outra"), dict(ERRO_API="1"),
                    dict(API='{"protection_rules":[]}'), dict(API="inválido")):
            self.assertNotEqual(self.rodar("-c", passo["run"], **env), 0)

    def preparar(self, extra="", assunto="assertion.sub", **env):
        pool = dict(name=POOL, state="ACTIVE")
        provedor = dict(name=POOL + "/providers/github-actions", state="ACTIVE",
                        oidc=dict(issuerUri="https://token.actions.githubusercontent.com"),
                        attributeMapping={"google.subject": assunto},
                        attributeCondition=f"assertion.repository == '{REPO}' && assertion.ref == 'refs/heads/main'{extra}")
        return self.rodar(RAIZ / "scripts/preparar_publicador_github.sh",
                          POOL=json.dumps(pool), PROVEDOR=json.dumps(provedor), **env)

    def test_preparo(self):
        self.assertEqual(self.preparar(), 0)
        self.assertIn("service-accounts create nivon-publicador", self.chamadas)
        self.assertEqual(self.preparar(EXISTENTE=CONTA), 0)
        self.assertNotIn(" create ", self.chamadas)
        self.assertEqual(re.findall(r"--role=(\S+)", self.chamadas), [
            "roles/iam.workloadIdentityUser", "roles/artifactregistry.writer",
            "roles/run.developer", "roles/run.developer", "roles/run.viewer", "roles/iam.serviceAccountUser"])
        self.assertIn(f"--member=principal://iam.googleapis.com/{POOL}/subject/repo:{REPO}:environment:producao ",
                      self.chamadas)
        self.assertEqual(self.chamadas.count("--member=serviceAccount:" + CONTA), 5)
        recursos = [linha.split("add-iam-policy-binding ")[1].split()[0]
                    for linha in self.chamadas.splitlines() if "add-iam-policy-binding" in linha]
        self.assertEqual(recursos, [CONTA, "nivon", "nivon-coletor", "nivon-boletim", "nivon-data",
                                    "nivon-coletor-de-dados@nivon-data.iam.gserviceaccount.com"])
        self.assertNotRegex(self.chamadas, "principalSet|allUsers|allAuthenticatedUsers|setIamPolicy|keys create")
        for linha in self.chamadas.splitlines():
            if linha.startswith("run jobs"):
                self.assertNotIn("--condition", linha)

    def test_bloqueio_antes_de_alterar(self):
        for env in (dict(extra=" || true"), dict(assunto="assertion.repository"),
                    dict(API="{}"), dict(ERRO_API="1"), dict(FALHA="projects describe")):
            self.assertNotEqual(self.preparar(**env), 0)
            self.assertNotRegex(self.chamadas, " create |add-iam-policy-binding")

    def test_publicacao(self):
        self.assertEqual(self.rodar(RAIZ / "scripts/publicar_jobs.sh"), 0)
        self.assertIn("push southamerica-east1-docker.pkg.dev/nivon-data/nivon/nivon-coletor:123456789abc", self.chamadas)
        self.assertEqual(self.chamadas.count("--update-env-vars=NIVON_REVISAO=123456789abc"), 2)
        self.assertIn("--args=python,-m,nivon.carga.aplicar_visoes --wait", self.chamadas)
        self.assertIn("--args=-m,nivon.carga.edicao_boletim,--todos-modulos --wait", self.chamadas)
        self.assertEqual(self.resumo.count("ROLLBACK_IMAGEM="), 2)
        self.assertNotIn("Reversão", self.resumo)

    def test_reversao(self):
        for falha in ("update nivon-coletor", "execute nivon-coletor",
                      "update nivon-boletim", "execute nivon-boletim"):
            with self.subTest(falha=falha):
                self.assertNotEqual(self.rodar(RAIZ / "scripts/publicar_jobs.sh", FALHA=falha), 0)
                for job, rev in (("coletor", "aaaaaaaaaaaa"), ("boletim", "bbbbbbbbbbbb")):
                    self.assertIn(f"--image=repo/nivon-{job}:antiga --update-env-vars=NIVON_REVISAO={rev}",
                                  self.chamadas)
        self.assertNotEqual(self.rodar(RAIZ / "scripts/publicar_jobs.sh", FALHA="execute nivon-coletor",
                                       OUTRA="--image=repo/nivon-coletor"), 0)
        self.assertIn("Reversão nivon-coletor — FALHA", self.resumo)
        self.assertIn("Reversão nivon-boletim — OK", self.resumo)

    def test_sem_atualizacao_se_falhar_antes(self):
        for falha in ("build -f", "push ", "describe nivon-boletim"):
            self.assertNotEqual(self.rodar(RAIZ / "scripts/publicar_jobs.sh", FALHA=falha), 0)
            self.assertNotIn("jobs update", self.chamadas)
