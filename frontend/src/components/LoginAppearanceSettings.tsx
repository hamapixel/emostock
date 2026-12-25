import {useEffect,useRef,useState} from 'react';
import {CheckCircle2,Image,ImagePlus,LoaderCircle,Trash2} from 'lucide-react';
import {api} from '../api';
import LoginBackground from './LoginBackground';

const MAX_BYTES=5*1024*1024;
const TYPES=['image/jpeg','image/png','image/webp'];
export default function LoginAppearanceSettings({url,onChange}:{url:string|null|undefined;onChange:(url:string|null)=>void}){
 const input=useRef<HTMLInputElement>(null);
 const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<string|null>(null),[remove,setRemove]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 useEffect(()=>{if(!file){setPreview(null);return}const objectUrl=URL.createObjectURL(file);setPreview(objectUrl);return()=>URL.revokeObjectURL(objectUrl)},[file]);
 const current=remove?null:preview||url||null;
 function choose(f:File|null){
   if(!f)return;
   setError('');setMessage('');
   if(f.size>MAX_BYTES||!TYPES.includes(f.type)){setError('Choisissez une image JPEG, PNG ou WebP fixe de 5 Mo maximum.');return}
   setFile(f);setRemove(false);
 }
 function clear(){
   setFile(null);setPreview(null);setRemove(Boolean(url));setError('');setMessage('');
 }
 async function save(){
   if(busy||(!file&&!remove))return;
   setBusy(true);setError('');setMessage('');
   try{
     const payload=new FormData();
     if(remove)payload.append('remove','1');else if(file)payload.append('image',file);
     const r=await api<{login_background_url:string|null}>('/branding/login-background/',payload);
     onChange(r.login_background_url);setFile(null);setPreview(null);setRemove(false);
     setMessage(r.login_background_url?'Photo de connexion enregistrée.':'Fond standard rétabli.');
   }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 return <section className="panel identity-form login-appearance-settings">
  <div className="panel-heading"><Image size={22}/><div><h2>Photo de la page de connexion</h2><p>Importez une photo de votre boutique pour personnaliser l’écran de connexion.</p></div></div>
  {error&&<div className="alert error" role="alert">{error}</div>}
  {message&&<div className="alert success" role="status"><CheckCircle2 size={18}/>{message}</div>}
  <div className="login-photo-preview" aria-label="Aperçu du fond de connexion">
   <LoginBackground key={current||'standard'} url={current}/>
   {!current&&<div className="login-photo-empty"><Image size={28}/><strong>Fond standard</strong></div>}
  </div>
  <div className="login-appearance-actions"><input ref={input} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" aria-label="Importer une photo de la boutique" disabled={busy} onChange={e=>{choose(e.target.files?.[0]||null);e.target.value=''}}/><button type="button" className="secondary" onClick={()=>input.current?.click()} disabled={busy}><ImagePlus size={18}/> {current?'Changer la photo':'Choisir une photo'}</button>{current&&<button type="button" className="secondary" onClick={clear} disabled={busy}><Trash2 size={17}/> Retirer</button>}</div>
  <p className="login-photo-note">JPEG, PNG ou WebP fixe · 5 Mo et 24 mégapixels maximum. Photo horizontale recommandée. Le cadrage s’adapte à la taille de l’écran.</p>
  <p className="login-photo-note">Cette photo est visible avant la connexion. N’importez pas de document confidentiel.</p>
  <div className="form-actions"><button type="button" className="primary" onClick={save} disabled={busy||(!file&&!remove)}>{busy?<LoaderCircle size={18} className="spin"/>:<CheckCircle2 size={18}/>} Enregistrer</button></div>
 </section>;
}
