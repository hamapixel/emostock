import {Component,type ReactNode} from 'react';
import {AlertTriangle,RefreshCw} from 'lucide-react';

/** Recover from an unavailable lazy chunk after a deployment, never auto-reload a sale. */
export default class AppErrorBoundary extends Component<{children:ReactNode},{failed:boolean}> {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true}}
  render(){
    if(!this.state.failed)return this.props.children;
    return <main className="loading"><AlertTriangle size={32}/><h1>Chargement interrompu</h1><p>Vérifiez la connexion au serveur. Si une opération a été envoyée, consultez son historique avant de la recommencer.</p><button className="primary" onClick={()=>location.reload()}><RefreshCw size={18}/> Recharger l’application</button></main>;
  }
}
