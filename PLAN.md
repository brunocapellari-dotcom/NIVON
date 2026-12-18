# Limites do histórico e particionamento

- Por decisão do dono, a primeira data de referência admitida no NIVON é **2010-01-01**, inclusive. Fontes que começaram depois mantêm seu início efetivo. As cargas descartam observações anteriores ao corte. Datas de publicação e coleta, assim como metadados de proveniência, têm significado próprio.
- As tabelas de observações com histórico longo usam partições mensais pela data de referência. Em `nivon_raw.nivon_observacoes`, o clustering permanece em `dataset_id, identidade, fingerprint` e as consultas exigem filtro de partição.
- Na seção de clima, a referência histórica passa a usar 2010–2024, com no mínimo 13 anos válidos por janela. É uma referência calculada pelo NIVON, não a normal climatológica oficial de 30 anos.

# Inteligência hidroviária (18/12/2026)

- Módulo `nivon.hidrovia` e coletor `ons_hidrologia` implementados e testados; homologação pendente da rodada no Cloud Shell. Critérios, evidências e limites em `docs/HIDROVIA_INTELIGENCIA.md`.
