# INPE — PRODES e DETER (I6a)
## Fonte e acesso
https://terrabrasilis.dpi.inpe.br/downloads/ ; FAQ oficial https://terrabrasilis.dpi.inpe.br/faq/ indica serviço https://terrabrasilis.dpi.inpe.br/geoserver/ows ; consulta de capacidades WFS https://terrabrasilis.dpi.inpe.br/geoserver/ows?service=WFS&request=GetCapabilities tentada em 07/12/2026 sem corpo. Não inventar typeName/camada; resolver no GetCapabilities. Catálogo https://terrabrasilis.dpi.inpe.br/geonetwork/srv/search?any=2025&fast=index .
## Dados, formato, frequência, história
PRODES mapeia incrementos e taxas anuais de supressão; DETER alerta operacional de alteração da cobertura vegetal, não taxa anual. Shapefile, GeoPackage, GeoTIFF, geosserviços conforme produto. PRODES Amazônia série histórica desde 1988 para taxas, cobertura geométrica por classe/bioma/ano A VERIFICAR; DETER Pantanal e não florestal Amazônia desde 2023 informado no portal. Não tratar lacunas (ex. ago/2015–jul/2016 FAQ DETER) como ausência de alteração.
## Amostra, direitos, versão
3–5 linhas reais A VERIFICAR: serviço não recuperado. Termos específicos para redistribuição/comercial não encontrados nesta leitura, atribuir INPE/projeto/bioma e ano. Guardar camada, versão, método, CRS, data de detecção/publicação e revisão; distinguir alerta e confirmado.
## NIVON
Não localizado adaptador dedicado na branch. Pergunta: existe alerta/registro de supressão em área relevante para investigação de rastreabilidade? Cruzamento com talhões apenas mediante dados autorizados, recorte temporal EUDR e análise especializada; PRODES/DETER não comprovam por si conformidade EUDR ou moratória, nem identificam produtor. Classificação útil condicional; P2.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P1).** O WFS `GetCapabilities` do TerraBrasilis responde 200 (XML). Coletar por camada e período com filtro espacial em MT. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
