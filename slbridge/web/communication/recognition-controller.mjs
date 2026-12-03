import {requestId as createRequestId} from './request-id.mjs';
import {t,localeTag} from './i18n.mjs';

export class RecognitionController {
  constructor({fetcher=globalThis.fetch,onState=()=>{},uid=createRequestId,maxBytes=128*1024*1024}={}){
    this.fetcher=fetcher.bind(globalThis);this.onState=onState;this.uid=uid;this.maxBytes=maxBytes;this.generation=0;this.abort=null;
  }
  invalidate(message=t('rec.invalidated')){
    this.generation++;this.abort?.abort();this.abort=null;this.onState({status:'idle',message});
  }
  cancel(){this.invalidate(t('rec.cancelled'));}
  async recognize(file,language){
    this.invalidate();
    if(!file?.size||file.size>this.maxBytes||!['csl','libras'].includes(language)){
      this.onState({status:'error',message:t('rec.tooLarge')});return;
    }
    const generation=this.generation,abort=new AbortController();this.abort=abort;
    const current=()=>generation===this.generation&&!abort.signal.aborted;
    this.onState({status:'working',message:t('rec.working')});
    try{
      const requestId=this.uid();
      const params=new URLSearchParams({sign_language:language,request_id:requestId,filename:file.name});
      const response=await this.fetcher('/v1/communication/recognitions?'+params,{method:'POST',body:file,headers:{'Content-Type':file.type||'application/octet-stream','Accept-Language':localeTag()},signal:abort.signal});
      if(!current())return;
      let data;try{data=await response.json();}catch{throw new Error(t('rec.unreadable'));}if(!current())return;
      if(!response.ok){
        this.onState({status:'error',httpStatus:response.status,
          message:typeof data?.detail==='string'?data.detail:t('rec.failed')});
        return;
      }
      if(data.request_id!==requestId||data.sign_language!==language||typeof data.recognized!=='boolean'||typeof data.text!=='string')throw new Error(t('rec.mismatch'));
      this.onState(data.recognized?{status:'ready',message:t('rec.ready'),result:data}:{status:'empty',message:t('rec.empty'),result:data});
    }catch(error){if(current())this.onState({status:'error',message:error.message||t('rec.unavailable')});}
    finally{if(current())this.abort=null;}
  }
}
