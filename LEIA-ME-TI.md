# Entrega do EFD-Reinf Service à TI da PGE

Pacote de código-fonte preparado em 06/10/2026 para avaliação e instalação pela equipe de TI. Leia este arquivo antes do README original, que registra etapas anteriores do projeto.

## O que foi entregue

- Backend Python/FastAPI e interface HTML, CSS e JavaScript.
- Formulários R-1000, R-4010, R-4020 e R-4099.
- Importação Excel/CSV, geração e validação XSD do XML, assinatura A1, lotes, transmissão e consulta de recibos.
- Login, permissões por empresa, auditoria e recuperação de senha dependente de SMTP.
- Migrações Alembic, SQLite para avaliação local e configuração PostgreSQL para servidor.
- Dockerfile, Docker Compose, configuração Caddy/HTTPS e script de backup PostgreSQL.
- Testes automatizados com exemplos anonimizados, schemas, modelo Excel vazio e documentos oficiais disponíveis no projeto.
- Lista de versões instaladas no ambiente de origem em `requirements-validated.txt`.

Este é um projeto Python: o ZIP não é um instalador nem um executável independente. A TI precisa instalar as dependências e configurar o ambiente. A distribuição não contém ambiente virtual.

## Dados e credenciais

Foram excluídos: `.env`, `.env.production`, banco SQLite original, certificados PFX/P12/PEM, senhas, chaves de criptografia, logs, eventos/recibos reais, planilhas preenchidas e arquivos temporários. A instalação começa sem usuários e sem histórico fiscal. Referências aos documentos usados na instalação de origem foram substituídas nos exemplos de teste da cópia entregue.

Os arquivos `.env.example` e `.env.production.example` são modelos, não configurações prontas. Certificado e senha devem ser cadastrados pelo responsável autorizado no ambiente de destino. O histórico local só deve ser migrado em procedimento separado, com autorização e canal institucional apropriado.

## Avaliação local no Windows

Pré-requisitos: Python 3.11 ou superior (origem: Python 3.12), acesso aos repositórios de dependências e PowerShell. Execute os comandos dentro da pasta extraída `efd-reinf-service`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" -c requirements-validated.txt
Copy-Item .env.example .env
```

No `.env`, mantenha `REINF_ENVIRONMENT=restricted`, configure `REINF_AUTH_ENABLED=true`, `REINF_COOKIE_SECURE=false` e `REINF_ALLOWED_HOSTS=localhost,127.0.0.1,testserver`. Para avaliar apenas a interface, deixe `REINF_PFX_PATH` e `REINF_PFX_PASSWORD` vazios.

Gere uma chave para armazenamento cifrado de certificados e informe o resultado em `REINF_SECRETS_KEY` no `.env`; guarde-a em local seguro:

```powershell
.\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe reinf_service.main:app --host 127.0.0.1 --port 8000
```

Abra `http://localhost:8000/login` e faça o cadastro inicial. O terminal deve permanecer aberto; `Ctrl+C` encerra a API. O endereço é acessível somente no computador que executa o serviço.

Para carregar as tabelas de referência disponíveis neste pacote:

```powershell
.\.venv\Scripts\reinf-import-tables.exe R-4010 "tabelas\EFD-REINF - Tabela R-4010.xlsx" --replace
.\.venv\Scripts\reinf-import-tables.exe R-4020 "tabelas\EFD-REINF - Tabela R-4020.xlsx" --replace
```

As tabelas incluídas são do pacote de 15/01/2026, complementadas em 26/11/2026 com as linhas da NT EFD-Reinf 04/2026 (natureza 11009 na Tabela 01, R-4010 e R-4020; natureza 20011 na Tabela 01). Os schemas e a auditoria documental incluídos refletem a seleção registrada em 07/08/2026. Esta entrega não atualiza nem certifica a vigência da documentação fiscal em 06/10/2026: conferir versões oficiais antes de homologação ou uso fiscal.

## API e worker

A API apresenta as telas e também possui uma ação de transmissão explícita. O worker processa a fila e pode transmitir lotes pendentes automaticamente quando iniciado. Para uma demonstração da interface, inicie somente a API e não acione transmissão.

Para testar processamento de fila, após configurar certificado, empresa e ambiente autorizado, use outro terminal:

```powershell
.\.venv\Scripts\reinf-worker.exe
```

O cadastro R-1000 deve estar vigente no mesmo ambiente e período usados nos testes. Os serviços da Receita exigem conectividade HTTPS e autenticação com certificado A1. Produção restrita é o ambiente definido para este módulo. A configuração de infraestrutura chamada `production` nos arquivos Compose significa implantação do serviço em servidor; o modelo de variáveis mantém `REINF_ENVIRONMENT=restricted`.

## Instalação em servidor institucional

Consulte `docs/DEPLOYMENT.md`, `compose.production.yaml`, `deploy/Caddyfile`, `deploy/preflight.py` e `deploy/backup.sh`. Use PostgreSQL, HTTPS, autenticação habilitada, nomes de host autorizados e segredos exclusivos do destino. SMTP precisa ser configurado para recuperação de senha por e-mail.

A TI deverá adaptar domínio, proxy, certificados HTTPS e backups à infraestrutura institucional. O comando Compose documentado inicia também o worker. Faça primeiro a avaliação sem dados fiscais e depois configure a operação autorizada. As rotinas de backup incluídas requerem armazenamento protegido e teste de restauração; a chave de criptografia deve ser preservada separadamente.

Não foi feita implantação ou homologação no servidor da PGE por meio deste pacote. As versões em `requirements-validated.txt` são um registro do ambiente Windows de origem; a instalação Linux/container deve ser validada pela TI.

## Verificação e manutenção

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
```

Antes da entrega, a cópia com testes anonimizados foi verificada. O erro de login causado pela tentativa de excluir um `AuthThrottle` ainda pendente foi corrigido em `src/reinf_service/auth.py`, com teste de regressão em `tests/test_auth_multitenancy.py`.

Os arquivos `.py` em `src/reinf_service` contêm as regras, API, persistência, assinatura e comunicação com a Receita; `src/reinf_service/static` contém a interface; `migrations` contém a evolução do banco; `schemas` contém os XSD; `rules` contém regras complementares por vigência.

O arquivo `MANIFESTO-SHA256.csv` registra os hashes dos arquivos entregues. O SHA-256 do ZIP é fornecido em arquivo separado para conferência da transferência.
