import {handleNativeReturn} from './native-auth-bridge.mjs';
if(!handleNativeReturn(window)){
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
let ownerAdapter=null;
const ownerCallback='https://marcusdhaynes.github.io/Confluence/';
if(source==='live'&&location.origin+location.pathname===ownerCallback){
 try{
  const base='https://marcusdhaynes.github.io/Somniel/somniel-login/v1/';
  const [{account},client,config]=await Promise.all([import('./account.mjs?v=20261202-quick-connect'),import(base+'direct-owner-consent-client.mjs'),import(base+'shellagram-owner-consent-config.mjs')]);
  const appId='confluence-pages',c=config.qualifiedShellagramOwnerConsent(appId,ownerCallback);
  if(c)ownerAdapter=client.createDirectOwnerConsentAdapter({identity:account,storage:sessionStorage,appId,...c,postLaunch:({action,launch})=>{
    const f=document.createElement('form');f.method='POST';f.action=action;f.target='_top';
    const i=document.createElement('input');i.type='hidden';i.name='launch';i.value=launch;f.append(i);document.body.append(f);f.submit();
  }});
 }catch{}
}
const login=panel.mountSomnielLogin(root,{appName:'your Confluence workspace',inlineAccount:true,shellagramConsent:ownerAdapter?{officialOwnerApprovalReady:true,startOfficialOwnerApproval:args=>ownerAdapter.afterPkce(args)}:null});
window.ConfluenceOwnerAdapter=ownerAdapter;window.ConfluenceOwnerConsent=login?.shellagramConsent;root.dataset.source=source;root.dataset.somnielVersion=panel.VERSION;window.ConfluenceSomnielPanel=panel;
await import('./app.mjs?v=20261203-weak-link');
await import('./social-ui.mjs?v=20261202-permissions1080');
await import('./dashboard.mjs?v=20261203-browser-first');
await import('./account-ui.mjs?v=owner-consent-1');


const {startViewportLayout}=await import('./viewport-layout.mjs?v=20261202-quick-connect');startViewportLayout();

const {mountDiagnostics}=await import('./diagnostics-ui.mjs?v=4');mountDiagnostics();
try{await import('./updates.mjs?v=20261214');}catch{}

}
