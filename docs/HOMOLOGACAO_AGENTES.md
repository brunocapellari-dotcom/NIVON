# NIVON | Homologação de 21/12/2026 a 03/01/2027

**Estado em 18/12 — bloqueado para operação real.** A candidata local é a árvore de trabalho de codex/correcoes-relatorios, base 465c0ba9 mais alterações locais. Ainda não há revisão implantada validada. Decisão de operação contínua em 04/01/2027, após o fechamento de 03/01 em America/Sao_Paulo. Se perder um dia, registre a lacuna e reprograme a janela de 14 dias. Nada aqui equivale a uma garantia de disponibilidade.

## Trabalho autônomo dentro da sessão

O orquestrador lê a issue ou o pedido, confirma base e arquivos, executa a rotina local e separa falhas independentes. Um responsável por correção, um parecer final independente. Não editar simultaneamente o mesmo arquivo. Registrar causa, revisão, testes, pendências e responsável. Sem revisão em ciclo. Escalar ao Bruno antes de custo, IAM, publicação, envio, merge, deploy, exclusão ou mudança de direitos.

No Cloud atual, execute `source /workspace/ativar-nivon.sh` no Bash. Isso seleciona a árvore correta, o ambiente virtual temporário e os CLIs locais. Em um clone novo, use Python 3.11, as dependências de testes de .github/workflows/testes-acessos-isolados.yml e pytest. Os programas e o ambiente virtual não estão no pacote.

```bash
python scripts/agentes_nivon.py
python scripts/agentes_nivon.py --testar diagnosticador-coletas
python scripts/agentes_nivon.py --testar equipe
python scripts/agentes_nivon.py --testar tudo
```

O primeiro comando confere nomes, skills, permissões declaradas, testes e equivalência entre perfis. O segundo seleciona um papel. O terceiro elimina testes duplicados. O último roda a suíte inteira. Falha, erro ou teste pulado resulta em código diferente de zero. CONFERIR indica os especialistas associados ao módulo. Os comandos não enviam prompts, não criam tickets e não iniciam agentes pagos.

## Perfis e controles

| Perfil | Trabalho | Dependência da etapa real |
|---|---|---|
| diagnosticador-coletas | Reproduzir falhas e corrigir adaptador | Saúde das fontes e logs autorizados |
| engenheiro-coletores | Contrato de novas fontes e parsers | Direitos e conectividade autorizada |
| engenheiro-bigquery | SQL, carga e idempotência simulada | Evidência de homologação privada |
| engenheiro-relatorios | Boletim, mapas e terminal | Renderizador e prévias |
| engenheiro-testes | Regressão e integração | Python e sockets locais |
| engenheiro-infra | Configuração local e reversão | gcloud e bq autenticados para leitura operacional |
| analista-estatistico | Análise temporal | BigQuery somente leitura |
| auditor-cobertura | Lacunas, natureza e atualização | BigQuery somente leitura |
| vigia-divulgacoes | Calendário contra ingestão | Sites oficiais e BigQuery |
| revisor-dados | Proveniência, contratos e revisão | Diff e origem comprovada |
| revisor-relatorio | Inspeção visual e editorial | Poppler e PDF privado autorizado |
| revisor-seguranca | IAM, rede e dependências | Diff e configuração sanitizada |
| auditor-arquitetura | Interfaces e dependências | Árvore completa |
| revisor-codex | Parecer por revisão | GitHub com acesso de leitura ou diff fornecido |

A edição cabe aos cinco engenheiros e ao diagnosticador no Codex. Claude planeja e revisa. No Codex os subagentes herdam a sessão e servidores MCP. Para revisão, use uma sessão separada com `codex --sandbox read-only`, sem conectores de escrita ou segredos. O perfil sozinho não impede escrita. A lista de ferramentas do Claude restringe edição direta, mas Bash também precisa de isolamento no ambiente. Servidores MCP citados precisam estar disponíveis com os nomes esperados. A instalação de bq não fornece o MCP. O plugin /codex:rescue está ausente. Usar uma sessão Codex direta autorizada até validar a delegação. Não instalar plugins externos automaticamente.

