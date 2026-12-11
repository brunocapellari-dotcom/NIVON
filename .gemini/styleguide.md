# Guia de revisão do NIVON (Gemini Code Assist)

Siga o [`AGENTS.md`](../AGENTS.md) da raiz, em especial as seções 4 (arquitetura), 5 (padrões), 6 (testes) e 7 (checklists de revisão).

Ao revisar uma PR:
1. Confira se ela altera só os arquivos permitidos na issue citada em "Passagem de bastão".
2. Priorize, nesta ordem: segredos ou dados reais no repositório público; datas e natureza do dado (OBSERVADO/ESTIMADO/INFERIDO...); ausência virando zero; testes enfraquecidos; segurança de rede (timeout, limite de bytes, redirecionamento).
3. Cite `arquivo:linha` e termine com `APROVADO`, `APROVADO COM RESSALVAS` ou `MUDANÇAS NECESSÁRIAS`.
4. Responda em português.
