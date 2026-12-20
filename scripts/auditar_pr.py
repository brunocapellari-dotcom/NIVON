"""Verifica a frente e as mudanças introduzidas pelo PR."""

import json
import os
from pathlib import Path
import re
import subprocess


AUDITOR = {"scripts/auditar_pr.py", "tests/test_auditar_pr.py"}
DADOS = (".xlsx", ".xls", ".csv", ".parquet", ".pdf", ".zip", ".sqlite", ".db")
IAM = (b"add-iam-policy-binding", b"remove-iam-policy-binding", b"set-iam-policy",
       b"setIamPolicy", b"--member=", b"roles/")


def frente_declarada(pr):
    labels = [item["name"] for item in pr.get("labels", [])
              if re.fullmatch(r"frente:F[1-5]", item["name"])]
    if labels:
        return len(labels) == 1
    linhas = (pr.get("body") or "").splitlines()
    return sum(bool(re.fullmatch(r"(?:- +)?Frente:[ \t]*(?:F[1-5]|`F[1-5]`)", linha.strip()))
               for linha in linhas) == 1


def diff(intervalo, *args):
    return subprocess.check_output([
        "git", "--literal-pathspecs", "diff", "--no-renames", "--no-ext-diff",
        "--no-textconv", "--no-color", intervalo, *args,
    ])


def adicoes(intervalo, caminho):
    # O cabeçalho +++ precede o primeiro bloco. Conteúdo também pode começar com +++.
    bloco = False
    for linha in diff(intervalo, "-U0", "--", caminho).split(b"\n"):
        if linha.startswith(b"@@"):
            bloco = True
        elif bloco and linha.startswith(b"+"):
            yield linha[1:]


def nome_seguro(caminho):
    nome = json.dumps(caminho.decode("utf-8", "backslashreplace"), ensure_ascii=False)[1:-1]
    return re.sub(r"[^\w./ -]", lambda m: f"&#{ord(m[0])};", nome)


def auditar(pr, intervalo):
    vercel, iam, fontes, dados = [], [], [], []
    testes = False
    # Sem renomes, o destino passa pelas mesmas regras de qualquer arquivo novo.
    campos = iter(diff(intervalo, "--name-status", "-z", "--").split(b"\0")[:-1])
    for status, caminho in zip(campos, campos, strict=True):
        testes |= caminho.startswith(b"tests/")
        if status == b"D":
            continue
        nome = os.fsdecode(caminho)
        if status in (b"A", b"M") and nome.startswith("src/") and nome.endswith(".py"):
            fontes.append(caminho)
        if status == b"A" and nome.lower().endswith(DADOS) and not nome.startswith("tests/fixtures/"):
            dados.append(caminho)
        if nome.startswith("docs/") or nome in AUDITOR:
            continue
        for linha in adicoes(intervalo, caminho):
            if b"vercel" in linha.lower() and caminho not in vercel:
                vercel.append(caminho)
            if any(termo in linha for termo in IAM) and caminho not in iam:
                iam.append(caminho)

    return [
        ("Frente", [] if frente_declarada(pr) else [b"PR"],
         "Declare uma única frente com a label frente:F1 a frente:F5 ou no corpo do PR."),
        ("Vercel", vercel, "Referência a Vercel fora da documentação."),
        ("IAM", iam, "Alteração de IAM exige revisão explícita do Bruno."),
        ("Testes", [] if testes else fontes,
         "Faltou alteração em tests/. Um teste sintético não comprova produção."),
        ("Dados reais", dados, "Extensão de dados bloqueada no repositório público."),
    ]


def main():
    base, head = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
    if not all(re.fullmatch(r"[0-9a-fA-F]{40}", sha) for sha in (base, head)):
        raise SystemExit("BASE_SHA e HEAD_SHA devem ser SHAs completos.")
    with Path(os.environ["GITHUB_EVENT_PATH"]).open(encoding="utf-8") as evento:
        pr = json.load(evento)["pull_request"]
    tabela = ["| Checagem | Resultado | Arquivo e motivo |", "| --- | --- | --- |"]
    bloqueado = False
    for regra, arquivos, motivo in auditar(pr, f"{base}...{head}"):
        if arquivos:
            bloqueado = True
            nomes = ", ".join(nome_seguro(c) for c in arquivos)
            tabela.append(f"| {regra} | BLOQUEIO | {nomes} — {motivo} |")
        else:
            tabela.append(f"| {regra} | PASS | — |")
    relatorio = "\n".join(tabela)
    print(relatorio)
    if resumo := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(resumo).open("a", encoding="utf-8") as arquivo:
            print(relatorio, file=arquivo)
    return int(bloqueado)


if __name__ == "__main__":
    raise SystemExit(main())
