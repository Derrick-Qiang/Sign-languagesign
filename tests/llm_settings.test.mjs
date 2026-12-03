import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {t as uiText, localeTag, initLanguage, applyTranslations} from '../slbridge/web/communication/i18n.mjs';

const STORED_SECRET = 'sk-very-private-secret';

const config = {enabled: false, base_url: 'https://api.deepseek.com', model: 'deepseek-flash',
  thinking: 'disabled',
  api_key_env: 'DEEPSEEK_API_KEY', credentials_ref: 'DEEPSEEK_API_KEY', credentials_configured: true,
  timeout_seconds: 8, max_tokens: 1024, max_jobs: 64, job_ttl_seconds: 120};

async function page(initial = config, putExtra = {}) {
  const source = await readFile(new URL('../slbridge/web/communication/llm-settings.mjs', import.meta.url), 'utf8');
  const handlers = new Map();
  const nodes = new Map();
  const node = () => ({value: '', checked: false, hidden: false, dataset: {}, textContent: '',
    placeholder: '', addEventListener(type, fn) {
      handlers.set(this, {...(handlers.get(this) || {}), [type]: fn});
    }, setAttribute() {}});
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, node());
    return nodes.get(id);
  };
  const puts = [];
  const fetch = async (url, options) => {
    if (options?.method === 'PUT') {
      const body = JSON.parse(options.body);
      puts.push(body);
      return {ok: true, json: async () => ({saved: true, restart_required: true,
        llm: {...initial, ...body, credentials_configured: true}, ...putExtra})};
    }
    return {ok: true, json: async () => ({configured: true, restart_required: false, llm: initial})};
  };
  const document = {getElementById: get, querySelectorAll: () => [],
    documentElement: {dataset: {}, setAttribute() {}}};
  vm.runInNewContext(source.replace(/^import .*;\r?\n/gm, ''), {
    document, fetch, window: {parent: null}, setTimeout, console, URL,
    t: uiText, localeTag, initLanguage, applyTranslations});
  await new Promise(resolve => setTimeout(resolve, 0));
  return {get, puts, submit: () => handlers.get(get('llm-form')).submit({preventDefault() {}})};
}

test('llm_settings_form_fills_deepseek_presets_and_omits_a_blank_api_key', async () => {
  const {get, puts, submit} = await page();
  assert.equal(get('llm-base-url').value, 'https://api.deepseek.com');
  assert.equal(get('llm-model').value, 'deepseek-flash');
  assert.equal(get('llm-thinking').value, 'disabled');
  assert.equal(get('llm-api-key').value, '');
  await submit();
  assert.equal(puts.length, 1);
  assert.equal('api_key' in puts[0], false);
  assert.equal(puts[0].base_url, 'https://api.deepseek.com');
  assert.equal(puts[0].model, 'deepseek-flash');
  assert.equal(puts[0].thinking, 'disabled');
  assert.equal(puts[0].enabled, false);
  assert.equal(puts[0].timeout_seconds, 8);
  assert.equal(puts[0].max_tokens, 1024);
});

test('llm_settings_form_sends_a_key_only_when_entered_and_clears_it_after_save', async () => {
  const {get, puts, submit} = await page();
  get('llm-api-key').value = '  sk-new-key  ';
  get('llm-enabled').checked = true;
  get('llm-thinking').value = 'enabled';
  await submit();
  assert.equal(puts.length, 1);
  assert.equal(puts[0].api_key, 'sk-new-key');
  assert.equal(puts[0].enabled, true);
  assert.equal(puts[0].thinking, 'enabled');
  assert.equal(get('llm-api-key').value, '');
});

test('llm_settings_page_shows_a_configured_badge_instead_of_the_stored_secret', async () => {
  const {get} = await page();
  assert.equal(get('llm-api-key').value, '');
  assert.equal(get('llm-key-state').textContent, uiText('l.key.configured'));
  assert.equal(get('llm-key-state').textContent.includes(STORED_SECRET), false);
  assert.equal(get('llm-api-key').placeholder, uiText('l.key.keep'));
});
test('llm_settings_reports_live_apply_without_restart', async () => {
  const {get, submit} = await page(config, {applied: true, restart_required: false});
  await submit();
  assert.equal(get('llm-state').textContent, uiText('l.state.applied'));
});

test('llm_settings_reports_busy_session_when_apply_is_rejected', async () => {
  const {get, submit} = await page(config, {applied: false, restart_required: true, apply_error: 'RuntimeBusy'});
  await submit();
  assert.equal(get('llm-state').textContent, uiText('l.state.busy'));
});