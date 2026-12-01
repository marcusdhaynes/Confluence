// Somniel Login central runtime. Local snapshot is recovery only, not the primary source.
const LIVE='https://marcusdhaynes.github.io/Somniel/somniel-login/v1/panel.mjs';
let panel,source='live';
try{
 if(['localhost','127.0.0.1'].includes(location.hostname))throw Error('Local regression test');
 panel=await import(LIVE+'?load='+Date.now());
 if(typeof panel.mountSomnielLogin!=='function'||(Number(panel.VERSION?.split('.')[1]||0)<1||(Number(panel.VERSION?.split('.')[1]||0)===1&&Number(panel.VERSION?.split('.')[2]||0)<3)))throw Error('Incompatible Somniel Login contract');
}catch{source='recovery';panel=await import('./somniel-login-recovery.mjs?v=20261129-somniel5');}
const root=document.getElementById('somnielLoginMount');
panel.mountSomnielLogin(root,{appName:'your Confluence workspace'});root.dataset.source=source;
await import('./app.mjs?v=20261201-devicecompact1');
await import('./social-ui.mjs?v=20261201-devices1');
await import('./dashboard.mjs?v=20261201-devicecompact1');
await import('./account-ui.mjs?v=20261201-devicecompact1');


const {startViewportLayout}=await import('./viewport-layout.mjs?v=20261130-strip1');startViewportLayout();

const {mountDiagnostics}=await import('./diagnostics-ui.mjs?v=4');mountDiagnostics();
