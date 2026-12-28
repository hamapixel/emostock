import {useEffect,useState} from 'react';
import {apiResponse,type User} from '../api';

function AvatarPhoto({version,initials}:{version:string;initials:string}){
 const [url,setUrl]=useState('');
 useEffect(()=>{
  if(!/^\/api\/account\/avatar\/\?v=[a-f0-9]{64}$/.test(version))return;
  let active=true,objectUrl='';
  // Use the private API client: never expose a session-independent image
  // request or retain a photo in local storage or the PWA cache.
  void apiResponse(version.slice(4)).then(async response=>{
   if(!response.ok||response.headers.get('Content-Type')!=='image/jpeg')return;
   const blob=await response.blob();
   if(active){objectUrl=URL.createObjectURL(blob);setUrl(objectUrl)}
  }).catch(()=>{});
  return()=>{active=false;if(objectUrl)URL.revokeObjectURL(objectUrl)};
 },[version]);
 return url?<img src={url} alt="" onError={()=>setUrl('')}/>:initials;
}

export default function UserAvatar({user,className=''}:{user:User;className?:string}){
 const version=user.avatar_url||'';
 const initials=user.name.trim().split(/\s+/).filter(Boolean).slice(0,2).map(v=>Array.from(v)[0].toUpperCase()).join('')||'U';
 return <div className={'user-avatar '+className} aria-hidden="true"><AvatarPhoto key={user.username+':'+version} version={version} initials={initials}/></div>
}
