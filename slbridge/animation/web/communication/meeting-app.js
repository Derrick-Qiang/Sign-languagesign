import {fullRegion,videoRect,selectRegion,cropRect} from './selection.mjs';
import './embed.mjs';
import {ScreenSource,RegionRecorder} from './screen-capture.mjs';
import {CaptionSession,captionKind,clock} from './caption-session.mjs';
import {t,getLanguage,initLanguage} from './i18n.mjs';

const $=id=>document.getElementById(id),video=$('meeting-video'),box=$('preview-box');
let source=null,sourceVersion=0,sourceUrl=null,ready=false,region=null,running=false,sourceEnded=false,disposed=false;
let captureIntent=0,starting=false;
let capabilities={ready:false,languages:[]},connectionVersion=0,connectionTimer=null,toastTimer=null,editId=null,drag=null,rendered='';
const status=(text,error=false)=>{$('capture-status').textContent=text;$('capture-status').dataset.error=String(error);};
const notify=text=>{clearTimeout(toastTimer);$('notice').textContent=text;$('notice').hidden=false;toastTimer=setTimeout(()=>$('notice').hidden=true,4000);};
const capabilityLabel=item=>item.label_key?t(item.label_key):(item.label||'');
const capabilityScope=item=>item.ready?(item.scope_key?t(item.scope_key):(item.scope||'')):t('m.settings.capabilityPreparing');
function renderCapabilities(){
  const lines=capabilities.languages.map(item=>t('m.settings.capabilityLine',{label:capabilityLabel(item),scope:capabilityScope(item)})+(item.model_id?' · '+item.model_id:''));
  $('capability-list').replaceChildren(...(lines.length?lines:[t('m.settings.capabilityOffline')]).map(text=>{const li=document.createElement('li');li.textContent=text;return li;}));
}
const session=new CaptionSession({onUpdate:renderSession});
const recorder=new RegionRecorder({video,onSegment:(file,meta)=>session.enqueue(file,meta),onState:state=>{
  if(state.status==='recording'){
    $('capture-badge').hidden=false;$('segment-progress').textContent=state.seconds===undefined?t('m.progress.started'):t('m.progress.clip',{seconds:state.seconds.toFixed(1)});
    if(recorder.canvas)drawCrop(recorder.canvas);
  }else if(['error','reselect'].includes(state.status)){
    pauseCapture(state.message);if(state.status==='reselect'){region=null;paintSelection();}
    status(state.message,true);
  }else if(state.status==='short')notify(state.message);
}});
const screen=new ScreenSource({onState:state=>{
  if(state.status==='opening')status(t('m.status.pickShareScreen'));
  if(state.status==='error')status(state.message,true);
  if(state.status==='ended'){resetSource();status(t('m.status.shareEnded'));}
}});

function updateControls(){
  const language=capabilities.languages.find(x=>x.id===$('sign-language').value);
  $('start-captions').disabled=!ready||!region||!language?.ready||running||starting;
  $('start-captions').hidden=running;$('pause-captions').hidden=!running;$('submit-segment').hidden=!running;
  $('start-captions').textContent=sourceEnded?t('m.restart'):session.status==='paused'?t('m.resume'):t('m.start');
  $('full-region').disabled=!ready;$('reselect').disabled=!ready;$('end-source').disabled=!source;
  $('selection-overlay').dataset.running=String(running);$('capture-badge').hidden=!running;
  $('connection').dataset.ready=String(!!language?.ready);
  $('connection').textContent=language?.ready?t('c.recognition.connected'):language?t('c.recognition.preparing'):t('c.recognition.offline');
  const sharingSupported=!!navigator.mediaDevices?.getDisplayMedia;
  $('share-screen').disabled=!sharingSupported;
  $('share-screen').title=sharingSupported?t('m.share.titleSupport'):t('m.share.titleUnsupported');
}

