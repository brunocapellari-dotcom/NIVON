#!/usr/bin/env bash
# Verifica skills e agentes do repositório com o SkillSpector (NVIDIA), só análise estática
# (--no-llm: nada é enviado a serviço de IA). Falha se algum item não sair com recomendação SAFE.
#
# Uso: bash scripts/verificar_skills.sh [caminho ...]
#   sem argumentos: .agents/skills/*, .claude/skills/* e .claude/agents/*.md
#
# Regra (docs/DECISOES.md, 10/12/2026): skill, plugin ou agente novo só entra depois de passar aqui,
# de ser lido inteiro e aprovado; origem, commit e SHA-256 vão em .claude/skills/ORIGEM.md.
set -euo pipefail

VERSAO="2.13.8"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"

if command -v skillspector >/dev/null 2>&1 && skillspector --version 2>/dev/null | grep -q "v$VERSAO"; then
  SS=skillspector
else
  VENV="${TMPDIR:-/tmp}/nivon-skillspector-$VERSAO"
  if [ ! -x "$VENV/bin/skillspector" ]; then
    PY="$(command -v python3.13 || command -v python3.12 || true)"
    [ -n "$PY" ] || { echo "SkillSpector precisa de Python 3.12 ou 3.13." >&2; exit 2; }
    "$PY" -m venv --upgrade-deps "$VENV"
    "$VENV/bin/pip" install --quiet "skillspector==$VERSAO"
  fi
  SS="$VENV/bin/skillspector"
fi

alvos=()
if [ "$#" -gt 0 ]; then
  alvos=("$@")
else
  for d in .agents/skills/* .claude/skills/*; do [ -d "$d" ] && alvos+=("$d"); done
  for f in .claude/agents/*.md; do [ -f "$f" ] && alvos+=("$f"); done
fi
[ "${#alvos[@]}" -gt 0 ] || { echo "Nada para verificar."; exit 0; }

SAIDA="$(mktemp -d)"
trap 'rm -rf "$SAIDA"' EXIT
falhas=0
for alvo in "${alvos[@]}"; do
  rel="$SAIDA/$(echo "$alvo" | tr '/.' '__').json"
  if ! "$SS" scan "$alvo" --no-llm --format json --output "$rel" >/dev/null 2>"$rel.err"; then
    if [ ! -s "$rel" ]; then
      echo "FALHA  $alvo  (o SkillSpector não terminou)"; sed -n '1,5p' "$rel.err"; falhas=$((falhas + 1)); continue
    fi
  fi
  linha="$(python3 -I - "$rel" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
a = r.get("risk_assessment", {})
ok = r.get("execution_successful", True) and a.get("recommendation") == "SAFE"
achados = "; ".join(f"{i.get('severity')} {i.get('id')} {i.get('location', {}).get('file')}:{i.get('location', {}).get('start_line')}"
                    for i in r.get("issues", []))
print(("OK    " if ok else "FALHA ") + f"{a.get('score')}/100 {a.get('recommendation')}" + (f"  [{achados}]" if achados else ""))
PY
)"
  echo "${linha:0:6} $alvo  ${linha:6}"
  case "$linha" in OK*) ;; *) falhas=$((falhas + 1)) ;; esac
done

if [ "$falhas" -gt 0 ]; then
  echo "$falhas item(ns) não passaram. Não instale nem faça commit sem revisar." >&2
  exit 1
fi
echo "Todos os itens passaram."
