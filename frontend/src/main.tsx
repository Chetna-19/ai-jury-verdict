import React,{useEffect,useState} from 'react';
import{createRoot}from'react-dom/client';
import './style.css';

const base=import.meta.env.VITE_API_URL||'http://localhost:8000/api';
const evaluationTabs=['analysis','opinions','deliberation','verdict','errors','evidence','laws'];
async function api(path:string,method='GET',body?:unknown){
  const r=await fetch(base+path,{method,headers:{...(body instanceof FormData?{}:{'Content-Type':'application/json'})},body:body instanceof FormData?body:body===undefined?undefined:JSON.stringify(body)});
  if(!r.ok)throw Error(await r.text());
  return r.json();
}
function label(value:string){return value.replace(/_/g,' ').replace(/\b\w/g,char=>char.toUpperCase())}
function ValueView({value,showRefs=false}: {value:any;showRefs?:boolean}){
  if(value===null||value===undefined||value==='')return <p className="muted">No information provided.</p>;
  if(typeof value==='string'||typeof value==='number'||typeof value==='boolean')return <p className="value-text">{String(value)}</p>;
  if(Array.isArray(value))return value.length?<div className="value-list">{value.map((item,index)=><div className="value-card" key={index}><ValueView value={item} showRefs={showRefs}/></div>)}</div>:<p className="muted">None recorded.</p>;
  if(typeof value==='object'){
    const entries=Object.entries(value).filter(([key])=>showRefs||!['ref','refs','source','case_id'].includes(key.toLowerCase()));
    return entries.length?<div className="detail-grid">{entries.map(([key,item])=><div className="detail-item" key={key}><div className="detail-label">{label(key)}</div><div className="detail-value"><ValueView value={item} showRefs={showRefs}/></div></div>)}</div>:<p className="muted">No information provided.</p>;
  }
  return <p className="value-text">{String(value)}</p>;
}
function Evaluation({report,onDelete}: {report:any;onDelete:(report:any)=>void}){
  const [tab,setTab]=useState('verdict'),[showJson,setShowJson]=useState(false),[showRefs,setShowRefs]=useState(false);
  const result=report.result||report.progress?.result;
  const availableTabs=evaluationTabs.filter(item=>result&&Object.prototype.hasOwnProperty.call(result,item));
  const completedPhases=report.progress?.completed_phases||[];
  const reportStatus=String(report.status||'').toUpperCase();
  const progressMessage=report.error
    ? `Evaluation stopped before completion: ${report.error}. Completed sections remain available below.`
    : reportStatus==='FAILED'
      ? 'Evaluation could not be completed. Any finished sections remain available below.'
      : `Evaluation in progress: ${completedPhases.length} of 5 phases complete.${report.progress?.phase&&report.progress.phase!=='Complete'?` Current phase: ${report.progress.phase}.`:''} Completed sections appear below as they become available.`;
  useEffect(()=>{
    if(availableTabs.length&&!availableTabs.includes(tab))setTab(availableTabs[0]);
  },[report.id,availableTabs.join(','),tab]);
  const downloadPdf=async()=>{
    const response=await fetch(`${base}/jobs/${report.id}/pdf`);
    if(!response.ok)throw Error(await response.text());
    const url=URL.createObjectURL(await response.blob());
    const link=document.createElement('a');link.href=url;link.download=`evaluation-${report.id}.pdf`;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  return <section className="evaluation-panel">
    <div className="evaluation-heading">
      <div><p className="eyebrow">JURY REPORT</p><h2>Evaluation results</h2><p className="muted">Review each part of the nonbinding analysis.</p></div>
      <div className="evaluation-heading-actions"><span className={`status-badge status-${String(report.status).toLowerCase()}`}>{label(report.status||'Unknown')}</span><button type="button" className="button-danger" onClick={()=>onDelete(report)}>Delete evaluation</button></div>
    </div>
    {!report.result&&<div className="report-pending" role="status"><span className="status-dot"/><div><p>{progressMessage}</p><progress className="evaluation-progress" aria-label="Evaluation phases complete" max={5} value={Math.min(completedPhases.length,5)}/></div></div>}
    {report.result&&<>
      <div className="report-actions">
        <button className="button-secondary" onClick={()=>setShowJson(!showJson)}>{showJson?'View report':'View JSON'}</button>
        {!showJson&&<button className="button-secondary" title="Reveal internal IDs linking findings with evidence and law sources" aria-pressed={showRefs} onClick={()=>setShowRefs(!showRefs)}>{showRefs?'Hide linking IDs':'Show linking IDs'}</button>}
        <a className="button-link button-secondary" href={`${base}/jobs/${report.id}/json`} download={`evaluation-${report.id}.json`}>Download JSON</a>
        <button className="button-primary" onClick={()=>runDownload(downloadPdf)}>Export PDF</button>
      </div>
    </>}
    {showJson&&report.result?<pre className="json-view">{JSON.stringify(report.result,null,2)}</pre>:availableTabs.length>0&&<>
      <div className="report-tabs" role="tablist" aria-label="Evaluation sections">
        {availableTabs.map(item=><button type="button" role="tab" aria-selected={tab===item} className={tab===item?'report-tab active':'report-tab'} key={item} onClick={()=>setTab(item)}>{label(item)}</button>)}
      </div>
      <div className="report-content" role="tabpanel">
        <h3>{label(tab)}</h3>
        <ValueView value={result[tab]} showRefs={showRefs}/>
      </div>
    </>}
  </section>;
}
async function runDownload(action:()=>Promise<void>){try{await action()}catch(error){window.alert(String(error))}}

function App(){
  const [cases,S]=useState<any[]>([]),[id,I]=useState(''),[docs,D]=useState<any[]>([]),[jobs,J]=useState<any[]>([]),[report,R]=useState<any>(null),[error,E]=useState(''),[page,P]=useState('Create case'),[laws,L]=useState<any[]>([]),[jurors,U]=useState<any[]>([]),[stats,T]=useState<any>(null),[editing,setEditing]=useState(false),[excludedEvidence,setExcludedEvidence]=useState<string[]>([]),[stagedEvidence,setStagedEvidence]=useState<File[]>([]),[startingEvaluation,setStartingEvaluation]=useState(false),[evaluationMode,setEvaluationMode]=useState('STANDARD'),[showEvidenceUpload,setShowEvidenceUpload]=useState(false),[savingCase,setSavingCase]=useState(false);
  const admin=true;
  const run=async(f:()=>Promise<void>)=>{try{E('');await f()}catch(e){E(String(e))}};
  const refresh=async()=>{
    S(await api('/cases'));
    T(await api('/dashboard'));
    if(id){D(await api(`/cases/${id}/documents`));J(await api(`/cases/${id}/jobs`))}
  };
  useEffect(()=>{
    run(refresh);
    const timer=setInterval(()=>run(async()=>{await refresh();if(page==='Legal knowledge')L(await api('/laws'))}),5000);
    return()=>clearInterval(timer)
  },[id,page]);
  useEffect(()=>{
    const status=String(report?.status||'').toUpperCase();
    if(page!=='Evaluation'||!report||report.result||status==='FAILED')return;
    const timer=setInterval(()=>run(async()=>R(await api(`/jobs/${report.id}`))),5000);
    return()=>clearInterval(timer);
  },[page,report?.id,report?.result,report?.status]);
  const form=(e:React.FormEvent<HTMLFormElement>)=>{e.preventDefault();return Object.fromEntries(new FormData(e.currentTarget))};
  const showReport=async(jobId:string)=>{R(await api(`/jobs/${jobId}`));P('Evaluation')};
  const openCase=async(c:any,edit=false)=>{
    const [documents,evaluations]=await Promise.all([api(`/cases/${c.id}/documents`),api(`/cases/${c.id}/jobs`)]);
    I(c.id);D(documents);J(evaluations);R(null);setEditing(edit);setExcludedEvidence([]);setStagedEvidence([]);setShowEvidenceUpload(false);P('Case workspace');window.scrollTo({top:0,behavior:'smooth'});
  };
  const removeEvaluation=async(job:any)=>{
    if(!window.confirm(`Delete this evaluation from case history? This cannot be undone. If it is still processing, processing may continue but its result will not be kept.`))return;
    await api(`/jobs/${job.id}`,'DELETE');
    if(report?.id===job.id){R(null);P('Case workspace')}
    J(await api(`/cases/${id}/jobs`));T(await api('/dashboard'));
  };
  const removeEvidence=async(document:any)=>{
    if(editing||jobs.length){
      if(!editing)setEditing(true);
      setExcludedEvidence(current=>current.includes(document.id)?current.filter(documentId=>documentId!==document.id):[...current,document.id]);
      return;
    }
    if(!window.confirm(`Delete evidence "${document.name}" from this case? This cannot be undone.`))return;
    await api(`/documents/${document.id}`,'DELETE');
    D(await api(`/cases/${id}/documents`));T(await api('/dashboard'));
  };
  const persistCase=async(values:any)=>{
    const changedFields=['title','description','jurisdiction','incident_date','category'].some(field=>String(values[field]??'')!==String(selectedCase?.[field]??''));
    if(!changedFields&&!excludedEvidence.length&&!stagedEvidence.length){setEditing(false);return}
    const excludedIds=[...excludedEvidence],stagedFiles=[...stagedEvidence];
    const result=await api(`/cases/${id}/save`,'POST',{...values,excluded_document_ids:excludedIds});
    const failedEvidenceIds:string[]=[],failedUploads:File[]=[],failures:string[]=[];
    if(!result.created_new_case){
      for(const documentId of excludedIds){
        try{await api(`/documents/${documentId}`,'DELETE')}
        catch(error){failedEvidenceIds.push(documentId);failures.push(`Delete evidence ${docs.find(document=>document.id===documentId)?.name||documentId}: ${String(error)}`)}
      }
    }
    for(const file of stagedFiles){
      const upload=new FormData();upload.append('file',file);
      try{await api(`/cases/${result.id}/documents`,'POST',upload)}
      catch(error){failedUploads.push(file);failures.push(`Upload ${file.name}: ${String(error)}`)}
    }
    if(result.created_new_case){
      I(result.id);R(null);setEditing(false);setExcludedEvidence([]);setStagedEvidence([]);setShowEvidenceUpload(false);P('Case workspace');window.scrollTo({top:0,behavior:'smooth'});
    }else{
      setExcludedEvidence(failedEvidenceIds);setStagedEvidence(failedUploads);setEditing(failures.length>0);setShowEvidenceUpload(false);
      if(!failures.length){setExcludedEvidence([]);setStagedEvidence([])}
    }
    const [updatedCases,updatedDocs,updatedJobs,dashboard]=await Promise.all([api('/cases'),api(`/cases/${result.id}/documents`),api(`/cases/${result.id}/jobs`),api('/dashboard')]);
    S(updatedCases);I(result.id);D(updatedDocs);J(updatedJobs);T(dashboard);
    if(failures.length){
      const prefix=result.created_new_case?'New case created, but some staged evidence changes failed':'Case details were saved, but some evidence changes failed';
      throw Error(`${prefix}: ${failures.join('; ')}`);
    }
  };
  const saveCase=async(values:any)=>{
    setSavingCase(true);
    try{await persistCase(values)}
    finally{setSavingCase(false)}
  };
  const toggleEvidenceUpload=()=>{
    if(editing){
      setShowEvidenceUpload(!showEvidenceUpload);
      return;
    }
    setEditing(true);
    setShowEvidenceUpload(true);
    window.requestAnimationFrame(()=>{
      document.getElementById('evidence-section')?.scrollIntoView({behavior:'smooth',block:'start'});
      document.getElementById('evidence-upload-input')?.focus({preventScroll:true});
    });
  };
  const handleEvidenceUpload=(event:React.FormEvent<HTMLFormElement>)=>{
    event.preventDefault();
    const formElement=event.currentTarget;
    const file=new FormData(formElement).get('file');
    if(!(file instanceof File)||!file.size)return;
    const extension=file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
    if(!['.pdf','.docx','.txt','.png','.jpg','.jpeg'].includes(extension)){
      E('Unsupported file type. Upload a PDF, DOCX, TXT, PNG, JPG, or JPEG file.');
      return;
    }
    if(file.size>20_000_000){
      E('Evidence files must be 20 MB or smaller.');
      return;
    }
    setStagedEvidence(current=>[...current,file]);
    setShowEvidenceUpload(false);
    formElement.reset();
  };
  const startEvaluation=async()=>{
    setStartingEvaluation(true);
    try{
      const created=await api(`/cases/${id}/jobs`,'POST',{mode:evaluationMode});
      J(current=>[{id:created.id,status:'PENDING',mode:evaluationMode,created_at:new Date().toISOString()},...current.filter(job=>job.id!==created.id)]);
      await refresh();
    }finally{setStartingEvaluation(false)}
  };
  const removeCase=async(c:any)=>{
    if(!window.confirm(`Delete "${c.title}" and all its evidence and evaluations? This cannot be undone.`))return;
    await api(`/cases/${c.id}`,'DELETE');
    if(id===c.id){I('');D([]);J([]);R(null)}
    S(await api('/cases'));T(await api('/dashboard'));
  };
  const selectedCase=cases.find(c=>c.id===id);
  const navItems=['Dashboard','Create case','All cases','Legal knowledge','Jurors'];
  const navigationPage=page==='Case workspace'||page==='Evaluation'?'All cases':page;
  const countRows=(rows:any[])=>(rows||[]).reduce((sum:number,row:any)=>sum+Number(row.total),0);
  const countStatus=(rows:any[],status:string)=>Number((rows||[]).find((row:any)=>row.status===status)?.total||0);
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">AJ</div><div><strong>AI Jury</strong><span>CASE WORKSPACE</span></div></div>
      <p className="sidebar-caption">WORKSPACE</p>
      <nav className="side-nav" aria-label="Main navigation">
        {navItems.map((item,index)=><button type="button" key={item} className={navigationPage===item?'nav-item active':'nav-item'} onClick={()=>{P(item);run(async()=>{if(item==='Legal knowledge')L(await api('/laws'));if(item==='Jurors')U(await api('/jurors'))})}}><span className="nav-index">0{index+1}</span><span>{item}</span></button>)}
      </nav>
      <div className="sidebar-note"><span className="status-dot"/><div><strong>Local workspace</strong><small>Private to this machine</small></div></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div><p className="eyebrow">LEGAL DECISION SUPPORT</p><h1>{page==='Evaluation'?'Evaluation report':page==='Case workspace'?'Case workspace':page}</h1></div><span className="nonbinding">Nonbinding analysis</span></header>
      <main className="content">
        {error&&<aside className="error-banner" role="alert"><strong>Something went wrong</strong><span>{error}</span><button type="button" onClick={()=>E('')} aria-label="Dismiss error">×</button></aside>}
        {page==='Dashboard'&&<>
          <section className="welcome-panel"><div><p className="eyebrow">WORKSPACE DASHBOARD</p><h2>Case activity at a glance</h2><p className="muted">Monitor cases, evidence, and evaluation progress across your workspace.</p></div></section>
          <section className="stats-row metric-grid">
            <div className="stat-card"><span>Total cases</span><strong>{stats?.cases??cases.length}</strong></div>
            <div className="stat-card"><span>Evidence files</span><strong>{countRows(stats?.documents)}</strong></div>
            <div className="stat-card"><span>Evaluations</span><strong>{countRows(stats?.jobs)}</strong></div>
            <div className="stat-card"><span>Reports ready</span><strong>{countStatus(stats?.jobs,'COMPLETED')+countStatus(stats?.jobs,'REVIEW_REQUIRED')}</strong></div>
          </section>
          <section className="status-overview">
            <div className="status-group"><p className="eyebrow">EVALUATIONS</p><h3>Evaluation status</h3>{stats?.jobs?.length?stats.jobs.map((item:any)=><div className="breakdown-row" key={item.status}><span className={`status-badge status-${String(item.status).toLowerCase()}`}>{label(item.status)}</span><strong>{item.total}</strong></div>):<p className="muted">No evaluations yet.</p>}</div>
            <div className="status-group"><p className="eyebrow">DOCUMENTS</p><h3>Evidence status</h3>{stats?.documents?.length?stats.documents.map((item:any)=><div className="breakdown-row" key={item.status}><span className={`status-badge status-${String(item.status).toLowerCase()}`}>{label(item.status)}</span><strong>{item.total}</strong></div>):<p className="muted">No evidence uploaded yet.</p>}</div>
          </section>
        </>}
        {page==='Create case'&&<section>
          <div className="section-heading"><div><p className="eyebrow">NEW WORKSPACE</p><h2>Create a case</h2><p className="muted">Enter the case details to open its dedicated workspace.</p></div></div>
          <form className="case-form" onSubmit={e=>{const values=form(e);run(async()=>{const result=await api('/cases','POST',values);S(await api('/cases'));await openCase(result)})}}>
            <label>Case title<input name="title" placeholder="e.g. Contract dispute" required/></label>
            <label>Category<input name="category" placeholder="General" defaultValue="General"/></label>
            <label className="field-wide">Case description<textarea name="description" placeholder="Summarize the claims and relevant details" required/></label>
            <label>Jurisdiction<input name="jurisdiction" placeholder="Use the exact legal corpus label" required/></label>
            <label>Incident date<input name="incident_date" type="date" required/></label>
            <div className="form-actions"><button className="button-primary">Create case</button></div>
          </form>
        </section>}
        {page==='Case workspace'&&selectedCase&&<section className="case-detail">
          <div className="section-heading"><div><p className="eyebrow">CASE WORKSPACE</p><h2>{selectedCase.title}</h2><p className="muted">{selectedCase.jurisdiction} · {selectedCase.category} · Incident date: {selectedCase.incident_date}</p></div><div className="case-row-actions"><button type="button" className="button-secondary" disabled={savingCase} onClick={()=>{setEditing(!editing);setExcludedEvidence([]);setStagedEvidence([]);setShowEvidenceUpload(false)}}>{editing?'Cancel':'Edit case'}</button><button type="button" className="button-secondary" onClick={()=>P('All cases')}>Back</button></div></div>
          {!editing&&<div className="case-summary"><p className="eyebrow">CASE DETAILS</p><p>{selectedCase.description}</p></div>}
          {editing&&<form id="edit-case-form" className="case-form edit-case-form" onSubmit={e=>{const values=form(e);run(()=>saveCase(values))}}><p className="field-wide muted">{jobs.length?'This case has evaluation history. Saving changes creates a new case and leaves this case unchanged.':'This case has no evaluation history. Saving changes updates this case.'}</p>{['title','category','jurisdiction','incident_date'].map(name=><label key={name}>{label(name)}<input name={name} type={name==='incident_date'?'date':'text'} defaultValue={selectedCase[name]} required/></label>)}<label className="field-wide">Description<textarea name="description" defaultValue={selectedCase.description} required/></label></form>}
          <div className="section-heading subheading" id="evidence-section"><div><p className="eyebrow">DOCUMENTS</p><h3>Evidence</h3></div><button type="button" className="button-secondary" disabled={savingCase} onClick={toggleEvidenceUpload}>{showEvidenceUpload?'Close':'Upload evidence'}</button></div>
          {editing&&<p className="muted evidence-edit-note">{jobs.length?'Evidence changes will go to a new case; the original evidence stays unchanged.':'Evidence changes will be saved to this case.'}</p>}
          {showEvidenceUpload&&<form className="upload-form" onSubmit={handleEvidenceUpload}><input id="evidence-upload-input" aria-label="Evidence file" name="file" type="file" accept=".pdf,.docx,.txt,.png,.jpg,.jpeg" required/><button className="button-secondary" disabled={savingCase}>Upload</button></form>}
          {stagedEvidence.map((file,index)=><div className="document-row staged-document" key={`${file.name}-${index}`}><span className="document-icon">NEW</span><div><strong>{file.name}</strong><small>{jobs.length?'Will be copied to a new case':'Will be added when you save'}</small></div><button type="button" className="button-secondary" onClick={()=>setStagedEvidence(current=>current.filter((_,fileIndex)=>fileIndex!==index))}>Remove</button></div>)}
          {docs.length?docs.map(doc=>{const excluded=excludedEvidence.includes(doc.id);const actionLabel=editing?(excluded?'Keep evidence':'Mark evidence for deletion'):jobs.length?'Remove from new case':'Delete evidence';return <div className={`document-row${excluded?' document-excluded':''}`} key={doc.id}><span className="document-icon">FILE</span><div><strong>{doc.name}</strong><small>{excluded?(jobs.length?'Will remain only on the original case':'Marked for deletion'):doc.error||doc.status}</small></div><a className="button-secondary" href={`${base}/documents/${doc.id}/file`} target="_blank" rel="noreferrer">View</a>{doc.status==='FAILED'&&!editing&&!jobs.length&&<button type="button" className="button-secondary" onClick={()=>run(async()=>{await api(`/documents/${doc.id}/retry`,'POST');await refresh()})}>Retry</button>}<button type="button" className={`icon-button ${excluded?'button-secondary':'button-danger'}`} title={actionLabel} aria-label={actionLabel} onClick={()=>run(()=>removeEvidence(doc))}><span aria-hidden="true">{excluded?'↩':'🗑'}</span></button></div>}):!stagedEvidence.length?<p className="muted">No evidence uploaded yet.</p>:null}
          {editing&&<div className="form-actions evidence-save-actions"><button type="submit" form="edit-case-form" className="button-primary" disabled={savingCase}>{savingCase?'Saving...':jobs.length?'Save as new case':'Save Changes'}</button></div>}
          <div className="section-heading subheading"><div><p className="eyebrow">ANALYSIS</p><h3>Evaluations</h3></div>{!editing&&<div className="evaluation-actions"><label className="evaluation-mode">Mode<select value={evaluationMode} onChange={event=>setEvaluationMode(event.target.value)}><option value="FAST">Fast · 3 jurors</option><option value="STANDARD">Standard · 5 jurors</option><option value="DETAILED">Detailed · reconsideration</option></select></label><button type="button" className="button-primary" disabled={startingEvaluation} onClick={()=>run(startEvaluation)}>{startingEvaluation?'Submitting...':'Start evaluation'}</button></div>}</div>
          {jobs.length?jobs.map(job=><div className="job-row" key={job.id}><div><span className={`status-badge status-${String(job.status).toLowerCase()}`}>{label(job.status)}</span><small>{label(job.mode||'STANDARD')} · {job.created_at?`Evaluated ${new Date(job.created_at).toLocaleString()}`:`Evaluation ${job.id.slice(0,8)}`}</small>{job.error&&<small className="error-text">{job.error}</small>}</div><div className="job-row-actions"><button className="button-secondary" onClick={()=>run(()=>showReport(job.id))}>View full evaluation</button></div></div>):<p className="muted">No evaluations have been run for this case.</p>}
        </section>}
        {page==='Case workspace'&&!selectedCase&&<section><h2>No case selected</h2><p className="muted">Choose a case from the case register to open its workspace.</p><button className="button-primary" onClick={()=>P('All cases')}>Go to all cases</button></section>}
        {page==='Evaluation'&&report&&<div className="evaluation-page">
          <button className="back-link" onClick={()=>P('Case workspace')}>← Back to case</button>
          <section className="evaluation-case-card"><p className="eyebrow">REPORT FOR CASE</p><h2>{selectedCase?.title||'Case evaluation'}</h2>{selectedCase&&<p className="muted">{selectedCase.jurisdiction} · {selectedCase.category} · Incident date: {selectedCase.incident_date}</p>}</section>
          <Evaluation key={report.id} report={report} onDelete={job=>run(()=>removeEvaluation(job))}/>
        </div>}
        {page==='All cases'&&<section>
          <div className="section-heading"><div><p className="eyebrow">CASE REGISTER</p><h2>All cases</h2><p className="muted">Browse, open, or remove a case from this workspace.</p></div><span className="case-count compact"><strong>{cases.length}</strong><span>Total</span></span></div>
          {!cases.length&&<div className="empty-state"><p>No cases yet. Use Create case in the navigation to add one.</p></div>}
          {cases.map(c=><article className="case-row" key={c.id}><button type="button" className="case-row-open" onClick={()=>run(()=>openCase(c))}><div className="case-avatar">{(c.title||'C').slice(0,1).toUpperCase()}</div><div className="case-row-copy"><span className="case-row-title">{c.title}</span><small>{c.jurisdiction} · {c.category} · Incident date: {c.incident_date}</small></div></button><div className="case-row-actions"><button type="button" className="button-danger" onClick={()=>run(()=>removeCase(c))}>Delete</button></div></article>)}
        </section>}
        {page==='Legal knowledge'&&<section>
          <div className="section-heading"><div><p className="eyebrow">REFERENCE LIBRARY</p><h2>Legal knowledge</h2><p className="muted">Manage verified sources used to ground evaluations.</p></div></div>
          {admin&&<><form className="case-form" onSubmit={e=>{const values:any=form(e);values.effective_to=values.effective_to||null;run(async()=>{await api('/admin/laws','POST',values);L(await api('/laws'))})}}>{['title','jurisdiction','source_url'].map(name=><label key={name}>{label(name)}<input name={name} placeholder={label(name)} required/></label>)}<label>Effective from<input name="effective_from" type="date" required/></label><label>Effective to<input name="effective_to" type="date"/></label><label className="field-wide">Verified legal text<textarea name="body" placeholder="Paste verified legal text" required/></label><div className="form-actions"><button className="button-primary">Import version</button><button type="button" className="button-secondary" onClick={()=>run(async()=>{await api('/admin/laws/check','POST');L(await api('/laws'))})}>Check official sources</button></div></form></>}
          {laws.map(law=><article className="law-row" key={law.id}><div><strong>{law.title}</strong><small>{law.jurisdiction} · {law.approved?'Approved':label(law.status||'Draft')} {law.change_detected?'· Change detected':''}</small><a href={law.source_url} target="_blank" rel="noreferrer">{law.source_url}</a><small>Effective {law.effective_from} – {law.effective_to||'open'} · Last checked: {law.checked_at||'Not checked'}</small>{law.error&&<small className="error-text">{law.error}</small>}</div>{admin&&!law.approved&&<button className="button-secondary" onClick={()=>run(async()=>{await api(`/admin/laws/${law.id}/approve`,'POST');L(await api('/laws'))})}>Approve and index</button>}</article>)}
        </section>}
        {page==='Jurors'&&<section>
          <div className="section-heading"><div><p className="eyebrow">PANEL SETTINGS</p><h2>Juror configuration</h2><p className="muted">Configure independent perspectives used during case evaluation.</p></div></div>
          {jurors.map(juror=><article className="juror-row" key={juror.id}><div><strong>{juror.name}</strong><small>{juror.instructions}</small></div><button className={juror.enabled?'button-secondary':'button-primary'} onClick={()=>run(async()=>{await api(`/admin/jurors/${encodeURIComponent(juror.id)}`,'PUT',{name:juror.name,instructions:juror.instructions,enabled:!juror.enabled});U(await api('/jurors'))})}>{juror.enabled?'Enabled · Disable':'Enable'}</button></article>)}
          {admin&&<form className="case-form juror-form" onSubmit={e=>{const values:any=form(e);run(async()=>{await api(`/admin/jurors/${encodeURIComponent(values.id)}`,'PUT',{name:values.name,instructions:values.instructions,enabled:values.enabled==='on'});U(await api('/jurors'))})}}><h3>Add or update juror</h3><label>Juror ID<input name="id" placeholder="Juror ID" required/></label><label>Name<input name="name" placeholder="Name" required/></label><label className="field-wide">Instructions<textarea name="instructions" placeholder="Juror instructions" required/></label><label className="check-label"><input name="enabled" type="checkbox" defaultChecked/> Enabled</label><div className="form-actions"><button className="button-primary">Save juror</button></div></form>}
        </section>}
        <footer className="page-footer">AI-generated reports are nonbinding and require independent legal review.</footer>
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>);
