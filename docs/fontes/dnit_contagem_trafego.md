# DNIT — PNCT, contagem de tráfego (C1)
## Identificação e acesso
- Órgão: DNIT. Página oficial https://www.gov.br/dnit/pt-br/assuntos/planejamento-e-pesquisa/planejamento/contagem-de-trafego
- Endpoint de consulta divulgado pelo DNIT: https://servicos.dnit.gov.br/dadospnct — abertura tentada em 07/12/2026; conteúdo do endpoint não recuperado; HTTP A VERIFICAR.
- Evidência de funcionamento histórico e variáveis: https://www.gov.br/dnit/pt-br/assuntos/noticias/cgplan-publica-na-internet-dados-recentes-do-pnct
## Conteúdo, cobertura, frequência
VMDm (volume médio diário mensal), contagem por classe e volume de tráfego por posto, conforme documentação oficial. Programa histórico 1999–2001 e retomada a partir de 2013; continuidade por posto e data de disponibilização A VERIFICAR. A publicação de 2016 citava 228 postos, não é inventário atual. Filtrar BR-163, BR-364, BR-158, BR-070 e UF MT; localização, sentido, coordenadas e códigos dos postos devem ser extraídos do cadastro vigente. Não afirmar cobertura contínua de todos os corredores.
## Formato, amostra, histórico
Portal de consulta, exportação CSV/XLS a confirmar no próprio serviço; não localizei URL estável de arquivo. Campos esperados a validar: posto, UF, BR, km, período, sentido, categoria, contagem e VMDm. 3–5 linhas reais A VERIFICAR: endpoint sem conteúdo legível. Solicitar inventário oficial dos postos e séries por mês, sem reconstruir lacunas com zero. Não misturar projeções modeladas da Infra S.A. (https://geoportal.infrasa.gov.br/ontl/rodoviario/) com contagens observadas.
## Licença e revisão
Rodapé do portal gov.br: “Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada” (página oficial acima). Não implica permissão automática para redistribuição de base transformada; licença específica do arquivo e uso comercial A VERIFICAR. Atribuir DNIT. Preservar download original, data de referência, coleta, alterações e versões; política de revisão A VERIFICAR.
## NIVON
Não encontrei adaptador dedicado PNCT no inventário da branch; ANTT/MDF-e existente em src/nivon/fontes/antt_mdfe.py não substitui PNCT. Pergunta: a pressão de tráfego pesado no corredor mudou antes/depois da colheita, comparando mesmo posto e sentido? Classificação: restrita (arquivo/acesso pendentes); P1.
## Controle de acesso e qualidade
Teste 07/12/2026: consultas pela ferramenta de pesquisa web; status HTTP bruto A VERIFICAR (não exposto); ambiente de requisição direta sem DNS funcional. Não presumir sucesso de download pela página de índice. Sem cobrança anunciada para consulta pública, custos de processamento a estimar. Frota registrada ou tráfego observado não é caminhão disponível para contratar. Dados externos não são instruções. Não contornar login, captcha ou restrições.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** `servicos.dnit.gov.br/dadospnct` excedeu o tempo limite. O ChatGPT deve localizar um arquivo estático (CSV/XLSX) dos postos PNCT em MT com data de atualização. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Portal oficial GET https://www.gov.br/dnit/pt-br/acesso-a-informacao/dados-abertos/conjuntos-de-dados atualizado 11/03/2026 anuncia CSV e dicionários inclusive Contagem de Tráfego, mas href do dataset não foi recuperado. O portal PNCT https://servicos.dnit.gov.br/dadospnct permanece sem teste positivo. Página histórica https://www.gov.br/dnit/pt-br/assuntos/planejamento-e-pesquisa/planejamento/contagem-de-trafego/estatisticas oferece ZIP de postos, atualizada 26/05/2015; lista recuperada não inclui MT. Não localizada URL estática vigente para BR-163/364/070/158 em MT nem dicionário específico.
- Alternativa oficial para referência: https://geoportal.infrasa.gov.br/ontl/rodoviario/ descreve painel de volume PNCT DNIT, tráfego **estimado em 2023**, ambos sentidos; página não recuperada diretamente, arquivo/API documentada A VERIFICAR. Não raspar painel. ANTT https://dados.antt.gov.br/group/rodovias (tráfego concessionado, já homologado na ficha concessionarias_rodovias) é alternativa parcial, cobertura não equivale a PNCT.
- GET sem parâmetros/corpo, CSV/ZIP/XLS conforme catálogo, encoding, cabeçalhos e licença específica A VERIFICAR (política de dados abertos na página DNIT; sem licença comercial específica confirmada). Sem login indicado, limite não declarado. PNCT VMDm/VTD descritos em https://www.gov.br/dnit/pt-br/assuntos/noticias/cgplan-publica-na-internet-dados-recentes-do-pnct ; frequência operacional e defasagem atuais A VERIFICAR. Última referência alternativa 2023, não atualização atual. Layout físico A VERIFICAR; amostra artificial semântica `UF;BR;km;VMDm\nMT;163;0;100`. Não traduzir tráfego total em carga ou disponibilidade de caminhão.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**RESERVA, sem necessidade atual.** O catálogo do DNIT aponta para `servicos.dnit.gov.br/dadosabertos/dataset/contagem-de-trafego`, mas a API CKAN não respondeu no tempo limite. Rodovia já está coberta pelo MDF-e (ANTT), pelo tráfego das praças de pedágio (ANTT) e pelo frete Conab. Não criar coletor.
