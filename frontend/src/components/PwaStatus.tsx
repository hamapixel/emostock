import {createContext,useContext,useEffect,useState,type ReactNode} from 'react';
import {Download,WifiOff,RefreshCw,ShieldCheck,Smartphone} from 'lucide-react';
import '../styles/pwa.css';

interface InstallPrompt extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{outcome:'accepted'|'dismissed'}>;
}
type PwaState = { install: InstallPrompt|null; installed:boolean; update:boolean; installError:string; requestInstall:()=>void };
const PwaContext=createContext<PwaState>({install:null,installed:false,update:false,installError:'',requestInstall:()=>{}});
export function PwaProvider({children}:{children:ReactNode}) {
  const [offline,setOffline]=useState(!navigator.onLine);
  const [install,setInstall]=useState<InstallPrompt|null>(null),[installed,setInstalled]=useState(()=>matchMedia('(display-mode: standalone)').matches || Boolean((navigator as Navigator & {standalone?:boolean}).standalone));
  const [update,setUpdate]=useState(false),[installError,setInstallError]=useState('');
  useEffect(()=>{
    let disposed=false,checking=false,failures=0;
    let retry:ReturnType<typeof setTimeout>|undefined;
    let activeController:AbortController|undefined;
    async function health(){
      if(checking||disposed)return;
      checking=true;
      clearTimeout(retry);
      const controller=new AbortController();activeController=controller;
      const timeout=setTimeout(()=>controller.abort(),5000);
      try {
        const response=await fetch('/api/health/',{cache:'no-store',credentials:'same-origin',signal:controller.signal});
        if(!response.ok||(await response.json()).status!=='ok')throw new Error('health');
        if(!disposed){failures=0;setOffline(false)}
      } catch {
        if(!disposed){
          failures++;
          if(failures>=2||!navigator.onLine){setOffline(true);retry=setTimeout(health,5000)}
          else retry=setTimeout(health,2000);
        }
      } finally{clearTimeout(timeout);checking=false;activeController=undefined}
    }
    const onOffline=()=>{setOffline(true);void health()};
    const onVisible=()=>{if(document.visibilityState==='visible')void health()};
    const prompt=(e:Event)=>{e.preventDefault();setInstall(e as InstallPrompt);setInstallError('')};
    const onInstalled=()=>{setInstalled(true);setInstall(null);setInstallError('')};
    const timer=window.setInterval(health,20000);
    window.addEventListener('online',health);window.addEventListener('offline',onOffline);
    window.addEventListener('emostock-network-error',health);document.addEventListener('visibilitychange',onVisible);
    window.addEventListener('beforeinstallprompt',prompt);window.addEventListener('appinstalled',onInstalled);
    void health();
    if(import.meta.env.PROD&&window.isSecureContext&&'serviceWorker'in navigator){
      navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).then(reg=>{
        if(disposed)return;
        if(reg.waiting&&navigator.serviceWorker.controller)setUpdate(true);
        reg.addEventListener('updatefound',()=>{
          const worker=reg.installing;
          worker?.addEventListener('statechange',()=>{if(!disposed&&worker.state==='installed'&&navigator.serviceWorker.controller)setUpdate(true)});
        });
      }).catch(()=>{if(!disposed)setInstallError('Installation indisponible : vérifiez HTTPS et les réglages du navigateur.')});
    }
    return()=>{disposed=true;clearInterval(timer);clearTimeout(retry);activeController?.abort();document.removeEventListener('visibilitychange',onVisible);window.removeEventListener('online',health);window.removeEventListener('offline',onOffline);window.removeEventListener('emostock-network-error',health);window.removeEventListener('beforeinstallprompt',prompt);window.removeEventListener('appinstalled',onInstalled)};
  },[]);
  async function requestInstall(){
    if(!install)return;
    try{await install.prompt();const choice=await install.userChoice;if(choice.outcome==='accepted')setInstalled(true)}
    catch{setInstallError('Utilisez le menu du navigateur pour installer l’application.')}finally{setInstall(null)}
  }
  return <PwaContext.Provider value={{install,installed,update,installError,requestInstall:()=>void requestInstall()}}>
    {children}
    {offline&&<div className="connection-notice" role="status"><WifiOff size={18}/><div><strong>Serveur indisponible</strong><small>Reconnexion automatique. Vérifiez l’historique avant de ressaisir une opération non confirmée.</small></div><button aria-label="Vérifier la connexion" title="Vérifier la connexion" onClick={()=>window.dispatchEvent(new Event('emostock-network-error'))}><RefreshCw size={18}/></button></div>}
  </PwaContext.Provider>
}
export function InstallAppButton(){
  const {install,installed,update,installError,requestInstall}=useContext(PwaContext);
  return <div className="pwa-menu">
    {install&&!installed?<button className="text-button" onClick={requestInstall}><Download size={17}/> Installer EMOSTOCK</button>:installed?<span className="pwa-menu-state"><Smartphone size={16}/> Application installée</span>:<span className="pwa-menu-state"><Smartphone size={16}/>{window.isSecureContext?'Installer via le menu du navigateur':'Installation : HTTPS nécessaire'}</span>}
    {update&&<small><RefreshCw size={14}/> Mise à jour prête. Fermez puis rouvrez l’application après vos opérations.</small>}
    {installError&&<small>{installError}</small>}
    {!window.isSecureContext&&<small><ShieldCheck size={14}/> HTTP : réseau privé de test uniquement.</small>}
  </div>
}

