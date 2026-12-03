// Confluence viewport layout. Shared Somniel Login stays unchanged.
const $=id=>document.getElementById(id);
const narrow=()=>innerWidth<=850;
const short=()=>innerHeight<650;
const state=new Map();
const lists={dashboardContacts:[3,2],dashboardDevices:[10,10],dashboardSessions:[3,2],contactsList:[3,1],deviceList:[10,10],searchResult:[2,1]};
let pending=0;
function schedule(){if(!pending)pending=requestAnimationFrame(update);}
function set(el,key,value){if(el.style.getPropertyValue(key)!==value)el.style.setProperty(key,value);}
function outer(el){if(!el||!el.getClientRects().length)return 0;const c=getComputedStyle(el);return el.offsetHeight+(parseFloat(c.marginTop)||0)+(parseFloat(c.marginBottom)||0);}
function paginate(id){
 const list=$(id);if(!list)return;
 let item=state.get(id);
 if(!item){const controls=document.createElement('div');controls.className='viewport-pager';controls.setAttribute('aria-label',id+' pages');const prev=document.createElement('button'),next=document.createElement('button'),label=document.createElement('span');prev.type=next.type='button';prev.textContent='‹';next.textContent='›';prev.setAttribute('aria-label','Previous '+id+' page');next.setAttribute('aria-label','Next '+id+' page');label.setAttribute('aria-live','polite');controls.append(prev,label,next);list.after(controls);item={controls,prev,next,label,index:0,rows:[]};state.set(id,item);prev.onclick=()=>{item.index--;schedule();};next.onclick=()=>{item.index++;schedule();};}
 const rows=[...list.children];if(rows.length!==item.rows.length||rows.some((r,i)=>r!==item.rows[i])){const device=id==='dashboardDevices'||id==='deviceList';const key=r=>r.dataset.deviceId||r.querySelector('[data-device-id]')?.dataset.deviceId;const prior=device?new Set(item.rows.map(key).filter(Boolean)):null;if(!prior||!rows.some(r=>prior.has(key(r))))item.index=0;item.rows=rows;}
 const size=lists[id][narrow()||short()?1:0],pages=Math.max(1,Math.ceil(rows.length/size));item.index=Math.min(pages-1,Math.max(0,item.index));
 rows.forEach((row,i)=>{const hide=i<item.index*size||i>=(item.index+1)*size;if(row.hidden!==hide)row.hidden=hide;});
 const hidden=pages<=1;if(item.controls.hidden!==hidden)item.controls.hidden=hidden;item.prev.disabled=item.index===0;item.next.disabled=item.index>=pages-1;const text=(item.index+1)+' / '+pages;if(item.label.textContent!==text)item.label.textContent=text;
}
// Keep the sidebar and all pages in the same coordinate system. On small
// screens scale a 960px design canvas to the actual viewport width. Vertical
// scrolling is intentional, like the reference layout; browser zoom remains available.
function fitCanvas(){
 const root=document.documentElement,shell=document.querySelector('.shell');
 const width=root.clientWidth,height=root.clientHeight;
 if(!width||!height||!shell)return;
 const designWidth=Math.max(960,width),scale=width/designWidth;
 set(shell,'--app-layout-width',designWidth+'px');
 set(shell,'--app-scale',String(scale));
 set(shell,'--app-layout-height',height/scale+'px');
 set(shell,'--app-dialog-height',Math.max(120,height/scale-24)+'px');
 const mount=$('somnielLoginMount'),guest=$('authGuest');
 if(!$('account').hidden&&!guest.hidden&&mount.getClientRects().length){
  const top=mount.getBoundingClientRect().top,available=Math.max(1,(height-top)/scale-12);
  const natural=mount.offsetHeight;
  if(natural)set(mount,'--confluence-fit-login-scale',String(Math.min(1,Math.max(.05,Math.floor(available/natural*1000)/1000))));
 }
}
function update(){pending=0;fitCanvas();for(const id of Object.keys(lists))paginate(id);}
export function startViewportLayout(){
 const workspace=$('workspace'),bar=$('workspaceViews');
 const targets={session:'.session-frame',people:'.people-panel',permissions:'.permission-panel',devices:'.devices-panel',profile:'.profile-panel'};
 function view(name,scroll=false){workspace.dataset.view=name;for(const b of bar.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.view===name));if(scroll){const el=workspace.querySelector(targets[name]);el?.scrollIntoView({block:'start',inline:'nearest',behavior:'instant'});}schedule();}
 bar.addEventListener('click',e=>{const b=e.target.closest('button[data-view]');if(b)view(b.dataset.view,true);});
 function route(){const hash=location.hash.slice(1);const name=hash==='permissions'?'permissions':hash==='sessions'?'devices':'session';view(name);if(name!=='session')requestAnimationFrame(()=>view(name,true));else window.scrollTo(0,0);schedule();}
 window.addEventListener('hashchange',route);window.addEventListener('resize',schedule,{passive:true});window.visualViewport?.addEventListener('resize',schedule,{passive:true});
 const observer=new ResizeObserver(schedule);for(const el of document.querySelectorAll('main,.page,.topbar,.sidebar,#connectionDialog,main>footer'))observer.observe(el);observer.observe(document.documentElement);
 const mutations=new MutationObserver(schedule);mutations.observe(document.querySelector('main'),{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['hidden','open','data-mode']});
 document.fonts?.ready.then(schedule);route();schedule();
}
