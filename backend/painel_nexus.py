from __future__ import annotations
import os
import importlib.util, json, re, zipfile
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlparse

from nexus_manual_application import (
    AlreadySentError, MANUAL_STATE, prepare_application, send_application,
)

ROOT=Path(os.environ.get("NEXUS_ROOT", Path(__file__).resolve().parents[1]))
BACKEND=ROOT/"backend"
PAGE=ROOT/"frontend"/"pages"/"painel_nexus.html"
LOGS=ROOT/"logs"

def load_json(path, default=None):
    try: return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError): return default if default is not None else {}

def import_file(name, path):
    spec=importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader: raise RuntimeError(f"Modulo ausente: {path}")
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def score_h2a(vaga, result):
    p=result.get("compatibilidade_perfil",{})
    accepted=p.get("pontos_compativeis",[]); pending=p.get("a_confirmar",[]); employer=p.get("confirmar_com_empregador",[])
    total=len(accepted)+len(pending)+len(employer)
    score=round(100*(len(accepted)+0.5*len(employer))/total) if total else 100
    return score, {"atendidos":len(accepted),"pendentes":len(pending),"confirmar_empregador":len(employer),"total":total}

def h2a_rows():
    zpath=BACKEND/"data"/"jo_latest.zip"
    if not zpath.exists(): return [], None, "Feed H-2A ainda não disponível"
    with zipfile.ZipFile(zpath) as z:
        names=[n for n in z.namelist() if n.lower().endswith(".json")]
        if not names: return [], None, "Feed H-2A sem JSON"
        jobs=json.loads(z.read(names[0]).decode("utf-8-sig"))
    profile=load_json(BACKEND/"perfil_compatibilidade_nexus.json",{})
    v8=import_file("panel_v8",BACKEND/"analisar_compatibilidade_v8.py")
    v7=import_file("panel_v7",BACKEND/"analisar_salarios_v7.py")
    out=[]
    for job in jobs:
        a=v8.analisar(job,profile); salary=v7.analisar_salario_h2a(job)
        comp=a.get("compatibilidade_perfil",{})
        score,parts=score_h2a(job,a)
        out.append({"case":str(job.get("caseNumber") or ""),"title":str(job.get("jobTitle") or "Vaga H-2A"),"company":str(job.get("empBusinessName") or ""),"location":", ".join(x for x in (str(job.get("jobCity") or ""),str(job.get("jobState") or "")) if x),"wage":comp.get("filtro_salarial",{}).get("oferta_feed"),"wage_unit":comp.get("filtro_salarial",{}).get("unidade_feed"),"email":str(job.get("recApplyEmail") or "").strip(),"status":salary.get("status","A CONFIRMAR"),"compatibility":score,"score_parts":parts,"classification":comp.get("classificacao",a.get("classificacao","")),"pending":(comp.get("a_confirmar",[])+comp.get("confirmar_com_empregador",[]))[:5],"url":f"https://seasonaljobs.dol.gov/jobs/{job.get('caseNumber','')}"})
    out.sort(key=lambda x:(-x["compatibility"],x["status"]!="PRIORIDADE",x["title"].lower()))
    return out, date.today().isoformat(), None

def h2b_score(job):
    checks=[]
    wage=job.get("salario",{}).get("minimo_usd_hora")
    checks.append(wage is not None and wage>=18)
    months=job.get("periodo",{}).get("meses_estimados")
    checks.append(months is not None and months>=6)
    hours=job.get("horas_mensais_estimadas")
    checks.append(hours is not None and hours<=180)
    experience=job.get("experiencia_meses_exigidos")
    checks.append(experience==0)
    return round(100*sum(checks)/4), {"salario":checks[0],"contrato":checks[1],"jornada":checks[2],"experiencia":checks[3]}

def h2b_rows():
    report=load_json(BACKEND/"data"/"h2b_vagas_qualificadas_latest.json",{})
    out=[]
    for job in report.get("vagas_prioritarias",[]):
        score,parts=h2b_score(job)
        out.append({"case":job.get("case"),"title":job.get("titulo"),"company":job.get("empresa"),"location":job.get("local"),"wage":job.get("salario",{}).get("minimo_usd_hora"),"status":"PRIORIDADE","email":job.get("email_publicado"),"compatibility":score,"score_parts":parts,"pending":job.get("pontos_de_atencao",[]),"url":job.get("url_vaga_oficial"),"period":job.get("periodo",{}),"hours":job.get("horas_mensais_estimadas")})
    return out, report.get("gerado_em","")[:10] or None, report.get("quantidades",{})

