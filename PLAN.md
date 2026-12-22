# PLAN.md — fila de trabalho do NIVON

Mantido pelo Claude (ver `CLAUDE.md`). Cada etapa é isolada e tem um dono. Etapas delegadas viram uma issue no modelo `04-tarefa-agente.md`; a issue é o que o agente lê, e este arquivo é só o índice.

**Estado:** ⬜ a fazer · 🟡 em andamento · 👀 em revisão · ✅ feito · ⛔ bloqueado
**Dono:** **Claude** executa · **Codex** e **Gemini** recebem a tarefa pelo Bruno · **Bruno** decide ou roda

Última atualização: 15/12/2026.

---

## Etapa 0 — Base única (bloqueia todo o resto)

Hoje há duas realidades: a `main` (desatualizada) e a PR #352 (199 commits, 355 arquivos, com o boletim real). Com dois agentes trabalhando ao mesmo tempo, qualquer tarefa baseada na `main` vai conflitar com a #352. Primeiro, uma base só.

| # | Etapa | Dono | Depende | Estado |
|---|---|---|---|---|
| 0.1 | Mesclar a PR #356 (`AGENTS.md`, `CLAUDE.md`, `PLAN.md`, modelo de issue, guia do Gemini). Só documentação, sem conflito com a #352. Codex revisou em 11/12: sem problemas | Bruno | — | 👀 |
| 0.2 | Revisão pesada da #352 em 4 blocos, um comentário `@codex review` / `@codex security review` por bloco: (a) `carga/` e contrato de dados, (b) `fontes/`, (c) `terminal/` e relatórios, (d) segurança, workflows e dependências. Conduzida pelo subagente `revisor-codex` | Codex (escolha do Bruno em 11/12) | — | 🟡 |
| 0.3 | Consolidar os pareceres, corrigir o que for bloqueante na própria #352, abrir issue para o resto e tirar a #352 do rascunho com CI verde | Claude | 0.2 | ⬜ |
| 0.4 | Mesclar a #352. A partir daqui, toda branch nasce da `main` | Bruno | 0.3 | ⬜ |
| 0.5 | Criar os labels `agente:claude`, `agente:codex`, `agente:gemini`, `revisao:pesada` e `tipo:tarefa`. Arquivar branches antigas com `scripts/arquivar_branches.sh`, aprovado em 23/11, rodando antes a simulação | Claude, com OK do Bruno | 0.4 | ⬜ |

## Etapa 1 — Line-up por status e horizonte (pedido de 11/12)

Objetivo: separar os navios em **esperado**, **fundeado** e **atracado** e mostrar a pressão **imediata** (atracados + fundeados), a pressão **em 1–2 semanas** (esperados com ETA ≤ 14 dias) e o **mínimo já nomeado por mês** (esperados com ETA posterior). Hoje `src/nivon/fontes/lineup_portos.py` só guarda a "fila" (não atracados) e descarta os atracados.

| # | Etapa | Dono | Depende | Estado |
|---|---|---|---|---|
| 1.1 | Contrato: campo `status` (`ESPERADO`/`FUNDEADO`/`ATRACADO`), `status_origem` (`publicado`/`inferido`), regras das faixas e do mês, séries novas e natureza de cada uma. Escrever as issues 1.2–1.4 | Claude | 0.4 | ⬜ |
| 1.2 | Paranaguá e Itaqui: emitir os 3 status a partir das seções publicadas (APPA: PROGRAMADOS/AO LARGO/ESPERADOS; EMAP: ATRACADO/FUNDEADO/ESPERADO), sem descartar os atracados | Codex | 1.1 | ⬜ |
| 1.3 | Santos, São Francisco do Sul e Vila do Conde/Santarém (CDP): status publicado quando existir; senão inferido pelo ETA e marcado `inferido` | Codex | 1.2 (mesmo arquivo) | ⬜ |
| 1.4 | Agregação: navios e toneladas por porto × produto × faixa e por mês de ETA; posição diária preservada como vintage, para comparar com a semana e o ano anteriores | Codex | 1.1 | ⬜ |
| 1.5 | Relatório de terça: quadro por porto com as 3 faixas, o mínimo nomeado por mês (com aviso de "ainda incompleto") e a variação semanal | Claude | 1.2, 1.4 | ⬜ |
| 1.6 | Revisão pesada de 1.2–1.5 (datas, natureza, ausência ≠ zero, inferido ≠ publicado) | Gemini | 1.5 | ⬜ |

## Etapa 2 — Passagens críticas no relatório de line-up

Objetivo: Ormuz, Bab-el-Mandeb, Suez, Panamá, Malaca e Cabo da Boa Esperança por tipo de navio (petroleiro, graneleiro, contêiner), semana contra semana anterior e contra a referência de 2024. Fonte: PortWatch/FMI, dados diários com cerca de 5 dias de atraso, natureza `ESTIMADO`, texto "navios detectados" (AIS), sem falar em carga.

| # | Etapa | Dono | Depende | Estado |
|---|---|---|---|---|
| 2.1 | Contrato e issue: séries por passagem × tipo (`n_*` e `capacity_*`), janela semanal e referência histórica | Claude | 0.4 | ⬜ |
| 2.2 | Coleta PortWatch por tipo de navio nas 6 passagens, com carga histórica desde 2023 | Codex | 2.1 | ⬜ |
| 2.3 | Bloco "Passagens críticas" no relatório de terça, com o período dos dados sempre visível | Claude | 2.2, 1.5 | ⬜ |
| 2.4 | Revisão | Gemini | 2.3 | ⬜ |