function renderSession(state){
  $('caption-count').textContent=state.captions.length;
  $('history-empty').hidden=state.captions.length>0;
  $('export-captions').disabled=!state.captions.length;$('clear-captions').disabled=!state.captions.length;
  $('undo-clear').hidden=!state.canUndo;
  $('session-notice').hidden=!state.notice;$('session-notice').textContent=state.notice;
  const phase=state.busy?t('m.phase.busy'):running?t('m.phase.capturing'):state.status==='paused'?t('m.phase.paused'):sourceEnded?t('m.phase.replayEnded'):t('m.phase.idle');
  $('caption-state').textContent=phase;$('caption-state').dataset.busy=String(state.busy);
  $('queue-status').textContent=state.busy?t('m.queue.busy')+(state.pending?t('m.queue.busyMore',{n:state.pending}):'')+t('c.period'):
    t('m.queue.append')+(state.skipped?t('m.queue.skipped',{n:state.skipped}):'')+(state.empty?t('m.queue.emptyResults',{n:state.empty}):'');
  const latest=state.captions.at(-1);document.querySelector('.current-caption').dataset.empty=String(!latest);
  $('live-caption').textContent=latest?.text||t('m.live.placeholder');
  $('caption-kind').textContent=latest?`${captionKind(latest.output_kind)} · ${latest.edited?t('cap.edited'):t('m.kind.reviewTag')}`:t('m.live.idleHint');
  const signature=JSON.stringify([state.captions,getLanguage()]);
  if(signature!==rendered){
    const oldCount=$('caption-history').children.length;rendered=signature;
    $('caption-history').replaceChildren(...state.captions.map((item,index)=>{
      const row=document.createElement('li');row.dataset.segmentId=item.id;
      const meta=document.createElement('div');meta.className='caption-meta';
      const label=document.createElement('span');label.textContent=`${clock(item.start_seconds)}–${clock(item.end_seconds)} · ${captionKind(item.output_kind)}${item.edited?' · '+t('m.kind.editedTag'):''}`;
      const edit=document.createElement('button');edit.textContent=t('m.edit.button');edit.setAttribute('aria-label',t('m.edit.buttonAria',{n:index+1}));
      edit.addEventListener('click',()=>{editId=item.id;$('edit-text').value=item.text;$('edit-dialog').showModal();$('edit-text').focus();});
      meta.append(label,edit);const text=document.createElement('p');text.className='caption-text';text.textContent=item.text;row.append(meta,text);
      if(item.edited){const details=document.createElement('details'),summary=document.createElement('summary'),raw=document.createElement('p');summary.textContent=t('m.originalDetails');raw.textContent=item.original_text;details.append(summary,raw);row.append(details);}
      return row;
    }));
    if(state.captions.length>oldCount)$('caption-history').scrollTop=$('caption-history').scrollHeight;
  }
  if(sourceEnded&&!running&&!state.busy&&!state.pending&&state.status==='stopped')status(t('m.status.replayDone'));
  updateControls();
}

