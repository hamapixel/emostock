import {AlertTriangle} from 'lucide-react';
export default function CommercialLimitAlert({message}:{message:string}){
 if(!message)return null;
 return <div className="alert error commercial-limit-alert" role="alert"><AlertTriangle size={19} aria-hidden="true"/><span>{message}</span></div>;
}
