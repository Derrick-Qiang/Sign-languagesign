import {MotionStage} from '/animation/static/stage.js';
import './embed.mjs';
import {FastCompositionController} from '/generate/fast-composition-controller.mjs';
import {GenerationController} from '/generate/generate-controller.mjs';
import {Conversation,readableTranscript} from './conversation.mjs';
import {RecognitionController} from './recognition-controller.mjs';
import {requestId} from './request-id.mjs';
import {CameraCapture} from './capture.mjs';
import {RealtimeHandoffReceiver} from './conversation-transfer.mjs';
import {t,getLanguage,localeTag,initLanguage} from './i18n.mjs';

const $=id=>document.getElementById(id);
const conversation=new Conversation();
let realtimeReceiver=null;
let recognitionCapabilities={ready:false,languages:[]},recognitionBusy=false,lastRecognized=null;
let sourceFile=null,sourceUrl=null,sourceEpoch=0,sourceTooLong=false,isLive=false,isRecording=false;
let stageReady=false,plannerReady=false,plannerState='starting',generationEnabled=false,replyBusy=false,replyLoaded=false,replyMode='fast';
let pendingReply=null,shownReplyText='',toastTimer=null,recordTimer=null,readinessTimer=null,readinessEpoch=0,pollCount=0,disposed=false;
const time=value=>Math.floor((value||0)/60)+':'+String(Math.floor((value||0)%60)).padStart(2,'0');
const languageName=value=>value==='libras'?t('c.language.libras'):t('c.language.csl');
const activeReply=()=>replyMode==='fast'?fast:generator;

