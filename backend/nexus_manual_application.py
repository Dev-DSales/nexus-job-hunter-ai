from __future__ import annotations

import os
import base64
import json
import re
import tempfile
from datetime import datetime
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Any
import zipfile

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
DATA = BACKEND / "data"
TOKEN = BACKEND / "token.json"
MANUAL_STATE = BACKEND / "nexus_candidaturas_manuais.json"
AUTO_A_STATE = BACKEND / "nexus_contatos_auto.json"
AUTO_B_STATE = BACKEND / "h2b_contatos_auto.json"
RESUME = Path(os.environ.get("NEXUS_RESUME_PATH", ROOT / "documentos" / "resume_english.pdf"))
RECOMMENDATION = Path(os.environ.get("NEXUS_RECOMMENDATION_LETTER_PATH", ROOT / "documentos" / "recommendation_letter.pdf"))
EXPECTED_ACCOUNT = os.environ.get("NEXUS_GMAIL_ACCOUNT", "").strip().lower()


class AlreadySentError(ValueError):
    pass


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return default if default is not None else {}


def _clean(value: Any, limit: int = 180) -> str:
    return " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())[:limit]


def _case_key(program: str, case: str) -> str:
    return f"{program.upper()}:{case}"


def _sent_keys() -> set[str]:
    state = read_json(MANUAL_STATE, {"contatos": []})
    return {
        _case_key(str(item.get("program", "")), str(case))
        for item in state.get("contatos", [])
        for case in item.get("cases", [])
    }


def _previously_contacted(program: str, case: str) -> bool:
    path = AUTO_A_STATE if program == "h2a" else AUTO_B_STATE
    state = read_json(path, {"contatos": []})
    return any(str(case) in {str(x) for x in item.get("cases", [])} for item in state.get("contatos", []))


def _load_h2a(case: str) -> dict[str, Any] | None:
    feed = DATA / "jo_latest.zip"
    if not feed.is_file():
        raise FileNotFoundError("O feed atual de vagas H-2A não está disponível.")
    with zipfile.ZipFile(feed) as archive:
        files = [name for name in archive.namelist() if name.lower().endswith(".json")]
        if not files:
            raise ValueError("O feed H-2A não contém a lista de vagas esperada.")
        jobs = json.loads(archive.read(files[0]).decode("utf-8-sig"))
    return next((job for job in jobs if str(job.get("caseNumber") or "").strip() == case), None)


def _load_h2b(case: str) -> dict[str, Any] | None:
    report = read_json(DATA / "h2b_vagas_qualificadas_latest.json", {})
    return next((job for job in report.get("vagas_prioritarias", []) if str(job.get("case") or "").strip() == case), None)


