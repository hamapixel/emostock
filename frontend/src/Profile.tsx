import PasswordField from './components/PasswordField';
import UserAvatar from './components/UserAvatar';
import AvatarActions,{validateAvatar} from './components/AvatarActions';
import {InstallAppPanel} from './components/PwaStatus';
import './styles/profile.css';
import {useEffect,useState,type FormEvent} from 'react';
import {ArrowLeft,CalendarDays,CheckCircle2,Clock3,KeyRound,LoaderCircle,LockKeyhole,Mail,Phone,ShieldCheck,UserRound,Smartphone} from 'lucide-react';
import {api,type User} from './api';
export type ProfileTab='identity'|'security'|'application';
type ProfileData={user:User;first_name:string;last_name:string;email:string;phone:string;created_at:string;last_login:string|null;two_factor_enabled:boolean};
type Personal={first_name:string;last_name:string;email:string;phone:string};
function date(value:string|null){return value?new Intl.DateTimeFormat('fr-FR',{dateStyle:'medium',timeStyle:'short',timeZone:'Africa/Bamako'}).format(new Date(value)):'—'}
const emptyPasswords={current_password:'',new_password:'',confirmation:''};
export default function Profile({user,onUser,initialTab,onBack}:{user:User;onUser:(u:User)=>void;initialTab:ProfileTab;onBack:()=>void}){
 const [tab,setTab]=useState<ProfileTab>(initialTab),[data,setData]=useState<ProfileData|null>(null),[form,setForm]=useState<Personal>({first_name:'',last_name:'',email:'',phone:''}),[passwords,setPasswords]=useState(emptyPasswords),[busy,setBusy]=useState(false),[photoBusy,setPhotoBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState(''),[revision,setRevision]=useState(0),[passwordVersion,setPasswordVersion]=useState(0);
 useEffect(()=>{let active=true;api<{profile:ProfileData}>('/account/profile/').then(r=>{if(active){setData(r.profile);onUser(r.profile.user);setForm({first_name:r.profile.first_name,last_name:r.profile.last_name,email:r.profile.email,phone:r.profile.phone});setError('')}}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[revision]);
 function choose(next:ProfileTab){setTab(next);setMessage('');setError('');setPasswords(emptyPasswords)}
 async function save(e:FormEvent){e.preventDefault();if(busy||photoBusy)return;setBusy(true);setMessage('');setError('');try{const r=await api<{profile:ProfileData}>('/account/profile/',form);setData(r.profile);setForm({first_name:r.profile.first_name,last_name:r.profile.last_name,email:r.profile.email,phone:r.profile.phone});onUser(r.profile.user);setMessage('Informations personnelles enregistrées.')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function changePassword(e:FormEvent){e.preventDefault();if(busy||photoBusy)return;setMessage('');setError('');if(passwords.new_password!==passwords.confirmation){setError('Les nouveaux mots de passe ne correspondent pas.');return}setBusy(true);try{await api('/account/password/',passwords);setPasswords(emptyPasswords);setPasswordVersion(v=>v+1);setMessage('Mot de passe modifié. Les autres sessions de votre compte ne sont plus valides.')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function updatePhoto(file:File|null){
  if(busy||photoBusy||!data)return;
  setError('');setMessage('');
  if(file){const invalid=validateAvatar(file);if(invalid){setError(invalid);return}}
  setPhotoBusy(true);
  const formData=new FormData();
  if(file)formData.append('image',file);else formData.append('remove','1');
  try{
   const r=await api<{user:User}>('/account/avatar/',formData);
   setData(previous=>previous?{...previous,user:r.user}:previous);
   onUser(r.user);
   setMessage(file?'Photo de profil enregistrée.':'Photo de profil retirée.');
  }catch(e){setError((e as Error).message)}finally{setPhotoBusy(false)}
 }
 const account=data?.user||user;
 return <div className="account-profile-page"><div className="page-heading"><div><h1>Mon profil</h1><p>Informations personnelles et sécurité du compte</p></div><button className="secondary" onClick={onBack}><ArrowLeft size={17}/> Retour</button></div>
 <section className="panel personal-profile-summary"><div className="personal-profile-identity"><UserAvatar user={account} className="personal-avatar"/><div><h2>{account.name}</h2><p>@{account.username}</p></div><span className="employee-badge enabled">{account.role}</span></div><AvatarActions hasPhoto={!!account.avatar_url} busy={photoBusy} disabled={busy||!data} onFile={file=>void updatePhoto(file)} onRemove={()=>void updatePhoto(null)}/><div className="personal-profile-meta"><div><Clock3 size={19}/><div><small>Dernière connexion</small><strong>{date(data?.last_login||null)}</strong></div></div><div><CalendarDays size={19}/><div><small>Compte créé le</small><strong>{date(data?.created_at||null)}</strong></div></div><div><ShieldCheck size={19}/><div><small>Double authentification</small><strong>{data?.two_factor_enabled?'Active':account.is_owner?'Non configurée':'Non requise'}</strong></div></div></div></section>
 <div className="catalog-tabs personal-profile-tabs"><button className={tab==='identity'?'active':''} onClick={()=>choose('identity')} disabled={busy||photoBusy}><UserRound size={18}/> Informations personnelles</button><button className={tab==='security'?'active':''} onClick={()=>choose('security')} disabled={busy||photoBusy}><LockKeyhole size={18}/> Sécurité</button><button className={tab==='application'?'active':''} onClick={()=>choose('application')} disabled={busy||photoBusy}><Smartphone size={18}/> Application</button></div>
 {error&&<div className="alert error" role="alert">{error}</div>}{message&&<div className="alert success" role="status"><CheckCircle2 size={18}/>{message}</div>}
 {tab==='application'?<InstallAppPanel/>:!data?<div className="panel identity-form">{error?<button className="secondary" onClick={()=>{setError('');setRevision(v=>v+1)}}>Réessayer</button>:<div className="loading-inline"><LoaderCircle size={20} className="spin"/> Chargement…</div>}</div>:tab==='identity'?<form className="panel identity-form personal-profile-form" onSubmit={save}><div className="panel-heading"><UserRound size={22}/><div><h2>Mes informations</h2><p>Ces informations sont personnelles et distinctes de l’entreprise.</p></div></div><div className="form-grid">
 <label>Identifiant de connexion<div className="input-wrap"><UserRound size={17}/><input value={account.username} readOnly aria-label="Identifiant de connexion"/><LockKeyhole size={15}/></div></label><label>Rôle<div className="input-wrap"><ShieldCheck size={17}/><input value={account.role} readOnly aria-label="Rôle"/></div></label>
 {([['first_name','Prénom',UserRound,150,'text','given-name'],['last_name','Nom',UserRound,150,'text','family-name'],['email','E-mail (facultatif)',Mail,254,'email','email'],['phone','Téléphone (facultatif)',Phone,30,'tel','tel']] as const).map(([key,label,Icon,max,type,autocomplete])=><label key={key}>{label}<div className="input-wrap"><Icon size={18}/><input type={type} autoComplete={autocomplete} value={form[key]} onChange={e=>setForm(f=>({...f,[key]:e.target.value}))} maxLength={max} required={key==='first_name'}/></div></label>)}</div><div className="form-actions"><button className="primary" disabled={busy||photoBusy}>{busy?<LoaderCircle size={18} className="spin"/>:<CheckCircle2 size={18}/>} Enregistrer</button></div></form>:<form className="panel identity-form personal-profile-form" onSubmit={changePassword}><div className="panel-heading"><KeyRound size={22}/><div><h2>Changer le mot de passe</h2><p>Confirmez votre mot de passe actuel. Le nouveau doit contenir au moins 8 caractères.</p></div></div><div className="personal-password-fields">
 {([['current_password','Mot de passe actuel','current-password'],['new_password','Nouveau mot de passe','new-password'],['confirmation','Confirmer le nouveau mot de passe','new-password']] as const).map(([key,label,autocomplete])=><label key={key}>{label}<PasswordField key={key+passwordVersion} label={label} required autoComplete={autocomplete} value={passwords[key]} minLength={key==='current_password'?1:8} maxLength={512} onChange={e=>setPasswords(p=>({...p,[key]:e.target.value}))}/></label>)}</div><div className="form-actions"><button className="primary" disabled={busy||photoBusy}>{busy?<LoaderCircle size={18} className="spin"/>:<KeyRound size={18}/>} Modifier le mot de passe</button></div></form>}
 </div>
}
