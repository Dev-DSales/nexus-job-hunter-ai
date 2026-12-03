"""Avalia respostas dos empregadores e envia documentos somente em casos claros.

Modo padrao: previa. Com --enviar, envia o curriculo e a carta quando a resposta
confirma explicitamente H-2A, experiencia relacionada e eventuais requisitos de
habilitacao. Casos ambiguos ficam para revisao. Consulta somente threads Nexus.
"""
from __future__ import annotations

import os
import argparse
import base64
import html
import json
import re
import sys
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
FEED = BACKEND / "data" / "jo_latest.zip"
PROFILE = BACKEND / "perfil_compatibilidade_nexus.json"
V8_PATH = BACKEND / "analisar_compatibilidade_v8.py"
V7_PATH = BACKEND / "analisar_salarios_v7.py"
TOKEN = BACKEND / "token.json"
CONTACT_STATE = BACKEND / "nexus_contatos_auto.json"
STATE = BACKEND / "nexus_candidaturas_processadas.json"
PAUSE_FLAG = ROOT / "AGENT_DISABLED.flag"
EXPECTED_ACCOUNT = os.environ.get("NEXUS_GMAIL_ACCOUNT", "").strip().lower()
RESUME = Path(os.environ.get("NEXUS_RESUME_PATH", ROOT / "documentos" / "resume_english.pdf"))
LETTER = Path(os.environ.get("NEXUS_RECOMMENDATION_LETTER_PATH", ROOT / "documentos" / "recommendation_letter.pdf"))

BASELINE = []


def importar(nome: str, caminho: Path):
    import importlib.util
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo necessario nao encontrado: {caminho}")
    spec = importlib.util.spec_from_file_location(nome, caminho)
    if spec is None or spec.loader is None:
        raise ImportError(f"Nao foi possivel carregar {caminho}")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def cabecalho(mensagem: dict, nome: str) -> str:
    for h in mensagem.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == nome.lower():
            return h.get("value", "")
    return ""


def corpo_texto(payload: dict) -> list[str]:
    partes = []
    mime = payload.get("mimeType", "")
    data = payload.get("body", {}).get("data")
    if data and mime in {"text/plain", "text/html"}:
        try:
            text = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
            if mime == "text/html":
                text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
                text = re.sub(r"(?s)<[^>]+>", " ", text)
                text = html.unescape(text)
            partes.append(text)
        except (ValueError, UnicodeError):
            pass
    for child in payload.get("parts", []):
        partes.extend(corpo_texto(child))
    return partes


def limpar_citacoes(texto: str) -> str:
    linhas = []
    for linha in texto.splitlines():
        low = linha.strip().lower()
        if linha.lstrip().startswith(">"):
            break
        if re.match(r"^(on .{4,120}wrote:|from:|de:|-----original message-----)", low):
            break
        linhas.append(linha)
    return "\n".join(linhas).strip().lower()


