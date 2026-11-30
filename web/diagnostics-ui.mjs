import {SessionDiagnostics} from './diagnostics.mjs?v=2';
const $=id=>document.getElementById(id);
export function mountDiagnostics(){
 const d=new SessionDiagnostics(),dialog=$('diagnosticsDialog');let tick=null;
 const render=()=>{const r=d.report(performance.now());$('diagnosticsStart').disabled=r.active;$('diagnosticsStop').disabled=!r.active;$('diagnosticsExport').disabled=d.started===null;$('diagnosticsClear').disabled=d.started===null;$('diagnosticsStatus').textContent=(r.active?'Recording locally':d.started===null?'Not recording':'Recording stopped')+' · '+r.sampleCount+' samples · '+(r.durationMs/1000).toFixed(1)+' s';const rows=[];for(const role of ['host','viewer'])for(const [key,label] of [['rtt','RTT (ms)'],['jitter','Jitter (ms)'],['loss','Packet loss (%)'],['fps','Decoded FPS'],['bufferMs','Jitter buffer (ms)'],['decodeMs','Decode (ms)'],['dropPct','Dropped frames (%)'],['screenKbps','Screen bitrate (kbps)']]){const v=r.metrics[role][key];if(v)rows.push(role+' · '+label+': p50 '+v.p50+' / p95 '+v.p95+' / p99 '+v.p99+' (n='+v.n+')');}$('diagnosticsSummary').textContent=rows.join('\n')||'No supported metrics recorded yet.';if(!r.active&&tick!==null){clearInterval(tick);tick=null;}};
 $('diagnosticsOpen').onclick=()=>{if(!dialog.open)dialog.showModal();render();};
 $('diagnosticsClose').onclick=()=>dialog.close();
 $('diagnosticsStart').onclick=()=>{d.start(performance.now());d.state($('connection').textContent,performance.now());if(tick!==null)clearInterval(tick);tick=setInterval(render,1000);render();};
 $('diagnosticsStop').onclick=()=>{d.stop(performance.now());render();};
 $('diagnosticsClear').onclick=()=>{d.reset();render();};
 $('diagnosticsExport').onclick=()=>{if(d.started===null)return;const url=URL.createObjectURL(new Blob([JSON.stringify(d.report(performance.now()),null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='confluence-stream-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
 window.addEventListener('confluence-metrics',e=>{if(d.active){d.sample(e.detail,performance.now());if(dialog.open)render();}});
 const observer=new MutationObserver(()=>d.state($('connection').textContent,performance.now()));observer.observe($('connection'),{childList:true,characterData:true,subtree:true});
 window.addEventListener('confluence-account-signout',()=>{d.reset();render();});window.addEventListener('pagehide',()=>{d.reset();if(tick!==null)clearInterval(tick);});
 $('diagnosticsOpen').dataset.ready='true';render();
}
