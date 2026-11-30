// Confluence viewport layout. Shared Somniel Login stays unchanged.
const $=id=>document.getElementById(id);
const narrow=()=>innerWidth<=850;
const short=()=>innerHeight<650;
const compactWorkspace=()=>matchMedia('(max-width:1100px), (max-height:820px)').matches;
const state=new Map();
const lists={dashboardContacts:[3,2],dashboardDevices:[2,1],dashboardSessions:[3,2],contactsList:[3,1],deviceList:[4,2],searchResult:[2,1]};
let pending=0;
function schedule(){if(!pending)pending=requestAnimationFrame(update);}
function set(el,key,value){if(el.style.getPropertyValue(key)!==value)el.style.setProperty(key,value);}
function outer(el){if(!el||!el.getClientRects().length)return 0;const c=getComputedStyle(el);return el.offsetHeight+(parseFloat(c.marginTop)||0)+(parseFloat(c.marginBottom)||0);}
function paginate(id){
 const list=$(id);if(!list)return;
 let item=state.get(id);
 if(!item){const controls=document.createElement('div');controls.className='viewport-pager';controls.setAttribute('aria-label',id+' pages');const prev=document.createElement('button'),next=document.createElement('button'),label=document.createElement('span');prev.type=next.type='button';prev.textContent='‹';next.textContent='›';prev.setAttribute('aria-label','Previous '+id+' page');next.setAttribute('aria-label','Next '+id+' page');label.setAttribute('aria-live','polite');controls.append(prev,label,next);list.after(controls);item={controls,prev,next,label,index:0,rows:[]};state.set(id,item);prev.onclick=()=>{item.index--;schedule();};next.onclick=()=>{item.index++;schedule();};}
 const rows=[...list.children];if(rows.length!==item.rows.length||rows.some((r,i)=>r!==item.rows[i])){item.index=0;item.rows=rows;}
 const size=lists[id][narrow()||short()?1:0],pages=Math.max(1,Math.ceil(rows.length/size));item.index=Math.min(pages-1,Math.max(0,item.index));
 rows.forEach((row,i)=>{const hide=i<item.index*size||i>=(item.index+1)*size;if(row.hidden!==hide)row.hidden=hide;});
 const hidden=pages<=1;if(item.controls.hidden!==hidden)item.controls.hidden=hidden;item.prev.disabled=item.index===0;item.next.disabled=item.index>=pages-1;const text=(item.index+1)+' / '+pages;if(item.label.textContent!==text)item.label.textContent=text;
}
function fitPage(){
 const main=document.querySelector('main'),page=main.querySelector('.page:not([hidden])');if(!page)return;
 const c=getComputedStyle(main),width=Math.floor(main.clientWidth-(parseFloat(c.paddingLeft)||0)-(parseFloat(c.paddingRight)||0));
 const available=Math.max(1,Math.floor(document.documentElement.clientHeight-main.getBoundingClientRect().top-(parseFloat(c.paddingTop)||0)-(parseFloat(c.paddingBottom)||0)-outer($('accountStatus'))-outer(main.querySelector('footer'))-12));
 if(width<=0)return;
 set(page,'--workspace-height',available+'px');
 // A compact session uses the actual remaining height, not a scaled screenshot.
 // Preserve normal browser zoom and keep the video area flexible.
 if(page.id==='workspace'&&compactWorkspace()&&page.dataset.view==='session'){
  set(page,'--viewport-page-width','100%');set(page,'--viewport-page-scale','1');return;
 }
 // Fit the embedded login independently of the outer account page. Keep the
 // right edge anchored at the workspace padding even when the panel is scaled.
 const guest=$('authGuest'),mount=$('somnielLoginMount');
 if(page.id==='account'&&!guest.hidden&&mount.getClientRects().length){
  set(page,'--viewport-page-width',width+'px');set(page,'--viewport-page-scale','1');
  const natural=mount.offsetHeight;
  const naturalWidth=mount.offsetWidth;
  if(natural&&naturalWidth){const scale=Math.min(1,Math.max(.05,Math.floor(Math.min(available/natural,width/naturalWidth)*1000)/1000));set(mount,'--confluence-fit-login-scale',String(scale));}
  return;
 }
 // Fixed natural width prevents zoom-induced reflow oscillation. Zoom affects layout, not just pixels.
 set(page,'--viewport-page-width',width+'px');
 const height=page.offsetHeight;if(!height)return;
 const scale=Math.min(1,Math.max(.05,Math.floor(available/height*1000)/1000));
 set(page,'--viewport-page-scale',String(Math.max(.01,scale)));
}
function fitDialog(){
 const d=$('connectionDialog');if(!d?.open)return;
 const width=Math.min(480,Math.max(1,innerWidth-24));
 set(d,'--viewport-dialog-width',width+'px');
 const height=d.offsetHeight;if(!height)return;
 set(d,'--viewport-dialog-scale',String(Math.max(.01,Math.min(1,Math.floor((document.documentElement.clientHeight-24)/height*1000)/1000))));
}
function update(){pending=0;for(const id of Object.keys(lists))paginate(id);fitPage();fitDialog();}
export function startViewportLayout(){
 const workspace=$('workspace'),bar=$('workspaceViews');
 function view(name){workspace.dataset.view=name;for(const b of bar.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.view===name));schedule();}
 bar.addEventListener('click',e=>{const b=e.target.closest('button[data-view]');if(b)view(b.dataset.view);});
 function route(){const hash=location.hash.slice(1);view(hash==='permissions'?'permissions':hash==='sessions'?'devices':'session');window.scrollTo(0,0);schedule();}
 window.addEventListener('hashchange',route);window.addEventListener('resize',schedule,{passive:true});window.visualViewport?.addEventListener('resize',schedule,{passive:true});
 const observer=new ResizeObserver(schedule);for(const el of document.querySelectorAll('main,.page,.topbar,.sidebar,#connectionDialog,#accountStatus,main>footer'))observer.observe(el);
 const mutations=new MutationObserver(schedule);mutations.observe(document.querySelector('main'),{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['hidden','open','data-mode']});
 document.fonts?.ready.then(schedule);route();schedule();
}
