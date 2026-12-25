import {useEffect,useRef,useState} from 'react';
import {AlertTriangle,Bell,Boxes,CheckCircle2,ChevronRight,Clock3,RefreshCw,Wallet,X} from 'lucide-react';
import {api,type User} from '../api';
import './notifications.css';

type StockAlert={id:number;kind:'out'|'low';product:string;warehouse:string;quantity:string;threshold:string;unit:string;date:string};
type CashAlert={id:number;kind:'overdue'|'difference';reference:string;user:string;date:string;difference:string|null};
type Bucket<T>={count:number;items:T[]};
type NotificationData={stock:Bucket<StockAlert>|null;cash:Bucket<CashAlert>|null};
const number=(v:string)=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:6}).format(Number(v));
const day=(value:string)=>new Intl.DateTimeFormat('fr-FR',{day:'2-digit',month:'2-digit',year:'numeric',timeZone:'Africa/Bamako'}).format(new Date(value.length===10?value+'T12:00:00Z':value));
const time=(value:string)=>new Intl.DateTimeFormat('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Africa/Bamako'}).format(new Date(value));

export default function NotificationCenter({user,open,onOpenChange,onStock,onCashAlerts,onCash}:{user:User;open:boolean;onOpenChange:(v:boolean)=>void;onStock:()=>void;onCashAlerts:()=>void;onCash:(id:number)=>void}){
 const [data,setData]=useState<NotificationData|null>(null),[error,setError]=useState(false),[busy,setBusy]=useState(false),[version,setVersion]=useState(0);
 const wrap=useRef<HTMLDivElement>(null),bell=useRef<HTMLButtonElement>(null);
 const canStock=user.is_owner||user.permissions.includes('stock.view');
 const canCash=user.is_owner||user.permissions.includes('cash.manage_own')||user.permissions.includes('cash.view_all');
 const enabled=canStock||canCash;
 useEffect(()=>{
  if(!enabled){setData(null);return}
  let live=true,inFlight=false;
  async function refresh(){if(inFlight)return;inFlight=true;setBusy(true);try{const r=await api<NotificationData>('/notifications/');if(live){setData(r);setError(false)}}catch{if(live)setError(true)}finally{inFlight=false;if(live)setBusy(false)}}
  void refresh();
  const timer=setInterval(refresh,30000);
  window.addEventListener('stock-updated',refresh);window.addEventListener('cash-updated',refresh);window.addEventListener('online',refresh);
  return()=>{live=false;clearInterval(timer);window.removeEventListener('stock-updated',refresh);window.removeEventListener('cash-updated',refresh);window.removeEventListener('online',refresh)};
 },[enabled,user.username,canStock,canCash,version]);
 useEffect(()=>{if(!open)return;
  const outside=(e:PointerEvent)=>{if(!wrap.current?.contains(e.target as Node))onOpenChange(false)};
  const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'){onOpenChange(false);bell.current?.focus()}};
  document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape);
  return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape)};
 },[open,onOpenChange]);
 if(!enabled)return null;
 const stock=canStock?data?.stock:null,cash=canCash?data?.cash:null,count=(stock?.count||0)+(cash?.count||0);
 return <div className="notifications-wrapper notification-center" ref={wrap}>
  <button ref={bell} className="icon-button stock-bell" type="button" aria-label={'Notifications : '+count} aria-expanded={open} aria-controls="notification-center-panel" onClick={()=>{onOpenChange(!open);if(!open)setVersion(v=>v+1)}}><Bell size={21}/>{count>0&&<span>{count>99?'99+':count}</span>}</button>
  {open&&<section className="notification-panel" id="notification-center-panel" aria-label="Notifications">
    <header className="notification-heading"><div><h2>Notifications</h2><p>{data?count+' alerte'+(count!==1?'s':'')+' à traiter':'Alertes de votre espace'}</p></div><button className="icon-button" type="button" aria-label="Actualiser les notifications" disabled={busy} onClick={()=>setVersion(v=>v+1)}><RefreshCw size={18} className={busy?'spin':''}/></button><button className="icon-button" type="button" aria-label="Fermer les notifications" onClick={()=>{onOpenChange(false);bell.current?.focus()}}><X size={20}/></button></header>
    <div className="notification-body">
      {error&&<div className="notification-error" role="status"><AlertTriangle size={17}/><span>{data?'Dernières alertes connues. Actualisation indisponible.':'Impossible de charger les alertes.'}</span></div>}
      {!data&&!error&&<p className="notification-empty">Chargement…</p>}
      {data&&count===0&&!error&&<div className="notification-empty"><CheckCircle2 size={27}/><strong>Aucune alerte à traiter</strong></div>}
      {stock&&stock.count>0&&<div className="notification-group"><div className="notification-group-title"><Boxes size={17}/><strong>Stocks</strong><span>{stock.count}</span></div>{stock.items.map(a=><button type="button" className="notification-item" key={a.id} onClick={onStock}><span className={'notification-symbol '+(a.kind==='out'?'danger':'warning')}><AlertTriangle size={20}/></span><span className="notification-item-text"><strong>{a.kind==='out'?'Rupture de stock':'Stock faible'}</strong><span>{a.product}</span><small>{a.warehouse} · {number(a.quantity)} {a.unit} disponibles (seuil : {number(a.threshold)})</small><time dateTime={a.date}>{time(a.date)}</time></span><ChevronRight size={16}/></button>)}<button type="button" className="notification-all" onClick={onStock}>Toutes les alertes de stock <ChevronRight size={16}/></button></div>}
      {cash&&cash.count>0&&<div className="notification-group"><div className="notification-group-title"><Wallet size={17}/><strong>Caisses</strong><span>{cash.count}</span></div>{cash.items.map(a=><button type="button" className="notification-item" key={a.id} onClick={()=>onCash(a.id)}><span className={'notification-symbol '+(a.kind==='overdue'?'warning':'danger')}>{a.kind==='overdue'?<Clock3 size={20}/>:<AlertTriangle size={20}/>}</span><span className="notification-item-text"><strong>{a.kind==='overdue'?'Caisse non clôturée':'Écart de caisse'}</strong><span>{a.user} · {day(a.date)}</span><small>{a.reference}{a.difference!==null?' · Écart : '+number(a.difference)+' F':''}</small></span><ChevronRight size={16}/></button>)}<button type="button" className="notification-all" onClick={onCashAlerts}>Toutes les alertes de caisse <ChevronRight size={16}/></button></div>}
    </div>
  </section>}
 </div>
}
