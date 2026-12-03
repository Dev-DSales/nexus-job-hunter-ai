# Nexus Job Hunter AI

A local assistant for organizing seasonal H-2A job opportunities in the United States. It downloads the public U.S. Department of Labor feed, compares job requirements and pay, prepares employer contacts, checks authorized Gmail conversations, and schedules Windows routines.

[Versão em português](README.md)

## Scope

This public release contains selected operational scripts for the local Nexus version. It is a Windows command-line tool; it does not include a web interface, hosted service, or sample job database. Older API modules and local databases are not part of this package.

## Components

| File | Purpose |
| --- | --- |
| `backend/atualizar_feed_h2a_diario.py` | Downloads and validates the public H-2A feed. |
| `backend/analisar_salarios_v7.py` | Analyzes wage data from the feed. |
| `backend/analisar_compatibilidade_v8.py` | Compares job requirements with a local candidate profile. |
| `backend/fila_contato_nexus.py` | Summarizes prioritized jobs. |
| `backend/agente_contatos_novos_nexus.py` | Previews contacts; can send inquiries with a résumé when explicitly requested. |
| `backend/monitorar_respostas_nexus.py` | Checks tracked Gmail conversations. |
| `backend/processar_respostas_candidatura_nexus.py` | Classifies replies; can respond with documents for configured cases. |
| `backend/executar_nexus_diario.py` | Coordinates a run, honors pause state, and saves local results. |
| `tools/configurar_tarefas_nexus.ps1` | Configures morning and afternoon Windows Task Scheduler runs. |
| `PAUSAR_NEXUS.bat` / `RETOMAR_NEXUS.bat` | Pauses or re-enables configured tasks. |

## Requirements

- Windows 10/11 and Python 3.11 or newer.
- Internet access to download the feed and, optionally, use Gmail.
- Gmail features require your own Google Cloud OAuth project and account consent.

## Installation

1. Clone this repository and open PowerShell in the project folder.
2. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Create a local profile from the example:

   ```powershell
   Copy-Item backend\perfil_compatibilidade_nexus.json.example backend\perfil_compatibilidade_nexus.json
   ```

   Edit the new file with your criteria. The personalized file is ignored by Git.

5. Download the feed and preview the contact queue:

   ```powershell
   python backend\atualizar_feed_h2a_diario.py
   python backend\agente_contatos_novos_nexus.py --resumo
   ```

## Gmail and documents

Gmail is optional. Create your own OAuth credentials and save the client file as `backend/credentials.json`. Then authorize and verify your account:

```powershell
python backend\autorizar_gmail_nexus.py
python backend\verificar_acesso_gmail_nexus.py
```

Set Windows user environment variables for your account, name, and documents. Replace the sample values with your own:

```powershell
[Environment]::SetEnvironmentVariable('NEXUS_GMAIL_ACCOUNT', 'you@gmail.com', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_NAME', 'Your Name', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_RESUME_PATH', 'C:\private\resume_english.pdf', 'User')
[Environment]::SetEnvironmentVariable('NEXUS_RECOMMENDATION_LETTER_PATH', 'C:\private\recommendation_letter.pdf', 'User')
```

Close and reopen the terminal after setting these values. Keep PDFs, `credentials.json`, `token.json`, and your personalized profile out of Git.

## Preview and sending

The default behavior is preview-only. To review the queue without sending messages:

```powershell
python backend\agente_contatos_novos_nexus.py --resumo
```

Manual sending requires `--enviar`. Scheduled runs are also preview-only by default. They can send automatically only when `NEXUS_ENABLE_AUTOMATIC_EMAIL` is set to `true` in the Windows environment. Review the account, filters, recipients, and documents before enabling it. Nexus deduplicates using local state; do not delete that state while contact records are in use.

## Windows schedule

Open PowerShell as a regular user in the project folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\configurar_tarefas_nexus.ps1
```

The setup schedules runs at 09:00 and 15:00 and allows the computer to wake from sleep/hibernate. Your Windows session must remain signed in; interactive tasks do not run after a full shutdown. Use `PAUSAR_NEXUS.bat` to stop and `RETOMAR_NEXUS.bat` to resume.

## Privacy and limitations

This repository does not contain OAuth credentials, Gmail tokens, résumés, recommendation letters, databases, downloaded feed copies, contact history, or a personal profile. `.gitignore` excludes these local files; review any new files before publishing.

Analyses are preliminary and depend on fields in the public feed. Confirm pay, hours, training, work conditions, licensing, and H-2A sponsorship with the employer. The project does not guarantee employment or replace legal or immigration advice. This release has no web interface and does not run in the cloud.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE). It permits use, copying, modification, distribution, and sale, provided the copyright notice and license text are retained. The software is provided without warranty.


