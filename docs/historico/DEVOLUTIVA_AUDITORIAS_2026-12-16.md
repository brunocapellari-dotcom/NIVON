# Devolutiva do Claude às quatro auditorias externas de 15/12/2026

**Data:** 16/12/2026 · **Autor:** Claude Code (direção técnica) · **Decisor:** Bruno
**Estado:** PROPOSTA — nada aqui foi implementado; cada correção espera aprovação do Bruno.

Relatórios avaliados: engenharia de dados (ED-01 a ED-11), cibersegurança (SEG-001 a SEG-020),
avaliação especializada agro/logística (AGRO-01 a AGRO-11), consultoria estratégica (12 frentes)
e o parecer consolidado (pacotes T0 a T13).

## 1. Base desta devolutiva

| Item | Valor conferido em 16/12/2026 |
|---|---|
| `main` | `0e1da772` (igual ao snapshot dos auditores) |
| `feat/refatoracao-arquitetura-nivon` | `397615ff` (igual ao snapshot) |
| PR #352 | rascunho, `mergeable_state=dirty`, 394 arquivos, 234 commits à frente e 10 atrás da `main` |
| Revisão implantada do coletor | `c3d81ee5e164` (coluna `revisao` de `nivon_core.saude_fontes`) — anterior às correções de 15/12 |
| Proteção da `main` | `protected=false`, 0 rulesets |
| Acesso ao BigQuery | **disponível em leitura** pelo conector desta sessão e da rotina "Manutenção do NIVON" |

**Divergência com o parecer consolidado (§1.2):** a auditoria operacional não está bloqueada. Rodei
consultas só de leitura em `nivon_raw.nivon_observacoes` e `nivon_core.saude_fontes` (≈ 0,7 GB lidos no
total, custo desprezível). O que **não** consigo ler pelo conector: IAM efetivo, `INFORMATION_SCHEMA`
regional (acesso negado), Cloud Run, Scheduler, buckets e logs. Esses itens seguem NÃO VERIFICADOS.

## 2. Resultado da auditoria de leitura (T0 parcial)

### 2.1 Catálogo × BigQuery (desde 2010)

- Catálogo: **167 séries**. BigQuery: **194 séries** com dados.
- **166 das 167 séries do catálogo têm dados.** A única vazia é `fretes_informados.frete_mercado`
  (o CSV semanal das transportadoras nunca foi carregado).
- **28 séries estão no BigQuery fora do catálogo:** curvas e contratos de B3/CBOT/ICE (detalhe
  legítimo), DERAL (10), `fretes.pedagio_t` e `fretes.piso_antt`, `clima.chuva_15d` e
  `clima.dias_secos_7d`, `noticias.item`, `secex.atualizacao`, `usda.esr_divulgacao`. Precisam ser
  catalogadas ou declaradas descontinuadas.
- **Duplicatas exatas** (`dataset_id + identidade + fingerprint`): **zero**.

Portanto o temor do AGRO-01 ("34 fontes ativas só no papel") **não se confirma** para existência de
dados; **se confirma** para frescor e cobertura, abaixo.

### 2.2 Séries paradas (última referência antiga para a cadência da fonte)

| Série | Última referência | Leitura |
|---|---|---|
| IMEA: `paridade_praca_*`, `preco_praca_*`, `comercializacao_regiao`, `esmagamento_soja`, `subprodutos`, `frete_pluma`, `safra_area`, `safra_producao` | set/2023 | Só existem pela planilha histórica; o coletor atual do IMEA não cobre essas séries |
| IMEA `colheita`, `semeadura` | abr/2023 | Idem; safra 2026/27 não está sendo coletada |
| `cepea.dolar`, `cepea.soja_parana` | 04/12/2026 | CEPEA bloqueia coleta (403); só chegam por planilha do Bruno |
| `anec.embarque_semanal` | 15/11/2026 | Atraso conhecido |
| `deral.*` | 30/11/2026 | Fora do catálogo e parado |
| `fretes.pedagio_t`, `fretes.piso_antt` | 30/09/2026 | Fora do catálogo e parado |
| `usda.export_sales` e correlatas | 03/12/2026 | ESR de 10/12 não entrou (`usda` em FALHA em 15/12) |
| `fretes_informados.frete_historico` | jul/2026 | Depende de novo PDF do Bruno |

### 2.3 Versões infladas no histórico informado (achado novo, causa do ED-03 ao contrário)

