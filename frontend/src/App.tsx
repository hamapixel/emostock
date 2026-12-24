import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, Building2, CheckCircle2, ChevronDown, Eye, EyeOff, ImagePlus, LayoutDashboard, LoaderCircle, LockKeyhole, LogOut, Menu, Monitor, Moon, Package, Settings2, ShieldCheck, Sun, UserRound, Users, X, CircleHelp } from 'lucide-react';
const Employees = lazy(() => import('./Employees'));
const Catalog = lazy(() => import('./Catalog'));
import {api,type Brand,type Bootstrap,type Challenge,type User} from './api';
type Theme='light'|'dark'|'auto';
const defaultBrand:Brand={app_name:'EMOSTOCK',company_name:'',logo_url:null};
function BrandMark({brand,small=false}:{brand:Brand;small?:boolean}){
 return <div className={'brandmark'+(small?' small':'')}>{brand.logo_url?<img src={brand.logo_url} alt=""/>:<Package size={small?23:31} strokeWidth={1.8}/>}</div>
}
function ThemeSwitch({theme,setTheme}:{theme:Theme;setTheme:(v:Theme)=>void}){
 return <div className="theme-switch" aria-label="Thème">
 {([['light',Sun,'Clair'],['dark',Moon,'Sombre'],['auto',Monitor,'Automatique']] as const).map(([v,Icon,label])=><button key={v} type="button" aria-label={label} title={label} aria-pressed={theme===v} className={theme===v?'selected':''} onClick={()=>setTheme(v)}><Icon size={17}/></button>)}
 </div>
}
function Login({brand,challenge,setChallenge,onUser,theme,setTheme}:{brand:Brand;challenge:Challenge|null;setChallenge:(v:Challenge|null)=>void;onUser:(u:User,codes:string[])=>void;theme:Theme;setTheme:(v:Theme)=>void}){
 const [username,setUsername]=useState(''),[password,setPassword]=useState(''),[nextPassword,setNextPassword]=useState(''),[confirmPassword,setConfirmPassword]=useState(''),[code,setCode]=useState(''),[show,setShow]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function submit(e:FormEvent){e.preventDefault();if(busy)return;setBusy(true);setError('');
  try{
   if(challenge?.stage==='password_change'){if(nextPassword!==confirmPassword)throw new Error('Les mots de passe ne correspondent pas.');const r=await api<{user:User;recovery_codes:string[]}>('/auth/change-initial-password/',{password:nextPassword});setNextPassword('');setConfirmPassword('');onUser(r.user,r.recovery_codes)}
   else if(challenge){const r=await api<{user:User;recovery_codes:string[]}>('/auth/verify/',{code});setCode('');onUser(r.user,r.recovery_codes)}
   else{const r=await api<{challenge?:Challenge;user?:User;recovery_codes?:string[]}>('/auth/login/',{username,password});setPassword('');if(r.user)onUser(r.user,r.recovery_codes||[]);else if(r.challenge)setChallenge(r.challenge)}
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function back(){setBusy(true);try{await api('/auth/logout/',{});await api('/bootstrap/');setChallenge(null);setCode('');setError('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <main className="login-screen"><div className="login-top"><ThemeSwitch theme={theme} setTheme={setTheme}/></div><section className="login-card">
  <div className="login-brand"><BrandMark brand={brand}/><strong>{brand.app_name}</strong>{brand.company_name&&<span>{brand.company_name}</span>}</div>
  <h1>{challenge?challenge.stage==='password_change'?'Nouveau mot de passe':challenge.stage==='enroll'?'Sécurisez votre compte':'Vérification en deux étapes':'Bon retour'}</h1>
  <p className="muted">{challenge?challenge.stage==='password_change'?'Choisissez un mot de passe personnel pour activer votre accès.':challenge.stage==='enroll'?'Ajoutez cette clé dans votre application d’authentification (TOTP), puis entrez son code.':'Saisissez le code de votre application ou un code de secours.':'Connectez-vous à votre espace de gestion.'}</p>
  {error&&<div className="alert error" role="alert">{error}</div>}
  <form onSubmit={submit} className="login-form">
    {!challenge?<><label>Identifiant<div className="input-wrap"><UserRound size={19}/><input autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Votre identifiant" required maxLength={150}/></div></label>
    <label>Mot de passe<div className="input-wrap"><LockKeyhole size={19}/><input autoComplete="current-password" type={show?'text':'password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder="Votre mot de passe" required/><button type="button" className="icon-button" aria-label={show?'Masquer le mot de passe':'Afficher le mot de passe'} onClick={()=>setShow(!show)}>{show?<EyeOff size={19}/>:<Eye size={19}/>}</button></div></label></>:challenge.stage==='password_change'?<><label>Nouveau mot de passe<div className="input-wrap"><LockKeyhole size={19}/><input type="password" autoComplete="new-password" required minLength={8} value={nextPassword} onChange={e=>setNextPassword(e.target.value)} placeholder="8 caractères minimum"/></div></label><label>Confirmer le mot de passe<div className="input-wrap"><LockKeyhole size={19}/><input type="password" autoComplete="new-password" required minLength={8} value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)}/></div></label></>:
    <>{challenge.stage==='enroll'&&challenge.secret&&<div className="secret"><span>Clé d’activation</span><code>{challenge.secret}</code><small>Type : basé sur le temps, 6 chiffres, 30 secondes.</small></div>}<label>Code de vérification<div className="input-wrap"><ShieldCheck size={19}/><input autoComplete="one-time-code" inputMode={challenge.stage==='enroll'?'numeric':'text'} value={code} onChange={e=>setCode(e.target.value)} placeholder="Code" required maxLength={12}/></div></label></>}
    <button className="primary login-submit" disabled={busy}>{busy?<LoaderCircle className="spin" size={19}/>:<>{challenge?.stage==='password_change'?'Enregistrer':challenge?'Vérifier':'Se connecter'} <ArrowRight size={18}/></>}</button>
    {challenge&&<button type="button" className="text-button" disabled={busy} onClick={back}><ArrowLeft size={17}/> Retour à la connexion</button>}
  </form>
  <div className="secure-note"><ShieldCheck size={16}/> Accès sécurisé réservé aux utilisateurs autorisés</div>
 </section><footer className="login-footer">{brand.app_name} — Gestion commerciale</footer></main>
}
function Settings({brand,onBrand}:{brand:Brand;onBrand:(b:Brand)=>void}){
 const [form,setForm]=useState({app_name:brand.app_name,company_name:brand.company_name,phone:brand.phone||'',address:brand.address||''});
 const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<string|null>(null),[remove,setRemove]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');
 useEffect(()=>{if(!file){setPreview(null);return}const url=URL.createObjectURL(file);setPreview(url);return()=>URL.revokeObjectURL(url)},[file]);
 async function save(e:FormEvent){e.preventDefault();setBusy(true);setMessage('');setError('');try{const d=new FormData();Object.entries(form).forEach(([k,v])=>d.append(k,v));if(file)d.append('logo',file);if(remove)d.append('remove_logo','1');const r=await api<{branding:Brand}>('/branding/',d);onBrand(r.branding);setFile(null);setRemove(false);setMessage('Identité enregistrée.')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <><div className="page-heading"><div><h1>Paramètres</h1><p>Identité de votre entreprise</p></div></div>
 <form onSubmit={save} className="panel identity-form">
 <div className="panel-heading"><Building2 size={21}/><div><h2>Personnalisation</h2><p>Le nom et le logo s’appliquent à votre espace.</p></div></div>
 {error&&<div className="alert error" role="alert">{error}</div>}{message&&<div className="alert success" role="status"><CheckCircle2 size={18}/>{message}</div>}
 <div className="logo-editor"><BrandMark brand={{...brand,logo_url:preview||(!remove?brand.logo_url:null)}}/><div><label htmlFor="logo" className="secondary upload-label"><ImagePlus size={17}/> Choisir un logo</label><input id="logo" type="file" accept="image/png,image/jpeg" className="visually-hidden" onChange={e=>{setFile(e.target.files?.[0]||null);setRemove(false)}}/><small>PNG ou JPEG, 2 Mo maximum</small>{(file||brand.logo_url)&&<button type="button" className="text-button remove" onClick={()=>{setFile(null);setRemove(true)}}>Retirer le logo</button>}</div></div>
 <div className="form-grid">{([['app_name','Nom du logiciel',Package,60],['company_name','Nom de l’entreprise',Building2,120],['phone','Téléphone',UserRound,30],['address','Adresse',Building2,240]] as const).map(([key,label,Icon,max])=><label key={key}>{label}<div className="input-wrap"><Icon size={18}/><input value={form[key]} onChange={e=>setForm({...form,[key]:e.target.value})} maxLength={max} required={key==='app_name'}/></div></label>)}</div>
 <div className="form-actions"><button className="primary" disabled={busy}>{busy?<LoaderCircle size={18} className="spin"/>:<CheckCircle2 size={18}/>} Enregistrer</button></div>
 </form></>
}
function Dashboard({brand,user,onSettings}:{brand:Brand;user:User;onSettings:()=>void}){
 return <><div className="page-heading"><div><h1>Tableau de bord</h1><p>Bienvenue, {user.name}.</p></div><span className="status"><span/> Session sécurisée</span></div>
 <section className="welcome-panel"><div className="welcome-icon"><Building2 size={28}/></div><h2>{brand.company_name||brand.app_name}</h2><p>Votre espace de gestion est prêt.</p>{user.is_owner&&<button className="light-button" onClick={onSettings}><Settings2 size={17}/> Personnaliser l’entreprise <ArrowRight size={17}/></button>}</section>
 <div className="dashboard-grid"><section className="panel feature-card"><div className="feature-icon"><ShieldCheck size={23}/></div><h2>Sécurité</h2><p>{user.is_owner?'Authentification à deux facteurs active.':'Accès limité aux permissions attribuées.'}</p><div className="status"><span/> {user.is_owner?'Compte propriétaire protégé':user.role}</div></section>
 <section className="panel feature-card"><div className="feature-icon"><Package size={23}/></div><h2>Gestion commerciale</h2><p>Le catalogue est disponible ; les ventes et stocks arrivent dans les prochaines phases.</p><div className="muted phase">Catalogue — P03</div></section></div></>
}
export default function App(){
 const [brand,setBrand]=useState<Brand>(defaultBrand),[user,setUser]=useState<User|null>(null),[challenge,setChallenge]=useState<Challenge|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState('');
 const [theme,setTheme]=useState<Theme>(()=>{const t=localStorage.getItem('emostock-theme');return t==='light'||t==='dark'?t:'auto'}),[page,setPage]=useState<'dashboard'|'settings'|'employees'|'catalog'>('dashboard'),[mobile,setMobile]=useState(false),[collapsed,setCollapsed]=useState(false),[codes,setCodes]=useState<string[]>([]),[account,setAccount]=useState(false);
 const [logoutBusy,setLogoutBusy]=useState(false);
 async function load(){setLoading(true);setError('');try{const r=await api<Bootstrap>('/bootstrap/');setBrand(r.branding);setUser(r.user);setChallenge(r.challenge||null)}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
 useEffect(()=>{void load()},[]);
 useEffect(()=>{const m=matchMedia('(prefers-color-scheme: dark)');function update(){document.documentElement.dataset.theme=theme==='auto'?(m.matches?'dark':'light'):theme}update();m.addEventListener('change',update);localStorage.setItem('emostock-theme',theme);return()=>m.removeEventListener('change',update)},[theme]);
 useEffect(()=>{document.title=brand.app_name;let icon=document.querySelector<HTMLLinkElement>('link[rel="icon"]');if(brand.logo_url){if(!icon){icon=document.createElement('link');icon.rel='icon';document.head.append(icon)}icon.href=brand.logo_url}else icon?.remove()},[brand]);
 function navigate(next:'dashboard'|'settings'|'employees'|'catalog'){setPage(next);setMobile(false)}
 async function signOut(){setLogoutBusy(true);setError('');try{await api('/auth/logout/',{});setUser(null);setChallenge(null);setCodes([]);setAccount(false);await load()}catch(e){setError((e as Error).message)}finally{setLogoutBusy(false)}}
 async function authenticated(u:User,c:string[]){setUser(u);setChallenge(null);setCodes(c);setPage('dashboard');try{const r=await api<Bootstrap>('/bootstrap/');setBrand(r.branding)}catch(e){setError((e as Error).message)}}
 if(loading)return <main className="loading"><LoaderCircle size={28} className="spin"/><span>Chargement…</span></main>
 if(!user&&error)return <main className="loading"><CircleHelp size={32}/><p>{error}</p><button className="primary" onClick={load}>Réessayer</button></main>
 if(!user)return <Login brand={brand} challenge={challenge} setChallenge={setChallenge} onUser={authenticated} theme={theme} setTheme={setTheme}/>
 return <div className={'app-shell'+(collapsed?' collapsed':'')}>{mobile&&<button className="overlay" aria-label="Fermer le menu" onClick={()=>setMobile(false)}/>}
 <aside className={'sidebar'+(mobile?' open':'')}><div className="sidebar-brand"><BrandMark brand={brand} small/><strong>{brand.app_name}</strong><button className="icon-button mobile-close" aria-label="Fermer le menu" onClick={()=>setMobile(false)}><X/></button></div>
 <nav aria-label="Navigation"><button className={page==='dashboard'?'active':''} onClick={()=>navigate('dashboard')} title="Tableau de bord"><LayoutDashboard size={21}/><span>Tableau de bord</span></button>{(user.is_owner||user.permissions.includes('products.view'))&&<button className={page==='catalog'?'active':''} onClick={()=>navigate('catalog')} title="Produits"><Package size={21}/><span>Produits</span></button>}{user.is_owner&&<><button className={page==='employees'?'active':''} onClick={()=>navigate('employees')} title="Employés"><Users size={21}/><span>Employés</span></button><button className={page==='settings'?'active':''} onClick={()=>navigate('settings')} title="Paramètres"><Settings2 size={21}/><span>Paramètres</span></button></>}</nav>
 <div className="sidebar-bottom"><button className="nav-logout" title="Déconnexion" onClick={signOut} disabled={logoutBusy}><LogOut size={20}/><span>Déconnexion</span></button></div></aside>
 <div className="workspace"><header className="topbar"><button className="icon-button menu-desktop" aria-label="Réduire ou agrandir le menu" onClick={()=>setCollapsed(!collapsed)}><Menu size={23}/></button><button className="icon-button menu-mobile" aria-label="Ouvrir le menu" onClick={()=>setMobile(true)}><Menu size={23}/></button><span className="top-company">{brand.company_name||brand.app_name}</span><div className="header-actions"><ThemeSwitch theme={theme} setTheme={setTheme}/><div className="account"><button className="account-button" onClick={()=>setAccount(!account)} aria-expanded={account}><div className="avatar"><UserRound size={19}/></div><div className="account-name"><strong>{user.name}</strong><span>{user.role}</span></div><ChevronDown size={15}/></button>{account&&<div className="dropdown"><strong>{user.name}</strong><p>{user.role}</p><button className="text-button" onClick={signOut} disabled={logoutBusy}><LogOut size={17}/> Se déconnecter</button></div>}</div></div></header>
 <main className="content">{error&&<div className="alert error" role="alert">{error}<button aria-label="Fermer" className="icon-button" onClick={()=>setError('')}><X size={18}/></button></div>}{page==='dashboard'?<Dashboard brand={brand} user={user} onSettings={()=>navigate('settings')}/>:page==='catalog'&&(user.is_owner||user.permissions.includes('products.view'))?<Suspense fallback={<div className="loading-inline"><LoaderCircle size={22} className="spin"/> Chargement…</div>}><Catalog user={user}/></Suspense>:page==='employees'&&user.is_owner?<Suspense fallback={<div className="loading-inline"><LoaderCircle size={22} className="spin"/> Chargement…</div>}><Employees/></Suspense>:user.is_owner?<Settings brand={brand} onBrand={setBrand}/>:<Dashboard brand={brand} user={user} onSettings={()=>{}}/>}</main></div>
 {codes.length>0&&<div className="modal-backdrop"><section className="modal" role="dialog" aria-modal="true" aria-label="Codes de récupération"><ShieldCheck size={32}/><h2>Conservez vos codes de secours</h2><p>Ils ne seront affichés qu’une fois. Chaque code est utilisable une seule fois. Gardez-les en lieu sûr.</p><div className="codes">{codes.map(c=><code key={c}>{c}</code>)}</div><button className="primary" onClick={()=>setCodes([])}>J’ai sauvegardé mes codes</button></section></div>}
 </div>
}