function drawCrop(canvas){
  const preview=$('crop-preview'),context=preview.getContext('2d');context.clearRect(0,0,preview.width,preview.height);
  const scale=Math.min(preview.width/canvas.width,preview.height/canvas.height),w=canvas.width*scale,h=canvas.height*scale;
  context.drawImage(canvas,(preview.width-w)/2,(preview.height-h)/2,w,h);$('crop-empty').hidden=true;
}
function paintSelection(){
  $('selection-rect').hidden=!ready||!region;
  if(!ready||!region){$('region-label').textContent=ready?t('m.region.dragNow'):t('m.region.dragFirst');return;}
  const frame=videoRect(video.videoWidth,video.videoHeight,box.clientWidth,box.clientHeight);
  Object.assign($('selection-rect').style,{left:frame.x+region.x*frame.width+'px',top:frame.y+region.y*frame.height+'px',width:region.width*frame.width+'px',height:region.height*frame.height+'px'});
  const crop=cropRect(region,video.videoWidth,video.videoHeight);
  $('region-label').textContent=region.width===1&&region.height===1?t('m.region.wholeFrame'):t('m.region.confirmed',{w:crop.width,h:crop.height});
  const canvas=document.createElement('canvas');canvas.width=crop.width;canvas.height=crop.height;
  canvas.getContext('2d').drawImage(video,crop.x,crop.y,crop.width,crop.height,0,0,crop.width,crop.height);drawCrop(canvas);
}
function pauseCapture(message=t('m.status.pausedDefault')){
  captureIntent++;starting=false;running=false;recorder.pause();if(source?.type==='file')video.pause();session.pause();
  $('segment-progress').textContent=t('m.progress.paused');status(message);updateControls();
}
function resetSource(){
  const version=++sourceVersion;captureIntent++;starting=false;running=false;ready=false;region=null;sourceEnded=false;source=null;
  recorder.pause();session.stop();screen.close();video.onloadeddata=null;video.onerror=null;video.pause();
  video.srcObject=null;video.removeAttribute('src');video.load();video.hidden=true;
  if(sourceUrl)URL.revokeObjectURL(sourceUrl);sourceUrl=null;
  $('preview-empty').hidden=false;$('selection-overlay').hidden=true;$('selection-rect').hidden=true;$('crop-empty').hidden=false;
  $('crop-preview').getContext('2d').clearRect(0,0,160,100);
  $('source-label').textContent=t('m.source.none');$('segment-progress').textContent=t('m.progress.idle');paintSelection();updateControls();return version;
}
function configureVideo(version){
  video.hidden=false;$('preview-empty').hidden=true;
  video.onloadeddata=()=>{
    if(version!==sourceVersion)return;
    if(video.videoWidth<32||video.videoHeight<32){status(t('m.status.tooSmallVideo'),true);return;}
    ready=true;region=fullRegion();$('selection-overlay').hidden=false;paintSelection();updateControls();
    status(t('m.status.videoReady'));
  };
  video.onerror=()=>{if(version===sourceVersion){ready=false;status(t('m.status.badVideo'),true);updateControls();}};
}
async function chooseScreen(){
  const version=resetSource();const stream=await screen.open();
  if(!stream||version!==sourceVersion)return;
  source={type:'screen',name:stream.getVideoTracks()[0]?.label||t('m.source.screenFallback')};$('source-label').textContent=source.name;
  configureVideo(version);video.srcObject=stream;
  try{await video.play();}catch{status(t('m.status.previewFailed'),true);}updateControls();
}
function chooseFile(file){
  if(!file?.size||file.size>128*1024*1024){notify(t('c.videoTooLarge'));return;}
  const version=resetSource();source={type:'file',name:file.name};$('source-label').textContent=t('m.status.demoFile',{name:file.name});
  configureVideo(version);sourceUrl=URL.createObjectURL(file);video.src=sourceUrl;video.load();updateControls();
}
async function startCaptions(){
  if(!ready||!region||running||starting||document.hidden)return;
  const version=sourceVersion,intent=++captureIntent;starting=true;updateControls();
  if(sourceEnded||video.ended){video.currentTime=0;sourceEnded=false;}
  try{
    await video.play();if(version!==sourceVersion||intent!==captureIntent||disposed||document.hidden)return;
    const sourceEpoch=session.start({language:$('sign-language').value,sourceLabel:source.name});running=true;
    recorder.start({region,sourceEpoch,mode:$('segment-mode').value,maxSeconds:$('segment-mode').value==='interval'?6:8});
    status($('segment-mode').value==='interval'?t('m.status.intervalMode'):t('m.status.pauseMode'));
    renderSession(session.snapshot());
  }catch(error){if(intent===captureIntent){pauseCapture(t('m.status.startFailed'));status(error.message||t('m.status.startError'),true);}}
  finally{if(intent===captureIntent){starting=false;updateControls();}}
}
video.addEventListener('ended',async()=>{
  if(source?.type!=='file'||!running)return;
  const version=sourceVersion,epoch=session.epoch;running=false;sourceEnded=true;updateControls();status(t('m.status.finishing'));
  await recorder.finish();
  if(version!==sourceVersion||epoch!==session.epoch)return;
  session.finishInput();
  const state=session.snapshot();renderSession(state);
  if(state.busy||state.pending)status(t('m.status.finalBusy'));
});

