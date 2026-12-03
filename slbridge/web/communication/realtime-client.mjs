// Versioned live session controller; inference stays in the model service.
import {t,getLanguage} from './i18n.mjs';

export const LIVE_PROTOCOL='csl-realtime-v1';
const ASSISTANCE_WAIT_SECONDS=15;
const ASSISTANCE_RESULT_BUDGET_MS=35000;

function localSource(value){
  const kinds=['camera','screen','file','training_replay','diagnostic_replay'];
  if(!value||!kinds.includes(value.kind))return{kind:'unknown',label:t('rtc.unlabeled')};
  const result={kind:value.kind,label:typeof value.label==='string'?value.label.slice(0,160):t('rtc.unlabeled')};
  if(typeof value.id==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(value.id))result.id=value.id;
  return result;
}

export class RealtimeClient{
  constructor({url,makeSocket=value=>new WebSocket(value),now=()=>performance.now(),onUpdate=()=>{},
    fetcher=(...args)=>globalThis.fetch(...args),onMetrics=()=>{},onSampling=()=>{}}={}){
    this.url=url;this.makeSocket=makeSocket;this.now=now;this.onUpdate=onUpdate;
    this.epoch=0;this.socket=null;this.status='idle';this.messageKey=null;this.messageText='';this.words=[];this.captions=[];
    this.sentenceTranslation=null;this.wordSegments=[];
    this.draft=null;this.advice=null;this.sessionId=null;this.lastSequence=-1;
    this.versions=new Map();this.utterance=-1;this.lastFrameRoundTripMs=null;this.firstWordMs=null;this.captureStartedAt=null;
    this.fetcher=fetcher;this.adviceJobs=new Map();
    this.onMetrics=onMetrics;this.lastMetricsAt=-Infinity;this.startRequestedAt=null;
    this.onSampling=onSampling;this.samplingTrace=false;
    this.readyMs=null;this.firstWordTotalMs=null;this.lastQueueMs=null;this.lastProcessingMs=null;
    this.source=localSource(null);
    this.framesSent=0;this.framesProcessed=0;this.summaryReceived=false;
    this.boundaryAcks=false;this.boundaryId=0;this.boundaryAck=null;
  }
  get message(){return this.messageKey?t(this.messageKey):this.messageText;}
  setMessage(key,text=''){
    this.messageKey=text?null:key;
    this.messageText=text;
  }
  get currentCaption(){return this.draft?.epoch===this.epoch?this.draft:this.captions.filter(item=>item.epoch===this.epoch).at(-1)||null;}
  get currentWordSegment(){
    const id=`${this.sessionId}:${this.utterance}`;
    return this.wordSegments.find(item=>item.id===id&&item.epoch===this.epoch&&!item.interrupted)??null;
  }
  snapshot(){return structuredClone({status:this.status,message:this.message,epoch:this.epoch,words:this.words,
    sentenceTranslation:this.sentenceTranslation,wordSegments:this.wordSegments,currentWordSegment:this.currentWordSegment,
    captions:this.captions,draft:this.draft,currentCaption:this.currentCaption,advice:this.advice,lastFrameRoundTripMs:this.lastFrameRoundTripMs,firstWordMs:this.firstWordMs,
    framesSent:this.framesSent,framesProcessed:this.framesProcessed,boundaryAck:this.boundaryAck,
    readyMs:this.readyMs,firstWordTotalMs:this.firstWordTotalMs,lastQueueMs:this.lastQueueMs,lastProcessingMs:this.lastProcessingMs});}
  emit(){this.onUpdate(this.snapshot());}
  emitMetrics(force=false){
    const now=this.now();if(!force&&now-this.lastMetricsAt<500)return;
    this.lastMetricsAt=now;this.onMetrics({epoch:this.epoch,status:this.status,readyMs:this.readyMs,
      framesSent:this.framesSent,framesProcessed:this.framesProcessed,
      frameRoundTripMs:this.lastFrameRoundTripMs,queueMs:this.lastQueueMs,processingMs:this.lastProcessingMs});
  }
  recordSampling(stage,data,enabled=this.samplingTrace){
    if(enabled){try{this.onSampling(stage,data);}catch{}}
  }
  async start({fps=30,assistance=false,source,samplingTrace=false,serverTrace=false}={}){
    this.stop();const epoch=++this.epoch;
    this.samplingTrace=samplingTrace;
    this.startRequestedAt=this.now();this.readyMs=this.firstWordTotalMs=null;
    this.source=localSource(source);
    this.framesSent=this.framesProcessed=0;this.summaryReceived=false;
    this.boundaryAcks=false;this.boundaryId=0;this.boundaryAck=null;
    this.lastQueueMs=this.lastProcessingMs=this.lastFrameRoundTripMs=null;this.lastMetricsAt=-Infinity;
    this.status='connecting';this.setMessage('rtc.preparing');this.words=[];this.draft=null;this.advice=null;
    this.sentenceTranslation=null;
    this.sessionId=null;this.lastSequence=-1;this.utterance=-1;this.versions.clear();this.firstWordMs=null;this.captureStartedAt=null;
    const url=this.url||`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/v1/communication/realtime?lang=${getLanguage()}`;
    const socket=this.makeSocket(url);this.socket=socket;this.emit();this.emitMetrics(true);
    return new Promise((resolve,reject)=>{
      this.pending={resolve,reject};
      this.timer=setTimeout(()=>{if(epoch===this.epoch)this.fail(t('rtc.prepareTimeout'));},15000);
      socket.onopen=()=>{
        if(epoch!==this.epoch)return;
        this.recordSampling('ws_start',{source_epoch:epoch,server_trace_requested:serverTrace,assistance_requested:assistance});
        socket.send(JSON.stringify({type:'start',protocol:LIVE_PROTOCOL,
          sign_language:'csl',source_epoch:epoch,fps,...(assistance?{assistance:true}:{}),
          ...(samplingTrace&&serverTrace?{sampling_trace:true}:{})}));
      };
      socket.onmessage=event=>{
        if(epoch!==this.epoch)return;
        try{this.receive(JSON.parse(event.data));}catch{this.fail(t('rtc.badMessage'));}
      };
      socket.onerror=()=>{if(epoch===this.epoch){
        this.recordSampling('ws_error',{code:'socket_error'});this.fail(t('rtc.connectFailed'));
      }};
      socket.onclose=event=>{if(epoch===this.epoch&&!['stopped','error'].includes(this.status)){
        this.recordSampling('ws_close',{code:event?.code});this.fail(t('rtc.closed'));
      }};
    });
  }
  receive(data){
    if(data.protocol!==LIVE_PROTOCOL)throw new Error('Protocol changed');
    if(data.type==='error'){
      this.recordSampling('ws_error',{code:data.code});
      this.fail(data.message||t('rtc.unavailable'));return;
    }
    if(data.source_epoch!==this.epoch||typeof data.session_id!=='string'||!Number.isInteger(data.sequence)||data.sequence<=this.lastSequence)return;
    if(data.type==='ready'){
      this.readyMs=Math.max(0,this.now()-this.startRequestedAt);
      this.boundaryAcks=data.capabilities?.boundary_ack===true;
      this.assistanceWait=data.capabilities?.assistance_wait===true;
      this.sentenceTranslation=data.capabilities?.sentence_translation!==false;
      this.sessionId=data.session_id;this.lastSequence=data.sequence;this.status='running';
      this.setMessage(data.capabilities?.idle_gating===true?'r.words.waitingMotion':'rtc.started');
      this.recordSampling('ws_ready',{session_id:this.sessionId,source_epoch:this.epoch,ready_ms:this.readyMs,
        server_trace_file:data.capabilities?.sampling_trace_file??null});
      clearTimeout(this.timer);this.pending?.resolve(data);this.pending=null;this.emit();this.emitMetrics(true);return;
    }
    if(data.session_id!==this.sessionId)return;
    this.lastSequence=data.sequence;
    if(this.samplingTrace&&['input_recovered','utterance_reset','boundary_ack','word_segment'].includes(data.type)){
      this.recordSampling(data.type,{event_sequence:data.sequence,server_ms:data.server_elapsed_ms,
        utterance_id:data.utterance_id,reason:data.reason,frame_index:data.frame_index,
        missing_frame_index:data.missing_frame_index,resumed_frame_index:data.resumed_frame_index,
        request_id:data.request_id,outcome:data.outcome,after_frame_index:data.after_frame_index,
        frame_start:data.frame_start,frame_end:data.frame_end,word_count:data.glosses?.length,interrupted:data.interrupted});
    }
    if(data.type==='word'){
      if(!Number.isInteger(data.utterance_id)||data.utterance_id<this.utterance||typeof data.gloss!=='string'||data.gloss.length>128)return;
      if(data.utterance_id!==this.utterance){this.words=[];this.advice=null;this.utterance=data.utterance_id;}
      const id=String(data.event_id);const index=this.words.findIndex(x=>x.id===id);
      if(data.status==='retracted'){if(index>=0)this.words.splice(index,1);}
      else{
        const word={id,text:data.gloss,status:data.status==='final'?'final':'partial'};
        if(index>=0)this.words[index]=word;else this.words.push(word);
        if(this.words.length>128){this.fail(t('rtc.tooLong'));return;}
        if(this.firstWordMs===null&&this.captureStartedAt!==null){
          this.firstWordMs=this.now()-this.captureStartedAt;
          this.firstWordTotalMs=Math.max(0,this.now()-this.startRequestedAt);
        }
      }
    }else if(data.type==='word_segment'){
      if(this.sentenceTranslation!==false||!Number.isInteger(data.utterance_id)||data.utterance_id<0)return;
      if(!Array.isArray(data.glosses)||!data.glosses.length||data.glosses.length>128||
        !data.glosses.every(word=>typeof word==='string'&&word.trim()&&word.length<=128))return;
      const id=`${data.session_id}:${data.utterance_id}`;
      if(this.wordSegments.some(item=>item.id===id))return;
      const alternatives=data.glosses.map((gloss,index)=>{
        const evidence=data.word_evidence?.[index];
        if(evidence?.gloss!==gloss||!Array.isArray(evidence.candidates))return [];
        return [...new Set(evidence.candidates.slice(0,10).map(item=>item?.gloss)
          .filter(value=>typeof value==='string'&&value.trim()&&value.length<=128&&value!==gloss))];
      });
      this.wordSegments.push({id,epoch:this.epoch,utterance_id:data.utterance_id,
        glosses:[...data.glosses],alternatives,interrupted:data.interrupted===true});
      if(this.wordSegments.length>200)this.wordSegments.shift();
      if(data.utterance_id>this.utterance){this.words=[];this.utterance=data.utterance_id;}
    }else if(data.type==='sentence'){
      if(this.sentenceTranslation===false)return;
      if(!Number.isInteger(data.utterance_id)||!Number.isInteger(data.revision)||data.revision<1||typeof data.text!=='string'||data.text.length>8000)return;
      const id=`${data.session_id}:${data.utterance_id}`,old=this.versions.get(id)||0;
      if(data.revision<old)return;
      const found=this.captions.find(x=>x.id===id);
      // Human review pins this caption and its original advice provenance.
      // A refused revision must not cancel a still-valid original advice job.
      if(found&&(found.confirmed||found.edited||data.revision<=found.revision))return;
      if(data.revision>old){
        for(const [jobId,job] of this.adviceJobs){
          if(job.session_id===data.session_id&&job.utterance_id===data.utterance_id&&job.revision<data.revision){
            clearTimeout(job.timer);job.controller?.abort();this.adviceJobs.delete(jobId);
          }
        }
      }
      this.versions.set(id,data.revision);if(this.versions.size>200)this.versions.delete(this.versions.keys().next().value);
      if(found)delete found.advice;
      const word_evidence=Array.isArray(data.predicted_gloss)&&data.predicted_gloss.length<=128&&
        data.predicted_gloss.every(word=>typeof word==='string'&&word.trim()&&word.length<=128)?[...data.predicted_gloss]:[];
      const review_hint=word_evidence.length===1&&data.review_hint?.reason==='single_word_expansion'?
        {reason:'single_word_expansion'}:null;
      const entry={id,epoch:this.epoch,utterance_id:data.utterance_id,revision:data.revision,text:data.text,status:data.status,
        word_evidence,review_hint,confirmed:false,source:{...this.source}};
      // A late revision for an older utterance must not become the current main
      // caption; it is still kept in history below.
      const stale=data.utterance_id<this.utterance;
      if(!stale){this.draft=entry;this.advice=null;}
      if(data.status==='rejected'&&!stale)this.setMessage('rtc.sentenceFailed',data.message);
      if(data.status==='committed'&&data.text.trim()){
        if(!found){this.captions.push({...entry,original_text:data.text,edited:false});if(this.captions.length>200)this.captions.shift();}
        else if(!found.edited)Object.assign(found,entry,{original_text:data.text});
      }
    }else if(data.type==='assistance'){
      if(!this.adviceTarget(data))return;
      if(data.status==='pending'){
        if(!/^[0-9a-f]{32}$/.test(data.job_id||''))return;
        if(this.adviceJobs.has(data.job_id))return;
        if(this.adviceJobs.size<8){
          this.applyAdvice(data);
          const job={epoch:this.epoch,session_id:this.sessionId,source_epoch:this.epoch,
            utterance_id:data.utterance_id,revision:data.revision,kind:data.kind,attempts:0,
            waitSeconds:this.assistanceWait?ASSISTANCE_WAIT_SECONDS:0,started:this.now(),sampled:this.samplingTrace};
          this.recordSampling('assistance_pending',{job_id:data.job_id,utterance_id:data.utterance_id,
            kind:data.kind,event_sequence:data.sequence});
          this.adviceJobs.set(data.job_id,job);this.pollAdvice(data.job_id,job);
        }else{
          this.applyAdvice({...data,status:'unavailable'});
          this.recordSampling('assistance_result',{job_id:data.job_id,utterance_id:data.utterance_id,
            kind:data.kind,status:'unavailable',reason:'client_budget'});
        }
      }else{
        this.applyAdvice(data);
        this.recordSampling('assistance_result',{utterance_id:data.utterance_id,kind:data.kind,
          status:data.status,reason:data.reason});
      }
    }else if(data.type==='activity'){
      if(this.sentenceTranslation!==false||this.status!=='running')return;
      if(data.state==='active')this.setMessage('r.status.wordsRunning');
      else if(data.state==='idle')this.setMessage('r.words.waitingMotion');
      else return;
    }else if(data.type==='utterance_reset'){
      this.words=[];this.draft=null;this.advice=null;this.setMessage('rtc.inputInterrupted',data.message);
      if(this.sentenceTranslation===false&&Number.isInteger(data.utterance_id)){
        this.utterance=Math.max(this.utterance,data.utterance_id+1);
      }
    }else if(data.type==='boundary_ack'){
      if(!this.boundaryAcks||data.request_id!==this.boundaryId||this.boundaryId===0||
        !['processed','rejected'].includes(data.status))return;
      this.boundaryAck={id:data.request_id,status:data.status,outcome:data.outcome};
      if(data.status==='rejected'&&this.status==='running')this.setMessage('rtc.boundaryRetry');
    }else if(data.type==='ack'){
      ++this.framesProcessed;
      const elapsed=this.now()-data.capture_ms;if(Number.isFinite(elapsed)&&elapsed>=0)this.lastFrameRoundTripMs=elapsed;
      if(this.samplingTrace)this.recordSampling('frame_ack',{frame_index:data.frame_index,event_sequence:data.sequence,
        server_ms:data.server_elapsed_ms,source_timestamp:data.source_timestamp,queue_ms:data.queue_ms,
        processing_ms:data.processing_ms,pending_frames:data.pending_frames,
        roundtrip_ms:Number.isFinite(elapsed)&&elapsed>=0?elapsed:null});
      if(Number.isFinite(data.queue_ms)&&data.queue_ms>=0)this.lastQueueMs=data.queue_ms;
      if(Number.isFinite(data.processing_ms)&&data.processing_ms>=0)this.lastProcessingMs=data.processing_ms;
      this.emitMetrics();return;
    }else if(data.type==='summary'){
      if(Number.isInteger(data.frames_processed)&&data.frames_processed>=0){
        this.framesProcessed=data.frames_processed;this.summaryReceived=true;this.emitMetrics(true);
      }
      return;
    }else if(['finished','stopped'].includes(data.type)){
      this.recordSampling('ws_end',{status:data.type,reason:data.reason,server_trace:data.sampling_trace});
      this.samplingTrace=false;
      const empty=this.summaryReceived?this.framesProcessed===0:
        this.framesSent===0&&this.framesProcessed===0&&!this.currentCaption&&!this.words.length;
      this.status=data.type==='finished'&&empty?'error':'stopped';
      this.setMessage(data.type!=='finished'?'rtc.stopped':empty?'rtc.stoppedEmpty':
        this.currentCaption?.text?'rtc.stoppedWithText':
        (this.words.length||this.wordSegments.some(item=>item.epoch===this.epoch))?'rtc.stoppedWithWords':'rtc.stoppedNothing');
      this.emitMetrics(true);
      this.emit();this.socket?.close();return;
    }
    this.emit();
  }
  noteCaptureStart(){this.captureStartedAt=this.now();}
  adviceTarget(data){
    const id=`${data.session_id}:${data.utterance_id}`;
    if(data.kind==='gloss_draft'){
      if(this.sentenceTranslation!==false||data.revision!==1)return null;
      return this.wordSegments.find(item=>item.id===id&&item.epoch===this.epoch&&!item.interrupted);
    }
    if(this.versions.get(id)!==data.revision)return null;
    return this.captions.find(item=>item.id===id&&item.revision===data.revision);
  }
  applyAdvice(data){
    const item=this.adviceTarget(data);if(!item)return false;
    if(data.kind==='gloss_draft'){
      item.draft={status:data.status,text:typeof data.text==='string'?data.text.slice(0,1024):'',
        candidateUsed:data.candidate_used===true,
        reviewHint:typeof data.review_hint==='string'?data.review_hint.trim().slice(0,160):''};
      return true;
    }
    const fallback=data.status==='pending'?t('r.advice.pendingShort'):data.status==='insufficient'?t('r.advice.insufficientShort'):t('r.advice.unfinished');
    item.advice={utterance_id:data.utterance_id,revision:data.revision,status:data.status,text:typeof data.text==='string'&&data.text?data.text.slice(0,8000):fallback};
    if(this.draft?.id===item.id)this.advice=item.advice;
    return true;
  }
  finishAdvice(id,job,data){
    this.adviceJobs.delete(id);
    if(!this.applyAdvice(data))return;
    this.emit();
    this.recordSampling('assistance_result',{job_id:id,utterance_id:job.utterance_id,kind:job.kind,
      status:data.status,reason:data.reason,requests:job.attempts,elapsed_ms:this.now()-job.started,
      queue_wait_ms:data.queue_wait_ms,latency_ms:data.latency_ms},job.sampled);
  }
  async pollAdvice(id,job){
    if(job.epoch!==this.epoch||!this.adviceJobs.has(id))return;
    const remaining=ASSISTANCE_RESULT_BUDGET_MS-(this.now()-job.started);
    if(remaining<=0){this.finishAdvice(id,job,{...job,status:'timeout',reason:'result_wait_limit'});return;}
    const wait=job.waitSeconds?`?wait_seconds=${job.waitSeconds}`:'';
    const controller=new AbortController();job.controller=controller;
    const timeout=setTimeout(()=>controller.abort(),Math.min(remaining,job.waitSeconds?job.waitSeconds*1000+4000:3000));
    ++job.attempts;
    let reason='result_fetch_failed',retryable=true;
    try{
      const response=await this.fetcher('/v1/communication/realtime/assistance/'+id+wait,{signal:controller.signal});
      if(!response.ok){
        reason=response.status===404?'job_missing':'result_http_error';retryable=response.status>=500;
        throw new Error(reason);
      }
      const data=await response.json();
      if(job.epoch!==this.epoch||!this.adviceJobs.has(id))return;
      if(data.job_id!==id||data.session_id!==job.session_id||data.source_epoch!==job.source_epoch||
         data.utterance_id!==job.utterance_id||data.revision!==job.revision||data.kind!==job.kind){
        reason='result_binding_changed';retryable=false;throw new Error(reason);
      }
      if(['pending','running'].includes(data.status)){
        job.timer=setTimeout(()=>this.pollAdvice(id,job),500);return;
      }
      this.finishAdvice(id,job,data);
    }catch{
      if(job.epoch===this.epoch&&this.adviceJobs.has(id)){
        if(retryable&&!job.retried&&this.now()-job.started<ASSISTANCE_RESULT_BUDGET_MS){
          job.retried=true;job.timer=setTimeout(()=>this.pollAdvice(id,job),500);
        }else this.finishAdvice(id,job,{...job,status:'unavailable',reason});
      }
    }finally{clearTimeout(timeout);}
  }
  sendFrame(frame,epoch=this.epoch){
    if(epoch!==this.epoch)return false;
    if(this.status!=='running'||this.socket?.readyState!==1){
      this.recordSampling('send_drop',{frame_index:frame.index,reason:'socket_not_ready'});
      return false;
    }
    const buffered=this.socket.bufferedAmount;
    if(buffered>196608){
      this.recordSampling('send_drop',{frame_index:frame.index,reason:'websocket_backlog',buffered_bytes:buffered});
      this.fail(t('rtc.backlog'));return false;
    }
    const text=JSON.stringify({...frame,type:'frame',source_epoch:epoch});
    if(text.length>262144){
      this.recordSampling('send_drop',{frame_index:frame.index,reason:'wire_size_limit',wire_bytes:text.length});
      this.fail(t('rtc.frameTooLarge'));return false;
    }
    try{
      this.socket.send(text);++this.framesSent;
      if(this.samplingTrace)this.recordSampling('frame_sent',{frame_index:frame.index,
        wire_bytes:text.length,buffered_bytes:buffered});
      return true;
    }catch{
      this.recordSampling('send_drop',{frame_index:frame.index,reason:'send_failed'});
      this.fail(t('rtc.socketDead'));return false;
    }
  }
  boundary(){
    if(this.status!=='running'||this.socket?.readyState!==1)return null;
    const id=this.boundaryAcks?++this.boundaryId:null;
    try{
      this.socket.send(JSON.stringify(id===null?{type:'boundary'}:{type:'boundary',request_id:id}));
      this.recordSampling('control_sent',{command:'boundary',request_id:id});
      return {id};
    }catch{this.fail(t('rtc.socketDead'));return null;}
  }
  finish(){
    if(this.status!=='running')return;
    if(this.socket?.readyState!==1){this.fail(t('rtc.socketDead'));return;}
    try{this.socket.send(JSON.stringify({type:'finish'}));}
    catch{this.fail(t('rtc.socketDead'));return;}
    this.recordSampling('control_sent',{command:'finish'});
    this.status='finishing';this.setMessage(this.sentenceTranslation===false?'r.status.wordsFinishing':'rtc.finishing');this.emit();
  }
  stop(samplingStatus='client_stopped'){
    this.recordSampling('ws_end',{status:samplingStatus});
    this.samplingTrace=false;
    ++this.epoch;clearTimeout(this.timer);
    for(const job of this.adviceJobs.values()){clearTimeout(job.timer);job.controller?.abort();}
    this.adviceJobs.clear();
    for(const item of this.captions)if(item.advice?.status==='pending')item.advice={...item.advice,status:'cancelled',text:t('rtc.adviceCancelled')};
    for(const item of this.wordSegments)if(item.draft?.status==='pending')item.draft={status:'cancelled',text:''};
    const socket=this.socket;this.socket=null;
    if(socket){if(socket.readyState===1)socket.send(JSON.stringify({type:'stop'}));socket.close();}
    this.pending?.reject(new Error(t('rtc.cancelled')));this.pending=null;
    this.status='stopped';this.words=[];this.draft=null;this.advice=null;this.emit();this.emitMetrics(true);
  }
  fail(message){const pending=this.pending;this.pending=null;this.stop('client_failed');this.status='error';this.setMessage(null,message);pending?.reject(new Error(message));this.emit();this.emitMetrics(true);}
  confirm(id){
    const item=this.captions.find(x=>x.id===id);if(!item)return;
    item.confirmed=true;if(this.draft?.id===id)this.draft={...item};this.emit();
  }
  edit(id,text){
    const item=this.captions.find(x=>x.id===id);
    if(item&&typeof text==='string'&&text.trim()&&text.length<=8000){
      item.text=text.trim();item.edited=item.text!==item.original_text;item.confirmed=true;
      if(this.draft?.id===id)this.draft={...item};this.emit();
    }
  }
  clearWordSegments(){
    for(const [id,job] of this.adviceJobs){
      if(job.kind==='gloss_draft'){clearTimeout(job.timer);job.controller?.abort();this.adviceJobs.delete(id);}
    }
    this.wordSegments=[];this.emit();
  }
  clear(){this.stop();this.captions=[];this.wordSegments=[];this.versions.clear();this.setMessage('rtc.cleared');this.emit();}
}
