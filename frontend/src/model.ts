export type Fields = {name:string; category:string; manufacturer:string; part_number:string; location:string; notes:string; specifications:string; low_stock_threshold:string};
export type Component = Omit<Fields,"low_stock_threshold"> & {low_stock_threshold:number;datasheet_name:string;id:string; quantity:number; created_at:string; updated_at:string};
export type Group = {name:string; component_count:number; total_units:number};
export type Summary = {component_count:number;total_units:number;out_of_stock:number;low_stock:number;categories:Group[];locations:Group[]};
export type Adjustment = {id:number;component_id:string;delta:number;reason:string;resulting_quantity:number;created_at:string};
export const EMPTY: Fields = {name:'',category:'',manufacturer:'',part_number:'',location:'',notes:'',specifications:'',low_stock_threshold:'0'};
export const PAGE_SIZE = 25;
export const HISTORY_SIZE = 20;
export const MAX_STOCK = 1_000_000_000;
export function inventoryUrl(q:string, category:string, location:string, page:number, lowStock=false) {
  return '/api/v1/components?' + new URLSearchParams({q:q.trim(),category,location,limit:String(PAGE_SIZE + 1),offset:String(page*PAGE_SIZE),low_stock:String(lowStock)});
}
export function normalizedFields(values:Fields):Omit<Fields,"low_stock_threshold"> & {low_stock_threshold:number} {
  const clean = Object.fromEntries(Object.entries(values).map(([k,v])=>[k,v.trim()])) as Fields;
  if (!clean.name || !clean.category) throw new Error('Name and category are required.');
  if (Object.entries(clean).some(([k,v])=>v.length>(k==='notes'?2000:k==='specifications'?4000:120))) throw new Error('One or more fields are too long.');
  if (!/^\d+$/.test(clean.low_stock_threshold) || Number(clean.low_stock_threshold)>MAX_STOCK) throw new Error('Threshold must be a non-negative whole number.');
  return {...clean,low_stock_threshold:Number(clean.low_stock_threshold)};
}
export function adjustmentInput(value:string, reason:string, quantity:number) {
  if (!/^[+-]?\d+$/.test(value.trim())) throw new Error('Enter a non-zero whole number.');
  const delta = Number(value);
  if (!Number.isSafeInteger(delta) || delta===0 || Math.abs(delta)>MAX_STOCK) throw new Error('Enter a non-zero whole number within the allowed range.');
  if (quantity+delta<0 || quantity+delta>MAX_STOCK) throw new Error('The adjustment would put stock outside the allowed range.');
  const clean = reason.trim();
  if (!clean || clean.length>120) throw new Error('A reason of 1–120 characters is required.');
  return {delta,reason:clean};
}
export function errorText(error:unknown):string {return error instanceof Error ? error.message : 'Unexpected error.';}
export async function api<T>(url:string, options:RequestInit={}):Promise<T> {
  const headers=new Headers(options.headers);
  headers.set('Accept','application/json');
  if(options.body&&!headers.has('Content-Type'))headers.set('Content-Type','application/json');
  const response = await fetch(url,{...options,headers});
  if (!response.ok) {
    let detail = 'Request failed ('+response.status+').';
    try {
      const body = await response.json();
      if (typeof body.detail==='string') detail=body.detail;
      else if(Array.isArray(body.detail)) detail=body.detail.map((e:{loc?:unknown[];msg?:string})=>[e.loc?.slice(1).join('.')||'Input',e.msg||'Invalid value'].join(': ')).join('; ');
    } catch { /* use fallback */ }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}
export function formatDate(value:string) {
  const date=new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}


export const isLowStock=(c:Component)=>c.low_stock_threshold>0&&c.quantity<=c.low_stock_threshold;
export const labelPayload=(id:string)=>'LKNZMZD-LAB:'+id;
export type LocationNode={label:string;key:string;group?:Group;children:LocationNode[]};
// Preserve raw location names, including legacy names with spaces or repeated slashes.
// Branches group by slash-separated path; only recorded leaves can be filters.
export function locationTree(groups:Group[]):LocationNode[]{
  const roots:LocationNode[]=[];
  for(const g of groups){
    if(!g.name)continue;
    const parts=g.name.split('/');
    let level=roots, key='';
    parts.forEach((part,i)=>{
      key=key+'/'+part;
      let node=level.find(n=>n.key===key);
      if(!node){node={label:part.trim()||'(empty segment)',key,children:[]};level.push(node);}
      if(i===parts.length-1)node.group=g;
      level=node.children;
    });
  }
  return roots;
}
