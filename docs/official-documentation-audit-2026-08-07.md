# Auditoria da documentação oficial da EFD-Reinf

Data de corte: 07/08/2026, fuso America/Sao_Paulo.

Escopo: plataforma de transmissão assíncrona dos eventos R-4010 e R-4020, com tabelas,
assinatura A1, lotes, protocolos, recibos e preparação para o fechamento R-4099.

## Conclusão executiva

O acervo local cobre a base da versão 2.1.2, mas o leiaute consolidado 2.1.2b não é
suficiente sozinho. As regras atuais precisam ser compostas com as NT 04/2025, 01/2026,
02/2026 e 03/2026 e com a Nota Orientativa 01/2026.

O pacote XSD publicado para o CNPJ alfanumérico mantém os mesmos namespaces e números de
versão dos arquivos anteriores. Portanto, o sistema não pode selecionar schema apenas pelo
texto `v2_01_02`: deve registrar a edição física do pacote, o ambiente e sua janela de
implantação.

Em 07/08/2026, a implantação do CNPJ alfanumérico havia sido programada para:

- produção restrita: manutenção em 06/08/2026, das 19h às 23h;
- produção: manutenção em 08/08/2026, das 09h às 21h.

Até haver confirmação posterior da Receita, a data de produção deve ser tratada como
programada, não como implantação já concluída.

## R-1000 e troca de sistema

Trocar o software transmissor não cria a obrigação de reenviar o R-1000.

O R-1000 é enviado inicialmente uma vez e continua ativo enquanto o campo `fimValid` estiver
em branco ou cobrir a competência transmitida. Um novo R-1000 completo somente é necessário
quando houver alteração das informações cadastrais/tributárias, encerramento da vigência
anterior ou alguma regra específica de migração do leiaute aplicável ao contribuinte.

Antes da primeira transmissão pelo novo serviço, deve ser feito um preflight:

1. consultar o R-1000 no endpoint de recibos;
2. confirmar que existe um registro aceito e vigente para a competência;
3. não reenviar o R-1000 se ele estiver ativo e correto;
4. se houver mudança, fechar a vigência anterior e enviar o novo R-1000 completo;
5. verificar se a natureza jurídica está entre as que exigiram reenvio na versão 2.1.2 para
   preenchimento de `indUniao`, `dtTransfFinsLucr` ou `dtObito`.

Endpoint de consulta em produção:

`GET https://reinf.receita.economia.gov.br/consulta/reciboevento/R1000/{tpInsc}/{nrInsc}`

Endpoint de consulta em produção restrita:

`GET https://pre-reinf.receita.economia.gov.br/consulta/reciboevento/R1000/{tpInsc}/{nrInsc}`

Os eventos R-4010/R-4020 podem ser enviados diretamente pelo novo sistema se o R-1000 já
estiver ativo. R-1050 e R-1070 somente entram antes dos periódicos quando as informações do
evento fizerem referência a essas tabelas. Para suspensão ou exclusão de retenção no grupo
`infoProcRet`, o processo deve estar previamente no R-1070. Os processos meramente informados
em `infoProcJud` e `infoRRA` não são cadastrados no R-1070.

Produ??o e produ??o restrita possuem bases independentes. Um R-1000 existente em produ??o
n?o ? automaticamente encontrado na produ??o restrita. Para homologar, deve-se consultar a
base restrita e, se necess?rio, enviar nela um R-1000 de teste; isso n?o altera a produ??o.

## Linha de base oficial

| Documento | Situação em 07/08/2026 | Impacto no projeto |
| --- | --- | --- |
| IN RFB 2.043/2021 e alterações | Base normativa | Obrigatoriedade, prazo e ausência de movimento |
| Manual do Usuário 2.1.2.1 | Manual operacional vigente encontrado | Regras de R-1000, R-4010, R-4020, R-4099 e precedência |
| Manual do Desenvolvedor 2.7 | Manual técnico vigente encontrado | REST assíncrono, mTLS, lotes, protocolos e recibos |
| Leiautes 2.1.2b | Consolidado até NT 03/2025 | Base de campos e regras, mas exige notas posteriores |
| Tabelas editáveis de 15/01/2026 | Base tabular oficial publicada | CNR, receita, residência, classificação e vigência |
| NT 04/2025 | Complemento obrigatório das tabelas | CNR 10011, 11008 e IR sobre 12001 desde 01/2026 |
| NT 01/2026 | Vigente | Afeta R-9001/R-2055, sem impacto estrutural imediato em R-4010/R-4020 |
| NT 02/2026 | Complemento obrigatório de R-4010 | Isenção tipo 12 para lucros/dividendos e mudança do tipo 5 desde 05/2026 |
| NT 03/2026 | Complemento estrutural vigente/implantação | CNPJ alfanumérico e novos `cpfOrigRecurso` em R-4010/R-4020 |
| Nota Orientativa 01/2026 | Regra de negócio vigente | Restringe deduções e isenções permitidas em RRA |
| XSD 2.1.2 - CNPJ alfanumérico | Substitui fisicamente o pacote anterior sem mudar a versão | Exige catálogo de edição do schema por ambiente/data |
| FAQ EFD-Reinf atualizada em 2026 | Interpretação operacional oficial | R-1000 ativo, precedência, sem movimento, processos e série R-4000 |