`cepea.soja_paranagua` de 02/06/2025: **37 versões** com o mesmo valor, o mesmo arquivo e 37
fingerprints diferentes. Causa: `data_coleta` gravada dentro de `campos` entrava no fingerprint, e o
`historico_informado` relia todas as planilhas a cada rodada. As séries CEPEA históricas têm ~100 mil
versões para ~2,7 mil identidades.

- **Já corrigido no código** (PR #358 tira `data_coleta` do fingerprint; marcadores no GCS impedem
  reler planilha já carregada) — **falta implantar** (`scripts/atualizar_hoje.sh`).
- O boletim não erra por isso (pega a última versão), mas o ledger fica poluído e qualquer contagem
  de "revisões" fica falsa. Limpar as versões redundantes é **exclusão de dados: decisão do Bruno**.
  Alternativa sem apagar nada: uma view que mantém só a primeira versão de cada (identidade, valor).

### 2.4 Saúde das fontes (últimos 3 dias)

FALHA na revisão implantada: `boletim`, `historico_informado`, `portos` (correções prontas, não
implantadas), `conab` (etapa `conab_gcs_archive`, falha quase toda rodada desde 13/12) e `usda`
(uma falha em 15/12). As demais 32 estão OK.

## 3. Engenharia de dados (ED)

