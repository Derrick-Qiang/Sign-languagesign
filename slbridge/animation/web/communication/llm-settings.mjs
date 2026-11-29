// LLM 设置页：读取服务端配置，提交时只在用户实际填写时发送 API Key。
import {t, localeTag, initLanguage, applyTranslations} from './i18n.mjs';
import './embed.mjs';

const $ = id => document.getElementById(id);

const request = async (url, options) => {
  const response = await fetch(url, {...options, headers: {...(options?.headers || {}), 'Accept-Language': localeTag()}});
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.detail || ('HTTP ' + response.status));
  return data;
};
const get = url => request(url);
const put = (url, body) => request(url, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});

const numberValue = (id, fallback) => {
  const value = Number($(id).value);
  return Number.isFinite(value) ? value : fallback;
};

function render(config) {
  $('llm-enabled').checked = config.enabled === true;
  $('llm-base-url').value = config.base_url;
  $('llm-model').value = config.model;
  $('llm-thinking').value = config.thinking || 'default';
  $('llm-api-key-env').value = config.api_key_env;
  $('llm-credentials-ref').value = config.credentials_ref;
  $('llm-timeout').value = config.timeout_seconds;
  $('llm-max-tokens').value = config.max_tokens;
  const configured = config.credentials_configured === true;
  const state = $('llm-key-state');
  state.dataset.configured = String(configured);
  state.textContent = configured ? t('l.key.configured') : t('l.key.missing');
  $('llm-api-key').placeholder = configured ? t('l.key.keep') : t('l.key.enter');
}

function status(text, kind) {
  const node = $('llm-state');
  node.textContent = text;
  node.dataset.ok = String(kind === 'ok');
  node.dataset.error = String(kind === 'error');
}

async function load() {
  try {
    const data = await get('/v1/config/llm');
    if (!data.configured) {
      $('llm-form').hidden = true;
      $('llm-unconfigured').hidden = false;
      status(t('l.state.unavailable'), 'error');
      return;
    }
    $('llm-form').hidden = false;
    $('llm-unconfigured').hidden = true;
    render(data.llm);
    status(data.restart_required ? t('l.state.restart') : t('l.state.ready'), 'ok');
  } catch (error) {
    $('llm-form').hidden = true;
    status(t('l.state.loadFailed') + ' ' + error.message, 'error');
  }
}

async function save(event) {
  event.preventDefault();
  const body = {
    enabled: $('llm-enabled').checked,
    base_url: $('llm-base-url').value.trim(),
    model: $('llm-model').value.trim(),
    thinking: $('llm-thinking').value,
    api_key_env: $('llm-api-key-env').value.trim(),
    credentials_ref: $('llm-credentials-ref').value.trim(),
    timeout_seconds: numberValue('llm-timeout', 8),
    max_tokens: numberValue('llm-max-tokens', 1024),
  };
  const key = $('llm-api-key').value.trim();
  if (key) body.api_key = key;
  try {
    const data = await put('/v1/config/llm', body);
    $('llm-api-key').value = '';
    render(data.llm);
    if (data.applied) status(t('l.state.applied'), 'ok');
    else if (data.apply_error === 'RuntimeBusy') status(t('l.state.busy'), 'error');
    else status(t('l.state.restart'), 'ok');
  } catch (error) {
    status(t('l.state.saveFailed') + ' ' + error.message, 'error');
  }
}

function bind() {
  $('llm-form').addEventListener('submit', save);
  $('llm-reload').addEventListener('click', load);
  applyTranslations();
}

initLanguage({docTitleKey: 'l.docTitle'});
bind();
load();