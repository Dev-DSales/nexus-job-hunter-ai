# Nexus Job Hunter AI 2.0

**Versão 2.0** — Assistente local para acompanhar oportunidades sazonais H-2A e H-2B. Atualiza feeds públicos, organiza vagas por categoria, avalia requisitos e salários, registra o andamento diário no painel e ajuda a preparar candidaturas. A integração com Gmail é configurada pelo próprio usuário; contatos ficam em prévia por padrão e qualquer envio exige configuração e revisão. O projeto não oferece emprego, visto ou aconselhamento jurídico.

## Componentes

- Atualização dos feeds públicos H-2A e H-2B e análise de elegibilidade.
- Painel local em `http://127.0.0.1:8765/`, com separação H-2A/H-2B, histórico local e envio manual após revisão.
- Prévia de contatos por padrão. O envio manual requer a opção explícita `--enviar`.
- As rotinas agendadas só habilitam envio automático quando `NEXUS_ENABLE_AUTOMATIC_EMAIL=true` estiver configurado no Windows.

## Instalação no Windows

1. Instale Python 3.11 ou superior e clone este repositório.
2. No PowerShell, entre na pasta e instale as dependências:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item backend\perfil_compatibilidade_nexus.json.example backend\perfil_compatibilidade_nexus.json
   ```

3. Edite somente o arquivo local `backend/perfil_compatibilidade_nexus.json` com seus critérios.
4. Para usar Gmail, crie um projeto OAuth próprio, salve o cliente em `backend/credentials.json` e autorize a conta:

   ```powershell
   python backend\autorizar_gmail_nexus.py
   python backend\verificar_acesso_gmail_nexus.py
   ```

5. Configure as variáveis de ambiente do usuário com sua própria conta e caminhos privados:

   ```powershell
   [Environment]::SetEnvironmentVariable('NEXUS_GMAIL_ACCOUNT', 'sua-conta-Gmail', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_NAME', 'Seu nome', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_EMAIL', 'seu-email-de-candidato', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_PHONE', 'seu telefone', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_RESUME_PATH', 'C:\caminho privado\resume_english.pdf', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_RECOMMENDATION_LETTER_PATH', 'C:\caminho privado\recommendation_letter.pdf', 'User')
   ```

   Feche e reabra o terminal depois. Não adicione credenciais, tokens, perfil, currículos, cartas, histórico ou bancos ao Git.

## Uso

Abra o painel local:

```powershell
python backend\painel_nexus.py
```

Atualize os feeds e confira a fila sem enviar mensagens:

```powershell
python backend\atualizar_feed_h2a_diario.py
python backend\atualizar_feed_h2b_diario.py
python backend\analisar_vagas_h2b.py
python backend\agente_contatos_novos_nexus.py
python backend\agente_contatos_h2b.py
```

O executor diário pode ser instalado no Agendador do Windows pelo script `tools/configurar_tarefas_nexus.ps1`. A rotina fica em modo de prévia por padrão. Só habilite envio automático depois de revisar perfil, conta, filtros, destinatários e anexos:

```powershell
[Environment]::SetEnvironmentVariable('NEXUS_ENABLE_AUTOMATIC_EMAIL', 'true', 'User')
```

O Nexus mantém deduplicação e histórico no computador. Não apague os arquivos locais de estado enquanto eles forem necessários.

## Privacidade e limites

Currículos, cartas, credenciais OAuth, tokens, perfil de candidato, feeds baixados, registros de contatos, bancos, logs e dados de execução ficam locais e são ignorados pelo Git. Revise novos arquivos antes de qualquer publicação. As análises dependem das informações publicadas no feed; confirme detalhes e patrocínio diretamente com o empregador. O computador e a sessão do Windows precisam estar disponíveis para tarefas locais.

## Licença

MIT. Consulte `LICENSE`.
