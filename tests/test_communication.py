import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from slbridge.communication import RecognitionGateway, RecognitionUnavailable
from slbridge.communication_routes import mount_communication_routes


def test_meeting_is_the_main_product_and_avatar_remains_an_auxiliary_page():
    app=FastAPI();mount_communication_routes(app,None)
    with TestClient(app) as client:
        main=client.get('/communicate/')
        assert main.status_code==200 and 'frame-a' in main.text and 'frame-b' in main.text
        assert 'shell.js' in main.text and 'language-option-pt' in main.text
        meeting=client.get('/communicate/meeting.html')
        assert meeting.status_code==200 and '会议字幕' in meeting.text
        assert 'meeting-app.js' in meeting.text and '共享屏幕' in meeting.text
        auxiliary=client.get('/communicate/assist.html')
        assert auxiliary.status_code==200 and '写下你想说的话' in auxiliary.text
        for name in ['meeting.css','meeting-app.js','selection.mjs','screen-capture.mjs','caption-session.mjs','request-id.mjs',
                     'realtime.html','realtime-app.mjs','realtime-capture.mjs','video-frame-observer.mjs','conversation-transfer.mjs','conversation.mjs','app.js','i18n.mjs',
                     'embed.mjs','shell.html','shell.js']:
            resource=client.get('/communicate/'+name)
            assert resource.status_code==200 and resource.headers['x-content-type-options']=='nosniff'
        assert client.get('/communicate/not-a-resource.mjs').status_code==404


def test_learning_demo_is_opt_in_and_serves_only_its_page_and_browser_assets(tmp_path, monkeypatch):
    monkeypatch.delenv('SLBRIDGE_LEARNING_DEMO_HTML', raising=False)
    app = FastAPI()
    mount_communication_routes(app, None)
    with TestClient(app) as client:
        assert client.get('/learning-demo/').status_code == 404

    prototype = tmp_path / 'prototype.html'
    prototype.write_text('<!doctype html><title>SignBridge Journey</title>', encoding='utf-8')
    (tmp_path / 'unrelated.html').write_text('private', encoding='utf-8')
    wasm_path = tmp_path / 'vendor/mediapipe/wasm/vision_wasm_internal.wasm'
    wasm_path.parent.mkdir(parents=True)
    wasm_path.write_bytes(b'\0asm')
    monkeypatch.setenv('SLBRIDGE_LEARNING_DEMO_HTML', str(prototype))
    app = FastAPI()
    mount_communication_routes(app, None)
    with TestClient(app) as client:
        page = client.get('/learning-demo/')
        assert page.status_code == 200
        assert page.headers['content-type'].startswith('text/html')
        assert 'SignBridge Journey' in page.text
        asset = client.get('/learning-demo/vendor/mediapipe/wasm/vision_wasm_internal.wasm')
        assert asset.status_code == 200
        assert asset.headers['content-type'] == 'application/wasm'
        assert asset.content == b'\0asm'
        assert client.get('/learning-demo/unrelated.html').status_code == 404
        assert client.get('/v1/communication/recognition').json()['ready'] is False


def backend(*, wrong_generation=False, wrong_language=False, task='gloss_sequence'):
    calls=[]
    def handle(request):
        calls.append(request)
        cap={'sign_language':'csl','task_type':task,'model_id':'csl-model','inputs':[{'representation_id':'tfnet_rgb_v1','preprocessing_version':'pre-v1','input_kinds':['file']}],'vocabulary':['你','好']}
        if request.url.path=='/v3/models':
            return httpx.Response(200,json={'capabilities':{'csl':cap},'status':{'csl':{'state':'ready','generation':3}}})
        if request.url.path=='/v3/models/negotiate':
            assert json.loads(request.content)['sign_language']=='csl'
            return httpx.Response(200,json={'input_contract':cap['inputs'][0],'model_generation':3,'capabilities':cap})
        assert request.url.path=='/v3/recognitions'
        content=request.read().decode('utf-8',errors='replace')
        assert 'expected_generation' in content and 'pre-v1' in content and 'tfnet_rgb_v1' in content
        request_id=next(part.split('\r\n\r\n')[1].split('\r\n')[0] for part in content.split('--') if 'name="request_id"' in part)
        prediction={'tokens':[{'gloss':'你'},{'gloss':'好'}]} if task=='gloss_sequence' else {'text':'你好','language':'zh-CN'}
        return httpx.Response(200,json={'request_id':request_id,'model_generation':4 if wrong_generation else 3,'model_id':'csl-model','model_version':'model-v1','preprocessing_version':'pre-v1','result':{'status':'recognized','task_type':task,'sign_language':'libras' if wrong_language else 'csl','prediction':prediction}})
    return httpx.MockTransport(handle),calls


