import {useState} from 'react';

/** Decorative store photo. The login form stays on its own opaque layer. */
export default function LoginBackground({url}:{url:string|null|undefined}){
 const [failed,setFailed]=useState(false);
 if(!url||failed)return null;
 return <div className="login-backdrop" aria-hidden="true"><img src={url} alt="" decoding="async" fetchPriority="high" onError={()=>setFailed(true)}/></div>;
}
