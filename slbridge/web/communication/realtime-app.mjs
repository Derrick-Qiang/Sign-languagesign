import {RealtimeClient} from './realtime-client.mjs';
import './embed.mjs';
import {LiveFrameCapture} from './realtime-capture.mjs';
import {ScreenSource} from './screen-capture.mjs';
import {fullRegion,videoRect,selectRegion,effectiveRegionRect} from './selection.mjs';
import {demoItems} from './realtime-demo.mjs';
import {RealtimeHandoffSender} from './conversation-transfer.mjs';
import {t,getLanguage,initLanguage} from './i18n.mjs';

const $=id=>document.getElementById(id),video=$('video'),preview=$('preview');
const ASSIST_PREF='slbridge.assistance-pref';
let stream=null,url=null,sourceType=null,sourceVersion=0,intent=0,region=null,selecting=false,drag=null;
let capabilities={enabled:false,ready:false},starting=false,disposed=false,healthChecked=false,editId=null,timer=null,rendered='';
let boundaryPending=null,boundaryTimer=null,finishPending=null,wordsSignature;
let transportMetrics={},captureMetrics={};
const rtLog=[];let rtOrigin=null,rtUiKey='';
const rtNow=()=>typeof performance!=='undefined'&&performance.now?performance.now():Date.now();
const samplingLimit=12000;
let activeSampling=null,latestSampling=null;
function recordSampling(stage,data){
  const trace=activeSampling;if(!trace)return;
  if(stage==='ws_ready'){
    trace.sessionId=data.session_id;
    trace.sourceEpoch=data.source_epoch;
    trace.serverFile=data.server_trace_file;
  }
  const sequence=trace.total++;
  trace.rows[sequence%samplingLimit]={...data,stage,trace_sequence:sequence,
    browser_ms:Math.round((rtNow()-trace.started)*1000)/1000};
}
function samplingSnapshot(){
  const trace=latestSampling;if(!trace)return null;
  const first=trace.total>samplingLimit?trace.total%samplingLimit:0;
  return{schema:'csl-sampling-trace-v1',source:'browser',created_at:trace.createdAt,
    session_id:trace.sessionId,source_epoch:trace.sourceEpoch,source_kind:trace.sourceKind,
    fps:trace.fps,server_trace_file:trace.serverFile,omitted_records:trace.total-trace.rows.length,
    records:trace.rows.slice(first).concat(trace.rows.slice(0,first))};
}
function downloadSampling(){
  const snapshot=samplingSnapshot();if(!snapshot)return;
  const id=/^[a-z0-9-]{1,64}$/i.test(snapshot.session_id||'')?snapshot.session_id:'attempt';
  const href=URL.createObjectURL(new Blob([JSON.stringify(snapshot,null,2)],{type:'application/json'}));
  const link=document.createElement('a');
  link.href=href;link.download=`sampling-browser-${id}.json`;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
}
function logMetrics(kind,value){
  const now=rtNow();if(rtOrigin===null)rtOrigin=now;
  rtLog.push({t_ms:Math.round(now-rtOrigin),kind,...value});
  if(rtLog.length>8000)rtLog.splice(0,rtLog.length-4000);
}
function logUi(state){
  const key=JSON.stringify([state.status,state.words.map(word=>[word.text,word.status]),state.currentCaption?.text??null]);
  if(key===rtUiKey)return;rtUiKey=key;
  logMetrics('ui',{status:state.status,words:state.words.map(word=>({t:word.text,s:word.status})),
    caption:state.currentCaption?.text??null,caption_status:state.currentCaption?.status??null,
    first_word_total_ms:state.firstWordTotalMs??null});
}
if(typeof window!=='undefined'){
  window.__cslRtDump=()=>JSON.stringify(rtLog);
  window.__cslRtClear=()=>{rtLog.length=0;rtOrigin=null;rtUiKey='';};
  window.__cslRtSamplingDump=()=>JSON.stringify(samplingSnapshot());
}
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
const client=new RealtimeClient({onSampling:recordSampling,onUpdate:state=>{try{logUi(state);}catch{}render(state);},onMetrics:value=>{transportMetrics=value;try{logMetrics('transport',value);}catch{}renderMetrics();}});
const wordsOnly=()=>client.sentenceTranslation===false||
  (client.sentenceTranslation===null&&capabilities.features?.sentence_translation===false);
