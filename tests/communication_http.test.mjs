import test from 'node:test';
import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {RecognitionController} from '../slbridge/web/communication/recognition-controller.mjs';

test('HTTP upload obtains a valid unique request ID without the secure-context UUID API',async()=>{
  const descriptor=Object.getOwnPropertyDescriptor(globalThis,'crypto');
  Object.defineProperty(globalThis,'crypto',{configurable:true,value:{getRandomValues:array=>webcrypto.getRandomValues(array)}});
  const calls=[],states=[];
  try{
    const controller=new RecognitionController({onState:state=>states.push(state),fetcher:async(url,options)=>{
      const id=new URL(url,'http://local').searchParams.get('request_id');calls.push({id,options});
      return {ok:true,json:async()=>({request_id:id,sign_language:'csl',recognized:true,text:'你好。'})};
    }});
    for(let i=0;i<20;i++)await controller.recognize(new File(['video'],'clip.webm',{type:'video/webm'}),'csl');
    assert.equal(calls.length,20);assert.equal(new Set(calls.map(call=>call.id)).size,20);
    assert.ok(calls.every(call=>/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(call.id)));
    assert.equal(states.at(-1).status,'ready');
  }finally{if(descriptor)Object.defineProperty(globalThis,'crypto',descriptor);else delete globalThis.crypto;}
});

test('request preparation failures become a visible recognition error without an unhandled rejection',async()=>{
  const states=[];let fetched=false;
  const controller=new RecognitionController({uid:()=>{throw new Error('无法准备识别请求');},onState:state=>states.push(state),fetcher:async()=>{fetched=true;}});
  await assert.doesNotReject(()=>controller.recognize(new File(['video'],'clip.mp4',{type:'video/mp4'}),'csl'));
  assert.equal(fetched,false);assert.equal(states.at(-1).status,'error');
  assert.match(states.at(-1).message,/无法准备识别请求/);assert.equal(controller.abort,null);
});

test('recognition preserves empty-result provenance and the status of a rejected HTTP request',async()=>{
  const states=[],file=new File(['video'],'clip.mp4',{type:'video/mp4'});
  const empty={request_id:'r1',sign_language:'csl',recognized:false,text:'',
    output_kind:'gloss_sequence',provenance:{model_id:'slrt-emnlp24-csl-daily'}};
  let response={ok:true,json:async()=>empty};
  const controller=new RecognitionController({uid:()=> 'r1',
    onState:state=>states.push(state),fetcher:async()=>response});
  await controller.recognize(file,'csl');
  assert.equal(states.at(-1).status,'empty');
  assert.deepEqual(states.at(-1).result,empty);
  response={ok:false,status:429,json:async()=>({detail:'busy'})};
  await controller.recognize(file,'csl');
  assert.equal(states.at(-1).status,'error');
  assert.equal(states.at(-1).httpStatus,429);
});