/** Shared, personal installation settings. Does not grant administrative rights. */
export function InstallAppPanel(){
 const {install,installed,update,installError,requestInstall}=useContext(PwaContext);
 const [help,setHelp]=useState(false);
 const secure=typeof window!=='undefined'&&window.isSecureContext;
 return <section className="panel identity-form pwa-install-panel" aria-label="Installation de l’application">
  <div className="panel-heading"><Smartphone size={23}/><div><h2>Installer EMOSTOCK</h2><p>Accédez directement à EMOSTOCK depuis votre ordinateur ou votre téléphone.</p></div></div>
  <div className="pwa-install-card"><img src="/icon-192.png" width={64} height={64} alt=""/><div><strong>EMOSTOCK</strong><small>{installed?'Application installée':secure?'Application web installable selon votre navigateur':'Connexion sécurisée nécessaire'}</small></div>
   {installed?<span className="pwa-installed"><ShieldCheck size={18}/> Installée</span>:<button type="button" className="primary" aria-expanded={install?undefined:help} onClick={()=>{if(install)requestInstall();else setHelp(v=>!v)}}><Download size={19}/>{install?'Installer l’application':help?'Masquer les instructions':'Comment installer ?'}</button>}
  </div>
  {!installed&&!secure&&<p className="pwa-install-hint"><ShieldCheck size={18}/> Sur le réseau local, ouvrez EMOSTOCK avec HTTPS de confiance pour installer l’application. Sur le PC principal, localhost est également pris en charge.</p>}
  {!installed&&help&&<div className="pwa-install-help"><h3>Installer depuis le navigateur</h3><ul><li><strong>PC / Android :</strong> dans Chrome ou Edge, ouvrez le menu et choisissez « Installer l’application » ou « Ajouter à l’écran d’accueil », si disponible.</li><li><strong>iPhone / iPad :</strong> dans Safari, utilisez Partager, puis « Sur l’écran d’accueil ».</li></ul>{!secure&&<p>Utilisez d’abord une adresse HTTPS de confiance (ou localhost sur le PC principal).</p>}</div>}
  {installError&&<div className="alert error" role="status">{installError}</div>}
  {update&&<p className="pwa-install-hint"><RefreshCw size={18}/> Mise à jour prête. Fermez les fenêtres d’EMOSTOCK après vos opérations, puis rouvrez l’application.</p>}
  <p className="pwa-install-hint"><WifiOff size={18}/> Internet n’est pas nécessaire si le serveur local reste accessible. Les opérations commerciales exigent une connexion au serveur.</p>
 </section>;
}
