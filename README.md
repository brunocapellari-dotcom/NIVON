# NIVON

O NIVON coleta dados públicos e autorizados do agronegócio e da logística e gera um boletim diário de uso próprio.

## Situação
O produto atual é o boletim. O terminal web está fora da fila. Acompanhe o andamento em [PLAN.md](PLAN.md).
Até a PR #352 ser mesclada, o código vigente está na branch `feat/refatoracao-arquitetura-nivon`.

## Como funciona
Cloud Scheduler → coletor no Cloud Run Job → dados brutos no GCS e dados estruturados no BigQuery → boletim.
O GitHub Actions serve apenas para CI e verificações.

## Pastas
| Local | Pastas | Conteúdo |
| --- | --- | --- |
| Raiz | `src/`, `tests/`, `requirements/` | Código, testes e dependências |
| Raiz | `config/`, `docs/` | Configuração e documentação |
| Raiz | `database/`, `sql/` | Estruturas do BigQuery e consultas SQL |
| Raiz | `infra/`, `scripts/`, `.github/` | Infraestrutura, scripts e automações do GitHub |
| Raiz | `.agents/`, `.claude/`, `.codex/`, `.gemini/` | Instruções e recursos para agentes |
| `src/nivon/` | `nucleo/`, `fontes/`, `carga/` | Catálogo, adaptadores e coleta |
| `src/nivon/` | `hidrovia/`, `maritime/` | Navegação fluvial e marítima |
| `src/nivon/` | `terminal/`, `portal_static/`, `experimental/` | Relatórios do boletim, arquivos do portal e experimentos |

## Por onde começar
1. Leia as regras em [AGENTS.md](AGENTS.md) e a fila de trabalho em [PLAN.md](PLAN.md).
2. Consulte a [especificação do boletim](docs/BOLETIM_ESPECIFICACAO.md) e o [registro de decisões](docs/DECISOES.md).
3. Veja o [guia de deploy pelo Cloud Shell](docs/DEPLOY_CLOUD_SHELL.md) e o [catálogo de fontes](config/fontes.yaml).

A pasta [docs/historico/](docs/historico/) serve como arquivo.

## Testes
```bash
python -m compileall -q src tests scripts
PYTHONPATH=src python -m unittest discover -s tests -q
```

## Regras
- O repositório é público. Não inclua credenciais, dados reais ou séries protegidas.
- Ausência não é zero. Os dados do CEPEA são de uso interno autorizado apenas.
- A meta de custo é R$ 0. Bruno decide sobre merge, deploy, IAM e gastos.
- Cada contribuição segue a regra de 1 issue = 1 branch = 1 PR.

## Licença
O acesso público ao repositório não concede licença aberta. Respeite os termos das fontes e as licenças dos componentes.
