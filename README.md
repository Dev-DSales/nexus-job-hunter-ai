# Nexus Job Hunter AI

Agente local para organizar oportunidades de trabalho sazonal H-2A nos Estados Unidos. O projeto atualiza o feed público do Departamento do Trabalho dos EUA, compara requisitos e salários, prepara contatos, acompanha respostas autorizadas do Gmail e agenda rotinas no Windows.

[English version](README_EN.md)

## Estado e escopo

Esta publicação contém os scripts operacionais selecionados para a versão local do Nexus. É uma ferramenta de linha de comando para Windows; não inclui uma interface web, serviço hospedado ou banco de vagas de demonstração. Os módulos antigos de API e os bancos locais não fazem parte deste pacote.

## Componentes

| Arquivo | Função |
| --- | --- |
| `backend/atualizar_feed_h2a_diario.py` | Baixa e valida o feed público H-2A. |
| `backend/analisar_salarios_v7.py` | Analisa os dados salariais do feed. |
| `backend/analisar_compatibilidade_v8.py` | Compara requisitos da vaga com um perfil local. |
| `backend/fila_contato_nexus.py` | Produz um resumo das vagas priorizadas. |
| `backend/agente_contatos_novos_nexus.py` | Mostra uma prévia; pode enviar consultas com currículo quando solicitado explicitamente. |
| `backend/monitorar_respostas_nexus.py` | Consulta conversas acompanhadas no Gmail. |
| `backend/processar_respostas_candidatura_nexus.py` | Classifica respostas; pode responder com documentos em casos configurados. |
| `backend/executar_nexus_diario.py` | Coordena uma rodada, respeita pausa e registra resultados locais. |
| `tools/configurar_tarefas_nexus.ps1` | Configura as rodadas da manhã e da tarde no Agendador do Windows. |
| `PAUSAR_NEXUS.bat` / `RETOMAR_NEXUS.bat` | Pausa ou reativa as tarefas configuradas. |

## Requisitos

- Windows 10/11 e Python 3.11 ou superior.
- Internet para baixar o feed e, opcionalmente, usar o Gmail.
- Para recursos Gmail: projeto OAuth próprio no Google Cloud e consentimento da conta usada.

## Instalação

1. Clone o repositório e abra o PowerShell na pasta do projeto.
2. Crie e ative um ambiente virtual:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Instale as dependências:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Crie seu perfil local a partir do exemplo:

   ```powershell
   Copy-Item backend\perfil_compatibilidade_nexus.json.example backend\perfil_compatibilidade_nexus.json
   ```

   Edite o novo arquivo com seus próprios critérios. Ele é ignorado pelo Git.

5. Baixe o feed e gere uma prévia:

   ```powershell
   python backend\atualizar_feed_h2a_diario.py
   python backend\agente_contatos_novos_nexus.py --resumo
   ```

## Gmail e documentos

O uso do Gmail é opcional. Crie suas próprias credenciais OAuth e salve o arquivo do cliente como `backend/credentials.json`. Depois, autorize a conta:

```powershell
python backend\autorizar_gmail_nexus.py
python backend\verificar_acesso_gmail_nexus.py
```

Configure as variáveis de ambiente do Windows para sua conta, nome e documentos. Exemplo no PowerShell, substituindo os valores pelos seus:

```powershell
[Environment]::SetEnvironmentVariable('NEXUS_GMAIL_ACCOUNT', 'seu-email@gmail.com', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_NAME', 'Seu nome', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_RESUME_PATH', 'C:\caminho\privado\resume_english.pdf', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_RECOMMENDATION_LETTER_PATH', 'C:\caminho\privado\recommendation_letter.pdf', 'User')
```

Feche e reabra o terminal depois de configurar essas variáveis. Mantenha PDFs, `credentials.json`, `token.json` e o perfil personalizado fora do Git.

## Prévia e envios

O comportamento inicial é de prévia. Para ver a fila sem enviar mensagens:

```powershell
python backend\agente_contatos_novos_nexus.py --resumo
```

O envio manual exige `--enviar`. As rotinas agendadas também ficam em prévia por padrão. Elas só podem enviar automaticamente quando `NEXUS_ENABLE_AUTOMATIC_EMAIL` estiver definido como `true` no ambiente do Windows. Revise a conta, os filtros, os destinatários e os documentos antes de habilitar essa opção. O Nexus remove duplicatas usando o estado local, que não deve ser apagado enquanto houver contatos registrados.

## Rotinas do Windows

Abra o PowerShell como usuário normal na pasta do projeto e execute:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\configurar_tarefas_nexus.ps1
```

O configurador agenda rodadas às 09:00 e 15:00 e permite despertar o computador da suspensão/hibernação. A sessão do Windows precisa continuar conectada; após desligamento completo, as tarefas interativas não executam. Use `PAUSAR_NEXUS.bat` para interromper e `RETOMAR_NEXUS.bat` para reativar.

## Privacidade e limites

Este repositório não contém credenciais OAuth, tokens Gmail, currículo, carta, banco de dados, cópias do feed, histórico de contatos ou perfil pessoal. O `.gitignore` bloqueia esses arquivos locais; confira qualquer arquivo novo antes de publicar.

As análises são preliminares e dependem dos campos publicados no feed. Confirme com o empregador salário, jornada, treinamento, condições, habilitação e patrocínio H-2A. O projeto não garante emprego nem substitui aconselhamento jurídico ou migratório. O Nexus não possui interface web nem roda em nuvem neste pacote.

## Licença

Este projeto está sob a licença MIT. Consulte o arquivo [LICENSE](LICENSE). Ela permite uso, cópia, modificação, distribuição e venda, desde que o aviso de copyright e o texto da licença sejam mantidos. O software é fornecido sem garantia.

