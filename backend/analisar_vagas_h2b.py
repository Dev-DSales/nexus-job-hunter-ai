"""Prioriza vagas de aplicacoes H-2B recentes segundo os criterios do Nexus.

A fonte e o feed oficial 9142B (NOA emitido nos 20 dias anteriores), nao uma lista
completa de todas as vagas H-2B ativas. A classificacao nao confirma certificacao,
peticao I-129, status ativo individual nem emissao de visto.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND = ROOT / "backend"
FEED_PADRAO = BACKEND / "data" / "h2b_9142b_latest.zip"
PERFIL_PADRAO = BACKEND / "perfil_compatibilidade_nexus.json"
RELATORIO_ATUAL = BACKEND / "data" / "h2b_vagas_qualificadas_latest.json"
FEED_OFICIAL = "https://api.seasonaljobs.dol.gov/datahub-search/sjCaseData/zip/h2b/"
DOL_VAGA = "https://seasonaljobs.dol.gov/jobs/{}"
DOL_ORDEM = "https://seasonaljobs.dol.gov/api/job-order/{}"

# Areas mencionadas pelo candidato na configuracao: experiencia eletrica, logistica e administrativa.
TERMOS_AREA = {
    "eletrica": ("electrician", "electrical technician", "electrical maintenance", "electrical work"),
    "logistica": (
        "logistics", "warehouse", "inventory", "shipping", "receiving", "dispatch",
        "distribution", "freight", "delivery driver", "mover", "moving", "forklift",
    ),
    "administracao": (
        "administrative", "administration", "office assistant", "office clerk",
        "clerical", "data entry", "receptionist", "scheduler", "records clerk",
        "bookkeeper", "payroll clerk",
    ),
}


def texto(valor: Any) -> str:
    if valor is None:
        return ""
    valor = str(valor).strip()
    return "" if valor.lower() in {"", "none", "null", "n/a", "na"} else valor


def numero(valor: Any) -> float | None:
    try:
        if valor in (None, "", "None", "N/A"):
            return None
        return float(str(valor).replace(",", ""))
    except (TypeError, ValueError):
        return None


def inteiro(valor: Any) -> int | None:
    valor = numero(valor)
    return int(valor) if valor is not None else None


def sinal(valor: Any) -> bool | None:
    if valor is None or str(valor).strip().lower() in {"", "none", "null", "n/a"}:
        return None
    return str(valor).strip().lower() in {"1", "true", "yes", "sim"}


def data(valor: Any) -> date | None:
    valor = texto(valor)
    if not valor:
        return None
    formatos = ("%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S.%fZ")
    for formato in formatos:
        try:
            return datetime.strptime(valor, formato).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def adicionar_meses(inicio: date, meses: int) -> date:
    indice = inicio.year * 12 + inicio.month - 1 + meses
    ano, mes_zero = divmod(indice, 12)
    mes = mes_zero + 1
    return date(ano, mes, min(inicio.day, monthrange(ano, mes)[1]))


def prazo_contrato(inicio_valor: Any, fim_valor: Any) -> tuple[float | None, bool | None, bool | None]:
    inicio = data(inicio_valor)
    fim = data(fim_valor)
    if not inicio or not fim or fim < inicio:
        return None, None, None
    dias_inclusivos = (fim - inicio).days + 1
    meses = round(dias_inclusivos / 30.4375, 2)
    seis_meses = fim + timedelta(days=1) >= adicionar_meses(inicio, 6)
    nove_meses = fim + timedelta(days=1) > adicionar_meses(inicio, 9)
    return meses, seis_meses, nove_meses


def carregar_feed(caminho: Path) -> list[dict[str, Any]]:
    if not caminho.is_file():
        raise FileNotFoundError(f"Feed H-2B nao encontrado: {caminho}")
    with zipfile.ZipFile(caminho) as arquivo:
        jsons = [nome for nome in arquivo.namelist() if nome.lower().endswith(".json")]
        if not jsons:
            raise ValueError("O ZIP H-2B nao contem arquivo JSON.")
        vagas = json.loads(arquivo.read(jsons[0]).decode("utf-8-sig"))
    if not isinstance(vagas, list):
        raise ValueError("Formato inesperado no feed H-2B.")
    return vagas


def piso_horario(vaga: dict[str, Any]) -> tuple[float | None, float | None, str]:
    unidade = texto(vaga.get("wagePer"))
    if "hour" not in unidade.lower() and unidade.lower() not in {"hr", "hourly"}:
        return None, None, unidade
    valores = [x for x in (numero(vaga.get("wageFrom")), numero(vaga.get("wageTo"))) if x is not None]
    locais = vaga.get("employmentLocations")
    if isinstance(locais, list):
        for local in locais:
            if isinstance(local, dict):
                for chave, valor in local.items():
                    if "wagefrom" in chave.lower():
                        rate = numero(valor)
                        if rate is not None:
                            valores.append(rate)
    if not valores:
        return None, None, unidade
    return min(valores), max(valores), unidade


def areas_relacionadas(vaga: dict[str, Any]) -> list[str]:
    conteudo = " ".join(texto(vaga.get(campo)) for campo in (
        "tempneedJobtitle", "jobDuties", "jobMinspecialreq", "tempneedDescription",
    )).lower()
    return [area for area, termos in TERMOS_AREA.items() if any(termo in conteudo for termo in termos)]


def status_beneficio(valor: bool | None, sim: str, nao: str) -> str:
    if valor is True:
        return sim
    if valor is False:
        return nao
    return "Sem informacao neste campo; conferir a ordem oficial."


def avaliar(vaga: dict[str, Any], regras: dict[str, Any]) -> dict[str, Any]:
    piso = numero(regras.get("salario_minimo_usd_hora")) or 18.0
    meses_minimos = numero(regras.get("contrato_minimo_meses")) or 6.0
    max_horas_mes = numero(regras.get("horas_maximas_mensais")) or 180.0
    salario_min, salario_max, unidade = piso_horario(vaga)
    horas_semana = numero(vaga.get("jobHoursTotal"))
    horas_mes = round(horas_semana * 52 / 12, 1) if horas_semana is not None else None
    meses, contrato_minimo, mais_de_nove_meses = prazo_contrato(
        vaga.get("tempneedStart"), vaga.get("tempneedEnd")
    )
    experiencia = inteiro(vaga.get("jobMinexpmonths"))
    areas = areas_relacionadas(vaga) if experiencia else []

    descartes: list[str] = []
    pendencias: list[str] = []
    if salario_min is None:
        pendencias.append("Salario horario minimo nao identificado; nao presumir que atinge US$ 18/h.")
    elif salario_min < piso:
        descartes.append(f"Piso da faixa salarial abaixo de US$ {piso:.2f}/h.")
    if meses is None:
        pendencias.append("Datas do contrato ausentes ou invalidas.")
    elif not contrato_minimo:
        descartes.append(f"Contrato menor que {meses_minimos:g} meses.")
    if horas_mes is None:
        pendencias.append(f"Horas semanais ausentes; confirmar se a estimativa mensal fica ate {max_horas_mes:g}.")
    elif horas_mes > max_horas_mes:
        descartes.append(f"Jornada estimada acima do teto mensal de {max_horas_mes:g} horas.")
    if experiencia is None:
        pendencias.append("Meses de experiencia nao informados no feed.")
    elif experiencia > 0:
        if areas:
            pendencias.append(
                f"Exige {experiencia} mes(es) de experiencia; a area pode se relacionar a {', '.join(areas)}, mas o empregador deve confirmar a equivalencia."
            )
        else:
            descartes.append(f"Exige {experiencia} mes(es) em uma area sem experiencia relacionada informada.")

    alojamento = sinal(vaga.get("recIsLodging"))
    transporte_diario = sinal(vaga.get("recIsDailyTransport"))
    if alojamento is True:
        status_alojamento = "Declarado: board/lodging ou ajuda para conseguir essas facilidades; custo e condicoes precisam de confirmacao."
    elif alojamento is False:
        status_alojamento = "Nao declarado no campo oficial; verificar detalhes da ordem."
    else:
        status_alojamento = "Sem informacao no campo oficial; verificar detalhes da ordem."

    titulo = texto(vaga.get("tempneedJobtitle")) or texto(vaga.get("jobTitle"))
    case = texto(vaga.get("caseNumber"))
    salarios = {"minimo_usd_hora": salario_min, "maximo_usd_hora": salario_max, "unidade": unidade}
    if experiencia == 0:
        motivo_experiencia = "Sem experiencia previa exigida."
    elif experiencia is None:
        motivo_experiencia = "Experiencia a confirmar."
    else:
        motivo_experiencia = f"Experiencia exigida: {experiencia} mes(es)."
    return {
        "case": case,
        "titulo": titulo,
        "empresa": texto(vaga.get("empBusinessName")) or texto(vaga.get("empTradeName")),
        "local": ", ".join(x for x in (texto(vaga.get("jobCity")), texto(vaga.get("jobState"))) if x),
        "salario": salarios,
        "horas_semanais": horas_semana,
        "horas_mensais_estimadas": horas_mes,
        "experiencia_meses_exigidos": experiencia,
        "areas_experiencia_relacionada_a_confirmar": areas,
        "periodo": {"inicio": texto(vaga.get("tempneedStart")), "fim": texto(vaga.get("tempneedEnd")), "meses_estimados": meses},
        "mais_de_nove_meses_requer_confirmacao_da_base_temporaria": bool(mais_de_nove_meses),
        "moradia_ou_alimentacao": status_alojamento,
        "transporte_diario_ao_trabalho": status_beneficio(
            transporte_diario,
            "Transporte diario ao local de trabalho declarado; confirmar origem, horario e custo.",
            "Transporte diario nao declarado neste campo; confirmar deslocamento e custo.",
        ),
        "alimentacao": "O feed nao separa refeicoes e alojamento; conferir a ordem oficial, custo e se as refeicoes estao incluidas.",
        "viagem_internacional_e_taxas": "O feed nao informa se a passagem Brasil-EUA e adiantada. Regra geral do DOL: taxas de visto e fronteira sao pagas ou reembolsadas ate a primeira semana; transporte e subsistencia de ida podem ser pagos/adiantados ou reembolsados ao completar 50% do periodo, e a volta e coberta ao concluir ou ser dispensado antes. Confirmar os termos da ordem oficial; isso nao significa necessariamente passagem antecipada.",
        "experiencia": motivo_experiencia,
        "patrocinio_h2b": "O processo aparece no feed oficial 9142B com Notice of Acceptance; isso nao prova certificacao final do DOL, peticao I-129 aprovada nem visto emitido para este candidato.",
        "status_vaga": "Confirmar se o anuncio individual ainda esta ACTIVE no link oficial antes de contatar.",
        "data_noa": texto(vaga.get("dateAcceptanceLtrIssued")),
        "url_vaga_oficial": DOL_VAGA.format(case),
        "url_ordem_oficial": DOL_ORDEM.format(case),
        "email_publicado": texto(vaga.get("recApplyEmail")),
        "url_candidatura": texto(vaga.get("recApplyUrl")),
        "pontos_de_atencao": pendencias,
        "motivos_descarte": descartes,
        "classificacao": "DESCARTAR" if descartes else ("REVISAR" if pendencias else "PRIORIDADE"),
    }


def carregar_regras(caminho: Path | None) -> dict[str, Any]:
    regras = {
        "salario_minimo_usd_hora": 18.0,
        "contrato_minimo_meses": 6,
        "horas_maximas_mensais": 180,
    }
    if caminho and caminho.is_file():
        perfil = json.loads(caminho.read_text(encoding="utf-8-sig"))
        regras.update(perfil.get("regras_h2b", {}))
    return regras


def salvar_json(caminho: Path, dados: dict[str, Any]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    temporario.replace(caminho)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prioriza oportunidades H-2B recentes sem contatar empregadores.")
    parser.add_argument("--feed", type=Path, default=FEED_PADRAO)
    parser.add_argument("--perfil", type=Path, default=PERFIL_PADRAO)
    parser.add_argument("--case", help="Limita a um numero de processo")
    parser.add_argument("--relatorio", type=Path, default=RELATORIO_ATUAL)
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()

    regras = carregar_regras(args.perfil)
    vagas = carregar_feed(args.feed)
    if args.case:
        vagas = [vaga for vaga in vagas if texto(vaga.get("caseNumber")) == args.case]
        if not vagas:
            raise ValueError(f"Processo nao encontrado no feed H-2B: {args.case}")

    avaliadas = [avaliar(vaga, regras) for vaga in vagas]
    prioritarias = [vaga for vaga in avaliadas if vaga["classificacao"] == "PRIORIDADE"]
    revisar = [vaga for vaga in avaliadas if vaga["classificacao"] == "REVISAR"]
    descartadas = [vaga for vaga in avaliadas if vaga["classificacao"] == "DESCARTAR"]
    prioritarias.sort(key=lambda vaga: (
        not vaga["moradia_ou_alimentacao"].startswith("Declarado"),
        not vaga["transporte_diario_ao_trabalho"].startswith("Transporte diario ao local"),
        -(vaga["salario"]["minimo_usd_hora"] or 0),
        -(vaga["periodo"]["meses_estimados"] or 0),
    ))
    revisar.sort(key=lambda vaga: (
        -len(vaga["areas_experiencia_relacionada_a_confirmar"]),
        not vaga["moradia_ou_alimentacao"].startswith("Declarado"),
        -(vaga["salario"]["minimo_usd_hora"] or 0),
    ))

    relatorio = {
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "fonte": "Feed 9142B do Departamento do Trabalho dos EUA; applications with Notice of Acceptance issued in the previous 20 days.",
        "limite_da_fonte": "Nao e a lista completa de vagas H-2B ativas. O status ACTIVE deve ser confirmado na pagina oficial. NOA nao significa certificacao final, aprovacao do I-129 ou visto emitido.",
        "regra_geral_taxas_e_transporte": "https://www.dol.gov/agencies/whd/fact-sheets/78f-h2b-fees",
        "criterios": regras,
        "quantidades": {
            "aplicacoes_recebidas": len(vagas),
            "prioridade": len(prioritarias),
            "revisar_informacao_ou_experiencia": len(revisar),
            "descartadas_pelos_criterios": len(descartadas),
        },
        "vagas_prioritarias": prioritarias,
        "vagas_para_revisar": revisar,
        "descartes_por_motivo": {},
    }
    for vaga in descartadas:
        for motivo in vaga["motivos_descarte"]:
            relatorio["descartes_por_motivo"][motivo] = relatorio["descartes_por_motivo"].get(motivo, 0) + 1
    salvar_json(args.relatorio, relatorio)

    print("NEXUS - TRIAGEM H-2B (SOMENTE LEITURA)")
    print("=" * 44)
    print("Feed oficial:", args.feed)
    print("Aplicacoes avaliadas:", len(vagas))
    print("Prioridade:", len(prioritarias))
    print("Revisar:", len(revisar))
    print("Descartadas pelos criterios conhecidos:", len(descartadas))
    print("Piso: US$", regras["salario_minimo_usd_hora"], "/h | contrato minimo:", regras["contrato_minimo_meses"], "meses | teto:", regras["horas_maximas_mensais"], "h/mes")
    print("Relatorio salvo:", args.relatorio)
    print("Nenhum empregador foi contatado. Confira o anuncio oficial antes de candidatar.")
    for vaga in prioritarias[:max(0, args.top)]:
        print(json.dumps({k: vaga[k] for k in (
            "case", "titulo", "empresa", "local", "salario", "horas_mensais_estimadas",
            "periodo", "moradia_ou_alimentacao", "transporte_diario_ao_trabalho", "url_vaga_oficial",
        )}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"ERRO NA TRIAGEM H-2B: {type(erro).__name__}: {erro}", file=sys.stderr)
        raise SystemExit(1)