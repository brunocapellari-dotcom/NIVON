"""Manutenção semanal das branches de origin."""

import json
import os
import subprocess
import time

BASES = ("main", "feat/refatoracao-arquitetura-nivon")
PREFIXO = "refs/remotes/origin/"


def git(*args):
    return subprocess.check_output(
        ["git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", *args],
        text=True, stderr=subprocess.PIPE,
    ).rstrip("\n")


def branches_com_pr():
    paginas = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp",
        "repos/{owner}/{repo}/pulls?state=open&per_page=100",
    ]))
    return {pr["head"]["ref"] for pagina in paginas for pr in pagina}


def confirmar_arquivo(nome, sha, simular):
    tag = f"refs/tags/arquivo/{nome}"
    esperado = f"{sha}\t{tag}"
    atual = git("ls-remote", "--refs", "origin", tag)
    if atual:
        return atual == esperado
    if simular:
        return True
    git("push", "origin", f"{sha}:{tag}")
    return git("ls-remote", "--refs", "origin", tag) == esperado


def organizar(simular):
    git("fetch", "--prune", "--no-tags", "origin", f"+refs/heads/*:{PREFIXO}*")
    linhas = git("for-each-ref", "--format=%(refname) %(objectname) %(committerdate:unix) %(symref)",
                 PREFIXO)
    branches = {}
    for linha in linhas.splitlines():
        ref, sha, data, simbolica = linha.split(" ", 3)
        if not simbolica:
            branches[ref.removeprefix(PREFIXO)] = (sha, int(data))

    bases = [branches[nome][0] for nome in BASES if nome in branches]
    if "main" not in branches:
        raise RuntimeError("Branch main ausente em origin")
    integradas = set(git("for-each-ref", "--format=%(refname)",
                         *(f"--merged={sha}" for sha in bases), PREFIXO).split("\n"))
    abertas = branches_com_pr()
    limite = int(time.time()) - 14 * 86400
    resumo = {"Apagadas": [], "Arquivadas": [], "Mantidas": []}
    falhas = []
    for nome, (sha, data) in branches.items():
        integrada = PREFIXO + nome in integradas
        if nome in BASES or nome in abertas or (not integrada and data >= limite):
            resumo["Mantidas"].append(nome)
            continue
        try:
            if not integrada and not confirmar_arquivo(nome, sha, simular):
                raise RuntimeError("Tag remota ausente ou com SHA diferente")
            if not simular:
                ref = f"refs/heads/{nome}"
                # Recusar a exclusão se alguém atualizou a branch após o fetch.
                git("push", f"--force-with-lease={ref}:{sha}", "origin", f":{ref}")
            resumo["Apagadas" if integrada else "Arquivadas"].append(nome)
        except (subprocess.CalledProcessError, RuntimeError) as erro:
            print(f"Falha em {nome}: {erro}")
            if isinstance(erro, subprocess.CalledProcessError) and erro.stderr:
                print(erro.stderr.strip())
            falhas.append(nome)

    print("Simulação" if simular else "Resumo")
    for acao, nomes in resumo.items():
        print(f"{acao} ({len(nomes)}): {', '.join(nomes)}")
    if falhas:
        raise RuntimeError(f"Falha na manutenção de {', '.join(falhas)}")


if __name__ == "__main__":
    organizar(simular=os.environ["SIMULAR"].lower() != "false")
