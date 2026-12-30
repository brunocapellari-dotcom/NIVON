import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scripts import resumo_jobs as r

AGORA = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
REV = "abcdef123456"


def dados(job):
    cron, _, _ = r.JOBS[job]
    agenda = dict(state="ENABLED", schedule=cron, timeZone="UTC",
                  httpTarget=dict(uri=r.alvo(job), httpMethod="POST"))
    modelo = dict(spec=dict(containers=[dict(env=[dict(name="NIVON_REVISAO", value=REV)])]))
    implantado = dict(spec=dict(template=dict(spec=dict(template=modelo))))
    exe = dict(spec=modelo["spec"], metadata=dict(creationTimestamp="2026-12-21T09:40:01Z"),
               status=dict(conditions=[dict(type="Completed", status="True")]))
    return agenda, implantado, [exe]


class Resumo(unittest.TestCase):
    def avaliar(self, alterar):
        def ler(job):
            a, i, e = dados(job)
            alterar(a, i, e)
            return a, i, e
        linhas, codigo = r.resumo(AGORA, REV, ler)
        self.assertLessEqual(len(linhas), 12)
        return " ".join(linhas), codigo

    def test_sucesso_e_virada_utc(self):
        self.assertEqual(self.avaliar(lambda *args: None)[1], 0)
        meia = AGORA.replace(hour=0)
        self.assertEqual(r.prevista(meia, (6, 8, 9, 17, 23), 15).isoformat(), "2026-12-20T23:15:00+00:00")

    def test_falha_pendente_e_ausencia(self):
        for status, esperado in [("False", "FALHA"), ("Unknown", "PENDENTE")]:
            texto, codigo = self.avaliar(lambda a,i,e: e[0]["status"]["conditions"][0].update(status=status))
            self.assertIn(esperado, texto)
            self.assertEqual(codigo, 1)
        self.assertIn("SEM EXECUCAO", self.avaliar(lambda a,i,e: e.clear())[0])

    def test_alertas(self):
        for mudar in (lambda a,i,e: a.update(state="PAUSED"),
                      lambda a,i,e: a.update(schedule="0 0 * * *"),
                      lambda a,i,e: a["httpTarget"].update(uri="outro"),
                      lambda a,i,e: e[0]["metadata"].update(creationTimestamp="2026-12-20T09:40:01Z"),
                      lambda a,i,e: e[0]["metadata"].update(creationTimestamp="2026-12-22T09:40:01Z"),
                      lambda a,i,e: i.clear(),
                      lambda a,i,e: e[0].update(spec={})):
            self.assertNotEqual(self.avaliar(mudar)[1], 0)

    def test_sem_acesso_nao_e_falha_do_job(self):
        with patch.object(r.subprocess, "run", side_effect=OSError("privado")):
            linhas, codigo = r.resumo(AGORA, REV, r.ler)
        self.assertEqual(codigo, 2)
        self.assertNotIn("privado", str(linhas))
        self.assertNotIn("FALHA", str(linhas))

    def test_comandos_somente_leitura_e_projecao_de_listas(self):
        import json
        from subprocess import CompletedProcess

        def chamar(cmd, **kwargs):
            self.assertIn("--project=nivon-data", cmd)
            self.assertTrue(kwargs["check"] and kwargs["capture_output"])
            a, i, e = dados("nivon-coletor")
            if cmd[1] == "scheduler":
                self.assertEqual(cmd[1:4], ["scheduler", "jobs", "describe"])
                obj = a
            else:
                self.assertIn("containers[].env", next(x for x in cmd if x.startswith("--format=")))
                if cmd[3] == "executions":
                    self.assertEqual(cmd[4], "list")
                    obj = e
                else:
                    self.assertEqual(cmd[1:4], ["run", "jobs", "describe"])
                    obj = i
            return CompletedProcess(cmd, 0, stdout=json.dumps(obj))

        with patch.object(r.subprocess, "run", side_effect=chamar):
            self.assertEqual(r.ler("nivon-coletor"), dados("nivon-coletor"))