| ID | Posição | Evidência atual | Proposta | Prioridade |
|---|---|---|---|---|
| ED-01 | PROCEDE | #352 `dirty`; 20 workflows agendados na `main`; desde 13/12 rodaram CEPEA→Neon, IMEA→Neon, CONAB→Neon (falha), PTAX ponte (falha), Marítimo GCS+BQ (falha) | Inventário writer×destino (T2); nenhum desligamento sem substituto e aprovação | P0 |
| ED-02 | PROCEDE | `executar_fonte.py:250,275` (SEM_DADO_NOVO sai 0); `edicao_boletim.py:66-75` usa `any(coletor OK)` | Frescor por série pela `data_referencia` × cadência, não pela execução | P0 |
| ED-03 | PROCEDE no código | `ingestao_fontes_reais.py:165-176`: fora de cargas de arquivo, o fingerprint é só `campos`, sem `valor/unidade/natureza` | Fingerprint sempre com valor/unidade/natureza, sem metadados voláteis; teste por adaptador; compatibilidade com fingerprints antigos | P0 |
| ED-04 | PROCEDE | `edicao_boletim.py:126`: `ROW_NUMBER ... ORDER BY data_coleta DESC` sem corte de disponibilidade | Consulta "as-of" (só versões coletadas até o corte da edição); obrigatório antes do IVO | P0 para IA, P1 para boletim |
| ED-05 | PROCEDE | `coletor.py:150-156`: serial, saúde registrada só no fim | Registrar saúde ao fim de cada fonte | P1 |
| ED-06 | PROCEDE | coleta `15 9` UTC pode durar até 50 min; boletim `40 9` UTC | Boletim espera a coleta das 09:15 terminar (gate por série crítica) | P1 |
| ED-07 | PROCEDE | `edicao_boletim.py:2873`: OK com qualquer item com valor ou sem itens | Contrato mínimo por relatório; GERADO ≠ ENTREGUE | P1 |
| ED-08 | PROCEDE | Boletim lê `nivon_raw.nivon_observacoes`; Silver/Gold/IA são DDL sem pipeline | Decidir: views curadas sobre o ledger atual (recomendado, custo zero) em vez de cópias | P1 |
| ED-09 | PROCEDE | Conferência pós-carga por amostra | Contagem por lote (entrada, inseridos, rejeitados) | P1 |
| ED-10 | ver AGRO | — | — | — |
| ED-11 | PROCEDE | PLAN.md da `main` ainda marca 0.1 como "em revisão" (a #356 foi mesclada) | Corrigido nesta entrega no PLAN.md da branch de trabalho | P2 |

## 4. Cibersegurança (SEG)

| ID | Posição | Evidência atual | Proposta / quem faz | Prioridade |
|---|---|---|---|---|
| SEG-001 | PROCEDE | `protected=false`, 0 rulesets | **Bruno** liga proteção da `main` (passo a passo na §7); é a trava que impede qualquer agente de fazer merge | P0 |
| SEG-002 | PROCEDE | #352 `dirty` | Reconciliar #352 com a `main` em blocos (PLAN 0.2–0.4) | P0 |
| SEG-003 | PROCEDE | Ver ED-01 | Inventário e desligamento aprovado | P0 |
| SEG-004 | PROCEDE (declarado) / NÃO VERIFICADO (efetivo) | `preparar_coletor_gcp.sh`, `deploy_coletor_job.sh`: mesma SA, `dataEditor`, `objectAdmin` | Matriz identidade×recurso; IAM só com aprovação | P0 |
| SEG-005 | PROCEDE (declarado) | `objectAdmin` permite apagar RAW | RAW só criação/leitura para ingestão; soft delete | P0 |
| SEG-006 | PARCIAL | Rotina: o ambiente só aceita push na branch da própria sessão (comprovado no teste de 16/12); travas `deny` locais; mas sem proteção da `main` um token com escrita pode mesclar | Resolve-se com SEG-001 | P0 |
| SEG-007 | PROCEDE no código; sem exposição hoje | `informado_bruno` em `direitos_exibiveis_externo`; `historico_informado.py:409` lista o bucket inteiro; mitigação atual: `modo_distribuicao=interno` | Tirar `informado_bruno` dos exibíveis; listar só o prefixo de entrada | P0 |
| SEG-008 | PROCEDE | sem lock com hashes; imagem por tag | Lock + digest + SBOM | P1 |
| SEG-009 | PROCEDE | `verificar_wif_github.sh` testa substrings | Validar condição CEL completa | P1 |
| SEG-010 | PROCEDE, com ressalva | `*_KEY` mostrada ao colar (escolha deliberada para o celular, tela limpa depois); `coletor.py:56` herda todo o ambiente | Ambiente por fonte (allowlist); leitura oculta com alternativa | P1 |
| SEG-011 | PROCEDE | RAW reduzido guarda hash do original, não os bytes | Marcar integral/reduzido no manifesto | P1 |
| SEG-012 | PROCEDE | amostra de 30 fingerprints | = ED-09 (mesma tarefa) | P1 |
| SEG-013 | PARCIAL | `fontes/base.py` tem HTTPS/host/redirect/limite/MIME | Fixtures adversariais | P1 |
| SEG-014 | NÃO VERIFICADO | terminal não acessado | Teste anônimo negado | P1 |
| SEG-015 | NÃO VERIFICADO | — | Restore drill isolado | P1 |
| SEG-016 | PROCEDE | `coletor.py:147-149` roda todas se a saúde falhar; SEM_DADO_NOVO = 0 | = ED-02/ED-05 | P1 |
| SEG-017 | PARCIAL | `maximum_bytes_billed` no boletim (2 GB) e outras consultas; teto financeiro não verificado | Inventário de limites | P1 |
| SEG-018 | PARCIAL | Revisão implantada conhecida pela saúde (`c3d81ee5e164`); digest não | Registrar digest na saúde | P1 |
| SEG-019 | PROCEDE | DDL sem população | Depois de ED-04 | P2 |
| SEG-020 | NÃO VERIFICADO | — | Runbook | P2 |

## 5. Agro e logística (AGRO)

| ID | Posição | Evidência atual | Proposta | Prioridade |
|---|---|---|---|---|
| AGRO-01 | PARCIAL | §2: 166/167 com dados; frescor ruim em IMEA (2023), CEPEA dólar/Paraná, ANEC semanal, DERAL, USDA ESR | Matriz de frescor por cadência dentro da rotina diária; corrigir IMEA atual | P0 |
| AGRO-02 | PROCEDE | `fretes_informados.py:48`: `TIA`→`araguari` mesmo quando o cabeçalho é `TIA / TIUB` (o rótulo é guardado em `rotulo`, mas a entidade vira Araguari); `PVH/MTBA` resolvido pela origem | **Bruno decide** o que TIA/TIUB e PVH/MTBA significam no PDF; até lá, entidade "corredor" com o rótulo original | P0 |
| AGRO-03 | PROCEDE | Módulo `fretes` usa IMEA, histórico e MDF-e; `frete_mercado` fora do módulo e sem dados | Hierarquia: próprio → IMEA/Conab como comparação, com rótulo; precisa do CSV das transportadoras | P0 |
| AGRO-04 | PROCEDE | `fretes_rotas.yaml` tem 6 rotas; faltam Dom Aquino, Itiquira, Alto Araguaia; yaml diz "Miritituba/PA" e o código usa `itaituba` | Cadastrar as 9; padronizar "Itaituba (Miritituba)" | P0 |
| AGRO-05 | PARCIAL | Chaves IBGE em MDF-e, Secex e cadastro; sem cadastro mestre único | Cadastro mestre leve (municípios, portos, rotas, estações) | P1 |
| AGRO-06 | PROCEDE | Mercado interno em G2; conciliação com o painel (G3/G4) pendente | Já no plano; fazer após a implantação | P1 |
| AGRO-07 | PARCIAL | `portos` (oficial) e `portos_agencia` já separados; PortWatch separado | Conferir estados programado/fundeado/atracado por porto | P1 |
| AGRO-08 | PROCEDE | Cadastro 55/71, como descrito | Homologar pendentes por fonte primária | P1 |
| AGRO-09 | PROCEDE (já é regra) | Decisão 11/12 | Manter | — |
| AGRO-10 | PROPOSTA | não iniciado | Depois de T1–T6 | P2 |
| AGRO-11 | PROCEDE | = ED-11 | — | P2 |

Achado extra (seção 5.3 da auditoria de dados): `conab_armazens.py:159-160` grava **0** quando
recepção/expedição vem em branco. Ausência não pode virar zero → passar a `null`.

## 6. Consultoria estratégica

Concordo com a tese "consolidar, comprovar, integrar, só então prever". Das 12 frentes:

- **Fazer depois do P0 (nesta ordem):** 1) fretes por rota com histórico comparável; 2) oferta e
  demanda de MT (safra + cadastro industrial + MDF-e mercado interno); 3) pressão por corredor.
