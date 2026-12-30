# GDELT — inteligência de eventos e notícias (I5)
## Fonte e acesso
https://gdeltproject.org/data.html ; partições documentadas https://blog.gdeltproject.org/announcing-partitioned-gdelt-bigquery-tables/ ; manifesto https://data.gdeltproject.org/gdeltv2/lastupdate.txt abriu em 07/12/2026. Exemplo real público do manifesto naquele snapshot, três linhas resumidas (bytes; arquivo):
- 80211; 20261207144500.export.CSV.zip
- 100890; 20261207144500.mentions.CSV.zip
- 4661936; 20261207144500.gkg.csv.zip
Manifesto não é linha de evento. Dados tabulares não baixados.
## Formato, frequência e história
Eventos, EventMentions e GKG 2.0 a cada 15 minutos, desde 19/02/2015 conforme documentação de lançamento https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/ ; GDELT 1.0 histórico separado. Tabelas candidatas documentadas gdelt-bq.gdeltv2.events_partitioned, eventmentions_partitioned, gkg_partitioned. Confirmar esquema/partições/região antes de usar. Eventos: GlobalEventID, SQLDATE, EventCode, ActionGeo_CountryCode, NumMentions, AvgTone, SOURCEURL, DATEADDED (validar tipos). GKG: DATE, V2Themes, V2Locations, DocumentIdentifier. Usar apenas metadados/sinais, não texto de notícia, não nomes pessoais.
## Custo e filtro proposto
Google https://cloud.google.com/bigquery/pricing informa 1 TiB/mês gratuito de análise; compartilhado com demais consultas. Exemplo histórico GDELT (2016) 15 GB em 15 dias com partição vs 423 GB sem; não é custo atual. Propor consulta diária somente à events_partitioned, limitar _PARTITIONTIME ao dia UTC anterior e colunas GlobalEventID, SQLDATE, EventCode, ActionGeo_CountryCode, NumMentions; aplicar filtros países/eventos e agregar contagem. Não executar SELECT *; LIMIT não limita bytes. Filtro deve ser obrigatório; dry run do Claude e maximum_bytes_billed, por exemplo teto PROPOSTO 1 GiB/consulta, 1 execução/dia, 31 GiB/mês se todas atingirem teto, antes de outras cargas; custo efetivo A VERIFICAR. Se dry run exceder teto ou cota disponível, abortar, não elevar automaticamente. GKG só quando necessário e orçamento aprovado.
## Termos, versões
Dataset anunciado público, termos específicos para uso comercial/redistribuição não encontrados nesta leitura; direitos das notícias originais não transferidos. Atribuir GDELT e provedor original; registrar data de ingestão, IDs e versão; deduplicar republicações. Contagem de mídia, tom e CAMEO são sinais qualitativos codificados, não prova de evento nem de seu efeito.
## NIVON
Notícias já existem em src/nivon/fontes/noticias_rss.py e noticias_agricolas.py; não localizado adaptador GDELT. Pergunta: aumentou cobertura de restrições de comércio/greves e interrupções marítimas relevantes? Classificação útil condicional; P2. Nenhuma consulta BigQuery executada.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P2), com custo controlado.** `lastupdate.txt` responde 200 com o arquivo de 15 minutos de 07/12/2026. Preferir os arquivos de 15 minutos filtrados a consultas no dataset público do BigQuery, que pode varrer TB e romper o orçamento. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
