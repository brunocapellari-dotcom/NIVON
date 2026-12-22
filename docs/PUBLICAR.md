# Publicar o coletor e o boletim

## Uma vez, pelo Bruno

1. No GitHub, abra **Settings → Environments → New environment** e crie `producao`. Em **Required reviewers**, selecione só Bruno. Se ele também inicia a publicação, deixe **Prevent self-review** desmarcado. Desative a opção de ignorar as regras como administrador.
2. Em **Deployment branches and tags**, escolha **Selected branches and tags** e adicione somente a branch `main`. Salve.
3. No Cloud Shell, com o projeto `nivon-data` ativo e o repositório atualizado na branch `feat/refatoracao-arquitetura-nivon`, rode na raiz e guarde o comando de desligamento exibido no fim.

```bash
bash scripts/preparar_publicador_github.sh
```

O preparo usa o provedor já indicado por `NIVON_GCP_PROVIDER`. Se falhar, confira a mensagem antes de repetir. O botão aparece depois da segunda PR, que leva só `.github/workflows/publicar.yml` à `main`.

## A cada publicação

Em **Actions → Publicar → Run workflow**, escolha `main` e confirme. Confira as alterações na branch `feat/refatoracao-arquitetura-nivon` antes de tocar em **Review deployments → producao → Approve and deploy**. O código publicado será o topo dessa branch no momento do checkout, depois da aprovação. Evite mudanças nela durante a publicação.

Acompanhe o resumo da execução. O teste gera uma edição de teste. Em caso de falha após iniciar as atualizações, o script tenta restaurar os dois jobs. Não cancele no meio.

## Voltar ou desligar

Para voltar manualmente, copie do resumo a imagem e a revisão anteriores de cada job. No Cloud Shell, substitua os três campos e rode uma vez para `nivon-coletor` e outra para `nivon-boletim`.

```bash
gcloud run jobs update JOB --project=nivon-data --region=southamerica-east1 --image=ROLLBACK_IMAGEM --update-env-vars=NIVON_REVISAO=REVISAO_ANTERIOR
```

A reversão dos jobs não desfaz uma visão já aplicada no BigQuery.

Para desligar, use **Actions → Publicar → … → Disable workflow** e rode o comando de remoção do vínculo exibido no preparo. Isso corta o acesso do GitHub à conta e mantém os agendamentos.
