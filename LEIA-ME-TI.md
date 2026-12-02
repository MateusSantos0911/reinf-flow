# Reinf Flow — entrega à TI da PGE-RJ

Pacote preparado em 02/12/2026 (versão 0.2.0) para avaliação e instalação em servidor da PGE.
Leia este arquivo primeiro. O `README.md` traz detalhes técnicos complementares e
`docs/DEPLOYMENT.md` o passo a passo de publicação com Docker.

Contato do negócio (dono do sistema): Mateus dos Santos de Souza — PGE-RJ.

---

## 1. O que é o sistema

O **Reinf Flow** é a **mensageria da EFD-Reinf** da PGE: recebe os dados (hoje por planilha),
valida, gera o XML no leiaute oficial, assina com o certificado A1, monta os lotes, transmite à
Receita Federal com confirmação do usuário e acompanha protocolos, recibos e rejeições.

| Área | O que faz |
|---|---|
| Importar e enviar | Planilha com abas R-4010, R-2010 e R-2020 → validação linha a linha (as linhas com erro ficam de fora, com relatório Excel do motivo) → assinatura e lotes de até 50 eventos → transmissão com confirmação, tudo numa tela |
| Pendências | Esteira Assinar → Montar lote → Transmitir → Aguardando retorno → Com erro, com prazo legal de cada competência |
| Eventos (menu) | Consulta por evento (filtros por CPF/CNPJ, competência, situação, recibo), marcas Exc./Rec./Val., histórico, edição, correção e criação manual (exceções) |
| Lotes e recibos | Protocolos, recibos, XMLs enviados e devolvidos, exportação Excel |
| Monitor de falhas | Rejeições agrupadas por código, lotes com falha, falhas de comunicação com a Receita |
| Exclusão | R-9000 gerado a partir do evento aceito, individual ou em lote |
| Administração | Empresa, certificado A1 (gravado cifrado), usuários e perfis, auditoria, conferência do R-1000 |

Eventos suportados: **R-1000, R-2010, R-2020, R-4010, R-4020, R-4099 e R-9000** (leiaute 2.1.2,
XSD com CNPJ alfanumérico, tabelas atualizadas até a NT 04/2026; NT 05/2026 conferida).

Ainda **em construção** (dependem de definição com a TI): importação de XML pronto e integração
via API com os sistemas de origem.

## 2. Arquitetura

- **Backend:** Python 3.12 + FastAPI (Uvicorn), SQLAlchemy, Alembic, lxml, signxml.
- **Interface:** HTML/CSS/JavaScript estáticos servidos pela própria API (sem Node, sem build).
- **Banco:** PostgreSQL no servidor (SQLite só para avaliação local).
- **Serviços (Docker Compose):** `api`, `postgres`, `caddy` (HTTPS) e `backup` (pg_dump diário).
  O `worker` (fila automática) é **opcional** e fica desligado por padrão — ver seção 6.
- **Comunicação externa:** apenas com os webservices da EFD-Reinf (HTTPS com certificado A1).
  Opcional: SMTP para recuperação de senha.

## 3. Conteúdo do pacote

| Pasta / arquivo | Conteúdo |
|---|---|
| `src/reinf_service/` | Código: API, regras, geração e assinatura de XML, comunicação com a Receita |
| `src/reinf_service/static/` | Telas, imagens e planilha-modelo de importação |
| `migrations/` | Migrações do banco (Alembic) |
| `schemas/` | XSD oficiais da EFD-Reinf e `catalog.json` (qual XSD vale em cada ambiente) |
| `tabelas/` | Tabelas de natureza de rendimento (Receita, 15/01/2026 + NT 04/2026) |
| `rules/` | Regras complementares por vigência |
| `tests/` | Testes automatizados (dados fictícios) |
| `tools/gerar_modelo_planilha.py` | Gera a planilha-modelo de importação |
| `Dockerfile`, `compose.production.yaml`, `deploy/` | Publicação em servidor (Caddy, backup, pré-verificação) |
| `.env.example`, `.env.production.example` | Modelos de configuração (sem segredos) |
| `requirements-validated.txt` | Versões exatas validadas no ambiente de origem |
| `MANIFESTO-SHA256.csv` | Hash de cada arquivo entregue |
| `docs/` | Guia de publicação e leiautes oficiais da EFD-Reinf |
| `historico-git.bundle` (fora do ZIP do código, se enviado) | Histórico completo de alterações (git) |

**Não estão no pacote:** `.env`, bancos de dados, certificados, senhas, chaves, eventos e
recibos reais, planilhas preenchidas. A instalação começa vazia.

## 4. Avaliação rápida no Windows (sem Docker)