const assistanceAvailable=()=>capabilities.features?.[wordsOnly()?'gloss_drafts':'llm_assistance']===true;
const cropPreview=$('crop-preview'),effectiveRegion=$('effective-region');
const capture=new LiveFrameCapture({video,onSampling:recordSampling,onFrame:frame=>client.sendFrame(frame),onError:message=>stop(message,true),
  onPreview:canvas=>{const context=cropPreview.getContext('2d');if(!context)return;if(cropPreview.width!==canvas.width)cropPreview.width=canvas.width;if(cropPreview.height!==canvas.height)cropPreview.height=canvas.height;context.drawImage(canvas,0,0);cropPreview.hidden=false;video.style.visibility='hidden';},
  onMetrics:value=>{captureMetrics=value;try{logMetrics('capture',value);}catch{}renderMetrics();}});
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
  const canEnd=client.status==='running'&&!finishPending;
  const words=wordsOnly();
  $('start').disabled=starting||running||handoff?.busy||!region||!video.videoWidth||!capabilities.ready||capabilities.busy;
  $('stop').disabled=!running&&!starting;$('boundary').disabled=!canEnd||!!boundaryPending;$('finish').disabled=!canEnd;
  $('start').hidden=running;
  $('finish').hidden=$('boundary').hidden=!running;
  $('stop').hidden=!running&&!starting;
  $('select').disabled=$('full').disabled=!region||running||starting;
  $('camera').disabled=!navigator.mediaDevices?.getUserMedia;$('screen').disabled=!navigator.mediaDevices?.getDisplayMedia;
  const draftAvailable=assistanceAvailable();
  $('assistance-choice').hidden=!draftAvailable;
  $('assistance-label').textContent=t(words?'r.words.enableDraft':'r.assistance');
  $('assistance').disabled=running||starting;
  if(draftAvailable&&!running&&!starting&&$('assistance').dataset.userChoice!=='1'){
    try{$('assistance').checked=localStorage.getItem(ASSIST_PREF)!=='off';}catch{$('assistance').checked=true;}
  }
  $('sampling-trace').disabled=running||starting;
  $('sampling-download').disabled=!latestSampling;
  $('connection').textContent=!healthChecked?t('c.connection.connecting'):
    !capabilities.ready?t('r.conn.offline'):capabilities.busy&&!running?t('r.conn.busy'):t('r.conn.ready');
  $('connection').dataset.ready=String(capabilities.ready===true&&(!capabilities.busy||running));
  $('retry').hidden=!healthChecked||capabilities.ready;
  $('source-label').textContent=t('r.source.label',{label:sourceLabel??t('r.roi.none')});
  $('start').textContent=selectedDemo?t('r.startDemo'):t('r.start');
  $('finish').textContent=t(words?'r.words.finish':'r.finish');
  $('boundary').textContent=t(words?'r.words.boundary':'r.boundary');
  $('realtime-description').textContent=t(words?'r.words.intro':'r.intro.body');
  $('capture-help').textContent=t(words?'r.words.help':'r.help1');
  $('translation-results').hidden=words||!(healthChecked||client.sentenceTranslation===true);
  $('handoff-status').hidden=words;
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
function renderWordSegment(item,index){
  const row=document.createElement('li'),label=document.createElement('small'),text=document.createElement('p');
  label.textContent=t(item.interrupted?'r.words.interruptedSegment':'r.words.historyItem',{n:index+1});
  text.className='word-history-source';text.lang='zh-CN';
  text.textContent=item.glosses.join(' · ');row.append(label,text);
  if(item.alternatives.some(words=>words.length)){
    const detail=document.createElement('details'),heading=document.createElement('summary'),list=document.createElement('ul');
    detail.className='word-alternatives';heading.textContent=t('r.words.alternatives');
    item.alternatives.forEach((words,i)=>{
      if(!words.length)return;
      const entry=document.createElement('li');entry.textContent=item.glosses[i]+' → '+words.join(' / ');list.append(entry);
    });
    detail.append(heading,list);row.append(detail);
  }
  if(item.draft){
    const draft=document.createElement('p'),value=item.draft;
    draft.className='gloss-draft';
    draft.dataset.state=value.status;
    if(value.status==='draft'&&value.text){
      draft.textContent=t('r.words.draft',{text:value.text});
    }else if(value.status==='needs_review'&&value.reviewHint){
      draft.textContent=draftStatusText(value.status)+' '+t('r.words.draftReviewHint',{hint:value.reviewHint});
    }else{
      draft.textContent=draftStatusText(value.status);
    }
    row.append(draft);
  }
  return row;
}

