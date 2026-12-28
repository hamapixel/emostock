import {useState} from 'react';
import '../styles/catalog.css';

export const PACKAGING_NAMES=['Carton','Paquet','RX','Barre','Sac','Caisse','Rouleau','Boîte','Botte','Bidon','Balle','Lot','Fardeau','Palette','Bouteille','Flacon','Sachet','Douzaine','Pack'] as const;
const OTHER='__other__';
export const packNameKey=(s:string)=>s.trim().toLocaleLowerCase('fr');
export default function PackagingNameSelect({value,onChange,disabled=false,required=true,used=[]}:{value:string;onChange:(name:string)=>void;disabled?:boolean;required?:boolean;used?:string[]}){
 const [custom,setCustom]=useState(false);
 const standard=PACKAGING_NAMES.find(n=>packNameKey(n)===packNameKey(value));
 const isCustom=custom||!!value&&!standard;
 const unavailable=new Set(used.map(packNameKey));
 return <div className="pack-name-choice">
  <select className="filter-select" aria-label="Type de conditionnement" value={isCustom?OTHER:standard||''} disabled={disabled} required={required} onChange={e=>{const other=e.target.value===OTHER;setCustom(other);onChange(other?'':e.target.value)}}>
   <option value="">Choisir un type</option>
   {PACKAGING_NAMES.map(n=><option key={n} value={n} disabled={unavailable.has(packNameKey(n))&&packNameKey(value)!==packNameKey(n)}>{n}</option>)}
   <option value={OTHER}>Autre / personnalisé</option>
  </select>
  {isCustom&&<input className="filter-select" aria-label="Libellé personnalisé" required={required} maxLength={60} disabled={disabled} value={value} onChange={e=>onChange(e.target.value)} placeholder="Ex. Paquet de 24"/>}
 </div>
}
