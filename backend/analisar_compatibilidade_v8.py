"""Nexus Job Hunter AI - Analisador de Compatibilidade V8.

Leitura exclusiva do feed oficial. Nao abre nem altera o banco de dados e nao
importa/modifica o analisador salarial V7. A classificacao descreve os requisitos
da vaga; sem um perfil de candidato, nao representa compatibilidade pessoal.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import re
import zipfile
from pathlib import Path
from typing import Any

CASE_PASSO_54 = "JO-A-300-26335-395944"
ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
FEED = ROOT / "backend" / "data" / "jo_2026-12-02.zip"

CDL_REQUIRED = (
    "class a cdl", "class b cdl", "cdl required", "commercial driver's license",
    "commercial driver license", "commercial driving license",
)
CDL_POSSIBLE = ("must obtain cdl", "must obtain a cdl", "class a license", "class b license")
SPECIAL_LICENSES = (
    "pesticide applicator license", "certified pesticide applicator",
    "pesticide certification", "commercial pilot", "helicopter pilot",
)
EQUIPMENT_TERMS = (
    "tractor", "skid steer", "forklift", "loader", "excavator", "harvester",
    "farm machinery", "farm equipment",
)


def _text(value: Any) -> str:
    if value is None:
        return ""
    normalized = str(value).strip()
    return "" if normalized.lower() in {"none", "null", "n/a", "na"} else normalized


def _integer(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "", "None", "N/A") else None
    except (TypeError, ValueError):
        return None


def _flag(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "sim"}


def _numero(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None", "N/A") else None
    except (TypeError, ValueError):
        return None


def comparar_com_perfil(vaga: dict[str, Any], perfil: dict[str, Any]) -> dict[str, Any]:
    """Compara somente dados presentes no feed e no perfil informado."""
    aceitos: list[str] = []
    confirmar: list[str] = []
    confirmar_empregador: list[str] = []
    experiencia = perfil.get("experiencia", {})
    condicoes = perfil.get("condicoes_de_trabalho", {})
    meses_rurais = _integer(experiencia.get("agricola_meses")) or 0
    meses_exigidos = _integer(vaga.get("jobMinexpmonths")) or 0
    meses_treinamento = _integer(vaga.get("jobMintrainingmonths")) or 0

    if meses_exigidos <= meses_rurais:
        aceitos.append("Experiencia exigida atendida.")
    else:
        confirmar.append(
            f"A vaga exige {meses_exigidos} mes(es) de experiencia; o perfil informa {meses_rurais} mes(es) de experiencia rural."
        )
    if meses_treinamento:
        if condicoes.get("aceita_treinamento_para_operar_maquinas"):
            aceitos.append(f"Treinamento de {meses_treinamento} mes(es) aceito pelo candidato.")
        else:
            confirmar.append(f"Confirmar disponibilidade para {meses_treinamento} mes(es) de treinamento.")

    peso_lb = _numero(vaga.get("jobLiftingWeight"))
    limite_kg = _numero(condicoes.get("limite_levantamento_kg"))
    if _flag(vaga.get("jobIsLifting")):
        if peso_lb is None:
            confirmar.append("A vaga exige levantamento de peso, mas nao informa o limite.")
        elif limite_kg is not None and peso_lb * 0.453592 <= limite_kg:
            aceitos.append(f"Levantamento de {peso_lb:g} lb dentro do limite informado de {limite_kg:g} kg.")
        else:
            confirmar.append(f"Levantamento de {peso_lb:g} lb excede ou nao pode ser comparado ao limite informado.")

    if _flag(vaga.get("jobIsRepetitive")):
        if condicoes.get("aceita_movimentos_repetitivos"):
            aceitos.append("Movimentos repetitivos aceitos pelo candidato.")
        else:
            confirmar.append("Confirmar disponibilidade para movimentos repetitivos.")
    if _flag(vaga.get("jobIsBending")):
        if condicoes.get("aceita_flexao_repetitiva"):
            aceitos.append("Flexoes/stooping frequentes aceitos pelo candidato.")
        else:
            confirmar.append("A vaga informa flexao/stooping; confirmar se essa tarefa e aceitavel.")
    if _flag(vaga.get("jobIsTemperature")):
        if condicoes.get("aceita_exposicao_calor_frio"):
            aceitos.append("Trabalho ao ar livre com exposicao a calor/frio aceito pelo candidato.")
        else:
            confirmar.append("Confirmar tolerancia ao calor/frio especifico do local e da atividade.")
    if _flag(vaga.get("jobIsPushing")):
        if condicoes.get("aceita_empurrar_puxar"):
            aceitos.append("Tarefas de empurrar/puxar cargas ou equipamentos aceitas pelo candidato.")
        else:
            confirmar.append("A vaga pode exigir empurrar/puxar; confirmar se essa tarefa e aceitavel.")

    texto = " ".join(
        _text(vaga.get(campo))
        for campo in ("jobTitle", "jobDuties", "jobAddReqinfo")
    ).lower()
    equipamentos = [termo for termo in EQUIPMENT_TERMS if termo in texto]
    if equipamentos:
        if condicoes.get("aceita_treinamento_para_operar_maquinas"):
            aceitos.append("Candidato aceita aprender a operar: " + ", ".join(equipamentos) + ".")
            if not condicoes.get("experiencia_com_trator_ou_skid_steer"):
                if meses_treinamento > 0:
                    confirmar_empregador.append("Confirmar se o treinamento informado inclui essas maquinas e operacao supervisionada.")
                else:
                    confirmar_empregador.append("Confirmar se o empregador oferece treinamento e operacao supervisionada para essas maquinas.")
        elif not condicoes.get("experiencia_com_trator_ou_skid_steer"):
            confirmar.append("A vaga envolve maquinas que o candidato ainda nao operou e ele nao confirmou disponibilidade para treinamento.")

    regras_candidatura = perfil.get("regras_de_candidatura", {})
    texto_oferta = " ".join(
        _text(vaga.get(campo))
        for campo in ("jobDuties", "jobAddReqinfo", "jobSpecialPayInfo", "addSpecialPayInfo")
    ).lower()
    termos_treinamento_oferecido = (
        "training provided", "training will be provided", "on-the-job training",
        "will train", "employer will train", "training offered", "training is provided",
    )
    treinamento_incluido = any(termo in texto_oferta for termo in termos_treinamento_oferecido)
    if regras_candidatura.get("treinamento_deve_constar_na_oferta"):
        if treinamento_incluido:
            aceitos.append("A oferta informa treinamento.")
        else:
            confirmar_empregador.append("A oferta nao declara treinamento incluido; confirmar com o empregador antes do envio automatico.")

    exige_habilitacao = _flag(vaga.get("jobIsDriver")) or any(
        termo in texto for termo in CDL_REQUIRED + CDL_POSSIBLE
    )
    if exige_habilitacao and regras_candidatura.get("aceita_obter_habilitacao_apos_contratacao"):
        prazo_match = re.search(r"(?:within|in)\s+(\d+)\s+(days?|weeks?|months?)", texto)
        prazo_minimo = _integer(regras_candidatura.get("prazo_minimo_habilitacao_dias")) or 30
        prazo_preferido = _integer(regras_candidatura.get("prazo_preferido_habilitacao_dias")) or 60
        if prazo_match:
            quantidade = int(prazo_match.group(1))
            unidade_prazo = prazo_match.group(2).lower()
            dias_prazo = quantidade * (7 if unidade_prazo.startswith("week") else 30 if unidade_prazo.startswith("month") else 1)
            if dias_prazo < prazo_minimo:
                confirmar.append(
                    f"A vaga exige habilitacao em {dias_prazo} dias; o perfil precisa de pelo menos {prazo_minimo} dias."
                )
                confirmar_empregador.append("Confirmar se o empregador aceita ampliar o prazo para obter a habilitacao.")
            elif dias_prazo < prazo_preferido:
                aceitos.append(f"Prazo de {dias_prazo} dias para obter habilitacao atende ao minimo, abaixo dos {prazo_preferido} dias preferidos.")
            else:
                aceitos.append(f"Prazo de {dias_prazo} dias para obter habilitacao atende a preferencia informada.")
        else:
            confirmar_empregador.append("Confirmar qual habilitacao e exigida, o prazo para obtencao e se a CNH B brasileira pode ser aceita temporariamente.")

    if any(termo in texto for termo in CDL_REQUIRED + CDL_POSSIBLE):
        confirmar.append("A vaga menciona CDL/carteira comercial; CNH B brasileira nao confirma CDL dos EUA.")
    elif _flag(vaga.get("jobIsDriver")) and perfil.get("habilitacao", {}).get("categoria_b_brasil"):
        confirmar_empregador.append("A vaga marca conducao como requisito; confirmar o tipo de veiculo e se a CNH B brasileira e aceita ou se e exigida habilitacao dos EUA.")
    if _flag(vaga.get("jobIsCert")) or any(termo in texto for termo in SPECIAL_LICENSES):
        certs = perfil.get("certificacoes", {}).get("ativas_confirmadas", [])
        if not certs:
            confirmar.append("A vaga pode exigir certificado/licenca; o perfil nao informa certificacao ativa correspondente.")

    ordem = _text(vaga.get("clearanceOrderType")).lower()
    if perfil.get("visto_h2a", {}).get("patrocinio_do_empregador_necessario"):
        if "h-2a" in ordem or "790a" in ordem:
            confirmar_empregador.append("A vaga consta como ordem H-2A; confirmar com o empregador as etapas de patrocinio para este candidato internacional.")
        else:
            confirmar.append("Confirmar se o empregador oferece o patrocinio H-2A necessario.")

    tipo_alojamento = _text(vaga.get("housingType")).lower()
    if "employer-provided" in tipo_alojamento and condicoes.get("aceita_alojamento_do_empregador"):
        aceitos.append("Alojamento fornecido pelo empregador aceito.")

    salario = _numero(vaga.get("jobWageOffer"))
    unidade = _text(vaga.get("jobWagePer"))
    piso_salarial = _numero(perfil.get("salario_minimo_usd_hora"))
    unidade_hora = "hour" in unidade.lower() or unidade.lower() in {"hr", "hourly"}
    if salario is None or piso_salarial is None:
        filtro_salarial = {
            "status": "A CONFIRMAR - OFERTA OU PISO AUSENTE",
            "piso_usd_hora": piso_salarial,
            "oferta_feed": salario,
            "unidade_feed": unidade,
        }
    elif not unidade_hora:
        filtro_salarial = {
            "status": "A CONFIRMAR - UNIDADE NAO HORARIA",
            "piso_usd_hora": piso_salarial,
            "oferta_feed": salario,
            "unidade_feed": unidade,
        }
    elif salario < piso_salarial:
        filtro_salarial = {
            "status": "ABAIXO DO PISO INFORMADO",
            "piso_usd_hora": piso_salarial,
            "oferta_feed": salario,
            "unidade_feed": unidade,
        }
    else:
        filtro_salarial = {
            "status": "ATINGE O PISO NO FEED - VALIDAR NO V7",
            "piso_usd_hora": piso_salarial,
            "oferta_feed": salario,
            "unidade_feed": unidade,
        }

    salario_v7 = (
        f"Feed informa {salario:g} {unidade}; validacao salarial continua a cargo do V7."
        if salario is not None
        else "Validacao salarial continua a cargo do V7."
    )

    jornada = _numero(vaga.get("jobHoursTotal"))
    preferencia_jornada = perfil.get("preferencia_jornada_mensal", {})
    jornada_mensal = round(jornada * 52 / 12, 1) if jornada is not None else None
    if jornada_mensal is None:
        resumo_jornada = "Horas semanais nao informadas no feed."
    elif preferencia_jornada:
        minimo = _numero(preferencia_jornada.get("minimo_horas"))
        maximo = _numero(preferencia_jornada.get("maximo_horas"))
        if minimo is not None and maximo is not None and minimo <= jornada_mensal <= maximo:
            resumo_jornada = f"Cerca de {jornada_mensal:g} horas por mes; dentro da preferencia informada."
        elif preferencia_jornada.get("aceita_fora_da_faixa"):
            resumo_jornada = f"Cerca de {jornada_mensal:g} horas por mes; fora da preferencia, mas aceita pelo candidato."
        else:
            resumo_jornada = f"Cerca de {jornada_mensal:g} horas por mes; fora da preferencia informada."
    else:
        resumo_jornada = f"Cerca de {jornada_mensal:g} horas por mes, estimadas a partir da jornada semanal."

    if filtro_salarial["status"] == "ABAIXO DO PISO INFORMADO":
        classificacao = "ABAIXO DO PISO SALARIAL INFORMADO"
    elif confirmar:
        classificacao = "POTENCIALMENTE COMPATIVEL - VALIDAR PENDENCIAS"
    elif filtro_salarial["status"] != "ATINGE O PISO NO FEED - VALIDAR NO V7":
        classificacao = "POTENCIALMENTE COMPATIVEL - VALIDAR SALARIO"
    else:
        classificacao = "POTENCIALMENTE COMPATIVEL"
    return {
        "classificacao": classificacao,
        "pontos_compativeis": aceitos,
        "a_confirmar": confirmar,
        "confirmar_com_empregador": confirmar_empregador,
        "jornada": {
            "horas_semanais_no_feed": jornada,
            "horas_mensais_estimadas": jornada_mensal,
            "resumo": resumo_jornada,
        },
        "filtro_salarial": filtro_salarial,
        "salario": salario_v7,
        "nota": "Avaliacao preliminar; nao substitui confirmacao do empregador nem a analise salarial V7.",
    }


def analisar(vaga: dict[str, Any], perfil: dict[str, Any] | None = None) -> dict[str, Any]:
    """Classifica requisitos e pontos de atencao sem inferir o perfil do candidato."""
    titulo = _text(vaga.get("jobTitle"))
    requisitos = _text(vaga.get("jobAddReqinfo"))
    atividades = _text(vaga.get("jobDuties"))
    texto = f"{titulo} {requisitos} {atividades}".lower()
    experiencia = _integer(vaga.get("jobMinexpmonths")) or 0
    treinamento = _integer(vaga.get("jobMintrainingmonths")) or 0
    motivos: list[str] = []
    alertas: list[str] = []

    if any(term in texto for term in CDL_REQUIRED):
        classificacao = "VERIFICAR REQUISITO ELIMINATORIO"
        motivos.append("A vaga exige CDL/carteira comercial; confirmar se o candidato possui essa habilitacao.")
    elif any(term in texto for term in CDL_POSSIBLE):
        classificacao = "VERIFICAR REQUISITOS"
        motivos.append("A vaga pode exigir CDL/carteira comercial.")
    elif experiencia >= 6:
        classificacao = "VERIFICAR REQUISITOS"
        motivos.append(f"A vaga exige {experiencia} meses de experiencia previa.")
    elif experiencia >= 1:
        classificacao = "COMPATIVEL COM TREINAMENTO"
        motivos.append(f"A vaga exige {experiencia} mes(es) de experiencia.")
    elif treinamento > 0:
        classificacao = "COMPATIVEL COM TREINAMENTO"
        motivos.append(f"A vaga nao exige experiencia previa, mas informa {treinamento} mes(es) de treinamento.")
    else:
        classificacao = "COMPATIVEL"
        motivos.append("A vaga nao informa experiencia ou treinamento obrigatorios.")

    if any(term in texto for term in SPECIAL_LICENSES):
        alertas.append("Requisito de licenca/certificacao especializada: confirmar habilitacao do candidato.")
        if classificacao == "COMPATIVEL":
            classificacao = "VERIFICAR REQUISITOS"

    levantamento = _integer(vaga.get("jobLiftingWeight"))
    if _flag(vaga.get("jobIsLifting")):
        if levantamento:
            alertas.append(f"Exige levantamento de peso (ate {levantamento} lb informado).")
        else:
            alertas.append("A vaga exige levantamento de peso; o limite nao foi informado.")
    if _flag(vaga.get("jobIsBending")):
        alertas.append("Inclui flexao/stooping frequente.")
    if _flag(vaga.get("jobIsRepetitive")):
        alertas.append("Inclui movimentos repetitivos.")
    if _flag(vaga.get("jobIsTemperature")):
        alertas.append("Ha exposicao a condicoes de temperatura; confirmar tolerancia e ambiente.")
    if _flag(vaga.get("jobIsPushing")):
        alertas.append("Pode exigir empurrar/puxar cargas ou equipamentos.")

    equipamentos = [term for term in EQUIPMENT_TERMS if term in texto]
    if equipamentos:
        alertas.append("Atividades com equipamentos: " + ", ".join(equipamentos) + ". Confirmar treinamento e operacao segura.")
    if _flag(vaga.get("jobIsDriver")) and not any("habilitacao" in a for a in alertas):
        alertas.append("O feed marca conducao como requisito; confirmar tipo de veiculo e habilitacao necessaria.")

    if alertas and classificacao in {"COMPATIVEL", "COMPATIVEL COM TREINAMENTO"}:
        classificacao = "VERIFICAR CONDICOES DA VAGA"

    resultado = {
        "case": _text(vaga.get("caseNumber")),
        "titulo": titulo,
        "empresa": _text(vaga.get("empBusinessName")),
        "local": ", ".join(x for x in (_text(vaga.get("jobCity")), _text(vaga.get("jobState"))) if x),
        "classificacao": classificacao,
        "experiencia_meses": experiencia,
        "treinamento_meses": treinamento,
        "motivos": motivos,
        "pontos_de_atencao": alertas,
        "limite_da_analise": "Avaliacao dos requisitos da vaga; sem perfil do candidato nao confirma compatibilidade pessoal.",
        "candidatura_internacional": "Confirmar diretamente com o empregador.",
        "analise_salarial": "Nao analisada nesta versao; consultar o processo salarial existente.",
    }
    if perfil is not None:
        resultado["compatibilidade_perfil"] = comparar_com_perfil(vaga, perfil)
        resultado["limite_da_analise"] = "Comparacao preliminar com o perfil informado; pontos pendentes exigem confirmacao."
    return resultado


def carregar_feed(caminho: Path = FEED) -> list[dict[str, Any]]:
    if not caminho.is_file():
        raise FileNotFoundError(f"Feed nao encontrado: {caminho}")
    with zipfile.ZipFile(caminho) as arquivo:
        json_files = [name for name in arquivo.namelist() if name.lower().endswith(".json")]
        if not json_files:
            raise ValueError("O ZIP do feed nao contem arquivo JSON.")
        dados = json.loads(arquivo.read(json_files[0]).decode("utf-8-sig"))
    if not isinstance(dados, list):
        raise ValueError("Formato inesperado: o JSON do feed deveria conter uma lista.")
    return dados


def main() -> None:
    parser = argparse.ArgumentParser(description="Analisador de compatibilidade V8 (somente leitura)")
    parser.add_argument("--case", default=CASE_PASSO_54, help="Numero oficial do processo")
    parser.add_argument("--feed", type=Path, default=FEED, help="Caminho do ZIP oficial do feed")
    parser.add_argument("--perfil", type=Path, help="Arquivo JSON com o perfil do candidato")
    parser.add_argument("--todos", action="store_true", help="Analisar todas as vagas do feed em detalhes")
    parser.add_argument("--resumo", action="store_true", help="Mostrar somente a contagem por classificacao em todas as vagas")
    args = parser.parse_args()

    vagas = carregar_feed(args.feed)
    perfil = None
    if args.perfil:
        if not args.perfil.is_file():
            raise SystemExit(f"Arquivo de perfil nao encontrado: {args.perfil}")
        perfil = json.loads(args.perfil.read_text(encoding="utf-8-sig"))
    if args.todos or args.resumo:
        selecionadas = vagas
    else:
        selecionadas = [vaga for vaga in vagas if _text(vaga.get("caseNumber")) == args.case]
        if not selecionadas:
            raise SystemExit(f"Vaga {args.case} nao encontrada no feed.")

    relatorios = [analisar(vaga, perfil) for vaga in selecionadas]
    if args.resumo:
        contagem = Counter(item["classificacao"] for item in relatorios)
        print("NEXUS JOB HUNTER - RESUMO DE COMPATIBILIDADE V8")
        print("=" * 54)
        print(f"Vagas analisadas: {len(relatorios)}")
        for classificacao, quantidade in contagem.most_common():
            print(f"{classificacao}: {quantidade}")
        if perfil is not None:
            pessoal = Counter(item["compatibilidade_perfil"]["classificacao"] for item in relatorios)
            print("\nCOMPATIBILIDADE COM PERFIL:")
            for classificacao, quantidade in pessoal.most_common():
                print(f"{classificacao}: {quantidade}")
            salarios = Counter(item["compatibilidade_perfil"]["filtro_salarial"]["status"] for item in relatorios)
            print("\nFILTRO DO PISO SALARIAL (oferta do feed; analise V7 preservada):")
            for status, quantidade in salarios.most_common():
                print(f"{status}: {quantidade}")
        print("Modo somente leitura: banco e analisador salarial nao foram alterados.")
        return

    print("NEXUS JOB HUNTER - COMPATIBILIDADE V8")
    print("=" * 48)
    print(f"Vagas analisadas: {len(relatorios)}")
    for relatorio in relatorios:
        print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    print("Modo somente leitura: banco e analisador salarial nao foram alterados.")


if __name__ == "__main__":
    main()



