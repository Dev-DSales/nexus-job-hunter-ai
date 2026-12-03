"""Fila somente leitura para preparar contatos de esclarecimento do Nexus.

Cruza o feed oficial com o perfil, o analisador V8 e a funcao salarial V7.
Nao acessa banco de dados, Gmail, credenciais, anexos nem envia mensagens.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
V8_PATH = BACKEND / "analisar_compatibilidade_v8.py"
V7_PATH = BACKEND / "analisar_salarios_v7.py"
PERFIL_PADRAO = BACKEND / "perfil_compatibilidade_nexus.json"


def importar_modulo(nome: str, caminho: Path):
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo necessario nao encontrado: {caminho}")
    spec = importlib.util.spec_from_file_location(nome, caminho)
    if spec is None or spec.loader is None:
        raise ImportError(f"Nao foi possivel carregar: {caminho}")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def texto(valor) -> str:
    if valor is None:
        return ""
    valor = str(valor).strip()
    return "" if valor.lower() in {"", "none", "null", "n/a", "na"} else valor


def contato(vaga: dict) -> str:
    return texto(vaga.get("recApplyEmail")) or texto(vaga.get("emppocEmail"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gera lista de empregadores a contatar; nao envia e-mails."
    )
    parser.add_argument("--feed", type=Path, default=BACKEND / "data" / "jo_latest.zip")
    parser.add_argument("--perfil", type=Path, default=PERFIL_PADRAO)
    parser.add_argument("--case", help="Limita a um numero de processo")
    parser.add_argument("--resumo", action="store_true", help="Mostra contagens e uma amostra priorizada")
    parser.add_argument("--top", type=int, default=20, help="Quantidade de vagas na amostra (padrao: 20)")
    args = parser.parse_args()

    if not args.perfil.is_file():
        raise FileNotFoundError(f"Perfil nao encontrado: {args.perfil}")
    perfil = json.loads(args.perfil.read_text(encoding="utf-8-sig"))
    v8 = importar_modulo("nexus_compatibilidade_v8", V8_PATH)
    v7 = importar_modulo("nexus_salarios_v7", V7_PATH)
    vagas = v8.carregar_feed(args.feed)
    if args.case:
        vagas = [vaga for vaga in vagas if texto(vaga.get("caseNumber")) == args.case]
        if not vagas:
            raise ValueError(f"Processo nao encontrado no feed: {args.case}")

    candidatos = []
    descartadas_v7 = 0
    descartadas_h2a = 0
    sem_contato = 0

    for vaga in vagas:
        salario_v7 = v7.analisar_salario_h2a(vaga)
        if salario_v7.get("status") != "PRIORIDADE":
            descartadas_v7 += 1
            continue

        tipo_ordem = texto(vaga.get("clearanceOrderType")).lower()
        if "h-2a" not in tipo_ordem and "790a" not in tipo_ordem:
            descartadas_h2a += 1
            continue

        resultado = v8.analisar(vaga, perfil)
        dados_perfil = resultado.get("compatibilidade_perfil", {})
        pendencias = list(dados_perfil.get("a_confirmar", []))
        pendencias.extend(dados_perfil.get("confirmar_com_empregador", []))
        salario_feed = dados_perfil.get("filtro_salarial", {})
        treinamento_informado = "A oferta informa treinamento." in dados_perfil.get("pontos_compativeis", [])
        horas_mes = dados_perfil.get("jornada", {}).get("horas_mensais_estimadas")
        preferencias = perfil.get("preferencia_jornada_mensal", {})
        minimo_horas = preferencias.get("minimo_horas", 200)
        maximo_horas = preferencias.get("maximo_horas", 220)
        jornada_preferida = horas_mes is not None and minimo_horas <= horas_mes <= maximo_horas

        # A oferta abaixo do piso ou um dado salarial ambíguo nunca vai para contato.
        if salario_feed.get("status") != "ATINGE O PISO NO FEED - VALIDAR NO V7":
            continue

        email = contato(vaga)
        if not email:
            sem_contato += 1
            continue

        candidatos.append({
            "case": texto(vaga.get("caseNumber")),
            "titulo": texto(vaga.get("jobTitle")),
            "empresa": texto(vaga.get("empBusinessName")),
            "local": ", ".join(x for x in (texto(vaga.get("jobCity")), texto(vaga.get("jobState"))) if x),
            "email_contato_publicado": email,
            "salario_v7_status": salario_v7.get("status"),
            "salario_v7_usd_hora": salario_v7.get("salario_h2a"),
            "salario_feed": salario_feed.get("oferta_feed"),
            "jornada_horas_semanais": dados_perfil.get("jornada", {}).get("horas_semanais_no_feed"),
            "jornada_horas_mensais_estimadas": horas_mes,
            "treinamento_declarado_na_oferta": treinamento_informado,
            "treinamento_meses_feed": resultado.get("treinamento_meses"),
            "jornada_200_a_220_horas": jornada_preferida,
            "compatibilidade": dados_perfil.get("classificacao"),
            "esclarecimentos_para_empregador": pendencias,
            "status": "CONTATAR PARA ESCLARECER; NAO ENVIAR ANEXOS NESTA ETAPA",
        })

    # Ordenacao de revisao: treinamento explicito, jornada preferida e salario maior.
    candidatos.sort(key=lambda item: (
        not item["treinamento_declarado_na_oferta"],
        not item["jornada_200_a_220_horas"],
        -(item["salario_v7_usd_hora"] or 0),
    ))

    print("NEXUS JOB HUNTER - FILA DE CONTATO (SOMENTE LEITURA)")
    print("=" * 62)
    print(f"Feed: {args.feed}")
    print(f"Vagas avaliadas: {len(vagas)}")
    print(f"Elegiveis para contato de esclarecimento: {len(candidatos)}")
    print(f"Excluidas pelo V7 (nao PRIORIDADE): {descartadas_v7}")
    print(f"Excluidas por nao serem ordem H-2A: {descartadas_h2a}")
    print(f"Sem e-mail de contato publicado: {sem_contato}")
    treinamento_count = sum(item["treinamento_declarado_na_oferta"] for item in candidatos)
    jornada_count = sum(item["jornada_200_a_220_horas"] for item in candidatos)
    ambas_count = sum(item["treinamento_declarado_na_oferta"] and item["jornada_200_a_220_horas"] for item in candidatos)
    print(f"Com treinamento declarado na oferta: {treinamento_count}")
    print(f"Com jornada mensal estimada entre {minimo_horas} e {maximo_horas} horas: {jornada_count}")
    print(f"Atendem aos dois criterios de preferencia: {ambas_count}")
    if args.resumo:
        print(f"\nAMOSTRA PRIORIZADA (ate {max(0, args.top)} vagas):")
    else:
        print("\nVAGAS PARA ESCLARECER:")
    itens_exibidos = candidatos[:max(0, args.top)] if args.resumo else candidatos
    for item in itens_exibidos:
        print(json.dumps(item, ensure_ascii=False, indent=2))
    print("\nNenhum e-mail foi lido ou enviado. Nenhum anexo foi aberto.")
    print("Banco principal e analisador salarial V7 permanecem sem alteracoes.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        raise SystemExit(1)

