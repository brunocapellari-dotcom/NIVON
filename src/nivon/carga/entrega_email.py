"""Entrega dos PDFs do boletim por e-mail (decisão do Bruno, 07/12/2026: e-mail em vez de WhatsApp).

Envia pelo Gmail do próprio dono (SMTP smtp.gmail.com:587 com STARTTLS e certificado verificado),
autenticado por senha de app. Conta e senha vêm do Secret Manager, montadas no job do boletim como
NIVON_EMAIL_CONTA e NIVON_EMAIL_SENHA (scripts/preparar_segredos_coletor.sh); nada disso fica no
repositório, em argv ou em log. Destinatário: só a própria conta (lista fechada, sem terceiros).

Sem os dois segredos a entrega é pulada (NAO_CONFIGURADO) e o boletim sai normalmente no bucket.
Anexos: um PDF por relatório; acima de LIMITE_ANEXOS vai só o PDF completo; acima disso, falha.
"""
from __future__ import annotations

import re
import smtplib
import ssl
from datetime import date
from email.message import EmailMessage

HOST, PORTA = "smtp.gmail.com", 587
LIMITE_ANEXOS = 18_000_000  # Gmail aceita 25 MB com a codificação base64 (+33%)
CONTA = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(gmail\.com|googlemail\.com)")


class ErroEmail(RuntimeError):
    pass


def configurado(env) -> bool:
    return bool(env.get("NIVON_EMAIL_CONTA")) and bool(env.get("NIVON_EMAIL_SENHA"))


def montar(conta: str, d: date, pdfs: dict[str, bytes], completo: bytes, *, nomes: dict[str, str],
           teste: bool, repeticao: bool) -> EmailMessage:
    if not CONTA.fullmatch(conta):
        raise ErroEmail("conta de e-mail fora do formato Gmail esperado")
    if sum(map(len, pdfs.values())) <= LIMITE_ANEXOS and pdfs:
        anexos = [(f"NIVON_{d:%Y-%m-%d}_{slug}.pdf", conteudo) for slug, conteudo in pdfs.items()]
    elif completo and len(completo) <= LIMITE_ANEXOS:
        anexos = [(f"NIVON_{d:%Y-%m-%d}_boletim.pdf", completo)]
    else:
        raise ErroEmail("sem PDF ou PDFs acima do limite de anexo")
    msg = EmailMessage()
    msg["From"] = msg["To"] = conta
    msg["Subject"] = (f"{'[teste] ' if teste else ''}Boletim NIVON {d:%d/%m/%Y}"
                      + (" (repetição)" if repeticao else ""))
    lista = "\n".join(f"- {nomes.get(slug, slug)}" for slug in pdfs) or "- boletim completo"
    msg.set_content(f"Boletim NIVON de {d:%d/%m/%Y}.\n\nRelatórios em anexo:\n{lista}\n\n"
                    "Mensagem automática do job nivon-boletim. Uso interno.\n")
    for nome, conteudo in anexos:
        msg.add_attachment(conteudo, maintype="application", subtype="pdf", filename=nome)
    return msg


def enviar(env, d: date, pdfs: dict[str, bytes], completo: bytes, *, nomes: dict[str, str],
           teste: bool = False, repeticao: bool = False, smtp=smtplib.SMTP) -> dict:
    """Retorna {"status": "ENVIADO"|"NAO_CONFIGURADO", "anexos": n}; erro vira ErroEmail sem a senha."""
    if not configurado(env):
        return {"status": "NAO_CONFIGURADO", "anexos": 0}
    conta = env["NIVON_EMAIL_CONTA"].strip()
    msg = montar(conta, d, pdfs, completo, nomes=nomes, teste=teste, repeticao=repeticao)
    try:
        with smtp(HOST, PORTA, timeout=60) as s:
            s.starttls(context=ssl.create_default_context())
            # o Gmail exibe a senha de app em grupos ("abcd efgh ..."); os espaços não fazem parte dela
            s.login(conta, "".join(env["NIVON_EMAIL_SENHA"].split()))
            recusados = s.send_message(msg, from_addr=conta, to_addrs=[conta])
    except (smtplib.SMTPException, OSError) as exc:
        # só a classe e o código SMTP; a mensagem do servidor pode ecoar dados da conta
        raise ErroEmail(f"envio falhou: {type(exc).__name__} {getattr(exc, 'smtp_code', '')}".strip()) from None
    if recusados:
        raise ErroEmail("destinatário recusado pelo servidor")
    return {"status": "ENVIADO", "anexos": len(msg.get_payload()) - 1}