- **Aproveitar o que existe, sem projeto novo:** Port Analytics (PLAN etapas 1–2), Storage,
  Fertilizantes, Market Intelligence, Risk.
- **Adiar:** Atlas (interface), IVO preditivo (depende de ED-04 e de dados aptos).
- **Rejeitar:** qualquer módulo paralelo, banco novo, custo, ou volta de escopos excluídos.

Os nomes em inglês (Freight Intelligence etc.) são rótulos dos consultores; não proponho adotá-los.

## 7. O que depende só do Bruno

1. **Proteger a `main`** (GitHub → Settings → Branches → Add rule em `main`): exigir PR, bloquear
   force push e exclusão, exigir os checks da esteira de segurança. Com dono único, não marcar
   "exigir aprovação de outra pessoa".
2. **Implantar as correções de 15/12** com `scripts/atualizar_hoje.sh` no Cloud Shell.
3. **Decidir TIA/TIUB e PVH/MTBA** (AGRO-02).
4. **Decidir a limpeza** das versões redundantes do histórico (apagar ou view).
5. **Enviar o CSV semanal das transportadoras**, se existir (AGRO-03).
6. Aprovar o pacote de correções da §8.

## 8. Pacote de correções proposto (código, sem IAM, sem deploy, sem custo)

Em PRs pequenas, base `feat/refatoracao-arquitetura-nivon`, cada uma com teste que falha antes:

| # | Correção | Achados |
|---|---|---|
| 1 | Fingerprint sempre com valor/unidade/natureza | ED-03 |
| 2 | Recepção/expedição em branco → `null` | ED 5.3 |
| 3 | `informado_bruno` fora dos exibíveis externos; listar só o prefixo de entrada | SEG-007 |
| 4 | Contrato mínimo do boletim (GERADO/PARCIAL/ENTREGUE) | ED-07 |
| 5 | Frescor por série × cadência no relatório de saúde | ED-02, AGRO-01 |
| 6 | Saúde gravada ao fim de cada fonte | ED-05 |
| 7 | Nove rotas no cadastro + Itaituba (Miritituba) | AGRO-04 |
| 8 | Catalogar ou descontinuar as 28 séries órfãs | §2.1 |

Ficam para depois da aprovação do Bruno e da #352: IAM (SEG-004/005/009), workflows legados
(SEG-003), lock/SBOM (SEG-008), consulta as-of (ED-04), camadas curadas (ED-08).

## 9. Parecer

**Pronto com restrições** para o teste da semana como boletim de uso interno, depois da implantação
das correções de 15/12. **Não pronto** para homologação plena: faltam proteção da `main`, IAM mínimo,
frescor por série e o contrato do boletim. Nenhum risco crítico indica dado corrompido; o achado mais
sério nos dados é a inflação de versões do histórico, já corrigida no código.
