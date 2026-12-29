import {useEffect,useRef,useState} from 'react';
import {AlertTriangle,Bell,Boxes,Check,CheckCheck,CheckCircle2,ChevronLeft,ChevronRight,Clock3,RefreshCw,Wallet,X} from 'lucide-react';
import {api,type User} from '../api';
import './notifications.css';

type View='unread'|'read';
type Source='stock'|'cash_overdue'|'cash_difference';
type Status={id:number;source:Source;read_at:string|null;active:boolean;date:string};
type StockAlert=Status & {source:'stock';kind:'out'|'low';product:string;warehouse:string;quantity:string;threshold:string;unit:string};
type CashAlert=Status & {source:'cash_overdue'|'cash_difference';kind:'overdue'|'difference';reference:string;user:string;difference:string|null};
type Alert=StockAlert|CashAlert;
type Bucket<T>={count:number;unread_count:number;read_count:number;items:T[];page:number;pages:number};
type NotificationData={view:View;unread_count:number;read_count:number;stock:Bucket<StockAlert>|null;cash:Bucket<CashAlert>|null};
const number=(v:string)=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:6}).format(Number(v));
const day=(value:string)=>new Intl.DateTimeFormat('fr-FR',{day:'2-digit',month:'2-digit',year:'numeric',timeZone:'Africa/Bamako'}).format(new Date(value.length===10?value+'T12:00:00Z':value));
const time=(value:string)=>new Intl.DateTimeFormat('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Africa/Bamako'}).format(new Date(value));
const title=(a:Alert)=>a.kind==='out'?'Rupture de stock':a.kind==='low'?'Stock faible':a.kind==='overdue'?'Caisse non clôturée':'Écart de caisse';

export function NotificationFilters({view,unread,read,onChange,onMarkAll,disabled}:{view:View;unread:number;read:number;onChange:(view:View)=>void;onMarkAll:()=>void;disabled:boolean}){
 return <div className="notification-controls">
  <div className="notification-filters" role="group" aria-label="Filtrer les notifications">
   <button type="button" aria-pressed={view==='unread'} onClick={()=>onChange('unread')}>Non lues <span>{unread}</span></button>
   <button type="button" aria-pressed={view==='read'} onClick={()=>onChange('read')}>Lues <span>{read}</span></button>
  </div>
  {unread>0&&<button className="notification-mark-all" type="button" disabled={disabled} onClick={onMarkAll}><CheckCheck size={17}/> Tout marquer comme lu</button>}
 </div>
}

export function NotificationRow({alert:a,onDetails,onRead,disabled}:{alert:Alert;onDetails:()=>void;onRead:()=>void;disabled:boolean}){
 const isStock=a.source==='stock',isRead=!!a.read_at;
 return <div className={'notification-row'+(!isRead?' unread':'')}>
  <button type="button" className="notification-item" onClick={onDetails}>
   <span className={'notification-symbol '+(!a.active?'':a.kind==='out'||a.kind==='difference'?'danger':'warning')}>{!a.active?<CheckCircle2 size={20}/>:a.kind==='overdue'?<Clock3 size={20}/>:<AlertTriangle size={20}/>}</span>
   <span className="notification-item-text">
    <strong>{title(a)}</strong>
    {isStock?<><span>{a.product}</span><small>{a.warehouse}{a.active?' · '+number(a.quantity)+' '+a.unit+' disponibles (seuil : '+number(a.threshold)+')':''}</small><time dateTime={a.date}>{time(a.date)}</time></>:<><span>{a.user} · {day(a.date)}</span><small>{a.reference}{a.difference!==null?' · Écart : '+number(a.difference)+' F':''}</small></>}
   </span><ChevronRight size={16}/>
  </button>
  <div className="notification-row-footer">
   <span className={'notification-state'+(!isRead?' unread':'')}>{isRead?<Check size={14}/>:<span className="notification-dot"/>}{isRead?'Lue':'Non lue'}</span>
   {!a.active&&<span className="notification-resolved">Résolue</span>}
   {isRead&&a.read_at?<time dateTime={a.read_at} className="notification-read-date">Le {time(a.read_at)}</time>:<button type="button" className="notification-mark" aria-label={'Marquer comme lue : '+title(a)+' · '+(isStock?a.product:a.reference)} disabled={disabled} onClick={onRead}><Check size={16}/> Marquer comme lue</button>}
  </div>
 </div>
}

function NotificationPager({bucket,onPage,disabled}:{bucket:Bucket<Alert>;onPage:(p:number)=>void;disabled:boolean}){
 if(bucket.pages<=1)return null;
 return <div className="notification-pager"><button className="icon-button" type="button" aria-label="Page précédente" disabled={disabled||bucket.page<=1} onClick={()=>onPage(bucket.page-1)}><ChevronLeft size={18}/></button><span>Page {bucket.page} / {bucket.pages}</span><button className="icon-button" type="button" aria-label="Page suivante" disabled={disabled||bucket.page>=bucket.pages} onClick={()=>onPage(bucket.page+1)}><ChevronRight size={18}/></button></div>
}

