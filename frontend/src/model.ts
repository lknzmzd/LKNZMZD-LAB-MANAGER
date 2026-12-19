export type Fields = {name:string; category:string; manufacturer:string; part_number:string; location:string; notes:string};
export type Component = Fields & {id:string; quantity:number; created_at:string; updated_at:string};
export type Group = {name:string; component_count:number; total_units:number};
export type Summary = {component_count:number;total_units:number;out_of_stock:number;categories:Group[];locations:Group[]};
export type Adjustment = {id:number;component_id:string;delta:number;reason:string;resulting_quantity:number;created_at:string};
export const EMPTY: Fields = {name:'',category:'',manufacturer:'',part_number:'',location:'',notes:''};
export const PAGE_SIZE = 25;
export const HISTORY_SIZE = 20;
export const MAX_STOCK = 1_000_000_000;
export function inventoryUrl(q:string, category:string, location:string, page:number) {
  return '/api/v1/components?' + new URLSearchParams({q:q.trim(),category,location,limit:String(PAGE_SIZE + 1),offset:String(page*PAGE_SIZE)});
}
export function normalizedFields(values:Fields):Fields {
  const clean = Object.fromEntries(Object.entries(values).map(([k,v])=>[k,v.trim()])) as Fields;
  if (!clean.name || !clean.category) throw new Error('Name and category are required.');
  if (Object.entries(clean).some(([k,v])=>v.length>(k==='notes'?2000:120))) throw new Error('One or more fields are too long.');
  return clean;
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
  const response = await fetch(url,{...options,headers:{'Accept':'application/json',...(options.body?{'Content-Type':'application/json'}:{})}});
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
