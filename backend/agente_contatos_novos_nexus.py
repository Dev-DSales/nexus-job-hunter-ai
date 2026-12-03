"""Localiza vagas H-2A elegiveis e envia consulta com curriculo em ingles.

Sem limite artificial de vagas. O modo padrao e apenas uma previa. Use --enviar
para mandar uma consulta por empregador com o curriculo anexado, deduplicando processos ja contatados.
Banco principal e analisador salarial V7 sao apenas lidos.
"""
from __future__ import annotations

import os
import argparse
import base64
import importlib.util
import json
import re
import sys
import tempfile
import time
from collections import defaultdict
from email.message import EmailMessage
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
FEED = BACKEND / "data" / "jo_latest.zip"
PROFILE = BACKEND / "perfil_compatibilidade_nexus.json"
V8_PATH = BACKEND / "analisar_compatibilidade_v8.py"
V7_PATH = BACKEND / "analisar_salarios_v7.py"
TOKEN = BACKEND / "token.json"
STATE = BACKEND / "nexus_contatos_auto.json"
PAUSE_FLAG = ROOT / "AGENT_DISABLED.flag"
EXPECTED_ACCOUNT = os.environ.get("NEXUS_GMAIL_ACCOUNT", "").strip().lower()
RESUME = Path(os.environ.get("NEXUS_RESUME_PATH", ROOT / "documentos" / "resume_english.pdf"))

# Consultas enviadas manualmente nesta etapa. Mantem os processos deduplicados
# antes da primeira execucao do modo --enviar.
BASELINE = []

CDL_TERMS = (
    "class a cdl", "class b cdl", "cdl required", "commercial driver's license",
    "commercial driver license", "commercial driving license", "must obtain cdl",
    "must obtain a cdl", "class a license", "class b license",
)


def importar(nome: str, caminho: Path):
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo necessario nao encontrado: {caminho}")
    spec = importlib.util.spec_from_file_location(nome, caminho)
    if spec is None or spec.loader is None:
        raise ImportError(f"Nao foi possivel carregar {caminho}")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def texto(valor) -> str:
    if valor is None:
        return ""
    valor = str(valor).strip()
    return "" if valor.lower() in {"", "none", "null", "n/a", "na"} else valor


def numero(valor):
    try:
        return float(valor) if valor not in (None, "", "N/A") else None
    except (TypeError, ValueError):
        return None


def sinal(valor) -> bool:
    return str(valor).strip().lower() in {"1", "true", "yes", "sim"}


def salvar_estado(estado: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="nexus_contatos_",
            suffix=".tmp", dir=STATE.parent, delete=False,
        ) as arquivo:
            temporario = Path(arquivo.name)
            json.dump(estado, arquivo, ensure_ascii=False, indent=2)
            arquivo.flush()
        temporario.replace(STATE)
    finally:
        if temporario is not None and temporario.exists():
            temporario.unlink()


def carregar_estado() -> dict:
    estado = json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.is_file() else {}
    contatos = estado.get("contatos", [])
    ids = {item.get("message_id") for item in contatos}
    contatos.extend(item for item in BASELINE if item["message_id"] not in ids)
    estado["schema"] = 1
    estado["contatos"] = contatos
    return estado


