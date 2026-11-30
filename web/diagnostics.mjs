// Local, explicit opt-in session benchmark. Never collect addresses, identities,
// SDP, device names, file contents, tokens or credentials.
export const MAX_DURATION_MS=600000, MAX_SAMPLES=600, MAX_EVENTS=120;
export const FIELDS=Object.freeze(['rtt','loss','jitter','fps','bufferMs','decodeMs','dropPct','freezes','screenKbps','availableKbps','width','height','playoutTargetMs','fileRateKbps','targetKbps','targetHeight','targetFps']);
const STATES=new Set(['connected','disconnected','failed','closed','connecting','recovering','requesting','waiting for host','preparing','new']);
const TYPES=new Set(['host','srflx','prflx','relay']);
const finite=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
const round=v=>Math.round(v*1000)/1000;
export function percentile(values,p){const a=values.filter(finite).sort((x,y)=>x-y);return a.length?round(a[Math.max(0,Math.ceil(a.length*p)-1)]):null;}
export class SessionDiagnostics{
 constructor(){this.reset();}
 reset(){this.active=false;this.started=null;this.ended=null;this.samples=[];this.events=[];this.lastState=null;}
 start(now){this.reset();this.started=now;this.active=true;}
 stop(now){if(this.active){this.ended=Math.min(now,this.started+MAX_DURATION_MS);this.active=false;}}
 check(now){if(this.active&&now-this.started>=MAX_DURATION_MS)this.stop(now);return this.active;}
 state(state,now){if(!this.check(now))return;state=String(state).toLowerCase();if(!STATES.has(state)||state===this.lastState)return;this.lastState=state;if(this.events.length<MAX_EVENTS)this.events.push({tMs:Math.max(0,Math.round(now-this.started)),state});}
 sample(input,now){
  if(!this.check(now))return;
  if(this.samples.length>=MAX_SAMPLES){this.stop(now);return;}
  const s={tMs:Math.max(0,Math.round(now-this.started)),role:input.role==='host'?'host':'viewer'};
  for(const k of FIELDS)if(finite(input[k]))s[k]=round(input[k]);
  for(const k of ['localRoute','remoteRoute'])if(TYPES.has(input[k]))s[k]=input[k];
  this.samples.push(s);
 }
 report(now){
  this.check(now);const metrics={};
  // Separate sender and receiver statistics so unlike quantities never mix.
  for(const role of ['host','viewer']){metrics[role]={};const rows=this.samples.filter(s=>s.role===role);for(const k of FIELDS){const values=rows.map(s=>s[k]).filter(finite);if(values.length)metrics[role][k]={n:values.length,p50:percentile(values,.5),p95:percentile(values,.95),p99:percentile(values,.99),min:Math.min(...values),max:Math.max(...values)};}}
  const recovery=[];let lost=null,connected=false,automatic=false;
  for(const e of this.events){
   if(e.state==='recovering'){if(lost===null)lost=e.tMs;automatic=true;}
   else if(connected&&['failed','disconnected'].includes(e.state)&&lost===null)lost=e.tMs;
   else if(e.state==='requesting'&&!automatic){lost=null;connected=false;}
   else if(e.state==='connected'){if(automatic&&lost!==null)recovery.push(e.tMs-lost);lost=null;automatic=false;connected=true;}
   else if(e.state==='closed'){lost=null;automatic=false;connected=false;}
  }
  return {schema:'confluence-browser-diagnostics-v1',durationMs:this.started===null?0:Math.max(0,Math.round((this.ended??now)-this.started)),sampleCount:this.samples.length,active:this.active,metrics,recoveryMs:recovery,events:this.events.map(e=>({...e})),samples:this.samples.map(s=>({...s})),limitations:'Browser RTP and receiver metrics; not glass-to-glass or input-to-display latency. Recovery is an explicit automatic recovery state-transition duration; excludes initial connection and manual reconnection. Missing metrics are omitted.'};
 }
}
