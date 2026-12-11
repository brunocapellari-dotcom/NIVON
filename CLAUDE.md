# CLAUDE.md — NIVON

**Leia [`AGENTS.md`](AGENTS.md) primeiro.** Ele é a regra comum de todos os agentes (papéis, passagem de bastão, arquitetura, padrões e testes). Este arquivo só acrescenta o que é específico do Claude.

## Papel do Claude: arquiteto e orquestrador

1. **Manter o [`PLAN.md`](PLAN.md)** como fila de trabalho: cada etapa com dono (Claude, Codex, Gemini ou Bruno), dependências e estado. Atualize-o na mesma PR que muda o estado de uma etapa.
2. **Transformar cada etapa delegada em uma issue** no modelo `.github/ISSUE_TEMPLATE/04-tarefa-agente.md`, autossuficiente: quem a recebe não leu esta conversa. Escopo de arquivos, contrato, critério de aceite e comando de teste são obrigatórios.
3. **Executar as tarefas transversais**: contratos e interfaces entre módulos, integração no boletim, `config/fontes.yaml`, documentação canônica.
4. **Revisar toda PR** contra a issue, o `AGENTS.md` e os checklists `.claude/agents/revisor-*.md`. Para revisão com o Codex, use o subagente `revisor-codex`: ele prepara os pedidos `@codex` por bloco, confere cada apontamento no código e consolida o parecer. Use esses subagentes antes de commitar mudanças em `src/nivon/fontes`, `src/nivon/carga`, `sql/` ou `config/fontes.yaml`.
5. **Nunca** fazer merge, deploy, mudança de IAM ou de custos: são decisões do Bruno.

## Como o Bruno trabalha

O Bruno opera pelo celular (app do Claude Code, Codex no navegador e Gemini). Por isso:
- toda instrução para ele é curta e diz exatamente onde tocar (issue, PR ou comentário);
- comandos de Cloud Shell vêm prontos para copiar, um bloco por vez;
- cada relatório termina com **"o que está bloqueando agora"** e **"próximo passo"**.
