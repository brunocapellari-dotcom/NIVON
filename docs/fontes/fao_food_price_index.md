# Ficha de fonte: FAO — Food Price Index

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** FAO — https://www.fao.org/worldfoodsituation/foodpricesindex ; calendário https://www.fao.org/statistics/data-releases/ .
- **O que mede (séries) e unidade:** Índice global de preços alimentares e cinco grupos: carne, laticínios, cereais, óleos vegetais e açúcar, em pontos, base 2014–2016=100; ponderações pela participação média nas exportações. Não representa inflação ao consumidor nem preço individual em USD/t.
- **Frequência e horário de divulgação:** Mensal, calendário oficial no índice; geralmente início do mês, horário A VERIFICAR. Datas podem mudar.
- **Histórico disponível (desde quando) e como baixar o histórico:** CSV nominal mensal desde 1990; XLSX nominal e real mensal/anual desde 1990; XLSX nominal e real anual desde 1961. Usar os links Download datasets da página oficial.
- **Formato e acesso:** CSV/XLSX e HTML, downloads públicos; sem chave/cadastro observado.
- **Exemplo de campos:** Cabeçalho normalizado proposto: competencia; indice_total; carne; laticinios; cereais; oleos; acucar; base; nominal_real. Cabeçalho bruto A VERIFICAR.
- **Termos de uso:** https://www.fao.org/contact-us/terms/db-terms-of-use/ — literal: “licensed under the Creative Commons Attribution-4.0 International licence (CC BY 4.0)”. A mesma política proíbe usos promocionais que impliquem endosso. https://www.fao.org/contact-us/terms/en/ distingue bases específicas de outros conteúdos não comerciais. Aplicabilidade expressa ao CSV FFPI e trecho específico sobre redistribuição comercial/atribuição A VERIFICAR; não estender licença ao texto editorial.
- **Revisões:** Sim; a página identifica valores do mês anterior revisados e a metodologia mudou em julho de 2020. Guardar edição/data de divulgação, CSV original e hash; separar base metodológica e nominal/real.
- **Entidades:** Mundo, grupos de alimentos; nenhuma praça local ou código IBGE.
- **Uso no NIVON:** Complemento a CBOT/ICE e Pink Sheet: indicador de regime global de preços; variável mensal de contexto e cenário para o IVO. Não duplicar preços de grãos individuais.
- **Riscos:** https://www.fao.org/robots.txt consultado: proíbe /index.php e alguns caminhos técnicos, não o índice FFPI. Verificar caminho exato dos downloads e bloqueio Cloudflare A VERIFICAR. Cuidado com revisões, base e mistura nominal/real. Classificação: útil para pesquisa; licença específica pendente antes de redistribuir.

**Homologação (Claude, 07/12/2026):** IMPLEMENTAR (P1). CC BY 4.0 confirmado nos termos de bases FAO. Baixar o CSV do índice, não a API: a API do FAOSTAT respondeu 401 (pede token) em 07/12.


## Complemento pacote D — 07/12/2026
Arquivo CSV oficial (link clicado na página FAO): https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/food_price_indices_data.csv?download=true . A ferramenta não conseguiu abrir o arquivo; HTTP bruto A VERIFICAR, sem alegar sucesso. Nominal mensal desde 1990; Excel anual nominal/real desde 1961. Página https://www.fao.org/worldfoodsituation/foodpricesindex abriu; amostra real de 04/12/2026, novembro/2026, base 2014–2016=100: FFPI 132,0; cereais 113,6; óleos vegetais 198,3. São dados da página, não CSV. Carne pode combinar estimativas/projeções e preços observados; guardar revisões mensais. Licença CC BY 4.0 confirmada pelo Claude na homologação, checar exceções. Sem duplicar ficha nem API FAOSTAT; P1 útil. Custo anunciado gratuito; status HTTP CSV e cabeçalho A VERIFICAR.

## Homologação do pacote #354 (Claude, 07/12/2026)

**APROVADA (P1).** O CSV oficial responde 200, com cabeçalho Date, Food Price Index, Meat, Dairy, Cereals, Oils, Sugar e base 2014–2016=100. Atenção: as primeiras linhas são título, e há colunas vazias à direita. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
