# Publicação segura do Reinf Flow

O arquivo `compose.production.yaml` mantém o PostgreSQL em rede interna, expõe somente o Caddy nas portas 80/443 e grava um `pg_dump` diário em `./backups`.

## Preparação

1. Use um servidor Linux atualizado, com Docker Compose, firewall liberando somente SSH, 80 e 443.
2. Aponte o registro DNS do domínio para o IP do servidor.
3. Copie `.env.production.example` para `.env.production` e troque todos os valores de exemplo.
4. Gere a chave que criptografa o PFX e sua senha:

   ```bash
   python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
   ```

5. Guarde `REINF_SECRETS_KEY`, as credenciais SMTP e a senha do PostgreSQL no cofre de segredos do servidor. Não as envie ao Git.
6. Suba os serviços:

   ```bash
   docker compose --env-file .env.production -f compose.production.yaml up -d --build
   ```

O Caddy obtém e renova o certificado HTTPS quando o DNS aponta para o servidor e as portas 80/443 estão acessíveis.

Em rede interna (sem DNS público), troque no `deploy/Caddyfile` a emissão automática pelo certificado institucional (`tls /caminho/cert.pem /caminho/chave.pem`) ou publique atrás do proxy da PGE.

## Tabelas de natureza de rendimento

Depois de subir os serviços, carregue as tabelas que acompanham o pacote:

```bash
docker compose --env-file .env.production -f compose.production.yaml exec api reinf-import-tables R-4010 "tabelas/EFD-REINF - Tabela R-4010.xlsx" --replace
docker compose --env-file .env.production -f compose.production.yaml exec api reinf-import-tables R-4020 "tabelas/EFD-REINF - Tabela R-4020.xlsx" --replace
```

## Fila automática (worker)

O serviço `worker` transmite sozinho os lotes da fila e por isso **não sobe** com o comando acima: a transmissão é feita pela tela, com confirmação do usuário. Para ligar a fila automática (decisão do negócio):

```bash
docker compose --env-file .env.production -f compose.production.yaml --profile worker up -d
```

## Primeiro administrador

Acesse `https://SEU_DOMINIO/login`. Na instalação remota, informe também o `REINF_BOOTSTRAP_TOKEN`. O primeiro cadastro cria a empresa, o administrador e vincula eventual histórico migrado. Depois disso, o endpoint de instalação deixa de aceitar novos cadastros.

O certificado A1 deve ser enviado na área administrativa. O PFX e sua senha são validados em memória e gravados cifrados no PostgreSQL; o arquivo não é montado nos contêineres de produção.

## Backup e restauração

O serviço `backup` gera um arquivo no formato custom do PostgreSQL a cada 24 horas e mantém 30 dias por padrão. A pasta `./backups` deve estar em disco criptografado e ser replicada para armazenamento externo com versionamento.

Teste a restauração periodicamente em um banco vazio:

```bash
docker compose --env-file .env.production -f compose.production.yaml exec -T postgres createdb -U reinf reinf_restore_test
docker compose --env-file .env.production -f compose.production.yaml exec -T postgres pg_restore -U reinf -d reinf_restore_test --clean --if-exists < backups/ARQUIVO.dump
```

O backup só é considerado válido depois de um teste de restauração. A chave `REINF_SECRETS_KEY` precisa ser preservada separadamente; sem ela, os certificados cifrados não podem ser recuperados.

