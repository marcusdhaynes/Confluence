// Somniel Login central runtime. Local snapshot is recovery only, not the primary source.
const LIVE='https://marcusdhaynes.github.io/Somniel/somniel-login/v1/panel.mjs';
let panel,source='live';
try{
 if(['localhost','127.0.0.1'].includes(location.hostname))throw Error('Local regression test');
 panel=await import(LIVE+'?load='+Date.now());
 if(typeof panel.mountSomnielLogin!=='function'||Number(panel.VERSION?.split('.')[1]||0)<1)throw Error('Incompatible Somniel Login contract');
}catch{source='recovery';panel=await import('./somniel-login-recovery.mjs?v=20261129-somniel3');}
const root=document.getElementById('somnielLoginMount');
panel.mountSomnielLogin(root,{appName:'your Confluence workspace',stage:document.getElementById('authGuest')});root.dataset.source=source;
await import('./app.mjs?v=20261129-somniel2');
await import('./social-ui.mjs?v=20261129-somniel2');
await import('./dashboard.mjs?v=20261129-somniel2');
await import('./account-ui.mjs?v=20261129-somniel2');

// Preserve guest workspace access without adding visual elements to the approved panel.
window.addEventListener('keydown',e=>{if(e.key==='Escape'&&location.hash==='#account'&&!document.getElementById('authGuest').hidden&&!document.querySelector('dialog[open]'))location.hash='workspace';});
