import {LogOut,UserRound} from 'lucide-react';

export default function SidebarAccount({profileActive,onProfile,onLogout,logoutBusy}:{profileActive:boolean;onProfile:()=>void;onLogout:()=>void;logoutBusy:boolean}){
 return <div className="sidebar-bottom" aria-label="Compte personnel">
   <button type="button" className={'nav-logout'+(profileActive?' active':'')} title="Mon profil" aria-current={profileActive?'page':undefined} onClick={onProfile}><UserRound size={20}/><span>Mon profil</span></button>
   <button type="button" className="nav-logout" title="Déconnexion" onClick={onLogout} disabled={logoutBusy}><LogOut size={20}/><span>Déconnexion</span></button>
 </div>;
}