def prepare_application(program: str, case: str) -> dict[str, Any]:
    program = str(program or "").strip().lower()
    case = str(case or "").strip().upper()
    if program not in {"h2a", "h2b"}:
        raise ValueError("Programa de visto inválido.")
    if not re.fullmatch(r"[A-Z0-9-]{5,64}", case):
        raise ValueError("Identificador da vaga inválido.")

    job = _load_h2a(case) if program == "h2a" else _load_h2b(case)
    if not job:
        raise ValueError("A vaga não foi encontrada no feed atual do programa.")

    if program == "h2a":
        email = _clean(job.get("recApplyEmail"), 254)
        title = _clean(job.get("jobTitle") or "Seasonal position")
        company = _clean(job.get("empBusinessName") or job.get("empTradeName") or "the employer")
        location = ", ".join(_clean(x, 90) for x in (job.get("jobCity"), job.get("jobState")) if _clean(x, 90))
    else:
        email = _clean(job.get("email_publicado"), 254)
        title = _clean(job.get("titulo") or "Seasonal position")
        company = _clean(job.get("empresa") or "the employer")
        location = _clean(job.get("local"))

    parsed = parseaddr(email)[1]
    if parsed != email or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email):
        raise ValueError("Esta vaga não tem um e-mail público de candidatura válido no feed oficial.")
    if not RESUME.is_file():
        raise FileNotFoundError("O currículo em inglês ainda não está instalado no Nexus.")
    if not RECOMMENDATION.is_file():
        raise FileNotFoundError("A carta de recomendação assinada não está instalada no Nexus.")

    visa = "H-2A" if program == "h2a" else "H-2B"
    greeting = f"Dear Hiring Team at {company},"
    body = "\n".join([
        greeting,
        "",
        f"I am writing to apply for the {title} position (case {case}) in {location or 'the United States'}.",
        f"I am applying from Brazil and would require employer sponsorship through the {visa} program.",
        "",
        "My experience includes project-based electrical installation, maintenance, and repair; fiber-optic field work; inventory and logistics; commercial operations; administrative support; and team leadership. I have no direct farm-work experience. My attached résumé summarizes my experience and training.",
        "",
        "Please find attached my English résumé and signed letter of recommendation. I would appreciate your consideration and would be glad to provide any additional information. Please also let me know whether this opening is still active and whether you can consider an applicant from Brazil under the applicable seasonal-worker program.",
        "",
        "Thank you for your time.",
        "",
        "Sincerely,",
        os.environ.get("NEXUS_CANDIDATE_NAME", "Job Applicant"),
        os.environ.get("NEXUS_CANDIDATE_EMAIL", ""),
        os.environ.get("NEXUS_CANDIDATE_PHONE", ""),
    ])
    sent_key = _case_key(program, case)
    return {
        "program": program,
        "case": case,
        "title": title,
        "company": company,
        "location": location,
        "email": email,
        "official_url": f"https://seasonaljobs.dol.gov/jobs/{case}",
        "subject": f"Application for {title} ({case})",
        "body": body,
        "attachments": [RESUME.name, RECOMMENDATION.name],
        "already_sent": sent_key in _sent_keys(),
        "previously_contacted": _previously_contacted(program, case),
    }


def send_application(program: str, case: str, body: str | None = None) -> dict[str, Any]:
    prepared = prepare_application(program, case)
    if prepared["already_sent"]:
        raise AlreadySentError("Uma candidatura manual já foi enviada para esta vaga pelo Nexus.")
    message_body = str(body if body is not None else prepared["body"]).strip()
    if not message_body or len(message_body) > 12000:
        raise ValueError("O texto da apresentação está vazio ou excede o limite permitido.")
    if not TOKEN.is_file():
        raise FileNotFoundError("A autorização do Gmail não está disponível no Nexus.")

    credentials = Credentials.from_authorized_user_file(str(TOKEN))
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    gmail = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    account = gmail.users().getProfile(userId="me").execute().get("emailAddress", "").lower()
    if account != EXPECTED_ACCOUNT:
        raise RuntimeError("A conta Gmail autorizada não corresponde à conta configurada; nenhum e-mail foi enviado.")

    message = EmailMessage()
    message["To"] = prepared["email"]
    message["From"] = account
    message["Subject"] = prepared["subject"]
    message.set_content(message_body)
    for path in (RESUME, RECOMMENDATION):
        message.add_attachment(path.read_bytes(), maintype="application", subtype="pdf", filename=path.name)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    response = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()

    record = {
        "program": prepared["program"],
        "tipo": "candidatura_manual",
        "message_id": response.get("id"),
        "thread_id": response.get("threadId"),
        "empresa": prepared["company"],
        "email": prepared["email"],
        "cases": [prepared["case"]],
        "titulos": [prepared["title"]],
        "subject": prepared["subject"],
        "enviado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "anexos": prepared["attachments"],
    }
    state = read_json(MANUAL_STATE, {"schema": 1, "contatos": []})
    state.setdefault("schema", 1)
    state.setdefault("contatos", []).append(record)
    MANUAL_STATE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=MANUAL_STATE.parent, suffix=".tmp", delete=False) as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.flush()
        temp_path = Path(stream.name)
    temp_path.replace(MANUAL_STATE)
    return record