A fonte canônica é .claude/agents em conjunto com config/agentes.json e .agents/skills. Atualize as fontes e então execute `python scripts/agentes_nivon.py --sincronizar`. Isso sobrescreve apenas cópias das skills NIVON no Claude e TOML derivados. Confira o diff, execute os testes e `bash scripts/verificar_skills.sh`. A verificação estática cobre as descrições Markdown e skills, a paridade TOML é conferida pelo gerador. Os perfis de terceiros existentes não foram ativados como dependências.

## Testes reais

Antes de 21/12, Bruno confirma o candidato integrado, acesso privado com IAP, fontes críticas e direitos, calendário de dias úteis e feriados, destinatários de teste e versão de reversão. Verificar a revisão real dos jobs nivon-coletor e nivon-boletim, Scheduler, registros, limites de custo e acesso de leitura. Validar que o destinatário externo de produção não será acionado durante o piloto. Autenticar somente no ambiente privado. Não mandar chave ou token por chat.

**21 a 27/12.** Conferir coleta, preservação do bruto, MERGE, leitura de amostra, cobertura, fonte atrasada e geração de PDF. Comparar a edição ao dado de origem e verificar acesso negado sem autorização. Separar feriado de falha. Guardar evidências fora do Git.

**28/12 a 03/01.** Repetir o fluxo, testar virada de ano, semana ISO, duplicidade e atraso, reprocessamento em ambiente isolado e ensaio de reversão. Não simular falha em produção. Verificar ausência de reenvio e recuperação sem intervenção.

Para um dia encerrado, em ambiente autenticado com leitura de logs, informe todas as fontes devidas segundo a agenda aprovada. Exemplo fictício de parâmetros, sem afirmar que essas fontes vencem nessa data

```bash
python scripts/monitor_homologacao.py 2026-12-21 --fonte conab --fonte bcb --boletim sim
```

A leitura usa o projeto nivon-data sem disparar jobs. Código 0 indica logs compatíveis com as fontes informadas e exatamente um envio registrado para a edição do dia quando previsto. Use nao quando nenhum envio normal for esperado. Código 1 exige investigação. Código 2 indica bloqueio ou entrada inválida. Uma execução de teste não comprova envio normal. Falhas recuperadas no mesmo dia também exigem conferência. A rotina não valida destinatário, conteúdo, recebimento, agenda, cobertura de todas as fontes existentes ou dados no BigQuery. Não há agendamento novo ativo.

**Registro diário privado** — data, revisão, execuções, esperadas/recebidas, atrasadas e motivo, reconciliação RAW/BigQuery, edição e PDFs, recebimento, acesso privado, custo, incidente, responsável, evidência e situação. Sem evidência, marcar BLOQUEADO.

**Decisão de 04/01.** Exigir 14 registros completos, nenhuma falha crítica aberta, todas as fontes críticas devidas conciliadas ou atrasos oficiais documentados, todas as entregas previstas confirmadas sem duplicidade, zero exposição, custo dentro do aprovado e reversão ensaiada. Se falhar, manter a última versão aprovada. A decisão de produção continua com Bruno.

## Referências consultadas

- [OpenAI Codex — subagentes](https://developers.openai.com/codex/subagents/) para TOML, herança e limites.
- [Claude Code — subagentes](https://code.claude.com/docs/en/sub-agents) para ferramentas e carregamento de skills.
- [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) para divisão de responsabilidades, transferência e controles.
- [Anthropic Skills](https://github.com/anthropics/skills) para skills autocontidas.
- [Google Agent Starter Pack](https://github.com/GoogleCloudPlatform/agent-starter-pack) indica migração para Agents CLI. Evitamos depender do pacote descontinuado.

Não incorporamos frameworks ou prompts externos. A automação usa os testes existentes, o Cloud Logging e a biblioteca padrão.