Pré-requisitos: Python 3.12 (3.11+ funciona) e acesso ao PyPI. Na pasta extraída:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" -c requirements-validated.txt
.\.venv\Scripts\python.exe -m pytest -q
Copy-Item .env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\reinf-import-tables.exe R-4010 "tabelas\EFD-REINF - Tabela R-4010.xlsx" --replace
.\.venv\Scripts\reinf-import-tables.exe R-4020 "tabelas\EFD-REINF - Tabela R-4020.xlsx" --replace
.\.venv\Scripts\uvicorn.exe reinf_service.main:app --host 127.0.0.1 --port 8000
```

Antes de subir a API, gere a chave que cifra o certificado A1 e coloque o resultado em
`REINF_SECRETS_KEY` no `.env`:

```powershell
.\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Abra `http://localhost:8000/login` e crie o primeiro administrador (o `.env.example` já vem com
login ligado). Para só olhar as telas sem login, use `REINF_AUTH_ENABLED=false`.

Os testes (`pytest`) devem terminar com todos aprovados (65 na entrega).

## 5. Instalação em servidor (Docker)

Passo a passo completo em `docs/DEPLOYMENT.md`. Resumo:

```bash
cp .env.production.example .env.production      # e troque TODOS os valores
docker compose --env-file .env.production -f compose.production.yaml up -d --build
docker compose --env-file .env.production -f compose.production.yaml exec api \
  reinf-import-tables R-4010 "tabelas/EFD-REINF - Tabela R-4010.xlsx" --replace
docker compose --env-file .env.production -f compose.production.yaml exec api \
  reinf-import-tables R-4020 "tabelas/EFD-REINF - Tabela R-4020.xlsx" --replace
```

Depois, em `https://SEU_DOMINIO/login`, crie o primeiro administrador (pede o
`REINF_BOOTSTRAP_TOKEN`) e cadastre o certificado A1 em **Administração**.

O que a TI precisa definir/adaptar:

- Servidor Linux com Docker, domínio interno e certificado HTTPS (o Caddy emite sozinho quando o
  DNS é público; em rede interna, configurar o certificado institucional no `deploy/Caddyfile`).
- Saída HTTPS do servidor para os webservices da EFD-Reinf (produção restrita e, depois, produção).
- Cofre/guarda dos segredos: `POSTGRES_PASSWORD`, `REINF_SECRETS_KEY` (sem ela os certificados
  cifrados não podem ser recuperados), `REINF_BOOTSTRAP_TOKEN`, credenciais SMTP.
- Backup: a pasta `./backups` deve ir para armazenamento protegido, com teste de restauração.
- SMTP institucional (opcional), para o "Esqueci minha senha".

## 6. Regras de operação importantes

- **Ambiente fiscal:** o modelo usa `REINF_ENVIRONMENT=restricted` (produção restrita, sem valor
  fiscal). A passagem para produção é uma decisão do negócio: mudar a variável **e** ativar o
  ambiente `production` em `schemas/catalog.json` depois de confirmar a vigência oficial.
- **Nada é transmitido sem confirmação:** na tela, cada transmissão pede a confirmação do
  ambiente. O serviço `worker` transmite a fila sozinho e por isso **não sobe com `up`**; só liga
  com `--profile worker`, quando a PGE decidir operar assim.
- **R-1000:** o contribuinte precisa ter o R-1000 ativo na Receita antes dos demais eventos. O
  sistema confere isso antes de montar lotes (consulta à Receita feita na importação).
- **Login próprio** (sem SSO): decisão do negócio, o sistema é de uso restrito. Perfis:
  administrador, operador e visualizador (somente consulta). Toda ação de gravação é auditada.
- **LGPD:** os dados (CPFs, valores pagos) ficam só no servidor da PGE. Os relatórios de
  importação são gerados na hora e não ficam gravados.

## 7. Manutenção

```bash
python -m pytest -q          # testes
python -m ruff check src tests
alembic upgrade head         # aplica migrações novas
python tools/gerar_modelo_planilha.py   # regenera a planilha-modelo
```

- **Novas tabelas da Receita:** `reinf-import-tables R-4010|R-4020 arquivo.xlsx --replace`.
- **Novo pacote de XSD:** copiar para `schemas/` e registrar em `schemas/catalog.json`.
- **Nova migração de banco:** arquivo em `migrations/versions/` (ver os existentes).
- O histórico de todas as alterações (o que mudou, quando e por quê) está no git
  (`historico-git.bundle`: `git clone historico-git.bundle reinf-flow`).

## 8. Como alterar o sistema

O código é da PGE e pode ser alterado livremente pela TI. Não há partes compiladas nem
dependências fechadas: tudo é Python e HTML/CSS/JavaScript legíveis.

### Ambiente de desenvolvimento

