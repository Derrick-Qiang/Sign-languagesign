import {t} from './i18n.mjs';

const CAMERA_MIME_TYPES=['video/webm;codecs=vp8','video/mp4','video/webm'];

export class CameraCapture {
  constructor({getUserMedia=constraints=>navigator.mediaDevices.getUserMedia(constraints),Recorder=globalThis.MediaRecorder,
    onState=()=>{},maxSeconds=12,setTimer=(callback,ms)=>globalThis.setTimeout(callback,ms),clearTimer=id=>globalThis.clearTimeout(id)}={}){
    this.getUserMedia=getUserMedia;this.Recorder=Recorder;this.onState=onState;this.maxSeconds=maxSeconds;
    this.setTimer=setTimer;this.clearTimer=clearTimer;this.epoch=0;this.stream=null;this.recorder=null;this.timer=null;
  }
  close(){
    this.epoch++;if(this.timer)this.clearTimer(this.timer);this.timer=null;
    const recorder=this.recorder;this.recorder=null;
    const stream=this.stream;this.stream=null;
    if(recorder?.state==='recording')recorder.stop();
    stream?.getTracks().forEach(track=>track.stop());this.onState({status:'closed'});
  }
  async open(){
    this.close();const epoch=this.epoch;this.onState({status:'opening'});
    try{
      const stream=await this.getUserMedia({audio:false,video:{facingMode:'user',width:{ideal:1280},height:{ideal:720}}});
      if(epoch!==this.epoch){stream.getTracks().forEach(track=>track.stop());return false;}
      this.stream=stream;this.onState({status:'preview',stream});return true;
    }catch{if(epoch===this.epoch)this.onState({status:'error',message:t('cam.openFailed')});return false;}
  }
  // A supplied preview stream stays owned by its caller.
  start({stream=this.stream,mimeTypes=CAMERA_MIME_TYPES}={}){
    if(!stream||!this.Recorder||this.recorder)return false;
    const epoch=this.epoch,chunks=[];
    const mime=mimeTypes.find(type=>this.Recorder.isTypeSupported?.(type));
    let recorder;
    try{recorder=new this.Recorder(stream,mime?{mimeType:mime,videoBitsPerSecond:1500000}:{});}catch{
      this.close();this.onState({status:'error',message:t('cam.recordFailed')});return false;
    }
    this.recorder=recorder;let ownedTimer=null;
    recorder.ondataavailable=event=>{if(event.data?.size)chunks.push(event.data);};
    recorder.onstop=()=>{
      if(ownedTimer)this.clearTimer(ownedTimer);if(this.timer===ownedTimer)this.timer=null;
      if(this.recorder===recorder)this.recorder=null;
      if(this.stream===stream){stream.getTracks().forEach(track=>track.stop());this.stream=null;}
      if(epoch!==this.epoch)return;
      const type=recorder.mimeType||mime||chunks[0]?.type||'video/webm',extension=type.includes('mp4')?'mp4':'webm';
      const file=new File(chunks,t('cam.fileBase')+'.'+extension,{type});
      this.onState(file.size?{status:'recorded',file}:{status:'error',message:t('cam.emptyRecording')});
    };
    recorder.onerror=()=>{if(epoch===this.epoch){this.close();this.onState({status:'error',message:t('cam.recorderAborted')});}};
    try{recorder.start();}catch{this.close();this.onState({status:'error',message:t('cam.recordFailed')});return false;}
    this.onState({status:'recording'});ownedTimer=this.setTimer(()=>{if(this.recorder===recorder)this.finish();},this.maxSeconds*1000);this.timer=ownedTimer;return true;
  }
  finish(){if(this.recorder?.state==='recording')this.recorder.stop();}
}