def daily_history():
    days={}
    for path in LOGS.glob("Nexus_????-??-??.log"):
        d=path.stem.removeprefix("Nexus_")
        content=path.read_text(encoding="utf-8",errors="replace")
        days[d]={"date":d,"h2a":"H-2A" in content,"h2b":"Etapa: atualizar_feed_h2b" in content,"rounds":len(re.findall(r"Rodada (?:inicio|tarde) iniciada",content)),"h2a_summary":[],"h2b_summary":[]}
        for line in content.splitlines():
            if any(k in line for k in ("Vagas recebidas e validadas:","Novas vagas apos deduplicacao:","Consultas enviadas:")): days[d]["h2a_summary"].append(line.strip())
            if any(k in line for k in ("Aplicacoes recebidas e validadas:","Prioridade:","Relatorio salvo:")): days[d]["h2b_summary"].append(line.strip())
    return [days[k] for k in sorted(days,reverse=True)]

def payload():
    a,adate,aerr=h2a_rows(); b,bdate,bcounts=h2b_rows()
    state=load_json(BACKEND/"nexus_execucao_diaria.json",{})
    titles={item["case"]:item["title"] for item in a if item.get("case")}
    h2a_contacts=load_json(BACKEND/"nexus_contatos_auto.json",{}).get("contatos",[])
    for contact in h2a_contacts:
        if not contact.get("titulos"):
            contact["titulos"]=[titles.get(case,"Título não disponível no feed local") for case in contact.get("cases",[])]
    h2b_contacts=load_json(BACKEND/"h2b_contatos_auto.json",{}).get("contatos",[])
    manual=load_json(MANUAL_STATE,{"contatos":[]}).get("contatos",[])
    sent={(str(item.get("program","")),str(case)) for item in manual for case in item.get("cases",[])}
    for item in a:
        item["manual_sent"]=("h2a",str(item.get("case",""))) in sent
    for item in b:
        item["manual_sent"]=("h2b",str(item.get("case",""))) in sent
    h2a_contacts += [item for item in manual if item.get("program")=="h2a"]
    h2b_contacts += [item for item in manual if item.get("program")=="h2b"]
    return {"generated_at":date.today().isoformat(),"h2a_date":adate,"h2b_date":bdate,"h2a_error":aerr,"h2a":a,"h2b":b,"h2b_counts":bcounts,"days":daily_history(),"state":state,"h2a_contacts":h2a_contacts,"h2b_contacts":h2b_contacts}

SEND_LOCK=Lock()

class Handler(SimpleHTTPRequestHandler):
    def _json(self,status,data):
        body=json.dumps(data,ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        parsed=urlparse(self.path)
        if parsed.path=="/api/dashboard":
            try: self._json(200,payload())
            except Exception as e: self._json(500,{"error":str(e)})
            return
        if parsed.path=="/api/application-preview":
            params=parse_qs(parsed.query)
            try:
                details=prepare_application((params.get("program") or [""])[0],(params.get("case") or [""])[0])
                self._json(200,details)
            except (ValueError,FileNotFoundError) as e: self._json(400,{"error":str(e)})
            except Exception as e: self._json(500,{"error":str(e)})
            return
        if parsed.path in ("/","/painel"):
            data=PAGE.read_bytes(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data); return
        self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path!="/api/send-application":
            self.send_error(404); return
        origin=self.headers.get("Origin")
        if self.client_address[0] not in ("127.0.0.1","::1") or (origin and origin not in ("http://127.0.0.1:8765","http://localhost:8765")):
            self._json(403,{"error":"Envio permitido somente pelo painel local."}); return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length<=0 or length>16000: raise ValueError("Pedido de envio inválido.")
            request=json.loads(self.rfile.read(length).decode("utf-8"))
            if request.get("confirmed") is not True: raise ValueError("Confirme o envio no painel.")
            with SEND_LOCK:
                record=send_application(request.get("program"),request.get("case"),request.get("body"))
            self._json(200,{"ok":True,"record":record})
        except AlreadySentError as e: self._json(409,{"error":str(e)})
        except (ValueError,FileNotFoundError) as e: self._json(400,{"error":str(e)})
        except Exception as e: self._json(502,{"error":f"Não foi possível concluir o envio: {e}"})

    def log_message(self,*args): pass

if __name__=="__main__":
    print("Painel Nexus local: http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1",8765),Handler).serve_forever()