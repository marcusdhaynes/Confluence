'use strict';
// The native Minternet screen-access host answers Confluence screen
// requests itself (Settings -> Confluence screen access, one-time
// sign-in). The web page's own "share your screen?" prompt must never
// appear: this script closes it the moment it opens, without touching
// the request (closing the dialog does not cancel it), and shows a
// small note that native access is handling requests.
(() => {
  let noted=false;
  function note(){
    if(noted||document.getElementById('nativeAccessNote'))return;
    noted=true;
    const el=document.createElement('div');
    el.id='nativeAccessNote';
    el.textContent='Native screen access is on: permitted friends connect without a prompt here.';
    el.style.cssText='position:fixed;left:12px;bottom:12px;z-index:9999;'+
      'background:#1c2433;color:#e8edf5;border:1px solid '+
      'border:1px solid #3a4560;border-radius:10px;padding:8px 12px;'+
      'font:13px system-ui;max-width:320px;opacity:.92';
    document.body.append(el);
    setTimeout(()=>el.remove(),8000);
  }
  function sweep(){
    const dialog=document.getElementById('screenRequestDialog');
    if(dialog&&dialog.open){dialog.close();note();}
  }
  new MutationObserver(sweep).observe(document.documentElement,
    {subtree:true,childList:true,attributes:true,attributeFilter:['open']});
  sweep();
})();
