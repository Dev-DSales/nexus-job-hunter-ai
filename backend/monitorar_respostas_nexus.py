"""Consulta conversas recentes do Nexus e avisa o candidato sobre respostas novas."""
from __future__ import annotations

import os
import base64
import html
import json
import re
from email.message import EmailMessage
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


BACKEND = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1])) / "backend"
PAUSE_FLAG = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1])) / "AGENT_DISABLED.flag"
TOKEN = BACKEND / "token.json"
ESTADO = BACKEND / "respostas_nexus_notificadas.json"
CONTATOS_AUTO = BACKEND / "nexus_contatos_auto.json"
CONTA_ESPERADA = os.environ.get("NEXUS_GMAIL_ACCOUNT", "").strip().lower()
CONTATOS = []


def cabecalho(mensagem: dict, nome: str) -> str:
    for item in mensagem.get("payload", {}).get("headers", []):
        if item.get("name", "").lower() == nome.lower():
            return item.get("value", "")
    return ""


def partes_texto(payload: dict) -> list[str]:
    encontrados: list[str] = []
    mime = payload.get("mimeType", "")
    corpo = payload.get("body", {}).get("data")
    if corpo and mime in {"text/plain", "text/html"}:
        try:
            decodificado = base64.urlsafe_b64decode(corpo + "==").decode("utf-8", errors="replace")
            if mime == "text/html":
                decodificado = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", decodificado)
                decodificado = re.sub(r"(?s)<[^>]+>", " ", decodificado)
                decodificado = html.unescape(decodificado)
            encontrados.append(decodificado.strip())
        except (ValueError, UnicodeError):
            pass
    for parte in payload.get("parts", []):
        encontrados.extend(partes_texto(parte))
    return [item for item in encontrados if item]


def principal() -> int:
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: verificacao de Gmail ignorada.")
        return 0
    if not TOKEN.is_file():
        raise FileNotFoundError(f"Token Gmail nao encontrado: {TOKEN}")
    credenciais = Credentials.from_authorized_user_file(str(TOKEN))
    if credenciais.expired and credenciais.refresh_token:
        credenciais.refresh(Request())
    gmail = build("gmail", "v1", credentials=credenciais, cache_discovery=False)
    perfil = gmail.users().getProfile(userId="me").execute()
    conta = perfil.get("emailAddress", "").lower()
    if conta != CONTA_ESPERADA:
        raise RuntimeError("A conta Gmail autorizada nao e a conta esperada; consulta interrompida.")

    print("NEXUS - RESPOSTAS AOS CONTATOS RECENTES")
    print("=" * 48)
    print("Conta verificada:", conta)
    estado = json.loads(ESTADO.read_text(encoding="utf-8-sig")) if ESTADO.is_file() else {"ids_notificados": []}
    ids_notificados = set(estado.get("ids_notificados", []))
    contatos = list(CONTATOS)
    if CONTATOS_AUTO.is_file():
        auto = json.loads(CONTATOS_AUTO.read_text(encoding="utf-8-sig"))
        conhecidos = {item["id_enviado"] for item in contatos}
        for item in auto.get("contatos", []):
            message_id = item.get("message_id")
            if message_id and message_id not in conhecidos:
                contatos.append({
                    "id_enviado": message_id,
                    "empresa": item.get("empresa", "Empregador H-2A"),
                    "casos": item.get("cases", []),
                })
                conhecidos.add(message_id)
    novas_respostas = []
    for contato in contatos:
        enviado = gmail.users().messages().get(
            userId="me", id=contato["id_enviado"], format="metadata",
            metadataHeaders=["From", "To", "Subject"],
        ).execute()
        thread_id = enviado.get("threadId")
        thread = gmail.users().threads().get(userId="me", id=thread_id, format="full").execute()
        mensagens = thread.get("messages", [])
        respostas = [
            m for m in mensagens
            if m.get("id") != contato["id_enviado"]
            and CONTA_ESPERADA not in cabecalho(m, "From").lower()
        ]
        print(f"\n{contato['empresa']} | Processos: {', '.join(contato['casos'])}")
        if not respostas:
            print("Ainda sem resposta nesta conversa.")
            continue
        for resposta in respostas:
            if resposta.get("id") in ids_notificados:
                continue
            print("De:", cabecalho(resposta, "From"))
            print("Data:", cabecalho(resposta, "Date"))
            print("Assunto:", cabecalho(resposta, "Subject"))
            textos = partes_texto(resposta.get("payload", {}))
            print("Mensagem:")
            corpo = "\n".join(textos) if textos else "O corpo nao esta disponivel como texto simples."
            print(corpo)
            novas_respostas.append({
                "id": resposta.get("id"),
                "empresa": contato["empresa"],
                "casos": contato["casos"],
                "de": cabecalho(resposta, "From"),
                "data": cabecalho(resposta, "Date"),
                "assunto": cabecalho(resposta, "Subject"),
                "corpo": corpo,
            })

    if not novas_respostas:
        print("\nNenhuma resposta nova nas conversas acompanhadas.")
    else:
        if PAUSE_FLAG.exists():
            print("\nNEXUS PAUSADO: aviso nao enviado durante a pausa.")
            return 0
        mensagem = EmailMessage()
        mensagem["To"] = conta
        mensagem["From"] = conta
        mensagem["Subject"] = f"Nexus: {len(novas_respostas)} nova(s) resposta(s) de empregador"
        blocos = []
        for resposta in novas_respostas:
            blocos.append(
                f"Empresa: {resposta['empresa']}\n"
                f"Processos: {', '.join(resposta['casos'])}\n"
                f"De: {resposta['de']}\nData: {resposta['data']}\n"
                f"Assunto: {resposta['assunto']}\n\n{resposta['corpo']}"
            )
        mensagem.set_content("\n\n".join(blocos))
        raw = base64.urlsafe_b64encode(mensagem.as_bytes()).decode("ascii")
        gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
        ids_notificados.update(item["id"] for item in novas_respostas if item["id"])
        ESTADO.write_text(
            json.dumps({"ids_notificados": sorted(ids_notificados)}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nAviso enviado para {conta}; essas respostas nao serao notificadas novamente.")
    print("\nConsulta restrita as conversas cadastradas. Nenhum e-mail foi enviado a empregadores.")
    return 0


if __name__ == "__main__":
    principal()
