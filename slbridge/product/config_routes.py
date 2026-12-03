"""Read and save server-owned LLM settings without returning the secret."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import threading

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from slbridge.realtime.llm_assistance import LLMConfig, _credentials, write_credentials
from slbridge.recognition.runtime import RuntimeBusy

_FIELDS = {'enabled','base_url','model','thinking','api_key_env','credentials_file','credentials_ref',
           'timeout_seconds','max_tokens','max_jobs','job_ttl_seconds'}
_UPDATE_FIELDS = (_FIELDS - {'credentials_file'}) | {'api_key'}


def _public(config):
    return {
        'enabled': config.enabled,
        'base_url': config.base_url,
        'model': config.model,
        'thinking': config.thinking,
        'api_key_env': config.api_key_env,
        'credentials_ref': config.credentials_ref,
        'credentials_configured': bool(_credentials(config)),
        'timeout_seconds': config.timeout_seconds,
        'max_tokens': config.max_tokens,
        'max_jobs': config.max_jobs,
        'job_ttl_seconds': config.job_ttl_seconds,
    }


def _load(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('Realtime configuration must be a mapping')
    llm = data.get('llm') or {'enabled': False}
    if not isinstance(llm, dict):
        raise ValueError('Invalid live LLM configuration')
    return data, LLMConfig(**{key:value for key,value in llm.items() if key in _FIELDS})


def _store(path, data):
    text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    temporary = path.with_name(path.name+'.tmp')
    temporary.write_text(text, encoding='utf-8')
    os.replace(temporary, path)


def mount_config_routes(app, *, path=None, initial=None):
    path = Path(path).resolve() if path is not None else None
    lock = threading.Lock()

    @app.get('/v1/config/llm')
    def read_llm_config():
        if path is None or not path.is_file():
            return {'configured': False, 'reason': 'not_configured', 'restart_required': False}
        try:
            _, config = _load(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except (OSError, ValueError, TypeError) as error:
            raise HTTPException(409, 'Stored LLM configuration is invalid') from error
        service = getattr(app.state, 'realtime', None)
        running = getattr(getattr(service, 'config', None), 'source_sha256', None)
        reference = running if running is not None else (initial.source_sha256 if initial is not None else None)
        return {'configured': True,
                'restart_required': reference is None or digest != reference,
                'llm': _public(config)}

    @app.put('/v1/config/llm')
    async def save_llm_config(request: Request):
        if path is None or not path.is_file():
            raise HTTPException(409, 'Realtime configuration is not enabled')
        try:
            body = await request.json()
        except ValueError as error:
            raise HTTPException(422, 'Invalid LLM configuration payload') from error
        if not isinstance(body, dict) or set(body) - _UPDATE_FIELDS:
            raise HTTPException(422, 'Unknown LLM configuration field')
        api_key = body.pop('api_key', None)
        if api_key is not None and (not isinstance(api_key,str) or not api_key.strip()
                                    or len(api_key) > 512 or any(ch.isspace() for ch in api_key)):
            raise HTTPException(422, 'Invalid API key')
        with lock:
            try:
                data, current = _load(path)
            except (OSError, ValueError, TypeError) as error:
                raise HTTPException(409, 'Stored LLM configuration is invalid') from error
            values = {key:value for key,value in vars(current).items()}
            values.update(body)
            try:
                config = LLMConfig(**values)
            except (TypeError, ValueError) as error:
                raise HTTPException(422, str(error)) from error
            if api_key is not None:
                try:
                    write_credentials(config, api_key)
                except ValueError as error:
                    raise HTTPException(422, str(error)) from error
                except OSError as error:
                    raise HTTPException(500, 'Credential file could not be written') from error
            data['llm'] = {key:value for key,value in values.items() if key in _FIELDS}
            _store(path, data)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        applied = False
        apply_error = None
        service = getattr(request.app.state, 'realtime', None)
        if service is not None and hasattr(service, 'reload_llm'):
            try:
                await run_in_threadpool(service.reload_llm, data['llm'], source_sha256=digest)
                applied = True
            except (RuntimeBusy, ValueError, TypeError) as error:
                apply_error = type(error).__name__
        return {'saved': True, 'applied': applied, 'restart_required': not applied,
                'apply_error': apply_error, 'llm': _public(config)}