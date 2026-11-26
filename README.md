# EFD-Reinf Service

Plataforma web e API para eventos da série R-4000, com R-4010, R-4020 e R-4099. O projeto gera
XML, assina com certificado A1, agrupa até 50 eventos, transmite lotes assíncronos e consulta
protocolos e recibos.

## Componentes entregues

- API REST em FastAPI;
- PostgreSQL em produção e SQLite para desenvolvimento;
- eventos, lotes, recibos, tentativas e fila transacional no banco;
- interface web responsiva para digitação, revisão, importação e acompanhamento;
- importação por planilha Excel ou CSV, com modelo pronto para download;
- geradores completos de R-4010, R-4020 e R-4099;
- ID EFD-Reinf de 36 caracteres e idempotência por `external_id`;
- XMLDSig enveloped, RSA-SHA256, SHA-256, C14N e `X509Certificate`;
- leitura de PFX/P12 A1 e autenticação mútua TLS;
- lote assíncrono, `POST /recepcao/lotes` e `GET /consulta/lotes/{protocolo}`;
- repetição com backoff para HTTP 429, 500 e 503;
- importação e consulta das tabelas R-4010/R-4020 com vigência e classificação tributária;
- parser inicial de protocolo, ocorrências e recibos;
- Dockerfile e Compose com API, worker e PostgreSQL.

## Preparação local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Coloque os schemas oficiais atuais em `schemas/`, preservando as dependências relativas. O
pacote precisa conter `xmldsig-core-schema.xsd`. Não use como definitivo o R-4010 de maio
de 2025: ele foi republicado em 2026.

Configure o certificado sem versioná-lo. Neste projeto, o arquivo esperado é
`secrets/certificado.pfx` e a configuração local fica no arquivo `.env`.

Abra o arquivo diretamente no Bloco de Notas:

```powershell
notepad C:\Users\mateu\efd-reinf-service\.env
```

Localize a linha `REINF_PFX_PASSWORD=` e informe a senha entre aspas, sem espaços antes ou
depois do sinal de igual:

```text
REINF_PFX_PASSWORD="SUA_SENHA_DO_A1"
```

Salve e feche o arquivo. A senha não vai no XML, no banco nem no navegador; a API e o worker
leem o `.env` apenas para abrir o PFX em memória. O arquivo `.env`, o PFX e os formatos de chave
privada estão ignorados pelo Git. Nunca envie o PFX e a senha juntos.

## Banco e tabelas

Para desenvolvimento, a configuração padrão cria `reinf.db`. Para PostgreSQL:

```text
REINF_DATABASE_URL=postgresql+psycopg://reinf:reinf@localhost:5432/reinf
```

Execute a migração:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

Importe as tabelas oficiais (pacote de 15/01/2026 complementado pela NT 04/2026, de 21/08/2026):

```powershell
.\.venv\Scripts\reinf-import-tables.exe R-4010 "C:\dados\EFD-REINF - Tabela R-4010.xlsx" --replace
.\.venv\Scripts\reinf-import-tables.exe R-4020 "C:\dados\EFD-REINF - Tabela R-4020.xlsx" --replace
```

## Executar

Em terminais separados:

```powershell
.\.venv\Scripts\reinf-api.exe
.\.venv\Scripts\reinf-worker.exe
```

A interface fica em `http://localhost:8000/` e a documentação OpenAPI em
`http://localhost:8000/docs`.

Com Docker disponível, copie o A1 para `secrets/certificado.pfx`, preencha apenas a senha em
`.env` e execute:

```powershell
docker compose up --build
```

O Compose troca automaticamente o banco para o serviço `postgres` e o caminho do certificado
para `/run/secrets/certificado.pfx`.

## Exemplo R-4010

```json
{
  "external_id": "erp-pagamento-123",
  "identity": {"environment": 2, "period": "2026-08"},
  "contributor": {"registration_type": 1, "registration_number": "12345678"},
  "establishment": {"registration_type": 1, "registration_number": "12345678000199"},
  "beneficiary_cpf": "12345678901",
  "payments": [
    {
      "nature_code": "10002",
      "payment_date": "2026-08-05",
      "gross_amount": "1000.00",
      "taxable_amount": "1000.00",
      "income_tax_amount": "15.00"
    }
  ]
}
```

Fluxo da API:

1. se a Produção Restrita estiver vazia, criar o cadastro em `POST /api/v1/events/r1000`;
2. assinar o R-1000 e enviá-lo sozinho em `POST /api/v1/batches`;
3. aguardar o recibo de aceite do R-1000 ou confirmar um cadastro já existente em
   `POST /api/v1/preflight/r1000`;
4. criar os pagamentos em `POST /api/v1/events/r4010` ou `/r4020`;
5. conferir ou baixar `/api/v1/events/{id}/xml` e criar o lote com até 50 eventos;
6. o worker transmite, consulta o protocolo e grava os recibos automaticamente;
7. depois dos pagamentos aceitos, criar o fechamento em `POST /api/v1/events/r4099`.

O R-1000 é sempre enviado em lote próprio. O módulo não permite misturá-lo com R-4010/R-4020
e só libera lotes de pagamentos após existir um R-1000 ativo na competência.

Exemplo de preflight:

```json
{
  "registration_type": 1,
  "registration_number": "12345678",
  "period": "2026-08"
}
```

O resultado é armazenado por ambiente, contribuinte e competência. A criação do lote exige
resultado `active` consultado nas últimas 24 horas. Trocar de sistema não exige reenviar o
R-1000; a consulta apenas comprova que o evento já existente está ativo e vigente.

## Formas de entrada

- interface web: indicada para inclusão manual e correções pontuais;
- Excel/CSV: indicado para carga inicial e rotinas em lote; o modelo está disponível no menu
  **Importar planilha**;
- API REST: indicada para integração automática com ERP ou sistema financeiro;
- JSON avançado: disponível na interface e na planilha para grupos menos frequentes, como RRA,
  processos, pagamentos ao exterior, plano de saúde, dependentes e reembolsos.

## Limites antes da primeira transmissão real

- o envio real depende da configuração local do A1 e de um preflight R-1000 ativo;
- os parsers serão refinados com XMLs reais da produção restrita;
- a consulta/preflight do R-1000 e o R-4099 estão prontos; R-1050 e R-9000 permanecem fora do
  escopo deste módulo de pagamentos;
- produção permanece bloqueada no catálogo até a confirmação oficial da implantação do pacote CNPJ alfanumérico;
- nenhuma transmissão foi feita para a Receita nesta etapa.

## Verificação

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m pytest -q
```

