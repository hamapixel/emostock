import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/base.css';
import './styles/shared.css';
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);

// Secure-context installability, without an offline transaction queue.
if(import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator){
  window.addEventListener('load',()=>{navigator.serviceWorker.register('/sw.js').catch(()=>{})});
}
