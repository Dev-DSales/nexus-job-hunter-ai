"""Executa uma rodada Nexus por chamada, para uso em tarefas com WakeToRun."""
from __future__ import annotations

import argparse
import json
import msvcrt
import os
import subprocess
import sys
from datetime import date, datetime, time as horario
from pathlib import Path


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
STATE = BACKEND / "nexus_execucao_diaria.json"
PAUSE_FLAG = ROOT / "AGENT_DISABLED.flag"
LOG_DIR = ROOT / "logs"
LOCK_FILE = BACKEND / "nexus_agent.lock"
HORARIO_TARDE = horario(15, 0)

STEPS = [
    ("atualizar_feed", "atualizar_feed_h2a_diario.py", []),
    ("atualizar_feed_h2b", "atualizar_feed_h2b_diario.py", []),
    ("analisar_vagas_h2b", "analisar_vagas_h2b.py", []),
    ("contatar_vagas_h2b", "agente_contatos_h2b.py", ["--enviar"]),
    ("monitorar_gmail", "monitorar_respostas_nexus.py", []),
    ("processar_respostas", "processar_respostas_candidatura_nexus.py", ["--enviar"]),
    ("contatar_vagas", "agente_contatos_novos_nexus.py", ["--enviar"]),
]


def salvar(dados: dict) -> None:
    temporario = STATE.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    temporario.replace(STATE)


def executar_rodada(hoje: str, periodo: str) -> int:
    if PAUSE_FLAG.exists():
        print("NEXUS PAUSADO: nenhuma etapa iniciada.")
        return 0

    BACKEND.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"Nexus_{hoje}.log"
    dados = carregar_estado()
    if dados.get("data") != hoje:
        dados = {"data": hoje, "rodadas": {}}
    elif "rodadas" not in dados:
        # Migrate the earlier once-daily state as the first round of the day.
        antigas = dados
        dados = {"data": hoje, "rodadas": {}}
        if antigas.get("status") == "concluido":
            dados["rodadas"]["inicio"] = {
                "status": "concluido",
                "etapas_concluidas": antigas.get("etapas_concluidas", [x[0] for x in STEPS]),
            }

    rodadas = dados.setdefault("rodadas", {})
    estado_rodada = rodadas.setdefault(periodo, {"status": "novo", "etapas_concluidas": []})
    if estado_rodada.get("status") == "concluido":
        return 0
    concluidas = set(estado_rodada.get("etapas_concluidas", []))
    estado_rodada["status"] = "em_andamento"
    estado_rodada["etapas_concluidas"] = sorted(concluidas)
    salvar(dados)

    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"\n=== Rodada {periodo} iniciada: {datetime.now().astimezone().isoformat()} ===\n")
        for nome, script, argumentos in STEPS:
            if nome in concluidas:
                continue
            if PAUSE_FLAG.exists():
                estado_rodada["status"] = "pausado"
                salvar(dados)
                log.write(f"Pausa solicitada antes da etapa {nome}.\n")
                print("NEXUS PAUSADO; etapas pendentes continuam ao retomar.")
                return 0

            caminho = BACKEND / script
            if not caminho.is_file():
                estado_rodada["status"] = "erro"
                estado_rodada["etapa_com_erro"] = nome
                salvar(dados)
                log.write(f"ERRO: arquivo nao encontrado: {caminho}\n")
                return 1

            log.write(f"\n--- Etapa: {nome} ---\n")
            log.flush()
            args_exec = list(argumentos)
            if "--enviar" in args_exec and os.environ.get("NEXUS_ENABLE_AUTOMATIC_EMAIL", "").strip().lower() not in {"true", "1", "yes"}:
                args_exec = [arg for arg in args_exec if arg != "--enviar"]
                log.write("Envio automatico desativado; etapa executada em modo de previa.\n")
            resultado = subprocess.run(
                [sys.executable, str(caminho), *args_exec],
                cwd=str(BACKEND), stdout=log, stderr=subprocess.STDOUT, check=False,
                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
            )
            if PAUSE_FLAG.exists():
                estado_rodada["status"] = "pausado"
                salvar(dados)
                log.write(f"Pausa solicitada durante a etapa {nome}; ela sera retomada.\n")
                print("NEXUS PAUSADO; a etapa interrompida continua ao retomar.")
                return 0
            if resultado.returncode != 0:
                estado_rodada["status"] = "erro"
                estado_rodada["etapa_com_erro"] = nome
                estado_rodada["codigo_saida"] = resultado.returncode
                salvar(dados)
                log.write(f"Etapa interrompida com codigo {resultado.returncode}.\n")
                print(f"NEXUS: erro na etapa {nome}; consulte {log_path}")
                return resultado.returncode

            concluidas.add(nome)
            estado_rodada["etapas_concluidas"] = sorted(concluidas)
            estado_rodada.pop("etapa_com_erro", None)
            estado_rodada.pop("codigo_saida", None)
            salvar(dados)

        estado_rodada["status"] = "concluido"
        estado_rodada["concluido_em"] = datetime.now().astimezone().isoformat()
        salvar(dados)
        log.write(f"\n=== Rodada {periodo} concluida: {estado_rodada['concluido_em']} ===\n")

    print(f"NEXUS: rodada {periodo} concluida.")
    print("Registro:", log_path)
    return 0


def carregar_estado() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Executa rodadas do Nexus.")
    parser.add_argument("--periodo", choices=("inicio", "tarde", "automatico"), default="automatico")
    args = parser.parse_args()
    BACKEND.mkdir(parents=True, exist_ok=True)
    lock = LOCK_FILE.open("a+b")
    if LOCK_FILE.stat().st_size == 0:
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        print("Outra rodada Nexus ainda esta em andamento; esta execucao foi interrompida.")
        return 75

    try:
        if PAUSE_FLAG.exists():
            print("NEXUS PAUSADO: nenhuma rodada iniciada.")
            return 0
        hoje = date.today().isoformat()
        dados = carregar_estado()
        if dados.get("data") != hoje:
            dados = {"data": hoje, "rodadas": {}}
        elif "rodadas" not in dados:
            antigas = dados
            dados = {"data": hoje, "rodadas": {}}
            if antigas.get("status") == "concluido":
                dados["rodadas"]["inicio"] = {
                    "status": "concluido",
                    "etapas_concluidas": antigas.get("etapas_concluidas", [x[0] for x in STEPS]),
                    "concluido_em": antigas.get("concluido_em"),
                }
            salvar(dados)

        rodadas = dados.get("rodadas", {})
        if args.periodo == "automatico":
            periodos = []
            if rodadas.get("inicio", {}).get("status") != "concluido":
                periodos.append("inicio")
            if datetime.now().astimezone().time() >= HORARIO_TARDE and rodadas.get("tarde", {}).get("status") != "concluido":
                periodos.append("tarde")
            if not periodos:
                print("Nenhuma rodada pendente neste horario.")
                return 0
        else:
            periodos = [args.periodo]

        for periodo in periodos:
            if PAUSE_FLAG.exists():
                print("NEXUS PAUSADO: rodadas restantes canceladas.")
                return 0
            resultado = executar_rodada(hoje, periodo)
            if resultado != 0:
                return resultado
        return 0
    finally:
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        lock.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"ERRO NEXUS: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)