function draftStatusText(status){
  const key=({pending:'draftPending',running:'draftPending',insufficient:'draftInsufficient',
    busy:'draftBusy',timeout:'draftTimeout',cancelled:'draftCancelled'})[status];
  return t('r.words.'+(key??'draftUnavailable'));
}

function renderRecognition(state){
  const segment=state.currentWordSegment,value=segment?.draft;
  const words=segment?segment.glosses.map(text=>({text,status:'final'})):state.words;
  const revised=state.wordSegments.filter(item=>item.epoch===state.epoch&&!item.interrupted&&
    item.draft?.status==='draft'&&item.draft.text);
  const latest=revised.reduce((current,item)=>!current||item.utterance_id>current.utterance_id?item:current,null);
  const segmentNumber=latest?state.wordSegments.indexOf(latest)+1:null;
  const signature=JSON.stringify([getLanguage(),words,value,!!segment,latest,segmentNumber]);
  if(signature===wordsSignature)return;
  wordsSignature=signature;
  const pending=['pending','running'].includes(value?.status);
  const mode=pending?'pending':segment?'original':words.length?'live':'empty';
  const result=$('word-result'),label=$('recognition-state'),note=$('recognition-note');
  const labelKey=({pending:'original',original:'original',live:'live'})[mode];
  result.dataset.state=mode;
  label.hidden=mode==='empty';
  label.textContent=labelKey?t('r.words.'+labelKey):'';
  let noteText='';
  if(pending)noteText=t('r.words.draftPending');
  else if(mode==='original'&&value&&value.status!=='draft')noteText=draftStatusText(value.status);
  note.textContent=noteText;
  note.lang='';
  note.hidden=!note.textContent;
  $('word-progress-note').hidden=!words.some(word=>word.status==='partial');

  const output=$('polished-output');
  output.hidden=!latest;
  if(latest){
    const draft=latest.draft;
    $('polished-label').textContent=t('r.words.segmentPolished',{n:segmentNumber});
    $('polished-text').textContent=draft.text;
    $('polished-text').lang='zh-CN';
    const source=$('polished-source');
    source.hidden=segment?.id===latest.id;
    source.textContent=source.hidden?'':t('r.words.segmentSource',{words:latest.glosses.join(' · ')});
    source.lang='';
  }
  const nodes=words.map(word=>{
    const span=document.createElement('span');span.className='word '+word.status;
    span.lang='zh-CN';span.textContent=word.text;return span;
  });
  if(!nodes.length){
    const span=document.createElement('span');span.className='placeholder';span.textContent=t('r.words.placeholder');nodes.push(span);
  }
  $('words').replaceChildren(...nodes);
}

