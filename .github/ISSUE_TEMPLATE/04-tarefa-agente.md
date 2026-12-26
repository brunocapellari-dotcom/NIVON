---
name: Tarefa para agente (Codex / Jules / NVIDIA / Claude)
about: Uma etapa do PLAN.md, autossuficiente, para um agente executar ou revisar
title: "[PLAN x.y] "
labels: ["tipo:tarefa"]
---

> Leia `AGENTS.md` antes de começar. Esta issue é tudo o que você precisa saber; se faltar algo, comente `BLOQUEADO:` e pare.

**Etapa do PLAN.md:** x.y
**Agente:** codex | gemini (Jules) | nvidia | claude  (use também o label `agente:...`)
**Frente:** F1 | F2 | F3 | F4 | F5
**Depende de:** #...

## Objetivo
<uma frase: o que muda e por que importa>

## Base e branch
- Branch base: `main` | `feat/refatoracao-arquitetura-nivon`
- Nome da branch: `<agente>/<numero>-<assunto>`

## Arquivos permitidos
- `...`
(qualquer outro arquivo está fora do escopo)

## Contrato / interface esperada
<assinaturas, campos, formato de saída, exemplos>

## Critério de aceite
- [ ] ...
- [ ] Testes novos com fixture pequena e inventada
- [ ] Suíte inteira passa: `PYTHONPATH=src python -m unittest discover -s tests -q`

## Fora do escopo
- ...