def app_for(tmp_path,**kwargs):
    transport,calls=backend(**kwargs)
    gateway=RecognitionGateway('http://127.0.0.1:8765',transport=transport,temporary_root=tmp_path,max_upload_bytes=1024)
    app=FastAPI();mount_communication_routes(app,gateway)
    return TestClient(app),calls


def test_real_contract_is_negotiated_and_gloss_is_not_relabelled_as_translation(tmp_path):
    client,calls=app_for(tmp_path)
    with client:
        status=client.get('/v1/communication/recognition').json()
        assert status['ready'] and status['languages'][0]['task_type']=='gloss_sequence'
        response=client.post('/v1/communication/recognitions?sign_language=csl&request_id=r1&filename=clip.mp4',content=b'video-fixture')
    assert response.status_code==200,response.text
    data=response.json()
    assert data['text']=='你 好' and data['output_kind']=='gloss_sequence'
    assert data['review_status']=='unverified' and data['provenance']['model_generation']==3
    assert not list(tmp_path.iterdir()),'temporary uploads must be removed'
    assert [r.url.path for r in calls][-2:]==['/v3/models/negotiate','/v3/recognitions']


@pytest.mark.parametrize('kwargs',[{'wrong_generation':True},{'wrong_language':True}])
def test_changed_model_or_wrong_language_never_reaches_product_text(tmp_path,kwargs):
    client,_=app_for(tmp_path,**kwargs)
    with client:response=client.post('/v1/communication/recognitions?sign_language=csl&request_id=r2&filename=c.mp4',content=b'clip')
    assert response.status_code==409
    assert '你 好' not in response.text
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('body,filename,status',[(b'', 'c.mp4',422),(b'x'*1025,'c.mp4',413),(b'clip','weights.npy',422)])
def test_empty_oversized_and_nonvideo_inputs_do_not_call_inference(tmp_path,body,filename,status):
    client,calls=app_for(tmp_path)
    with client:response=client.post('/v1/communication/recognitions',params={'sign_language':'csl','request_id':'r3','filename':filename},content=body)
    assert response.status_code==status
    assert not any(c.url.path=='/v3/recognitions' for c in calls)
    assert not list(tmp_path.iterdir())


def test_missing_recognition_service_keeps_product_page_available():
    app=FastAPI();mount_communication_routes(app,None)
    with TestClient(app) as client:
        assert client.get('/communicate/').status_code==200
        assert client.get('/v1/communication/recognition').json()['ready'] is False
        assert client.post('/v1/communication/recognitions?sign_language=csl&filename=a.mp4&request_id=r4',content=b'c').status_code==503


@pytest.mark.parametrize('url',['https://example.com','http://127.0.0.1:8765/private','http://name:password@localhost:8765','http://localhost:8765?target=x'])
def test_backend_is_server_owned_loopback_origin(url):
    with pytest.raises(ValueError):RecognitionGateway(url)


def test_sentence_adapter_preserves_text_without_rewriting_gloss(tmp_path):
    client,_=app_for(tmp_path,task='text')
    with client:
        response=client.post('/v1/communication/recognitions?sign_language=csl&request_id=text1&filename=c.mp4',content=b'clip')
    assert response.status_code==200
    assert response.json()['text']=='你好'
    assert response.json()['output_kind']=='text'


