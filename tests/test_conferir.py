"""Diagnóstico do Cloud Shell em diretório descartável e sem acesso à nuvem."""
from pathlib import Path
import subprocess
import tempfile
import unittest


class Conferir(unittest.TestCase):
    def simular(self, caso, *args):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            scripts = raiz / "scripts"
            scripts.mkdir()
            base = Path(__file__).resolve().parents[1]
            for script in ("cobertura_fontes.py", "resumo_jobs.py"):
                (scripts / script).write_bytes((base / "scripts" / script).read_bytes())
            (raiz / "src").symlink_to(base / "src", target_is_directory=True)
            from nivon.carga.registro_fontes import FONTES
            fontes = " ".join([*FONTES, "boletim"])
            alvo = scripts / "conferir.sh"
            alvo.write_bytes((Path(__file__).resolve().parents[1] / "scripts/conferir.sh").read_bytes())
            (scripts / "rodada_cloud_shell.sh").write_text("echo DISPAROU")
            for nome, corpo in {
                "gcloud": 'if [[ $1 == logging ]]; then echo "Erro: PRIVADO"; fi',
                "pgrep": "exit 1",
                "git": 'if [[ $1 == pull ]]; then touch alterou; else echo abcdef123456; fi',
                "bq": """
case "$*" in
 *"SELECT revisao"*) echo abcdef123456 ;;
 *"FORMAT_TIMESTAMP"*) echo "fonte status horario" ;;
 *"SELECT fonte, execucao_id"*) echo fonte,id; echo a,b ;;
 *"saude_fontes"*) case "$CASO" in
    erro) exit 1 ;;
    vazio) echo fonte,status,segundo ;;
    *) echo fonte,status,segundo
       for nome in $FONTES; do
         status=OK
         if [[ $CASO == falha && $nome == anp ]]; then status=FALHA; fi
         if [[ $CASO == ausente && $nome == anp ]]; then continue; fi
         echo "$nome,$status,$(date +%s)"
       done ;;
 esac ;;
 *) if [[ $CASO == historico ]]; then exit 1; fi; if [[ $CASO == falta ]]; then echo 0; else echo 200000; fi ;;
esac
""",
            }.items():
                arquivo = raiz / nome
                arquivo.write_text("#!/bin/bash\n" + corpo)
                arquivo.chmod(0o700)
            r = subprocess.run(["bash", str(alvo), *args], cwd=tmp, text=True, capture_output=True,
                               env={"PATH": tmp + ":/usr/bin:/bin", "CASO": caso, "FONTES": fontes}, timeout=5)
            return r, (raiz / "alterou").exists()

    def test_falha_nao_libera_nem_expoe_log(self):
        r, alterou = self.simular("falha")
        self.assertNotIn("TUDO PRONTO", r.stdout)
        self.assertNotIn("PRIVADO", r.stdout)
        self.assertFalse(alterou)
        self.assertEqual(r.returncode, 1)

    def test_inconclusivo_nao_dispara_rodada(self):
        for caso in ("erro", "historico", "vazio"):
            with self.subTest(caso=caso):
                r, _ = self.simular(caso, "--completar")
                self.assertNotIn("DISPAROU", r.stdout)
                self.assertEqual(r.returncode, 2)


    def test_sucesso_sem_modificar_clone(self):
        r, alterou = self.simular("ok")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sem alerta", r.stdout)
        self.assertFalse(alterou)

    def test_falta_confirmada_so_dispara_com_opcao_explicita(self):
        r, _ = self.simular("falta")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DISPAROU", r.stdout)
        r, _ = self.simular("falta", "--completar")
        self.assertIn("DISPAROU", r.stdout)

    def test_ausencia_de_uma_fonte_impede_aprovacao(self):
        r, _ = self.simular("ausente", "--completar")
        self.assertIn("anp", r.stdout)
        self.assertNotIn("DISPAROU", r.stdout)
        self.assertEqual(r.returncode, 2)

    def test_espera_agenda_e_respeita_frequencia(self):
        from datetime import datetime, timezone, timedelta
        from scripts.cobertura_fontes import cobertura, FONTES

        agora = datetime(2026, 12, 21, 13, tzinfo=timezone.utc)
        semanal = next(n for n, f in FONTES.items() if f.intervalo.days == 7)
        csv = ["fonte,status,segundo"]
        for n, horas in ((semanal, 48), ("ptax", 12), ("historico:anp", 1), ("boletim", 24)):
            csv.append(f"{n},OK,{int((agora - timedelta(hours=horas)).timestamp())}")
        ausentes, falhas, atrasadas = cobertura(csv, agora)
        self.assertIn("anp", ausentes)
        self.assertFalse(falhas)
        self.assertEqual(atrasadas, ["boletim", "ptax"])
