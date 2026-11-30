// Dedicated disposable Linux CI runner only. Shape local UDP, not external interfaces.
// Both peers share one kernel: one-way delay applies at each egress traversal.
import {execFileSync} from 'node:child_process';
import {writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {SessionDiagnostics,percentile} from '../web/diagnostics.mjs';
const tc=(...args)=>execFileSync('sudo',['-n','tc',...args],{encoding:'utf8'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const scenarios=[
 {name:'baseline',args:[]},
 {name:'latency-jitter',args:['delay','35ms','10ms','distribution','normal']},
 {name:'loss',args:['loss','3%']},
 {name:'limited-bandwidth',args:['rate','2mbit']},
 {name:'combined',args:['delay','50ms','15ms','loss','5%','rate','1mbit']},
 {name:'restored',args:[]},
 {name:'restored-settled',args:[]}
];
function qstats(){const q=JSON.parse(tc('-j','-s','qdisc','show','dev','lo')).find(x=>x.handle==='30:');return {packets:q?.packets??0,drops:q?.drops??0,bytes:q?.bytes??0};}
export async function runNetworkBenchmark(host,viewer){
 const output={schema:'confluence-browser-netem-v1',environment:'Linux CI, two Chromium contexts, synthetic capture, mocked signaling; local UDP egress shaping; not physical WAN or competitor comparison',secondsPerScenario:10,source:'synthetic 1280x720 moving test pattern at 30 fps',scenarios:[]};
 let installed=false;
 try{
  // Never run on a user workstation; explicitly enabled in the isolated CI job.
  assert.equal(process.env.GITHUB_ACTIONS,'true');assert.equal(process.platform,'linux');
  tc('qdisc','replace','dev','lo','root','handle','1:','prio','bands','3','priomap',...Array(16).fill('0'));installed=true;
  tc('filter','add','dev','lo','parent','1:','protocol','ip','prio','10','u32','match','ip','protocol','17','0xff','flowid','1:3');
  tc('filter','add','dev','lo','parent','1:','protocol','ipv6','prio','20','flower','ip_proto','udp','classid','1:3');
  await viewer.evaluate(()=>{window.benchmarkSamples=[];window.benchmarkStates=[];window.benchmarkFrames=[];const video=document.querySelector('#video');if(typeof video.requestVideoFrameCallback==='function'){const frame=(now,metadata)=>{if(window.benchmarkFrames.length<3000)window.benchmarkFrames.push({now,presentedFrames:metadata.presentedFrames});video.requestVideoFrameCallback(frame);};video.requestVideoFrameCallback(frame);}window.addEventListener('confluence-metrics',e=>{if(window.benchmarkSamples.length<1000)window.benchmarkSamples.push({t:performance.now(),...e.detail});});const el=document.querySelector('#connection');new MutationObserver(()=>window.benchmarkStates.push({t:performance.now(),state:el.textContent})).observe(el,{childList:true,characterData:true,subtree:true});});
  await host.evaluate(()=>{window.benchmarkHostSamples=[];window.addEventListener('confluence-metrics',e=>{if(window.benchmarkHostSamples.length<1000)window.benchmarkHostSamples.push({t:performance.now(),...e.detail});});});
  for(const s of scenarios){
   tc('qdisc','replace','dev','lo','parent','1:3','handle','30:','netem','limit','200',...s.args);
   await sleep(1000);
   const before=qstats();
   const start=await viewer.evaluate(()=>{window.benchmarkSamples=[];window.benchmarkStates=[];window.benchmarkFrames=[];return {t:performance.now(),state:document.querySelector('#connection').textContent,frames:document.querySelector('#video').getVideoPlaybackQuality().totalVideoFrames};});
   const hostStart=await host.evaluate(()=>{window.benchmarkHostSamples=[];return performance.now();});
   await sleep(10000);
   const end=await viewer.evaluate(()=>({t:performance.now(),frames:document.querySelector('#video').getVideoPlaybackQuality().totalVideoFrames,state:document.querySelector('#connection').textContent,samples:window.benchmarkSamples,states:window.benchmarkStates,frameTimes:window.benchmarkFrames}));
   const hostEnd=await host.evaluate(()=>({t:performance.now(),samples:window.benchmarkHostSamples}));const hd=new SessionDiagnostics();hd.start(hostStart);for(const sample of hostEnd.samples)hd.sample(sample,sample.t);hd.stop(hostEnd.t);const hostReport=hd.report(hostEnd.t);
   const after=qstats(),d=new SessionDiagnostics();d.start(start.t);d.state(start.state,start.t);
   for(const sample of end.samples)d.sample(sample,sample.t);for(const state of end.states)d.state(state.state,state.t);d.stop(end.t);
   const summary=d.report(end.t),packets=Math.max(0,after.packets-before.packets),drops=Math.max(0,after.drops-before.drops);
   const timestamps=end.frameTimes.map(x=>x.now).filter(t=>t>=start.t&&t<=end.t);const intervals=timestamps.slice(1).map((t,i)=>t-timestamps[i]);
   const gaps=timestamps.length?[timestamps[0]-start.t,...intervals,end.t-timestamps.at(-1)]:[end.t-start.t];
   const presentation={callbackSamples:timestamps.length,intervalP50Ms:percentile(intervals,.5),intervalP95Ms:percentile(intervals,.95),intervalP99Ms:percentile(intervals,.99),longestObservedGapMs:Math.round(Math.max(...gaps)),gapsOver250Ms:gaps.filter(x=>x>250).length};
   const result={name:s.name,netem:s.args,packets,drops,presentation,framesPresented:Math.max(0,end.frames-start.frames),connection:end.state,...summary,hostReport};
   output.scenarios.push(result);await writeFile('browser-network-benchmark.json',JSON.stringify(output,null,2));
   console.log('NETEM',JSON.stringify({name:s.name,packets,drops,frames:result.framesPresented,samples:summary.sampleCount,presentation,state:end.state,metrics:summary.metrics.viewer,hostMetrics:hostReport.metrics.host}));
   assert.ok(packets>0,'No UDP packets traversed the selected netem qdisc; impairment not verified');
   if(s.name==='baseline'||s.name.startsWith('restored')){assert.equal(end.state,'connected');assert.ok(result.framesPresented>0);assert.ok(summary.sampleCount>=3);assert.ok(hostReport.metrics.host.targetKbps?.n>=3,'Missing sender adaptation telemetry');assert.ok(presentation.callbackSamples>=3,'No frame presentation callbacks observed');}
  }
  console.log('PASS: measured real UDP impairment scenarios; baseline and restored playback verified');
 }finally{if(installed)try{tc('qdisc','del','dev','lo','root');}catch(e){console.error('netem cleanup failed',e.message);throw e;}await writeFile('browser-network-benchmark.json',JSON.stringify(output,null,2));}
}
