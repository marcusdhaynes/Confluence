// Somniel Login central runtime. Local snapshot is recovery only, not the primary source.
const LIVE='https://marcusdhaynes.github.io/Somniel/somniel-login/v1/panel.mjs';
const compatible=p=>typeof p.mountSomnielLogin==='function'&&typeof p.showSomnielAccount==='function'&&typeof p.showSomnielSignIn==='function'&&typeof p.refreshSomnielAccount==='function'&&typeof p.VERSION==='string';
let panel,source='live';
try{
 if(['localhost','127.0.0.1'].includes(location.hostname))throw Error('Local regression test');
 panel=await import(LIVE+'?load='+Date.now());
 if(!compatible(panel))throw Error('Incompatible Somniel Login contract');
}catch{source='recovery';panel=await import('./somniel-login-recovery.mjs?v=20261202-global');}
const root=document.getElementById('somnielLoginMount');
panel.mountSomnielLogin(root,{appName:'your Confluence workspace',inlineAccount:true});root.dataset.source=source;root.dataset.somnielVersion=panel.VERSION;window.ConfluenceSomnielPanel=panel;
await import('./app.mjs?v=20261203-weak-link');
await import('./social-ui.mjs?v=20261202-permissions1080');
await import('./dashboard.mjs?v=20261203-browser-first');
await import('./account-ui.mjs?v=20261203-browser-first');


const {startViewportLayout}=await import('./viewport-layout.mjs?v=20261202-quick-connect');startViewportLayout();

const {mountDiagnostics}=await import('./diagnostics-ui.mjs?v=4');mountDiagnostics();
try{await import('./updates.mjs?v=20261214');}catch{}
