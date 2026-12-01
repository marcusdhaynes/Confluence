'use strict';
// A web-only extension must never falsely claim that unattended native
// hosting is available. The trusted extension host announces live status.
(()=>{if(location.origin!=='https://marcusdhaynes.github.io'||!location.pathname.startsWith('/Confluence/'))return;
 const root=document.documentElement;
 window.addEventListener('confluence-native-host-state',e=>{
  if(e.detail?.available===true)root.dataset.confluenceBrowserAccessExtension='4';
  else delete root.dataset.confluenceBrowserAccessExtension;
 });
})();
