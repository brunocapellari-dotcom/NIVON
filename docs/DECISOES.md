# Registro de decisões — NIVON

Fonte de verdade para decisões do proprietário durante a reorganização. Registrar futuras alterações com data, autor e impacto; não confundir decisão com implementação concluída.

| Data | Decisão do proprietário | Consequência e estado |
|---|---|---|
| 25/10/2026 | Não utilizar Vercel no NIVON. | Google Cloud é o destino exclusivo de execução; remoção do legado é trabalho técnico **pendente**. |
| 26/10/2026 | Concentrar o NIVON em Google Cloud; GitHub para versionamento e gestão. | Sem frontends ou bancos paralelos como novas fontes canônicas. |
| 26/10/2026 | Retirar Neon como base de operação. | Migração e reconciliação com BigQuery **pendentes**; não desligar nem apagar dados sem autorização. |
| 26/10/2026 | CEPEA restrito ao uso interno autorizado. | Não redistribuir séries ou arquivos no repositório público; respeitar termos da fonte. |
| 26/10/2026 | Buscar operação com custo de **R$ 0**. | Meta, não garantia; quaisquer custos devem ser revisados e aprovados pelo proprietário. |
| 26/10/2026 | Repositório público somente com código e dados sintéticos, além de documentação publicável. | Não publicar credenciais, dados privados ou bases reais sem direitos de redistribuição. |
| 26/10/2026 | Reorganização em cinco frentes, Claude na direção técnica e Bruno nas decisões de merge e produção. | Fechamentos de PRs e exclusões de branches exigem `APROVADO`; execução segregada por arquivos. |
| 26/10/2026 | Alvo de simplificação: no máximo seis workflows, oito variáveis, um terminal IAP e um coletor Cloud Run Job. | Critérios-alvo até verificação da `main` e do ambiente, não estado atual. |
| 03/12/2026 | Aprovado o Relatório de Alinhamento (`docs/RELATORIO_ALINHAMENTO_20261203.md`): escopo = Boletim Diário + IA preditiva (7/15/30 dias). | `modo_distribuicao` interno/externo em `config/fontes.yaml`; prêmio Paranaguá `uso_interno_ia`; cotas ANA em `config/cotas_referencia_ana.yaml`; bucket em São Paulo; alerta de orçamento R$ 1; backfill 5–10 anos só das séries do boletim e alvos da IA; teste de IAM **não** é afrouxado. |
| 03/12/2026 | Produção agendada no Cloud Scheduler + Cloud Run Job; GitHub Actions só para CI e verificações (≤ 6 workflows, ≤ 8 variáveis). | Branch `feat/refatoracao-arquitetura-nivon`: 4 workflows, 8 variáveis, verificados por `tests/test_workflows_politica.py`. Código da ponte Neon removido; desligar/apagar o projeto Neon continua decisão do dono. |
| 03/12/2026 | Rodovias (DNIT/PRF) fora do boletim. | Fonte e módulo retirados de `config/fontes.yaml`. |
| 03/12/2026 | Coletor de fretes a partir de grupos de WhatsApp de transportadoras: **ideia futura**, só depois que o boletim diário estiver rodando 100%. | Desenho preliminar: captura de notificações no Android (MacroDroid) → endpoint Cloud Run com chave → extração estruturada (regex + LLM barato), dedupe, R$/t por rota, série separada "frete ofertado em grupos"; nomes/telefones removidos antes de gravar (LGPD). Não iniciado. |
| 03/12/2026 | Mercado no site Notícias Agrícolas: **não** (Cloudflare bloqueia coletores; republica dados de terceiros). Brent ganha reserva oficial. | `brent_eia.brent_spot` (EIA RBRTE via FRED, domínio público) declarada como `fallback` de `brent.brent_c1`; o boletim só a usa quando o BZ=F falta e a reserva é mais recente, com etiqueta "Reserva: Brent spot (EIA) de dd/mm". Spot ≠ contrato futuro: série própria, nunca gravada como BZ=F. |
| 03/12/2026 | ANEC (Shipment Flow semanal, dados Cargonave) aprovada como fonte de **uso interno**. | Termos de uso não explícitos (`uso_interno_ia`, nunca no modo externo). PDF público lido por posição de coluna (pdfplumber, extra `pdf`); semana corrente e mês com * = PROJETADO; soma dos portos conferida com o TOTAL. |
| 03/12/2026 | Pedágio das rotas automatizado (Bruno). | Praças por rota = base aberta Sem Parar (CC BY 4.0) cruzada com o trajeto OSRM forçado pelo tronco BR-163/364 (Lucas, Nova Mutum, Jangada, Jaciara); tarifa = página oficial ANTT de cada concessão, linha 6 eixos ÷ 6. Resultado em 03/12: Sorriso–Rondonópolis R$ 46,80/eixo, Sinop–Miritituba R$ 100,00 (Trairão R$ 78,40/eixo), Sorriso–Paranaguá R$ 199,10, Sorriso–Uberaba R$ 69,50. Sorriso–Santos = None (10 praças de SP; ARTESP bloqueia coletores, não contornado). Sapezal–Porto Velho = None (nenhuma praça na base). Rodovias estaduais fora de SP não cobertas pela base ficam listadas por rota para revisão. |

## Decisões futuras
Usar formato `AAAA-MM-DD — decisão — responsável — motivação — impactos — evidência/PR — status`. Nenhum plano de executor substitui autorização do proprietário.
