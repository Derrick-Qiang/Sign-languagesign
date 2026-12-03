// 人工核对页：并排展示训练视频、标注与识别结果，并播放数字人动作。
// 数据只读自本机评测产物（/v1/review/*），标记保存在本机 marks.json。
import {t, initLanguage, applyTranslations} from './i18n.mjs';
import './embed.mjs';

const $ = id => document.getElementById(id);
const KEYS = ['candidates', 'train', 'avatar100', 'compare30'];
const QUALITY_RANK = {good: 0, fair: 1, poor: 2};
const REVIEWER_KEY = 'bridge-review-reviewer';
let catalog = null, currentKey = null, groups = [], selectedGroup = null, selectedItem = null;
let stage = null, stageToken = 0, pendingStatus = null, slowOn = false, handsOn = false, pairPlaying = false;

const get = async url => {const res = await fetch(url); if (!res.ok) throw new Error('HTTP ' + res.status); return res.json();};
const put = async (url, body) => {const res = await fetch(url, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  if (!res.ok) throw new Error('HTTP ' + res.status); return res.json();};
const store = (key, value) => {try {if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);} catch {/* storage unavailable */}};
const restore = key => {try {return localStorage.getItem(key);} catch {return null;}};

const exactStats = group => {
  let total = 0, exact = 0;
  for (const item of group.items) {
    const flags = item.channels.map(channel => channel.exact).filter(value => typeof value === 'boolean');
    if (!flags.length) continue;
    total += 1;
    if (flags.every(value => value === true)) exact += 1;
  }
  return {total, exact};
};

const groupMark = group => {
  const marks = group.items.map(item => item.mark).filter(Boolean);
  if (!marks.length) return null;
  if (marks.length === group.items.length && marks.every(mark => mark.status === 'pass')) return 'pass';
  if (marks.some(mark => mark.status === 'issue')) return 'issue';
  return 'partial';
};

const groupMismatch = group => group.items.some(item => item.channels.some(channel => channel.exact === false));

function bind() {
  $('filter').addEventListener('change', renderList);
  $('sort').addEventListener('change', renderList);
  $('search').addEventListener('input', renderList);
  $('export').addEventListener('click', () => {window.location.assign('/v1/review/marks/export.csv');});
  const reviewer = $('reviewer');
  reviewer.value = restore(REVIEWER_KEY) || '';
  reviewer.addEventListener('input', () => store(REVIEWER_KEY, reviewer.value.trim() || null));
  $('mark-pass').addEventListener('click', () => {pendingStatus = 'pass';syncMarkButtons();});
  $('mark-issue').addEventListener('click', () => {pendingStatus = 'issue';syncMarkButtons();});
  $('mark-clear').addEventListener('click', () => saveMark('clear'));
  $('mark-save').addEventListener('click', () => {
    if (!pendingStatus) {$('mark-state').textContent = t('rv.mark.needStatus');return Promise.resolve();}
    return saveMark(pendingStatus);
  });
  $('stage-play').addEventListener('click', () => {
    if (!stage?.tracks) return;
    if (stage.clock.playing) {stage.pause();$('stage-play').textContent = t('rv.stage.play');}
    else {stage.play();$('stage-play').textContent = t('rv.stage.pause');}
  });
  $('stage-speed').addEventListener('change', () => {
    if (!stage) return;
    stage.setSpeed(Number($('stage-speed').value) || 1);
  });
  $('stage-view').addEventListener('click', () => {
    if (!stage) return;
    handsOn = !handsOn;stage.setView(handsOn ? 'hands' : 'front');
    $('stage-view').setAttribute('aria-pressed', String(handsOn));
  });
}

function syncMarkButtons() {
  $('mark-pass').setAttribute('aria-pressed', String(pendingStatus === 'pass'));
  $('mark-issue').setAttribute('aria-pressed', String(pendingStatus === 'issue'));
}

function renderTabs() {
  const tabs = $('tabs');
  tabs.textContent = '';
  for (const key of KEYS) {
    const entry = catalog?.datasets?.find(dataset => dataset.key === key);
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.key = key;
    button.setAttribute('aria-pressed', String(key === currentKey));
    button.textContent = t('rv.tab.' + key);
    if (entry) {
      const count = document.createElement('span');
      count.className = 'count';
      count.textContent = entry.available
        ? `${entry.counts.groups} · ${entry.counts.items}`
        : t('rv.unavailable');
      button.append(count);
    } else {
      const count = document.createElement('span');
      count.className = 'count';
      count.textContent = t('rv.unavailable');
      button.append(count);
    }
    button.addEventListener('click', () => selectDataset(key));
    tabs.append(button);
  }
}