def elegiveis(vagas: list[dict], perfil: dict, v7, v8) -> tuple[list[dict], dict]:
    metricas = {
        "feed": len(vagas),
        "prioridade_v7": 0,
        "ordem_h2a": 0,
        "treinamento_declarado": 0,
        "experiencia_ate_um_mes": 0,
        "salario_no_piso": 0,
        "com_email": 0,
        "peso_acima_limite": 0,
    }
    resultado = []
    condicoes = perfil.get("condicoes_de_trabalho", {})
    limite_kg = numero(condicoes.get("limite_levantamento_kg")) or 23.0

    for vaga in vagas:
        analise_v7 = v7.analisar_salario_h2a(vaga)
        if analise_v7.get("status") != "PRIORIDADE":
            continue
        metricas["prioridade_v7"] += 1

        ordem = texto(vaga.get("clearanceOrderType")).lower()
        if "h-2a" not in ordem and "790a" not in ordem:
            continue
        metricas["ordem_h2a"] += 1

        analise = v8.analisar(vaga, perfil)
        perfil_vaga = analise.get("compatibilidade_perfil", {})
        if "A oferta informa treinamento." not in perfil_vaga.get("pontos_compativeis", []):
            continue
        metricas["treinamento_declarado"] += 1

        meses = numero(vaga.get("jobMinexpmonths")) or 0
        if meses > 1:
            continue
        metricas["experiencia_ate_um_mes"] += 1

        filtro_salario = perfil_vaga.get("filtro_salarial", {})
        if filtro_salario.get("status") != "ATINGE O PISO NO FEED - VALIDAR NO V7":
            continue
        metricas["salario_no_piso"] += 1

        endereco = texto(vaga.get("recApplyEmail")) or texto(vaga.get("emppocEmail"))
        if not endereco or "@" not in endereco:
            continue
        metricas["com_email"] += 1

        peso = numero(vaga.get("jobLiftingWeight"))
        if sinal(vaga.get("jobIsLifting")) and peso is not None and peso * 0.453592 > limite_kg:
            metricas["peso_acima_limite"] += 1
            continue

        titulo = texto(vaga.get("jobTitle"))
        case = texto(vaga.get("caseNumber"))
        if not case:
            continue
        texto_vaga = " ".join(texto(vaga.get(campo)) for campo in (
            "jobTitle", "jobDuties", "jobAddReqinfo"
        )).lower()
        motorista = sinal(vaga.get("jobIsDriver")) or any(term in texto_vaga for term in CDL_TERMS)
        resultado.append({
            "case": case,
            "titulo": titulo,
            "empresa": texto(vaga.get("empBusinessName")),
            "email": endereco,
            "salario_v7": analise_v7.get("salario_h2a"),
            "experiencia_meses": int(meses),
            "treinamento_meses_feed": vaga.get("jobMintrainingmonths"),
            "horas_semanais": numero(vaga.get("jobHoursTotal")),
            "horas_mensais": perfil_vaga.get("jornada", {}).get("horas_mensais_estimadas"),
            "levanta_peso": sinal(vaga.get("jobIsLifting")),
            "peso_lb": peso,
            "peso_desconhecido": sinal(vaga.get("jobIsLifting")) and peso is None,
            "flexao": sinal(vaga.get("jobIsBending")),
            "repetitivo": sinal(vaga.get("jobIsRepetitive")),
            "exposicao_temperatura": sinal(vaga.get("jobIsTemperature")),
            "motorista_ou_cdl": motorista,
            "habilitacao_pendente": motorista,
        })
    return resultado, metricas


def agrupar_por_empregador(vagas: list[dict], cases_ja_contatados: set[str]) -> list[dict]:
    grupos = defaultdict(list)
    for vaga in vagas:
        if vaga["case"] not in cases_ja_contatados:
            grupos[vaga["email"].lower()].append(vaga)
    return [
        {"email": email, "empresa": itens[0]["empresa"], "vagas": itens}
        for email, itens in sorted(grupos.items())
    ]


def montar_email(grupo: dict) -> EmailMessage:
    itens = grupo["vagas"]
    linhas = []
    for vaga in itens:
        jornada = (
            f"aprox. {vaga['horas_mensais']:g} horas por mes"
            if vaga["horas_mensais"] is not None else "jornada mensal nao informada"
        )
        salario = (
            f"US$ {vaga['salario_v7']:.2f}/hour (V7)"
            if vaga["salario_v7"] is not None else "salario horaria a confirmar"
        )
        exp = f"{vaga['experiencia_meses']} month(s) of experience listed"
        linhas.append(
            f"- {vaga['titulo']} (case {vaga['case']}): {salario}; "
            f"{jornada}; {exp}; training is listed."
        )
    motoristas = [v for v in itens if v["habilitacao_pendente"]]
    fisicos = [v for v in itens if v["peso_desconhecido"] or v["flexao"] or v["repetitivo"] or v["exposicao_temperatura"]]

    corpo = [
        "Hello,",
        "",
        "I am interested in these seasonal H-2A openings:",
        *linhas,
        "",
        "I have about 14 years of experience across technical field work, including project-based electrical installation, maintenance and repair, fiber-optic infrastructure, operations, logistics, and team support. I do not have direct farm-work experience. Would this related background be considered for roles listing up to one month of experience? The postings mention training; could you confirm whether it is paid and how long it lasts?",
        "",
        "I am applying from Brazil and require employer H-2A sponsorship. Can you consider an international applicant for these openings? Please confirm the current hourly wage and expected weekly schedule.",
    ]
    if motoristas:
        corpo.extend([
            "",
            "For any driving position, please specify the license class required at the start, whether a Brazilian Category B license may be used temporarily, and whether obtaining the U.S. license within at least 30 days (preferably 60 days) is acceptable. Is supervised training available?",
        ])
    if fisicos:
        corpo.extend([
            "",
            "Please also confirm any physical requirement whose limit or support equipment is not specified in the job order.",
        ])
    corpo.extend([
        "",
        "I have attached my English resume for your consideration. I can provide my signed recommendation letter if you would like to proceed with my application.",
        "",
        "Thank you,",
        os.environ.get("NEXUS_CANDIDATE_NAME", "Job Applicant"),
    ])
    mensagem = EmailMessage()
    mensagem["To"] = grupo["email"]
    mensagem["Subject"] = (
        f"Interest in {len(itens)} seasonal H-2A opening(s) at {grupo['empresa']}"
    )
    mensagem.set_content("\n".join(corpo))
    mensagem.add_attachment(
        RESUME.read_bytes(), maintype="application", subtype="pdf",
        filename="English_Resume.pdf",
    )
    return mensagem