function notice(message){$('notice').textContent=message;$('notice').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('notice').hidden=true,4000);}
function setStatus(id,message,error=false){$(id).textContent=message;$(id).dataset.tone=error?'error':'';}
function mobileView(value){
  $('communication-grid').dataset.mobile=value;
  $('tab-understand').setAttribute('aria-pressed',String(value==='understand'));
  $('tab-express').setAttribute('aria-pressed',String(value==='express'));
}
function updateControls(){
  const selected=recognitionCapabilities.languages.find(x=>x.id===$('sign-language').value);
  $('recognize').disabled=!selected?.ready||!sourceFile||sourceTooLong||recognitionBusy||isRecording;
  $('recognition-cancel').hidden=!recognitionBusy;
  $('record-start').hidden=!isLive||isRecording;
  $('record-finish').hidden=!isRecording;
  $('camera-close').hidden=!isLive;
  $('camera-switch').hidden=isLive;
  $('upload-video').disabled=isRecording;
  $('sign-language').disabled=isRecording;
  const length=[...$('reply-text').value].length;
  $('reply-count').textContent=length+' / 200';
  const canGenerate=generationEnabled&&!['checking','starting'].includes(plannerState);
  $('send-reply').disabled=!stageReady||!(plannerReady||canGenerate)||replyBusy||!$('reply-text').value.trim()||length>200;
  $('send-reply').textContent=!plannerReady&&canGenerate?t('a.compose.generate'):t('a.compose.send');
  $('reply-cancel').hidden=!replyBusy;
  $('try-generation').disabled=!generationEnabled||replyBusy||!stageReady;
  $('motion-play').disabled=!replyLoaded;
  $('motion-stop').disabled=!replyLoaded&&!replyBusy;
  document.querySelectorAll('[data-phrase]').forEach(button=>button.disabled=!stageReady||!plannerReady||replyBusy);
  const ready=recognitionCapabilities.ready&&stageReady&&plannerReady;
  $('connection').dataset.ready=String(ready);
  $('connection').lastChild.textContent=ready?t('a.connection.ready'):recognitionCapabilities.ready?t('c.recognition.connected'):stageReady&&plannerReady?t('a.connection.textOnly'):t('a.connection.preparing');
}
function renderConversation(){
  const messages=conversation.messages;
  $('conversation-empty').hidden=messages.length>0;
  $('clear-conversation').disabled=!messages.length;$('export-conversation').disabled=!messages.length;
  $('conversation-list').replaceChildren(...messages.map(message=>{
    const item=document.createElement('li');item.className='message'+(message.direction==='sent'?' is-mine':'');
    const meta=document.createElement('div');meta.className='message-meta';
    const replay=message.provenance?.source?.kind;
    const label=document.createElement('span');label.textContent=message.direction==='sent'?t('a.conversation.mine'):
      (replay==='training_replay'?t('a.conversation.replayTraining'):replay==='diagnostic_replay'?t('a.conversation.replayDiagnostic'):t('a.conversation.theirs'))+' · '+languageName(message.sign_language);
    const clock=document.createElement('time');clock.dateTime=message.created_at;clock.textContent=new Date(message.created_at).toLocaleTimeString(localeTag(),{hour:'2-digit',minute:'2-digit'});
    meta.append(label,clock);
    const body=document.createElement('p');body.className='message-body';body.textContent=message.text;
    const actions=document.createElement('div');actions.className='message-actions';
    const copy=document.createElement('button');copy.className='quiet';copy.textContent=t('a.conversation.copy');copy.addEventListener('click',()=>copyText(message.text));
    const express=document.createElement('button');express.className='quiet';express.textContent=t('a.conversation.express');
    express.addEventListener('click',()=>{if(fillReply(message.text))beginReply('fast',true);});
    actions.append(copy,express);item.append(meta,body,actions);
    if(message.provenance?.kind==='realtime'){
      const source=document.createElement('p');source.className='small-note';source.textContent=t('a.conversation.realtimeSource',{label:message.provenance.source.label});item.append(source);
    }
    if(message.direction==='received'&&message.text!==message.original_text){
      const details=document.createElement('details'),summary=document.createElement('summary'),raw=document.createElement('p');
      summary.textContent=t('a.result.original');raw.textContent=message.original_text;details.append(summary,raw);item.append(details);
    }
    return item;
  }));
  if(messages.length)$('conversation-list').scrollTop=$('conversation-list').scrollHeight;
}
async function copyText(text){try{await navigator.clipboard.writeText(text);notice(t('a.conversation.copied'));}catch{notice(t('a.conversation.copyFailed'));}}
function resetRecognition(){lastRecognized=null;$('recognition-result').hidden=true;$('recognized-text').value='';}
const recognition=new RecognitionController({onState:state=>{
  recognitionBusy=state.status==='working';
  setStatus('recognition-status',state.message||'',state.status==='error');
  if(['working','idle','empty','error'].includes(state.status))resetRecognition();
  if(state.status==='ready'){
    lastRecognized=state.result;$('recognition-result').hidden=false;
    $('recognized-text').value=state.result.text;$('original-text').textContent=state.result.text;
    $('result-language').textContent=languageName(state.result.sign_language);
    $('recognition-kind').textContent=state.result.output_kind==='gloss_sequence'?t('a.kind.gloss'):state.result.review_status==='draft'?t('a.kind.draft'):t('a.kind.text');
    const portuguese=state.result.translations?.['pt-BR'];$('portuguese-caption').hidden=!portuguese;
    $('portuguese-caption').textContent=portuguese?t('a.portuguesePrefix')+portuguese:'';
    $('confirm-recognition').disabled=false;
    if(document.querySelector('.understand-panel').contains(document.activeElement))$('recognition-result').scrollIntoView({block:'nearest'});
  }
  updateControls();
}});
function clearSourceUrl(){if(sourceUrl)URL.revokeObjectURL(sourceUrl);sourceUrl=null;}
function showFile(file,autoRecognize=false){
  capture.close();recognition.invalidate(t('a.source.fileReady'));resetRecognition();
  sourceEpoch++;const epoch=sourceEpoch;sourceFile=file;sourceTooLong=false;isLive=false;clearSourceUrl();
  sourceUrl=URL.createObjectURL(file);const video=$('source-video');video.srcObject=null;video.src=sourceUrl;
  video.controls=true;video.muted=false;video.classList.remove('is-mirrored');video.hidden=false;$('video-empty').hidden=true;
  $('source-info').textContent=t('a.source.fileInfo',{name:file.name});
  video.onloadedmetadata=()=>{
    if(epoch!==sourceEpoch)return;
    sourceTooLong=Number.isFinite(video.duration)&&video.duration>15.05;
    if(sourceTooLong)setStatus('recognition-status',t('a.source.tooLong'),true);
    updateControls();
  };
  updateControls();if(autoRecognize)recognizeCurrent();
}
function recognizeCurrent(){
  const language=$('sign-language').value;
  if(!sourceFile||sourceTooLong)return;
  if(!recognitionCapabilities.languages.some(x=>x.id===language&&x.ready)){setStatus('recognition-status',t('a.recognition.notReady'),true);return;}
  $('source-video').pause();recognition.recognize(sourceFile,language);
}
const capture=new CameraCapture({onState:state=>{
  if(state.status!=='recording'){clearInterval(recordTimer);recordTimer=null;isRecording=false;$('record-indicator').hidden=true;}
  if(state.status==='opening')setStatus('recognition-status',t('a.camera.opening'));
  if(state.status==='preview'){
    sourceEpoch++;sourceFile=null;sourceTooLong=false;clearSourceUrl();isLive=true;resetRecognition();
    const video=$('source-video');video.removeAttribute('src');video.srcObject=state.stream;video.controls=false;video.muted=true;video.hidden=false;
    video.classList.toggle('is-mirrored',$('mirror-camera').checked);video.play().catch(()=>{});$('video-empty').hidden=true;
    setStatus('recognition-status',t('a.camera.opened'));
    $('source-info').textContent=t('a.camera.liveInfo');
  }
  if(state.status==='recording'){
    isRecording=true;$('record-indicator').hidden=false;const started=performance.now();$('record-time').textContent='0:00';
    recordTimer=setInterval(()=>$('record-time').textContent=time((performance.now()-started)/1000),200);
    setStatus('recognition-status',t('a.camera.recording'));
  }
  if(state.status==='closed'){
    if(isLive){$('source-video').srcObject=null;$('source-video').hidden=true;$('video-empty').hidden=false;}
    isLive=false;
  }
  if(state.status==='recorded')showFile(state.file,true);
  if(state.status==='error')setStatus('recognition-status',state.message,true);
  updateControls();
}});
async function openCamera(){
  if(!navigator.mediaDevices?.getUserMedia){setStatus('recognition-status',t('a.camera.unsupported'),true);return;}
  recognition.invalidate(t('a.camera.switching'));resetRecognition();await capture.open();
}

