import os,hashlib,json,io,shutil
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal
from fastapi import FastAPI,Depends,HTTPException,UploadFile,File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse,StreamingResponse
from pydantic import BaseModel,Field
from sqlalchemy import text
from .db import engine,init,query,one,uid
from .tasks import process_document,process_law,evaluate,check_laws
from .graph import EVALUATION_MODES
@asynccontextmanager
async def lifespan(app):
    init();yield
app=FastAPI(title='AI Jury',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=[os.getenv('FRONTEND_ORIGIN','http://localhost:5173')],allow_methods=['*'],allow_headers=['*'])
def owned(id):
    c=one('SELECT * FROM cases WHERE id=:id',id=id)
    if not c:raise HTTPException(404,'Case not found')
    return c
def job_owned(id):
    j=one('SELECT * FROM jobs WHERE id=:id',id=id)
    if not j:raise HTTPException(404,'Job not found')
    owned(j['case_id']);return j
class Case(BaseModel):
    title:str=Field(min_length=1,max_length=200);description:str=Field(min_length=1,max_length=20000);jurisdiction:str;incident_date:date;category:str="General"
class CaseClone(Case):
    excluded_document_ids:list[str]=Field(default_factory=list)
class Law(BaseModel):
    title:str;jurisdiction:str;source_url:str;effective_from:date;effective_to:date|None=None;body:str=Field(min_length=1,max_length=1000000);digest:str=Field(default="",pattern="^([a-f0-9]{64})?$")
class Juror(BaseModel):
    name:str;instructions:str;enabled:bool=True
class EvaluationRequest(BaseModel):
    mode:Literal['FAST','STANDARD','DETAILED']='STANDARD'
@app.get('/api/health')
def health():query('SELECT 1');return {'status':'ok'}
@app.get('/api/cases')
def cases():return query('SELECT * FROM cases ORDER BY created_at DESC')
@app.post('/api/cases')
def create(c:Case):
    id=uid();query('INSERT INTO cases(id,owner,title,description,jurisdiction,incident_date,category) VALUES(:id,:owner,:title,:description,:jurisdiction,:incident_date,:category)',id=id,owner='local',**c.model_dump());return {'id':id}
@app.post('/api/cases/{id}/clone')
def clone_case(id:str,c:CaseClone):
    owned(id)
    source_documents=query('SELECT id,name,path FROM documents WHERE case_id=:id',id=id)
    source_ids={document['id'] for document in source_documents}
    excluded=set(c.excluded_document_ids)
    if not excluded.issubset(source_ids):raise HTTPException(400,'Unknown evidence selected for removal')
    id_new=uid();copied_documents=[];copied_paths=[]
    try:
        for document in source_documents:
            if document['id'] in excluded:continue
            source=Path(document['path'])
            if not source.is_file():raise HTTPException(409,f'Evidence file is unavailable: {document["name"]}')
            document_id=uid();destination=Path(os.getenv('DATA_DIR','/data'))/f'{document_id}{source.suffix.lower()}'
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,destination);copied_paths.append(destination)
            copied_documents.append({'id':document_id,'name':document['name'],'path':str(destination)})
        case_values=c.model_dump(exclude={'excluded_document_ids'})
        with engine.begin() as connection:
            connection.execute(
                text('INSERT INTO cases(id,owner,title,description,jurisdiction,incident_date,category) VALUES(:id,:owner,:title,:description,:jurisdiction,:incident_date,:category)'),
                {'id':id_new,'owner':'local',**case_values},
            )
            for document in copied_documents:
                connection.execute(
                    text("INSERT INTO documents(id,case_id,name,path,status,error) VALUES(:id,:case_id,:name,:path,'PENDING',NULL)"),
                    {'id':document['id'],'case_id':id_new,'name':document['name'],'path':document['path']},
                )
    except Exception:
        for path in copied_paths:path.unlink(missing_ok=True)
        raise
    for document in copied_documents:
        try:process_document.delay(document['id'])
        except Exception as error:query("UPDATE documents SET status='FAILED',error=:error WHERE id=:id",error=type(error).__name__,id=document['id'])
    return {'id':id_new}
@app.post('/api/cases/{id}/save')
def save_case(id:str,c:CaseClone):
    owned(id)
    documents=query('SELECT id FROM documents WHERE case_id=:id',id=id)
    document_ids={document['id'] for document in documents}
    if not set(c.excluded_document_ids).issubset(document_ids):
        raise HTTPException(400,'Unknown evidence selected for removal')
    if one('SELECT id FROM jobs WHERE case_id=:id LIMIT 1',id=id):
        return {'id':clone_case(id,c)['id'],'created_new_case':True}
    values=c.model_dump(exclude={'excluded_document_ids'})
    query('UPDATE cases SET title=:title,description=:description,jurisdiction=:jurisdiction,incident_date=:incident_date,category=:category WHERE id=:id',id=id,**values)
    return {'id':id,'created_new_case':False}
