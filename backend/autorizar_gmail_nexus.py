"""Autoriza o Nexus a usar Gmail para enviar e ler respostas."""
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]


def main() -> int:
    if not CREDENTIALS_FILE.is_file():
        print(f"Arquivo de credenciais nao encontrado: {CREDENTIALS_FILE}")
        return 1

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("Bibliotecas Google ausentes. Instale com:")
        print("python -m pip install google-auth-oauthlib google-api-python-client")
        return 2

    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(CREDENTIALS_FILE), SCOPES
        )
        credentials = flow.run_local_server(
            host="localhost",
            port=0,
            prompt="consent",
            access_type="offline",
        )
        TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
    except Exception as exc:
        print(f"Autorizacao nao concluida: {exc}")
        return 3

    print("Autorizacao Gmail concluida.")
    print(f"Token salvo em: {TOKEN_FILE}")
    print("O token contem acesso a leitura e envio de e-mails. Mantenha-o privado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