```powershell
git clone historico-git.bundle reinf-flow     # ou extraia o ZIP do código
cd reinf-flow
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" -c requirements-validated.txt
Copy-Item .env.example .env                    # REINF_AUTH_ENABLED=false para desenvolver sem login
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe reinf_service.main:app --reload --host 127.0.0.1 --port 8000
```

Com `--reload`, a API reinicia sozinha a cada alteração de código. Mudanças nas telas
(`static/`) aparecem ao recarregar o navegador (atualize o `?v=` de `app.css`/`app.js` no
`index.html` para os usuários não ficarem com a versão antiga em cache).

### Onde fica cada coisa (`src/reinf_service/`)

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Rotas da API (todas as URLs `/api/v1/...`) e entrega das telas |
| `static/index.html`, `app.js`, `app.css` | Interface principal (uma página, telas trocadas por `#endereço`) |
| `static/login.*` | Tela de login, primeiro acesso e redefinição de senha |
| `models.py`, `db.py`, `tenancy.py` | Tabelas do banco e separação por empresa |
| `event_schemas.py`, `r1000.py`, `r2000.py` | Campos e validações de cada evento (Pydantic) |
| `event_xml_builders.py`, `r1000.py`, `r2000.py`, `xml_builders.py` | Geração do XML de cada evento e do lote |
| `signing.py`, `certificate_store.py`, `xsd_validation.py`, `schema_catalog.py` | Assinatura A1, guarda cifrada do certificado, validação no XSD oficial |
| `services.py` | Criação de eventos, montagem de lotes, envio e consulta (WorkerService) |
| `reinf_client.py`, `response_parser.py`, `preflight.py` | Comunicação com a Receita, leitura dos retornos, consulta do R-1000 |
| `pipeline.py`, `import_flow.py` | Painel de pendências e "Importar e enviar" |
| `bulk_import.py`, `sheet_r2000.py`, `import_report.py` | Leitura das planilhas e relatório de linhas recusadas |
| `history.py`, `exclusion.py` | Histórico do evento, marcas Exc./Rec./Val., R-9000 e monitor de falhas |
| `auth.py`, `security.py`, `audit.py`, `mailer.py` | Login, perfis, CSRF, auditoria e e-mail de senha |
| `reference_import.py`, `rule_engine.py` | Tabelas de natureza e regras complementares (`rules/`) |
| `config.py` | Todas as variáveis `REINF_*` lidas do `.env` |

### Fluxo para uma alteração

1. Altere o código e, se mudar o banco, crie a migração em `migrations/versions/`
   (siga o padrão dos arquivos existentes) e rode `alembic upgrade head`.
2. Crie ou ajuste o teste em `tests/` (há exemplos para cada parte do sistema).
3. Rode `python -m pytest -q` e `python -m ruff check src tests` — tudo precisa passar.
4. Registre no git (`git commit`), para manter o histórico de quem mudou o quê e por quê.
5. No servidor: `docker compose ... up -d --build` (as migrações rodam sozinhas ao subir).

### Alterações comuns

- **Novo evento da EFD-Reinf:** modelo e validações (como `r2000.py`), gerador de XML, XSD em
  `schemas/catalog.json`, rota em `main.py`, tela de consulta em `EVENT_LISTS` (`app.js`) e
  formulário no `index.html`. O R-2010/R-2020 é o exemplo mais completo e recente.
- **Nova coluna na planilha:** `bulk_import.py` (R-4010) ou `sheet_r2000.py` (R-2010/R-2020) e
  `tools/gerar_modelo_planilha.py` (depois rode o gerador para atualizar o modelo).
- **Nova validação de negócio:** nos modelos (`event_schemas.py`, `r2000.py`) ou em
  `services._validate_business_rules`; as mensagens aparecem prontas na tela.
- **Visual:** cores e medidas em variáveis no início de `static/app.css` (padrão do Portal do
  Servidor da PGE-RJ); logos em `static/img/` (provisórios, copiados do portal).

## 9. Pendências conhecidas

1. **Teste com certificado A1 real** em produção restrita — ainda não feito (será a última etapa,
   com autorização do negócio). Toda a parte de comunicação foi testada com respostas simuladas.
2. Importação de XML e integração via API — aguardando definição do formato com a TI.
3. Ambiente `production` está como `scheduled` em `schemas/catalog.json` — ativar só quando o
   negócio autorizar o uso fiscal.
4. Processos de não retenção do R-2010/R-2020 não entram pela planilha (só pela edição do evento).

## 10. Conferência da entrega

`MANIFESTO-SHA256.csv` traz o hash de cada arquivo. O hash do ZIP vem em arquivo `.sha256.txt`
separado. No PowerShell: `Get-FileHash .\arquivo.zip -Algorithm SHA256`.
