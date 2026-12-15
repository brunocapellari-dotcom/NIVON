# Ficha de fonte: Petrobras — preços de venda às distribuidoras

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** Petróleo Brasileiro S.A. — https://precos.petrobras.com.br/ (seção tabelas de venda); formação do diesel https://precos.petrobras.com.br/precos-diesel .
- **O que mede (séries) e unidade:** Preços de venda próprios da Petrobras a distribuidores, à vista e sem tributos, por local/modalidade. Escopo pretendido: diesel S10/S500 e gasolina A, em R$/L (unidade efetiva e existência de todas as tabelas A VERIFICAR no arquivo). Não usar preço ao consumidor destacado na página como preço Petrobras.
- **Frequência e horário de divulgação:** Por mudança de preço/vigência, não necessariamente diária; horário, periodicidade de publicação e calendário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Portal declara disponibilizar histórico de venda por local e modalidade. Início, arquivos diretos e cobertura S10/S500/gasolina A VERIFICAR, pois seção de tabelas é dinâmica. Navegar pela seleção oficial e baixar arquivo disponibilizado, se autorizado.
- **Formato e acesso:** Página HTML com elementos JavaScript; formato efetivo da tabela/arquivo (CSV/XLSX/PDF) e API pública A VERIFICAR. Índice público, sem login observado; não foi verificado acesso a todos os arquivos.
- **Exemplo de campos:** Cabeçalho normalizado proposto: produto; local_venda; modalidade; vigencia; preco; unidade; tributos_inclusos. Cabeçalho bruto A VERIFICAR.
- **Termos de uso:** termos não encontrados sobre uso comercial, redistribuição e atribuição para as tabelas. Fonte consultada https://precos.petrobras.com.br/ . Acesso público não é licença; manter bloqueio de publicação externa até autorização.
- **Revisões:** Política de correções retroativas A VERIFICAR. Distinguir anúncio/publicação de início de vigência; preservar snapshots/hash, local e modalidade. Não interpretar ausência de atualização como ausência de vigência.
- **Entidades:** Local e modalidade de venda conforme Petrobras; código de refinaria/base e município/UF A VERIFICAR. Não presumir identidade com município do consumidor ou distribuidora independente.
- **Uso no NIVON:** Complementar anp.diesel_s10/s500 (revenda) e ANP PPI: separar produtor Petrobras, distribuição, bomba e referência de importação. Estudar repasse e defasagem ao diesel/frete, comparando tributos, frete e composição.
- **Riscos:** https://precos.petrobras.com.br/robots.txt não acessível; Cloudflare/login de arquivos A VERIFICAR. Seção exige JS para leitura integral; não contornar bloqueio. Layout e mudanças de preço não regulares. Classificação: restrita por licença e formato/histórico ainda não confirmados.

**Homologação (Claude, 07/12/2026):** RESERVA. Sem termos e com JavaScript. O elo produtor/importador já está no `anp_ppi.py` (fora do job diário): colocá-lo no job resolve a necessidade.