def main() -> int:
    parser = argparse.ArgumentParser(description="Prospeccao Nexus sem teto diario; padrao apenas previa.")
    parser.add_argument("--enviar", action="store_true", help="Envia consultas com o curriculo em ingles para novos elegiveis")
    parser.add_argument("--feed", type=Path, default=FEED)
    parser.add_argument("--perfil", type=Path, default=PROFILE)
    args = parser.parse_args()

    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: nenhum contato novo foi processado ou enviado.")
        return 0

    if not args.perfil.is_file():
        raise FileNotFoundError(f"Perfil nao encontrado: {args.perfil}")
    perfil = json.loads(args.perfil.read_text(encoding="utf-8-sig"))
    v8 = importar("nexus_v8_diario", V8_PATH)
    v7 = importar("nexus_v7_diario", V7_PATH)
    vagas = v8.carregar_feed(args.feed)
    selecionadas, metricas = elegiveis(vagas, perfil, v7, v8)
    estado = carregar_estado()
    ja_contatados = {
        case for contato in estado["contatos"] for case in contato.get("cases", [])
    }
    grupos = agrupar_por_empregador(selecionadas, ja_contatados)
    total_novos = sum(len(grupo["vagas"]) for grupo in grupos)

    print("NEXUS - PROSPECCAO DIARIA DE VAGAS")
    print("=" * 46)
    print("Feed:", args.feed)
    print("Vagas no feed:", metricas["feed"])
    print("V7 PRIORIDADE:", metricas["prioridade_v7"])
    print("Ordem H-2A entre as PRIORIDADE:", metricas["ordem_h2a"])
    print("Treinamento declarado:", metricas["treinamento_declarado"])
    print("Experiencia requerida de ate um mes:", metricas["experiencia_ate_um_mes"])
    print("No piso salarial e com contato publico:", metricas["com_email"])
    print("Novas vagas apos deduplicacao:", total_novos)
    print("Empregadores novos:", len(grupos))
    print("Limite diario do Nexus: nenhum; tentativas sequenciais e deduplicadas.")
    print("Modo:", "ENVIO" if args.enviar else "PREVIA - nenhum e-mail enviado")

    for grupo in grupos:
        print(f"\n{grupo['empresa']} | {grupo['email']}")
        for vaga in grupo["vagas"]:
            print(
                f"  {vaga['case']} | {vaga['titulo']} | V7 US$ {vaga['salario_v7']:.2f}/h | "
                f"{vaga['horas_mensais']} h/mes"
            )

    if not args.enviar:
        print("\nNo envio, o curriculo em ingles sera anexado; a carta assinada fica para a etapa de candidatura.")
        return 0

    if grupos and not RESUME.is_file():
        raise FileNotFoundError(f"Curriculo em ingles nao encontrado; nenhum contato sera enviado: {RESUME}")

    credenciais = Credentials.from_authorized_user_file(str(TOKEN))
    if credenciais.expired and credenciais.refresh_token:
        credenciais.refresh(Request())
    gmail = build("gmail", "v1", credentials=credenciais, cache_discovery=False)
    conta = gmail.users().getProfile(userId="me").execute().get("emailAddress", "").lower()
    if conta != EXPECTED_ACCOUNT:
        raise RuntimeError("Conta Gmail inesperada; nenhum contato foi enviado.")
    estado.setdefault("contatos", [])
    if not STATE.is_file():
        salvar_estado(estado)

    enviados = 0
    for indice, grupo in enumerate(grupos):
        if PAUSE_FLAG.exists():
            print("Pausa detectada; envios restantes ficam para a proxima execucao.")
            break
        email = montar_email(grupo)
        email["From"] = conta
        raw = base64.urlsafe_b64encode(email.as_bytes()).decode("ascii")
        try:
            resposta = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
        except HttpError as erro:
            print(
                f"Gmail interrompeu os envios em {grupo['empresa']}: {erro}. "
                "Os demais processos ficam pendentes para a proxima execucao."
            )
            break
        registro = {
            "message_id": resposta.get("id"),
            "thread_id": resposta.get("threadId"),
            "empresa": grupo["empresa"],
            "email": grupo["email"],
            "cases": [vaga["case"] for vaga in grupo["vagas"]],
            "titulos": [vaga["titulo"] for vaga in grupo["vagas"]],
            "resume_attached": True,
        }
        estado["contatos"].append(registro)
        salvar_estado(estado)
        enviados += 1
        print(f"Consulta enviada a {grupo['empresa']} ({grupo['email']}).")
        if indice < len(grupos) - 1:
            time.sleep(1)
    print(f"Consultas enviadas: {enviados}. Curriculo em ingles anexado; carta reservada para a candidatura confirmada.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"ERRO: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)
