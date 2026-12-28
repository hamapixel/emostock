import {useEffect,useState,type ReactNode} from 'react';
import {ArrowRight,CalendarDays,CheckCircle2,Clock,FileText,LoaderCircle,ReceiptText,RefreshCw,ShoppingCart,UserRound,Wallet,CreditCard,Package,AlertTriangle,ChevronRight} from 'lucide-react';
import {api,type User} from './api';
import type {Target} from './Dashboard';
import './styles/seller.css';

type Destination='pos'|'new-quote'|'sales'|'quotes'|'cash'|'clients'|'debtors'|'stock'|'catalog';
type SaleItem={id:number;reference:string;customer:string;date:string;total:string;paid:string;balance:string;status:'paid'|'partial'|'unpaid'};
type QuoteItem={id:number;reference:string;customer:string;date:string;total:string;status:'open'|'converted'|'cancelled'};
type Workspace={
  today:string;from:string;to:string;
  sales:{count:number;net:string;new_credit:string;period_due:string;paid_count:number;partial_count:number;unpaid_count:number}|null;
  cash:{net:string;sales:string;debt:string;refund:string}|null;
  cash_session:{id:number;reference:string;status:'open'|'closed';business_date:string;overdue:boolean}|null;
  quotes:{count:number;open:number;total:string}|null;
  recent_sales:SaleItem[];recent_quotes:QuoteItem[];
};
const can=(u:User,p:string)=>u.is_owner||u.permissions.includes(p);
const dateNow=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Africa/Bamako',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const dayAgo=(day:string,n:number)=>new Date(Date.parse(day+'T12:00:00Z')-n*86400000).toISOString().slice(0,10);
const money=(v:string|number)=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0}).format(Number(v))+' F';
const showDate=(value:string)=>new Intl.DateTimeFormat('fr-FR',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'Africa/Bamako'}).format(new Date(value+'T12:00:00Z'));
const when=(value:string,showDay:boolean)=>new Intl.DateTimeFormat('fr-FR',{...(showDay?{day:'2-digit',month:'2-digit'}:{}),hour:'2-digit',minute:'2-digit',timeZone:'Africa/Bamako'}).format(new Date(value));
const saleStatuses={paid:'Payée',partial:'Partielle',unpaid:'Impayée'};
const quoteStatuses={open:'En cours',converted:'Convertie',cancelled:'Annulée'};
function Metric({label,value,icon,sub,tone=''}:{label:string;value:string;icon:ReactNode;sub?:string;tone?:string}){
  return <article className={'seller-metric '+tone}><span className="seller-metric-icon">{icon}</span><div><small>{label}</small><strong>{value}</strong>{sub&&<span>{sub}</span>}</div></article>;
}
function QuickAction({icon,label,description,onClick,primary=false}:{icon:ReactNode;label:string;description:string;onClick:()=>void;primary?:boolean}){
  return <button type="button" className={'seller-action'+(primary?' seller-action-primary':'')} onClick={onClick}><span className="seller-action-icon">{icon}</span><span className="seller-action-content"><strong>{label}</strong><small>{description}</small></span><ChevronRight size={18} className="seller-action-arrow"/></button>;
}
export default function SellerWorkspace({user,onNavigate,onOpen,saleDraft=false,quoteDraft=false}:{saleDraft?:boolean;quoteDraft?:boolean;user:User;onNavigate:(page:Destination)=>void;onOpen:(t:Target)=>void}){
  const [period,setPeriod]=useState('today'),[data,setData]=useState<Workspace|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[revision,setRevision]=useState(0);
  const today=dateNow();
  const from=period==='week'?dayAgo(today,6):period==='month'?today.slice(0,8)+'01':period==='yesterday'?dayAgo(today,1):today;
  const to=period==='yesterday'?from:today;
  useEffect(()=>{
    let live=true;
    setLoading(true);setError('');
    api<Workspace>('/reports/my-workspace/?'+new URLSearchParams({from,to})).then(result=>{if(live)setData(result)}).catch(e=>{if(live){setData(null);setError(e.message)}}).finally(()=>{if(live)setLoading(false)});
    return()=>{live=false};
  },[from,to,revision]);
  useEffect(()=>{const refresh=()=>setRevision(x=>x+1);const timer=setInterval(refresh,60000);window.addEventListener('cash-updated',refresh);window.addEventListener('stock-updated',refresh);return()=>{clearInterval(timer);window.removeEventListener('cash-updated',refresh);window.removeEventListener('stock-updated',refresh)}},[]);
  const sales=data?.sales,cash=data?.cash,quotes=data?.quotes,session=data?.cash_session;
  const cashAllowed=can(user,'cash.manage_own')||can(user,'cash.view_all');
  const viewSales=can(user,'sales.view_own')||can(user,'sales.view_all');
  const cashStatus=session?.overdue?'Caisse à clôturer':session?.status==='open'?'Caisse ouverte':session?.status==='closed'?'Caisse clôturée':'Caisse non ouverte';
  const ready=session?.status==='open'&&!session.overdue;
  const dateLabel=data?.today||today;
  return <section className="seller-workspace">
    <header className="seller-heading"><div><h1>Mon espace vendeur</h1><p><CalendarDays size={15}/> {showDate(dateLabel)}</p></div><button className="secondary seller-refresh" onClick={()=>setRevision(x=>x+1)} disabled={loading} aria-label="Actualiser mon activité"><RefreshCw className={loading?'spin':''} size={18}/> Actualiser</button></header>
    <section className="seller-welcome">
      <div className="seller-welcome-identity"><span className="seller-avatar"><UserRound size={28}/></span><div><p>Bienvenue</p><h2>{user.name}</h2><small>{user.role}</small></div></div>
      {cashAllowed&&<button className="seller-cash-state" onClick={()=>onNavigate('cash')}>
        <span className={'seller-cash-symbol '+(ready?'ready':'attention')}>{ready?<CheckCircle2 size={22}/>:<Wallet size={22}/>}</span><span><strong>{data?cashStatus:'Ma caisse'}</strong><small>{session?.reference||(can(user,'cash.manage_own')?'Gérer ma caisse':'Consulter ma caisse')}</small></span><ArrowRight size={18}/>
      </button>}
    </section>
    <section className="seller-quick"><h2>Opérations rapides</h2><div className="seller-actions">
      {can(user,'sales.create')&&<QuickAction icon={<ShoppingCart size={22}/>} label={saleDraft?'Reprendre la vente':'Nouvelle vente'} description={saleDraft?'Brouillon conservé':'Ouvrir le POS'} onClick={()=>onNavigate('pos')} primary/>}
      {can(user,'quotes.manage')&&<QuickAction icon={<FileText size={22}/>} label={quoteDraft?'Reprendre la proforma':'Nouvelle proforma'} description={quoteDraft?'Brouillon conservé':'Préparer un devis'} onClick={()=>onNavigate('new-quote')}/>}
      {cashAllowed&&<QuickAction icon={<Wallet size={22}/>} label="Ma caisse" description="Mouvements et clôture" onClick={()=>onNavigate('cash')}/>}
      {can(user,'clients.view')&&<QuickAction icon={<UserRound size={22}/>} label="Clients" description="Fiches et règlements" onClick={()=>onNavigate('clients')}/>}
      {can(user,'clients.view')&&<QuickAction icon={<CreditCard size={22}/>} label="Débiteurs" description="Factures et encaissements" onClick={()=>onNavigate('debtors')}/>}
      {can(user,'products.view')&&<QuickAction icon={<Package size={22}/>} label="Produits" description="Consulter le catalogue" onClick={()=>onNavigate('catalog')}/>}
      {can(user,'stock.view')&&<QuickAction icon={<Package size={22}/>} label="Disponibilité" description="Consulter les stocks" onClick={()=>onNavigate('stock')}/>}
    </div></section>
    <section className="seller-performance">
      <div className="seller-section-heading"><h2>Mon activité</h2><div className="seller-periods" role="group" aria-label="Période de mon activité">{[['today','Aujourd’hui'],['yesterday','Hier'],['week','7 jours'],['month','Ce mois']].map(([id,label])=><button key={id} className={period===id?'selected':''} type="button" aria-pressed={period===id} onClick={()=>{if(period!==id){setData(null);setPeriod(id)}}}>{label}</button>)}</div></div>
      {error&&<div className="alert error" role="alert"><AlertTriangle size={18}/>{error}<button className="secondary compact" onClick={()=>setRevision(x=>x+1)}>Réessayer</button></div>}
      {!data&&loading?<div className="panel loading-inline"><LoaderCircle size={22} className="spin"/> Chargement…</div>:data&&<>
        <div className="seller-metrics">
          {sales&&<><Metric label="Mes ventes nettes" value={money(sales.net)} sub={sales.count+' vente(s)'} icon={<ReceiptText size={21}/>} tone="main"/><Metric label="Crédits accordés" value={money(sales.new_credit)} sub={'Reste à payer : '+money(sales.period_due)} icon={<CreditCard size={21}/>}/></>}
          {cash&&<><Metric label="Mes encaissements nets" value={money(cash.net)} sub={'Ventes : '+money(cash.sales)} icon={<Wallet size={21}/>} tone="main"/><Metric label="Dettes encaissées" value={money(cash.debt)} sub="Règlements clients" icon={<CheckCircle2 size={21}/>}/></>}
          {quotes&&<Metric label="Mes proformas" value={money(quotes.total)} sub={quotes.count+' document(s) · '+quotes.open+' en cours'} icon={<FileText size={21}/>}/>}
          {sales&&<Metric label="Factures à régler" value={String(sales.partial_count+sales.unpaid_count)} sub={sales.partial_count+' partielle(s) · '+sales.unpaid_count+' impayée(s)'} icon={<Clock size={21}/>}/>}
        </div>
        {!sales&&!cash&&!quotes&&<div className="panel empty">Aucun indicateur autorisé.</div>}
        <div className="seller-activity-grid">
          {viewSales&&<section className="panel seller-recent"><div className="seller-recent-header"><div><h2>Mes ventes récentes</h2><small>Factures de la période sélectionnée</small></div><button className="text-button" onClick={()=>onNavigate('sales')}>Toutes <ArrowRight size={15}/></button></div>
            {data.recent_sales.length===0?<div className="seller-empty"><ReceiptText size={26}/><strong>Aucune vente sur cette période</strong></div>:data.recent_sales.map(s=><button key={s.id} className="seller-recent-row" onClick={()=>onOpen({kind:'sale',id:s.id})}><span className="seller-row-icon"><ReceiptText size={19}/></span><span className="seller-row-info"><strong>{s.reference}</strong><small>{s.customer} · {when(s.date,period!=='today')}</small><span className={'seller-status '+s.status}>{saleStatuses[s.status]}</span></span><span className="seller-row-value"><strong>{money(s.total)}</strong>{Number(s.balance)>0&&<small>Reste : {money(s.balance)}</small>}</span><ChevronRight size={17}/></button>)}
          </section>}
          {can(user,'quotes.manage')&&<section className="panel seller-recent"><div className="seller-recent-header"><div><h2>Mes proformas récentes</h2><small>Documents de la période sélectionnée</small></div><button className="text-button" onClick={()=>onNavigate('quotes')}>Toutes <ArrowRight size={15}/></button></div>
            {data.recent_quotes.length===0?<div className="seller-empty"><FileText size={26}/><strong>Aucune proforma sur cette période</strong></div>:data.recent_quotes.map(q=><button key={q.id} className="seller-recent-row" onClick={()=>onOpen({kind:'quote',id:q.id})}><span className="seller-row-icon"><FileText size={19}/></span><span className="seller-row-info"><strong>{q.reference}</strong><small>{q.customer} · {when(q.date,period!=='today')}</small><span className={'seller-status '+q.status}>{quoteStatuses[q.status]}</span></span><span className="seller-row-value"><strong>{money(q.total)}</strong></span><ChevronRight size={17}/></button>)}
          </section>}
        </div>
      </>}
    </section>
  </section>;
}
