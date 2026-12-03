"""Baixa o feed oficial de aplicações H-2B com Notice of Acceptance (janela de 20 dias)."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.request
import zipfile
from datetime import date, datetime
from io import BytesIO
from pathlib import Path


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
DATA_DIR = ROOT / "backend" / "data"
PAUSE_FLAG = ROOT / "AGENT_DISABLED.flag"
FEED_ATUAL = DATA_DIR / "h2b_9142b_latest.zip"
STATUS_ATUAL = DATA_DIR / "h2b_feed_diario_status.json"
API = "https://api.seasonaljobs.dol.gov/datahub-search/sjCaseData/zip/h2b/{}"


def baixar_e_validar(dia: date) -> tuple[bytes, int, str]:
    url = API.format(dia.isoformat())
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "NexusJobHunter/1.0 (daily H-2B feed refresh)"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        conteudo = response.read()

    memoria = BytesIO(conteudo)
    if not zipfile.is_zipfile(memoria):
        raise ValueError("A resposta do Departamento do Trabalho nao e um ZIP valido.")

    with zipfile.ZipFile(BytesIO(conteudo)) as arquivo_zip:
        jsons = [nome for nome in arquivo_zip.namelist() if nome.lower().endswith(".json")]
        if not jsons:
            raise ValueError("O ZIP H-2B nao contem arquivo JSON.")
        dados = json.loads(arquivo_zip.read(jsons[0]).decode("utf-8-sig"))
        if not isinstance(dados, list):
            raise ValueError("Formato inesperado: o feed H-2B deveria conter uma lista.")
        if not dados:
            raise ValueError("O feed H-2B veio vazio; o arquivo atual foi preservado.")
        if not all(isinstance(item, dict) and item.get("caseNumber") for item in dados):
            raise ValueError("Ha registros sem numero de processo; arquivo atual preservado.")

    return conteudo, len(dados), hashlib.sha256(conteudo).hexdigest()


def substituir_atomico(destino: Path, conteudo: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix="nexus_h2b_", suffix=".tmp",
            dir=destino.parent, delete=False,
        ) as arquivo:
            temporario = Path(arquivo.name)
            arquivo.write(conteudo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        temporario.replace(destino)
    finally:
        if temporario is not None and temporario.exists():
            temporario.unlink()


def main() -> int:
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: atualizacao do feed H-2B ignorada.")
        return 0

    hoje = date.today()
    conteudo, quantidade, sha256 = baixar_e_validar(hoje)
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO durante o download; feed H-2B atual preservado.")
        return 0

    substituir_atomico(FEED_ATUAL, conteudo)
    metadados = {
        "data_feed": hoje.isoformat(),
        "atualizado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "aplicacoes_h2b_com_noa_na_janela_oficial": quantidade,
        "tamanho_bytes": len(conteudo),
        "sha256": sha256,
        "url_fonte": API.format(hoje.isoformat()),
        "certificacao_final_confirmada": False,
        "peticao_i129_confirmada": False,
        "banco_alterado": False,
    }
    substituir_atomico(
        STATUS_ATUAL,
        json.dumps(metadados, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    print("NEXUS - ATUALIZACAO DO FEED OFICIAL H-2B (9142B)")
    print("Data do feed:", metadados["data_feed"])
    print("Aplicacoes recebidas e validadas:", quantidade)
    print("Feed atualizado:", FEED_ATUAL)
    print("O feed indica Notice of Acceptance; nao confirma certificacao final, I-129 ou visto.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print("ERRO - feed H-2B atual preservado:", type(erro).__name__, str(erro))
        raise SystemExit(1)