function point(event){const bounds=box.getBoundingClientRect();return {x:event.clientX-bounds.left,y:event.clientY-bounds.top};}
$('selection-overlay').addEventListener('pointerdown',event=>{
  if(!ready||running||event.button!==0)return;
  drag={start:point(event),previous:region};event.currentTarget.setPointerCapture(event.pointerId);event.preventDefault();
});
$('selection-overlay').addEventListener('pointermove',event=>{
  if(!drag)return;
  const value=selectRegion(drag.start,point(event),video.videoWidth,video.videoHeight,box.clientWidth,box.clientHeight);
  if(value){region=value;paintSelection();}
});
$('selection-overlay').addEventListener('pointerup',event=>{
  if(!drag)return;
  const value=selectRegion(drag.start,point(event),video.videoWidth,video.videoHeight,box.clientWidth,box.clientHeight);
  region=value||drag.previous;drag=null;paintSelection();updateControls();
  status(value?t('m.status.regionOk'):t('m.status.regionRejected'));
});
$('selection-overlay').addEventListener('pointercancel',()=>{if(drag){region=drag.previous;drag=null;paintSelection();}});
new ResizeObserver(()=>{if(ready)paintSelection();}).observe(box);

async function connectServices(){
  if(disposed)return;clearTimeout(connectionTimer);const version=++connectionVersion;
  try{
    const response=await fetch('/v1/communication/recognition',{cache:'no-store',signal:AbortSignal.timeout(6000)});
    if(!response.ok)throw new Error('unavailable');const value=await response.json();
    if(version!==connectionVersion||disposed)return;
    capabilities={...value,languages:Array.isArray(value.languages)?value.languages:[]};
  }catch{if(version!==connectionVersion||disposed)return;capabilities={ready:false,languages:[]};}
  renderCapabilities();
  if(!source&&!session.snapshot().captions.length)status(capabilities.ready?t('m.status.pickShare'):t('m.status.preparing'),!capabilities.ready);
  updateControls();connectionTimer=setTimeout(connectServices,capabilities.ready?12000:2500);
}
$('share-screen').addEventListener('click',chooseScreen);
$('upload-demo').addEventListener('click',()=>$('source-file').click());
$('source-file').addEventListener('change',()=>{const file=$('source-file').files[0];if(file)chooseFile(file);$('source-file').value='';});
$('start-captions').addEventListener('click',startCaptions);
$('pause-captions').addEventListener('click',()=>pauseCapture());
$('submit-segment').addEventListener('click',()=>recorder.submit());
$('end-source').addEventListener('click',()=>{resetSource();status(t('m.status.captureEnded'));});
$('reselect').addEventListener('click',()=>{pauseCapture(t('m.status.pausedReselect'));});
$('full-region').addEventListener('click',()=>{pauseCapture(t('m.status.fullFrame'));region=fullRegion();paintSelection();updateControls();});
$('sign-language').addEventListener('change',()=>{pauseCapture(t('m.status.languageSwitched'));});
$('segment-mode').addEventListener('change',()=>pauseCapture(t('m.status.modeSwitched')));
$('settings-open').addEventListener('click',()=>$('settings').showModal());
$('retry-connections').addEventListener('click',connectServices);
$('edit-close').addEventListener('click',()=>$('edit-dialog').close());
$('edit-form').addEventListener('submit',event=>{event.preventDefault();try{session.edit(editId,$('edit-text').value);$('edit-dialog').close();}catch(error){notify(error.message);}});
$('clear-captions').addEventListener('click',()=>{pauseCapture(t('m.status.pausedClear'));session.clear();});
$('undo-clear').addEventListener('click',()=>session.undoClear());
$('export-captions').addEventListener('click',()=>{
  const url=URL.createObjectURL(new Blob([session.transcript()],{type:'text/plain;charset=utf-8'}));
  const link=document.createElement('a');link.href=url;link.download=t('c.download.meeting');link.click();setTimeout(()=>URL.revokeObjectURL(url),4000);
});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&(running||starting))pauseCapture(t('m.status.hidden'));});
window.addEventListener('pagehide',()=>{disposed=true;connectionVersion++;clearTimeout(connectionTimer);clearTimeout(toastTimer);resetSource();});
initLanguage({docTitleKey:'m.docTitle',onSwitch:()=>{
  rendered='';renderSession(session.snapshot());paintSelection();updateControls();renderCapabilities();
  if(!running&&!starting&&!source)status(capabilities.ready?t('m.status.pickShare'):t('m.status.preparing'),!capabilities.ready);
}});
renderSession(session.snapshot());connectServices();