function replyState(mode,state){
  if(replyMode!==mode)return;
  replyBusy=['submitting','queued','running','loading'].includes(state.status);replyLoaded=state.status==='ready';
  const messages={idle:t('a.reply.idle'),submitting:t('a.reply.submitting'),queued:t('a.reply.queued'),running:t('a.reply.running'),loading:t('a.reply.loading'),ready:mode==='fast'?t('a.reply.fastReady'):t('a.reply.fullReady'),cancelled:t('a.reply.cancelled'),blocked:t('a.reply.blocked'),needs_review:t('a.reply.needsReview'),error:state.message||t('a.reply.error')};
  setStatus('reply-status',messages[state.status]||t('a.reply.preparing'),['error','blocked','needs_review'].includes(state.status));
  $('reply-recovery').hidden=!['blocked','needs_review'].includes(state.status);
  $('avatar-caption').textContent=state.subtitle||t('a.avatar.captionPlaceholder');
  $('avatar-status').textContent=replyBusy?t('a.avatar.preparingReply'):replyLoaded?t('a.avatar.playable'):stageReady?t('a.avatar.ready'):t('a.avatar.preparing');
  $('motion-quality').hidden=true;
  if(replyLoaded){
    shownReplyText=state.subtitle;
    const clearance=stage.tracks?.diagnostics?.body_clearance;
    $('motion-quality').hidden=!(clearance?.remaining_core_hits||clearance?.max_offset_step>.015||state.job?.quality_warning);
    if(pendingReply){
      if(!pendingReply.replay)conversation.addReply(state.subtitle,pendingReply.id);
      pendingReply=null;renderConversation();$('avatar-stage').scrollIntoView({block:'nearest'});
    }
  }
  if(['idle','submitting','cancelled','error','blocked','needs_review'].includes(state.status))shownReplyText='';
  updateControls();
}
const stage=new MotionStage($('avatar-stage'),state=>{
  $('avatar-time').textContent=state.duration>0&&state.duration<1?t('a.avatar.seconds',{a:state.time.toFixed(1),b:state.duration.toFixed(1)}):time(state.time)+' / '+time(state.duration);
  if(replyLoaded){$('avatar-status').textContent=state.playing?t('a.avatar.expressing'):state.time>=state.duration?t('a.avatar.expressDone'):t('a.avatar.paused');$('motion-play').textContent=state.playing?t('a.avatar.pause'):state.time>=state.duration?t('a.avatar.replay'):t('a.avatar.resume');}
});
const fast=new FastCompositionController({stage,onState:state=>replyState('fast',state)});
const generator=new GenerationController({stage,onState:state=>replyState('generate',state)});
function invalidateReply(message=t('a.reply.invalidated')){
  pendingReply=null;fast.invalidate(message);generator.invalidate(message);
  if(message)setStatus('reply-status',message);updateControls();
}
function fillReply(text){
  if([...text].length>200){notice(t('a.reply.tooLong'));return false;}
  invalidateReply();$('reply-text').value=text;mobileView('express');updateControls();return true;
}
function beginReply(mode=plannerReady?'fast':'generate',replay=false){
  const text=$('reply-text').value;
  if(!text.trim()||[...text].length>200){notice(t('a.reply.empty'));return;}
  if(!stageReady||(mode==='fast'&&!plannerReady)){notice(t('a.reply.notReady'));return;}
  invalidateReply('');replyMode=mode;pendingReply={id:requestId(),replay};
  if(mode==='fast')fast.generate(text);else generator.generate(text,[...text].length>30?10:6);
}
function updateCapabilityList(){
  const labels=recognitionCapabilities.languages.map(item=>t('a.settings.capabilityLine',{
    label:item.label_key?t(item.label_key):(item.label||''),
    scope:item.ready?(item.scope_key?t(item.scope_key):(item.scope||'')):t('a.settings.capabilityOffline')}));
  labels.push(t('a.settings.t2sLine',{state:stageReady&&plannerReady?t('a.settings.t2sReady'):t('a.settings.t2sPreparing')}));
  $('capability-list').replaceChildren(...labels.map(label=>{const li=document.createElement('li');li.textContent=label;return li;}));
}
async function connectServices(reset=false){
  if(disposed)return;clearTimeout(readinessTimer);if(reset)pollCount=0;const epoch=++readinessEpoch;pollCount++;
  const request=async url=>{const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(5000)});if(!response.ok)throw new Error('unavailable');return response.json();};
  const results=await Promise.allSettled([request('/v1/communication/recognition'),request('/v1/animation/composition'),request('/v1/animation/generation')]);
  if(disposed||epoch!==readinessEpoch)return;
  recognitionCapabilities=results[0].status==='fulfilled'?results[0].value:{ready:false,languages:[]};
  const composition=results[1].status==='fulfilled'?results[1].value:null;
  plannerState=composition?.planner?.state||'unavailable';
  plannerReady=composition?.enabled===true&&plannerState==='ready';generationEnabled=results[2].status==='fulfilled'&&results[2].value.enabled===true;
  if(!recognitionBusy&&!lastRecognized&&!isLive&&!sourceFile)setStatus('recognition-status',recognitionCapabilities.ready?t('a.recognition.connected'):t('a.recognition.offline'),!recognitionCapabilities.ready);
  if(!replyBusy&&!replyLoaded)setStatus('reply-status',plannerReady&&stageReady?t('a.reply.idle'):generationEnabled&&!['checking','starting'].includes(plannerState)?t('a.reply.slowPath'):t('a.reply.preparingSlow'));
  updateCapabilityList();updateControls();
  if(pollCount<60&&(composition?.planner?.state==='starting'||!recognitionCapabilities.ready&&pollCount<8))readinessTimer=setTimeout(()=>connectServices(),1500);
}

