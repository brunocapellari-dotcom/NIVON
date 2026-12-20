# NIVON — inteligência do agronegócio e logística

Plataforma de inteligência sobre agricultura, pecuária, preços, transporte de granéis, portos, clima e cadeias de suprimento. A utilização e a redistribuição de cada fonte dependem de seus respectivos direitos, inclusive quando houver aplicação comercial.

> **Comece por [docs/historico/RELATORIO_ALINHAMENTO_20261203.md](docs/historico/RELATORIO_ALINHAMENTO_20261203.md)** (escopo aprovado), [docs/BOLETIM_ESPECIFICACAO.md](docs/BOLETIM_ESPECIFICACAO.md) (produto) e [docs/DEPLOY_CLOUD_SHELL.md](docs/DEPLOY_CLOUD_SHELL.md) (produção).

## Situação do projeto (26/10/2026)
**Em reorganização. Go-live e acesso privado NÃO comprovados por esta documentação.** A verdade operacional é o código mesclado na `main`, evidências dos testes e o estado conferido diretamente no Google Cloud; PR aberta, plano e teste sintético não significam produção.

A direção técnica e revisão das cinco frentes cabe a Claude. Bruno decide merges, autorização de `producao`, gastos, IAM e configurações do GitHub. Os executores só alteram os arquivos das suas frentes.

## Decisões vigentes
- **Um único provedor de execução:** Google Cloud. Não usar Vercel. O código da ponte Neon foi removido (03/12/2026); desligar o projeto Neon é decisão do dono.
- **Topologia:** coletor Cloud Run Job agendado pelo Cloud Scheduler; GitHub Actions só para CI e verificações (hoje 4 workflows e 8 variáveis, limite 6/8 testado); catálogo único `config/fontes.yaml`.
- Código modular em `src/nivon/`: `nucleo/` (catálogo, referências), `carga/` (coletor e cadeia RAW→BigQuery), `terminal/` (montador do boletim), `experimental/` (fora do escopo do boletim). `fontes/`, `analise/` e `ops/` recebem os módulos à medida que forem portados.
- Dados verdadeiros separados de sintéticos, preservando fonte, quatro datas, unidade, revisão, situação e direitos de uso. Dado ausente não equivale a zero.
- Meta financeira **R$ 0**, nunca garantia de ausência de custos: nenhum recurso pago nem alteração de IAM sem autorização.
- Este repositório **público** deve conter apenas código, documentação publicável e dados sintéticos; não publicar credenciais, dados privados ou séries protegidas.
- CEPEA somente para uso interno autorizado; licença de consulta não implica redistribuição.

## Documentos de referência
- [Arquitetura — provisória](docs/ARQUITETURA.md)
- [Operação — provisória](docs/OPERACAO.md)
- [Decisões](docs/DECISOES.md)
- [Especificação do boletim](docs/BOLETIM_ESPECIFICACAO.md)
- [Produção pelo Cloud Shell](docs/DEPLOY_CLOUD_SHELL.md)
- [Arquivo de documentos anteriores](docs/historico/)

## Fluxo de contribuição
Abrir issue → escolher `frente:F1` a `frente:F5` → implementar somente no escopo → apresentar relatório verificável na PR → revisão de Claude → merge manual de Bruno. Fechar PRs antigas e apagar branches somente com **APROVADO** explícito.

**Importante:** o repositório público não concede automaticamente licença aberta sobre o código. Respeitar licenças dos componentes e termos das fontes.