def classificar_resposta(texto: str, vaga: dict, analise_v7: dict, perfil_vaga: dict) -> tuple[str, list[str]]:
    t = limpar_citacoes(texto)
    motivos = []
    if not t:
        return "REVISAR", ["Resposta sem texto interpretavel."]

    negativas_h2a = ("cannot sponsor", "can't sponsor", "do not sponsor", "don't sponsor", "no h-2a", "no h2a", "not eligible for h-2a")
    if any(x in t for x in negativas_h2a):
        return "NAO_COMPATIVEL", ["Empregador negou o patrocinio H-2A."]
    h2a_ok = any(x in t for x in (
        "we can sponsor h-2a", "we sponsor h-2a", "we will sponsor h-2a",
        "h-2a sponsorship is available", "h2a sponsorship is available",
        "we can sponsor an international worker", "we can sponsor you",
        "we can hire you under h-2a", "we will hire you under h-2a",
    ))
    if h2a_ok:
        motivos.append("Patrocinio H-2A confirmado explicitamente.")
    else:
        motivos.append("Falta confirmacao explicita de patrocinio H-2A para o candidato.")

    meses = int(float(vaga.get("jobMinexpmonths") or 0))
    negativas_exp = ("must have prior experience", "require prior experience", "cannot waive experience", "experience is mandatory", "not qualified without experience")
    if any(x in t for x in negativas_exp):
        return "NAO_COMPATIVEL", ["Empregador manteve experiencia previa como requisito impeditivo."]
    exp_ok = meses == 0 or any(x in t for x in (
        "your experience is acceptable", "your related experience is acceptable",
        "we can consider your background", "we can consider your experience",
        "we will consider your background", "related experience is fine",
        "you are welcome to apply", "please apply",
        "please send your resume", "please submit your resume",
        "no prior experience required", "no experience required",
        "training can replace experience", "we can waive the experience requirement",
    ))
    if exp_ok:
        motivos.append("Experiencia relacionada aceita ou nao exigida.")
    else:
        motivos.append("Aceitacao da experiencia relacionada ainda nao confirmada.")

    treinamento_no_feed = "A oferta informa treinamento." in perfil_vaga.get("pontos_compativeis", [])
    neg_treino = any(x in t for x in ("no training is provided", "training is not provided", "we do not provide training", "no training available"))
    if neg_treino:
        return "NAO_COMPATIVEL", ["Empregador informou que nao oferece o treinamento listado."]
    if treinamento_no_feed:
        motivos.append("Treinamento consta na oferta do feed.")
    else:
        motivos.append("Treinamento da oferta nao foi validado.")

    texto_vaga = " ".join(str(vaga.get(k) or "") for k in ("jobTitle", "jobDuties", "jobAddReqinfo")).lower()
    motorista = str(vaga.get("jobIsDriver", "")).lower() in {"1", "true", "yes"} or any(x in texto_vaga for x in (
        "class a cdl", "class b cdl", "cdl required", "commercial driver's license",
        "commercial driver license", "must obtain cdl", "class a license", "class b license",
    ))
    if motorista:
        if any(x in t for x in ("must have a cdl before starting", "license required before starting", "must already have a cdl", "license must be held at hire")):
            return "NAO_COMPATIVEL", ["Habilitacao exigida antes do inicio do contrato."]
        dias = re.search(r"\b(30|45|60|90)\s+days?\b", t)
        pos_inicio = any(x in t for x in ("after starting", "after you start", "after employment begins", "after hire", "once hired"))
        licenca_ok = ("no license is required" in t or "no cdl is required" in t or "no cdl required" in t or bool(dias and int(dias.group(1)) >= 30 and pos_inicio))
        if licenca_ok:
            motivos.append("Prazo da habilitacao compativel com o minimo de 30 dias.")
        else:
            motivos.append("Prazo e categoria da habilitacao ainda precisam de revisao.")
    else:
        licenca_ok = True

    salario_v7 = analise_v7.get("salario_h2a")
    valores = re.findall(r"\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)\s*(?:/\s*(?:hour|hr)|per hour|hourly|an hour)", t)
    salario_no_texto = [float(x.replace(",", "")) for x in valores]
    piso = float(perfil.get("salario_minimo_usd_hora", 15))
    if salario_no_texto and min(salario_no_texto) < piso:
        return "NAO_COMPATIVEL", ["Resposta informa salario horario abaixo do piso do perfil."]
    salario_ok = analise_v7.get("status") == "PRIORIDADE" and salario_v7 is not None and salario_v7 >= piso
    if salario_ok:
        motivos.append("Salario V7 permanece acima do piso do perfil.")
    else:
        motivos.append("Salario precisa de revisao V7.")

    peso = vaga.get("jobLiftingWeight")
    try:
        limite_kg = float(perfil.get("condicoes_de_trabalho", {}).get("limite_levantamento_kg", 23))
        peso_alto = bool(str(vaga.get("jobIsLifting", "")).lower() in {"1", "true", "yes"} and float(peso) * 0.453592 > limite_kg)
    except (TypeError, ValueError):
        peso_alto = False
    if peso_alto:
        return "NAO_COMPATIVEL", ["Peso exigido supera o limite informado no perfil."]

    pendencias_fisicas = perfil_vaga.get("a_confirmar", [])
    if pendencias_fisicas:
        motivos.append("Ha pendencia fisica ou operacional que requer revisao humana: " + "; ".join(pendencias_fisicas))

    # The Fritchman posting has explicit hourly production quotas. Do not infer
    # acceptance from a generic invitation to apply; require a human check.
    if str(vaga.get("caseNumber", "")) == "JO-A-300-26336-400761":
        motivos.append("A vaga inclui metas de producao por hora; verificar compatibilidade antes de candidatar.")

    if h2a_ok and exp_ok and treinamento_no_feed and licenca_ok and salario_ok and not pendencias_fisicas and str(vaga.get("caseNumber", "")) != "JO-A-300-26336-400761":
        return "CANDIDATURA_COMPATIVEL", motivos
    return "REVISAR", motivos


