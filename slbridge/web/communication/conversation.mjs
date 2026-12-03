import {requireValidatedRealtimeTransfer} from './conversation-transfer.mjs';
import {t,localeTag} from './i18n.mjs';

export class Conversation {
  constructor({now=()=>new Date().toISOString(),limit=200}={}){this.now=now;this.limit=limit;this.items=[];this.cleared=null;}
  get messages(){return structuredClone(this.items);}
  append(message){
    if(typeof message.text!=='string'||!message.text.trim()||message.text.length>8000)throw new Error(t('conv.emptyText'));
    if(this.items.some(x=>x.id===message.id))return false;
    this.items.push(structuredClone({...message,created_at:this.now()}));
    if(this.items.length>this.limit)this.items.splice(0,this.items.length-this.limit);
    this.cleared=null;return true;
  }
  confirmRecognition(result,text){
    if(!result?.recognized||typeof result.request_id!=='string')throw new Error(t('conv.notRecognized'));
    return this.append({id:'recognition:'+result.request_id,direction:'received',text,original_text:result.text,
      sign_language:result.sign_language,output_kind:result.output_kind,review_status:result.review_status,
      provenance:result.provenance,text_confirmed_by_user:true});
  }
  confirmRealtime(payload){
    const value=requireValidatedRealtimeTransfer(payload);
    return this.append({id:value.id,direction:'received',text:value.text,original_text:value.original_text,
      sign_language:'csl',output_kind:'text',review_status:'unverified',text_confirmed_by_user:true,
      provenance:{kind:'realtime',caption_id:value.caption_id,revision:value.revision,source:value.source,
        word_evidence:value.word_evidence,review_hint:value.review_hint}});
  }
  addReply(text,id){return this.append({id:'reply:'+id,direction:'sent',text,original_text:text,sign_language:'csl',review_status:'unverified'});}
  clear(){this.cleared=this.items;this.items=[];}
  undoClear(){if(!this.cleared||this.items.length)return false;this.items=this.cleared;this.cleared=null;return true;}
  export(){return {schema_version:1,application:'SignLanguage Bridge',exported_at:this.now(),messages:this.messages};}
}

export function readableTranscript(data){
  const lines=[t('conv.transcript.title'),''];
  for(const message of data.messages){
    const source=message.provenance?.source?.kind;
    const who=message.direction==='sent'?t('conv.me'):(source==='diagnostic_replay'?t('conv.replay.diagnostic'):source==='training_replay'?t('conv.replay.training'):t('conv.replay.other'))+(message.sign_language==='libras'?t('conv.lang.libras'):t('conv.lang.csl'))+t('conv.closeParen');
    lines.push(who+'  '+new Date(message.created_at).toLocaleTimeString(localeTag(),{hour:'2-digit',minute:'2-digit'}));
    lines.push(...message.text.split(/\r?\n/).map(line=>'  '+line));
    if(message.provenance?.kind==='realtime')lines.push(t('conv.source')+message.provenance.source.label,t('conv.userReviewed'));
    if(message.direction==='received'&&message.original_text!==message.text)lines.push(t('conv.original')+message.original_text,t('conv.editedNote'));
    lines.push('');
  }
  return lines.join('\n');
}
