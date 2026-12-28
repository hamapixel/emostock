import {useEffect,useState} from 'react';
import {ArrowLeft,Check,ChevronLeft,ChevronRight,Download,FileSpreadsheet,Layers,LoaderCircle,Search,Upload,AlertTriangle} from 'lucide-react';
import Swal from 'sweetalert2';
import PackagingNameSelect from './PackagingNameSelect';
import {api,apiResponse,type User} from '../api';
import '../styles/catalog-maintenance.css';

type Product={id:number;reference:string;name:string;unit:string;packaging_count:number};
type Category={id:number;name:string;active:boolean};
type Listing={items:Product[];page:number;pages:number;total:number};
type Result={line:number;reference:string;name:string;label?:string;status:'error'|'create'|'update'|'unchanged';errors:string[];warnings:string[];changes:{field:string;before:string|null;after:string|null}[]};
type Preview={results:Result[];stats:Record<string,number>;token:string|null};
type Done={created:number;updated:number;unchanged:number};
const fieldNames:Record<string,string>={purchase_price:'Achat',sale_price:'Vente',barcode:'Code-barres',factor:'Coefficient'};
const statusNames={error:'À corriger',create:'À créer',update:'À modifier',unchanged:'Inchangé'};
const can=(u:User,p:string)=>u.is_owner||u.permissions.includes(p);