function renderDynamic() {
  applyTranslations();
  renderTabs();
  const note = $('dataset-note');
  if (currentKey) note.textContent = t('rv.note.' + currentKey);
  renderList();
  if (selectedGroup) renderDetail();else renderDetailPlaceholder();
}

async function loadCatalog() {
  $('count-note').textContent = t('c.reading');
  try {
    catalog = await get('/v1/review/datasets');
    const first = catalog.datasets?.find(dataset => dataset.available)?.key;
    await selectDataset(first || 'candidates');
  } catch {
    $('count-note').textContent = t('rv.error.load');
    renderTabs();
  }
}

async function selectDataset(key) {
  currentKey = key;selectedGroup = null;selectedItem = null;
  renderTabs();
  $('dataset-note').textContent = t('rv.note.' + key);
  for (const tab of $('tabs').children) tab.setAttribute('aria-pressed', String(tab.dataset.key === key));
  $('count-note').textContent = t('c.reading');
  try {
    const data = await get(`/v1/review/datasets/${key}/items`);
    groups = data.groups || [];
    $('count-note').textContent = '';
    renderList();
    renderDetailPlaceholder();
  } catch {
    groups = [];
    $('count-note').textContent = t('rv.error.load');
    renderList();
    renderDetailPlaceholder();
  }
}

function renderList() {
  const list = $('items');
  list.textContent = '';
  const filter = $('filter').value;
  const query = $('search').value.trim().toLowerCase();
  const visible = groups.filter(group => {
    if (filter === 'mismatch' && !groupMismatch(group)) return false;
    const mark = groupMark(group);
    if (filter === 'reviewed' && !(mark === 'pass' || mark === 'issue')) return false;
    if (filter === 'unreviewed' && mark) return false;
    if (query && ![group.title, group.id, ...(group.sample_id ? [group.sample_id] : []),
      ...group.items.map(item => item.id)].join('\n').toLowerCase().includes(query)) return false;
    return true;
  });
  const sortMode = $('sort')?.value || 'quality';
  if (sortMode === 'quality')
    visible.sort((a, b) => (QUALITY_RANK[a.motion_quality?.grade] ?? 3) - (QUALITY_RANK[b.motion_quality?.grade] ?? 3));
  for (const group of visible) {
    const li = document.createElement('li');
    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'item-row';
    row.dataset.group = group.id;
    row.setAttribute('aria-current', String(selectedGroup?.id === group.id));
    const title = document.createElement('span');
    title.className = 'item-title';
    title.textContent = group.title || group.id;
    const sub = document.createElement('span');
    sub.className = 'item-sub';
    sub.textContent = group.sample_id ? `${group.id} · ${group.sample_id}` : String(group.id);
    const badges = document.createElement('span');
    badges.className = 'badges';
    const stats = exactStats(group);
    if (stats.total) {
      const badge = document.createElement('span');
      badge.className = 'badge ' + (stats.exact === stats.total ? 'ok' : 'bad');
      badge.textContent = `${stats.exact}/${stats.total} `;
      badge.append(t(stats.exact === stats.total ? 'rv.exact' : 'rv.mismatch'));
      badges.append(badge);
    }
    if (group.motion_quality) {
      const badge = document.createElement('span');
      badge.className = 'badge quality ' + group.motion_quality.grade;
      badge.textContent = t('rv.quality.' + group.motion_quality.grade);
      badges.append(badge);
    }
    const mark = groupMark(group);
    if (mark === 'pass' || mark === 'issue') {
      const badge = document.createElement('span');
      badge.className = 'badge ' + (mark === 'pass' ? 'ok' : 'bad');
      badge.textContent = t(mark === 'pass' ? 'rv.mark.badge.pass' : 'rv.mark.badge.issue');
      badges.append(badge);
    } else if (mark === 'partial') {
      const badge = document.createElement('span');
      badge.className = 'badge marked';
      badge.textContent = t('rv.mark.badge.partial');
      badges.append(badge);
    }
    row.append(title, sub, badges);
    row.addEventListener('click', () => openGroup(group));
    li.append(row);
    list.append(li);
  }
  $('list-empty').hidden = visible.length > 0;
  $('count-note').textContent = t('rv.count.note', {shown: visible.length, total: groups.length});
}

function openGroup(group) {
  selectedGroup = group;
  selectedItem = group.items[0];
  pendingStatus = null;
  for (const row of $('items').querySelectorAll('.item-row'))
    row.setAttribute('aria-current', String(row.dataset.group === group.id));
  renderDetail();
}

