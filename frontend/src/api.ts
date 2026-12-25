export interface Brand { app_name:string; company_name:string; phone?:string; address?:string; logo_url:string|null; login_background_url?:string|null; document_header_url?:string|null; document_format?:"A4"|"A5"; document_font?:"standard"|"large"; document_footer?:string; company_tax_id?:string; company_registration?:string }
export interface User { username:string; name:string; role:string; role_code?:"owner"|"admin"|"seller"|"warehouse"|"employee"; is_owner:boolean; permissions:string[] }
export interface Challenge {stage:'enroll'|'verify'|'password_change'; secret?:string|null}
export interface Bootstrap {branding:Brand; user:User|null; challenge?:Challenge}
function csrf(){return document.cookie.split('; ').find(c=>c.startsWith('csrftoken='))?.split('=').slice(1).join('=') || ''}
export async function api<T>(path:string, data?:Record<string,unknown>|FormData):Promise<T>{
  const headers:Record<string,string>={Accept:'application/json'};
  if(data!==undefined){headers['X-CSRFToken']=decodeURIComponent(csrf());if(!(data instanceof FormData)) headers['Content-Type']='application/json'}
  let resp:Response;
  try{resp=await fetch('/api'+path,{method:data===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',headers,body:data===undefined?undefined:data instanceof FormData?data:JSON.stringify(data)});}
  catch{window.dispatchEvent(new Event('emostock-network-error'));throw new Error(data===undefined?'Connexion au serveur indisponible.':'Confirmation non reçue. Vérifiez l’historique avant de réessayer.')}
  let payload:any;
  try{payload=await resp.json()}catch{window.dispatchEvent(new Event('emostock-network-error'));throw new Error(data===undefined?'Le serveur est momentanément indisponible.':'Confirmation non reçue. Vérifiez l’historique avant de réessayer.')}
  if(!resp.ok)throw new Error(payload.detail||'Une erreur est survenue.');
  return payload as T;
}
