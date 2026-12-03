# Workflows de uso único removidos em 03/12/2026

Cumpriram papel pontual (backfill, prova, piloto, bootstrap) ou foram substituídos pelo Cloud Run Job `nivon-coletor` (deploy e agenda marítimos). Nenhum tinha agenda (cron) ou teste de política.

Para recuperar um deles: `git show 2d32c423b1aa8012d0673060db25ee99331509db:.github/workflows/<nome>.yml`.

- `antaq-fonte-secundaria-prova`: NIVON - Prova secundaria de hidrovias ANTAQ
- `antt-ferrovia-backfill`: NIVON - Backfill historico ferroviario ANTT
- `backfill-fontes-gcp`: NIVON - Backfill historico por ano
- `bootstrap-agro-staging-gcp`: NIVON - Validar ou criar tabela staging agro
- `bootstrap-tabelas-gcp`: NIVON - Preparar tabelas Google Cloud
- `conab-coleta-real-pontual`: NIVON - Coleta oficial CONAB agora
- `hidromet-prova-publica`: NIVON - Prova pontual APIs hidrometeorologicas publicas
- `maritimo-gcp-api-bootstrap`: NIVON - Habilitar APIs Cloud Run (sem deploy)
- `maritimo-gcp-cloudrun-deploy`: NIVON - Deploy controlado Cloud Run maritimo
- `maritimo-gcp-cloudscheduler`: NIVON - Scheduler marítimo pós Cloud Run
- `maritimo-gcp-criar-esquema`: NIVON - Migração marítima BigQuery (tabelas vazias)
- `nivon-antaq-hf-sizes-once`: NIVON - Conferir parquets ANTAQ terceiro somente metadados
- `nivon-antt-auditoria-historico-gcp`: NIVON - Auditar Historico ANTT 21 Anos
- `nivon-antt-backfill-2006-2021`: NIVON - Backfill Historico ANTT 2006 a 2021
- `nivon-antt-piloto-readonly`: NIVON - Plano Seguro Primeiro Lote ANTT 2026
- `nivon-antt-rodovia-rgi-carga-unica`: NIVON - ANTT Rodovia RGI 2025 para Google Cloud
- `nivon-gcp-ponte-build`: NIVON - build seguro da ponte legado Neon
- `nivon-trimodal-2025-readonly`: NIVON - Comparacao Trimodal 2025 somente leitura
- `piloto-wdi-gcp-e2e`: NIVON - Piloto real WDI GCS BigQuery
- `prova-real-fontes-agro`: NIVON - Prova real sem escrita das fontes agro