function metaLine(group, item) {
  const parts = [];
  if (group.sample_id) parts.push(group.sample_id);
  if (item.meta?.signer != null) parts.push(t('rv.meta.signer') + ': ' + item.meta.signer);
  if (item.meta?.frames != null) parts.push(t('rv.meta.frames') + ': ' + item.meta.frames);
  if (item.meta?.duration_s != null) parts.push(t('rv.meta.seconds') + ': ' + item.meta.duration_s);
  return parts.join(' · ');
}

function renderDetailPlaceholder() {
  $('detail-title').textContent = t('rv.detail.title');
  $('detail-meta').textContent = '';
  $('item-tabs').hidden = true;
  $('media').textContent = '';
  $('stage-wrap').hidden = true;
  $('reference').textContent = '';
  $('channels').textContent = '';
  $('score-line').hidden = true;
  $('mark-state').textContent = '';
  $('mark-note').value = '';
  syncMarkButtons();
}

function renderItemTabs() {
  const tabs = $('item-tabs');
  tabs.textContent = '';
  if (!selectedGroup || selectedGroup.items.length < 2) {tabs.hidden = true;return;}
  tabs.hidden = false;
  for (const item of selectedGroup.items) {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(item === selectedItem));
    const kind = item.meta?.kind;
    button.textContent = kind === 'human' ? t('rv.item.human')
      : kind === 'avatar' ? t('rv.item.avatar')
      : t('rv.item.signer', {name: item.meta?.signer ?? item.id});
    button.addEventListener('click', () => {selectedItem = item;pendingStatus = null;renderDetail();});
    tabs.append(button);
  }
}

function buildMedia(item) {
  const media = $('media');
  media.textContent = '';
  $('pair-toolbar')?.remove();
  // 仅当条目角色不同（如真人/数字人对照）时并排显示双方视频；
  // 同角色多版本（候选句各签者）只显示当前选中条目。
  const roles = new Set(selectedGroup ? selectedGroup.items.flatMap(entry => entry.videos.map(video => video.role)) : []);
  const paired = Boolean(selectedGroup) && selectedGroup.items.length > 1 && roles.size > 1;
  media.className = paired ? 'media-pair' : '';
  const shown = paired ? selectedGroup.items.flatMap(entry => entry.videos) : item.videos;
  for (const video of shown) {
    const box = document.createElement('div');
    box.className = 'media-box';
    const label = document.createElement('span');
    label.className = 'media-label';
    label.textContent = t('rv.role.' + video.role);
    const element = document.createElement('video');
    element.controls = true;
    element.muted = true;
    element.playsInline = true;
    element.preload = 'metadata';
    element.src = video.url;
    element.dataset.role = video.role;
    element.addEventListener('error', () => {
      if (box.querySelector('.media-error')) return;
      const note = document.createElement('p');
      note.className = 'note media-error';
      note.textContent = t('rv.media.error');
      box.append(note);
    });
    box.append(label, element);
    media.append(box);
  }
  if (shown.length > 1) {
    const toolbar = document.createElement('div');
    toolbar.className = 'toolbar compact';
    toolbar.id = 'pair-toolbar';
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'pair-play';
    button.textContent = t('rv.compare.play');
    button.addEventListener('click', () => {
      const videos = [...media.querySelectorAll('video')];
      pairPlaying = !pairPlaying;
      for (const element of videos) if (pairPlaying) element.play().catch(() => {});else element.pause();
      button.textContent = t(pairPlaying ? 'rv.compare.pause' : 'rv.compare.play');
    });
    const speedLabel = document.createElement('label');
    speedLabel.className = 'pair-speed';
    speedLabel.append(t('rv.compare.speedLabel'));
    const speedSelect = document.createElement('select');
    speedSelect.id = 'pair-speed';
    for (const value of ['1', '0.75', '0.5']) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = value + 'x';
      speedSelect.append(option);
    }
    speedSelect.addEventListener('change', () => {
      for (const element of media.querySelectorAll('video')) element.playbackRate = Number(speedSelect.value) || 1;
    });
    speedLabel.append(speedSelect);
    toolbar.append(button, speedLabel);
    media.before(toolbar);
  }
}

async function ensureStage() {
  if (stage) return stage;
  const {MotionStage} = await import('/animation/static/stage.js');
  stage = new MotionStage($('avatar-stage'), () => {});
  await stage.ready;
  return stage;
}

