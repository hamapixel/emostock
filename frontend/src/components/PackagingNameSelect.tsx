import {useEffect,useId,useState,type KeyboardEvent} from 'react';
import {Box} from 'lucide-react';
import {api} from '../api';
import '../styles/catalog.css';

export const packNameKey=(s:string)=>s.trim().toLocaleLowerCase('fr');

export function matchingLabels(items:string[],value:string){
 const key=packNameKey(value);
 if(!key)return [];
 const seen=new Set<string>();
 return items.filter(label=>{
  const normalized=packNameKey(label);
  if(!normalized||!normalized.includes(key)||normalized===key||seen.has(normalized)||label.length>60)return false;
  seen.add(normalized);
  return true;
 }).slice(0,5);
}

export function PackagingLabelSuggestions({id,items,active,onChoose}:{id:string;items:string[];active:number;onChoose:(label:string)=>void}){
 return <div id={id} role="listbox" aria-label="Suggestions de libellé" className="pack-name-suggestions">
  {items.map((label,index)=><span id={id+'-'+index} key={packNameKey(label)} role="option" aria-selected={active===index} onPointerDown={e=>e.preventDefault()} onClick={e=>{e.preventDefault();e.stopPropagation();onChoose(label)}}>{label}</span>)}
 </div>
}

export default function PackagingNameInput({value,onChange,disabled=false,required=true}:{value:string;onChange:(name:string)=>void;disabled?:boolean;required?:boolean}){
 const listId=useId();
 const [typing,setTyping]=useState(false);
 const [active,setActive]=useState(-1);
 const [results,setResults]=useState<{query:string;items:string[]}>({query:'',items:[]});
 const query=value.trim();
 useEffect(()=>{
  if(!typing||disabled||!query)return;
  let current=true;
  const timer=setTimeout(()=>{
   api<{items:string[]}>('/catalog/packaging-labels/?q='+encodeURIComponent(query)).then(r=>{
    if(current){setActive(-1);setResults({query,items:r.items})}
   }).catch(()=>{if(current)setResults({query,items:[]})});
  },160);
  return()=>{current=false;clearTimeout(timer)};
 },[typing,disabled,query]);
 const suggestions=typing&&!disabled&&results.query===query?matchingLabels(results.items,value):[];
 const dismiss=()=>{setTyping(false);setActive(-1);setResults({query:'',items:[]})};
 const choose=(label:string)=>{onChange(label);dismiss()};
 function onKey(e:KeyboardEvent<HTMLInputElement>){
  if(!suggestions.length||e.nativeEvent.isComposing)return;
  if(e.key==='ArrowDown'){e.preventDefault();setActive(i=>(i+1)%suggestions.length)}
  else if(e.key==='ArrowUp'){e.preventDefault();setActive(i=>i<0?suggestions.length-1:(i-1+suggestions.length)%suggestions.length)}
  else if(e.key==='Enter'&&active>=0&&active<suggestions.length){e.preventDefault();choose(suggestions[active])}
  else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dismiss()}
 }
 return <div className="pack-name-field">
  <div className="input-wrap pack-name-choice">
   <Box size={16} aria-hidden="true"/>
   <input type="text" role="combobox" aria-autocomplete="list" aria-expanded={suggestions.length>0} aria-controls={suggestions.length?listId:undefined} aria-activedescendant={active>=0&&active<suggestions.length?listId+'-'+active:undefined} aria-label="Libellé du conditionnement" maxLength={60} autoComplete="off" required={required} disabled={disabled} value={value} onBlur={dismiss} onKeyDown={onKey} onChange={e=>{setActive(-1);setTyping(true);onChange(e.target.value)}} placeholder="Saisir le libellé"/>
  </div>
  {suggestions.length>0&&<PackagingLabelSuggestions id={listId} items={suggestions} active={active} onChoose={choose}/>}
 </div>
}
