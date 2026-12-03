# Nexus Job Hunter AI

Agente local para organizar vagas sazonais H-2A dos Estados Unidos. O projeto atualiza o feed oficial, analisa requisitos e salários, prepara uma fila de contatos, acompanha respostas do Gmail e oferece controles de pausa e retomada para Windows.

## O que faz

- Atualiza o feed diário de ordens H-2A.
- Compara requisitos da vaga com um perfil configurado localmente.
- Analisa a oferta salarial e estima a jornada mensal quando os dados estão disponíveis.
- Prepara consultas por empregador e acompanha conversas autorizadas no Gmail.
- Agenda rodadas diárias no Windows e oferece arquivos para pausar ou retomar.

As análises são preliminares. O candidato deve confirmar salário, jornada, treinamento, condições da vaga e patrocínio H-2A diretamente com o empregador.

## Segurança e privacidade

Este repositório público não contém credenciais OAuth, tokens Gmail, currículos, cartas, bancos de dados, feeds baixados, históricos de contato ou perfil pessoal. O `.gitignore` exclui esses arquivos locais. Não os adicione ao Git.

O envio de e-mails fica em modo de prévia por padrão. As rodadas agendadas não enviam consultas ou candidaturas automaticamente, a menos que o proprietário configure `NEXUS_ENABLE_AUTOMATIC_EMAIL=true` no ambiente local. Revise destinatários, texto e anexos antes de ativar envios.

O acesso Gmail requer credenciais OAuth próprias e consentimento do usuário. Não compartilhe `credentials.json`, `token.json` ou capturas que revelem códigos, tokens ou mensagens privadas.

## Requisitos

- Windows 10/11 para as tarefas agendadas e controles `.bat`.
- Python 3.11 ou superior.
- Acesso à internet para baixar o feed e comunicar com o Gmail.
- Projeto OAuth próprio do Google Cloud, se usar as funções do Gmail.

## Instalação básica

1. Clone este repositório em uma pasta local.
2. Crie e ative um ambiente virtual Python.
3. Instale as dependências:

   ```cmd
   python -m pip install -r requirements.txt
   ```

4. Copie `backend/perfil_compatibilidade_nexus.json.example` para `backend/perfil_compatibilidade_nexus.json` e preencha o perfil local. O arquivo resultante é ignorado pelo Git.
5. Baixe o feed:

   ```cmd
   python backend\atualizar_feed_h2a_diario.py
   ```

6. Gere uma prévia da fila de contatos:

   ```cmd
   python backend\agente_contatos_novos_nexus.py --resumo
   ```

## Gmail e documentos

Configure um cliente OAuth próprio no Google Cloud e salve o arquivo baixado como `backend/credentials.json`. Autorize a conta Gmail:

```cmd
python backend\autorizar_gmail_nexus.py
```

Defina localmente as variáveis `NEXUS_GMAIL_ACCOUNT`, `NEXUS_CANDIDATE_NAME` e, se necessário, `NEXUS_RESUME_PATH` e `NEXUS_RECOMMENDATION_LETTER_PATH`. Coloque os PDFs em uma pasta local ignorada pelo Git. Não use documentos de outra pessoa.

Para ver uma prévia de contatos, execute o agente sem `--enviar`. O modo de envio exige a opção explícita `--enviar`; as rodadas agendadas também permanecem em prévia por padrão. Só habilite envios automáticos depois de revisar os filtros, os textos, a conta e os documentos.

## Controles do Windows

Os arquivos `PAUSAR_NEXUS.bat` e `RETOMAR_NEXUS.bat` controlam as tarefas agendadas `NexusJobHunter_Rodada_Manha` e `NexusJobHunter_Rodada_Tarde`. Para configurar as tarefas, execute o PowerShell como usuário normal e rode `tools\configurar_tarefas_nexus.ps1`. O Windows precisa manter uma sessão conectada; tarefas interativas não iniciam depois de um desligamento completo.

## Limites

O Nexus não substitui aconselhamento jurídico ou migratório, não garante contratação e não deve enviar candidaturas sem revisão e autorização do proprietário da conta. Confira os requisitos e a elegibilidade com o empregador e com fontes oficiais.

## Licença

Este repositório ainda não declara uma licença de reutilização. A publicação pública permite visualizar o código no GitHub; os direitos padrão continuam reservados ao titular.

