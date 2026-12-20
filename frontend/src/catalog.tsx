import {useEffect,useRef,useState} from 'react';
import QRCode from 'qrcode';
import {api,errorText,labelPayload,locationTree} from './model.ts';
import type {Component,Group,LocationNode} from './model.ts';

function Branch({node,selected,choose}:{node:LocationNode;selected:string;choose:(s:string)=>void}){
  return <li>{node.group?<button className={'side-item '+(selected===node.group.name?'active':'')} onClick={()=>choose(node.group!.name)}><span>{node.label}</span><span>{node.group.component_count}</span></button>:<span className="folder">{node.label}</span>}
    {!!node.children.length&&<ul className="tree">{node.children.map(n=><Branch key={n.key} node={n} selected={selected} choose={choose}/>)}</ul>}</li>;
}
export function StorageTree({groups,selected,choose}:{groups:Group[];selected:string;choose:(s:string)=>void}){
  const unassigned=groups.find(g=>!g.name);
  return <><ul className="tree roots">{locationTree(groups).map(n=><Branch key={n.key} node={n} selected={selected} choose={choose}/>)}</ul>{unassigned&&<div className="side-item muted"><span>Unassigned</span><span>{unassigned.component_count}</span></div>}</>;
}

type ImportResult={records:number;total_units:number;preview:boolean};
export function CatalogTools({onImported}:{onImported:()=>void}){
  const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<ImportResult|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const guard=useRef(false),input=useRef<HTMLInputElement>(null);
  async function submit(validate:boolean){
    if(!file||guard.current)return;
    guard.current=true;setBusy(true);setError('');setNotice('');
    if(validate)setPreview(null);
    try{
      if(file.size>5*1024*1024)throw new Error('CSV must be 5 MB or less.');
      const result=await api<ImportResult>('/api/v1/catalog/import?preview='+validate,{method:'POST',body:file,headers:{'Content-Type':'text/csv'}});
      if(validate)setPreview(result);
      else{setNotice('Imported '+result.records+(result.records===1?' record and ':' records and ')+result.total_units+' units.');setFile(null);setPreview(null);if(input.current)input.current.value='';onImported();}
    }catch(e){setError(errorText(e));setPreview(null);}
    finally{guard.current=false;setBusy(false);}
  }
  return <section className="box catalog-tools" aria-label="Catalog and backups">
    <div><h2>Catalog & recovery</h2><p className="hint">CSV creates new records only. Use a database backup to preserve IDs, attachments and movement history.</p></div>
    <div className="catalog-actions"><a className="action-link" href="/api/v1/catalog-template.csv" download>CSV template</a><a className="action-link" href="/api/v1/catalog.csv" download>Export catalog</a><a className="action-link" href="/api/v1/backup" download>Download backup</a></div>
    <form onSubmit={e=>{e.preventDefault();void submit(true);}}><label>Import UTF-8 CSV<input type="file" ref={input} accept=".csv,text/csv" disabled={busy} onChange={e=>{setFile(e.currentTarget.files?.[0]??null);setPreview(null);setError('');setNotice('');}}/></label><button disabled={!file||busy} type="submit">{busy?'Checking…':'Preview import'}</button></form>
    {preview&&<div className="preview" role="status"><span>{preview.records} new {preview.records===1?'record':'records'} · {preview.total_units} initial units</span><button className="primary" disabled={busy} onClick={()=>void submit(false)}>Confirm import</button></div>}
    {error&&<p role="alert" className="error">{error}</p>}{notice&&<p role="status" className="success">{notice}</p>}
  </section>;
}

export function ComponentExtras({component,busy,upload,remove}:{component:Component;busy:boolean;upload:(file:File)=>void;remove:()=>void}){
  const [qr,setQr]=useState(''),[error,setError]=useState('');
  const payload=labelPayload(component.id);
  useEffect(()=>{
    let active=true;setQr('');setError('');
    QRCode.toDataURL(payload,{width:256,margin:4,errorCorrectionLevel:'M'}).then(v=>{if(active)setQr(v);}).catch(e=>{if(active)setError(errorText(e));});
    return ()=>{active=false;};
  },[payload]);
  function print(){
    if(!qr)return;
    document.body.classList.add('printing-label');
    try{window.print();}finally{document.body.classList.remove('printing-label');}
  }
  const endpoint='/api/v1/components/'+encodeURIComponent(component.id)+'/datasheet';
  return <section className="catalog-extras">
    <div className="datasheet-wrap"><h3>Datasheet PDF</h3><p className="hint">Attach manufacturer documentation, up to 10 MB. Files stay in the local database.</p>
      {component.datasheet_name&&<div className="file-row"><a href={endpoint} download title="Download datasheet">{component.datasheet_name} ↓</a><button type="button" disabled={busy} onClick={()=>{if(window.confirm('Remove this datasheet?'))remove();}}>Remove</button></div>}
      <label>{component.datasheet_name?'Replace PDF':'Attach PDF'}<input type="file" accept=".pdf,application/pdf" disabled={busy} onChange={e=>{const f=e.currentTarget.files?.[0];e.currentTarget.value='';if(f&&(!component.datasheet_name||window.confirm('Replace existing datasheet?')))upload(f);}}/></label>
    </div>
    <div className="qr-wrap"><h3>Physical label</h3><div id="print-label" className="physical-label">{qr&&<img src={qr} alt={'QR code for '+component.name} width="128" height="128"/>}<div><strong>{component.name}</strong><span>{component.part_number||component.category}</span><span>{component.location||'Unassigned'}</span><small>{payload}</small></div></div>
      {error&&<p role="alert">{error}</p>}<div className="catalog-actions"><button disabled={!qr} onClick={print}>Print label</button>{qr&&<a className="action-link" href={qr} download={component.id+'.png'}>Download QR</a>}</div><p className="hint">Scan with a keyboard-mode QR scanner or paste the decoded identifier into inventory search.</p>
    </div>
  </section>;
}
