# Executores de IA do NIVON

Conferido em 19/12/2026. Cotas e termos mudam sem aviso: confira a página de origem (fim deste arquivo) antes de depender de um número.

## Quem executa o quê

| Executor | Custo | Cota | Usa para | Não usa para |
|---|---|---|---|---|
| Codex | Plano do ChatGPT que o Bruno já usa | A do plano | Executor padrão. Contrato de dados, carga, coletores, `config/` | — |
| Jules (Gemini) | R$ 0 | 15 tarefas a cada 24 horas, 3 ao mesmo tempo | Tarefas isoladas com teste claro; segunda opinião em PR grande | Tarefa que divide arquivo com outra issue aberta |
| Executor NVIDIA (catálogo build.nvidia.com) | R$ 0, uso de avaliação | Limite por minuto, varia por modelo e não é publicado | Testes, fixtures, documentação, correções pequenas | Produção, contrato de dados, carga, segurança, `config/`, `.github/` |
| Antigravity (Google) | R$ 0 com cota semanal | Semanal | Opcional, para o Bruno no notebook | Automação |

O Gemini Code Assist no GitHub para contas pessoais foi encerrado em 17/07/2026, e o login pessoal do Gemini CLI parou em 18/06/2026. Não use `/gemini review` nem o Gemini CLI com conta pessoal.

## Modelo por agente

Regra: o modelo mais forte só onde um erro custa caro e passa despercebido; o mais barato onde o trabalho é comparar listas. O Claude planeja e revisa; o Codex executa. Por isso cada agente tem um modelo de cada lado, definido em `config/agentes.json` (Codex) e no cabeçalho de `.claude/agents/*.md` (Claude). `scripts/agentes_nivon.py` recusa valor fora da lista.

| Agente | Claude | Codex (modelo · esforço) | Motivo |
|---|---|---|---|
| `coordenador-geral` (C0) | sonnet | sol · medium | Concilia a fila e cobra; não decide nem executa |
| `especialista-sistemas` (S1) | opus | astra · high | Chamado só em falha difícil entre camadas |
| `especialista-agro` (S2) | opus | astra · medium | Chamado só quando a conclusão cruza vários elos da cadeia |
| `revisor-dados` | opus | sol · high | Último filtro contra ausência virando zero e natureza errada |
| `revisor-seguranca` | opus | sol · high | Último filtro contra segredo, IAM e workflow inseguro |
| `auditor-arquitetura` | opus | astra · medium | Mudança entre módulos; raro e caro de errar |
| `diagnosticador-coletas` | sonnet | astra · medium | Causa raiz entre várias camadas; no Claude só planeja |
| `engenheiro-bigquery` | sonnet | sol · high | Carga idempotente; erro duplica ou apaga histórico |
| `engenheiro-infra` | sonnet | sol · high | Mexe perto de IAM e agendamento |
| `engenheiro-coletores` | sonnet | sol · medium | Padrão bem definido em `nivon-coletor` |
| `engenheiro-relatorios` | sonnet | sol · medium | Saída visual conferida pelo `revisor-relatorio` |
| `engenheiro-testes` | sonnet | sol · medium | Casos mínimos e regressão |
| `revisor-relatorio` | sonnet | sol · medium | Conferência visual e de rótulos |
| `revisor-codex` | sonnet | sol · medium | Consolida apontamentos já feitos |
| `analista-estatistico` | sonnet | sol · medium | Cálculo com fonte e data |
| `curador-equipe` | sonnet | sol · medium | Relatório semanal com evidência |
| `vigia-divulgacoes` | haiku | luna · low | Comparar calendário com o banco |
| `auditor-cobertura` | haiku | luna · low | Contar lacunas e duplicados |

Nomes completos no Codex: `gpt-6.3-astra` (investigação complexa), `gpt-6.2-sol` (dia a dia), `gpt-6-luna` (rápido e barato). Se o plano do ChatGPT não oferecer um deles, troque o valor em `config/agentes.json` e rode `python scripts/agentes_nivon.py --sincronizar`.

