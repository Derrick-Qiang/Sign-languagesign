// Capture one bounded JPEG at a time; missed sampling slots retain their indices.
import {cropRect} from './selection.mjs';
import {t} from './i18n.mjs';

async function encodeBlob(blob){
  const bytes=new Uint8Array(await blob.arrayBuffer());let text='';
  for(let i=0;i<bytes.length;i+=8192)text+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(text);
}

export class LiveFrameCapture{
  constructor({video,makeCanvas=()=>document.createElement('canvas'),now=()=>performance.now(),
    requestFrame=fn=>requestAnimationFrame(fn),cancelFrame=id=>cancelAnimationFrame(id),
    setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id),
    encodeBlob:encode=encodeBlob,onFrame=()=>false,onError=()=>{},onPreview=()=>{},onMetrics=()=>{},onSampling=()=>{}}){
    Object.assign(this,{video,makeCanvas,now,requestFrame,cancelFrame,setTimer,clearTimer,encode,onFrame,onError,onPreview,onMetrics,onSampling});
    this.version=0;this.active=false;this.encoding=false;this.frameHandle=this.watchHandle=null;
    this.mediaHandle=null;this.recordSampling=null;
  }
  start({fps=30,region,samplingTrace=false}){
    this.stop();
    if(!Number.isFinite(fps)||fps<10||fps>60||!region||!this.video.videoWidth||!this.video.videoHeight)throw new Error(t('rc.regionRequired'));
    this.region={...region};this.fps=fps;this.started=this.now();this.lastIndex=-1;
    this.capturedFrames=0;this.missedSlots=0;this.lastMetricsAt=-Infinity;this.lastEncodeMs=null;this.lastJpegBytes=null;
    this.width=this.video.videoWidth;this.height=this.video.videoHeight;
    this.canvas=this.makeCanvas();this.canvas.width=this.canvas.height=512;
    this.active=true;this.encoding=false;this.lastProgress=this.now();const version=this.version;
    const record=samplingTrace?(stage,data)=>{try{this.onSampling(stage,data);}catch{}}:null;
    this.recordSampling=record;
    let lastWait=null;
    if(record){
      const mediaObserver=typeof this.video.requestVideoFrameCallback==='function'&&
        typeof this.video.cancelVideoFrameCallback==='function';
      record('capture_start',{fps,width:this.width,height:this.height,region:this.region,media_observer:mediaObserver});
      if(mediaObserver)this.observeMediaFrames(version);
    }
    const fail=(message,reason)=>{if(version===this.version&&(this.active||this.draining)){
      record?.('capture_error',{frame_index:this.lastIndex,reason});this.stop();this.onError(message);
    }};
    const watch=()=>{
      if(version!==this.version||!this.active&&!this.draining)return;
      if(this.now()-this.lastProgress>=2000){fail(t('rc.captureStalled'),'capture_stalled');return;}
      this.watchHandle=this.setTimer(watch,250);
    };
    const loop=()=>{
      if(!this.active||version!==this.version)return;
      try{
      this.frameHandle=this.requestFrame(loop);
      if(this.video.videoWidth!==this.width||this.video.videoHeight!==this.height){
        fail(t('rc.sizeChanged'),'size_changed');return;
      }
      const captureMs=this.now(),timestamp=(captureMs-this.started)/1000;
      const index=Math.floor(timestamp*this.fps+1e-6);
      if(index<=this.lastIndex)return;
      if(this.encoding||this.video.readyState<2){
        if(record){
          const reason=this.encoding?'encoder_busy':'video_not_ready';
          if(lastWait?.index!==index||lastWait.reason!==reason){
            lastWait={index,reason};record('slot_wait',{frame_index:index,reason});
          }
        }
        return;
      }
      const skipped=Math.max(0,index-this.lastIndex-1);
      this.encoding=true;this.missedSlots+=skipped;this.lastIndex=index;
      const crop=cropRect(this.region,this.width,this.height),context=this.canvas.getContext('2d');
      if(!context)throw new Error('Video canvas unavailable');
      context.fillStyle='#000';context.fillRect(0,0,512,512);
      const scale=Math.max(512/crop.width,512/crop.height),side=512/scale;
      const sx=crop.x+(crop.width-side)/2,sy=crop.y+(crop.height-side)/2;
      context.drawImage(this.video,sx,sy,side,side,0,0,512,512);
      this.onPreview(this.canvas);
      let resolve;const pending=new Promise(done=>{resolve=done;});
      this.pending=pending;this.resolvePending=resolve;
      const quality=this.lastEncodeMs>50?.65:this.lastEncodeMs>33?.78:.9;
      if(record){
        const media=this.latestMediaFrame;
        record('capture_attempt',{frame_index:index,source_timestamp:timestamp,capture_ms:captureMs,
          skipped_slots:skipped,jpeg_quality:quality,
          video_time:Number.isFinite(this.video.currentTime)?this.video.currentTime:null,
          media_time:media?.time??null,presented_frames:media?.count??null,
          observation_age_ms:media?Math.max(0,captureMs-media.observedAt):null});
      }
      this.canvas.toBlob(async blob=>{
        try{
          if(version!==this.version||!this.active&&!this.draining)return;
          if(!blob||blob.size>180*1024)throw new Error(t('rc.payloadTooLarge'));
          const jpeg=await this.encode(blob);
          if(version!==this.version||!this.active&&!this.draining)return;
          this.encoding=false;
          record?.('frame_encoded',{frame_index:index,jpeg_bytes:blob.size,encode_ms:Math.max(0,this.now()-captureMs)});
          if(this.onFrame({index,timestamp,capture_ms:captureMs,jpeg})===false){this.stop();return;}
          ++this.capturedFrames;
          this.lastProgress=this.now();this.lastEncodeMs=Math.max(0,this.lastProgress-captureMs);this.lastJpegBytes=blob.size;this.publishMetrics();
        }catch(error){if(version===this.version){
          record?.('capture_error',{frame_index:index,reason:blob?.size>180*1024?'jpeg_too_large':'jpeg_encode_failed'});
          this.stop();this.onError(error.message||t('rc.captureFailed'));
        }}
        finally{if(this.pending===pending){this.pending=null;this.resolvePending=null;}resolve();}
      },'image/jpeg',quality);
      }catch{fail(t('rc.readFailed'),'canvas_read_failed');}
    };
    this.watchHandle=this.setTimer(watch,250);
    loop();
  }
  observeMediaFrames(version){
    const schedule=()=>{try{this.mediaHandle=this.video.requestVideoFrameCallback(observe);}catch{this.mediaHandle=null;}};
    const observe=(timestamp,metadata)=>{
      if(version!==this.version||!this.active)return;
      this.latestMediaFrame={time:metadata.mediaTime,count:metadata.presentedFrames,observedAt:timestamp};
      schedule();
    };
    schedule();
  }
  async finish(){
    const version=this.version;this.draining=true;this.active=false;
    if(this.frameHandle!==null)this.cancelFrame(this.frameHandle);this.frameHandle=null;
    await this.pending;
    if(version!==this.version)return false;
    this.stop();return true;
  }
  publishMetrics(force=false){
    const now=this.now();if(!force&&(!this.capturedFrames||now-this.lastMetricsAt<500))return;
    this.lastMetricsAt=now;this.onMetrics({encodeMs:this.lastEncodeMs,jpegBytes:this.lastJpegBytes,
      capturedFrames:this.capturedFrames,missedSlots:this.missedSlots,fps:this.fps});
  }
  stop(){
    if(this.active||this.draining)this.recordSampling?.('capture_end',{
      captured_frames:this.capturedFrames,missed_slots:this.missedSlots});
    if(this.active||this.draining)this.publishMetrics(true);
    ++this.version;this.active=false;this.draining=false;
    if(this.frameHandle!==null)this.cancelFrame(this.frameHandle);this.frameHandle=null;this.encoding=false;
    if(this.watchHandle!==null)this.clearTimer(this.watchHandle);this.watchHandle=null;
    if(this.mediaHandle!==null){try{this.video.cancelVideoFrameCallback(this.mediaHandle);}catch{}}
    this.mediaHandle=null;this.latestMediaFrame=null;this.recordSampling=null;
    const resolve=this.resolvePending;this.resolvePending=null;this.pending=null;resolve?.();
  }
}
