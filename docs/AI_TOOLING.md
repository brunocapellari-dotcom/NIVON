# Ferramentas de IA do NIVON

Este é o inventário único das ferramentas de IA do NIVON, com regras na seção 4 de `AGENTS.md` e decisões em `docs/DECISOES.md`.

| Ferramenta | Papel | Onde roda | Estado | Limites |
|---|---|---|---|---|
| Claude Code | orquestrador, planejador e revisor final | sessão e rotina na nuvem | ativo | não faz merge, deploy, IAM nem gasto (`CLAUDE.md`) |
| Codex | executor das issues; revisão independente | `scripts/delegar_codex.sh` (plano ChatGPT) | ativo | só arquivos permitidos da issue; sem commit, push ou merge |
| Subagentes `.claude/agents/` | revisores e diagnóstico por bloco | sessão do Claude | ativo | ver ficha de cada um |
| Gemini Code Assist | revisor automático de PR no GitHub | app do GitHub | ativo | só comenta; não edita branch |
| NVIDIA NIM: `qwen/qwen4-35b-a3b` | revisão visual das prévias dos relatórios | scripts/revisar_visual.py | consultivo | só prévias com dados de teste |
| NVIDIA NIM: `nvidia/nemotron-3.5-decision-8b` | tema, sentimento e relevância para MT nas notícias RSS | ingestão pública de RSS | aprovado, não implementado | regra determinística como alternativa |
| NVIDIA NIM: IVO (comentário do dia) | redação a partir de números já calculados | — | adiado | só séries públicas; verificador de números |

## Revisão visual das prévias sintéticas

Com o extra `relatorio`, `pdftoppm` e `NVIDIA_API_KEY` no ambiente, execute na raiz do projeto

```bash
PYTHONPATH=src python scripts/revisar_visual.py --relatorio portos --max-paginas 2
```

Sem filtro, percorre todos os relatórios até o limite global de 20 páginas por padrão.
Apenas PNGs sintéticos seguem para a NVIDIA. O script imprime a pasta temporária de
`revisao.json` e `revisao.md`. Use `--saida` para escolher uma pasta fora do repositório.
Sem chave, retorna `BLOQUEADO` com código 0. Confira manualmente os achados, os descartes
e as páginas marcadas como `INVALIDO` ou `INDISPONIVEL`.

## Como adotar uma ferramenta nova

A adoção exige registro em `docs/DECISOES.md`, aprovação do Bruno e revisão de segurança pelo `revisor-seguranca`.
Para skills e plugins, siga também o portão da seção 8 de `AGENTS.md`, com SkillSpector, leitura integral e registro do commit fixado.

## Não adotados

- Extração de dados reais por LLM pelo risco de expor dados restritos e inventar números.
- Executor de testes paralelo porque duplica o trabalho do Codex.
- Nemotron Super VL por estar em acesso antecipado.
