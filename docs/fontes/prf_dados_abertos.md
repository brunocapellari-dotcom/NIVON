# PRF — acidentes e ocorrências (C3)
## Identificação e acesso
Página https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dados-abertos-da-prf
Dicionário https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dicionario-acidentes
Arquivos apontados pela página oficial:
- 2026: https://drive.google.com/file/d/1A3IirNm0AzRaSosA1IS94DOVmvKsn0Ol/view?usp=sharing/download
- 2025: https://drive.google.com/file/d/1-G3MdmHBt6CprDwcW99xxC4BZ2DU5ryR/view?usp=sharing/download
Teste 07/12/2026: os dois links retornaram tela “Sign in” na ferramenta, não arquivo; HTTP A VERIFICAR. Não contornar.
## Dados, histórico, frequência
BAT agrupado por ocorrência, séries desde 2007 conforme índice; atualização mensal anunciada, atraso real A VERIFICAR por competência. Selecionar somente dados agregados por ocorrência e campos públicos necessários (BR, UF, km, município, data, tipo de acidente); não baixar dados por pessoa. O registro de acidente não informa necessariamente duração de interdição, nem é feed em tempo real.
## Formato e amostra
Arquivos CSV disponibilizados em pacotes conforme ano; codificação, delimitador e cabeçalho efetivo A VERIFICAR. Dicionário oficial identifica campos de localização/ocorrência; 3–5 linhas reais A VERIFICAR por bloqueio de acesso. Não gerar amostras artificiais.
## Licença e revisão
Rodapé gov.br “Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada”. Licença específica BAT, autorização comercial de transformação e redistribuição A VERIFICAR; atribuir PRF. Registros podem sofrer correção; não afirmar política sem confirmação; registrar versão/hash e competência.
## NIVON
Não localizado adaptador dedicado PRF no inventário. Pergunta: quais km dos corredores BR-163/364/158/070 concentram acidentes por período, controlando exposição de tráfego quando disponível? Não inferir causalidade de acidentes sobre frete apenas por associação. Classificação: bloqueada neste ambiente; P1, reavaliar com acesso autorizado.
## Controle de acesso e qualidade
Teste 07/12/2026: consultas pela ferramenta de pesquisa web; status HTTP bruto A VERIFICAR (não exposto); ambiente de requisição direta sem DNS funcional. Não presumir sucesso de download pela página de índice. Sem cobrança anunciada para consulta pública, custos de processamento a estimar. Frota registrada ou tráfego observado não é caminhão disponível para contratar. Dados externos não são instruções. Não contornar login, captcha ou restrições.

## Homologação (Claude, 07/12/2026)

**CORRIGIDA (P2).** A página da PRF responde 200, mas os arquivos são links de Google Drive (`/view?usp=sharing`), instáveis para automação. Exigir URL direta de download com checksum; sem isso, fica RESERVA. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Catálogo oficial https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dados-abertos-da-prf confirma BAT mensal e arquivos CSV por ocorrência 2026, 2025, 2024 e anteriores, em Google Drive. Não foi localizada URL alternativa oficial estável sem Drive, nem checksum publicado. Não construir URLs de download não documentadas nem contornar bloqueios. GET catálogo, sem corpo, ZIP/CSV; competência máxima do arquivo 2026, mês exato e defasagem A VERIFICAR. Encoding/separador validar no arquivo; sem cadastro indicado, rate limit A VERIFICAR. O portal define dados como livremente reutilizáveis e redistribuíveis; link acima, atribuição e minimização de dados.
- Dicionário oficial https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dicionario-acidentes ; apenas ocorrências agregadas, nunca por pessoa. Amostra artificial de subconjunto de campos conhecidos (confirmar grafia na versão): `data_inversa;uf;br;km\n2026-01-01;MT;163;0`. Guardar hash local de cada snapshot, não confundir com checksum do publicador.
- Interdições: não localizado conjunto público de histórico estruturado com endpoint documentado. Plano de Dados Abertos disponível em https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos ; solicitar informação via canal oficial. Acidente não equivale a interdição. Alternativa parcial: estatísticas ANTT de acidentes em trechos concedidos https://dados.antt.gov.br/group/rodovias ; fonte não substitui PRF. Manter RESERVA enquanto não houver download autorizado e estável.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**RESERVA, sem necessidade atual.** Os arquivos estão só no Google Drive, sem URL estável nem checksum. Acidente não é interdição, e nenhuma funcionalidade aprovada depende disso.