@app.get('/api/cases/{id}')
def case(id:str):return owned(id)
@app.get('/api/cases/{id}/documents')
def docs(id:str):
    owned(id);return query('SELECT id,name,status,error FROM documents WHERE case_id=:id',id=id)
@app.get('/api/documents/{id}/file')
def view_document(id:str):
    document=one('SELECT name,path FROM documents WHERE id=:id',id=id)
    if not document:raise HTTPException(404,'Evidence not found')
    path=Path(document['path'])
    if not path.is_file():raise HTTPException(404,'Evidence file not found')
    return FileResponse(path,filename=document['name'],content_disposition_type='inline')
@app.delete('/api/documents/{id}')
def delete_document(id:str):
    document=one('SELECT path,case_id FROM documents WHERE id=:id',id=id)
    if not document:raise HTTPException(404,'Evidence not found')
    if one('SELECT id FROM jobs WHERE case_id=:id LIMIT 1',id=document['case_id']):
        raise HTTPException(409,'Evidence on a case with evaluation history can only be removed when saving a new case')
    from .retrieval import delete_points
    delete_points('evidence','source',id)
    Path(document['path']).unlink(missing_ok=True)
    query('DELETE FROM documents WHERE id=:id',id=id)
    return {'id':id}
@app.post('/api/cases/{id}/documents')
async def upload(id:str,file:UploadFile=File(...)):
    owned(id)
    if one('SELECT id FROM jobs WHERE case_id=:id LIMIT 1',id=id):
        raise HTTPException(409,'Evidence on a case with evaluation history can only be changed on a new case')
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in {'.pdf','.docx','.txt','.png','.jpg','.jpeg'}:raise HTTPException(415,'Unsupported file')
    data=await file.read(20_000_001)
    if not data or len(data)>20_000_000:raise HTTPException(413,'Empty or oversized file')
    doc=uid();path=Path(os.getenv('DATA_DIR','/data'))/f'{doc}{suffix}';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    query('INSERT INTO documents(id,case_id,name,path) VALUES(:id,:c,:n,:p)',id=doc,c=id,n=Path(file.filename).name,p=str(path))
    try:process_document.delay(doc)
    except Exception:query("UPDATE documents SET status='FAILED',error='Queue unavailable' WHERE id=:id",id=doc);raise HTTPException(503,'Queue unavailable')
    return {'id':doc}
@app.post('/api/cases/{id}/jobs')
def start(id:str,request:EvaluationRequest=EvaluationRequest()):
    owned(id)
    if one("SELECT id FROM documents WHERE case_id=:id AND status!='INDEXED'",id=id):raise HTTPException(409,'Evidence not ready')
    juror_count=one('SELECT count(*) AS total FROM jurors WHERE enabled')['total']
    required=EVALUATION_MODES[request.mode]['jurors']
    if juror_count<required:raise HTTPException(409,f'{request.mode.title()} mode requires {required} enabled jurors')
    j=uid();query('INSERT INTO jobs(id,case_id,mode) VALUES(:id,:c,:mode)',id=j,c=id,mode=request.mode)
    try:evaluate.delay(j)
    except Exception:query("UPDATE jobs SET status='FAILED',error='Queue unavailable' WHERE id=:id",id=j);raise HTTPException(503,'Queue unavailable')
    return {'id':j}
@app.get('/api/cases/{id}/jobs')
def jobs(id:str):
    owned(id);return query('SELECT id,status,error,created_at,mode FROM jobs WHERE case_id=:id ORDER BY created_at DESC',id=id)
@app.get('/api/jobs/{id}')
def job(id:str):return job_owned(id)
@app.delete('/api/jobs/{id}')
def delete_job(id:str):
    job_owned(id)
    query('DELETE FROM jobs WHERE id=:id',id=id)
    return {'id':id}