$('upload-video').addEventListener('click',()=>$('video-file').click());
$('video-file').addEventListener('change',()=>{const file=$('video-file').files[0];if(file)showFile(file);});
$('camera-open').addEventListener('click',openCamera);$('camera-switch').addEventListener('click',openCamera);
$('camera-close').addEventListener('click',()=>{capture.close();recognition.invalidate(t('a.camera.closed'));});
$('record-start').addEventListener('click',()=>{if(!capture.start())setStatus('recognition-status',t('a.camera.recordUnsupported'),true);});
$('record-finish').addEventListener('click',()=>capture.finish());$('recognize').addEventListener('click',recognizeCurrent);
$('recognition-cancel').addEventListener('click',()=>recognition.cancel());
$('sign-language').addEventListener('change',()=>{recognition.invalidate(t('a.recognition.switched'));updateControls();});
$('mirror-camera').addEventListener('change',()=>$('source-video').classList.toggle('is-mirrored',isLive&&$('mirror-camera').checked));
$('confirm-recognition').addEventListener('click',()=>{try{conversation.confirmRecognition(lastRecognized,$('recognized-text').value);$('confirm-recognition').disabled=true;renderConversation();notice(t('a.conversation.added'));}catch(error){notice(error.message);}});
$('use-recognition').addEventListener('click',()=>{if(fillReply($('recognized-text').value)){$('reply-text').focus();notice(t('a.conversation.broughtIn'));}});
$('reply-form').addEventListener('submit',event=>{event.preventDefault();if(!$('send-reply').disabled)beginReply();});
$('reply-text').addEventListener('input',()=>{invalidateReply();updateControls();});
$('reply-cancel').addEventListener('click',()=>{pendingReply=null;activeReply().cancel();});
$('try-generation').addEventListener('click',()=>beginReply('generate'));
document.querySelectorAll('[data-phrase]').forEach(button=>button.addEventListener('click',()=>{fillReply(button.dataset.phrase);beginReply();}));
$('motion-play').addEventListener('click',()=>{if(stage.clock.playing)activeReply().pause();else activeReply().play();});
$('motion-stop').addEventListener('click',()=>{if(replyBusy){pendingReply=null;activeReply().cancel();}else activeReply().stop();});
$('motion-slow').addEventListener('click',()=>{const enabled=$('motion-slow').getAttribute('aria-pressed')!=='true';$('motion-slow').setAttribute('aria-pressed',String(enabled));stage.setSpeed(enabled?0.5:1);});
$('motion-closeup').addEventListener('click',()=>{const enabled=$('motion-closeup').getAttribute('aria-pressed')!=='true';$('motion-closeup').setAttribute('aria-pressed',String(enabled));stage.setView(enabled?'hands':'front');});
$('settings-open').addEventListener('click',()=>{$('settings').showModal();updateCapabilityList();});
$('retry-connections').addEventListener('click',()=>connectServices(true));
$('tab-understand').addEventListener('click',()=>mobileView('understand'));$('tab-express').addEventListener('click',()=>mobileView('express'));
$('clear-conversation').addEventListener('click',()=>{recognition.invalidate(t('a.conversation.cleared'));invalidateReply(t('a.conversation.clearedReply'));conversation.clear();renderConversation();$('undo-clear').hidden=false;});
$('undo-clear').addEventListener('click',()=>{
  if(conversation.undoClear()){
    renderConversation();notice(t('a.conversation.restored'));
    setStatus('recognition-status',sourceFile?t('a.conversation.restoredVideo'):t('a.conversation.restoredNext'));
    setStatus('reply-status',t('a.conversation.restoredReply'));
  }
  $('undo-clear').hidden=true;
});
$('export-conversation').addEventListener('click',()=>{
  const blob=new Blob(['\ufeff'+readableTranscript(conversation.export())],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob);
  const link=document.createElement('a');link.href=url;link.download=t('c.download.conversation');link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
window.addEventListener('pagehide',()=>{disposed=true;realtimeReceiver?.dispose();clearTimeout(readinessTimer);clearTimeout(toastTimer);clearInterval(recordTimer);capture.close();clearSourceUrl();recognition.invalidate();fast.invalidate();generator.invalidate();stage.dispose();});
if(window.opener&&window.location.hash==='#realtime-dialogue'){
  realtimeReceiver=new RealtimeHandoffReceiver({origin:window.location.origin,opener:window.opener,onTransfer:payload=>{
    const added=conversation.confirmRealtime(payload);renderConversation();mobileView('express');$('reply-text').focus();
    notice(added?t('a.conversation.handoffAdded'):t('a.conversation.handoffDuplicate'));return added;
  },onError:notice});
}
stage.ready.then(()=>{stageReady=true;stage.renderer.domElement.setAttribute('aria-label',t('c.language.cslAvatar'));$('avatar-status').textContent=t('a.avatar.ready');if(plannerReady)setStatus('reply-status',t('a.reply.idle'));updateCapabilityList();updateControls();}).catch(()=>{$('avatar-status').textContent=t('a.avatar.unavailable');setStatus('reply-status',t('a.avatar.loadFailed'),true);});
initLanguage({docTitleKey:'a.docTitle',onSwitch:()=>{
  renderConversation();updateControls();updateCapabilityList();
  if(!replyBusy&&!replyLoaded&&!recognitionBusy)setStatus('reply-status',plannerReady&&stageReady?t('a.reply.idle'):t('a.reply.preparingSlow'));
}});
renderConversation();updateControls();connectServices();