export default function CatalogMaintenance({user,categories,onBack,onSaved}:{user:User;categories:Category[];onBack:()=>void;onSaved:(s:string)=>void}){
 const [mode,setMode]=useState<'group'|'excel'>('group'),[q,setQ]=useState(''),[search,setSearch]=useState(''),[category,setCategory]=useState(''),[page,setPage]=useState(1),[items,setItems]=useState<Listing|null>(null),[loading,setLoading]=useState(false);
 const [selected,setSelected]=useState<Record<number,Product>>({}),[name,setName]=useState('Carton'),[factor,setFactor]=useState(''),[cost,setCost]=useState(''),[sale,setSale]=useState(''),[file,setFile]=useState<File|null>(null),[exportPage,setExportPage]=useState('0');
 const [skipExisting,setSkipExisting]=useState(true);
 const [preview,setPreview]=useState<Preview|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[previewPage,setPreviewPage]=useState(1),[onlyErrors,setOnlyErrors]=useState(false);
 const selectedList=Object.values(selected),canPurchase=can(user,'prices.purchase.view')&&can(user,'prices.purchase.edit'),canSale=can(user,'prices.sale.edit'),canExcel=can(user,'products.import');
 const mixedUnits=new Set(selectedList.map(p=>p.unit)).size>1;
 const invalidate=()=>{setPreview(null);setPreviewPage(1);setOnlyErrors(false);setError('')};
 useEffect(()=>{const t=setTimeout(()=>{setSearch(q);setPage(1)},220);return()=>clearTimeout(t)},[q]);
 useEffect(()=>{let live=true;setLoading(true);api<Listing>('/catalog/products/?'+new URLSearchParams({q:search,category,active:'true',page:String(page),page_size:'50'})).then(r=>{if(live)setItems(r)}).catch(e=>{if(live)setError(e.message)}).finally(()=>{if(live)setLoading(false)});return()=>{live=false}},[search,category,page]);
 function choose(p:Product,checked:boolean){invalidate();setSelected(v=>{const n={...v};if(checked&&Object.keys(n).length<1000)n[p.id]=p;else if(!checked)delete n[p.id];return n})}
 function choosePage(checked:boolean){invalidate();setSelected(v=>{const n={...v};for(const p of items?.items||[]){if(checked&&Object.keys(n).length<1000)n[p.id]=p;else if(!checked)delete n[p.id]}return n})}
 async function request(action:'preview'|'commit'){
  if(action==='commit'&&!preview?.token)return;
  setBusy(true);setError('');
  try{
   let data:Record<string,unknown>|FormData;
   if(mode==='excel'){
    if(!file)throw Error('Choisissez un fichier Excel.');
    data=new FormData();data.set('file',file);data.set('action',action);if(preview?.token)data.set('token',preview.token);
   }else{
    data={action,token:preview?.token,rows:selectedList.map(p=>({operation:'add',reference:p.reference,name,factor,skip_existing:skipExisting,...(canPurchase&&cost!==''?{purchase_price:cost}:{}),...(canSale&&sale!==''?{sale_price:sale}:{})}))};
   }
   const path='/catalog/maintenance/'+(mode==='excel'?'excel/':'group/');
   if(action==='preview'){const r=await api<Preview>(path,data);setPreview(r);setPreviewPage(1);setOnlyErrors(!!r.stats.error)}
   else{const r=await api<Done>(path,data);onSaved(r.created+' conditionnement(s) créé(s), '+r.updated+' ligne(s) modifiée(s), '+r.unchanged+' inchangée(s).')}
  }catch(e){setError((e as Error).message);setPreview(null)}finally{setBusy(false)}
 }
 async function confirm(){
  if(!preview?.token)return;
  const r=await Swal.fire({title:'Appliquer les modifications ?',text:(preview.stats.create||0)+' création(s), '+(preview.stats.update||0)+' modification(s). Aucun mouvement de stock.',icon:'question',showCancelButton:true,confirmButtonText:'Appliquer',cancelButtonText:'Annuler',confirmButtonColor:'#0b6b54'});
  if(r.isConfirmed)await request('commit');
 }
 async function download(template=false){
  setBusy(true);setError('');
  try{
   const response=await apiResponse('/catalog/maintenance/export/?'+new URLSearchParams({q:search,category,page:exportPage,template:template?'1':'0'}));
   if(!response.ok){const e=await response.json();throw Error(e.detail||'Export impossible.')}
   const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download=template?'emostock_modele_maintenance.xlsx':'emostock_maintenance_catalogue.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 const rows=preview?.results.filter(r=>!onlyErrors||r.status==='error')||[],pages=Math.max(1,Math.ceil(rows.length/30)),current=Math.min(previewPage,pages);
 return <>
  <div className="page-heading"><div><button className="text-button" onClick={onBack} disabled={busy}><ArrowLeft size={17}/> Catalogue</button><h1>Conditionnements et tarifs</h1><p>Ajouter et actualiser le catalogue existant sans mouvement de stock.</p></div></div>
  <div className="catalog-tabs maintenance-tabs" role="tablist"><button role="tab" aria-selected={mode==='group'} className={mode==='group'?'active':''} disabled={busy} onClick={()=>{setMode('group');invalidate()}}><Layers size={18}/> Ajout groupé</button>{canExcel&&<button role="tab" aria-selected={mode==='excel'} className={mode==='excel'?'active':''} disabled={busy} onClick={()=>{setMode('excel');invalidate()}}><FileSpreadsheet size={18}/> Maintenance Excel</button>}</div>
  {error&&<div className="alert error" role="alert">{error}</div>}
  <section className="panel maintenance-panel">
   <div className="section-row"><div><h2>{mode==='group'?'Sélection des produits':'Export du catalogue'}</h2><p>{mode==='group'?'Sélectionnez les références ayant le même conditionnement.':'Filtrez les références à exporter ou téléchargez un modèle vide.'}</p></div></div>
   <div className="maintenance-filter">
    <div className="input-wrap"><Search size={17}/><input aria-label="Rechercher les produits" placeholder="Nom ou référence…" value={q} onChange={e=>setQ(e.target.value)} disabled={busy}/></div>
    <select className="filter-select" aria-label="Catégorie" value={category} onChange={e=>{setCategory(e.target.value);setPage(1)}} disabled={busy}><option value="">Toutes les catégories</option>{categories.filter(c=>c.active).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select>
   </div>
   {mode==='group'?<>
     <div className="maintenance-selection"><strong>{selectedList.length} sélectionné(s) sur 1 000 maximum</strong><button className="text-button" disabled={busy||!selectedList.length} onClick={()=>{setSelected({});invalidate()}}>Tout désélectionner</button></div>
     <label className="maintenance-product select-page"><input type="checkbox" checked={!!items?.items.length&&items.items.every(p=>!!selected[p.id])} onChange={e=>choosePage(e.target.checked)} disabled={busy||loading||!items?.items.length}/> Sélectionner cette page</label>
     {loading?<div className="loading-inline"><LoaderCircle className="spin" size={18}/> Chargement…</div>:items?.items.length?items.items.map(p=><label className="maintenance-product" key={p.id}><input type="checkbox" checked={!!selected[p.id]} onChange={e=>choose(p,e.target.checked)} disabled={busy||(!selected[p.id]&&selectedList.length>=1000)}/><span><strong>{p.name}</strong><small>{p.reference} · {p.unit}</small></span><small>{p.packaging_count} cond.</small></label>):<p className="muted">Aucun produit trouvé.</p>}
     {items&&<div className="pagination"><span>{items.total} produits · Page {items.page}/{items.pages}</span><div><button className="secondary compact" aria-label="Page précédente" disabled={busy||loading||items.page<=1} onClick={()=>setPage(items.page-1)}><ChevronLeft size={18}/></button><button className="secondary compact" aria-label="Page suivante" disabled={busy||loading||items.page>=items.pages} onClick={()=>setPage(items.page+1)}><ChevronRight size={18}/></button></div></div>}
    </>:<><p className="muted">{items?.total??0} produits correspondant aux filtres. Maximum 10 000 lignes par fichier. Pour les catalogues plus volumineux, choisir une tranche de 300 produits.</p><div className="maintenance-filter"><label>Tranche d’export<select className="filter-select" value={exportPage} onChange={e=>setExportPage(e.target.value)} disabled={busy}><option value="0">Tous les résultats (10 000 lignes max.)</option>{Array.from({length:Math.ceil((items?.total||0)/300)},(_,i)=><option value={i+1} key={i}>{i*300+1} à {Math.min((i+1)*300,items!.total)}</option>)}</select></label><button className="secondary" onClick={()=>download()} disabled={busy||loading||!items?.total}><Download size={17}/> Exporter</button><button className="secondary" onClick={()=>download(true)} disabled={busy}><FileSpreadsheet size={17}/> Modèle vide</button></div></>}
  </section>
  {mode==='group'?<section className="panel maintenance-panel"><h2>Conditionnement commun</h2><p className="muted">Sélectionnez une seule unité de base par lot. Les prix sont facultatifs. Un prix d’achat vide utilise le prix de base de chaque produit, s’il est connu.</p><div className="maintenance-fields"><label>Libellé *<PackagingNameSelect value={name} onChange={v=>{setName(v);invalidate()}} disabled={busy}/></label><label>Coefficient *<input className="filter-select" inputMode="decimal" placeholder="120" value={factor} onChange={e=>{setFactor(e.target.value);invalidate()}} disabled={busy}/></label>{canPurchase&&<label>Prix d’achat commun (F)<input className="filter-select" inputMode="numeric" placeholder="Auto si vide" value={cost} onChange={e=>{setCost(e.target.value);invalidate()}} disabled={busy}/></label>}{canSale&&<label>Prix de vente commun (F)<input className="filter-select" inputMode="numeric" placeholder="Facultatif" value={sale} onChange={e=>{setSale(e.target.value);invalidate()}} disabled={busy}/></label>}</div><label className="permission-check"><input type="checkbox" checked={skipExisting} disabled={busy} onChange={e=>{setSkipExisting(e.target.checked);invalidate()}}/> Ignorer les produits possédant déjà ce conditionnement (sans modifier leurs tarifs)</label></section>:<section className="panel maintenance-panel"><h2>Importer les modifications</h2><p className="muted">AJOUTER pour un nouveau conditionnement, MODIFIER pour un tarif existant, BASE pour le prix de référence. Les cellules vides conservent les valeurs ; EFFACER supprime un prix ou un code-barres. Pour changer un coefficient existant, ouvrez la fiche produit (Modifier le conditionnement).</p><label className="secondary upload-label"><Upload size={17}/> {file?file.name:'Choisir un fichier .xlsx'}<input className="visually-hidden" type="file" accept=".xlsx" onChange={e=>{setFile(e.target.files?.[0]||null);invalidate()}} disabled={busy}/></label></section>}
  {mode==='group'&&mixedUnits&&<div className="alert error" role="alert">Sélectionnez des produits ayant la même unité de base, ou utilisez Excel.</div>}<div className="maintenance-actions"><button className="secondary" onClick={()=>request('preview')} disabled={busy||(mode==='excel'?!file:!selectedList.length||!name.trim()||!factor.trim()||mixedUnits)}>{busy?<LoaderCircle className="spin" size={17}/>:<Search size={17}/>} Vérifier le lot</button></div>
  {preview&&<section className="panel maintenance-panel" aria-live="polite"><h2>Résultat de la vérification</h2><div className="maintenance-summary">{Object.entries(statusNames).map(([k,label])=><span key={k} className={'employee-badge '+(k==='error'?'disabled':'enabled')}>{preview.stats[k]||0} {label.toLowerCase()}</span>)}</div>{!!preview.stats.error&&<div role="alert" className="alert error">Corrigez les erreurs : aucune ligne ne sera enregistrée tant que le lot n’est pas entièrement valide.</div>}<label className="permission-check"><input type="checkbox" checked={onlyErrors} onChange={e=>{setOnlyErrors(e.target.checked);setPreviewPage(1)}}/> Afficher seulement les erreurs</label>{rows.slice((current-1)*30,current*30).map((r,i)=><article key={i} className="maintenance-result"><div><strong>Ligne {r.line} · {r.name||r.reference||'Référence inconnue'}</strong><small>{r.reference}{r.label?' · '+r.label:''}</small></div><span className={'employee-badge '+(r.status==='error'?'disabled':'enabled')}>{statusNames[r.status]}</span>{r.errors.map((m,j)=><p className="bulk-error" key={j}><AlertTriangle size={15}/>{m}</p>)}{r.warnings.map((m,j)=><p className="maintenance-warning" key={j}><AlertTriangle size={15}/>{m}</p>)}{r.changes.map(c=><small key={c.field} className="maintenance-change">{fieldNames[c.field]||c.field} : {c.before??'—'} → {c.after??'—'}</small>)}</article>)}<div className="pagination"><span>{rows.length} lignes · Page {current}/{pages}</span><div><button className="secondary compact" disabled={current<=1} aria-label="Résultats précédents" onClick={()=>setPreviewPage(current-1)}><ChevronLeft size={17}/></button><button className="secondary compact" disabled={current>=pages} aria-label="Résultats suivants" onClick={()=>setPreviewPage(current+1)}><ChevronRight size={17}/></button></div></div><div className="maintenance-actions"><button className="primary" disabled={busy||!preview.token||!(preview.stats.create||preview.stats.update)} onClick={confirm}><Check size={18}/> Appliquer le lot</button></div></section>}
 </>
}
