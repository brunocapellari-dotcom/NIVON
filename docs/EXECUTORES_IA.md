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
- [NVIDIA NIM: perguntas frequentes (uso de avaliação)](https://docs.api.nvidia.com/nim/docs/product)
- [NVIDIA: o catálogo é experiência de avaliação](https://forums.developer.nvidia.com/t/nvidia-nim-faq/300317)