No Claude, o modelo do arquivo pode ser trocado na hora da chamada: num caso difícil (procedimento S1), o Claude pode subir um agente para `opus`. A sessão principal do Claude Code, que planeja e revisa, fica a critério do Bruno.

## Para quem vai cada tarefa

1. Toca contrato de dados, carga, `config/`, segurança ou `.github/`: Codex.
2. Tarefa isolada, com teste claro e arquivos que nenhuma outra issue aberta toca: Jules, se houver vaga na cota do dia.
3. Tarefa pequena desse mesmo tipo (testes, fixtures, documentação): executor NVIDIA, depois de ligado.
4. Nenhum executor com vaga: a issue espera na fila. Nunca se paga para furar a fila.

Toda entrega passa pela revisão do Claude. Entrega do executor NVIDIA também passa por `@codex review` enquanto ele for experimental.

## Regras de dado

- Só vai para Jules, NVIDIA ou API do Gemini o que já está no repositório público. Nunca: arquivo de fretes, resultado do BigQuery, log, e-mail, chave ou token.
- Nas contas gratuitas, Google e NVIDIA podem usar o que recebem para melhorar os próprios produtos.
- O catálogo da NVIDIA é de avaliação (protótipo, desenvolvimento, teste). Nada do coletor nem do boletim em produção chama a NVIDIA.
- Chaves (`NVIDIA_API_KEY`, `GEMINI_API_KEY`) ficam só na variável de ambiente da máquina que roda o executor, nunca no Git.

## Como ligar (Bruno, uma vez)

**Jules**
1. Entre em jules.google com a conta Google.
2. Conecte o GitHub e libere só o repositório NIVON.
3. Para cada issue `agente:gemini`: abra o Jules, escolha o NIVON e a branch base da issue e peça "Execute a issue #NNN seguindo o AGENTS.md".

**Executor NVIDIA** (fica desligado até passar pelo portão)
1. Em build.nvidia.com, crie a conta do NVIDIA Developer Program e gere a chave (começa com `nvapi-`). Guarde fora do GitHub.
2. A ferramenta que usa a chave (por exemplo OpenCode ou Aider) é de terceiros. Antes de entrar, passa pelo portão de `docs/DECISOES.md` (10/12/2026): leitura integral, `scripts/verificar_skills.sh` quando couber, aprovação do Bruno e commit fixado em `.claude/skills/ORIGEM.md`.
3. O modelo é escolhido num teste com 3 issues pequenas já resolvidas pelo Codex, comparando diff, testes e tempo.

## Pendências (viram issues)

- Executor NVIDIA: escolher a ferramenta, passar pelo portão e criar `scripts/delegar_nvidia.sh` no molde de `scripts/delegar_codex.sh`.
- Segunda opinião do Gemini por API: script que manda o diff público da PR ao Gemini com as diretrizes de revisão do `AGENTS.md` e devolve o parecer. Roda na sessão do Claude, sem workflow novo.

## Fontes

- [Jules: limites de uso](https://jules.google/docs/usage-limits/)
- [Encerramento do Gemini Code Assist no GitHub para contas pessoais](https://developers.google.com/gemini-code-assist/docs/deprecations/consumer-code-review)
- [Gemini Code Assist: perguntas frequentes (fim do login pessoal no CLI)](https://developers.google.com/gemini-code-assist/resources/faqs)
- [Gemini API: preços e uso dos dados na conta gratuita](https://ai.google.dev/pricing)
- [Claude Code: modelo dos subagentes](https://code.claude.com/docs/en/sub-agents)
- [Codex: subagentes e modelos](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [NVIDIA NIM: perguntas frequentes (uso de avaliação)](https://docs.api.nvidia.com/nim/docs/product)
- [NVIDIA: o catálogo é experiência de avaliação](https://forums.developer.nvidia.com/t/nvidia-nim-faq/300317)