function render(state){
  if(['error','stopped'].includes(state.status)){
    if(capture?.active||capture?.draining)capture.stop();
    clearBoundary();
    finishPending=null;
  }
  if(state.boundaryAck&&state.boundaryAck.id===boundaryPending?.request?.id)clearBoundary();
  if(state.message)status(state.message,state.status==='error');
  renderRecognition(state);
  $('timing').textContent=state.firstWordTotalMs!==null?t('r.timing',{n:(state.firstWordTotalMs/1000).toFixed(2)}):'';
  $('history').dataset.mode=wordsOnly()?'words':'sentences';
  if(wordsOnly()){
    $('history-title').textContent=t('r.words.history');
    $('history-empty').textContent=t('r.words.historyEmpty');
    $('history-empty').hidden=state.wordSegments.length>0;
    $('count').textContent=String(state.wordSegments.length);
    $('clear').disabled=!state.wordSegments.length;
    const signature=JSON.stringify(['words',state.wordSegments,getLanguage()]);
    if(signature!==rendered){
      rendered=signature;
      $('history').replaceChildren(...state.wordSegments.map(renderWordSegment).reverse());
    }
    controls();
    return;
  }
  const sentence=state.currentCaption;
  $('sentence').textContent=sentence?.text||t('r.sentence.placeholder');
  $('sentence-state').textContent=sentence?.confirmed?(sentence.edited?t('r.sentence.confirmedEdited'):t('r.sentence.confirmed')):sentence?.status==='committed'?(sentence.review_hint?t('r.sentence.committedHint'):t('r.sentence.committed')):sentence?.status==='pending'?t('r.sentence.completing'):sentence?.status==='rejected'?t('r.sentence.rejected'):sentence?.text?t('r.sentence.draft'):t('r.sentence.waiting');
  $('sentence-evidence').hidden=!sentence?.word_evidence?.length;
  $('sentence-evidence').textContent=sentence?evidenceText(sentence):'';
  $('review-warning').hidden=!sentence?.review_hint||sentence.confirmed;
  if($('review-warning').textContent!==reviewText())$('review-warning').textContent=reviewText();
  const currentAdvice=state.advice?.revision===sentence?.revision&&state.advice?.utterance_id===sentence?.utterance_id?state.advice:null;
  $('advice').hidden=!currentAdvice;$('advice').textContent=currentAdvice?(sentence.edited?t('r.advice.prefixOriginal',{text:adviceText(currentAdvice)}):t('r.advice.prefix',{text:adviceText(currentAdvice)})):'';
  $('history-title').textContent=t('r.history.title');
  $('history-empty').textContent=t('r.history.empty');
  $('count').textContent=state.captions.length;$('history-empty').hidden=state.captions.length>0;
  $('clear').disabled=!state.captions.length;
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
function clearBoundary(){
  clearTimeout(boundaryTimer);boundaryTimer=null;boundaryPending=null;
}
function stop(message=t('r.status.defaultPaused'),error=false){
  clearBoundary();finishPending=null;
  ++intent;starting=false;capture.stop();client.stop();cropPreview.hidden=true;video.style.visibility='';if(replaySource())video.pause();status(message,error);controls();
}
async function finishCurrent(){
  if(client.status!=='running'||finishPending)return;
  const finishing={};
  finishPending=finishing;
  const boundarySend=boundaryPending?.send;
  status(t(wordsOnly()?'r.status.wordsFinishing':'r.status.completing'));controls();
  try{
    if(!await capture.finish())return;
    // Wait for an earlier boundary to be sent, without waiting for its ACK.
    await boundarySend;
    if(finishPending!==finishing||client.status!=='running')return;
    client.finish();if(replaySource())video.pause();
  }finally{
    if(finishPending===finishing){finishPending=null;controls();}
  }
}
function requestBoundary(){
  if(client.status!=='running'||boundaryPending||finishPending)return;
  const pending={};
  boundaryPending=pending;controls();
  pending.send=sendBoundary(pending);
  return pending.send;
}
async function sendBoundary(pending){
  // Place the command after the frame already being encoded when clicked.
  if(capture.pending)await capture.pending;
  if(boundaryPending!==pending||client.status!=='running')return;
  pending.request=client.boundary();
  if(!pending.request){clearBoundary();controls();return;}
  if(pending.request.id===null){
    // Old model-service builds can still accept the bare command.
    boundaryTimer=setTimeout(()=>{if(boundaryPending===pending){clearBoundary();controls();}},1500);
  }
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
  const priorMode=wordsOnly(),firstCheck=!healthChecked;
  try{const response=await fetch('/v1/communication/realtime');capabilities=response.ok?await response.json():{ready:false};}
  catch{capabilities={ready:false};}
  if(disposed)return;
  healthChecked=true;
  if(firstCheck||wordsOnly()!==priorMode)render(client.snapshot());else controls();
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
$('choose-file').onclick=()=>$('file').click();
$('select').onclick=()=>{stop(t('r.status.dragHint'));selecting=true;paint();};
$('full').onclick=()=>{stop();selecting=false;region=fullRegion();paint();controls();};
const point=event=>{const box=preview.getBoundingClientRect();return{x:event.clientX-box.left,y:event.clientY-box.top};};
$('roi').onpointerdown=event=>{if(selecting){drag=point(event);$('roi').setPointerCapture(event.pointerId);}};
$('roi').onpointermove=event=>{if(!drag||!selecting)return;const p=point(event),frame=videoRect(video.videoWidth,video.videoHeight,preview.clientWidth,preview.clientHeight);const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));const x1=clamp(drag.x,frame.x,frame.x+frame.width),y1=clamp(drag.y,frame.y,frame.y+frame.height),x2=clamp(p.x,frame.x,frame.x+frame.width),y2=clamp(p.y,frame.y,frame.y+frame.height);Object.assign($('selection').style,{left:Math.min(x1,x2)+'px',top:Math.min(y1,y2)+'px',width:Math.abs(x2-x1)+'px',height:Math.abs(y2-y1)+'px'});$('selection').hidden=false;};
$('roi').onpointerup=event=>{if(!drag)return;const selected=selectRegion(drag,point(event),video.videoWidth,video.videoHeight,preview.clientWidth,preview.clientHeight);drag=null;
  if(selected){region=selected;selecting=false;status(t('r.status.regionOk'));}paint();controls();};