export default function NotificationCenter({user,open,onOpenChange,onStock,onCashAlerts,onCash}:{user:User;open:boolean;onOpenChange:(v:boolean)=>void;onStock:()=>void;onCashAlerts:()=>void;onCash:(id:number)=>void}){
 const [data,setData]=useState<{account:string;value:NotificationData}|null>(null),[error,setError]=useState(false),[busy,setBusy]=useState(false),[version,setVersion]=useState(0);
 const [view,setView]=useState<View>('unread'),[stockPage,setStockPage]=useState(1),[cashPage,setCashPage]=useState(1),[marking,setMarking]=useState(false),[markError,setMarkError]=useState('');
 const writeLock=useRef(false),wrap=useRef<HTMLDivElement>(null),bell=useRef<HTMLButtonElement>(null);
 const canStock=user.is_owner||user.permissions.includes('stock.view');
 const canCash=user.is_owner||user.permissions.includes('cash.manage_own')||user.permissions.includes('cash.view_all');
 const enabled=canStock||canCash;
 useEffect(()=>{
  if(!enabled){setData(null);return}
  let live=true,inFlight=false;
  async function refresh(){if(inFlight)return;inFlight=true;setBusy(true);try{const r=await api<NotificationData>('/notifications/?view='+view+'&stock_page='+stockPage+'&cash_page='+cashPage);if(live){setData({account:user.username,value:r});setError(false)}}catch{if(live)setError(true)}finally{inFlight=false;if(live)setBusy(false)}}
  void refresh();
  const timer=setInterval(refresh,30000);
  window.addEventListener('stock-updated',refresh);window.addEventListener('cash-updated',refresh);window.addEventListener('online',refresh);
  return()=>{live=false;clearInterval(timer);window.removeEventListener('stock-updated',refresh);window.removeEventListener('cash-updated',refresh);window.removeEventListener('online',refresh)};
 },[enabled,user.username,canStock,canCash,version,view,stockPage,cashPage]);
 useEffect(()=>{if(!open)return;
  const outside=(e:PointerEvent)=>{if(!wrap.current?.contains(e.target as Node))onOpenChange(false)};
  const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'){onOpenChange(false);bell.current?.focus()}};
  document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape);
  return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape)};
 },[open,onOpenChange]);
 async function markRead(alert?:Alert){
  if(writeLock.current)return;
  writeLock.current=true;setMarking(true);setMarkError('');
  try{
   await api('/notifications/read/',alert?{source:alert.source,id:alert.id}:{all:true});
   if(!alert){setStockPage(1);setCashPage(1)}
  }catch(e){setMarkError((e as Error).message||'La lecture n’a pas pu être enregistrée.')}
  finally{writeLock.current=false;setMarking(false);setVersion(v=>v+1)}
 }
 if(!enabled)return null;
 const snapshot=data?.account===user.username?data.value:null;
 const unread=(canStock?snapshot?.stock?.unread_count||0:0)+(canCash?snapshot?.cash?.unread_count||0:0);
 const read=(canStock?snapshot?.stock?.read_count||0:0)+(canCash?snapshot?.cash?.read_count||0:0);
 const current=snapshot?.view===view?snapshot:null;
 const stock=canStock?current?.stock:null,cash=canCash?current?.cash:null,count=(stock?.count||0)+(cash?.count||0);
 const locked=busy||marking;
 return <div className="notifications-wrapper notification-center" ref={wrap}>
  <button ref={bell} className="icon-button stock-bell" type="button" aria-label={'Notifications : '+unread+' non lues'} aria-expanded={open} aria-controls="notification-center-panel" onClick={()=>{onOpenChange(!open);if(!open)setVersion(v=>v+1)}}><Bell size={21}/>{unread>0&&<span>{unread>99?'99+':unread}</span>}</button>
  {open&&<section className="notification-panel" id="notification-center-panel" aria-label="Notifications">
    <header className="notification-heading"><div><h2>Notifications</h2><p>{snapshot?unread+' non lue'+(unread!==1?'s':''):'Alertes de votre espace'}</p></div><button className="icon-button" type="button" aria-label="Actualiser les notifications" disabled={locked} onClick={()=>setVersion(v=>v+1)}><RefreshCw size={18} className={busy?'spin':''}/></button><button className="icon-button" type="button" aria-label="Fermer les notifications" onClick={()=>{onOpenChange(false);bell.current?.focus()}}><X size={20}/></button></header>
    <NotificationFilters view={view} unread={unread} read={read} disabled={locked} onChange={next=>{setView(next);setStockPage(1);setCashPage(1);setMarkError('')}} onMarkAll={()=>void markRead()}/>
    <div className="notification-body" aria-busy={busy||marking}>
      {error&&<div className="notification-error" role="status"><AlertTriangle size={17}/><span>{snapshot?'Dernières alertes connues. Actualisation indisponible.':'Impossible de charger les alertes.'}</span></div>}
      {markError&&<div className="notification-error" role="alert"><AlertTriangle size={17}/><span>{markError}</span></div>}
      {!current&&!error&&<p className="notification-empty">Chargement…</p>}
      {current&&count===0&&!error&&<div className="notification-empty"><CheckCircle2 size={27}/><strong>{view==='unread'?'Aucune notification non lue':'Aucune notification lue'}</strong></div>}
      {stock&&stock.count>0&&<div className="notification-group"><div className="notification-group-title"><Boxes size={17}/><strong>Stocks</strong><span>{stock.count}</span></div>{stock.items.map(a=><NotificationRow key={a.source+':'+a.id} alert={a} onDetails={onStock} onRead={()=>void markRead(a)} disabled={locked}/>)}<NotificationPager bucket={stock} onPage={setStockPage} disabled={locked}/><button type="button" className="notification-all" onClick={onStock}>Toutes les alertes de stock <ChevronRight size={16}/></button></div>}
      {cash&&cash.count>0&&<div className="notification-group"><div className="notification-group-title"><Wallet size={17}/><strong>Caisses</strong><span>{cash.count}</span></div>{cash.items.map(a=><NotificationRow key={a.source+':'+a.id} alert={a} onDetails={()=>onCash(a.id)} onRead={()=>void markRead(a)} disabled={locked}/>)}<NotificationPager bucket={cash} onPage={setCashPage} disabled={locked}/><button type="button" className="notification-all" onClick={onCashAlerts}>Toutes les alertes de caisse <ChevronRight size={16}/></button></div>}
    </div>
  </section>}
 </div>
}
