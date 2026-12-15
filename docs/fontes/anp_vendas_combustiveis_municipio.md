# Ficha de fonte: ANP — vendas de combustíveis

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/vendas-de-derivados-de-petroleo-e-biocombustiveis
- **Arquivo/endpoint real:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/vdpb/vendas-derivados-petroleo-e-etanol/vendas-combustiveis-m3-1990-2025.csv (URL histórica, arquivo exibido como 1990-2026); https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/vdpb/vendas-derivados-petroleo-e-etanol/vendas-combustiveis-m3-1990-2025.csv/view (conteúdo consultado); CSV direto não legível na ferramenta.
- **O que mede (séries) e unidade:** Vendas por UF/mês/produto em m³; série municipal publicada é anual, não mensal. Não equivale a consumo agrícola isolado.
- **Frequência e horário de divulgação:** Mensal UF; anual município; data de divulgação A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** UF desde 1990; município início A VERIFICAR. Baixar CSV histórico completo; página de origem lista arquivos municipais.
- **Formato e acesso:** CSV sem chave; 5762 KB informado na visualização.
- **Exemplo de campos:** Projeção de linhas reais do arquivo (ano;mês;UF;produto;m³):
  ```text
  1997;OUT;MATO GROSSO;ÓLEO DIESEL;145150,705
  1998;FEV;MATO GROSSO;ÓLEO DIESEL;91946,756
  1998;JAN;MATO GROSSO;ÓLEO DIESEL;88623,606
  ```
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição obrigatória; uso comercial de cópia inalterada não é vedado pela licença, mas distribuição de adaptações não é autorizada por ela; confirmar aplicabilidade aos dados e permissões legais antes de publicar derivado. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br .
- **Revisões:** Política específica A VERIFICAR; manter versão, referência e hash.
- **Entidades:** UF por nome; município/IBGE no arquivo anual A VERIFICAR.
- **Já existe no NIVON?:** anp_lpc.py e anp_ppi.py são preços, não volumes; sem adaptador de vendas localizado.
- **Uso no NIVON:** A atividade de transporte/colheita cresceu em MT? Usar como proxy com controle sazonal e demais setores.
- **Classificação e prioridade:** Útil P0.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0).** O arquivo de vendas responde 200 com série mensal por UF de 1990 a 07/2026, incluindo ÓLEO DIESEL. O corte municipal citado na ficha não foi confirmado nesta auditoria; a primeira implementação é UF × mês. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
