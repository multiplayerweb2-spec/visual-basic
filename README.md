# AD Migrator

Programa em Python para **planejar migrações de usuários de Active Directory (AD)**.

Ele recebe um CSV, valida os dados e gera um script PowerShell (`.ps1`) com comandos de criação de usuários no domínio de destino.

> ⚠️ A ferramenta gera script de migração. A execução real no AD deve ser feita por um administrador em ambiente Windows com módulo `ActiveDirectory`.

## Requisitos

- Python 3.10+
- Módulo `ActiveDirectory` disponível no host onde o script `.ps1` será executado

## Formato do CSV

Colunas obrigatórias:

- `samAccountName`
- `targetOU`

Colunas opcionais:

- `newUPN`
- `newDisplayName`
- `enabled` (`true/false`, `sim/não`, `1/0`)

Exemplo:

```csv
samAccountName,targetOU,newUPN,newDisplayName,enabled
joao.silva,"OU=Usuarios,DC=destino,DC=local",joao.silva@destino.local,João Silva,true
maria.souza,"OU=Financeiro,DC=destino,DC=local",,,false
```

## Uso

```bash
python3 ad_migrator.py \
  --input exemplos/usuarios.csv \
  --source-domain dc01.origem.local \
  --target-domain dc01.destino.local \
  --output dist/migracao_ad.ps1
```

Saída esperada:

- Script PowerShell em `dist/migracao_ad.ps1`
- Resumo no terminal com quantidade de registros processados

## Fluxo recomendado de migração

1. Execute com uma amostra pequena de usuários.
2. Revise o `.ps1` gerado com equipe de AD.
3. Rode em ambiente de homologação.
4. Agende janela de mudança para produção.
5. Faça validação pós-migração (logon, grupos, aplicações).
