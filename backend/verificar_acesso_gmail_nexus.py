"""Confirma a conta Gmail autorizada sem ler mensagens nem enviar e-mails."""
import json
from pathlib import Path
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "token.json"
PROFILE_FILE = BASE_DIR / "perfil_compatibilidade_nexus.json"
READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


def main() -> int:
    if not TOKEN_FILE.is_file():
        print(f"Token nao encontrado: {TOKEN_FILE}")
        print("Rode primeiro autorizar_gmail_nexus.py.")
        return 1

    try:
        profile = json.loads(PROFILE_FILE.read_text(encoding="utf-8-sig"))
        expected_email = profile.get("email_envio", "").strip().lower()
        credentials = Credentials.from_authorized_user_file(
            str(TOKEN_FILE), scopes=[READ_SCOPE]
        )
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")

        gmail = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        result = gmail.users().getProfile(userId="me").execute()
        actual_email = result.get("emailAddress", "").strip().lower()

        if expected_email and actual_email != expected_email:
            print("Acesso ao Gmail funciona, mas a conta autorizada nao e a do perfil.")
            print(f"Conta autorizada: {actual_email}")
            print("Confira a conta antes de prosseguir com o Nexus.")
            return 2

        print("Acesso ao Gmail confirmado.")
        print(f"Conta autorizada: {actual_email}")
        print(f"Mensagens na caixa: {result.get('messagesTotal', 'nao informado')}")
        print("Esta verificacao nao le conteudo de mensagens nem envia e-mails.")
        return 0
    except HttpError as exc:
        print(f"O Google recusou a consulta de perfil: {exc}")
        print("Confira se a conta e usuaria de teste e se a API Gmail esta ativada.")
        return 3
    except Exception as exc:
        print(f"Nao foi possivel confirmar o acesso: {exc}")
        return 4


if __name__ == "__main__":
    sys.exit(main())