def enviar_documentos(gmail, conta: str, contato: dict, mensagem_resposta: dict, casos: list[dict]) -> str:
    if not RESUME.is_file() or not LETTER.is_file():
        raise FileNotFoundError("Curriculo em ingles ou carta assinada nao encontrado; documentos nao enviados.")
    remetente = parseaddr(cabecalho(mensagem_resposta, "From"))[1]
    if not remetente:
        raise ValueError("Remetente da resposta nao identificado.")
    subject = cabecalho(mensagem_resposta, "Subject")
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    msg = EmailMessage()
    msg["To"] = remetente
    msg["From"] = conta
    msg["Subject"] = subject
    msg["In-Reply-To"] = cabecalho(mensagem_resposta, "Message-ID")
    refs = cabecalho(mensagem_resposta, "References")
    msg["References"] = (refs + " " + cabecalho(mensagem_resposta, "Message-ID")).strip()
    linhas = [
        "Hello,",
        "",
        "Thank you for confirming the position requirements. I would like to submit my application for:",
    ]
    linhas.extend(f"- {v.get('jobTitle')} (case {v.get('caseNumber')})" for v in casos)
    linhas.extend([
        "",
        (
            "My signed letter of recommendation is attached. I included my English resume in my initial inquiry."
            if contato.get("resume_attached")
            else "My English resume and signed letter of recommendation are attached."
        ),
        "Please let me know the next steps in the application and H-2A process.",
        "",
        "Thank you,",
        os.environ.get("NEXUS_CANDIDATE_NAME", "Job Applicant"),
    ])
    msg.set_content("\n".join(linhas))
    if not contato.get("resume_attached"):
        msg.add_attachment(RESUME.read_bytes(), maintype="application", subtype="pdf", filename="English_Resume.pdf")
    msg.add_attachment(LETTER.read_bytes(), maintype="application", subtype="pdf", filename="Recommendation_Letter.pdf")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    result = gmail.users().messages().send(
        userId="me", body={"raw": raw, "threadId": contato.get("thread_id") or mensagem_resposta.get("threadId")}
    ).execute()
    return result.get("id", "")


def notificar_candidato(gmail, conta: str, contato: dict, casos: list[dict], sent_id: str) -> None:
    msg = EmailMessage()
    msg["To"] = conta
    msg["From"] = conta
    msg["Subject"] = f"Nexus: candidatura enviada para {contato.get('empresa', 'empregador')}"
    nomes = "\n".join(f"- {v.get('jobTitle')} ({v.get('caseNumber')})" for v in casos)
    msg.set_content(
        "O Nexus enviou seu curriculo em ingles e sua carta de recomendacao assinada.\n\n"
        f"Empregador: {contato.get('empresa', 'nao identificado')}\n"
        f"Vagas:\n{nomes}\n\n"
        f"Identificador do envio no Gmail: {sent_id}\n"
        "Confira a pasta Enviados do Gmail para ver a mensagem."
    )
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    gmail.users().messages().send(userId="me", body={"raw": raw}).execute()


