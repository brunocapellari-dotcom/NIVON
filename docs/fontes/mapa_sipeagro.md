# Ficha de fonte: MAPA — SIPEAGRO alimentação animal

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://dados.agricultura.gov.br/dataset/sipeagro
- **Arquivo/endpoint real:** https://dados.agricultura.gov.br/dataset/52a01565-72d6-410e-b21b-64035831a7be/resource/378b184b-67bd-48fa-9901-17bb7a0700fb/download/sipeagroalimentacaoanimal.csv (link literal do recurso https://dados.agricultura.gov.br/dataset/sipeagro/resource/378b184b-67bd-48fa-9901-17bb7a0700fb ; GET não acessível nesta ferramenta).
- **O que mede (séries) e unidade:** Cadastro de estabelecimentos de alimentação animal; atividade, município, status e CNPJ se disponíveis. Esmagadoras não garantidas; cadastro não mede capacidade nem produção.
- **Frequência e horário de divulgação:** Periodicidade A VERIFICAR no metadado CKAN.
- **Histórico disponível (desde quando) e como baixar o histórico:** Snapshot atual; série histórica e data inicial A VERIFICAR; guardar snapshots próprios.
- **Formato e acesso:** CSV divulgado, sem chave indicada; tamanho/campos A VERIFICAR.
- **Exemplo de campos:** 3–5 linhas reais A VERIFICAR; não copiar CPF, nomes de pessoas, e-mail, telefone ou endereço pessoal.
- **Termos de uso:** termos não encontrados na consulta do recurso; confirmar licença específica do dataset (não presumir pelo portal).
- **Revisões:** Cadastro mutável; guardar data de atualização CKAN e hash, sem inferir fechamento por desaparecimento.
- **Entidades:** CNPJ apenas de PJ, município, atividade e situação conforme arquivo; excluir dados pessoais já na seleção.
- **Já existe no NIVON?:** Sem adaptador específico localizado.
- **Uso no NIVON:** Onde estão fabricantes de ração em MT? Mapear demanda potencial, não consumo efetivo.
- **Classificação e prioridade:** Útil P0 condicionado à licença, download e filtro PJ.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA PARCIALMENTE.** O CSV responde 200 (18.158 linhas; MT 619, das quais 527 fabricantes) com CPF/CNPJ mascarado. O conteúdo é alimentação animal; como a pecuária saiu do escopo, a fonte fica RESERVA e não entra no cadastro mestre P0. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
