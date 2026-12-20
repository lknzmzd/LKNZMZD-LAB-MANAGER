import {createRoot} from 'react-dom/client';
import {useEffect,useRef,useState} from 'react';
import type {FormEvent} from 'react';
import {api,adjustmentInput,EMPTY,errorText,formatDate,HISTORY_SIZE,inventoryUrl,normalizedFields,PAGE_SIZE,isLowStock} from './model.ts';
import type {Adjustment,Component,Fields,Summary} from './model.ts';
import './style.css';
import {StorageTree,CatalogTools,ComponentExtras} from './catalog.tsx';

const BASE='/api/v1/components';
const fmt=(n:number)=>n.toLocaleString();
const FIELDS: {key:keyof Fields; label:string; required?:boolean}[]=[
  {key:'name',label:'Component name',required:true},{key:'category',label:'Category',required:true},
  {key:'manufacturer',label:'Manufacturer'},{key:'part_number',label:'Part number'},
  {key:'location',label:'Storage location (e.g. Lab/Shelf A/Drawer 2)'},{key:'low_stock_threshold',label:'Low-stock threshold (0 disables)'},{key:'specifications',label:'Specifications (verified source, values and units)'},{key:'notes',label:'Technical notes'}
];

function App() {
  const [summary,setSummary]=useState<Summary|null>(null);
  const [rows,setRows]=useState<Component[]>([]);
  const [q,setQ]=useState(''), [category,setCategory]=useState(''), [location,setLocation]=useState('');
  const [lowStock,setLowStock]=useState(false);
  const [page,setPage]=useState(0), [refresh,setRefresh]=useState(0);
  const [loading,setLoading]=useState(true), [loadError,setLoadError]=useState('');
  const [mode,setMode]=useState<'new'|'detail'|null>(null);
  const [selectedId,setSelectedId]=useState('');
  const [detail,setDetail]=useState<Component|null>(null);
  const [draft,setDraft]=useState<Fields>({...EMPTY});
  const [history,setHistory]=useState<Adjustment[]>([]), [historyPage,setHistoryPage]=useState(0);
  const [detailLoading,setDetailLoading]=useState(false), [detailError,setDetailError]=useState('');
  const [delta,setDelta]=useState(''), [reason,setReason]=useState('');
  const [busy,setBusy]=useState(false), [actionError,setActionError]=useState(''), [notice,setNotice]=useState('');
  const submitting=useRef(false);
  const draftDirty=useRef(false);
  const panel=useRef<HTMLElement>(null);

  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true); setLoadError('');
    Promise.all([api<Summary>('/api/v1/summary',{signal:controller.signal}),
      api<Component[]>(inventoryUrl(q,category,location,page,lowStock),{signal:controller.signal})])
      .then(([s,rs])=>{if(controller.signal.aborted)return;setSummary(s);setRows(rs);
        if(!rs.length&&page>0)setPage(p=>Math.max(0,p-1));})
      .catch(e=>{if(!controller.signal.aborted){setLoadError(errorText(e));setRows([]);setSummary(null);}})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[q,category,location,page,refresh,lowStock]);

  useEffect(()=>{
    if(mode!=='detail'||!selectedId)return;
    const controller=new AbortController();
    setDetailLoading(true);setDetailError('');
    api<Component>(BASE+'/'+encodeURIComponent(selectedId),{signal:controller.signal})
      .then(c=>{if(controller.signal.aborted)return;setDetail(c);
        if(!draftDirty.current)setDraft(Object.fromEntries(FIELDS.map(f=>[f.key,String(c[f.key])])) as Fields);})
      .catch(e=>{if(!controller.signal.aborted){setDetail(null);setDetailError(errorText(e));}})
      .finally(()=>{if(!controller.signal.aborted)setDetailLoading(false);});
    return ()=>controller.abort();
  },[mode,selectedId,refresh]);

  useEffect(()=>{
    if(mode!=='detail'||!selectedId)return;
    const controller=new AbortController();
    setHistoryLoading(true);setHistoryError('');
    api<Adjustment[]>(BASE+'/'+encodeURIComponent(selectedId)+'/adjustments?'+new URLSearchParams({limit:String(HISTORY_SIZE+1),offset:String(historyPage*HISTORY_SIZE)}),{signal:controller.signal})
      .then(h=>{if(!controller.signal.aborted)setHistory(h);})
      .catch(e=>{if(!controller.signal.aborted){setHistory([]);setHistoryError(errorText(e));}})
      .finally(()=>{if(!controller.signal.aborted)setHistoryLoading(false);});
    return ()=>controller.abort();
  },[mode,selectedId,historyPage,refresh]);
  const [historyLoading,setHistoryLoading]=useState(false),[historyError,setHistoryError]=useState('');

  useEffect(()=>{if(mode)panel.current?.focus();},[mode,selectedId]);

  function filter(kind:'q'|'category'|'location',value:string){
    setPage(0);
    if(kind==='q')setQ(value);else if(kind==='category')setCategory(value);else setLocation(value);
  }
  function allowDiscard(){return !draftDirty.current||window.confirm('Discard unsaved component information?');}
  function updateDraft(key:keyof Fields,value:string){draftDirty.current=true;setDraft(prev=>({...prev,[key]:value}));}
  function openNew(){
    if(!allowDiscard())return;draftDirty.current=false;
    setSelectedId('');setDraft({...EMPTY});setDetail(null);setActionError('');setNotice('');setMode('new');
  }
  function openDetail(id:string){
    if(!allowDiscard())return;draftDirty.current=false;
    setSelectedId(id);setDetail(null);setHistory([]);setHistoryPage(0);setDelta('');setReason('');
    setActionError('');setNotice('');setDetailError('');setHistoryError('');setMode('detail');
  }
  async function mutate(work:()=>Promise<void>){
    if(submitting.current)return;
    submitting.current=true;setBusy(true);setActionError('');setNotice('');
    try{await work();setRefresh(r=>r+1);}catch(e){setActionError(errorText(e));}
    finally{setBusy(false);submitting.current=false;}
  }
  function save(e:FormEvent){
    e.preventDefault();
    void mutate(async()=>{
      const values=normalizedFields(draft);
      const creating=mode==='new';
      const result=await api<Component>(creating?BASE:BASE+'/'+encodeURIComponent(selectedId),{method:creating?'POST':'PATCH',body:JSON.stringify(values)});
      draftDirty.current=false;
      if(creating){openDetail(result.id);setPage(0);setQ('');setCategory('');setLocation('');setLowStock(false);}
      setNotice(creating?'Component registered. Add initial stock below.':'Component details saved.');
    });
  }
  function adjust(e:FormEvent){
    e.preventDefault();
    if(!detail)return;
    void mutate(async()=>{
      const values=adjustmentInput(delta,reason,detail.quantity);
      const movement=await api<Adjustment>(BASE+'/'+encodeURIComponent(selectedId)+'/adjustments',{method:'POST',body:JSON.stringify(values)});
      setDetail(prev=>prev?{...prev,quantity:movement.resulting_quantity}:prev);
      setDelta('');setReason('');setHistoryPage(0);setNotice('Stock movement recorded.');
    });
  }
  const disabled=busy||detailLoading||!!detailError;
  const stats=[['Component records',summary?.component_count],['Total units',summary?.total_units],['Out of stock',summary?.out_of_stock],['Low stock',summary?.low_stock],['Storage locations',summary?.locations.filter(g=>g.name).length]];
  return <div className="shell">
    <header className="top"><div className="brand"><div className="brand-mark" aria-hidden="true">L</div><div><strong>LKNZMZD</strong><span>LAB MANAGER</span></div></div><div className="top-right"><span className="connection"><i className={loadError?'red':loading?'amber':'green'}/>{loadError?'API unavailable':loading?'Syncing':'Local API connected'}</span><a href="/docs" target="_blank" rel="noreferrer">API docs ↗</a></div></header>
    <main>
      <section className="heading"><div><h1>Inventory</h1><p className="sub">Track components, stock movements and their physical locations.</p></div><button className="primary" onClick={openNew} disabled={busy}>＋ Register component</button></section>
      <section className="stats" aria-label="Inventory overview">{stats.map(([label,value])=><article key={String(label)} className="stat"><span>{label}</span><strong>{typeof value==='number'?fmt(value):'—'}</strong></article>)}</section>
      {loadError&&<div className="error" role="alert">{loadError} <button onClick={()=>setRefresh(r=>r+1)}>Retry</button></div>}
      <div className="workspace">
      <aside className="side">
        <section className="box"><h2>Categories</h2><button className={'side-item '+(!category?'active':'')} onClick={()=>filter('category','')}><span>All categories</span><span>{summary?.component_count??'—'}</span></button>
          {summary?.categories.map(c=><button key={c.name} className={'side-item '+(category===c.name?'active':'')} onClick={()=>filter('category',c.name)}><span>{c.name}</span><span>{fmt(c.component_count)}</span></button>)}
        </section>
        <section className="box"><h2>Storage</h2><button className={'side-item '+(!location?'active':'')} onClick={()=>filter('location','')}><span>All locations</span><span>{summary?.component_count??'—'}</span></button>
          <StorageTree groups={summary?.locations??[]} selected={location} choose={value=>filter('location',value)}/>
        </section>
        <p className="local-note">Local workspace · v0.3.0<br/>Not authenticated. Keep on localhost.</p>
      </aside>
      <section className="box inventory">
        <div className="toolbar"><label className="search"><span>Search inventory</span><input value={q} maxLength={120} placeholder="Name, model, location or QR identifier" onChange={e=>filter('q',e.target.value)}/></label>
          <button onClick={()=>{setQ('');setCategory('');setLocation('');setLowStock(false);setPage(0);}} disabled={!q&&!category&&!location&&!lowStock}>Clear filters</button>
          <button aria-pressed={lowStock} className={lowStock?"filter-active":""} onClick={()=>{setLowStock(v=>!v);setPage(0);}}>Low stock only</button><button onClick={()=>setRefresh(r=>r+1)} disabled={loading||busy} title="Refresh inventory">Refresh</button>
        </div>
        <div className="filterline">{category&&<span>{category}</span>}{location&&<span>{location}</span>}{lowStock&&<span>Low stock</span>}<small aria-live="polite">{loading?'Loading inventory…':`${rows.slice(0,PAGE_SIZE).length} ${rows.slice(0,PAGE_SIZE).length===1?'record':'records'} on page ${page+1}`}</small></div>
        <div className="table-scroll"><table><thead><tr><th>Component</th><th>Category</th><th>Location</th><th className="numeric">Stock</th><th><span className="sr-only">Edit</span></th></tr></thead><tbody>
          {!loading&&rows.slice(0,PAGE_SIZE).map(c=><tr key={c.id}><td><button className="component-link" disabled={busy} onClick={()=>openDetail(c.id)}>{c.name}</button><small>{[c.manufacturer,c.part_number].filter(Boolean).join(' · ')||'—'}</small></td><td data-label="Category">{c.category}</td><td data-label="Location">{c.location||'Unassigned'}</td><td data-label="Stock" className="numeric"><span className={c.quantity?(isLowStock(c)?'stock low':'stock'):'stock zero'}>{fmt(c.quantity)}</span>{isLowStock(c)&&<small>Threshold {fmt(c.low_stock_threshold)}</small>}</td><td><button className="quiet" disabled={busy} onClick={()=>openDetail(c.id)} aria-label={'Open '+c.name}>Open ↗</button></td></tr>)}
          {!loading&&!rows.length&&<tr><td colSpan={5} className="empty">{loadError?'Inventory unavailable.':q||category||location||lowStock?'No components match these filters.':'No components registered yet. Register your first board, sensor or tool.'}</td></tr>}
        </tbody></table></div>
        <div className="pagination"><button disabled={page===0||loading} onClick={()=>setPage(p=>p-1)}>← Previous</button><span>Page {page+1}</span><button disabled={rows.length<=PAGE_SIZE||loading} onClick={()=>setPage(p=>p+1)}>Next →</button></div>
      </section>
      </div>
      <CatalogTools onImported={()=>{setPage(0);setRefresh(r=>r+1);}}/>
      {mode&&<section className="box detail" ref={panel} tabIndex={-1} aria-label="Component details">
        <div className="detail-head"><div><p className="eyebrow">{mode==='new'?'NEW RECORD':'COMPONENT RECORD'}</p><h2>{mode==='new'?'Register a component':detail?.name||'Loading component'}</h2></div><button onClick={()=>{if(allowDiscard()){draftDirty.current=false;setMode(null);}}} disabled={busy}>Close ×</button></div>
        {actionError&&<div role="alert" className="error">{actionError}</div>}{notice&&<p role="status" className="success">{notice}</p>}
        {detailError&&<div role="alert" className="error">{detailError} <button onClick={()=>setRefresh(r=>r+1)}>Retry</button></div>}
        {mode==='detail'&&detailLoading&&<p role="status">Loading component…</p>}
        {(mode==='new'||detail)&&<div className="detail-grid">
          <form onSubmit={save} className="record-form"><h3>Component information</h3><fieldset disabled={(disabled&&mode==='detail')||busy}><div className="fields">{FIELDS.map(f=><label key={f.key} className={f.key==='notes'||f.key==='specifications'?'wide':''}>{f.label}{f.required?' *':''}{(f.key==='notes'||f.key==='specifications')?<textarea value={draft[f.key]} maxLength={f.key==='notes'?2000:4000} onChange={e=>updateDraft(f.key,e.target.value)} rows={3}/>:<input value={draft[f.key]} required={f.required||f.key==='low_stock_threshold'} inputMode={f.key==='low_stock_threshold'?'numeric':undefined} maxLength={f.key==='low_stock_threshold'?10:120} onChange={e=>updateDraft(f.key,e.target.value)}/>}</label>)}</div><button type="submit" className="primary">{busy?'Saving…':mode==='new'?'Create record':'Save changes'}</button></fieldset></form>
          {mode==='detail'&&detail&&<div className="movement"><h3>Stock movement</h3><div className="balance"><small>Current quantity</small><strong>{fmt(detail.quantity)}</strong></div><form onSubmit={adjust}><fieldset disabled={disabled}><label>Quantity change<input required inputMode="text" placeholder="+5 or -2" value={delta} onChange={e=>setDelta(e.target.value)}/></label><label>Reason<input required maxLength={120} placeholder="Purchase, use, recount…" value={reason} onChange={e=>setReason(e.target.value)}/></label><button className="primary" type="submit">{busy?'Recording…':'Record movement'}</button></fieldset></form><p className="hint">Positive numbers add units; negative numbers withdraw units. Every movement is logged.</p></div>}
        </div>}
        {mode==='detail'&&detail&&<ComponentExtras key={detail.id} component={detail} busy={disabled} upload={file=>void mutate(async()=>{
          if(file.size>10*1024*1024)throw new Error('PDF exceeds 10 MB.');
          const updated=await api<Component>(BASE+'/'+encodeURIComponent(detail.id)+'/datasheet?'+new URLSearchParams({name:file.name}),{method:'PUT',body:file,headers:{'Content-Type':'application/pdf'}});
          setDetail(updated);setNotice('Datasheet attached.');
        })} remove={()=>void mutate(async()=>{
          const updated=await api<Component>(BASE+'/'+encodeURIComponent(detail.id)+'/datasheet',{method:'DELETE'});setDetail(updated);setNotice('Datasheet removed.');
        })}/>}
        {mode==='detail'&&detail&&<section className="history"><h3>Movement history</h3>{historyError&&<p role="alert" className="error">{historyError}</p>}{historyLoading?<p>Loading movements…</p>:!history.length?<p className="hint">No stock movements on this page.</p>:<div className="table-scroll"><table><thead><tr><th>Time</th><th>Reason</th><th className="numeric">Change</th><th className="numeric">Balance</th></tr></thead><tbody>{history.slice(0,HISTORY_SIZE).map(h=><tr key={h.id}><td data-label="Time">{formatDate(h.created_at)}</td><td data-label="Reason">{h.reason}</td><td data-label="Change" className={'numeric '+(h.delta>0?'positive':'negative')}>{h.delta>0?'+':''}{fmt(h.delta)}</td><td data-label="Balance" className="numeric">{fmt(h.resulting_quantity)}</td></tr>)}</tbody></table></div>}<div className="pagination"><button disabled={historyPage===0||historyLoading} onClick={()=>setHistoryPage(p=>p-1)}>← Previous</button><span>Page {historyPage+1}</span><button disabled={history.length<=HISTORY_SIZE||historyLoading} onClick={()=>setHistoryPage(p=>p+1)}>Next →</button></div></section>}
      </section>}
    </main>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
