# Infraestrutura Google Cloud — NIVON

**Projeto:** `nivon-data` · **Região:** `southamerica-east1` · **Bucket RAW:** `nivon-data-raw-2026`.

## Produção (Relatório de Alinhamento, 03/12/2026)

| Peça | Arquivo | Papel |
|---|---|---|
| Imagem do coletor | `Dockerfile.coletor`, `cloudbuild.coletor.yaml` | Cloud Run Job `nivon-coletor`, usuário 65532, sem rede em CI |
| Preparação única | `scripts/preparar_coletor_gcp.sh` | APIs, Artifact Registry, SA com papéis mínimos por dataset/bucket, tabelas |
| Segredos | `scripts/preparar_segredos_coletor.sh` | Secret Manager (ANA, USDA), valores digitados sem eco |
| Deploy + agendamento | `scripts/deploy_coletor_job.sh` | Job + Cloud Scheduler `nivon-coletor-horario`; `run.invoker` só no job |
| Verificação de WIF | `scripts/verificar_wif_github.sh` | Somente leitura: provedor restrito a repositório + `main` |

Os comandos exatos, na ordem, estão em [`docs/DEPLOY_CLOUD_SHELL.md`](../../docs/DEPLOY_CLOUD_SHELL.md). Nenhum workflow do GitHub faz deploy: o dono executa tudo no Cloud Shell.

## Fora da produção atual

- `Dockerfile.terminal`, `cloudbuild.terminal.yaml`: terminal privado (Cloud Run sem acesso público). Depende da decisão do canal de entrega do boletim.
- `Dockerfile.maritimo`, `cloudbuild.maritimo.yaml`, `maritimo_bigquery.sql`, `gerar_migracao_maritima.py`, `preflight_maritimo.py`: piloto marítimo (Imbituba/PortWatch), fora do boletim. O line-up dos 6 portos do boletim será um adaptador novo do coletor.
- `Dockerfile.portal`, `cloudbuild.portal.yaml`: legado do portal; não publicar.