async function loadStageMotion(item) {
  const token = ++stageToken;
  if (!item?.motion_url) {$('stage-wrap').hidden = true;return;}
  $('stage-wrap').hidden = false;
  $('stage-status').textContent = t('rv.stage.loading');
  try {
    const loaded = await ensureStage();
    const data = await get(item.motion_url);
    const motion = data.motion || data;
    if (token !== stageToken) return;
    await loaded.loadMotion(motion, motion.clip?.id || item.id, () => token === stageToken, data.sha256 || null);
    if (token !== stageToken) return;
    $('stage-status').textContent = '';
    $('stage-play').textContent = t('rv.stage.play');
  } catch {
    if (token === stageToken) $('stage-status').textContent = t('rv.stage.unavailable');
  }
}

function renderChannels(item) {
  const box = $('channels');
  box.textContent = '';
  for (const channel of item.channels) {
    const row = document.createElement('div');
    row.className = 'channel';
    const label = document.createElement('span');
    label.className = 'channel-label';
    label.textContent = t('rv.ch.' + channel.key);
    const text = document.createElement('span');
    text.className = 'channel-text';
    text.textContent = channel.text || t('rv.empty.channel');
    row.append(label, text);
    if (typeof channel.exact === 'boolean') {
      const badge = document.createElement('span');
      badge.className = 'badge ' + (channel.exact ? 'ok' : 'bad');
      badge.textContent = t(channel.exact ? 'rv.exact' : 'rv.mismatch');
      row.append(badge);
    }
    if (channel.gloss?.length || item.gloss_gt) {
      const gloss = document.createElement('p');
      gloss.className = 'gloss-line';
      const predicted = channel.gloss?.length ? channel.gloss.join(' ') : '';
      gloss.textContent = `${t('rv.gloss.gt')}: ${item.gloss_gt || '—'} · ${t('rv.gloss.predicted')}: ${predicted || '—'}`
        + (item.words_exact === false ? ` · ${t('rv.gloss.mismatch')}` : '');
      row.append(gloss);
    }
    box.append(row);
  }
}

function renderMark(item) {
  const mark = item.mark;
  $('mark-note').value = mark?.note || '';
  $('mark-state').textContent = mark
    ? `${t(mark.status === 'pass' ? 'rv.mark.badge.pass' : 'rv.mark.badge.issue')}`
      + (mark.reviewer ? ` · ${mark.reviewer}` : '') + (mark.updated_at ? ` · ${mark.updated_at}` : '')
    : t('rv.mark.none');
  pendingStatus = null;
  syncMarkButtons();
}

function renderDetail() {
  const group = selectedGroup, item = selectedItem;
  if (!group || !item) return;
  $('detail-title').textContent = group.title || group.id;
  $('detail-meta').textContent = metaLine(group, item);
  renderItemTabs();
  buildMedia(item);
  $('stage-quality').textContent = item.motion_quality
    ? t('rv.quality.summary', {grade: t('rv.quality.' + item.motion_quality.grade),
        hand: item.motion_quality.hand_max_step_degrees, events: item.motion_quality.events_over60})
    : '';
  loadStageMotion(item);
  $('reference').textContent = item.reference || group.title || '';
  renderChannels(item);
  const score = $('score-line');
  if (item.score && typeof item.score.beam === 'number') {
    score.hidden = false;
    score.textContent = t('rv.score.line', {score: item.score.beam.toFixed(3)});
  } else score.hidden = true;
  renderMark(item);
  const extras = [];
  if (item.meta?.motion_review) extras.push(`${t('rv.meta.motionReview')}: ${item.meta.motion_review}`);
  if (item.meta?.quality_warning) extras.push(t('rv.meta.qualityWarning'));
  const error = $('detail-error');
  error.hidden = !extras.length;
  error.textContent = extras.join(' · ');
}

async function saveMark(status) {
  if (!selectedGroup || !selectedItem) return;
  const item = selectedItem;
  const reviewer = $('reviewer').value.trim();
  const note = $('mark-note').value.trim();
  try {
    const result = await put('/v1/review/marks',
      {dataset: currentKey, item_id: item.id, status, note, reviewer});
    item.mark = result.mark || null;
    $('mark-state').textContent = t(result.cleared ? 'rv.mark.cleared' : 'rv.mark.saved');
    renderList();
    if (result.mark) renderMark(item);
  } catch {
    $('mark-state').textContent = t('rv.mark.fail');
  }
}

function boot() {
  initLanguage({docTitleKey: 'rv.docTitle', onSwitch: renderDynamic});
  bind();
  loadCatalog();
  // 后台预加载 3D 人物（约 19 MB）：首次点开数字人条目即可即时播放。
  // 失败（无 WebGL 等）静默保留，等真正使用时再提示不可用。
  setTimeout(() => {ensureStage().catch(() => {});}, 1200);
}

boot();
