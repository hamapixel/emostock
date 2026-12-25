import {useEffect,useState,type ComponentPropsWithoutRef} from 'react';
import {Eye,EyeOff,LockKeyhole} from 'lucide-react';
import './password-field.css';

type Props=Omit<ComponentPropsWithoutRef<'input'>,'type'>&{label:string};
export default function PasswordField({label,value,...props}:Props){
 const [visible,setVisible]=useState(false);
 useEffect(()=>{if(value==='')setVisible(false)},[value]);
 const action=(visible?'Masquer ':'Afficher ')+label.toLowerCase();
 return <div className="input-wrap password-field"><LockKeyhole size={18} aria-hidden="true"/><input {...props} aria-label={label} type={visible?'text':'password'} value={value}/><button type="button" className="icon-button password-toggle" title={action} aria-label={action} aria-pressed={visible} onClick={()=>setVisible(v=>!v)}>{visible?<EyeOff size={19}/>:<Eye size={19}/>}</button></div>;
}
