import {useEffect,useRef,useState,type ReactNode} from 'react';
import {createPortal,flushSync} from 'react-dom';
import {ArrowLeft,FileText,LoaderCircle,Printer} from 'lucide-react';
import type {Brand} from './api';

const dateTime=(value:string)=>new Intl.DateTimeFormat('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Africa/Bamako'}).format(new Date(value));

/** Reusable, isolated document preview. The same sheet is rendered and printed. */
export default function DocumentPreview({onClose,branding,title,reference,printedBy,status,children,loading,error}:{onClose:()=>void;branding?:Brand;title:string;reference?:string;printedBy:string;status?:{label:string;kind:string};children?:ReactNode;loading:boolean;error:string}){
 const [printedAt,setPrintedAt]=useState(()=>new Date().toISOString()),[loadedLogo,setLoadedLogo]=useState<string|null>(null),[failedLogo,setFailedLogo]=useState<string|null>(null);
 const closeRef=useRef<HTMLButtonElement>(null),dialogRef=useRef<HTMLDivElement>(null),closeHandler=useRef(onClose);
 const initialScroll=useRef({x:window.scrollX,y:window.scrollY}),initialFocus=useRef(document.activeElement instanceof HTMLElement?document.activeElement:null);
 closeHandler.current=onClose;
 useEffect(()=>{
  const previousOverflow=document.body.style.overflow;document.body.style.overflow='auto';
  window.scrollTo(0,0);closeRef.current?.focus({preventScroll:true});
  function keydown(e:KeyboardEvent){
   if(e.key==='Escape'){e.preventDefault();closeHandler.current()}
   if(e.key==='Tab'){
    const items=Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),[tabindex="0"]')||[]);
    if(!items.length)return;const first=items[0],last=items[items.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}
   }
  }
  document.addEventListener('keydown',keydown);
  return()=>{document.removeEventListener('keydown',keydown);document.body.style.overflow=previousOverflow;requestAnimationFrame(()=>{if(!document.querySelector('.document-preview-overlay')){window.scrollTo(initialScroll.current.x,initialScroll.current.y);initialFocus.current?.focus({preventScroll:true})}})};
 },[]);
 const ready=!loading&&!error&&!!branding&&(!branding.logo_url||loadedLogo===branding.logo_url||failedLogo===branding.logo_url);
 function print(){if(!ready)return;flushSync(()=>setPrintedAt(new Date().toISOString()));window.print()}
 return createPortal(<div className="document-preview-overlay" role="presentation"><div ref={dialogRef} className="document-preview" role="dialog" aria-modal="true" aria-labelledby="document-preview-title">
 <header className="document-preview-toolbar"><button ref={closeRef} className="secondary" onClick={onClose}><ArrowLeft size={18}/><span>Fermer</span></button><div className="document-preview-heading"><FileText size={21}/><div><h2 id="document-preview-title">Aperçu avant impression</h2><p>{reference||'Document'} · A4 portrait</p></div></div><button className="primary" disabled={!ready} onClick={print}><Printer size={18}/> Imprimer</button></header>
 <div className="document-preview-scroll">{loading?<div className="document-preview-feedback"><LoaderCircle size={24} className="spin"/> Préparation du document…</div>:error?<div className="alert error" role="alert">{error}</div>:branding&&<article className="document-paper" aria-label={title}>
 <div className="document-paper-header"><div className="document-company">{branding.logo_url&&failedLogo!==branding.logo_url&&<img key={branding.logo_url} src={branding.logo_url} alt="Logo de l’entreprise" onLoad={()=>setLoadedLogo(branding.logo_url)} onError={()=>setFailedLogo(branding.logo_url)}/>}<div><strong>{branding.company_name||branding.app_name}</strong>{branding.address&&<span>{branding.address}</span>}{branding.phone&&<span>Tél. : {branding.phone}</span>}</div></div><div className="document-paper-identity"><h1>{title}</h1><strong>{reference}</strong>{status&&<span className={'document-paper-status '+status.kind}>{status.label}</span>}</div></div>
 {failedLogo&&<p className="document-image-warning" role="status">Le logo n’a pas pu être chargé. Le document reste imprimable.</p>}
 {children}<footer className="document-paper-footer"><span>Imprimé par : <strong>{printedBy}</strong></span><span>{dateTime(printedAt)}</span></footer>
 </article>}</div></div></div>,document.body)
}
