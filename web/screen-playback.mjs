// One stable screen stream per peer. Track events may arrive in any order.
export class ScreenPlayback {
 constructor(video,{active=()=>true,onMedia=()=>{},onBlocked=()=>{},stream=new MediaStream()}={}){
  this.video=video;this.active=active;this.onMedia=onMedia;this.onBlocked=onBlocked;this.stream=stream;this.closed=false;this.playing=false;this.listeners=[];
  this.onReady=()=>this.ensurePlaying();
  for(const name of ['loadedmetadata','canplay'])video.addEventListener(name,this.onReady);
 }
 current(){return !this.closed&&this.active()&&this.video.srcObject===this.stream;}
 add(track){
  if(this.closed||!this.active()||this.stream.getTracks().some(t=>t.id===track.id))return;
  this.stream.addTrack(track);
  track.addEventListener('unmute',this.onReady);this.listeners.push(track);
  if(this.video.srcObject!==this.stream){this.video.srcObject=this.stream;this.onMedia();}
  this.ensurePlaying();
 }
 async ensurePlaying(){
  if(!this.current()||this.playing||!this.stream.getVideoTracks().length)return;
  if(!this.video.paused&&this.video.readyState>=2)return;
  this.playing=true;
  try{await this.video.play();}
  catch(error){
   if(!this.current())return;
   if(error?.name==='NotAllowedError'){
    // Muted autoplay is allowed in more browsers. Keep the mute control
    // available so the viewer may explicitly restore audio.
    this.video.muted=true;this.onMedia();
    try{await this.video.play();}catch{if(this.current()){this.video.controls=true;this.onBlocked();}}
   }else if(error?.name!=='AbortError'){this.video.controls=true;this.onBlocked();}
  }finally{this.playing=false;}
 }
 close(){this.closed=true;for(const name of ['loadedmetadata','canplay'])this.video.removeEventListener(name,this.onReady);for(const track of this.listeners)track.removeEventListener('unmute',this.onReady);this.listeners=[];}
}
