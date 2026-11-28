import {RealtimeClient} from './realtime-client.mjs';
import './embed.mjs';
import {LiveFrameCapture} from './realtime-capture.mjs';
import {ScreenSource} from './screen-capture.mjs';
import {fullRegion,videoRect,selectRegion,effectiveRegionRect} from './selection.mjs';
import {demoItems} from './realtime-demo.mjs';
import {RealtimeHandoffSender} from './conversation-transfer.mjs';
import {t,getLanguage,initLanguage} from './i18n.mjs';

const $=id=>document.getElementById(id),video=$('video'),preview=$('preview');
let stream=null,url=null,sourceType=null,sourceVersion=0,intent=0,region=null,selecting=false,drag=null;
let capabilities={enabled:false,ready:false},starting=false,disposed=false,editId=null,timer=null,rendered='';
let transportMetrics={},captureMetrics={};
let catalogItems=[],selectedDemo=null,sourceLabel=null;
let handoff=null;
const handoffHint=()=>t('r.handoff.idle');
const replaySource=()=>['file','training_replay','diagnostic_replay'].includes(sourceType);
const status=(text,error=false)=>{$('status').textContent=text;$('status').dataset.error=String(error);};
const adviceText=advice=>advice.text||({pending:t('r.advice.pending'),running:t('r.advice.running'),
  insufficient:t('r.advice.insufficient'),timeout:t('r.advice.timeout'),
  busy:t('r.advice.busy'),cancelled:t('r.advice.cancelled')}[advice.status]||t('r.advice.none'));
const reviewText=()=>t('r.review.warning');
const evidenceText=item=>item.word_evidence?.length?t('r.evidence.some',{words:item.word_evidence.join(' · ')}):t('r.evidence.none');
const client=new RealtimeClient({onUpdate:render,onMetrics:value=>{transportMetrics=value;renderMetrics();}});
const cropPreview=$('crop-preview'),effectiveRegion=$('effective-region');
const capture=new LiveFrameCapture({video,onFrame:frame=>client.sendFrame(frame),onError:message=>stop(message,true),
  onPreview:canvas=>{const context=cropPreview.getContext('2d');if(!context)return;cropPreview.width=canvas.width;cropPreview.height=canvas.height;context.drawImage(canvas,0,0);cropPreview.hidden=false;video.style.visibility='hidden';paintEffectiveRegion();},
  onMetrics:value=>{captureMetrics=value;renderMetrics();}});
const screen=new ScreenSource({onState:state=>{if(state.status==='error')status(state.message,true);if(state.status==='ended')resetSource(t('r.status.shareEnded'));}});

