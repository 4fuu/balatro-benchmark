import { render } from '@solidjs/web';
import { App } from './App';
import { installDither } from './lib/dither';
import './index.css';

installDither();
const root = document.getElementById('root');
if (root) render(() => <App />, root);
