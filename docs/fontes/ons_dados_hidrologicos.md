# Ficha de fonte: ONS — dados hidrológicos diários dos reservatórios

Preenchida por: Claude em 2026-12-18. Status: implementada (`ons_hidrologia`), aguarda implantação.

- **Órgão/empresa e URL oficial:** Operador Nacional do Sistema Elétrico, Portal de Dados Abertos (dados.ons.org.br), conjunto "Dados Hidrológicos — Reservatórios"; arquivos em `https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_<ano>.csv`.
- **O que mede (séries) e unidade:** vazão defluente, afluente e natural (m³/s); nível de montante e de jusante (m), por reservatório e dia.
- **Frequência e horário de divulgação:** diária; o arquivo do ano corrente traz até o dia anterior.
- **Histórico disponível e como baixar:** um CSV por ano; o NIVON lê de 2010 em diante.
- **Formato e acesso:** CSV com separador `;`, sem cadastro nem chave.
- **Exemplo de campos:** 25 colunas; as lidas são `id_reservatorio`, `nom_reservatorio`, `nom_bacia`, `din_instante`, `val_nivelmontante`, `val_niveljusante`, `val_vazaoafluente`, `val_vazaodefluente`, `val_vazaonatural` (decimal com ponto; vazio = ausência).
- **Termos de uso:** Portal de Dados Abertos do ONS, licença Creative Commons Atribuição 4.0 (citar o ONS). Confirmar no portal antes de qualquer redistribuição pública; no NIVON o uso é interno.
- **Revisões:** o ONS revisa dias recentes; a identidade série|usina|dia faz a revisão sobrescrever.
- **Entidades:** código do reservatório do ONS (AMUSSN Santo Antônio, AMUHJI Jirau, AMUSMA São Manoel, AMUHTP Teles Pires, TOTUCU Tucuruí).
- **Uso no NIVON:** vazão do Madeira em Porto Velho (Santo Antônio), proxy parcial do Tapajós (Teles Pires), contexto do estuário do Pará (Tucuruí); módulo de inteligência hidroviária.
- **Riscos:** vazão 0 antes da operação da usina (tratada como ausência); mudança de layout do CSV (coleta falha fechada); em janeiro o arquivo do ano novo pode vir só com parte das usinas: até 07/01 isso não é falha, depois é; vazão não é correnteza.