def main() -> int:
    parser = argparse.ArgumentParser(description="Avalia respostas do Nexus; padrao previa, --enviar anexa documentos nos casos claros.")
    parser.add_argument("--enviar", action="store_true", help="Envia os PDFs em respostas explicitamente compativeis")
    args = parser.parse_args()
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: respostas nao processadas.")
        return 0
    if not TOKEN.is_file():
        raise FileNotFoundError(f"Token Gmail nao encontrado: {TOKEN}")

    cred = Credentials.from_authorized_user_file(str(TOKEN))
    if cred.expired and cred.refresh_token:
        cred.refresh(Request())
    gmail = build("gmail", "v1", credentials=cred, cache_discovery=False)
    conta = gmail.users().getProfile(userId="me").execute().get("emailAddress", "").lower()
    if conta != EXPECTED_ACCOUNT:
        raise RuntimeError("Conta Gmail inesperada; envio interrompido.")

    v8 = importar("nexus_v8_respostas", V8_PATH)
    v7 = importar("nexus_v7_respostas", V7_PATH)
    perfil = json.loads(PROFILE.read_text(encoding="utf-8-sig"))
    vagas = v8.carregar_feed(FEED)
    por_case = {str(v.get("caseNumber", "")).strip(): v for v in vagas}

    state = json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.is_file() else {"processed_replies": [], "applications_sent": []}
    processados = set(state.get("processed_replies", []))
    ja_enviados = set(state.get("applications_sent", []))
    contatos = list(BASELINE)
    if CONTACT_STATE.is_file():
        auto = json.loads(CONTACT_STATE.read_text(encoding="utf-8-sig"))
        existentes = {x["message_id"] for x in contatos}
        for x in auto.get("contatos", []):
            mid = x.get("message_id")
            if mid and mid not in existentes:
                contatos.append(x)
                existentes.add(mid)

    novas = []
    for contato in contatos:
        if PAUSE_FLAG.exists():
            print("Pausa detectada; processamento interrompido.")
            break
        enviado = gmail.users().messages().get(
            userId="me", id=contato["message_id"], format="metadata",
            metadataHeaders=["To", "From", "Subject"],
        ).execute()
        tid = contato.get("thread_id") or enviado.get("threadId")
        thread = gmail.users().threads().get(userId="me", id=tid, format="full").execute()
        replies = [m for m in thread.get("messages", []) if m.get("id") != contato["message_id"] and conta not in cabecalho(m, "From").lower()]
        if not replies:
            continue
        reply = replies[-1]
        rid = reply.get("id")
        if not rid or rid in processados:
            continue
        texto = limpar_citacoes("\n".join(corpo_texto(reply.get("payload", {}))))
        inicial_para = parseaddr(cabecalho(enviado, "To"))[1].lower()
        resposta_de = parseaddr(cabecalho(reply, "From"))[1].lower()
        mesmo_dominio = bool(inicial_para and resposta_de and inicial_para.rsplit("@", 1)[-1] == resposta_de.rsplit("@", 1)[-1])
        case_ids = contato.get("cases", [])
        analises = []
        vagas_candidatura = []
        for case in case_ids:
            if case in ja_enviados:
                continue
            vaga = por_case.get(case)
            if not vaga:
                analises.append((case, "REVISAR", ["Processo nao consta no feed atual."]))
                continue
            v8_result = v8.analisar(vaga, perfil).get("compatibilidade_perfil", {})
            salario = v7.analisar_salario_h2a(vaga)
            status, motivos = classificar_resposta(texto, vaga, salario, v8_result)
            analises.append((case, status, motivos))
            if status == "CANDIDATURA_COMPATIVEL":
                vagas_candidatura.append(vaga)

        pode_enviar = len(vagas_candidatura) == len([c for c in case_ids if c not in ja_enviados]) and bool(vagas_candidatura)
        novas.append({
            "contato": contato,
            "reply": reply,
            "reply_id": rid,
            "texto": texto,
            "analises": analises,
            "vagas_candidatura": vagas_candidatura,
            "pode_enviar": pode_enviar,
            "mesmo_dominio": mesmo_dominio,
        })

    print("NEXUS - AVALIACAO DE RESPOSTAS")
    print("Modo:", "ENVIO" if args.enviar else "PREVIA - nenhum documento enviado")
    if not novas:
        print("Nenhuma resposta nova para avaliar.")
        return 0
    for item in novas:
        print(f"\n{item['contato'].get('empresa', 'Empregador')} | De: {cabecalho(item['reply'], 'From')}")
        for case, status, motivos in item["analises"]:
            print(f"{case}: {status}")
            for motivo in motivos:
                print(" -", motivo)
        if item["pode_enviar"] and item["mesmo_dominio"] and args.enviar:
            sent_id = enviar_documentos(gmail, conta, item["contato"], item["reply"], item["vagas_candidatura"])
            ja_enviados.update(v.get("caseNumber") for v in item["vagas_candidatura"])
            state["applications_sent"] = sorted(x for x in ja_enviados if x)
            # Persist immediately after Gmail accepts the message, before any
            # optional notification, so a later error cannot cause a duplicate.
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            notificar_candidato(gmail, conta, item["contato"], item["vagas_candidatura"], sent_id)
            print("Curriculo e carta enviados. Gmail message ID:", sent_id)
        elif item["pode_enviar"]:
            if not item["mesmo_dominio"]:
                print("Resposta veio de dominio diferente do contato inicial; envio bloqueado para revisao humana.")
            else:
                print("Pronta para candidatura automatica; use --enviar para anexar os documentos.")
        else:
            print("Documentos nao enviados; ha criterios sem confirmacao explicita.")
        processados.add(item["reply_id"])

    # A preview must be repeatable and must not consume a reply that a later
    # scheduled --enviar run still needs to evaluate.
    if novas and args.enviar:
        state["processed_replies"] = sorted(processados)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"ERRO: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)