## Conferência das planilhas locais

A inspeção direta das planilhas de 15/01/2026 confirmou:

- Tabela 01: CNR 10011 e 11008 presentes;
- Tabela 01: CNR 12001 com uma vigência até 31/12/2025 e outra iniciada em 01/01/2026;
- R-4010: receitas 184101 mensal e 184102 diária para CNR 12001;
- R-4020: receita 184102 diária para CNR 12001;
- a isenção tipo 12 da NT 02/2026 deve ser tratada como overlay posterior à planilha-base.

## Requisitos técnicos consolidados

- transmissão exclusivamente assíncrona por API REST;
- até 50 eventos por lote e mensagem de até 54 MB;
- `POST /recepcao/lotes`, esperando HTTP 201 e protocolo;
- `GET /consulta/lotes/{numeroProtocolo}` até `cdResposta` terminal;
- autenticação mútua TLS com certificado ICP-Brasil tipo A;
- TLS 1.2 ou superior;
- assinatura individual de cada evento antes de inseri-lo no lote;
- `application/xml`, UTF-8 e uma única declaração XML no lote;
- persistência do XML, ID, hash, protocolo e recibo para idempotência e auditoria;
- tratamento específico de HTTP 413, 415, 422, 429, 495, 496, 500 e 503;
- validação XSD antes da transmissão;
- consulta de recibos por evento como mecanismo de reconciliação;
- fechamento R-4099 somente depois da confirmação dos recibos dos eventos periódicos.

## Ajustes necessários antes dos testes de homologação

1. Criar um catálogo de schemas com `schema_release`, hash, ambiente, início e fim de
   vigência técnica.
2. Preservar o pacote anterior até a confirmação da implantação em produção de 08/08/2026.
3. Transformar as notas técnicas em overlays versionados do motor de tabelas.
4. Acrescentar ao R-4010 os grupos de deduções, rendimentos isentos, RRA, processos e origem
   de recursos necessários para NT 02/2026, NT 03/2026 e Nota Orientativa 01/2026.
5. Acrescentar ao R-4020 os grupos de processos/origem de recursos exigidos pela NT 03/2026.
6. Implementar o preflight de R-1000 via consulta de recibo, sem gerar novo evento por padrão.
7. Implementar R-4099 para fechar/reabrir a série R-4000.
8. Manter mensagens e regras tributárias fora do código fixo sempre que houver vigência.
9. Só então executar testes locais, testes contra os dois pacotes XSD e homologação na
   produção restrita com o certificado A1.

## Fontes oficiais

- Portal EFD-Reinf: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf
- FAQ EFD-Reinf: https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/perguntas-frequentes/sped/efd-reinf/efdr
- FAQ R-1000 2.1.1: https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/perguntas-frequentes/sped/efd-reinf/efdr/2-eventos-da-efd-reinf/2-1-1-o-registro-r-1000
- Manual do Desenvolvedor 2.7: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/manuais-e-documentos-tecnicos/manualorientacaodesenvolvedor-reinf-v2-7.pdf/@@display-file/file
- Manual do Usuário 2.1.2.1: https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/manuais/sped/manuais-efd-reinf/manual-de-orientacao-do-usuario/manual-da-efd-reinf-versao-2-1-2-1.pdf
- Leiautes 2.1.2b: https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/documentos-tecnicos/sped/documentos-tecnicos-efd-reinf/versao-atual/leiautes/v-2-1.2b
- Pacote XSD 2.1.2: https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-reinf/documento-tecnicos/versao-atual/esquemas-xsd/xsd-2.1.2/@@download/file
- Comunicado CNPJ alfanumérico: https://www.gov.br/sped/pt-br/assuntos/comunicados/efd-reinf/cnpj-alfanumerico-na-efd-reinf
- Cronograma de implantação: https://www.gov.br/sped/pt-br/assuntos/comunicados/efd-reinf/copy_of_cnpj-alfanumerico-na-efd-reinf
