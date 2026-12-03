# Nexus Job Hunter AI 2.0

**Version 2.0** — A local assistant for tracking seasonal H-2A and H-2B opportunities. It refreshes public feeds, organizes jobs by category, reviews requirements and wages, records daily progress in a dashboard, and helps prepare applications. The user configures Gmail integration; contact runs default to preview, and sending requires configuration and review. The project does not provide a job, visa, or legal advice.

## Components

- Updates the public H-2A and H-2B feeds and analyzes job eligibility.
- Local dashboard at `http://127.0.0.1:8765/`, with separate H-2A/H-2B views, local history, and manual application sending after review.
- Contact scripts run in preview mode by default. Manual sending requires the explicit `--enviar` option.
- Scheduled email sending stays disabled unless `NEXUS_ENABLE_AUTOMATIC_EMAIL=true` is set in Windows.

## Windows setup

1. Install Python 3.11 or newer and clone this repository.
2. Open PowerShell in the project folder and install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item backend\perfil_compatibilidade_nexus.json.example backend\perfil_compatibilidade_nexus.json
   ```

3. Edit only the local `backend\perfil_compatibilidade_nexus.json` with your criteria.
4. For Gmail, create your own Google OAuth project, save its client file as `backend\credentials.json`, and authorize your account:

   ```powershell
   python backend\autorizar_gmail_nexus.py
   python backend\verificar_acesso_gmail_nexus.py
   ```

5. Set your own account and private document paths in the Windows user environment:

   ```powershell
   [Environment]::SetEnvironmentVariable('NEXUS_GMAIL_ACCOUNT', 'your-Gmail-account', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_NAME', 'Your name', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_EMAIL', 'your-candidate-email', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_CANDIDATE_PHONE', 'your phone', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_RESUME_PATH', 'C:\private\resume_english.pdf', 'User')
   [Environment]::SetEnvironmentVariable('NEXUS_RECOMMENDATION_LETTER_PATH', 'C:\private\recommendation_letter.pdf', 'User')
   ```

   Close and reopen the terminal afterward. Never add credentials, tokens, a filled profile, resumes, letters, contact history, or databases to Git.

## Use

Start the local dashboard:

```powershell
python backend\painel_nexus.py
```

Update both feeds and preview contacts without sending messages:

```powershell
python backend\atualizar_feed_h2a_diario.py
python backend\atualizar_feed_h2b_diario.py
python backend\analisar_vagas_h2b.py
python backend\agente_contatos_novos_nexus.py
python backend\agente_contatos_h2b.py
```

The daily runner can be scheduled with `tools\configurar_tarefas_nexus.ps1`. Scheduled runs stay in preview mode by default. Review the profile, account, filters, recipients, and attachments before enabling automatic employer email:

```powershell
[Environment]::SetEnvironmentVariable('NEXUS_ENABLE_AUTOMATIC_EMAIL', 'true', 'User')
```

Nexus stores deduplication and contact history locally. Keep these state files while their records are in use.

## Privacy and limits

Resumes, recommendation letters, OAuth credentials, Gmail tokens, candidate profiles, downloaded feeds, contact records, databases, logs, and run state stay local and are excluded by Git. Review new files before publishing. Analyses depend on fields in the public feeds; confirm job details and sponsorship with the employer. Windows and the signed-in user session must be available for scheduled local runs.

## License

MIT. See `LICENSE`.
