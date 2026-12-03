const ORIGIN = 'https://vlibras.gov.br';
const PLAYER_URL = `${ORIGIN}/app/unity/index.html?v=7.12.2`;
const DICTIONARY_URL = 'https://dicionario2.vlibras.gov.br/2018.3.1/WEBGL/';
const LOAD_TIMEOUT_MS = 60_000;
const WELCOME_DELAY_MS = 1_200;
const PLAY_TIMEOUT_MS = 20_000;
const canKeepPlayer = typeof Element.prototype.moveBefore === 'function';

let frame;
let hiddenHost;
let activeView;
let ready = false;
let loadTimer;
let welcomeTimer;

function send(method, params = '') {
  frame?.contentWindow?.postMessage({ type: 'unity', object: 'PlayerManager', method, params }, ORIGIN);
}

function getHiddenHost() {
  if (!hiddenHost) {
    hiddenHost = document.createElement('div');
    hiddenHost.hidden = true;
    document.body.append(hiddenHost);
  }
  return hiddenHost;
}

function removeFrame() {
  clearTimeout(loadTimer);
  clearTimeout(welcomeTimer);
  frame?.remove();
  frame = undefined;
  ready = false;
  welcomeTimer = undefined;
}

function failPlayer() {
  removeFrame();
  activeView?.showError();
}

function loadFrame(host) {
  frame = document.createElement('iframe');
  frame.src = PLAYER_URL;
  host.append(frame);
  loadTimer = setTimeout(failPlayer, LOAD_TIMEOUT_MS);
}

function configurePlayer() {
  if (ready || welcomeTimer !== undefined) return;
  send('setBaseUrl', DICTIONARY_URL);
  send('Change', 'icaro');
  // Unity can start a welcome animation just after its load event.
  welcomeTimer = setTimeout(() => {
    send('stopAll');
    clearTimeout(loadTimer);
    ready = true;
    welcomeTimer = undefined;
    activeView?.showReady();
  }, WELCOME_DELAY_MS);
}

window.addEventListener('message', event => {
  if (!frame || event.origin !== ORIGIN || event.source !== frame.contentWindow || event.data?.type !== 'unity_event') return;
  const { event: name, data } = event.data;
  if (name === 'on_load_player') configurePlayer();
  else if (name === 'on_error') failPlayer();
  else activeView?.updatePlayback(name, data);
});

export function preloadVlibrasPlayer() {
  if (canKeepPlayer && !frame && !navigator.connection?.saveData) loadFrame(getHiddenHost());
}

export function mountVlibrasPlayer(root, strings, signal) {
  const labels = strings.onlineMotion;
  const stage = root.querySelector('[data-stage]');
  const status = root.querySelector('[data-motion-status]');
  const play = root.querySelector('[data-motion-play]');
  const stop = root.querySelector('[data-motion-stop]');
  const retry = root.querySelector('[data-motion-retry]');
  const speed = root.querySelector('[data-motion-speed]');
  const progress = root.querySelector('[data-motion-elapsed]');
  const focusControls = [...root.querySelectorAll('button[data-motion-focus]')];
  const cameraReset = root.querySelector('button[data-motion-reset]');
  let finishedSign = false;
  let playTimer;

  function showState(state, message = labels[state]) {
    const busy = state === 'starting' || state === 'playing';
    root.dataset.state = state;
    status.textContent = message;
    play.disabled = !ready || busy;
    stop.disabled = !busy;
    speed.disabled = !ready;
    retry.hidden = state !== 'error';
  }

  function resetProgress() {
    finishedSign = false;
    progress.value = '–';
  }

  function watchPlayback() {
    clearTimeout(playTimer);
    playTimer = setTimeout(() => {
      send('stopAll');
      resetProgress();
      showState('ready', labels.noProgress);
    }, PLAY_TIMEOUT_MS);
  }

  function showError() {
    clearTimeout(playTimer);
    resetProgress();
    showState('error');
  }

  function showReady() {
    send('setSubtitlesState', root.hasAttribute('data-quiz-motion') ? 0 : 1);
    send('setSlider', Number(speed.value));
    showState('ready');
  }

  function connectFrame() {
    resetProgress();
    if (!frame) loadFrame(stage);
    else if (frame.parentElement !== stage) stage.moveBefore(frame, null);
    frame.title = strings.otherAvatar;
    if (ready) showReady();
    else showState('loading', strings.motionLoading);
  }

  function updatePlayback(name, data) {
    const state = root.dataset.state;
    switch (name) {
      case 'on_playing_state_change': {
        const active = Array.isArray(data) ? data[0] : data;
        if (state === 'starting' && (active === 'True' || active === true)) {
          watchPlayback();
          showState('playing');
        } else if (state === 'playing' && (active === 'False' || active === false)) {
          clearTimeout(playTimer);
          showState(finishedSign ? 'complete' : 'stopped');
        }
        break;
      }
      case 'counter_gloss': {
        if (state !== 'playing' || !Array.isArray(data)) break;
        const [count, total] = data;
        if (Number.isInteger(count) && Number.isInteger(total) && count >= 0 && total > 0 && count <= total) {
          progress.value = `${count}/${total}`;
          finishedSign = count === total;
        }
        break;
      }
    }
  }

  play.addEventListener('click', () => {
    resetProgress();
    showState('starting');
    send('playNow', root.dataset.vlibrasPlayer);
    watchPlayback();
  }, { signal });
  stop.addEventListener('click', () => {
    clearTimeout(playTimer);
    send('stopAll');
    resetProgress();
    showState('stopped');
  }, { signal });
  root.addEventListener('signbridge:term-change', () => {
    if (!ready) return;
    clearTimeout(playTimer);
    if (root.dataset.state === 'starting' || root.dataset.state === 'playing') send('stopAll');
    resetProgress();
    showState('ready');
  }, { signal });
  retry.addEventListener('click', connectFrame, { signal });
  speed.addEventListener('change', () => send('setSlider', Number(speed.value)), { signal });
  function setFraming(focus) {
    stage.dataset.motionFocus = focus;
    for (const control of focusControls) {
      control.setAttribute('aria-pressed', String(control.dataset.motionFocus === focus));
    }
  }
  for (const button of focusControls) {
    button.addEventListener('click', () => setFraming(button.dataset.motionFocus), { signal });
  }
  cameraReset?.addEventListener('click', () => setFraming('full'), { signal });
  const view = { showReady, showError, updatePlayback };
  signal.addEventListener('abort', () => {
    clearTimeout(playTimer);
    if (activeView !== view) return;
    activeView = undefined;
    if (!frame) return;
    if (root.dataset.state === 'starting' || root.dataset.state === 'playing') send('stopAll');
    // Moving a connected iframe this way preserves the Unity runtime.
    if (canKeepPlayer && frame.isConnected) getHiddenHost().moveBefore(frame, null);
    else removeFrame();
  }, { once: true });
  activeView = view;
  connectFrame();
}
