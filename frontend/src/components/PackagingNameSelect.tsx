import '../styles/catalog.css';

export const packNameKey=(s:string)=>s.trim().toLocaleLowerCase('fr');

export default function PackagingNameInput({value,onChange,disabled=false,required=true}:{value:string;onChange:(name:string)=>void;disabled?:boolean;required?:boolean}){
 return <div className="pack-name-choice">
  <input type="text" className="filter-select" aria-label="Libellé du conditionnement" maxLength={60} autoComplete="off" required={required} disabled={disabled} value={value} onChange={e=>onChange(e.target.value)} placeholder="Saisir le libellé"/>
 </div>
}