def test_webm_transcode_preserves_variable_frame_timing(tmp_path, monkeypatch):
    gateway = RecognitionGateway('http://127.0.0.1:8765', ffmpeg=tmp_path / 'ffmpeg')
    calls = []

    async def command(args):
        calls.append(args)
        return b'{"format":{"duration":"6.2"}}' if len(calls) == 2 else b''

    monkeypatch.setattr(gateway, 'command', command)
    converted = asyncio.run(gateway.convert_recording(tmp_path / 'camera.webm'))
    assert converted == tmp_path / 'camera.mp4'
    assert '-vsync' in calls[0] and calls[0][calls[0].index('-vsync') + 1] == 'vfr'


@pytest.mark.parametrize('status,code',[(429,'request_capacity'),(409,'runtime_busy')])
def test_runtime_capacity_is_retryable_not_a_model_identity_error(tmp_path,status,code):
    transport,_=backend()
    def handle(request):
        if request.url.path=='/v3/recognitions':
            return httpx.Response(status,json={'error':{'code':code}})
        return transport.handle_request(request)
    gateway=RecognitionGateway('http://127.0.0.1:8765',transport=httpx.MockTransport(handle),temporary_root=tmp_path)
    app=FastAPI();mount_communication_routes(app,gateway)
    with TestClient(app) as client:
        response=client.post('/v1/communication/recognitions?sign_language=csl&request_id=busy1&filename=c.mp4',content=b'clip')
    assert response.status_code==429
    assert not list(tmp_path.iterdir())


def test_disconnected_upload_cancels_inference_before_removing_temporary_file(tmp_path):
    async def scenario():
        started=asyncio.Event();observed={};messages=[]
        class Gateway:
            extensions={'.mp4'}
            max_upload_bytes=1024
            temporary_root=tmp_path
            lock=asyncio.Lock()
            async def recognize(self,source,*args):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    observed['cleanup_before_file_removal']=source.is_file()
                    observed['cancelled']=True
        gateway=Gateway();app=FastAPI();mount_communication_routes(app,gateway)
        sent=False
        async def receive():
            nonlocal sent
            if not sent:
                sent=True
                return {'type':'http.request','body':b'clip','more_body':False}
            await started.wait()
            return {'type':'http.disconnect'}
        async def send(message):messages.append(message)
        scope={'type':'http','asgi':{'version':'3.0'},'http_version':'1.1','method':'POST',
               'scheme':'http','path':'/v1/communication/recognitions','root_path':'',
               'query_string':b'sign_language=csl&request_id=cancel1&filename=c.mp4',
               'headers':[],'client':('127.0.0.1',1234),'server':('127.0.0.1',8879)}
        await asyncio.wait_for(app(scope,receive,send),2)
        assert messages[0]['status']==499
        assert observed=={'cleanup_before_file_removal':True,'cancelled':True}
        assert not gateway.lock.locked()
        assert not list(tmp_path.iterdir())
    asyncio.run(scenario())


def test_inferencing_model_stays_available_after_reloading_product(tmp_path):
    transport,_=backend()
    def handle(request):
        response=transport.handle_request(request)
        if request.url.path=='/v3/models':
            data=response.json();data['status']['csl']['state']='inferencing'
            return httpx.Response(200,json=data)
        return response
    gateway=RecognitionGateway('http://127.0.0.1:8765',transport=httpx.MockTransport(handle),temporary_root=tmp_path)
    app=FastAPI();mount_communication_routes(app,gateway)
    with TestClient(app) as client:
        data=client.get('/v1/communication/recognition').json()
    assert data['ready'] and data['languages'][0]['ready']
    assert data['languages'][0]['busy']

def test_capability_labels_expose_keys_instead_of_fixed_chinese(tmp_path):
    client,_=app_for(tmp_path)
    with client:
        language=client.get('/v1/communication/recognition').json()['languages'][0]
    assert language['label_key']=='c.language.csl'
    assert language['scope_key']=='lang.scope.gloss'


def test_product_errors_follow_the_requested_ui_language():
    app=FastAPI();mount_communication_routes(app,None)
    expected={'zh-CN':'识别服务尚未配置',
              'en-GB':'Recognition service is not configured',
              'pt-BR':'Serviço de reconhecimento não configurado'}
    with TestClient(app) as client:
        for tag,text in expected.items():
            response=client.put('/v1/config/llm',json={},headers={'Accept-Language':tag})
            assert response.status_code==503,response.text
            assert response.json()['detail']==text