function applyMirror(){
  const mirrored=sourceType==='camera'&&$('mirror').checked;
  video.classList.toggle('is-mirrored',mirrored);
  video.controls=!mirrored;
}
function paintEffectiveRegion(){
  const host=cropPreview.getBoundingClientRect(),box=preview.getBoundingClientRect();
  const rect=effectiveRegionRect(host.width,host.height);
  const visible=!cropPreview.hidden&&$('effective-region-toggle').checked&&rect!==null;
  effectiveRegion.hidden=!visible;
  if(!visible||!box.width)return;
  Object.assign(effectiveRegion.style,{left:host.left-box.left+rect.x+'px',top:host.top-box.top+rect.y+'px',
    width:rect.width+'px',height:rect.height+'px'});
}
function controls(){
  const running=['running','finishing'].includes(client.status);
  $('start').disabled=starting||running||handoff?.busy||!region||!video.videoWidth||!capabilities.ready||capabilities.busy;
  $('stop').disabled=!running&&!starting;$('boundary').disabled=$('finish').disabled=client.status!=='running';
  $('select').disabled=$('full').disabled=!video.videoWidth;
  $('camera').disabled=!navigator.mediaDevices?.getUserMedia;$('screen').disabled=!navigator.mediaDevices?.getDisplayMedia;
  $('assistance-choice').hidden=!capabilities.features?.llm_assistance;
  $('assistance').disabled=running||starting;
  $('connection').textContent=capabilities.ready?(capabilities.busy&&client.status!=='running'?t('r.conn.busy'):t('r.conn.ready')):t('r.conn.offline');
  $('source-label').textContent=t('r.source.label',{label:sourceLabel??t('r.roi.none')});
  $('start').textContent=selectedDemo?t('r.startDemo'):t('r.start');
  applyMirror();
}
function renderMetrics(){
  const ms=value=>Number.isFinite(value)?t('r.metrics.ms',{n:Math.round(value)}):'—';
  $('metric-ready').textContent=ms(transportMetrics.readyMs);
  $('metric-roundtrip').textContent=ms(transportMetrics.frameRoundTripMs);
  $('metric-queue').textContent=ms(transportMetrics.queueMs);
  $('metric-processing').textContent=ms(transportMetrics.processingMs);
  $('metric-encode').textContent=ms(captureMetrics.encodeMs);
  $('metric-skipped').textContent=String(captureMetrics.missedSlots??0);
  $('metric-captured').textContent=String(captureMetrics.capturedFrames??0);
  $('metric-sent').textContent=String(transportMetrics.framesSent??0);
  $('metric-processed').textContent=String(transportMetrics.framesProcessed??0);
}
function openReview(item){
  editId=item.id;$('edit-text').value=item.text;$('edit-evidence').textContent=evidenceText(item);
  $('edit-warning').hidden=!item.review_hint;$('edit-warning').textContent=item.review_hint?reviewText():'';
  $('edit-use-words').hidden=item.word_evidence?.length!==1;
  $('edit-dialog').showModal();
}
const handoffBusy=state=>starting||['connecting','running','finishing'].includes(state.status)||handoff?.busy;
async function joinConversation(id){
  if(handoffBusy(client.snapshot()))return;
  const item=client.snapshot().captions.find(entry=>entry.id===id);if(!item?.confirmed)return;
  try{
    handoff??=new RealtimeHandoffSender({origin:window.location.origin,onState:state=>{
      $('handoff-status').textContent=state.message;$('handoff-status').dataset.error=String(state.status==='error');render(client.snapshot());
    }});
    await handoff.send(item);
  }catch(error){$('handoff-status').textContent=error.message||t('r.handoff.failed');$('handoff-status').dataset.error='true';render(client.snapshot());}
}
function render(state){
  if(['error','stopped'].includes(state.status)&&(capture?.active||capture?.draining))capture.stop();
  if(state.message)status(state.message,state.status==='error');
  const nodes=state.words.map(word=>{const span=document.createElement('span');span.className='word '+word.status;span.textContent=word.text;return span;});
  if(!nodes.length){const span=document.createElement('span');span.className='placeholder';span.textContent=t('r.words.placeholder');nodes.push(span);}
  $('words').replaceChildren(...nodes);
  const sentence=state.currentCaption;
  $('sentence').textContent=sentence?.text||t('r.sentence.placeholder');
  $('sentence-state').textContent=sentence?.confirmed?(sentence.edited?t('r.sentence.confirmedEdited'):t('r.sentence.confirmed')):sentence?.status==='committed'?(sentence.review_hint?t('r.sentence.committedHint'):t('r.sentence.committed')):sentence?.status==='pending'?t('r.sentence.completing'):sentence?.status==='rejected'?t('r.sentence.rejected'):sentence?.text?t('r.sentence.draft'):t('r.sentence.waiting');
  $('sentence-evidence').hidden=!sentence?.word_evidence?.length;
  $('sentence-evidence').textContent=sentence?evidenceText(sentence):'';
  $('review-warning').hidden=!sentence?.review_hint||sentence.confirmed;
  if($('review-warning').textContent!==reviewText())$('review-warning').textContent=reviewText();
  const currentAdvice=state.advice?.revision===sentence?.revision&&state.advice?.utterance_id===sentence?.utterance_id?state.advice:null;
  $('advice').hidden=!currentAdvice;$('advice').textContent=currentAdvice?(sentence.edited?t('r.advice.prefixOriginal',{text:adviceText(currentAdvice)}):t('r.advice.prefix',{text:adviceText(currentAdvice)})):'';
  $('timing').textContent=state.firstWordTotalMs!==null?t('r.timing',{n:(state.firstWordTotalMs/1000).toFixed(2)}):'';
  $('count').textContent=state.captions.length;$('history-empty').hidden=state.captions.length>0;
  const signature=JSON.stringify([state.captions,!!handoffBusy(state),getLanguage()]);
  if(signature!==rendered){
    rendered=signature;$('history').replaceChildren(...state.captions.map((item,index)=>{
      const li=document.createElement('li'),meta=document.createElement('small'),text=document.createElement('p'),edit=document.createElement('button'),actions=document.createElement('div');
      meta.textContent=t('r.history.item',{n:index+1,state:item.confirmed?(item.edited?t('r.sentence.confirmedEdited'):t('r.sentence.confirmed')):item.review_hint?t('r.history.reviewNeeded'):t('r.history.machine')});text.textContent=item.text;edit.textContent=t('r.history.edit');
      edit.onclick=()=>openReview(item);actions.className='caption-actions';
      if(!item.confirmed){const confirm=document.createElement('button');confirm.textContent=t('r.history.confirm');confirm.onclick=()=>client.confirm(item.id);actions.append(confirm);}
      const join=document.createElement('button');join.textContent=t('r.history.join');
      join.disabled=!item.confirmed||!!handoffBusy(state);join.title=!item.confirmed?t('r.history.joinUnconfirmed'):t('r.history.joinWhenPaused');
      join.onclick=()=>joinConversation(item.id);
      actions.append(edit,join);li.append(actions,meta,text);
      if(item.source){const origin=document.createElement('p');origin.className='note';origin.textContent=t('r.history.source',{label:item.source.label});li.append(origin);}
      if(item.word_evidence?.length){const evidence=document.createElement('p');evidence.className='note';evidence.textContent=evidenceText(item);li.append(evidence);}
      if(item.review_hint&&!item.confirmed){const warning=document.createElement('p');warning.className='review-warning';warning.textContent=reviewText();li.append(warning);}
      if(item.edited){const details=document.createElement('details'),summary=document.createElement('summary'),raw=document.createElement('p');summary.textContent=t('a.result.original');raw.textContent=item.original_text;details.append(summary,raw);
        if(item.review_hint){const hint=document.createElement('p');hint.textContent=t('r.history.originalHint',{text:reviewText()});details.append(hint);}li.append(details);}
      if(item.advice?.revision===item.revision){const advice=document.createElement('p');advice.className='note';advice.textContent=(item.edited?t('r.advice.prefixOriginal',{text:adviceText(item.advice)}):t('r.advice.prefix',{text:adviceText(item.advice)}));li.append(advice);}return li;
    }));
  }
  controls();
}
function stop(message=t('r.status.defaultPaused'),error=false){
  ++intent;starting=false;capture.stop();client.stop();cropPreview.hidden=true;video.style.visibility='';if(replaySource())video.pause();status(message,error);controls();
}
async function finishCurrent(){
  if(client.status!=='running')return;
  const action=intent,version=sourceVersion;
  if(!await capture.finish()||action!==intent||version!==sourceVersion||client.status!=='running')return;
  client.finish();if(replaySource())video.pause();controls();
  status(t('r.status.completing'));
}
function resetSource(message=t('r.status.reset')){
  stop(message);++sourceVersion;stream?.getTracks().forEach(track=>track.stop());stream=null;screen.close();
  transportMetrics={};captureMetrics={};renderMetrics();
  video.pause();video.srcObject=null;video.removeAttribute('src');video.load();if(url)URL.revokeObjectURL(url);url=null;
  region=null;sourceType=null;selectedDemo=null;sourceLabel=t('r.roi.none');$('demo-description').hidden=true;
  selecting=false;paint();$('source-empty').hidden=false;controls();
}
function loaded(){region=fullRegion();$('source-empty').hidden=true;paint();controls();status(t('r.status.upperBodyHint'));}
function paint(){
  const dimensions=[video.videoWidth,video.videoHeight,preview.clientWidth,preview.clientHeight];
  const ready=dimensions.every(value=>Number.isFinite(value)&&value>0);
  $('roi').classList.toggle('selecting',selecting);$('selection').hidden=!region||!ready;
  if(region&&ready){const frame=videoRect(...dimensions);
    Object.assign($('selection').style,{left:frame.x+region.x*frame.width+'px',top:frame.y+region.y*frame.height+'px',width:region.width*frame.width+'px',height:region.height*frame.height+'px'});}
  $('region').textContent=selecting?t('r.roi.dragNow'):region?t('r.roi.confirmed'):t('r.roi.none');
  paintEffectiveRegion();
}
async function health(){
  try{const response=await fetch('/v1/communication/realtime');capabilities=response.ok?await response.json():{ready:false};}
  catch{capabilities={ready:false};}controls();
  if(!disposed)timer=setTimeout(health,5000);
}
$('retry').onclick=()=>{clearTimeout(timer);health();loadDemos();};
async function loadDemos(){
  try{const response=await fetch('/v1/communication/demos');if(!response.ok)return;
    catalogItems=demoItems(await response.json());if(disposed||!catalogItems.length)return;
    const options=catalogItems.map(item=>{const option=document.createElement('option');option.value=item.id;option.textContent=item.title+' · '+item.annotation;return option;});
    $('demo-choice').replaceChildren(...options);$('demo-panel').hidden=false;
  }catch{$('demo-panel').hidden=true;}
}
$('demo-load').onclick=()=>{
  const item=catalogItems.find(entry=>entry.id===$('demo-choice').value);if(!item)return;
  resetSource();selectedDemo=item;sourceType=item.kind;
  sourceLabel=item.kind==='diagnostic_replay'?t('r.demo.sourceDiagnostic'):t('r.demo.sourceTraining');
  $('demo-description').textContent=t('r.demo.description',{annotation:item.annotation,note:item.note});$('demo-description').hidden=false;
  const version=sourceVersion;video.onloadedmetadata=()=>{if(version===sourceVersion)loaded();};video.src=item.media_url;video.load();controls();
};
$('camera').onclick=async()=>{
  resetSource();const version=sourceVersion;
  try{const next=await navigator.mediaDevices.getUserMedia({audio:false,video:{width:{ideal:640},height:{ideal:480},frameRate:{ideal:30,max:30}}});
    if(version!==sourceVersion||disposed){next.getTracks().forEach(track=>track.stop());return;}
    stream=next;sourceType='camera';sourceLabel=t('r.demo.cameraLabel');video.srcObject=next;video.onloadedmetadata=()=>{if(version===sourceVersion)loaded();};await video.play();
    next.getVideoTracks()[0]?.addEventListener('ended',()=>{if(stream===next)resetSource(t('r.status.cameraDetached'));});
  }catch{status(t('r.status.cameraFailed'),true);}
};
$('screen').onclick=async()=>{resetSource();const version=sourceVersion,next=await screen.open();
  if(!next)return;if(version!==sourceVersion||disposed){next.getTracks().forEach(track=>track.stop());return;}
  stream=next;sourceType='screen';sourceLabel=t('r.demo.screenLabel');video.srcObject=next;video.onloadedmetadata=()=>{if(version===sourceVersion)loaded();};try{await video.play();}catch{status(t('r.status.playPrompt'),true);}
};
$('file').onchange=()=>{const file=$('file').files[0];if(!file)return;resetSource();if(!file.size||file.size>128*1024*1024){status(t('c.videoTooLarge'),true);return;}
  sourceType='file';sourceLabel=t('r.demo.fileLabel',{name:file.name});url=URL.createObjectURL(file);const version=sourceVersion;video.onloadedmetadata=()=>{if(version===sourceVersion)loaded();};video.src=url;video.load();
};
$('select').onclick=()=>{stop(t('r.status.dragHint'));selecting=true;paint();};
$('full').onclick=()=>{stop();selecting=false;region=fullRegion();paint();controls();};
const point=event=>{const box=preview.getBoundingClientRect();return{x:event.clientX-box.left,y:event.clientY-box.top};};
$('roi').onpointerdown=event=>{if(selecting){drag=point(event);$('roi').setPointerCapture(event.pointerId);}};
$('roi').onpointermove=event=>{if(!drag||!selecting)return;const p=point(event),frame=videoRect(video.videoWidth,video.videoHeight,preview.clientWidth,preview.clientHeight);const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));const x1=clamp(drag.x,frame.x,frame.x+frame.width),y1=clamp(drag.y,frame.y,frame.y+frame.height),x2=clamp(p.x,frame.x,frame.x+frame.width),y2=clamp(p.y,frame.y,frame.y+frame.height);Object.assign($('selection').style,{left:Math.min(x1,x2)+'px',top:Math.min(y1,y2)+'px',width:Math.abs(x2-x1)+'px',height:Math.abs(y2-y1)+'px'});$('selection').hidden=false;};
$('roi').onpointerup=event=>{if(!drag)return;const selected=selectRegion(drag,point(event),video.videoWidth,video.videoHeight,preview.clientWidth,preview.clientHeight);drag=null;
  if(selected){region=selected;selecting=false;status(t('r.status.regionOk'));}paint();controls();};
