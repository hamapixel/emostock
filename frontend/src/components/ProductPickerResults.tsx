import {Grid2X2,List,Package,Plus} from 'lucide-react';
import './product-picker.css';

export type ProductView='list'|'cards';
export type PickerItem={id:number;name:string;category:string;stock:string;price:string;unit:string;available:boolean;blocked:boolean};

export function ProductViewSwitch({view,onChange}:{view:ProductView;onChange:(view:ProductView)=>void}){
  return <div className="product-view-switch" role="group" aria-label="Affichage des produits">
    <button type="button" aria-pressed={view==='list'} className={view==='list'?'selected':''} onClick={()=>onChange('list')} title="Affichage en liste"><List size={17}/> <span>Liste</span></button>
    <button type="button" aria-pressed={view==='cards'} className={view==='cards'?'selected':''} onClick={()=>onChange('cards')} title="Affichage en cartes"><Grid2X2 size={17}/> <span>Cartes</span></button>
  </div>;
}
export default function ProductPickerResults({items,view,selected,onSelect,onHover}:{items:PickerItem[];view:ProductView;selected:number;onSelect:(id:number)=>void;onHover:(index:number)=>void}){
  return <div className={'pos-result-list product-picker-results product-picker-'+view} role="listbox" aria-label="Produits trouvés">
    {items.map((p,index)=><button id={'pos-result-'+p.id} key={p.id} type="button" role="option" aria-selected={selected===index} data-active={selected===index} className="pos-result-row product-picker-item" disabled={p.blocked} onMouseEnter={()=>onHover(index)} onClick={()=>onSelect(p.id)}>
      <span className="pos-result-icon"><Package size={19}/></span>
      <span className="pos-result-name"><strong>{p.name}</strong><small>{p.category}</small></span>
      <span className={'stock-badge stock-'+(p.available?'ok':'out')}>{p.stock}</span>
      <span className="pos-result-price"><strong>{p.price}</strong><small>/{p.unit}</small></span>
      <span className="product-picker-add" aria-hidden="true"><Plus size={18}/></span>
    </button>)}
  </div>;
}

const preferenceKey='emostock-product-view';
export function readProductView():ProductView{
  try{return localStorage.getItem(preferenceKey)==='cards'?'cards':'list'}catch{return 'list'}
}
export function saveProductView(view:ProductView){
  try{localStorage.setItem(preferenceKey,view)}catch{/* optional preference */}
}
