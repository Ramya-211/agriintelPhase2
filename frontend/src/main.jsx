import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/inter';
import '@fontsource-variable/fraunces';
import './design/tokens.css';
import './design/base.css';
import './components/ui/ui.css';
import './components/layout/layout.css';
import './features/features.css';
import App from './app/App.jsx';

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
