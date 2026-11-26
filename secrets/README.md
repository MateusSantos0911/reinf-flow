# Certificado A1

Este diretório existe apenas como ponto de montagem local. Arquivos `.pfx`, `.p12`, `.pem`
e `.env` são ignorados pelo Git.

O nome padronizado para execução local e Docker é `certificado.pfx`.

Nunca grave a senha do certificado no banco de dados, no código ou em imagem Docker. Informe-a
somente em `REINF_PFX_PASSWORD` no arquivo `.env` local ou em um cofre de segredos. A aplicação
carrega o `.env` automaticamente e o dashboard informa se arquivo e senha foram validados.

