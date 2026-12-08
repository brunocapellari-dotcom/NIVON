"""Entrega dos PDFs por e-mail: só para a própria conta, TLS verificado, senha fora de log."""
import smtplib
import unittest
from datetime import date

from nivon.carga import entrega_email as m

CONTA = "dono.ficticio@gmail.com"
ENV = {"NIVON_EMAIL_CONTA": CONTA, "NIVON_EMAIL_SENHA": "senha-de-app-ficticia"}
PDF = b"%PDF-1.7 sintetico"


class FakeSMTP:
    ultimo = None

    def __init__(self, host, porta, timeout=None):
        self.host, self.porta, self.timeout, self.passos = host, porta, timeout, []
        FakeSMTP.ultimo = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        assert context is not None and context.verify_mode.name == "CERT_REQUIRED"
        self.passos.append("tls")

    def login(self, usuario, senha):
        assert self.passos == ["tls"], "login só depois do TLS"
        self.passos.append(("login", usuario))
        self.senha = senha

    def send_message(self, msg, from_addr=None, to_addrs=None):
        self.msg, self.para = msg, to_addrs
        return {}


class SMTPRecusa(FakeSMTP):
    def login(self, usuario, senha):
        raise smtplib.SMTPAuthenticationError(535, f"bad credentials for {usuario} {senha}".encode())


class EntregaEmail(unittest.TestCase):
    def test_sem_segredos_nao_envia(self):
        r = m.enviar({}, date(2026, 12, 7), {"rios": PDF}, PDF, nomes={}, smtp=None)
        self.assertEqual(r, {"status": "NAO_CONFIGURADO", "anexos": 0})

    def test_envia_um_pdf_por_relatorio_so_para_a_propria_conta(self):
        r = m.enviar(ENV, date(2026, 12, 7), {"rios": PDF, "clima": PDF}, PDF * 2,
                     nomes={"rios": "Rios", "clima": "Clima"}, teste=True, smtp=FakeSMTP)
        s = FakeSMTP.ultimo
        self.assertEqual((s.host, s.porta), ("smtp.gmail.com", 587))
        self.assertEqual(s.para, [CONTA])
        self.assertEqual(s.msg["To"], CONTA)
        self.assertEqual(s.msg["Subject"], "[teste] Boletim NIVON 07/12/2026")
        nomes = [p.get_filename() for p in s.msg.iter_attachments()]
        self.assertEqual(nomes, ["NIVON_2026-12-07_rios.pdf", "NIVON_2026-12-07_clima.pdf"])
        self.assertEqual(r, {"status": "ENVIADO", "anexos": 2})
        self.assertNotIn("senha-de-app-ficticia", s.msg.as_string())

    def test_senha_de_app_com_espacos_do_gmail_e_aceita(self):
        env = {"NIVON_EMAIL_CONTA": CONTA, "NIVON_EMAIL_SENHA": " abcd efgh ijkl mnop\n"}
        m.enviar(env, date(2026, 12, 7), {"rios": PDF}, PDF, nomes={}, smtp=FakeSMTP)
        self.assertEqual(FakeSMTP.ultimo.senha, "abcdefghijklmnop")

    def test_pdfs_grandes_vao_so_no_completo_ou_falham(self):
        grande = {"a": b"x" * (m.LIMITE_ANEXOS // 2 + 1), "b": b"y" * (m.LIMITE_ANEXOS // 2 + 1)}
        msg = m.montar(CONTA, date(2026, 12, 7), grande, PDF, nomes={}, teste=False, repeticao=False)
        self.assertEqual([p.get_filename() for p in msg.iter_attachments()], ["NIVON_2026-12-07_boletim.pdf"])
        with self.assertRaises(m.ErroEmail):
            m.montar(CONTA, date(2026, 12, 7), grande, b"z" * (m.LIMITE_ANEXOS + 1), nomes={},
                     teste=False, repeticao=False)

    def test_conta_fora_do_gmail_ou_com_quebra_de_linha_e_recusada(self):
        for conta in ("a@exemplo.com", "a@gmail.com\nBcc: b@gmail.com", "sem-arroba"):
            with self.subTest(conta=conta), self.assertRaises(m.ErroEmail):
                m.montar(conta, date(2026, 12, 7), {"r": PDF}, PDF, nomes={}, teste=False, repeticao=False)

    def test_erro_de_login_nao_vaza_senha_nem_conta(self):
        with self.assertRaises(m.ErroEmail) as cm:
            m.enviar(ENV, date(2026, 12, 7), {"r": PDF}, PDF, nomes={}, smtp=SMTPRecusa)
        texto = str(cm.exception)
        self.assertIn("SMTPAuthenticationError 535", texto)
        self.assertNotIn("senha", texto.replace("envio", ""))
        self.assertNotIn(CONTA, texto)


if __name__ == "__main__":
    unittest.main()
