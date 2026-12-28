import {useEffect,useId,useState} from 'react';
import {api} from '../api';
import '../styles/catalog.css';

export const packNameKey=(s:string)=>s.trim().toLocaleLowerCase('fr');
export function packagingSuggestions(names:string[],used:string[],value:string){
 const unavailable=new Set(used.map(packNameKey));
 const query=packNameKey(value);
 return names.filter(n=>!unavailable.has(packNameKey(n))&&packNameKey(n).includes(query)).slice(0,6);
}
export default function PackagingNameSelect({value,onChange,disabled=false,required=true,used=[]}:{value:string;onChange:(name:string)=>void;disabled?:boolean;required?:boolean;used?:string[]}){
 const id=useId();
 const [focused,setFocused]=useState(false);
 const [results,setResults]=useState<{query:string;items:string[]}>({query:'',items:[]});
 const query=value.trim();
 useEffect(()=>{
  if(!focused||disabled)return;
  let current=true;
  const timer=setTimeout(()=>{
   api<{items:string[]}>('/catalog/packaging-names/?q='+encodeURIComponent(query)).then(r=>{
    if(current)setResults({query,items:r.items});
   }).catch(()=>{if(current)setResults({query,items:[]})});
  },150);
  return()=>{current=false;clearTimeout(timer)};
 },[focused,disabled,query]);
 const suggestions=results.query===query?packagingSuggestions(results.items,used,value):[];
 return <div className="pack-name-choice">
  <input className="filter-select" aria-label="Libellé du conditionnement" list={id} maxLength={60} autoComplete="off" required={required} disabled={disabled} value={value} onFocus={()=>setFocused(true)} onBlur={()=>setFocused(false)} onChange={e=>onChange(e.target.value)} placeholder="Ex. Carton ou votre libellé"/>
  <datalist id={id}>{suggestions.map(n=><option key={packNameKey(n)} value={n}/>)}</datalist>
 </div>
}
