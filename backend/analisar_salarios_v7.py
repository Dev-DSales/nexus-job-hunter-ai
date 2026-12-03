import os
import re
import json
import zipfile
from pathlib import Path
from datetime import datetime
from collections import Counter

# ============================================================
# NEXUS JOB HUNTER AI - V7
# ANALISADOR SALARIAL H-2A
# MODO DE SIMULACAO - SOMENTE LEITURA
# ============================================================

BASE_DIR = Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND_DIR = BASE_DIR / "backend"

ARQUIVO_ZIP = BACKEND_DIR / "data" / "jo_2026-12-02.zip"

SALARIO_MINIMO = 15.00
MODO_SIMULACAO = True


# ============================================================
# FUNCOES AUXILIARES
# ============================================================

def limpar(valor):
    if valor is None:
        return ""
    return str(valor).strip()


def normalizar(texto):
    return limpar(texto).lower()


def extrair_valores(texto):
    encontrados = re.findall(
        r"\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)",
        limpar(texto)
    )

    return [
        float(valor.replace(",", ""))
        for valor in encontrados
    ]


# ============================================================
# ANALISE SALARIAL H-2A
# ============================================================

def analisar_salario_h2a(vaga):

    especial = limpar(vaga.get("jobSpecialPayInfo"))
    unidade = normalizar(vaga.get("jobWagePer"))
    estado = limpar(vaga.get("jobState"))
    texto = normalizar(especial)

    resultado = {
        "salario_h2a": None,
        "status": "A CONFIRMAR",
        "unidade": unidade,
        "estado": estado,
        "evidencia": especial,
        "motivo": ""
    }

    if not texto or texto in ("n/a", "na", "none", "null", "n/a."):
        resultado["motivo"] = "Salario H-2A nao informado."
        return resultado

    if "addendum" in texto or "see addendum" in texto:
        resultado["status"] = "REVISAO MANUAL"
        resultado["motivo"] = "Informacao salarial depende de adendo."
        return resultado

    # Detectar pagamento por producao.
    producao = any(
        termo in texto
        for termo in [
            "per bale",
            "per box",
            "per pound",
            "per ton",
            "per bucket",
            "piece rate",
            "per bin"
        ]
    )

    garantia = any(
        termo in texto
        for termo in [
            "guarantee",
            "guaranteed",
            "never pay less",
            "at least",
            "hourly wage",
            "per hour",
            "/hr",
            "hourly"
        ]
    )

    if producao and not garantia:
        resultado["status"] = "REVISAO MANUAL"
        resultado["motivo"] = (
            "Pagamento por producao sem garantia horaria identificada."
        )
        return resultado

    # Identificar referencias horarias explicitas.
    padroes = [
        r"h2a workers:\s*\$?\s*(\d+(?:\.\d{1,2})?)",
        r"h-2a workers:\s*\$?\s*(\d+(?:\.\d{1,2})?)",
        r"h2a workers only[^$]{0,40}\$?\s*(\d+(?:\.\d{1,2})?)",
        r"h-2a workers only[^$]{0,40}\$?\s*(\d+(?:\.\d{1,2})?)",
        r"(\d+(?:\.\d{1,2})?)\s*(?:/hr|per hour|hourly)",
        r"hourly[^$]{0,40}\$?\s*(\d+(?:\.\d{1,2})?)",
        r"aewr[^$]{0,40}\$?\s*(\d+(?:\.\d{1,2})?)"
    ]

    # CORRECAO V7:
    # Se houver valores separados para trabalhadores americanos
    # e trabalhadores H-2A, analisar somente a parte H-2A.
    if "us workers:" in texto and "h2a workers" in texto:
        texto = texto[texto.find("h2a workers"):]

    elif "us workers" in texto and "h-2a workers" in texto:
        texto = texto[texto.find("h-2a workers"):]

    candidatos = []

    for padrao in padroes:
        for correspondencia in re.finditer(padrao, texto):
            try:
                valor = float(correspondencia.group(1))
                if valor > 0:
                    candidatos.append(valor)
            except (ValueError, IndexError):
                pass

    candidatos = sorted(set(candidatos))

    if not candidatos:
        if unidade == "month":
            resultado["status"] = "REVISAO MANUAL"
            resultado["motivo"] = (
                "Salario mensal sem referencia horaria H-2A confiavel."
            )
        else:
            resultado["motivo"] = (
                "Nao foi possivel identificar salario H-2A horario."
            )
        return resultado

    # Multiplos valores exigem verificacao.
    if len(candidatos) > 1:
        resultado["status"] = "REVISAO MANUAL"
        resultado["motivo"] = (
            "Multiplos valores encontrados; verificar estado e condicoes."
        )
        return resultado

    salario = candidatos[0]

    resultado["salario_h2a"] = salario

    # Remuneracao condicional para trabalhador retornante.
    if any(
        termo in texto
        for termo in [
            "returning worker",
            "returning workers",
            "prior season",
            "previous season"
        ]
    ):
        resultado["status"] = "REVISAO MANUAL"
        resultado["motivo"] = (
            "Remuneracao possivelmente condicionada a trabalhador retornante."
        )
        return resultado

    if salario >= SALARIO_MINIMO:
        resultado["status"] = "PRIORIDADE"
        resultado["motivo"] = (
            "Salario H-2A igual ou superior a US$ 15/h."
        )
    else:
        resultado["status"] = "ABAIXO DA META"
        resultado["motivo"] = (
            "Salario H-2A inferior a US$ 15/h."
        )

    return resultado