$('start').onclick=async()=>{
  if(!region||document.hidden||starting||handoff?.busy)return;
  const action=++intent,version=sourceVersion;starting=true;selecting=false;paint();controls();
  captureMetrics={};renderMetrics();
  $('handoff-status').textContent=handoffHint();$('handoff-status').dataset.error='false';
  if(selectedDemo){video.pause();video.currentTime=0;}else if(sourceType==='file'&&video.ended)video.currentTime=0;
  const actual=stream?.getVideoTracks()[0]?.getSettings?.().frameRate;
  const fps=selectedDemo?.fps??(Number.isFinite(actual)?Math.max(10,Math.min(30,actual)):30);
  try{await client.start({fps,assistance:$('assistance').checked,source:{kind:sourceType,label:sourceLabel??t('r.roi.none'),...(selectedDemo?{id:selectedDemo.id}:{})}});if(action!==intent||version!==sourceVersion||document.hidden){if(action===intent)client.stop();return;}
    await video.play();if(action!==intent||version!==sourceVersion||document.hidden){if(action===intent)client.stop();return;}
    client.noteCaptureStart();capture.start({fps,region});
    if(action!==intent||version!==sourceVersion||client.status!=='running')return;
    status(t('r.status.running'));
  }catch(error){if(action===intent)stop(error.message||t('r.status.startFailed'),true);}
  finally{if(action===intent){starting=false;controls();}}
};
$('stop').onclick=()=>stop(t('r.status.aborted'));
$('boundary').onclick=()=>client.boundary();$('finish').onclick=finishCurrent;
video.addEventListener('ended',finishCurrent);
video.addEventListener('pause',()=>{if(capture.active&&replaySource()&&!video.ended)stop(t('r.status.videoPaused'));});
video.addEventListener('seeking',()=>{if(capture.active)stop(t('r.status.seeked'));});
video.addEventListener('error',()=>stop(t('r.status.videoError'),true));
$('mirror').addEventListener('change',applyMirror);
$('effective-region-toggle').addEventListener('change',paintEffectiveRegion);
$('clear').onclick=()=>{stop();client.clear();};$('edit-cancel').onclick=()=>$('edit-dialog').close();
$('edit-use-words').onclick=()=>{const item=client.snapshot().captions.find(x=>x.id===editId);if(item?.word_evidence?.length===1){$('edit-text').value=item.word_evidence[0];$('edit-warning').hidden=false;$('edit-warning').textContent=t('r.edit.useWordsNote');}};
$('edit-form').onsubmit=event=>{event.preventDefault();client.edit(editId,$('edit-text').value);$('edit-dialog').close();};
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop(t('r.status.hidden'));});
window.addEventListener('pagehide',()=>{disposed=true;clearTimeout(timer);handoff?.dispose();resetSource();});
initLanguage({docTitleKey:'r.docTitle',onSwitch:()=>{rendered='';render(client.snapshot());paint();}});
new ResizeObserver(paint).observe(preview);render(client.snapshot());health();loadDemos();
