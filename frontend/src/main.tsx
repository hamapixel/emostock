import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import AppErrorBoundary from './components/AppErrorBoundary';
import {PwaProvider} from './components/PwaStatus';
import './styles/base.css';
import './styles/shared.css';
import './styles/login.css';
createRoot(document.getElementById('root')!).render(<React.StrictMode><AppErrorBoundary><PwaProvider><App/></PwaProvider></AppErrorBoundary></React.StrictMode>);
