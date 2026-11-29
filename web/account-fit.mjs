// Confluence-only layout adapter. Never edits the canonical Somniel panel.
export function fitAccountPanel(root){
 const guest=document.getElementById('authGuest'),account=document.getElementById('account'),main=root.closest('main'),top=document.querySelector('.topbar'),footer=main.querySelector('footer'),status=document.getElementById('accountStatus');
 let frame=0;
 const schedule=()=>{if(!frame)frame=requestAnimationFrame(update);};
 const outerHeight=element=>{if(!element||!element.getClientRects().length)return 0;const style=getComputedStyle(element);return element.offsetHeight+(parseFloat(style.marginTop)||0)+(parseFloat(style.marginBottom)||0);};
 function set(element,key,value){if(element.style.getPropertyValue(key)!==value)element.style.setProperty(key,value);}
 function update(){
  frame=0;
  if(account.hidden||guest.hidden||!root.getClientRects().length)return;
  if(innerWidth<=850){root.style.removeProperty('--confluence-login-scale');guest.style.removeProperty('--confluence-login-space');return;}
  const style=getComputedStyle(main),padding=(parseFloat(style.paddingTop)||0)+(parseFloat(style.paddingBottom)||0);
  const available=Math.max(0,document.documentElement.clientHeight-top.offsetHeight-padding-outerHeight(footer)-outerHeight(status)-10);
  // offsetHeight is the unzoomed layout height; zoom reserves the matching scaled space.
  const natural=root.offsetHeight;
  if(!natural)return;
  const scale=Math.max(.52,Math.min(1,Math.floor(available/natural*1000)/1000));
  set(root,'--confluence-login-scale',String(scale));
  set(guest,'--confluence-login-space',Math.floor(available)+'px');
 }
 const ro=new ResizeObserver(schedule);for(const el of [root,top,footer,status])if(el)ro.observe(el);
 const mo=new MutationObserver(schedule);mo.observe(account,{attributes:true,attributeFilter:['hidden']});mo.observe(guest,{attributes:true,attributeFilter:['hidden']});mo.observe(root,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['hidden']});
 window.addEventListener('resize',schedule,{passive:true});window.addEventListener('hashchange',schedule);document.fonts?.ready.then(schedule);schedule();
}