A etapa 2.2 não toca nos arquivos da Etapa 1 e pode correr em paralelo com 1.2.

## Etapa 3 — Operação comprovada

| # | Etapa | Dono | Depende | Estado |
|---|---|---|---|---|
| 3.1 | Rodar a rodada no Cloud Shell (`scripts/rodada_cloud_shell.sh`) depois do merge da #352 e colar a saída de `scripts/conferir.sh` numa issue | Bruno | 0.4 | ⬜ |
| 3.2 | Ler a saúde das fontes, diagnosticar falhas e abrir uma issue por fonte com problema | Claude | 3.1 | ⬜ |
| 3.3 | Sete dias seguidos de coleta e boletim sem intervenção | Bruno observa, Claude confere | 3.2 | ⬜ |

## Etapa 4 — Equipe autônoma (pedido de 15/12)

Avaliação: `docs/AVALIACAO_EQUIPE_AGENTES_2026-12-15.md`. Manual: `AGENTS.md`, seção 8.

| # | Etapa | Dono | Depende | Estado |
|---|---|---|---|---|
| 4.1 | Auditoria do NIVON, das 5 referências e dos recursos nativos; matriz de seleção | Claude | — | ✅ |
| 4.2 | Aprovar o manual (mesclar esta PR) | Bruno | 4.1 | 👀 |
| 4.3 | Passos de causa raiz (reproduzir → minimizar → hipótese → teste → correção) no `diagnosticador-coletas`; novo subagente `homologador-fontes` (G0–G4, licença, sem contornar bloqueio) | Claude | 0.4 | ⬜ |
| 4.4 | Travas de permissão em `.claude/settings.json` (proibir push na `main`, merge, deploy, IAM, segredos, `bq rm`, force-push). Feito em 15/12 nas branches da #352 e da #356; testado com o Claude Code (proibidos barrados, leitura liberada). Só vale de forma automática quando estiver na branch que a sessão abre (a `main`, depois do merge) | Claude, com OK do Bruno (15/12) | — | ✅ |
| 4.5 | Rotina agendada "Manutenção do NIVON" (1×/dia, 1 item, limites da seção 8) em teste por 7 dias. Criada em 15/12 (todo dia 2h40, Campo Grande, aviso no celular); teste de 15/12: rodou sozinha na nuvem, respeitou os limites, suíte verde (1269 testes, cerca de 6 min), mas não monitorou nem abriu PR, porque a rotina ainda não tem o repositório anexado (GitHub 403) nem o conector do BigQuery. Os dois só o Bruno acrescenta, na tela da rotina | Claude cria, com OK do Bruno (15/12) | 4.4 | 🟡 |
| 4.6 | Testar delegação ao Codex por `@codex` numa issue real (sem copiar e colar) | Claude | 0.5 | ⬜ |
| 4.7 | Revisão semanal da documentação de fontes (contradições, fonte sem página) | Claude (rotina semanal) | 4.5 | ⬜ |
| 4.8 | Área "Equipe" no terminal existente: PRs automáticas, issues `agente:*`, saúde das fontes; "não medido" onde não houver dado | Claude | 4.5 | ⬜ |
| 4.9 | Homologação: 7 dias contra os critérios da avaliação (seção 9) | Bruno decide | 4.5–4.8 | ⬜ |

## Depois (não iniciar sem o Bruno priorizar)

- "Dias de fila" por porto: toneladas fundeadas ÷ ritmo médio de embarque.
- Line-up de Rio Grande.
- Manchetes de conflito do Geopolitical-Watch no bloco de passagens.
- IVO (decisão de 11/12 em `docs/DECISOES.md`).

---

## Como o Bruno delega uma etapa pelo celular

1. Abra a issue da etapa (o Claude escreve) e copie o link.
2. **Codex** (chatgpt.com/codex): escolha o repositório NIVON e a branch base da issue, e peça *"Execute a issue #NNN seguindo o AGENTS.md"*. Ele abre a PR.
3. **Gemini**: na PR, comente `/gemini review`, ou use o Jules apontando para a issue.
4. Volte ao Claude Code e diga *"revise a PR #NNN"*. O Claude revisa, atualiza este plano e diz se está pronta para o seu merge.

---

## Limites do histórico e particionamento

- Por decisão do dono, a primeira data de referência admitida no NIVON é **2010-01-01**, inclusive. Fontes que começaram depois mantêm seu início efetivo. As cargas descartam observações anteriores ao corte. Datas de publicação e coleta, assim como metadados de proveniência, têm significado próprio.
- As tabelas de observações com histórico longo usam partições mensais pela data de referência. Em `nivon_raw.nivon_observacoes`, o clustering permanece em `dataset_id, identidade, fingerprint` e as consultas exigem filtro de partição.
- Na seção de clima, a referência histórica passa a usar 2010–2024, com no mínimo 13 anos válidos por janela. É uma referência calculada pelo NIVON, não a normal climatológica oficial de 30 anos.

## Inteligência hidroviária (18/12/2026)

- Módulo `nivon.hidrovia` e coletor `ons_hidrologia` implementados e testados; homologação pendente da rodada no Cloud Shell. Critérios, evidências e limites em `docs/HIDROVIA_INTELIGENCIA.md`.
