// Stability Phase 1 before/after: a late older-utterance sentence must not
// become the current main caption. Runs the same event sequence through the
// HEAD (pre-change) client and the current working-tree client and compares.
//
// Usage: node scripts/experiment_client_stale_before_after.mjs
import {execSync} from 'node:child_process';
import {mkdtempSync, writeFileSync, copyFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, dirname} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..');
const commDir = join(repo, 'slbridge/animation/web/communication');
const newPath = join(commDir, 'realtime-client.mjs');

function harness(module){
  const sockets=[];
  class Socket{
    constructor(){this.readyState=0;this.bufferedAmount=0;this.sent=[];sockets.push(this);}
    send(t){this.sent.push(JSON.parse(t));}close(){this.readyState=3;this.onclose?.();}
    open(){this.readyState=1;this.onopen?.();}event(v){this.onmessage?.({data:JSON.stringify(v)});}
  }
  const c=new module.RealtimeClient({url:'ws://local',makeSocket:()=>new Socket(),now:()=>200});
  let seq=0;
  const ev=(type,data={})=>({type,protocol:'csl-realtime-v1',session_id:'s',source_epoch:c.epoch,sequence:seq++,...data});
  return {c,sockets,ev};
}

async function run(module){
  const {c,sockets,ev}=harness(module);
  const pending=c.start({fps:30});
  const socket=sockets.at(-1);socket.open();socket.event(ev('ready',{capabilities:{}}));await pending;
  socket.event(ev('word',{utterance_id:1,event_id:'n',status:'partial',gloss:'新句'}));
  socket.event(ev('sentence',{utterance_id:1,revision:1,status:'committed',text:'当前句'}));
  socket.event(ev('sentence',{utterance_id:0,revision:1,status:'committed',text:'迟到旧句'}));
  const snap=c.snapshot();
  return {current_caption:snap.currentCaption?.text??null,
          history:snap.captions.map(item=>item.original_text)};
}

// Materialise the HEAD client next to the current one so its relative
// './i18n.mjs' import resolves, then import both.
const oldSource=execSync(`git show HEAD:slbridge/animation/web/communication/realtime-client.mjs`,{cwd:repo,encoding:'utf8'});
const tmp=join(commDir, `.realtime-client.head-${process.pid}.mjs`);
writeFileSync(tmp,oldSource,{encoding:'utf8'});

try{
  const oldModule=await import(pathToFileURL(tmp).href);
  const newModule=await import(pathToFileURL(newPath).href);
  const before=await run(oldModule);
  const after=await run(newModule);
  const json={input:'word utt1, committed utt1, late committed utt0', before, after,
    stale_no_longer_covers_main:(before.current_caption==='迟到旧句'&&after.current_caption==='当前句'),
    history_kept_both:(after.history.includes('当前句')&&after.history.includes('迟到旧句'))};
  console.log(JSON.stringify(json,null,2));
  console.log('\nRESULT:',json.stale_no_longer_covers_main&&json.history_kept_both?'PASS':'FAIL');
  process.exitCode=(json.stale_no_longer_covers_main&&json.history_kept_both)?0:1;
}finally{
  try{execSync(`rm -f ${tmp}`);}catch{}
}