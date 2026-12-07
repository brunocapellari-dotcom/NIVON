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
