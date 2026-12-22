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


PUBLICAR = RAIZ / "scripts/publicar_jobs.sh"
IMAGEM = "southamerica-east1-docker.pkg.dev/nivon-data/nivon/nivon-coletor:123456789abc"
SHA = "abcdef01" * 5


class Publicar(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.env = dict(os.environ, PATH=f"{self.raiz}:/usr/bin:/bin", REFERENCIA="refs/heads/main",
                        RUNNER_TEMP=str(self.raiz), TOKEN="PRIVADO",
                        GITHUB_OUTPUT=str(self.raiz / "saida"), SHA=SHA,
                        IDS='{"owner":{"id":304934265},"id":1420796509}',
                        GITHUB_STEP_SUMMARY=str(self.raiz / "resumo"),
                        API=json.dumps({"can_admins_bypass": False, "protection_rules": [
                            {"type": "required_reviewers", "reviewers": [{"type": "User", "reviewer": {"login": "brunocapellari-dotcom"}}]}]}))
        self.falso("sleep", "exit 0")
        self.falso("curl", '''
case "${!#}" in
  https://api.github.com/repos/brunocapellari-dotcom/NIVON) echo "$IDS";;
  */environments/producao) echo "$API";;
  */commits/feat/refatoracao-arquitetura-nivon) printf '{"sha":"%s"}' "$SHA";;
  *) exit 1;;
esac
exit "${ERRO_API:-0}"''')
        self.falso("git", 'if [[ $1 == rev-parse ]]; then echo 123456789abcdef; fi')
        self.falso("docker", 'if [[ $1 == build ]]; then cat >/dev/null; fi')
        self.falso("gcloud", '''
case "$*" in
  "run jobs describe "*)
    rev=aaaaaaaaaaaa
    cmd='[]'
    if [[ $4 == nivon-boletim ]]; then rev=bbbbbbbbbbbb; cmd='["python"]'; fi
    imagem="repo/$4:antiga"
    if [[ $4 == "$ATUAL" ]]; then imagem="$IMAGEM"; fi
    printf '{"spec":{"template":{"spec":{"template":{"spec":{"containers":[{"image":"%s","command":%s,"env":[{"name":"NIVON_REVISAO","value":"%s"},{"value":"PRIVADO"}]}]}}}}}}' "$imagem" "$cmd" "$rev";;
  "run jobs execute "*)
    if [[ $CANCELAR == sim ]]; then kill -TERM "$PPID"; fi
    echo PRIVADO >&2;;
  "config get-value project") echo nivon-data;;
  "projects describe "*) echo 123;;
  "iam workload-identity-pools describe "*) echo "$POOL";;
  "iam workload-identity-pools providers describe "*) echo "$PROVEDOR";;
  "iam service-accounts list "*) echo "$EXISTENTE";;
  "iam service-accounts describe "*)
    if [[ ! -f pronta ]]; then touch pronta; exit 1; fi;;
  "run jobs update "*|"auth "*) echo PRIVADO >&2;;
esac''')

    def falso(self, nome, corpo):
        arq = self.raiz / nome
        arq.write_text('''#!/bin/bash
echo "$*" >> chamadas
if [[ $* == *"${FALHA:-nenhuma}"* || $* == *"${OUTRA:-nenhuma}"* ]]; then exit 9; fi
''' + corpo)
        arq.chmod(0o755)

    def rodar(self, *args, **env):
        (self.raiz / "saida").write_text("")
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
        guarda = jobs["guarda"]
        self.assertEqual(guarda["permissions"], {"contents": "read", "actions": "read"})
        self.assertGreater(guarda["timeout-minutes"], 0)
        self.assertEqual(guarda["outputs"]["sha"], "${{ steps.commit.outputs.sha }}")
        job = jobs["publicar"]
        self.assertEqual(job["needs"], "guarda")
        self.assertEqual(job["environment"], "producao")
        self.assertEqual(job["permissions"], {"contents": "read", "id-token": "write"})
        self.assertEqual(job["if"], "github.ref == 'refs/heads/main' && github.event_name == 'workflow_dispatch'")
        checkout, auth, script, reversao = job["steps"]
        for passo in (checkout, auth):
            self.assertRegex(passo["uses"], r"@[a-f0-9]{40}$")
        self.assertEqual(checkout["with"], {"ref": "${{ needs.guarda.outputs.sha }}",
                                           "persist-credentials": False})
        self.assertEqual(auth["with"]["service_account"], CONTA)
        self.assertEqual(auth["with"]["workload_identity_provider"], "${{ vars.NIVON_GCP_PROVIDER }}")
        self.assertEqual(script["run"], "bash scripts/publicar_jobs.sh")

        self.assertLess(0, script["timeout-minutes"])
        self.assertLess(script["timeout-minutes"], job["timeout-minutes"])
        self.assertEqual(reversao["if"], "failure() || cancelled()")
        self.assertEqual(reversao["run"], "bash scripts/publicar_jobs.sh reverter")

    def test_guarda(self):
        passo = FLUXO["jobs"]["guarda"]["steps"][0]
        self.assertEqual(passo["env"]["REFERENCIA"], "${{ github.ref }}")
        self.assertEqual(self.rodar("-c", passo["run"]), 0)
        self.assertEqual(passo["id"], "commit")
        self.assertEqual(passo["env"]["TOKEN"], "${{ github.token }}")
        self.assertEqual(self.chamadas.count("-H Authorization: Bearer PRIVADO "), 2)
        self.assertEqual(self.chamadas.count("PRIVADO"), 2)
        self.assertEqual((self.raiz / "saida").read_text(), f"sha={SHA}\n")
        self.assertIn(f"[{SHA}](https://github.com/{REPO}/commit/{SHA})", self.resumo)
        for env in (dict(SHA=SHA.upper()), dict(SHA=SHA[:-1]), dict(SHA=SHA+"0"),
                    dict(REFERENCIA="refs/heads/outra"), dict(ERRO_API="1"),
                    dict(API='{"protection_rules":[]}'), dict(API="inválido")):
            self.assertNotEqual(self.rodar("-c", passo["run"], **env), 0)
            self.assertEqual((self.raiz / "saida").read_text(), "")

    def test_protecao(self):
        api = self.env["API"]
        for invalida in (api.replace("false", "true"), api.replace("can_admins_bypass", "ausente"),
                         api.replace("brunocapellari-dotcom", "outro"), api.replace("required_reviewers", "outra")):
            self.assertNotEqual(self.rodar("-c", FLUXO["jobs"]["guarda"]["steps"][0]["run"], API=invalida), 0)
            self.assertNotEqual(self.preparar(API=invalida), 0)
            self.assertNotRegex(self.chamadas, " create |add-iam-policy-binding")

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
        self.assertEqual(self.chamadas.count("service-accounts describe"), 2)
        self.assertLess(self.chamadas.rindex("service-accounts describe"), self.chamadas.index("add-iam"))
        self.assertEqual(self.preparar(EXISTENTE=CONTA), 0)
        self.assertNotIn(" create ", self.chamadas)
        self.assertEqual(re.findall(r"--role=(\S+)", self.chamadas), [
            "roles/iam.workloadIdentityUser", "roles/artifactregistry.writer",
            "roles/run.developer", "roles/run.developer", "roles/run.viewer", "roles/iam.serviceAccountUser"])
        self.assertIn(f"--member=principal://iam.googleapis.com/{POOL}/subject/repo:brunocapellari-dotcom@304934265/NIVON@1420796509:environment:producao ",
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

    def test_propagacao_limitada(self):
        self.assertNotEqual(self.preparar(FALHA="service-accounts describe"), 0)
        self.assertIn(self.chamadas.count("service-accounts describe"), range(2, 11))
        self.assertNotIn("add-iam-policy-binding", self.chamadas)

    def test_bloqueio_antes_de_alterar(self):
        ids = self.env["IDS"]
        for env in (dict(IDS=ids.replace("304934265", "1")), dict(IDS=ids.replace("1420796509", "2")),
                    dict(extra=" || true"), dict(assunto="assertion.repository"),
                    dict(API="{}"), dict(ERRO_API="1"), dict(FALHA="projects describe")):
            self.assertNotEqual(self.preparar(**env), 0)
            self.assertNotRegex(self.chamadas, " create |add-iam-policy-binding")

    def test_publicacao(self):
        self.assertEqual(self.rodar(PUBLICAR), 0)
        self.assertLess(self.chamadas.rindex("jobs describe"), self.chamadas.index("build -f"))
        self.assertIn("push " + IMAGEM, self.chamadas)
        self.assertEqual(self.chamadas.count("--update-env-vars=NIVON_REVISAO=123456789abc"), 2)
        self.assertIn("--args=python,-m,nivon.carga.aplicar_visoes --wait", self.chamadas)
        self.assertIn("--args=-m,nivon.carga.edicao_boletim,--todos-modulos --wait", self.chamadas)
        self.assertEqual(self.resumo.count("ROLLBACK_IMAGEM="), 2)
        self.assertNotIn("Reversão", self.resumo)

    def test_republicar(self):
        for job in ("nivon-coletor", "nivon-boletim"):
            self.assertEqual(self.rodar(PUBLICAR, ATUAL=job, IMAGEM=IMAGEM), 0)
            self.assertNotRegex(self.chamadas, "build |push ")
            self.assertEqual(self.chamadas.count("--image=" + IMAGEM), 2)
            self.assertEqual(self.chamadas.count("jobs execute"), 2)

    def test_cancelamento(self):
        self.assertEqual(self.rodar(PUBLICAR, CANCELAR="sim"), 143)
        self.assertIn("Visões — FALHA", self.resumo)
        self.assertIn("jobs update nivon-coletor", self.chamadas)
        self.assertNotIn("Reversão", self.resumo)
        self.assertEqual(self.rodar(PUBLICAR, "reverter"), 0)
        self.assertEqual(self.resumo.count("Reversão"), 2)

    def test_reversao(self):
        for falha in ("update nivon-coletor", "execute nivon-coletor",
                      "update nivon-boletim", "execute nivon-boletim"):
            with self.subTest(falha=falha):
                self.assertNotEqual(self.rodar(PUBLICAR, FALHA=falha), 0)
                self.assertIn("— FALHA", self.resumo)
                self.assertEqual(self.rodar(PUBLICAR, "reverter"), 0)
                for job, rev in (("coletor", "aaaaaaaaaaaa"), ("boletim", "bbbbbbbbbbbb")):
                    self.assertIn(f"--image=repo/nivon-{job}:antiga --update-env-vars=NIVON_REVISAO={rev}",
                                  self.chamadas)
        self.assertNotEqual(self.rodar(PUBLICAR, FALHA="execute nivon-coletor"), 0)
        self.assertNotEqual(self.rodar(PUBLICAR, "reverter", FALHA="--image=repo/nivon-coletor"), 0)
        self.assertIn("Reversão nivon-coletor — FALHA", self.resumo)
        self.assertIn("Reversão nivon-boletim — OK", self.resumo)

    def test_sem_atualizacao_se_falhar_antes(self):
        for falha in ("build -f", "push ", "describe nivon-boletim"):
            self.assertNotEqual(self.rodar(PUBLICAR, FALHA=falha), 0)
            self.assertNotIn("jobs update", self.chamadas)
            self.assertEqual(self.rodar(PUBLICAR, "reverter"), 0)
            self.assertIn("nada foi alterado", self.resumo)
            self.assertNotIn("jobs update", self.chamadas)
