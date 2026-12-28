import {useRef,type ChangeEvent} from 'react';
import {ImagePlus,LoaderCircle,Trash2} from 'lucide-react';

export const MAX_AVATAR_BYTES=5*1024*1024;
export function validateAvatar(file:Pick<File,'size'|'type'>){
 if(file.size<=0||file.size>MAX_AVATAR_BYTES)return 'Choisissez une photo de 5 Mo maximum.';
 if(!['image/jpeg','image/png','image/webp'].includes(file.type))return 'Utilisez une photo JPEG, PNG ou WebP.';
 return '';
}

export default function AvatarActions({hasPhoto,busy,disabled,onFile,onRemove}:{hasPhoto:boolean;busy:boolean;disabled:boolean;onFile:(file:File)=>void;onRemove:()=>void}){
 const input=useRef<HTMLInputElement>(null);
 function fileSelected(event:ChangeEvent<HTMLInputElement>){
  const file=event.target.files?.[0];
  event.target.value='';
  if(file&&!busy&&!disabled)onFile(file)
 }
 return <div className="profile-photo-controls" aria-busy={busy}>
  <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" aria-label="Choisir une photo de profil" hidden disabled={disabled||busy} onChange={fileSelected}/>
  <div className="profile-photo-buttons">
   <button type="button" className="secondary" onClick={()=>input.current?.click()} disabled={disabled||busy}>{busy?<LoaderCircle size={17} className="spin"/>:<ImagePlus size={17}/>} {hasPhoto?'Modifier la photo':'Ajouter une photo'}</button>
   {hasPhoto&&<button type="button" className="secondary profile-photo-remove" onClick={onRemove} disabled={disabled||busy}><Trash2 size={17}/> Retirer</button>}
  </div>
  <small>JPG, PNG ou WebP · 5 Mo maximum</small>
 </div>
}
