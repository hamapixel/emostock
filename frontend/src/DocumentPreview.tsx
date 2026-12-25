import './styles/documents.css';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {createPortal,flushSync} from 'react-dom';
import {ArrowLeft,FileText,LoaderCircle,Printer} from 'lucide-react';
import type {Brand} from './api';

const dateTime=(value:string)=>new Intl.DateTimeFormat('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Africa/Bamako'}).format(new Date(value));

/** Normal documents fit the sheet; wide tables can be scrolled without moving the whole page. */
export function DocumentTable({className,children}:{className:string;children:ReactNode}){
 return <div className="document-table-scroll" role="region" aria-label="Tableau du document" tabIndex={0}><table className={className}>{children}</table></div>
}

/** Reusable, isolated document preview. The same sheet is rendered and printed. */
export default function DocumentPreview({onClose,branding,title,reference,printedBy,status,children,loading,error}:{onClose:()=>void;branding?:Brand;title:string;reference?:string;printedBy:string;status?:{label:string;kind:string};children?:ReactNode;loading:boolean;error:string}){
 const [format,setFormat]=useState<"A4"|"A5">("A4"),[formatEdited,setFormatEdited]=useState(false),[loadedHeader,setLoadedHeader]=useState<string|null>(null),[failedHeader,setFailedHeader]=useState<string|null>(null);
 useEffect(()=>{if(branding&&!formatEdited)setFormat(branding.document_format||"A4")},[branding?.document_format,formatEdited]);
 const headerUrl=branding?.document_header_url;
 const customHeader=!!headerUrl&&failedHeader!==headerUrl;
 const [printedAt,setPrintedAt]=useState(()=>new Date().toISOString()),[loadedLogo,setLoadedLogo]=useState<string|null>(null),[failedLogo,setFailedLogo]=useState<string|null>(null);
 const closeRef=useRef<HTMLButtonElement>(null),dialogRef=useRef<HTMLDivElement>(null),closeHandler=useRef(onClose);
 const initialContent=useRef({node:document.querySelector<HTMLElement>(".content"),top:document.querySelector<HTMLElement>(".content")?.scrollTop||0});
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
  return()=>{document.removeEventListener('keydown',keydown);document.body.style.overflow=previousOverflow;requestAnimationFrame(()=>{if(!document.querySelector('.document-preview-overlay')){window.scrollTo(initialScroll.current.x,initialScroll.current.y);if(initialContent.current.node)initialContent.current.node.scrollTop=initialContent.current.top;initialFocus.current?.focus({preventScroll:true})}})};
 },[]);
 const ready=!loading&&!error&&!!branding&&(!headerUrl||loadedHeader===headerUrl||failedHeader===headerUrl)&&(customHeader||!branding.logo_url||loadedLogo===branding.logo_url||failedLogo===branding.logo_url);
 function print(){if(!ready)return;flushSync(()=>setPrintedAt(new Date().toISOString()));window.print()}
 return createPortal(<div className="document-preview-overlay" role="presentation"><style>{'@page { size: '+format+' portrait; margin: '+(format==='A5'?'10mm':'12mm')+'; }'}</style><div ref={dialogRef} className="document-preview" role="dialog" aria-modal="true" aria-labelledby="document-preview-title">
 <header className="document-preview-toolbar"><button ref={closeRef} className="secondary" onClick={onClose}><ArrowLeft size={18}/><span>Fermer</span></button><div className="document-preview-heading"><FileText size={21}/><div><h2 id="document-preview-title">Aperçu avant impression</h2><p>{reference||'Document'} · {format} portrait</p></div></div><div className="document-preview-actions"><select className="filter-select" aria-label="Format de papier" value={format} onChange={e=>{setFormatEdited(true);setFormat(e.target.value==="A5"?"A5":"A4")}}><option>A4</option><option>A5</option></select><button className="primary" disabled={!ready} onClick={print}><Printer size={18}/> Imprimer</button></div></header>
 <div className="document-preview-scroll">{loading?<div className="document-preview-feedback"><LoaderCircle size={24} className="spin"/> Préparation du document…</div>:error?<div className="alert error" role="alert">{error}</div>:branding&&<article className={"document-paper document-"+format.toLowerCase()+(branding.document_font==="large"?" document-large-font":"")} aria-label={title}>
 {customHeader&&<img className="document-custom-header" src={headerUrl!} alt="En-tête de l’entreprise" onLoad={()=>setLoadedHeader(headerUrl!)} onError={()=>setFailedHeader(headerUrl!)}/>}
 <div className={"document-paper-header"+(customHeader?" custom-header-identity":"")}><div className="document-company">{!customHeader&&branding.logo_url&&failedLogo!==branding.logo_url&&<img key={branding.logo_url} src={branding.logo_url} alt="Logo de l’entreprise" onLoad={()=>setLoadedLogo(branding.logo_url)} onError={()=>setFailedLogo(branding.logo_url)}/>}<div>{!customHeader&&<><strong>{branding.company_name||branding.app_name}</strong>{branding.address&&<span>{branding.address}</span>}{branding.phone&&<span>Tél. : {branding.phone}</span>}</>}{branding.company_tax_id&&<span>NIF : {branding.company_tax_id}</span>}{branding.company_registration&&<span>RCCM : {branding.company_registration}</span>}</div></div><div className="document-paper-identity"><h1>{title}</h1><strong>{reference}</strong>{status&&<span className={'document-paper-status '+status.kind}>{status.label}</span>}</div></div>
 {failedHeader===headerUrl&&headerUrl&&<p className="document-image-warning" role="status">En-tête indisponible : identité standard utilisée.</p>}{failedLogo&&!customHeader&&<p className="document-image-warning" role="status">Le logo n’a pas pu être chargé. Le document reste imprimable.</p>}
 {children}<footer className="document-paper-footer">{branding.document_footer&&<p className="document-custom-footer">{branding.document_footer}</p>}<div className="document-print-attribution"><span>Imprimé par : <strong>{printedBy}</strong></span><span>{dateTime(printedAt)}</span></div></footer>
 </article>}</div></div></div>,document.body)
}