@app.get('/api/jobs/{id}/pdf')
def pdf(id:str):
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from xml.sax.saxutils import escape
    j=job_owned(id)
    if not j['result']:raise HTTPException(409,'Report unavailable')
    b=io.BytesIO();styles=getSampleStyleSheet();parts=[Paragraph('AI Jury – nonbinding analysis',styles['Title']),Paragraph(j['status'],styles['Heading2'])]
    for line in json.dumps(j['result'],indent=2,ensure_ascii=False).splitlines():parts.append(Paragraph(escape(line),styles['BodyText']))
    SimpleDocTemplate(b).build(parts);b.seek(0);return StreamingResponse(b,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename=verdict.pdf'})
@app.get('/api/laws')
def laws():return query('SELECT id,title,jurisdiction,source_url,effective_from,effective_to,approved,checked_at,change_detected, status, error, source_digest FROM laws ORDER BY effective_from DESC')
@app.post('/api/admin/laws')
def law(l:Law):
    if l.effective_to and l.effective_to<l.effective_from:raise HTTPException(422,'Invalid dates')
    if not l.digest: l.digest=hashlib.sha256(l.body.encode()).hexdigest()
    id=uid();query('INSERT INTO laws(id,title,jurisdiction,source_url,effective_from,effective_to,body,digest) VALUES(:id,:title,:jurisdiction,:source_url,:effective_from,:effective_to,:body,:digest)',id=id,**l.model_dump());return {'id':id}
@app.post('/api/admin/laws/{id}/approve')
def approve(id:str):
    if not one('SELECT id FROM laws WHERE id=:id',id=id):raise HTTPException(404,'Law not found')
    query("UPDATE laws SET status='PENDING',error=NULL WHERE id=:id",id=id)
    try:process_law.delay(id)
    except Exception:query("UPDATE laws SET status='FAILED',error='Queue unavailable' WHERE id=:id",id=id);raise HTTPException(503,'Queue unavailable')
    return {'queued':True}
@app.post('/api/admin/laws/check')
def check():
    try:check_laws.delay()
    except Exception:raise HTTPException(503,'Queue unavailable')
    return {'queued':True}
@app.get('/api/jurors')
def jurors():return query('SELECT * FROM jurors ORDER BY id')
@app.put('/api/admin/jurors/{id}')
def juror(id:str,j:Juror):
    query('INSERT INTO jurors(id,name,instructions,enabled) VALUES(:id,:name,:instructions,:enabled) ON CONFLICT(id) DO UPDATE SET name=excluded.name,instructions=excluded.instructions,enabled=excluded.enabled',id=id,**j.model_dump());return {'id':id}

@app.put('/api/cases/{id}')
def update_case(id:str,c:Case):
    owned(id)
    if one('SELECT id FROM jobs WHERE case_id=:id LIMIT 1',id=id):
        raise HTTPException(409,'Cases with evaluation history must be saved as a new case')
    query('UPDATE cases SET title=:title,description=:description,jurisdiction=:jurisdiction,incident_date=:incident_date,category=:category WHERE id=:id',id=id,**c.model_dump())
    return {'id':id}
@app.delete('/api/cases/{id}')
def delete_case(id:str):
    owned(id)
    documents=query('SELECT path FROM documents WHERE case_id=:id',id=id)
    from .retrieval import delete_points
    delete_points('evidence','case_id',id)
    for document in documents:
        Path(document['path']).unlink(missing_ok=True)
    with engine.begin() as connection:
        connection.execute(text('DELETE FROM jobs WHERE case_id=:id'),{'id':id})
        connection.execute(text('DELETE FROM documents WHERE case_id=:id'),{'id':id})
        connection.execute(text('DELETE FROM cases WHERE id=:id'),{'id':id})
    return {'id':id}
@app.post('/api/documents/{id}/retry')
def retry_document(id:str):
    document=one("SELECT id,case_id FROM documents WHERE id=:id AND status='FAILED'",id=id)
    if not document:raise HTTPException(409,'Only failed documents can be retried')
    if one('SELECT id FROM jobs WHERE case_id=:id LIMIT 1',id=document['case_id']):
        raise HTTPException(409,'Evidence on a case with evaluation history can only be retried on a new case')
    query("UPDATE documents SET status='PENDING',error=NULL WHERE id=:id",id=id)
    try:process_document.delay(id)
    except Exception:query("UPDATE documents SET status='FAILED',error='Queue unavailable' WHERE id=:id",id=id);raise HTTPException(503,'Queue unavailable')
    return {'id':id}
@app.get('/api/dashboard')
def dashboard():
    return {'cases':one('SELECT count(*) AS total FROM cases')['total'],'jobs':query('SELECT status,count(*) AS total FROM jobs GROUP BY status'),'documents':query('SELECT status,count(*) AS total FROM documents GROUP BY status')}
@app.get('/api/jobs/{id}/json')
def export_json(id:str):
    from fastapi.responses import JSONResponse
    j=job_owned(id)
    if not j['result']:raise HTTPException(409,'Report unavailable')
    return JSONResponse(j['result'],headers={'Content-Disposition':'attachment; filename=verdict.json'})
