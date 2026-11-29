import asyncio
import json
import threading
import time

import pytest

from slbridge import llm_assistance as a


def reply(text):return {'status':'suggestion','text':text,'used_token_indices':[0]}


def wait(queue,job):
    deadline=time.monotonic()+3
    while queue.get(job)['status'] in {'pending','running'}:
        assert time.monotonic()<deadline;time.sleep(.005)
    return queue.get(job)


def submit(queue,utterance=0,revision=1):
    return queue.submit(session_id='session',source_epoch=1,utterance_id=utterance,
                        revision=revision,glosses=['老师','重复','重点'],text='老师重复说重点。')


def word(gloss, *alternatives):
    return {'gloss': gloss, 'time_range': [0.3, 0.5], 'score': .5,
            'candidates': [{'gloss': name, 'probability': .25} for name in alternatives]}


def gloss_job(queue, words, utterance=0):
    return queue.submit(session_id='session', source_epoch=1, utterance_id=utterance,
                        revision=1, word_evidence=words)


def test_gloss_draft_sends_only_the_words_and_displays_a_natural_rewrite(monkeypatch):
    import httpx

    words = ['这', '公司', '著名', '好', '工作', '环境', '好']
    text = '这家著名公司的工作环境很好。'
    prompts = []

    def respond(request):
        body = json.loads(request.content)
        system, user = body['messages']
        prompts.append(system['content'])
        assert json.loads(user['content']) == {'words': words}
        result = {'status': 'draft', 'text': text}
        return httpx.Response(200, json={'model': 'deepseek-flash', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': json.dumps(result)}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(a, '_credentials', lambda config: 'private')
    queue = a.AdviceQueue(a.LLMConfig(enabled=True))
    try:
        out = wait(queue, gloss_job(queue, [word(gloss, '备选词') for gloss in words]))
        assert out['kind'] == 'gloss_draft'
        assert out['status'] == 'draft' and out['text'] == text
        assert 'word_evidence' not in out
        assert prompts == [a.DRAFT_PROMPT]
    finally:
        assert queue.close()


@pytest.mark.parametrize('words,text', [
    (['热', '好了', '西瓜', '便宜', '可以', '做', '果汁'], '天气热，西瓜便宜，可以做果汁。'),
    (['交给', '再', '打电话'], '交给之后再打电话。'),
])
def test_ambiguous_glosses_go_directly_to_sentence_composition(monkeypatch, words, text):
    prompts = []

    async def request(self, prompt, payload):
        prompts.append(prompt)
        assert payload == {'words': words}
        return {'status': 'draft', 'text': text}

    monkeypatch.setattr(a, '_credentials', lambda config: 'private')
    monkeypatch.setattr(a.AdviceQueue, '_request', request)
    queue = a.AdviceQueue(a.LLMConfig(enabled=True))
    try:
        out = wait(queue, gloss_job(queue, [word(gloss) for gloss in words]))
        assert prompts == [a.DRAFT_PROMPT]
        assert out['status'] == 'draft' and out['text'] == text
    finally:
        assert queue.close()


def test_gloss_sentence_composition_obeys_the_job_deadline(monkeypatch):
    prompts = []

    async def request(self, prompt, payload):
        prompts.append(prompt)
        await asyncio.sleep(1.1)
        return {'status': 'draft', 'text': '谢谢。'}

    monkeypatch.setattr(a, '_credentials', lambda config: 'private')
    monkeypatch.setattr(a.AdviceQueue, '_request', request)
    queue = a.AdviceQueue(a.LLMConfig(enabled=True, timeout_seconds=1))
    try:
        out = wait(queue, gloss_job(queue, [word('谢谢')]))
        assert prompts == [a.DRAFT_PROMPT]
        assert out['status'] == 'timeout' and out['text'] == ''
    finally:
        assert queue.close()


@pytest.mark.parametrize('words,text', [
    ([word('护照'), word('给'), word('警察'), word('要')], '把护照交给警察，要……'),
    ([word('房子'), dict(word('多少', '1'), soft_blank=True), word('人')],
     '房子里有多少人？'),
])
def test_valid_sentence_is_not_replaced_by_an_automatic_review_hint(words, text):
    async def backend(_):
        return {'status': 'draft', 'text': text}

    queue = a.AdviceQueue(a.LLMConfig(enabled=True), backend=backend)
    try:
        out = wait(queue, gloss_job(queue, words))
        assert out['status'] == 'draft' and out['text'] == text
    finally:
        assert queue.close()


@pytest.mark.parametrize('payload', [
    {'status': 'draft', 'text': ' '},
    {'status': 'draft', 'text': '词' * 1025},
    {'status': 'draft', 'parts': []},
    {'status': 'needs_review', 'review_hint': 1},
    {'status': 'needs_review', 'review_hint': ' '},
])
def test_gloss_draft_rejects_malformed_text_or_hint(payload):
    async def backend(_):
        return payload

    queue = a.AdviceQueue(a.LLMConfig(enabled=True), backend=backend)
    try:
        out = wait(queue, gloss_job(queue, [word('房子'), word('学校')]))
        assert out['status'] == 'error' and not out['text']
    finally:
        assert queue.close()


def test_gloss_draft_does_not_mistake_a_review_hint_for_a_sentence():
    async def backend(_):
        return {'status': 'needs_review', 'review_hint': '请核对句尾的动作。', 'text': '推测句子'}

    queue = a.AdviceQueue(a.LLMConfig(enabled=True), backend=backend)
    try:
        out = wait(queue, gloss_job(queue, [word('电话'), word('给')]))
        assert out['status'] == 'error' and out['text'] == ''
        assert 'review_hint' not in out
    finally:
        assert queue.close()


def test_gloss_draft_returns_insufficient_when_the_provider_abstains():
    async def backend(_):
        return {'status': 'insufficient', 'parts': []}

    queue = a.AdviceQueue(a.LLMConfig(enabled=True), backend=backend)
    try:
        assert wait(queue, gloss_job(queue, [word('房子')]))['status'] == 'insufficient'
    finally:
        assert queue.close()


def test_gloss_draft_announcement_keeps_the_live_event_type_and_payload_kind():
    from slbridge.realtime_worker import LiveSession

    queue = a.AdviceQueue(a.LLMConfig(enabled=False))
    session = LiveSession(source_epoch=4, engine_factory=None)
    try:
        a.SessionAdvice(queue, session).submit(utterance_id=2, revision=1,
                                               word_evidence=[word('房子')])
        event = session.poll()[0]
        assert event['type'] == 'assistance' and event['kind'] == 'gloss_draft'
        assert queue.get(event['job_id'])['utterance_id'] == 2
    finally:
        assert queue.close()


def test_changes_to_negation_person_quantity_or_time_are_advisory_risks():
    out=a.validate_advice(reply('他不是去见同学。'),['不是','他','去','见面','同学'],'不是，他是去见他同学。')
    assert out['status']=='risk' and out['text']!='他不是去见同学。'
    assert a.validate_advice(reply('我明天去学校。'),['我','昨天','学校'],'我昨天去学校。')['status']=='risk'


def test_suggestion_cannot_introduce_an_unobserved_content_word_or_invalid_evidence():
    assert a.validate_advice(reply('老师重复说医院。'),['老师','重复','重点'],'老师重复说重点。')['status']=='risk'
    with pytest.raises(ValueError):
        a.validate_advice(dict(reply('老师说重点。'),used_token_indices=[99]),['老师'],'老师重复说重点。')


def test_disabled_backend_does_not_access_credentials_or_network():
    q=a.AdviceQueue(a.LLMConfig(enabled=False),backend=lambda *x:pytest.fail('Disabled backend called'))
    assert q.get(submit(q))['status']=='unavailable';q.close()


def test_slow_advice_does_not_block_submit_or_overwrite_another_sentence():
    gate=threading.Event();started=threading.Event()
    async def backend(glosses,text):
        started.set()
        while not gate.is_set():await asyncio.sleep(.005)
        return reply(text)
    q=a.AdviceQueue(a.LLMConfig(enabled=True),backend=backend)
    first=submit(q);assert started.wait(1)
    second=submit(q,1);third=submit(q,2)
    assert q.get(second)['status']=='pending' and q.get(third)['status']=='busy'
    gate.set();assert wait(q,first)['status']=='suggestion';assert wait(q,second)['status']=='suggestion'
    assert q.close()


def test_new_revision_invalidates_a_late_old_result():
    gate=threading.Event();started=threading.Event()
    async def backend(glosses,text):
        started.set()
        while not gate.is_set():await asyncio.sleep(.005)
        return reply(text)
    q=a.AdviceQueue(a.LLMConfig(enabled=True),backend=backend)
    old=submit(q);assert started.wait(1);new=submit(q,revision=2);gate.set()
    assert wait(q,old)['status']=='superseded' and wait(q,new)['status']=='suggestion';q.close()


def test_backend_exceptions_never_return_credentials_in_public_jobs():
    async def backend(*args):raise RuntimeError('Bearer very-private-key')
    q=a.AdviceQueue(a.LLMConfig(enabled=True),backend=backend)
    result=wait(q,submit(q));assert result['status']=='error'
    assert 'very-private-key' not in json.dumps(result);q.close()


def test_credential_like_urls_private_addresses_and_unsupported_schemes_are_rejected():
    for url in ['ftp://remote.invalid/v1','http://secret@127.0.0.1:8788/v1','http://127.0.0.1:8788/v1?token=x',
                'http://10.0.0.1:8788/v1','https://api.deepseek.com/other']:
        with pytest.raises(ValueError):a.LLMConfig(base_url=url)


def test_public_https_origin_is_allowed_for_frontend_configured_backends():
    for url in ['https://api.deepseek.com','https://api.deepseek.com/','https://api.deepseek.com/v1']:
        assert a.LLMConfig(base_url=url).base_url == url


def test_whole_job_deadline_cancels_slow_work_and_allows_next_sentence():
    started=threading.Event();calls=0
    async def backend(glosses,text):
        nonlocal calls
        calls+=1;started.set()
        if calls==1:await asyncio.sleep(10)
        return reply(text)
    q=a.AdviceQueue(a.LLMConfig(enabled=True,timeout_seconds=1),backend=backend)
    first=submit(q);assert started.wait(1);second=submit(q,1)
    result=wait(q,first)
    assert result['status']=='timeout' and result['latency_ms']<1800
    assert wait(q,second)['status']=='suggestion';assert q.close()


def test_waiting_for_a_draft_can_time_out_without_cancelling_it_for_other_clients():
    gate = threading.Event()
    started = threading.Event()

    async def backend(_):
        started.set()
        while not gate.is_set():
            await asyncio.sleep(.005)
        return {'status': 'draft', 'text': '房子。'}

    async def check(queue, job):
        pending = await queue.wait_result(job, .01)
        assert pending['status'] == 'running'
        gate.set()
        result = await queue.wait_result(job, 1)
        assert result['status'] == 'draft' and result['text'] == '房子。'
        assert result['queue_wait_ms'] >= 0 and result['latency_ms'] >= 0

    queue = a.AdviceQueue(a.LLMConfig(enabled=True), backend=backend)
    try:
        job = gloss_job(queue, [word('房子')])
        assert started.wait(1)
        asyncio.run(check(queue, job))
    finally:
        assert queue.close()


def test_fetch_does_not_evict_the_oldest_result_at_the_storage_limit():
    queue = a.AdviceQueue(a.LLMConfig(max_jobs=4))
    try:
        jobs = [submit(queue, utterance) for utterance in range(4)]
        assert all(queue.get(job)['status'] == 'unavailable' for job in jobs)
        submit(queue, 4)
        assert queue.get(jobs[0]) is None
        assert queue.get(jobs[1])['status'] == 'unavailable'
    finally:
        assert queue.close()


def test_shutdown_cancels_active_advice_within_bound():
    started=threading.Event()
    async def backend(*args):started.set();await asyncio.sleep(30)
    q=a.AdviceQueue(a.LLMConfig(enabled=True),backend=backend)
    job=submit(q);assert started.wait(1);start=time.monotonic()
    assert q.close() and time.monotonic()-start<1
    assert q.get(job)['status']=='cancelled'


def test_blocking_backend_is_rejected_instead_of_leaking_replacement_threads():
    with pytest.raises(TypeError,match='async'):
        a.AdviceQueue(a.LLMConfig(enabled=True),backend=lambda *args:time.sleep(10))


@pytest.mark.parametrize('drip,expected',[(True,'timeout'),(False,'error')])
def test_http_body_has_total_time_and_size_bounds(monkeypatch,drip,expected):
    import httpx
    class Response:
        def raise_for_status(self):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def aiter_bytes(self,chunk_size):
            for _ in range(20):
                if drip:await asyncio.sleep(.2)
                yield b'x'*4096
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        def stream(self,*args,**kwargs):return Response()
    monkeypatch.setattr(a,'_credentials',lambda config:'private')
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    q=a.AdviceQueue(a.LLMConfig(enabled=True,timeout_seconds=1))
    result=wait(q,submit(q));assert result['status']==expected
    assert result['latency_ms']<1800;assert q.close()

def test_thinking_mode_is_omitted_by_default_and_sent_only_when_configured(monkeypatch):
    import httpx
    seen=[]
    class Response:
        def raise_for_status(self):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def aiter_bytes(self,chunk_size):
            yield json.dumps({'model':'deepseek-flash','choices':[{'finish_reason':'stop',
                'message':{'content':json.dumps(reply('老师重复说重点。'))}}]}).encode()
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        def stream(self,method,url,**kwargs):
            seen.append(kwargs['json']);return Response()
    monkeypatch.setattr(a,'_credentials',lambda config:'private')
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    for thinking, expected in [('default',None),('disabled','disabled'),('enabled','enabled')]:
        q=a.AdviceQueue(a.LLMConfig(enabled=True,thinking=thinking))
        try:
            result=wait(q,submit(q));assert result['status']=='suggestion'
            body=seen[-1]
            assert ('thinking' in body) is (expected is not None)
            if expected is not None:assert body['thinking']=={'type':expected}
        finally:
            q.close()


@pytest.mark.parametrize('finish_reason,reason', [('length', 'completion_token_limit'), ('stop', 'completion_empty')])
def test_provider_with_empty_content_exposes_the_completion_failure(monkeypatch, finish_reason, reason):
    import httpx

    def respond(request):
        return httpx.Response(200, json={'model': 'deepseek-flash', 'choices': [
            {'finish_reason': finish_reason, 'message': {'content': ''}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(a, '_credentials', lambda config: 'private')
    queue = a.AdviceQueue(a.LLMConfig(enabled=True))
    try:
        result = wait(queue, gloss_job(queue, [word('房子')]))
        assert result['status'] == 'error' and result['reason'] == reason and result['text'] == ''
    finally:
        assert queue.close()
