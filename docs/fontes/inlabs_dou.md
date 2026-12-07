# INLABS — Diário Oficial da União (I1)
## Fonte, endpoint, acesso
Imprensa Nacional https://www.gov.br/imprensanacional/pt-br ; https://inlabs.in.gov.br/ redirecionou em 07/12/2026 para https://inlabs.in.gov.br/acessar.php e mostrou cadastro/login. Download autenticado não testado. Referência de automação da própria entidade: https://github.com/Imprensa-Nacional/inlabs ; código não executado. O endpoint de arquivo por data/seção deve ser confirmado com conta autorizada e documentação oficial, não deduzido.
## Formato, frequência, história
XML e PDF de edições completas, inclusive seções e edições extras; diário, XML/PDF após 10h conforme carta de serviço oficial (horário vigente a confirmar). README oficial registra acesso gratuito desde 01/01/2020; aviso atual no portal informa janela de 120 dias de arquivos INLABS, não confundir com acervo completo. Para histórico anterior, buscar acervo certificado da Imprensa Nacional. Campos: data, seção, órgão, título, texto, identificador, edição; validar XML real e hierarquia Gecex/Camex, MAPA, ANTT, MME. Selecionar primeiro Seção 1 e extras; manter norma e retificação.
## Amostra, termos, revisão
3–5 linhas reais A VERIFICAR: login não realizado. “livre e gratuito desde o dia 1º de janeiro de 2020” (README oficial acima); não equivale a licença comercial geral dos anexos. Rodapé gov.br “Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada”; atos oficiais têm tratamento jurídico distinto de conteúdo editorial; termos específicos de reutilização/redistribuição A VERIFICAR. XML não substitui PDF certificado para efeito jurídico. Atribuir órgão, DOU, data, seção, número. Guardar retificações como novas versões e datas de vigência.
## NIVON
Não localizado adaptador dedicado no inventário. Pergunta: houve mudança publicada de tarifa de importação de fertilizante ou piso de frete? Separar anúncio, ato e vigência. Classificação restrita (login), prioridade P2; custo de acesso anunciado gratuito.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR / RESERVA.** `inlabs.in.gov.br` redireciona (302) para o login: exige cadastro de usuário. Não automatizar login com credencial pessoal. Avaliar se o DOU tem uma alternativa pública sem login; caso contrário, fica RESERVA. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