# ============================================================
# CARREGAR FEED OFICIAL
# ============================================================

def carregar_feed():

    if not ARQUIVO_ZIP.exists():
        raise FileNotFoundError(
            f"Arquivo ZIP nao encontrado: {ARQUIVO_ZIP}"
        )

    with zipfile.ZipFile(ARQUIVO_ZIP) as arquivo:

        arquivos_json = [
            nome for nome in arquivo.namelist()
            if nome.endswith(".json")
        ]

        if not arquivos_json:
            raise ValueError("Nenhum JSON encontrado no ZIP.")

        dados = json.loads(
            arquivo.read(arquivos_json[0]).decode("utf-8-sig")
        )

    if not isinstance(dados, list):
        raise ValueError("Formato inesperado do feed.")

    return dados


# ============================================================
# EXECUTAR AUDITORIA
# ============================================================

def executar_auditoria():

    vagas = carregar_feed()
    resultados = []

    for vaga in vagas:

        salario = analisar_salario_h2a(vaga)

        resultados.append({
            "case_number": vaga.get("caseNumber"),
            "titulo": vaga.get("jobTitle"),
            "empresa": vaga.get("empBusinessName"),
            "estado": vaga.get("jobState"),
            "salario": salario
        })

    return resultados


# ============================================================
# RELATORIO
# ============================================================

def gerar_relatorio(resultados):

    contagem = Counter(
        item["salario"]["status"]
        for item in resultados
    )

    print("\n" + "=" * 65)
    print("NEXUS JOB HUNTER AI - V7")
    print("AUDITORIA SALARIAL H-2A")
    print("=" * 65)

    print("\nTOTAL DE VAGAS:", len(resultados))

    print("\nCLASSIFICACAO SALARIAL:")

    for status, quantidade in contagem.most_common():
        print(f"{status}: {quantidade}")

    prioridades = [
        item for item in resultados
        if item["salario"]["status"] == "PRIORIDADE"
    ]

    abaixo = [
        item for item in resultados
        if item["salario"]["status"] == "ABAIXO DA META"
    ]

    revisar = [
        item for item in resultados
        if item["salario"]["status"] == "REVISAO MANUAL"
    ]

    print("\nVAGAS PRIORITARIAS:", len(prioridades))
    print("VAGAS ABAIXO DA META:", len(abaixo))
    print("VAGAS PARA REVISAO:", len(revisar))

    print("\nAMOSTRA DAS VAGAS PRIORITARIAS:")

    for item in prioridades[:20]:

        print(
            item["case_number"],
            "|",
            item["titulo"],
            "|",
            item["estado"],
            "| US$",
            item["salario"]["salario_h2a"]
        )

    print("\nMODO DE SIMULACAO:", MODO_SIMULACAO)
    print("NENHUM BANCO DE DADOS FOI ALTERADO.")
    print("=" * 65)


# ============================================================
# INICIALIZACAO
# ============================================================

if __name__ == "__main__":

    inicio = datetime.now()

    print("Iniciando Nexus Job Hunter V7...")
    print("Modo de simulacao ativado.")
    print("Banco de dados protegido.")

    resultados = executar_auditoria()

    gerar_relatorio(resultados)

    duracao = datetime.now() - inicio

    print("\nTempo de execucao:", duracao)
    print("Auditoria concluida.")