$('start').onclick=async()=>{
  if(!region||document.hidden||starting||handoff?.busy)return;
  const assistance=assistanceAvailable()&&$('assistance').checked;
  const action=++intent,version=sourceVersion;starting=true;selecting=false;paint();controls();
  captureMetrics={};renderMetrics();
  $('handoff-status').textContent=handoffHint();$('handoff-status').dataset.error='false';
  if(selectedDemo){video.pause();video.currentTime=0;}else if(sourceType==='file'&&video.ended)video.currentTime=0;
  const actual=stream?.getVideoTracks()[0]?.getSettings?.().frameRate;
  const fps=selectedDemo?.fps??(Number.isFinite(actual)?Math.max(10,Math.min(30,actual)):30);
  const samplingTrace=$('sampling-trace').checked===true;
  try{
    const connection=client.start({fps,assistance,samplingTrace,
      serverTrace:capabilities.features?.sampling_trace===true,
      source:{kind:sourceType,label:sourceLabel??t('r.roi.none'),...(selectedDemo?{id:selectedDemo.id}:{})}});
    activeSampling=samplingTrace?{rows:[],total:0,started:rtNow(),createdAt:new Date().toISOString(),
      sourceKind:sourceType,fps,sessionId:null,sourceEpoch:null,serverFile:null}:null;
    if(activeSampling){latestSampling=activeSampling;controls();}
    const ready=await connection;
    if(action!==intent||version!==sourceVersion||document.hidden){if(action===intent)client.stop();return;}
    await video.play();if(action!==intent||version!==sourceVersion||document.hidden){if(action===intent)client.stop();return;}
    if(client.status!=='running'||finishPending)return;
    client.noteCaptureStart();capture.start({fps,region,samplingTrace});
    if(action!==intent||version!==sourceVersion||client.status!=='running')return;
    status(ready.capabilities?.idle_gating===true?client.message:t(wordsOnly()?'r.status.wordsRunning':'r.status.running'));
  }catch(error){if(action===intent)stop(error.message||t('r.status.startFailed'),true);}
  finally{if(action===intent){starting=false;controls();}}
};
$('stop').onclick=()=>stop(t('r.status.aborted'));
$('boundary').onclick=requestBoundary;$('finish').onclick=finishCurrent;
$('sampling-download').onclick=downloadSampling;
video.addEventListener('ended',finishCurrent);
video.addEventListener('pause',()=>{if(capture.active&&replaySource()&&!video.ended)stop(t('r.status.videoPaused'));});
video.addEventListener('seeking',()=>{if(capture.active)stop(t('r.status.seeked'));});
video.addEventListener('error',()=>stop(t('r.status.videoError'),true));
$('assistance').addEventListener('change',()=>{
  $('assistance').dataset.userChoice='1';
  try{localStorage.setItem(ASSIST_PREF,$('assistance').checked?'on':'off');}catch{}
});
$('mirror').addEventListener('change',applyMirror);
$('effective-region-toggle').addEventListener('change',paintEffectiveRegion);
$('clear').onclick=()=>{
  if(wordsOnly())client.clearWordSegments();
  else{stop();client.clear();}
};
$('edit-cancel').onclick=()=>$('edit-dialog').close();
$('edit-use-words').onclick=()=>{const item=client.snapshot().captions.find(x=>x.id===editId);if(item?.word_evidence?.length===1){$('edit-text').value=item.word_evidence[0];$('edit-warning').hidden=false;$('edit-warning').textContent=t('r.edit.useWordsNote');}};
$('edit-form').onsubmit=event=>{event.preventDefault();client.edit(editId,$('edit-text').value);$('edit-dialog').close();};
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop(t('r.status.hidden'));});
window.addEventListener('pagehide',()=>{disposed=true;clearTimeout(timer);handoff?.dispose();resetSource();});
initLanguage({docTitleKey:'r.docTitle',onSwitch:()=>{rendered='';render(client.snapshot());paint();}});
new ResizeObserver(paint).observe(preview);render(client.snapshot());health();loadDemos();
