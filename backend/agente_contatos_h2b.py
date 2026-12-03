"""Envia consultas H-2B aprovadas a empregadores com email oficial publicado."""
from __future__ import annotations
import os
import argparse, base64, json, sys, tempfile, time
from datetime import datetime
from collections import defaultdict
from email.message import EmailMessage
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
REPORT = BACKEND / "data" / "h2b_vagas_qualificadas_latest.json"
STATE = BACKEND / "h2b_contatos_auto.json"
TOKEN = BACKEND / "token.json"
PAUSE_FLAG = ROOT / "AGENT_DISABLED.flag"
EXPECTED_ACCOUNT = os.environ.get("NEXUS_GMAIL_ACCOUNT", "").strip().lower()


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def save_state(data: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="h2b_contacts_", suffix=".tmp", dir=STATE.parent, delete=False) as f:
            temp = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
        temp.replace(STATE)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def eligible_groups(report: dict, sent_cases: set[str]) -> list[dict]:
    grouped = defaultdict(list)
    for job in report.get("vagas_prioritarias", []):
        case = str(job.get("case") or "").strip()
        email = str(job.get("email_publicado") or "").strip()
        company = str(job.get("empresa") or "").strip()
        if not case or case in sent_cases or "@" not in email or not company:
            continue
        grouped[(email.lower(), company)].append(job)
    return [{"email": email, "empresa": company, "vagas": jobs} for (email, company), jobs in sorted(grouped.items())]


def build_email(group: dict) -> EmailMessage:
    lines = []
    for job in group["vagas"]:
        wage = job.get("salario", {}).get("minimo_usd_hora")
        unit = job.get("salario", {}).get("unidade") or "hour"
        pay = f"US$ {wage:g}/{unit}" if isinstance(wage, (int, float)) else "the wage listed in the job order"
        hours = job.get("horas_mensais_estimadas")
        schedule = f"about {hours:g} hours per month" if isinstance(hours, (int, float)) else "the schedule listed in the order"
        dates = job.get("periodo", {})
        lines.append(f"- {job.get('titulo') or 'H-2B position'} (case {job['case']}), {job.get('local') or 'location in job order'}; {pay}; {schedule}; dates {dates.get('inicio') or 'not listed'} to {dates.get('fim') or 'not listed'}. Official listing: {job.get('url_vaga_oficial')}")
    body = [
        "Hello,", "", "I am interested in the following seasonal H-2B position(s):", *lines, "",
        "I am applying from Brazil and would need the employer to consider me for H-2B sponsorship. I have about 14 years of experience across technical field work, including project-based electrical installation, maintenance and repair, fiber-optic infrastructure, logistics, operations, administration, and team support. I do not have direct agricultural experience.", "",
        "Could you please confirm whether each opening is still active, whether you can consider an applicant from Brazil for H-2B sponsorship, and the current wage, weekly hours, contract dates, and any experience or license requirements? Please also clarify housing and meal costs, daily transportation, and the applicable travel and fee arrangements under the job order.", "",
        "I understand that a Notice of Acceptance in the DOL 9142B feed does not by itself confirm final certification, petition approval, or visa issuance. I would be glad to provide my English resume and supporting documents if the opening and sponsorship are a potential fit.", "",
        "Thank you,", os.environ.get("NEXUS_CANDIDATE_NAME", "Job Applicant"),
    ]
    msg = EmailMessage()
    msg["To"] = group["email"]
    msg["Subject"] = f"Inquiry about {len(group['vagas'])} H-2B opening(s) at {group['empresa']}"
    msg.set_content("\n".join(body))
    return msg


def main() -> int:
    parser = argparse.ArgumentParser(description="Contacts only H-2B priority employers using published application emails.")
    parser.add_argument("--enviar", action="store_true", help="Send the approved H-2B inquiries through Gmail")
    args = parser.parse_args()
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: nenhum contato H-2B processado.")
        return 0
    if not REPORT.is_file():
        raise FileNotFoundError(f"Relatorio H-2B nao encontrado: {REPORT}")
    report = read_json(REPORT, {})
    state = read_json(STATE, {"schema": 1, "contatos": []})
    sent_cases = {case for item in state.get("contatos", []) for case in item.get("cases", [])}
    groups = eligible_groups(report, sent_cases)
    print("NEXUS - CONTATOS H-2B")
    print("Vagas prioritarias:", report.get("quantidades", {}).get("prioridade", 0))
    print("Processos novos com email de candidatura publicado:", sum(len(group["vagas"]) for group in groups))
    print("Empregadores novos:", len(groups))
    print("Modo:", "ENVIO" if args.enviar else "PREVIA")
    for group in groups:
        print(f"{group['empresa']} | {group['email']} | {', '.join(job['case'] for job in group['vagas'])}")
    if not args.enviar or not groups:
        return 0
    if not TOKEN.is_file():
        raise FileNotFoundError(f"Token Gmail nao encontrado: {TOKEN}")
    credentials = Credentials.from_authorized_user_file(str(TOKEN))
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    gmail = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    account = gmail.users().getProfile(userId="me").execute().get("emailAddress", "").lower()
    if account != EXPECTED_ACCOUNT:
        raise RuntimeError("Conta Gmail inesperada; nenhum contato H-2B enviado.")
    state.setdefault("schema", 1)
    state.setdefault("contatos", [])
    sent = 0
    for index, group in enumerate(groups):
        if PAUSE_FLAG.exists():
            print("Pausa detectada; contatos restantes ficam para a proxima rodada.")
            break
        message = build_email(group)
        message["From"] = account
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        try:
            response = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
        except HttpError as error:
            print(f"Gmail interrompeu o envio para {group['empresa']}: {error}")
            return 1
        state["contatos"].append({
            "message_id": response.get("id"), "thread_id": response.get("threadId"),
            "empresa": group["empresa"], "email": group["email"],
            "cases": [job["case"] for job in group["vagas"]],
            "titulos": [job.get("titulo") for job in group["vagas"]],
            "anexos": [], "tipo": "consulta_inicial_h2b", "enviado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        })
        save_state(state)
        sent += 1
        print(f"Consulta H-2B enviada a {group['empresa']} ({group['email']}).")
        if index < len(groups) - 1:
            time.sleep(1)
    print(f"Consultas H-2B enviadas: {sent}. Sem anexos.")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERRO H-2B: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)