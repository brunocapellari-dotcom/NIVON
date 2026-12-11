# Ficha de fonte: CONAB — SICARM

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/conab/pt-br/atuacao/armazenagem/saiba-mais-sobre-o-cadastro
- **Arquivo/endpoint real:** https://sistemas.conab.gov.br/transparencia-armazem/consultar-armazens (abriu HTML sem linhas legíveis); https://consultaweb.conab.gov.br/consultas/consultaArmazem.do?method=acaoCarregarConsulta (não acessível nesta ferramenta). CSV/API oficial de exportação integral A VERIFICAR; não usar endpoint interno Power BI.
- **O que mede (séries) e unidade:** Cadastro, capacidade estática, tipo, localização, coordenadas e situação de credenciamento. Unidade da capacidade t ou m³ conforme tipo; confirmar no arquivo.
- **Frequência e horário de divulgação:** Cadastro continuamente alterado; frequência de publicação e horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Snapshot vigente, histórico completo não identificado; solicitar exportação autorizada da CONAB e guardar vintages.
- **Formato e acesso:** Consulta HTML/JS pública, serviço gratuito conforme https://www.gov.br/pt-br/servicos/obter-informacoes-sobre-a-rede-armazenadora-brasileira ; arquivo/API A VERIFICAR.
- **Exemplo de campos:** Linhas reais A VERIFICAR. Campos conceituais confirmados na página: CDA, município, coordenadas, situação cadastral/credenciamento, capacidade estática. Não armazenar CPF ou dados pessoais.
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição requerida; uso comercial de cópia inalterada possível segundo CC BY-ND, redistribuição de derivado não autorizada pela licença. Confirmar aplicação ao dataset. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br . Direitos específicos do cadastro A VERIFICAR.
- **Revisões:** Sim, permite inclusão/alteração após vistoria, impedimento e descredenciamento; CDA, data de vigência e SHA do snapshot.
- **Entidades:** CDA (Código da Unidade Armazenadora); município IBGE por correspondência; coordenadas conforme datum da fonte.
- **Já existe no NIVON?:** src/nivon/registro_snapshots.py já cita SICARM (roadmap 7.3); não localizado adaptador dedicado em src/nivon/fontes/.
- **Uso no NIVON:** Onde a capacidade estática é insuficiente diante da safra? Validar com IBGE; capacidade estática não é espaço livre; giro e estoques importam.
- **Classificação e prioridade:** Restrita P0 — acesso em lote pendente; consulta oficial localizada.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**REJEITADA como coleta direta.** O SICARM é uma aplicação Angular sem API documentada; raspar XHR interno é proibido. **Substituta homologada: SIDRA tabela 259** (capacidade útil de armazéns e silos por município, semestral 2007–2026). Amostra 1º sem/2026: Sorriso 5.544.437 t, Sinop 3.517.888 t, Rondonópolis 1.725.210 t. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
