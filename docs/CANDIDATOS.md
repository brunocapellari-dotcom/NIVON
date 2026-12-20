# Ferramentas candidatas

Fila do `curador-equipe`. Cada item passa pelos 7 critérios da ficha dele, e só um TESTAR segue para o portão de `docs/DECISOES.md` (10/12/2026). Estrelas e promessas de vídeo não contam.

Primeira triagem em 19/12/2026, a partir de vídeos e prints de redes sociais enviados pelo Bruno.

| Candidato | O que é | Veredito | Motivo |
|---|---|---|---|
| codex-plugin-cc (openai/codex-plugin-cc) | Plugin oficial que chama o Codex de dentro do Claude Code (`/codex:rescue`, `/codex:review`) | TESTAR | É o plugin que o `CLAUDE.md` já exige e que hoje está ausente. Destrava a delegação ao Codex sem copiar e colar. Licença Apache-2.0; usa a cota do plano do ChatGPT |
| Context7 (upstash/context7) | Documentação atualizada de bibliotecas para os executores | TESTAR | Reduz erro de API antiga (pandas, BigQuery, pdfplumber). Envia só o nome da biblioteca e a pergunta. Conferir a cota gratuita |
| Modelos abertos (Qwen, DeepSeek, Mistral) | Modelos de pesos abertos | TESTAR | Entram como opções no teste comparativo do executor NVIDIA (`docs/EXECUTORES_IA.md`), não como ferramenta separada |
| CodeFactor (app do GitHub) | Revisão automática de código em cada commit e PR | ESPERAR | Plano Comunidade é R$ 0 para repositório público, mas é um app de terceiro com acesso de escrita ao repositório (status e comentários) e tem correção automática, que teria de ficar desligada. O NIVON já tem revisores, `@codex review` e 1448 testes. Volta se o curador mostrar problema de qualidade de código escapando das revisões |
| ruff (linter de Python) | Análise estática local: erros, imports mortos, complexidade | TESTAR | O repositório não tem nenhum linter hoje. Cobre a lacuna real que o CodeFactor cobriria, sem dar acesso a terceiro: roda na máquina e no CI existente, sem workflow novo. Dependência nova, então versão fixada num extra do `pyproject.toml` e começo só com as regras de erro |
| Playwright (MCP ou CLI) | Automação de navegador para testar páginas | ESPERAR | Útil para conferir o terminal e a área "Equipe" (etapa 4.8) quando existirem. Hoje o `revisor-relatorio` confere PDF com `pdftoppm` |
| skill-creator e MCP Builder (anthropics/skills) | Criar skills e conectores | JÁ TEM | Já disponíveis no Claude. O curador usa quando propuser skill nova |
| GitHub MCP | Conector do GitHub | JÁ TEM | Já conectado |
| Planning with Files, Task Master, Linear, Superpowers | Planejamento e fila de tarefas | JÁ TEM | `PLAN.md`, issues e `AGENTS.md` cumprem esse papel. Superpowers traria regras concorrentes às do projeto |
| Claude Mem, Mem Search, Obsidian | Memória entre sessões, segundo cérebro | RECUSAR | Regra do projeto: o estado fica no GitHub, não na memória de uma ferramenta (`AGENTS.md`, seção 3) |
| ponytail | Regras de menor mudança | JÁ TEM | Adotado como texto em 16/12/2026 |
| PostgreSQL, Supabase | Banco de dados | RECUSAR | O banco é só BigQuery, que já tem conector |
| Sequential Thinking | Raciocínio passo a passo | RECUSAR | Os modelos atuais já fazem isso; não resolve nenhuma lacuna |
| caveman | Respostas curtas para gastar menos token | JÁ TEM | A resposta final de 8 linhas do modelo de prompt já resolve, sem mudar o estilo das revisões |
| office skills, frontend-design | Documentos e páginas | JÁ TEM | Já existem como skills do Claude |
| graphify | Mapa do código | RECUSAR | Recusado em 10/12/2026: altera regras e hooks sozinho |
| Agent Browser (vercel-labs) | Navegação automática | RECUSAR | Recusado em 10/12/2026: risco de contornar bloqueio |
| Roteador para 300+ provedores (vídeo de plugins) | Troca de modelo entre provedores | RECUSAR | Mesmo motivo do freellmapi, recusado em 10/12/2026: espalha dados por dezenas de provedores |
| Pacote de 24 agent skills (vídeo de plugins, nome não aparece na tela) | Skills para planejar, programar, testar e publicar | ESPERAR | Sem o nome não dá para passar pelos critérios. O ciclo que ele promete já existe no `AGENTS.md` e nos 15 agentes; volta à fila quando o nome for informado |
| FreeModel.in | "1 milhão de tokens grátis" com verificação pelo Telegram, configurado no Claude como inferência de terceiro | RECUSAR | Provedor desconhecido recebendo o código e o contexto das sessões; verificação por Telegram e chave de terceiro dentro do Claude |
| GitDiagram, gitreverse | Transformam um repositório em diagrama ou prompt | ESPERAR | O repositório é público, então não há vazamento. Ganho pequeno: o `AGENTS.md` já orienta quem chega |
| Firecrawl, Apify, Perplexity, Composio, Zapier | Raspagem, pesquisa e automação | RECUSAR | A coleta do NIVON é própria e fail-closed. Firecrawl só com aprovação de domínio, custo e acesso, como já diz a skill `nivon-coleta-qualidade` |
| n8n (auto-hospedado) | Fluxos de automação visuais | ESPERAR | Duplicaria o Cloud Scheduler, a rotina do Claude e o GitHub, e guardaria lógica e credenciais fora do Git num servidor a mais para manter. Volta à fila só se a fase 3 (resumo diário de decisões) precisar de um canal que o aviso no celular não cubra |
| Vercel | Hospedagem | RECUSAR | Regra: só Google Cloud |
| Sentry | Monitoramento de erros | ESPERAR | O Cloud Logging já cobre. Só volta se ele não bastar |
| Figma, Stripe, Shopify, PostHog, Granola, Slack, Notion | Conectores de produto, pagamento e escritório | RECUSAR | Não se aplicam ao NIVON (uso interno, sem loja, sem site público) |
| Marketing Skills, Claude SEO, UI UX Pro Max, web-design-guidelines, hyperframes, gstack, financial-services, claude-for-legal | Skills de outras áreas | RECUSAR | Fora do escopo do projeto |
| find-skills | Busca de skills | JÁ TEM | Só como busca, nunca instala (decisão de 10/12/2026) |
| Awesome Claude Code, wshobson/agents, claude-code-templates, claude-skills | Catálogos de agentes e skills | ESPERAR | O curador usa como fonte de busca. Nunca se instala em bloco |
