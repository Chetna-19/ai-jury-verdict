import os,json,hashlib
from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from .db import query,one
from .documents import extract
from .retrieval import index,retrieve
from .graph import EVALUATION_MODES, build
from neo4j import GraphDatabase
import httpx
celery=Celery('jury',broker=os.getenv('BROKER_URL','redis://valkey:6379/0'))
celery.conf.update(task_acks_late=True,worker_prefetch_multiplier=1,task_soft_time_limit=3300,task_time_limit=3600,beat_schedule={'check-laws':{'task':'app.tasks.check_laws','schedule':86400}})
PROGRESS_PHASES=(('analysis','Analysis'),('opinions','Opinions'),('deliberation','Deliberation'),('verdict','Verdict'),('errors','Validation'))
def evaluation_progress(state):
    completed=[label for key,label in PROGRESS_PHASES if key in state]
    current=next((label for key,label in PROGRESS_PHASES if key not in state),'Complete')
    result={key:state[key] for key,_ in PROGRESS_PHASES if key in state}
    return {'phase':current,'completed_phases':completed,'result':result}
def select_jurors(jurors,mode):
    settings=EVALUATION_MODES[mode]
    ordered=sorted(jurors,key=lambda juror:juror['id'])
    if mode=='FAST':
        preferred=('facts','a','b','evidence','challenge')
        by_id={juror['id']:juror for juror in ordered}
        ordered=[by_id[juror_id] for juror_id in preferred if juror_id in by_id]
        ordered.extend(juror for juror in sorted(jurors,key=lambda juror:juror['id']) if juror['id'] not in preferred)
    return ordered[:settings['jurors']]
def model_for_mode(mode):
    default=os.getenv('OLLAMA_MODEL','qwen2.5:3b')
    model_env={'FAST':'OLLAMA_FAST_MODEL','DETAILED':'OLLAMA_DETAILED_MODEL'}.get(mode)
    if not model_env:return default
    return os.getenv(model_env) or default
@celery.task
def process_document(id):
    d=one('SELECT * FROM documents WHERE id=:id',id=id)
    try:
        index('evidence',id,extract(d['path']),{'case_id':d['case_id'],'name':d['name']})
        query("UPDATE documents SET status='INDEXED',error=NULL WHERE id=:id",id=id)
    except Exception as e:
        query("UPDATE documents SET status='FAILED',error=:e WHERE id=:id",id=id,e=type(e).__name__);raise
@celery.task
def process_law(id):
    d=one('SELECT * FROM laws WHERE id=:id',id=id)
    try:
        index('laws',id,d['body'],{'title':d['title'],'url':d['source_url'],'jurisdiction':d['jurisdiction'],'effective_from':str(d['effective_from']),'effective_to':str(d['effective_to'])})
        with GraphDatabase.driver(os.getenv('NEO4J_URL','bolt://neo4j:7687'),auth=('neo4j',os.environ['NEO4J_PASSWORD'])) as driver:
            driver.execute_query('MERGE (l:LawVersion {id:$id}) SET l.title=$title MERGE (j:Jurisdiction {name:$jurisdiction}) MERGE (l)-[:APPLIES_IN]->(j)',id=id,title=d['title'],jurisdiction=d['jurisdiction'])
        query("UPDATE laws SET approved=true,status='INDEXED',error=NULL WHERE id=:id",id=id)
    except Exception as e:
        query("UPDATE laws SET status='FAILED',error=:e WHERE id=:id",id=id,e=type(e).__name__);raise
@celery.task
def evaluate(id):
    job=one('SELECT * FROM jobs WHERE id=:id',id=id)
    if not job or job['status'] in ('COMPLETED','REVIEW_REQUIRED'):return
    query("UPDATE jobs SET status='PROCESSING',error=NULL,progress=CAST(:progress AS jsonb) WHERE id=:id",progress=json.dumps(evaluation_progress({})),id=id)
    try:
        mode=(job.get('mode') or 'STANDARD').upper()
        if mode not in EVALUATION_MODES:raise ValueError(f'Unsupported evaluation mode: {mode}')
        settings=EVALUATION_MODES[mode]
        c=one('SELECT * FROM cases WHERE id=:id',id=job['case_id']); question=c['description']
        laws=query('SELECT id FROM laws WHERE approved AND jurisdiction=:j AND effective_from<=:d AND (effective_to IS NULL OR effective_to>=:d)',j=c['jurisdiction'],d=c['incident_date'])
        docs=query("SELECT id FROM documents WHERE case_id=:id AND status='INDEXED'",id=c['id'])
        enabled_jurors=query('SELECT * FROM jurors WHERE enabled ORDER BY id')
        jurors=select_jurors(enabled_jurors,mode)
        if len(jurors)<settings['jurors']:raise RuntimeError(f'{mode.title()} mode requires {settings["jurors"]} enabled jurors')
        input_state={
            'case':{k:v for k,v in c.items() if k!='owner'},
            'evidence':retrieve('evidence',question,'source',[d['id'] for d in docs],limit=settings['retrieval_limit']),
            'laws':retrieve('laws',question,'source',[d['id'] for d in laws],limit=settings['retrieval_limit']),
            'jurors':jurors,
        }
        state=None
        for state in build(mode=mode,model=model_for_mode(mode)).stream(input_state,stream_mode='values'):
            query('UPDATE jobs SET progress=CAST(:progress AS jsonb) WHERE id=:id',progress=json.dumps(evaluation_progress(state),default=str),id=id)
        if state is None:raise RuntimeError('Evaluation graph returned no state')
        status='REVIEW_REQUIRED' if state['errors'] else 'COMPLETED'
        query('UPDATE jobs SET status=:s,result=CAST(:r AS jsonb),progress=CAST(:p AS jsonb) WHERE id=:id',s=status,r=json.dumps(state,default=str),p=json.dumps(evaluation_progress(state),default=str),id=id)
    except SoftTimeLimitExceeded:
        query("UPDATE jobs SET status='FAILED',error='Evaluation exceeded its 55-minute time limit' WHERE id=:id",id=id)
        raise
    except Exception as e:
        query("UPDATE jobs SET status='FAILED',error=:e WHERE id=:id",id=id,e=f'{type(e).__name__}: {e}'[:500]);raise
@celery.task
def check_laws():
    # Only operator-configured official hosts; no redirects or arbitrary user URLs.
    from urllib.parse import urlparse
    allowed=set(os.getenv('LEGAL_SOURCE_HOSTS','').split(','))-{''}
    for law in query('SELECT * FROM laws WHERE approved'):
        u=urlparse(law['source_url'])
        if u.scheme!='https' or u.hostname not in allowed or u.username or u.password or u.port not in (None,443):continue
        try:
            with httpx.stream('GET',law['source_url'],timeout=15,follow_redirects=False) as r:
                r.raise_for_status(); h=hashlib.sha256(); size=0
                for chunk in r.iter_bytes():
                    size+=len(chunk)
                    if size>10_000_000:raise ValueError('Too large')
                    h.update(chunk)
            query('UPDATE laws SET checked_at=now(),source_digest=:digest,change_detected=:changed,error=NULL WHERE id=:id',digest=h.hexdigest(),changed=law['change_detected'] or bool(law['source_digest'] and h.hexdigest()!=law['source_digest']),id=law['id'])
        except Exception as e:query("UPDATE laws SET error=:e WHERE id=:id",id=law['id'],e=type(e).__name__)
