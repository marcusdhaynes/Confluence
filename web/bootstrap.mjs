// Somniel Login central runtime. Local snapshot is recovery only, not the primary source.
const LIVE='https://marcusdhaynes.github.io/Somniel/somniel-login/v1/panel.mjs';
let panel,source='live';
try{
 if(['localhost','127.0.0.1'].includes(location.hostname))throw Error('Local regression test');
 panel=await import(LIVE+'?load='+Date.now());
 if(typeof panel.showSomnielAccount!=='function'||typeof panel.showSomnielSignIn!=='function')throw Error('Incompatible Somniel Login contract');
}catch{source='recovery';panel=await import('./somniel-login-recovery.mjs?v=20261202-global');}
const root=document.getElementById('somnielLoginMount');
panel.mountSomnielLogin(root,{appName:'your Confluence workspace',inlineAccount:true});root.dataset.source=source;window.ConfluenceSomnielPanel=panel;
await import('./app.mjs?v=20261202-access20b');
await import('./social-ui.mjs?v=20261201-hostlink2');
await import('./dashboard.mjs?v=20261202-shared-canvas1');
await import('./account-ui.mjs?v=20261202-link-recovery');


const {startViewportLayout}=await import('./viewport-layout.mjs?v=20261202-shared-canvas1');startViewportLayout();

const {mountDiagnostics}=await import('./diagnostics-ui.mjs?v=4');mountDiagnostics();
