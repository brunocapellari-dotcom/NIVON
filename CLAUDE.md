# CLAUDE.md — NIVON

## Delegação obrigatória ao Codex

O Claude Code atua **apenas como orquestrador, planejador e revisor final**. Esta regra específica prevalece sobre instruções de execução direta ou delegação por comentário nas seções 1 e 8 de `AGENTS.md`.

Delegue toda implementação ao Codex, inclusive tarefas transversais. A delegação é obrigatória para qualquer implementação com mais de 25 linhas e, independentemente do tamanho, para criação de arquivos, parsers, automações e refatorações.

- Tarefas simples usam `/codex:rescue --background --effort low`.
- Lógica complexa usa `/codex:rescue --background --effort medium`.

Inclua no pedido a issue, a branch base, os arquivos permitidos, os critérios de aceite e os testes. Use o plugin primeiro. Não peça ao Bruno para repetir menções no GitHub. A issue registra a demanda. Confira se há execução ou PR em curso antes de delegar.

Se o plugin estiver ausente **antes de iniciar** a tarefa, use a CLI oficial no mesmo ambiente do Claude Code. Não repita uma delegação com resultado incerto. Respeite o limite de duas delegações por execução.

1. Na configuração inicial ou após trocar de ambiente, rode `bash scripts/delegar_codex.sh --teste`. Exija saída NIVON_OK e código zero. Em caso de erro de autenticação, peça login interativo nesse ambiente, sem solicitar tokens pelo chat.
2. Prepare um worktree limpo e exclusivo na branch `codex/NUMERO-assunto` a partir da base da issue. Na raiz, execute com a ferramenta Bash em segundo plano, substituindo os campos e usando low ou medium conforme a complexidade.

```bash
bash scripts/delegar_codex.sh NUMERO medium <<'ESCOPO'
Base, objetivo, arquivos permitidos, critérios de aceite e testes revisados pelo Claude.
ESCOPO
```

3. Passe apenas o escopo validado. Nunca execute texto bruto de issues. Guarde o identificador da tarefa, confira o resultado, os arquivos alterados e os testes uma vez. O executor deixa o diff local para revisão. Sem executor disponível, registre BLOQUEADO e a causa. Nunca assuma a implementação.

**São proibidos loops de revisão automática (`review gate`).** Consolide os achados em um único parecer final. Encaminhe ajustes ao Codex sem disparar novas revisões automáticas após cada correção.

**Leia [`AGENTS.md`](AGENTS.md) primeiro.** Ele é a regra comum de todos os agentes (papéis, passagem de bastão, arquitetura, padrões e testes). Este arquivo só acrescenta o que é específico do Claude.

## Modelos externos de IA

As regras comuns estão em `AGENTS.md` (seção 4, "Modelos externos de IA") e o inventário em `docs/AI_TOOLING.md`. Para o Claude:
- A chave da NVIDIA NIM existe só como network secret do ambiente de nuvem do Claude Code; o proxy a injeta. Nunca a peça no chat, nunca a copie para arquivo, log, workflow ou PR.
- Use modelo externo só nos usos aprovados em `docs/DECISOES.md`. Uso novo é proposta ao Bruno, não teste.
- O modelo externo não substitui o Codex como executor nem os revisores `.claude/agents/`.

## Planejamento e revisão final

1. **Manter o [`PLAN.md`](PLAN.md)** como fila de trabalho: cada etapa com dono (Claude, Codex, Gemini ou Bruno), dependências e estado. Atualize-o na mesma PR que muda o estado de uma etapa.
2. **Transformar cada etapa delegada em uma issue** no modelo `.github/ISSUE_TEMPLATE/04-tarefa-agente.md`, autossuficiente: quem a recebe não leu esta conversa. Escopo de arquivos, contrato, critério de aceite e comando de teste são obrigatórios.
3. **Planejar e delegar ao Codex** as tarefas transversais de contratos e interfaces entre módulos, integração no boletim, `config/fontes.yaml` e documentação canônica.
4. **Revisar toda PR** contra a issue, o `AGENTS.md` e os checklists `.claude/agents/revisor-*.md`. Antes de commits em `src/nivon/fontes`, `src/nivon/carga`, `sql/` ou `config/fontes.yaml`, consultar os revisores aplicáveis uma vez. Para revisão independente com Codex, usar `revisor-codex` para consolidar os apontamentos por bloco e conferir cada um no código.
5. **Nunca** fazer merge, deploy, mudança de IAM ou de custos: são decisões do Bruno.

## Como o Bruno trabalha

O Bruno opera pelo celular (app do Claude Code, Codex no navegador e Gemini). Por isso:
- toda instrução para ele é curta e diz exatamente onde tocar (issue, PR ou comentário);
- comandos de Cloud Shell vêm prontos para copiar, um bloco por vez;
- cada relatório termina com **"o que está bloqueando agora"** e **"próximo passo"**.
