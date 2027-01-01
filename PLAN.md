# PLAN.md — fila de trabalho do NIVON

Mantido pelo Claude (ver `CLAUDE.md`). É a única fila: o que não está aqui não está em andamento. O detalhe de cada item fica na issue.

**Estado:** ⬜ a fazer · 🟡 em andamento · ⛔ bloqueado
**Última atualização:** 01/01/2027.

## Como trabalhamos

- No máximo três itens em "Agora". Item novo só entra quando outro sai.
- Claude planeja, delega e revisa. Codex implementa. Modelos da NVIDIA só nos usos aprovados em `docs/DECISOES.md`.
- Falha de fonte só vira tarefa se durar mais de 24 h ou afetar um relatório. As outras o coletor recupera sozinho.
- Toda correção ataca a causa. Paliativo só com aviso, prazo e registro.

## Agora

| # | Item | Dono | Estado | Pronto quando |
|---|---|---|---|---|
| 1 | Atraso por fonte: o boletim grava em `saude_fontes` quais séries estão velhas (#291) | Codex | 🟡 PR aberta | Dado velho aparece como atraso, não como OK |
| 2 | Relatório de fretes no modelo aprovado (#427) e homologação (#403) | Claude | 🟡 falta publicar | Visão nova ativa no BigQuery e relatório de terça conferido |
| 3 | Data ao lado dos valores antigos de USDA e diesel (#417) | Codex | 🟡 PR aberta | Nenhum valor antigo aparece sem data |

Concluídos em 01/01/2027: motivo da falha em `saude_fontes` (#415), USDA e WASDE de volta (#420) e sete boletins seguidos sem falha (21/12 a 01/01).

## Depois, nesta ordem

| # | Item | Dono | Pronto quando |
|---|---|---|---|
| 4 | Revisar e mesclar a #352 na `main`, e proteger a `main` (#263) | Claude revisa, Bruno decide | Existe uma base só |
| 5 | Line-up por situação do navio (esperado, fundeado, atracado) e mês, separado da ANEC | Codex | Relatório de terça aprovado |
| 6 | Passagens críticas (PortWatch) por tipo de navio | Codex | Bloco no relatório de terça |
| 7 | Relatório mensal: exportação e fluxo rodoviário | Codex | Bruno aprovar os semanais primeiro |

## Guardado (não iniciar sem o Bruno priorizar)

Terminal web, botão Publicar, IVO, PAM (#131), hidrovias da ANTAQ (#144), backtest dos motores (#299), dias de fila por porto, line-up de Rio Grande.

## Espera decisão do Bruno

- Dados antigos do Neon (#296): conciliar antes de apagar ou dispensar.

---

## Limites do histórico e particionamento

- Por decisão do dono, a primeira data de referência admitida no NIVON é **2010-01-01**, inclusive. Fontes que começaram depois mantêm seu início efetivo. As cargas descartam observações anteriores ao corte. Datas de publicação e coleta, assim como metadados de proveniência, têm significado próprio.
- As tabelas de observações com histórico longo usam partições mensais pela data de referência. Em `nivon_raw.nivon_observacoes`, o clustering permanece em `dataset_id, identidade, fingerprint` e as consultas exigem filtro de partição.
- Na seção de clima, a referência histórica passa a usar 2010–2024, com no mínimo 13 anos válidos por janela. É uma referência calculada pelo NIVON, não a normal climatológica oficial de 30 anos.

## Inteligência hidroviária (18/12/2026)

- Módulo `nivon.hidrovia` e coletor `ons_hidrologia` implementados e testados; homologação pendente da rodada no Cloud Shell. Critérios, evidências e limites em `docs/HIDROVIA_INTELIGENCIA.md`.
