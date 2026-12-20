# Proposta: desligar workflows antigos da main

Status: grupo A **Implementado** em 16/12/2026 (aprovado pelo Bruno); grupos B e C Proposto.

Data: 16/12/2026. Base: execuções agendadas na `main` de 16/11 a 16/12/2026 (GitHub Actions) e os arquivos de `origin/main:.github/workflows/` (61 arquivos).

## Por quê

- Decisão de 03/12/2026 (`docs/DECISOES.md`): produção roda no Cloud Scheduler + Cloud Run Job; GitHub Actions fica só para CI e verificações. A branch de trabalho já tem 5 workflows.
- Decisão de 26/10/2026: o Neon deixa de ser base de operação (os dados do Neon **não** são apagados; a migração continua pendente).
- Na main, 22 workflows ainda rodam por agenda. Alguns falham em todas as execuções; outros repetem o que o coletor novo já grava no BigQuery todo dia.

## Como (reversível)

Desligar = `gh api -X PUT repos/brunocapellari-dotcom/nivon/actions/workflows/<arquivo>/disable`. Não altera arquivo, não faz push na main, não apaga histórico nem dado. Para religar: mesmo comando com `/enable`.

Os outros 39 workflows da main só rodam por push/PR na própria main ou manualmente: não geram execução recorrente e saem de cena quando a branch nova virar a main. Ficam como estão.

## Grupo A — desligar agora (falham sempre ou nunca executam; nenhum dado depende deles)

| Workflow | 30 dias | Motivo |
|---|---|---|
| `conab-neon-ingest.yml` | 21 falhas de 21 | grava no Neon (aposentado); CONAB entra pelo coletor novo |
| `ptax-neon-private-export.yml` | 22 falhas de 22 | ponte Neon → GCP, código já removido na branch nova |
| `monitor-p0-operacao.yml` | 20 falhas de 20 | monitor do sistema antigo; o novo é `nivon_core.saude_fontes` + rotina de manutenção |
| `antt-vigia-revisoes-gcp.yml` | 3 falhas de 4 | vigia ferroviário antigo; ferrovia entra pelo coletor novo |
| `bcb-sgs11-gcp.yml` | 20 de 20 puladas | nunca executa (condição desligada) |
| `coleta-recorrente-fontes.yml` | 20 de 20 puladas | idem |
| `fontes-agro-gcp.yml` | 20 de 20 puladas | idem |
| `conab-gcp-operacao.yml` | 4 de 4 puladas | idem |
| `portal-interno-gcp.yml` | 4 de 4 puladas | idem; o arquivo já não existe na main (GitHub informa `deleted`), nada a desligar |

## Grupo B — desligar depois do deploy da branch nova (duplicam o coletor novo)

Condição: o comando do Cloud Shell rodou e a primeira rodada deixou a fonte equivalente OK em `nivon_core.saude_fontes`; e nenhum painel em uso lê a tabela antiga.

| Workflow | 30 dias | Substituto no NIVON novo |
|---|---|---|
| `ptax-bcb-direto-gcp.yml` | 22 OK | fonte `ptax` (mesma tabela `nivon_core.ptax_quotes`) e `bcb` |
| `cepea-neon-ingest.yml` | 44 OK | fonte `cepea` (grava no BigQuery; Neon aposentado) |
| `imea-neon-stage.yml` | 29 OK | fontes `imea` e `imea_boletim` |
| `antt-mdfe-catalogo.yml` | 28 OK | fonte `antt_mdfe` |
| `antt-ferrovia-gcp.yml` | 9 OK | fonte `antt_ferrovia` |
| `antt-ferrovia-snapshot.yml` | 2 OK, 2 falhas | fonte `antt_ferrovia` |
| `nivon-corredores-ferroviarios.yml` | 3 OK, 2 falhas | fonte `antt_ferrovia` |

## Grupo C — decisão do Bruno (sem substituto no NIVON novo)

| Workflow | 30 dias | O que faz | Recomendação |
|---|---|---|---|
| `maritimo-gcp-primeiro-lote.yml` | 40 OK, 9 falhas, a cada 6 h | AIS/marítimo para GCS + BigQuery; não alimenta o boletim | desligar se o marítimo não estiver em uso (custo recorrente); religa quando voltar ao plano |
| `nivon-go-live-interno.yml` | 20 OK | publica o painel operacional interno antigo | manter até o terminal privado (F2/F3/F5) substituir |
| `antaq-vigia-fontes.yml` | 28 OK | confere se as fontes da ANTAQ voltaram (hoje bloqueadas) | manter: é só leitura e avisa quando dá para coletar |
| `antt-anuario-rgi-fonte.yml` | 1 falha (mensal) | consulta mensal do RGI da ANTT | desligar se o RGI não for usado; não está no catálogo novo |
| `auditoria-gcp-readonly.yml` | 20 OK | auditoria só de leitura | manter (existe também na branch nova) |

## Efeito esperado

- Grupo A: 9 workflows a menos; cerca de 80 execuções falhas/puladas a menos por mês.
- Grupo B: 7 a menos depois do deploy; fim da gravação duplicada.
- Grupo C: depende da decisão; o marítimo sozinho são ~120 execuções por mês.
- Nenhum dado apagado; o Neon segue intacto até a decisão sobre migração.

## Execução do grupo A (16/12/2026)

8 workflows com estado `disabled_manually` conferido pela API: conab-neon-ingest, ptax-neon-private-export, monitor-p0-operacao, antt-vigia-revisoes-gcp, bcb-sgs11-gcp, coleta-recorrente-fontes, fontes-agro-gcp, conab-gcp-operacao. `portal-interno-gcp` já estava removido da main.

## Neon (16/12/2026)

O Bruno confirmou que o Neon não deve estar em uso. `cepea-neon-ingest` e `imea-neon-stage` (grupo B) foram desligados antes do deploy, porque gravavam só no Neon e CEPEA/IMEA já chegam ao BigQuery pelo coletor novo. Estado `disabled_manually` conferido pela API. Nenhum workflow agendado escreve mais no Neon; os dados do Neon continuam intactos.

## Marítimo (16/12/2026)

O Bruno pediu para desligar o marítimo. `maritimo-gcp-primeiro-lote.yml` desligado, estado `disabled_manually` conferido pela API. Pendente de conferência: o script `scripts/nivon_maritimo_cloudscheduler.sh` pode ter criado um job no Cloud Scheduler (a cada 6 h) que dispara o marítimo por fora do GitHub; o agente não tem acesso de leitura ao Scheduler e não altera o GCP. Dados já gravados no GCS/BigQuery ficam intactos.
