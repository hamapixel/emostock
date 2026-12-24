export interface Brand { app_name:string; company_name:string; phone?:string; address?:string; logo_url:string|null }
export interface User { username:string; name:string; role:string; is_owner:boolean; permissions:string[] }
export interface Challenge {stage:'enroll'|'verify'|'password_change'; secret?:string|null}
export interface Bootstrap {branding:Brand; user:User|null; challenge?:Challenge}
function csrf(){return document.cookie.split('; ').find(c=>c.startsWith('csrftoken='))?.split('=').slice(1).join('=') || ''}
export async function api<T>(path:string, data?:Record<string,unknown>|FormData):Promise<T>{
  const headers:Record<string,string>={Accept:'application/json'};
  if(data!==undefined){headers['X-CSRFToken']=decodeURIComponent(csrf());if(!(data instanceof FormData)) headers['Content-Type']='application/json'}
  const resp=await fetch('/api'+path,{method:data===undefined?'GET':'POST',credentials:'same-origin',headers,body:data===undefined?undefined:data instanceof FormData?data:JSON.stringify(data)});
  let payload:any;
  try{payload=await resp.json()}catch{throw new Error('Le serveur est momentanément indisponible.')}
  if(!resp.ok)throw new Error(payload.detail||'Une erreur est survenue.');
  return payload as T;
}
