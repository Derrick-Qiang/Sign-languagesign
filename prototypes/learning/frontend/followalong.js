const FOLLOWALONG_TEXT = {
  'zh-CN': {
    steps: ['看示范', '跟练', '对照回看'], start: '开始跟练', practice: '跟练',
    cslStart: '跟练整句', cslPractice: '整句跟练', cslRetake: '重练整句',
    overview: (scenes, lessons) => `${scenes} 个场景 · ${lessons} 句中国手语。每关提供原句示范与本机跟练。`,
    cslPrompt: '用中国手语打出这句话。', librasPrompt: '用 Libras 打出你选的词。',
    review: '对照回看', demo: '数字人示范', recording: '我的录像',
    cue: '回看时，可以对照起手位置和手的移动方向。',
    retake: '重录', finish: '完成本次练习', done: '已记录本次练习',
    needsClip: '录制或选择一段视频后，就能对照回看。',
    playbackSpeed: '录像播放速度', watch: '返回看示范',
    reviewView: '回看视图', viewSplit: '并排对照', viewRecording: '我的录像', viewDemo: '数字人示范',
  },
  en: {
    steps: ['Watch', 'Practice', 'Compare'], start: 'Start practice', practice: 'Practice',
    cslStart: 'Practice the full sentence', cslPractice: 'Full sentence practice', cslRetake: 'Try the sentence again',
    overview: (scenes, lessons) => `${scenes} scenes · ${lessons} Chinese Sign Language sentences with demonstrations and local practice.`,
    cslPrompt: 'Sign this sentence in Chinese Sign Language.', librasPrompt: 'Sign the word you selected in Libras.',
    review: 'Compare your practice', demo: 'Avatar demonstration', recording: 'My recording',
    cue: 'Compare where your hands start and how they move.',
    retake: 'Record again', finish: 'Finish practice', done: 'Practice saved',
    needsClip: 'Record or choose a video to compare with the demonstration.',
    playbackSpeed: 'Recording playback speed', watch: 'Back to the demonstration',
    reviewView: 'Review layout', viewSplit: 'Split view', viewRecording: 'My video', viewDemo: 'Avatar',
  },
  'pt-BR': {
    steps: ['Observe', 'Pratique', 'Compare'], start: 'Iniciar a prática', practice: 'Prática',
    cslStart: 'Praticar a frase inteira', cslPractice: 'Prática da frase inteira', cslRetake: 'Repetir a frase inteira',
    overview: (scenes, lessons) => `${scenes} cenários · ${lessons} frases em Língua de Sinais Chinesa com demonstrações e prática local.`,
    cslPrompt: 'Sinalize esta frase em Língua de Sinais Chinesa.', librasPrompt: 'Sinalize em Libras o termo que você escolheu.',
    review: 'Compare sua prática', demo: 'Demonstração do avatar', recording: 'Minha gravação',
    cue: 'Compare a posição inicial e a direção do movimento das mãos.',
    retake: 'Gravar novamente', finish: 'Concluir prática', done: 'Prática registrada',
    needsClip: 'Grave ou escolha um vídeo para comparar com a demonstração.',
    playbackSpeed: 'Velocidade da gravação', watch: 'Voltar à demonstração',
    reviewView: 'Modo de revisão', viewSplit: 'Lado a lado', viewRecording: 'Meu vídeo', viewDemo: 'Avatar',
  },
};

const followAlongText = () => FOLLOWALONG_TEXT[locale];

const PRACTICE_CAMERA_TEXT = {
  'zh-CN': {
    idle: '打开摄像头，准备跟练。', loading: '正在准备自动取景…',
    'find-body': '让头部和双肩进入画面。', closer: '靠近一点，让手形更清楚。',
    farther: '后退一点，给双手留出空间。', center: '请移到画面中间。',
    hold: '先放松双手，保持片刻。', ready: '取景就绪，可以开始打手语。',
    recording: '录制中。做完后双手放松片刻。', settling: '如果已经做完，放松双手片刻即可结束。', finishing: '正在保存录像…',
    recovering: '正在恢复动作追踪，录像继续。请保持头肩和双手在画面内。',
    interrupted: '录制中断。回到画面后，重新取景再试。', resume: '重新自动取景',
    fallback: '自动取景暂不可用，可以手动录制。', recordError: '无法录制，请重试或选择短片。',
    cameraEnded: '摄像头连接已中断，请重新开启。', manual: '手动录制',
    stop: '结束并分析', pick: '选择短片', local: '录制完成后将自动分析手语动作。',
    simulation: { title:'模拟识别', camera:'打开摄像头后可演示。', ready:'准备好动作后开始。',
      running:'模拟识别中，请做出动作…', done:'演示完成，打开摄像头即可开始跟练。',
      start:'开始模拟识别', again:'再演示一次', result:'模拟结果' },
  },
  en: {
    idle: 'Open the camera when you’re ready.', loading: 'Getting the camera guide ready…',
    'find-body': 'Bring your head and shoulders into view.', closer: 'Move closer so your hand shapes are clear.',
    farther: 'Move back to leave room for both hands.', center: 'Move to the center of the frame.',
    hold: 'Relax your hands and hold still briefly.', ready: 'You’re in frame. Start signing.',
    recording: 'Recording. Relax your hands briefly when you finish.', settling: 'If you’ve finished signing, keep your hands relaxed for a moment.', finishing: 'Saving your recording…',
    recovering: 'Recovering tracking. The recording continues. Keep your head, shoulders and hands in view.',
    interrupted: 'Recording was interrupted. Return to the frame and try again.', resume: 'Restart framing',
    fallback: 'Automatic framing is unavailable. You can record manually.', recordError: 'Couldn’t record. Try again or choose a clip.',
    cameraEnded: 'The camera disconnected. Open it again to continue.', manual: 'Record manually',
    stop: 'Stop and analyze', pick: 'Choose a clip', local: 'Your recording will be analyzed once saved.',
    simulation: { title:'Simulated recognition', camera:'Open the camera to run the demo.', ready:'Start when you are ready to sign.',
      running:'Show the sign while the demo runs…', done:'Demo complete. Open the camera to practice.',
      start:'Start recognition demo', again:'Run demo again', result:'Simulated result' },
  },
  'pt-BR': {
    idle: 'Abra a câmera quando estiver pronto.', loading: 'Preparando o enquadramento automático…',
    'find-body': 'Deixe a cabeça e os ombros visíveis.', closer: 'Aproxime-se para que as mãos fiquem mais nítidas.',
    farther: 'Afaste-se para deixar espaço para as duas mãos.', center: 'Posicione-se no centro da imagem.',
    hold: 'Relaxe as mãos e fique imóvel por um instante.', ready: 'Enquadramento pronto. Comece a sinalizar.',
    recording: 'Gravando. Ao terminar, relaxe as mãos por um instante.', settling: 'Se já terminou de sinalizar, relaxe as mãos por um instante.', finishing: 'Salvando sua gravação…',
    recovering: 'Recuperando o rastreamento. A gravação continua. Mantenha a cabeça, os ombros e as mãos visíveis.',
    interrupted: 'A gravação foi interrompida. Volte para o quadro e tente novamente.', resume: 'Refazer enquadramento',
    fallback: 'O enquadramento automático está indisponível. Você pode gravar manualmente.', recordError: 'Não foi possível gravar. Tente novamente ou escolha um vídeo.',
    cameraEnded: 'A câmera foi desconectada. Ligue-a novamente para continuar.', manual: 'Gravar manualmente',
    stop: 'Concluir e analisar', pick: 'Escolher vídeo', local: 'Sua gravação será analisada ao finalizar.',
    simulation: { title:'Reconhecimento simulado', camera:'Ligue a câmera para iniciar a demonstração.', ready:'Comece quando estiver pronto para sinalizar.',
      running:'Faça o sinal durante a simulação…', done:'Demonstração concluída. Abra a câmera para praticar.',
      start:'Iniciar simulação', again:'Simular novamente', result:'Resultado simulado' },
  },
};

const PRACTICE_ANALYSIS_TEXT = {
  'zh-CN': {
    title: '识别分析', loading: '正在分析你的手语动作…',
    no_candidate: '未识别到清晰手语，可回看动作或再录一次。',
    no_frames_sent: '这段录像期间没有画面发送到识别服务。录像仍可回看。',
    no_frames_processed: '没有收到这段录像的姿态检测结果。录像仍可回看。',
    pose_unavailable: '识别服务没有取得可用于识别的姿态点。请让头、肩和手保持在画面内。',
    no_window: '这次有可用的姿态，但没有形成可供模型识别的动作窗口。',
    unsupported: '当前词暂不支持自动识别，可对照示范回看动作。',
    invalid: '这段视频无法分析。请重录，或选择一段 12 秒以内的清晰视频。',
    unavailable: '暂时无法连接识别服务。可以保留录像并重试分析。',
    busy: '识别服务正在处理其他练习。稍后可重试分析。',
    timeout: '这次分析等待超时。录像已保留，可以重试分析。',
    retry: '重试分析', candidate: '识别结果', landmarks: '显示动作关键点',
    interrupted: '追踪曾中断。这里保留了可回看的片段，可重练整句。',
    frames: (used, total) => `有效追踪帧 ${used} / ${total}`,
    note: '点按有时间标记的词可跳到对应动作。', noTrack: '这段录像没有可显示的关键点。',
    seek: (word, time) => `回看 ${word}，${time}`,
  },
  en: {
    title: 'Recognition analysis', loading: 'Analyzing your signing…',
    no_candidate: 'No clear sign was recognized. Replay your video or record again.',
    no_frames_sent: 'No camera frames were sent to the recognition service during this recording. You can still replay the video.',
    no_frames_processed: 'No processed frames were returned for pose review. You can still replay the video.',
    pose_unavailable: 'The service did not get any usable pose landmarks. Keep your head, shoulders and hands in view.',
    no_window: 'The service tracked your pose, but no recognition window was formed.',
    unsupported: 'This sign is not supported for automatic recognition, but you can still replay and compare.',
    invalid: 'This clip couldn’t be analyzed. Record again or choose a clear clip up to 12 seconds long.',
    unavailable: 'The analysis service couldn’t be reached. You can retry with this recording.',
    busy: 'The recognition service is processing another practice. Try again in a moment.',
    timeout: 'Analysis took too long. Your recording is saved, so you can retry.',
    retry: 'Retry analysis', candidate: 'Model candidates', landmarks: 'Show motion landmarks',
    interrupted: 'Tracking was interrupted. You can review the available portion of the recording or try the full sentence again.',
    frames: (used, total) => `Tracked frames ${used} / ${total}`,
    note: 'Select a timed sign to jump to that moment.', noTrack: 'There are no landmarks to display for this clip.',
    seek: (word, time) => `Jump to ${word}, ${time}`,
  },
  'pt-BR': {
    title: 'Análise do reconhecimento', loading: 'Analisando sua sinalização…',
    no_candidate: 'Nenhum sinal claro foi reconhecido. Reveja o vídeo ou grave novamente.',
    no_frames_sent: 'Nenhum quadro foi enviado ao serviço de reconhecimento durante a gravação. Você ainda pode rever o vídeo.',
    no_frames_processed: 'O serviço não retornou dados de rastreamento para os quadros desta gravação. Você ainda pode rever o vídeo.',
    pose_unavailable: 'O serviço não obteve pontos de referência úteis para o reconhecimento. Mantenha a cabeça, os ombros e as mãos no enquadramento.',
    no_window: 'O serviço rastreou sua postura, mas não conseguiu formar uma janela de reconhecimento.',
    unsupported: 'Este sinal ainda não tem reconhecimento automático; você pode rever e comparar.',
    invalid: 'Não foi possível analisar o vídeo. Grave novamente ou escolha um vídeo nítido de até 12 segundos.',
    unavailable: 'Não foi possível conectar ao serviço de análise. Você pode tentar novamente com esta gravação.',
    busy: 'O serviço está analisando outra prática. Tente novamente em instantes.',
    timeout: 'A análise demorou demais. Sua gravação foi mantida e você pode tentar novamente.',
    retry: 'Tentar análise novamente', candidate: 'Sinais reconhecidos', landmarks: 'Mostrar pontos do movimento',
    interrupted: 'O rastreamento foi interrompido. Reveja a parte disponível da gravação ou sinalize a frase completa novamente.',
    frames: (used, total) => `Quadros rastreados ${used} / ${total}`,
    note: 'Selecione um sinal com tempo para ir ao trecho.', noTrack: 'Não há pontos de referência para mostrar neste vídeo.',
    seek: (word, time) => `Ir para ${word}, ${time}`,
  },
};

const LIBRAS_MODEL_TEXT = {
  'zh-CN': {
    title: '两种模型的识别结果', random_forest: '随机森林',
    no_candidate: '未识别到清晰手语', unsupported: '超出该模型词表',
    unavailable: '模型暂不可用', busy: '模型正忙', timeout: '分析超时', invalid: '模型无法分析这段录像',
    retryUnavailable: '本次识别未能完成，可以用这段录像重试。',
  },
  en: {
    title: 'Recognition by model', random_forest: 'Random Forest',
    no_candidate: 'No clear sign recognized', unsupported: 'Outside this model’s vocabulary',
    unavailable: 'Model unavailable', busy: 'Model busy', timeout: 'Analysis timed out', invalid: 'Model could not analyze this recording',
    retryUnavailable: 'Recognition could not finish. You can retry with this recording.',
  },
  'pt-BR': {
    title: 'Reconhecimento por modelo', random_forest: 'Floresta aleatória',
    no_candidate: 'Nenhum sinal claro reconhecido', unsupported: 'Fora do vocabulário deste modelo',
    unavailable: 'Modelo indisponível', busy: 'Modelo ocupado', timeout: 'Tempo de análise esgotado',
    invalid: 'O modelo não conseguiu analisar esta gravação',
    retryUnavailable: 'Não foi possível concluir o reconhecimento. Você pode tentar novamente com esta gravação.',
  },
};

const CSL_COMPARISON_TEXT = {
  'zh-CN': {
    reference: '课程参考', output: '识别结果', match: '识别词序与本课一致。',
    difference: '识别词序有差异，可点击词卡逐段对照。', missing: '未确认', ambiguous: '位置未确认', extra: '额外词',
    segment: (word, index) => `复习第 ${index} 段「${word}」`,
    repeat: (word, count, total) => `识别到 ${count} 次「${word}」 · 课程有 ${total} 次`,
  },
  en: {
    reference: 'Lesson reference', output: 'Recognized', match: 'The recognized sequence matches the lesson.',
    difference: 'The recognized sequence differs slightly. Tap any word to compare.',
    missing: 'Unconfirmed', ambiguous: 'Position unclear', extra: 'Extra sign',
    segment: (word, index) => `Review segment ${index}, ${word}`,
    repeat: (word, count, total) => `${word} recognized ${count} of ${total} times in the lesson`,
  },
  'pt-BR': {
    reference: 'Referência da lição', output: 'Reconhecido', match: 'A sequência reconhecida coincide com a lição.',
    difference: 'A sequência reconhecida difere um pouco. Toque em um sinal para comparar.',
    missing: 'Sem confirmação', ambiguous: 'Posição incerta', extra: 'Sinal extra',
    segment: (word, index) => `Rever trecho ${index}, ${word}`,
    repeat: (word, count, total) => `${word} foi reconhecido ${count} de ${total} vezes na lição`,
  },
};

const practiceLiveText = () => PRACTICE_CAMERA_TEXT[locale];
const practiceAnalysisText = () => PRACTICE_ANALYSIS_TEXT[locale];
const CSL_LIVE_TEXT = {
  'zh-CN': {
    title: 'SLRT 实时识别', connecting: '正在连接识别服务…', ready: '已就绪，等待起手。',
    recording: '正在识别动作…', finishing: '正在收齐本次结果…',
    pose_unavailable: '识别服务暂时没有取得可用的姿态点。请让头、肩和手保持在画面内。',
    no_candidate: '模型没有返回词候选，可回看动作或再录一次。',
    busy: '识别服务正在处理另一段练习。', unavailable: '实时识别连接中断。',
    reconnect: '重新连接', noResult: '本次实时识别未完成，录像仍可回看。',
    framing: '识别只接收方框内的画面。请将头、肩和手保持在框内。',
    privacy: '相机画面会逐帧发给练习服务，录像留在此页供回看。',
  },
  en: {
    title: 'Live SLRT recognition', connecting: 'Connecting…', ready: 'Ready. Start signing.',
    recording: 'Recognizing your signs…', finishing: 'Receiving the final results…',
    pose_unavailable: 'The service is having trouble tracking your pose. Keep your head, shoulders and hands in view.',
    no_candidate: 'The model returned no word candidates. You can replay the video or record again.',
    busy: 'The recognition service is handling another practice.', unavailable: 'Live recognition is disconnected.',
    reconnect: 'Reconnect', noResult: 'Live recognition did not finish. You can still review your recording.',
    framing: 'Only the square is sent for recognition. Keep your head, shoulders and hands inside it.',
    privacy: 'Camera frames go to the practice service. Your recording stays here for review.',
  },
  'pt-BR': {
    title: 'Reconhecimento SLRT em tempo real', connecting: 'Conectando…', ready: 'Tudo pronto. Comece a sinalizar.',
    recording: 'Reconhecendo seus sinais…', finishing: 'Recebendo os resultados finais…',
    pose_unavailable: 'O serviço está com dificuldade para rastrear sua postura. Mantenha a cabeça, os ombros e as mãos no enquadramento.',
    no_candidate: 'O modelo não retornou sinais candidatos. Você pode rever o vídeo ou gravar novamente.',
    busy: 'O serviço está processando outra prática.', unavailable: 'O reconhecimento em tempo real foi desconectado.',
    reconnect: 'Reconectar', noResult: 'O reconhecimento em tempo real não terminou. Você ainda pode rever a gravação.',
    framing: 'Só a área dentro do quadrado é enviada para reconhecimento. Mantenha a cabeça, os ombros e as mãos dentro dele.',
    privacy: 'Os quadros vão para o serviço de prática. A gravação fica aqui para revisão.',
  },
};
const PRACTICE_ACTIVITY_CUE_MS = 160;
const PRACTICE_STALLED_STREAM_MS = 1_500;
const practiceCamera = { Gate: null, gate: null, observeVideoFrames: null, mediaClock: null,
  status: 'idle', manual: false, awaitingRetry: false, deadline: null,
  settlingSince: null, recoverySince: null, showRecovery: false, lastMediaTime: null, lastMediaFrameAt: null, attempt: 0 };
const practiceCslLive = { Session: null, cameraCrop: null, session: null, video: null, reading: null };
const practiceAnalysis = { status: null, result: null, controller: null, disposePose: null, captureInterrupted: false,
  liveTake: null };
let practicePoseModule;
let alignCslReview;
let practicePlayerObserver;

function cslPracticeReference() {
  const gloss = currentLesson().gloss?.trim();
  return gloss ? gloss.split(/\s+/) : [];
}

function openCslPracticeLive(video) {
  if (isLibras() || !practiceCslLive.Session || !video?.videoWidth || video.readyState < 2
      || practiceCslLive.video === video || practiceClip.finalizing) return;
  releaseCslPracticePreview();
  const session = new practiceCslLive.Session({ video, onUpdate: reading => {
    if (practiceCslLive.session !== session || state.page !== 'record') return;
    const take = practiceAnalysis.liveTake;
    if (state.recording && take?.session === session && reading.words.length && !take.seenCandidate) {
      take.seenCandidate = true;
      logPracticeCapture('live-candidate');
    }
    practiceCslLive.reading = reading;
    paintPracticeLive();
  } });
  Object.assign(practiceCslLive, { session, video, reading: { status: 'connecting', words: [] } });
  session.start();
}

function releaseCslPracticePreview() {
  const session = practiceCslLive.session;
  Object.assign(practiceCslLive, { session: null, video: null, reading: null });
  const take = practiceAnalysis.liveTake;
  if (session && !(take?.session === session && take.promise)) session.close();
}

function reconnectCslPracticeLive() {
  if (state.recording || practiceClip.finalizing) return;
  releaseCslPracticePreview();
  practiceCamera.gate?.reset();
  openCslPracticeLive(document.getElementById('liveCamVideo'));
}

function finishCslPracticeLive() {
  const take = practiceAnalysis.liveTake;
  if (!take || take.promise) return;
  take.promise = take.session?.finish(practiceCamera.lastMediaTime, { interrupted: practiceAnalysis.captureInterrupted })
    ?? Promise.resolve({ status: 'unavailable' });
}

function cancelCslPracticeTake() {
  const take = practiceAnalysis.liveTake;
  practiceAnalysis.liveTake = null;
  if (take?.promise) take.session?.close();
  else take?.session?.discard();
}

function configurePracticeCamera() {
  resetPracticeCamera();
  if (practiceCamera.Gate) {
    const libras = isLibras();
    const reference = libras ? [] : cslPracticeReference();
    practiceCamera.gate = new practiceCamera.Gate({ course: libras ? 'libras' : 'csl',
      reference, longSentence: reference.length >= 6 });
  }
}

function readPracticeLandmarks(detect) {
  try { return detect()?.landmarks; }
  catch { return null; }
}

function logPracticeCapture(phase, reason) {
  console.info('[SignBridge practice]', JSON.stringify({ course: isLibras() ? 'libras' : 'csl',
    attempt: practiceCamera.attempt, phase, reason, mediaTime: practiceCamera.lastMediaTime }));
}

function reportPracticeCaptureFile(file) {
  if (file && !isLibras() && practiceCamera.status === 'recovering') practiceAnalysis.captureInterrupted = true;
  if (file) finishCslPracticeLive();
  else cancelCslPracticeTake();
  logPracticeCapture(file ? 'recorded' : 'recording-failed', practiceAnalysis.captureInterrupted ? 'interrupted' : undefined);
}

function handlePracticeCameraEnd(stream) {
  if (stream !== liveCam.stream) return;
  if (practiceClip.finalizing) return;
  if (!isLibras() && state.recording && practiceClip.capture?.recorder &&
      (practiceCamera.manual || practiceCamera.gate?.interrupt?.('gap').event === 'finish')) {
    finishPracticeCapture('camera-ended');
    return;
  }
  logPracticeCapture('interrupted', 'camera-ended');
  stopLiveCamera();
  state.recording = false;
  liveCam.status = 'interrupted';
  render();
}

function practiceDemoVideoTrack() {
  const video = document.getElementById('liveCamVideo');
  if (!liveCam.stream || video?.srcObject !== liveCam.stream || video.readyState < 2) return;
  return liveCam.stream.getVideoTracks().find(track => track.readyState === 'live');
}

function practiceRecognitionDemoCard(t) {
  return `<section class="followalong-recognition-demo" data-demo-recognition data-state="idle" aria-label="${esc(t.title)}">
    <h3>${esc(t.title)}</h3>
    <p class="followalong-live-status" data-demo-recognition-status role="status">${esc(t.camera)}</p>
    <div class="followalong-demo-result" data-demo-recognition-result hidden>
      <span class="small">${esc(t.result)}</span>
      <output data-demo-recognition-word lang="pt-BR" aria-live="polite"></output>
    </div>
    <button class="cam-mini-btn" type="button" data-demo-recognition-action onclick="runPracticeRecognitionDemo(this)" disabled>${esc(t.start)}</button>
  </section>`;
}

function runPracticeRecognitionDemo(button) {
  const panel = button.closest('[data-demo-recognition]');
  const track = practiceDemoVideoTrack();
  if (!panel?.isConnected || !track || panel.dataset.state === 'running') return;
  const t = practiceLiveText().simulation;
  const status = panel.querySelector('[data-demo-recognition-status]');
  const result = panel.querySelector('[data-demo-recognition-result]');
  const word = currentLibrasTerm().text;
  panel.dataset.state = 'running';
  status.textContent = t.running;
  result.hidden = true;
  button.disabled = true;
  setTimeout(() => {
    if (!panel.isConnected) return;
    if (track !== practiceDemoVideoTrack()) {
      panel.dataset.state = 'idle';
      button.textContent = t.start;
      paintPracticeLive();
      return;
    }
    panel.dataset.state = 'complete';
    status.textContent = t.done;
    result.querySelector('[data-demo-recognition-word]').textContent = word;
    result.hidden = false;
    button.disabled = false;
    button.textContent = t.again;
  }, 1200);
}

function resetPracticeCamera() {
  clearTimeout(practiceCamera.deadline);
  practiceCamera.gate?.reset();
  practiceCamera.mediaClock?.stop?.();
  releaseCslPracticePreview();
  Object.assign(practiceCamera, { status: 'idle', manual: false, awaitingRetry: false, deadline: null,
    settlingSince: null, recoverySince: null, showRecovery: false, mediaClock: null,
    lastMediaTime: null, lastMediaFrameAt: null });
}

function resumePracticeAutoCapture() {
  if (!practiceCamera.awaitingRetry || !liveCam.stream || state.recording || practiceClip.finalizing) return;
  resetPracticeCamera();
  paintPracticeLive();
}

function practiceGuideVisible(video) {
  return Boolean(liveCam.stream && video?.readyState >= 2 && !state.recording && !practiceClip.finalizing);
}

function practiceCropGuideVisible(video) {
  return Boolean(liveCam.stream && practiceCslLive.cameraCrop && video?.readyState >= 2 && !practiceClip.finalizing
    && (state.recording ? practiceCamera.showRecovery : practiceCamera.status !== 'ready'));
}

function paintCslPracticeLive(panel) {
  const region = panel.querySelector('[data-csl-live]');
  if (!region) return;
  const reading = practiceCslLive.reading;
  region.hidden = !liveCam.stream;
  if (!reading) return;
  const t = CSL_LIVE_TEXT[locale];
  const status = reading.status === 'complete' ? 'finishing' : reading.status;
  const words = reading.words.map(word => typeof word === 'string' ? word : word.text).filter(Boolean).slice(-6);
  const message = region.querySelector('[data-csl-live-message]');
  const output = region.querySelector('[data-csl-live-words]');
  const text = reading.poseRejected && status === 'recording' ? t.pose_unavailable : t[status] || t.recording;
  if (message.textContent !== text) message.textContent = text;
  const display = words.join(' · ');
  if (output.textContent !== display) output.textContent = display;
  output.hidden = !display;
  region.querySelector('[data-csl-live-reconnect]').hidden = state.recording || practiceClip.finalizing ||
    !['busy', 'unavailable'].includes(status);
}

function paintPracticeLive() {
  const panel = app.querySelector('[data-practice-camera]');
  if (!panel) return;
  const t = practiceLiveText();
  const status = practiceClip.finalizing ? 'finishing' : state.recording
    ? (practiceCamera.status === 'finishing' ? 'settling' : practiceCamera.showRecovery ? 'recovering' : 'recording')
    : practiceCamera.status === 'ready' && practiceCslLive.reading?.status === 'connecting' ? 'loading' : practiceCamera.status;
  const message = panel.querySelector('[data-practice-camera-status]');
  if (message.textContent !== t[status]) message.textContent = t[status];
  const frame = app.querySelector('[data-practice-framing]');
  frame.dataset.state = status;
  const video = document.getElementById('liveCamVideo');
  frame.dataset.guide = practiceGuideVisible(video) ? 'on' : 'off';
  const cropHint = panel.querySelector('[data-csl-framing-hint]');
  if (cropHint) cropHint.hidden = !practiceCropGuideVisible(video);
  const control = panel.querySelector('[data-practice-record]');
  control.hidden = !liveCam.stream;
  control.disabled = practiceClip.finalizing || !practiceClip.capture || !(video?.readyState >= 2) ||
    (!state.recording && practiceCslLive.reading?.status === 'connecting');
  control.textContent = state.recording ? t.stop : t.manual;
  panel.querySelector('[data-practice-resume]').hidden = !practiceCamera.awaitingRetry || state.recording || !liveCam.stream;
  panel.querySelector('[data-practice-file]').disabled = state.recording || practiceClip.finalizing;
  const watch = app.querySelector('[data-practice-watch]');
  if (watch) watch.hidden = state.recording || practiceClip.finalizing;
  paintCslPracticeLive(panel);
  const demo = panel.querySelector('[data-demo-recognition]');
  if (!demo) return;
  const cameraReady = Boolean(practiceDemoVideoTrack());
  demo.querySelector('[data-demo-recognition-action]').disabled = !cameraReady || demo.dataset.state === 'running';
  if (demo.dataset.state === 'idle') demo.querySelector('[data-demo-recognition-status]').textContent =
    cameraReady ? t.simulation.ready : t.simulation.camera;
}

function practiceCameraAction() {
  if (state.recording) finishPracticeCapture();
  else startPracticeCapture(true);
}

function startPracticeCapture(manual) {
  if (state.page !== 'record' || state.recording || practiceClip.finalizing || !liveCam.stream) return;
  practiceCamera.manual = manual;
  practiceCamera.attempt++;
  practiceAnalysis.captureInterrupted = false;
  state.recording = true;
  const started = practiceClip.capture?.start({ stream: liveCam.stream,
    mimeTypes: ['video/mp4;codecs=avc1.42001E', 'video/mp4', 'video/webm;codecs=vp8', 'video/webm'] });
  if (!started) {
    state.recording = false;
    practiceCamera.status = 'recordError';
    practiceCamera.awaitingRetry = true;
    practiceCamera.gate?.reset();
    logPracticeCapture('recorder-failed');
  } else {
    if (!isLibras()) {
      const session = practiceCslLive.session;
      practiceAnalysis.liveTake = { session, promise: null, seenCandidate: false };
      session?.begin(practiceCamera.lastMediaTime ?? practiceCslLive.video?.currentTime ?? 0);
    }
    logPracticeCapture('recording', manual ? 'manual' : 'motion');
    // CameraCapture requests a stop at its own limit. This also covers a lost onstop callback.
    practiceCamera.deadline = setTimeout(() => {
      if (state.recording && practiceClip.capture?.recorder?.state === 'recording') finishPracticeCapture('limit');
      else completeLiveRecording(null);
    }, 16_000);
  }
  paintPracticeLive();
}

function finishPracticeCapture(reason = 'manual') {
  if (!state.recording || !practiceClip.capture?.recorder) return;
  practiceAnalysis.captureInterrupted = ['camera-ended', 'gap-limit', 'framing-limit', 'tracking-limit'].includes(reason)
    || practiceCamera.status === 'recovering';
  logPracticeCapture('saving', reason);
  state.recording = false;
  practiceClip.finalizing = true;
  clearTimeout(practiceCamera.deadline);
  practiceCamera.deadline = setTimeout(() => completeLiveRecording(null), 4_000);
  finishCslPracticeLive();
  practiceClip.capture.finish();
  paintPracticeLive();
}

function applyPracticeGateObservation(observation, timestamp) {
  const previous = practiceCamera.status;
  practiceCamera.settlingSince = observation.status === 'finishing' ? practiceCamera.settlingSince ?? timestamp : null;
  practiceCamera.status = practiceCamera.settlingSince !== null && timestamp - practiceCamera.settlingSince < PRACTICE_ACTIVITY_CUE_MS
    ? 'recording' : observation.status;
  practiceCamera.recoverySince = observation.status === 'recovering' ? practiceCamera.recoverySince ?? timestamp : null;
  practiceCamera.showRecovery = practiceCamera.recoverySince !== null &&
    (observation.reason === 'gap' || timestamp - practiceCamera.recoverySince >= PRACTICE_ACTIVITY_CUE_MS);
  if (practiceCamera.status === 'recovering' && previous !== 'recovering') logPracticeCapture('recovering', observation.reason);
  if (previous === 'recovering' && practiceCamera.status === 'recording' && !observation.event) logPracticeCapture('recovered');
  if (observation.event === 'start') startPracticeCapture(false);
  if (observation.event === 'finish') finishPracticeCapture(observation.reason);
  if (observation.event === 'reset' && state.recording) {
    state.recording = false;
    clearTimeout(practiceCamera.deadline);
    practiceCamera.deadline = null;
    cancelCslPracticeTake();
    practiceClip.capture?.close();
    practiceCamera.awaitingRetry = observation.reason !== 'false-start';
    logPracticeCapture('interrupted', observation.reason);
  }
}

function watchPracticeMediaClock(video, timestamp) {
  if (!video) return null;
  if (!isLibras() && practiceCamera.mediaClock?.video !== video) {
    practiceCamera.mediaClock?.stop?.();
    const clock = { video, frame: null, stop: null };
    clock.stop = practiceCamera.observeVideoFrames?.(video, frame => { clock.frame = frame; }) ?? null;
    practiceCamera.mediaClock = clock;
  }
  const clock = practiceCamera.mediaClock;
  const mediaTime = clock?.stop ? clock.frame?.time : video.readyState >= 2 ? video.currentTime : null;
  if (Number.isFinite(mediaTime) && mediaTime !== practiceCamera.lastMediaTime) {
    practiceCamera.lastMediaTime = mediaTime;
    practiceCamera.lastMediaFrameAt = clock?.frame?.observedAt ?? timestamp;
  }
  if (!isLibras() && state.recording && !practiceCamera.manual && practiceCamera.lastMediaFrameAt !== null
      && timestamp - practiceCamera.lastMediaFrameAt >= PRACTICE_STALLED_STREAM_MS) {
    const interrupted = practiceCamera.gate?.interrupt?.('gap');
    if (interrupted) applyPracticeGateObservation(interrupted, timestamp);
  }
  return Number.isFinite(mediaTime) ? mediaTime : null;
}

function practiceCameraTick(timestamp) {
  if (state.page !== 'record' || !liveCam.stream) return;
  const video = document.getElementById('liveCamVideo');
  const canvas = document.getElementById('camCanvas');
  const mediaTime = watchPracticeMediaClock(video, timestamp);
  openCslPracticeLive(video);
  if (canvas && video?.readyState >= 2 && video.videoWidth && video.videoHeight) {
    const context = canvas.getContext('2d');
    const { width, height } = canvas;
    const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
    const viewWidth = video.videoWidth * scale;
    const viewHeight = video.videoHeight * scale;
    const viewX = (width - viewWidth) / 2;
    const viewY = (height - viewHeight) / 2;
    context.save();
    context.clearRect(0, 0, width, height);
    context.translate(width, 0);
    context.scale(-1, 1);
    context.drawImage(video, viewX, viewY, viewWidth, viewHeight);
    context.restore();

    const crop = !isLibras() && practiceCslLive.cameraCrop?.(video.videoWidth, video.videoHeight);
    const freshFrame = mediaTime !== null && mediaTime !== liveCam.lastVideoTime && timestamp - liveCam.lastInferTs >= MP_INFER_INTERVAL_MS;
    const trackerReady = liveCam.poseReady && liveCam.gestureReady;
    if (!state.recording && !practiceClip.finalizing && ['idle', 'loading', 'fallback'].includes(practiceCamera.status)) {
      practiceCamera.status = (liveCam.status === 'cam_only' || (liveCam.mpStage === 'ready' && !trackerReady)) ? 'fallback' : 'loading';
    }
    if (freshFrame && trackerReady && practiceCamera.gate && !practiceCamera.manual &&
        practiceCslLive.reading?.status !== 'connecting' &&
        !practiceCamera.awaitingRetry && !practiceClip.finalizing) {
      liveCam.lastVideoTime = mediaTime;
      liveCam.lastInferTs = timestamp;
      const pose = readPracticeLandmarks(() => liveCam.poseLandmarker.detectForVideo(video, timestamp))?.[0] ?? null;
      const hands = readPracticeLandmarks(() => liveCam.gestureRecognizer.recognizeForVideo(video, timestamp)) ?? [];
      const observation = practiceCamera.gate.observe({ timestamp: mediaTime, pose, hands,
        cameraCrop: crop ? { ...crop, sourceWidth: video.videoWidth, sourceHeight: video.videoHeight } : undefined,
        aspectRatio: video.videoWidth / video.videoHeight, segmentEnd: practiceCslLive.reading?.segmentEnd });
      applyPracticeGateObservation(observation, timestamp);
    }
    if (crop && practiceCropGuideVisible(video)) {
      const left = width - (viewX + (crop.x + crop.side) * scale);
      const top = viewY + crop.y * scale;
      const size = crop.side * scale;
      context.save();
      context.strokeStyle = '#122b23';
      context.lineWidth = 6;
      context.strokeRect(left, top, size, size);
      context.strokeStyle = '#f5c451';
      context.lineWidth = 4;
      context.setLineDash([12, 8]);
      context.strokeRect(left, top, size, size);
      context.restore();
    }
    if (practiceGuideVisible(video)) {
      const guideScale = Math.min(viewHeight / height, viewWidth / (width * .64));
      context.save();
      context.translate((width - width * guideScale) / 2, (height - height * guideScale) / 2);
      context.scale(guideScale, guideScale);
      drawSilhouetteMask(context, width, height, practiceCamera.status, false, { outlineOnly: true });
      context.restore();
    }
    paintPracticeLive();
  }
  if (liveCam.stream) liveCam.raf = requestAnimationFrame(practiceCameraTick);
}

function practiceCameraCard() {
  const t = practiceLiveText();
  const liveText = CSL_LIVE_TEXT[locale];
  const labels = pt();
  const mode = isLibras() ? librasPracticeMode() : null;
  const showOpen = !liveCam.stream && liveCam.status !== 'loading_cam';
  const cameraNotice = liveCam.status === 'error' ? dt().mpDenied : liveCam.status === 'interrupted' ? t.cameraEnded : '';
  return `<section class="followalong-camera" data-practice-camera ${mode ? `data-libras-practice-mode="${mode}"` : ''}>
    <div class="cam-frame followalong-framing" data-practice-framing data-state="${practiceCamera.status}" data-guide="off">
      <canvas id="camCanvas" width="720" height="520" aria-hidden="true"></canvas>
      ${!liveCam.stream ? `<div class="cam-mp-overlay-cta">${cameraNotice ? `<p>${esc(cameraNotice)}</p>` : ''}
        ${showOpen ? `<button type="button" class="cam-mp-btn" onclick="startLiveCamera()">${esc(labels.openCamera)}</button>`
          : `<p role="status">${esc(dt().mpLoadingCam)}</p>`}</div>` : ''}
    </div>
    <p class="followalong-camera-state" data-practice-camera-status role="status">${esc(t[practiceCamera.status])}</p>
    ${isLibras() ? '' : `<p class="small" data-csl-framing-hint hidden>${esc(liveText.framing)}</p>`}
    ${isLibras() ? '' : `<div class="followalong-live-reading" data-csl-live ${liveCam.stream ? '' : 'hidden'}>
      <strong>${esc(liveText.title)}</strong>
      <p data-csl-live-message role="status">${esc(liveText.connecting)}</p>
      <output data-csl-live-words lang="zh-Hans" aria-live="polite" hidden></output>
      <button type="button" class="cam-mini-btn" data-csl-live-reconnect onclick="reconnectCslPracticeLive()" hidden>${esc(liveText.reconnect)}</button>
    </div>`}
    <div class="followalong-camera-tools">
      <button type="button" class="cam-mini-btn" data-practice-resume onclick="resumePracticeAutoCapture()" hidden>${esc(t.resume)}</button>
      <button type="button" class="cam-mini-btn" data-practice-record onclick="practiceCameraAction()" ${liveCam.stream ? '' : 'hidden'}>${esc(t.manual)}</button>
      <button type="button" class="cam-mini-btn" data-practice-file onclick="document.getElementById('practiceVideoInput').click()">${esc(t.pick)}</button>
      <input id="practiceVideoInput" type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" hidden onchange="pickPracticeVideo(this)">
    </div>
    ${practiceClip.notice ? `<p class="practice-video-error" role="status">${esc(labels[practiceClip.notice])}</p>` : ''}
    <p class="small followalong-privacy">${esc(isLibras() ? t.local : liveText.privacy)}</p>
    ${mode === 'demo' ? `<details class="followalong-demo-details"><summary>${esc(t.simulation.title)}</summary>${practiceRecognitionDemoCard(t.simulation)}</details>` : ''}
  </section>`;
}

function followAlongStep(page) {
  if (page === state.page) return;
  if (page === 'journey') return go(page);
  if (page === 'scene') return openScene(state.scene);
  if (page === 'feedback' && state.page === 'record' && practiceClip.url) return reviewFollowAlong();
  const insideLesson = ['lesson', 'viewer', 'record', 'feedback'].includes(state.page);
  if (!insideLesson) openLesson(...findNext());
  if (page === 'viewer') return openViewer();
  if (page === 'record' || page === 'feedback') return goRecord();
  if (insideLesson) {
    state.page = 'lesson';
    render();
  }
}

function followAlongTarget() {
  const lesson = currentLesson();
  const term = isLibras() ? currentLibrasTerm() : null;
  const original = term ? term.text : lesson.zh || lesson.text;
  const meaning = term ? librasTermMeaning(term) : lesson.text === original ? null : lesson.text;
  const lang = term ? 'pt-BR' : 'zh-Hans';
  return `<strong lang="${lang}">${esc(original)}</strong>${meaning ? `<span class="small">${esc(meaning)}</span>` : ''}`;
}

function followAlongLesson() {
  const t = followAlongText();
  const lesson = currentLesson();
  return lessonHeader(1) + `<div class="scroll"><div class="content detail">
    <div class="eyebrow">${esc(currentScene().title)} · ${esc(isLibras() ? t.steps[0] : lesson.object)}</div>
    <h1 class="phrase">${esc(isLibras() ? lesson.title : lesson.zh || lesson.text)}</h1>
    ${isLibras() ? librasLessonDemo() : `${lesson.text !== lesson.zh && lesson.zh ? `<p class="small sourcezh">${esc(lesson.text)}</p>` : ''}${courseMotionCard()}`}
  </div></div><div class="footer-actions"><button type="button" class="primary" data-start-followalong onclick="goRecord()">
    ${esc(isLibras() ? t.start : t.cslStart)} ${ico('arrow')}
  </button></div>`;
}

function followAlongRecord() {
  const t = followAlongText();
  const lesson = currentLesson();
  const scenario = isLibras() ? lesson.scenario : currentScene().desc;
  return lessonHeader(2) + `<div class="scroll"><div class="content">
    <div class="eyebrow">${esc(currentScene().title)} · ${esc(lesson.object)}</div>
    <h1 class="h1">${esc(isLibras() ? t.practice : t.cslPractice)}</h1>
    <section class="card followalong-task">
      <p>${esc(scenario)}</p><p>${esc(isLibras() ? t.librasPrompt : t.cslPrompt)}</p>
      <div class="followalong-target">${followAlongTarget()}</div>
      <button type="button" class="pill" data-practice-watch onclick="back()" ${state.recording || practiceClip.finalizing ? 'hidden' : ''}>${ico('eye')} ${esc(t.watch)}</button>
    </section>
    ${practiceCameraCard()}
  </div></div>`;
}

let followAlongReviewView = 'split';

function setFollowAlongReviewView(mode) {
  if (!['split', 'recording', 'demo'].includes(mode)) return;
  followAlongReviewView = mode;
  const review = app.querySelector?.('.followalong-review');
  if (review) review.dataset.reviewView = mode;
  for (const button of app.querySelectorAll?.('[data-review-view-option]') || []) {
    const active = button.dataset.reviewViewOption === mode;
    button.setAttribute('aria-pressed', String(active));
    button.classList.toggle('active', active);
  }
}

function reviewFollowAlong() {
  if (state.page !== 'record' || !practiceClip.url || state.recording || practiceClip.finalizing) return;
  stopLiveCamera();
  followAlongReviewView = 'split';
  state.page = 'feedback';
  practiceAnalysis.status = 'loading';
  render();
  if (practiceAnalysis.liveTake) showCslPracticeLiveResult(practiceAnalysis.liveTake);
  else analyzePracticeRecording();
}

async function showCslPracticeLiveResult(take) {
  const result = await take.promise;
  if (practiceAnalysis.liveTake !== take || state.page !== 'feedback') return;
  practiceAnalysis.result = result?.pose ? result : null;
  practiceAnalysis.status = ['recognized', 'no_candidate', 'no_frames_sent', 'no_frames_processed', 'pose_unavailable', 'no_window']
    .includes(result?.status) ? result.status : 'live_unavailable';
  if (result?.pose) console.info('[SignBridge CSL recognition]', {
    status: result.status, framesSent: result.frames_sent, framesProcessed: result.frames_analyzed,
    framesWithPose: result.frames_with_pose, sessionWindows: result.windows_analyzed });
  paintPracticeAnalysis();
}

function disposePracticePose() {
  practiceAnalysis.disposePose?.();
  practiceAnalysis.disposePose = null;
}

function disposeFollowAlongReview() {
  practicePlayerObserver?.disconnect();
  practicePlayerObserver = null;
  disposePracticePose();
}

function resetPracticeAnalysis() {
  practiceAnalysis.controller?.abort();
  cancelCslPracticeTake();
  disposeFollowAlongReview();
  Object.assign(practiceAnalysis, { status: null, result: null, controller: null, captureInterrupted: false });
}

async function analyzePracticeRecording() {
  if (state.page !== 'feedback' || !practiceClip.file || practiceAnalysis.controller || practiceAnalysis.liveTake) return;
  const controller = new AbortController();
  Object.assign(practiceAnalysis, { status: 'loading', controller, result: null });
  paintPracticeAnalysis();
  const route = isLibras() ? 'libras' : 'csl';
  const suffix = isLibras() && librasPracticeMode() === 'demo' ? '?landmarks_only=1' : '';
  const recording = practiceClip.file;
  const extension = recording.name.split('.').at(-1)?.toLowerCase();
  const contentType = /^(video\/(mp4|webm|quicktime))(;|$)/i.test(recording.type) ? recording.type :
    ({ mp4: 'video/mp4', webm: 'video/webm', mov: 'video/quicktime' })[extension] || 'application/octet-stream';
  const timeout = setTimeout(() => controller.abort('timeout'), route === 'libras' ? 50_000 : 80_000);
  try {
    const reply = await fetch(`/local/practice/${route}${suffix}`, { method: 'POST', body: recording,
      headers: { 'Content-Type': contentType }, signal: controller.signal });
    const payload = await reply.json().catch(() => null);
    const result = reply.ok || (route === 'libras' && payload?.model_comparison) ? payload : null;
    if (practiceAnalysis.controller !== controller) return;
    practiceAnalysis.result = result;
    practiceAnalysis.status = ['recognized', 'no_candidate', 'unsupported'].includes(result?.status) ? result.status :
      [409, 429].includes(reply.status) || payload?.status === 'busy' ? 'busy' :
        [413, 415, 422].includes(reply.status) ? 'invalid' : reply.status === 504 ? 'timeout' : 'unavailable';
  } catch {
    if (practiceAnalysis.controller !== controller) return;
    practiceAnalysis.status = controller.signal.reason === 'timeout' ? 'timeout' : 'unavailable';
  } finally {
    clearTimeout(timeout);
    if (practiceAnalysis.controller === controller) {
      practiceAnalysis.controller = null;
      paintPracticeAnalysis();
    }
  }
}

function practiceWordItem(word, status = null) {
  const t = practiceAnalysisText();
  const statusAttr = status ? ` data-match-status="${status}"` : '';
  const label = status ? CSL_COMPARISON_TEXT[locale][status] : '';
  const content = `<span>${esc(word.text)}</span>`;
  const badge = label ? `<small>${esc(label)}</small>` : '';
  if (!Number.isFinite(word.start)) return `<li><span${statusAttr}>${content}${badge}</span></li>`;
  const tenths = Math.floor(word.start * 10);
  const time = `${fmtTime(tenths / 10)}.${tenths % 10}`;
  return `<li><button type="button" data-practice-seek="${word.start}"${statusAttr} aria-label="${esc([t.seek(word.text, time), label].filter(Boolean).join(' · '))}">
    ${content}<time>${esc(time)}</time>${badge}</button></li>`;
}

function renderCslPracticeComparison(reference, words, alignment, interrupted = false) {
  const t = CSL_COMPARISON_TEXT[locale];
  const repeats = new Set(reference.filter((_, index) => alignment?.reference[index].status === 'ambiguous'));
  const repeatNotes = [...repeats].flatMap(word => {
    const total = reference.filter(value => value === word).length;
    const count = words.filter(value => value.text === word).length;
    return count > 0 && count !== total ? [t.repeat(word, count, total)] : [];
  });
  return `<div class="followalong-analysis-results csl-practice-comparison" data-csl-comparison>
    <div><p>${esc(t.reference)}</p><ol lang="zh-Hans">${reference.map((word, index) => {
      const status = alignment?.reference[index].status ?? 'pending';
      const label = t[status];
      return `<li><button type="button" data-csl-reference-index="${index}" data-match-status="${status}" aria-label="${esc([t.segment(word, index + 1), label].filter(Boolean).join(' · '))}">
        <span>${esc(word)}</span>${label ? `<small>${esc(label)}</small>` : ''}</button></li>`;
    }).join('')}</ol></div>
    ${words.length ? `<div><p>${esc(t.output)}</p><ol lang="zh-Hans">${words.map((word, index) =>
      practiceWordItem(word, alignment?.words[index].status)).join('')}</ol></div>` : ''}
    ${alignment && words.length && !interrupted ? `<p class="small csl-comparison-note">${esc(alignment.complete ? t.match : t.difference)}</p>` : ''}
    ${repeatNotes.map(note => `<p class="small csl-comparison-note">${esc(note)}</p>`).join('')}
  </div>`;
}

function renderLibrasPracticeComparison(comparison) {
  const t = LIBRAS_MODEL_TEXT[locale];
  const analysis = practiceAnalysisText();
  const models = [['slrt', 'EQT44 SLRT'], ['random_forest', t.random_forest]].map(([key, label]) => {
    const model = comparison[key];
    const words = model?.status === 'recognized' && Array.isArray(model.words)
      ? model.words.filter(word => typeof word?.text === 'string' && word.text.trim())
      : [];
    const status = ['recognized', 'no_candidate', 'uncertain'].includes(model?.status)
      ? t.no_candidate : t[model?.status] ?? t.unavailable;
    return { key, label, id: model?.model_id, words, status };
  });
  const timed = models.some(model => model.words.some(word => Number.isFinite(word.start)));
  return `<div class="followalong-analysis-results libras-model-comparison" role="group" aria-label="${esc(t.title)}">
    <div class="libras-model-grid">${models.map(({ key, label, id, words, status }) =>
      `<section class="libras-model-result" data-libras-model="${key}" aria-labelledby="libras-model-${key}">
        <h3 id="libras-model-${key}">${esc(label)}</h3>
        ${typeof id === 'string' && id ? `<p class="libras-model-id">${esc(id)}</p>` : ''}
        ${words.length ? `<ol lang="pt-BR">${words.map(word => practiceWordItem(word)).join('')}</ol>`
          : `<p class="libras-model-status">${esc(status)}</p>`}
      </section>`
    ).join('')}</div>
    ${timed ? `<p class="small">${esc(analysis.note)}</p>` : ''}
  </div>`;
}

function librasPracticePoseSource(pose) {
  if (pose?.layout === 'coco-wholebody-slrt-63') return 'RTMPose';
  if (pose?.layout === 'mediapipe-holistic-75') return 'MediaPipe Holistic';
  return '';
}

function practicePoseLabel() {
  const label = practiceAnalysisText().landmarks;
  const source = isLibras() ? librasPracticePoseSource(practiceAnalysis.result?.pose) : '';
  return source ? `${label} · ${source}` : label;
}

function practiceAnalysisBody() {
  const t = practiceAnalysisText();
  const { status, result } = practiceAnalysis;
  const words = result?.words || [];
  const frames = result?.pose?.frames || [];
  const observed = frames.filter(frame => frame.points?.some(Boolean)).length;
  const libras = isLibras();
  const model = courseText()[libras ? 'libras' : 'csl'];
  const modelComparison = libras && result?.model_comparison;
  const source = modelComparison ? librasPracticePoseSource(result.pose) : model;
  const timed = words.some(word => Number.isFinite(word.start));
  const cslReference = libras ? [] : cslPracticeReference();
  const interrupted = !libras && (practiceAnalysis.captureInterrupted || result?.interrupted === true);
  const liveText = CSL_LIVE_TEXT[locale];
  const notice = status === 'live_unavailable' ? liveText.noResult :
    status === 'loading' && practiceAnalysis.liveTake ? liveText.finishing :
    status === 'no_candidate' && !libras ? liveText.no_candidate :
    status === 'unavailable' && modelComparison ? LIBRAS_MODEL_TEXT[locale].retryUnavailable : t[status];
  const noTrack = result && !observed && !['no_candidate', 'no_frames_sent', 'no_frames_processed', 'pose_unavailable'].includes(status)
    && (!modelComparison || result.pose || status === 'recognized');
  const comparison = !libras ? renderCslPracticeComparison(cslReference, words, result && alignCslReview?.(cslReference, words), interrupted)
    : modelComparison ? renderLibrasPracticeComparison(modelComparison)
    : words.length ? `<div class="followalong-analysis-results"><p>${esc(t.candidate)}</p>
        <ol lang="pt-BR">${words.map(word => practiceWordItem(word)).join('')}</ol>
        ${timed ? `<p class="small">${esc(t.note)}</p>` : ''}</div>` : '';
  return `${result && (source || frames.length) ? `<div class="followalong-analysis-source">
      ${source ? `<span>${esc(source)}</span>` : ''}<span>${esc(t.frames(observed, frames.length))}</span></div>` : ''}
    ${interrupted ? `<p class="followalong-analysis-status" data-practice-interrupted role="status">${esc(t.interrupted)}</p>` : ''}
    ${comparison}
    ${notice ? `<p class="followalong-analysis-status" role="status">${esc(notice)}</p>` : ''}
    ${noTrack ? `<p class="small">${esc(t.noTrack)}</p>` : ''}
    ${['unavailable', 'busy', 'timeout'].includes(status) ? `<button type="button" class="cam-mini-btn" onclick="analyzePracticeRecording()">${esc(t.retry)}</button>` : ''}`;
}

function practiceReferenceAvailability() {
  const player = app.querySelector('[data-csl-player]');
  const enabled = ['ready', 'loading'].includes(player?.dataset.state);
  for (const button of app.querySelectorAll('[data-csl-reference-index]')) button.disabled = !enabled;
}

function paintPracticeAnalysis() {
  const region = app.querySelector('[data-practice-analysis-body]');
  if (!region) return;
  region.innerHTML = practiceAnalysisBody();
  const video = app.querySelector('.followalong-video');
  for (const button of region.querySelectorAll('[data-practice-seek]')) {
    button.addEventListener('click', () => {
      if (followAlongReviewView === 'demo') setFollowAlongReviewView('split');
      const time = Number(button.dataset.practiceSeek);
      video.pause();
      video.currentTime = Number.isFinite(video.duration) ? Math.min(time, video.duration) : time;
      if (!isLibras()) video.scrollIntoView({ block: 'nearest' });
    });
  }
  for (const button of region.querySelectorAll('[data-csl-reference-index]')) {
    button.addEventListener('click', () => {
      const player = app.querySelector('[data-csl-player]');
      if (!player) return;
      if (followAlongReviewView === 'recording') setFollowAlongReviewView('split');
      const index = Number(button.dataset.cslReferenceIndex);
      if (player.dataset.state === 'ready') {
        player.dispatchEvent(new CustomEvent('select-csl-segment', { detail: { index } }));
      } else if (player.dataset.state === 'loading') {
        player.dataset.cslPendingSegment = String(index);
      } else {
        return;
      }
      player.querySelector('[data-stage]')?.scrollIntoView({ block: 'nearest' });
    });
  }
  if (!isLibras()) practiceReferenceAvailability();
  disposePracticePose();
  const control = app.querySelector('[data-practice-pose-control]');
  const toggle = control.querySelector('input');
  const canvas = app.querySelector('[data-practice-pose]');
  const pose = practiceAnalysis.result?.pose;
  const show = Boolean(practicePoseModule?.practicePointGroups(pose?.layout).length &&
    pose?.frames?.some(frame => frame.points?.some(Boolean)));
  control.hidden = !show;
  if (show) practiceAnalysis.disposePose = practicePoseModule.mountPracticePose(video, canvas, toggle, pose);
  else canvas.hidden = true;
  const legend = app.querySelector('[data-practice-pose-label]');
  legend.textContent = practicePoseLabel();
}

function followAlongReview() {
  const t = followAlongText();
  const analysis = practiceAnalysisText();
  const media = pt();
  const csl = !isLibras();
  const analysisPanel = practiceClip.url ? `<section class="followalong-analysis" aria-labelledby="practiceAnalysisTitle">
      <h2 id="practiceAnalysisTitle">${esc(analysis.title)}</h2><div data-practice-analysis-body aria-live="polite">${practiceAnalysisBody()}</div>
    </section>` : '';
  const cue = `<p class="followalong-cue">${esc(t.cue)}</p>`;
  const viewSwitch = practiceClip.url ? `<div class="seg followalong-view-switch" role="group" aria-label="${esc(t.reviewView)}" data-review-view-switch>
    ${[['split', t.viewSplit], ['recording', t.viewRecording], ['demo', t.viewDemo]].map(([mode, label]) =>
      `<button type="button" class="${followAlongReviewView === mode ? 'active' : ''}" aria-pressed="${followAlongReviewView === mode}" data-review-view-option="${mode}" onclick="setFollowAlongReviewView('${mode}')">${esc(label)}</button>`
    ).join('')}
  </div>` : '';
  return lessonHeader(3) + `<div class="scroll"><div class="content followalong-review-content${csl ? ' followalong-review-content--csl' : ''}">
    <div class="eyebrow">${esc(currentScene().title)} · ${esc(t.steps[2])}</div>
    <h1 class="h1">${esc(t.review)}</h1><div class="followalong-target">${followAlongTarget()}</div>
    ${csl ? '' : cue + analysisPanel}
    ${viewSwitch}
    <div class="followalong-review${csl ? ' followalong-review--csl' : ''}"${practiceClip.url ? ` data-review-view="${esc(followAlongReviewView)}"` : ''}>
      <section class="followalong-pane followalong-recording"><h2>${esc(t.recording)}</h2>
        ${practiceClip.url ? `<div class="followalong-video-box">
          <video class="followalong-video" src="${esc(practiceClip.url)}" controls playsinline preload="metadata" aria-label="${esc(t.recording)}"></video>
          <canvas data-practice-pose aria-hidden="true" hidden></canvas>
          </div>
          <p class="practice-video-error" data-followalong-error role="status" hidden>${esc(media.unavailableClip)}</p>
          <div class="followalong-controls"><label>${esc(t.playbackSpeed)}
            <select class="locale-select" data-followalong-speed>
              <option value="1">1×</option><option value="0.75">0.75×</option><option value="0.5">0.5×</option>
            </select>
          </label><label data-practice-pose-control hidden><input type="checkbox" checked><span data-practice-pose-label>${esc(practicePoseLabel())}</span></label></div>`
          : `<p class="small">${esc(t.needsClip)}</p>`}
      </section>
      ${csl ? analysisPanel : ''}
      <section class="followalong-pane followalong-demonstration"><h2>${esc(t.demo)}</h2>${courseMotionCard()}${csl ? cue : ''}</section>
    </div>
  </div></div><div class="footer-actions fb-pills${csl ? ' followalong-review-actions' : ''}">
    <button type="button" class="pill-retry" data-followalong-retry onclick="goRecord()">${esc(csl ? t.cslRetake : t.retake)}</button>
    <button type="button" class="pill-next" data-followalong-complete onclick="finishFollowAlong()" disabled>${esc(t.finish)}</button>
  </div>`;
}

function setupFollowAlongReview() {
  const video = app.querySelector('.followalong-video');
  if (!video) return;
  const complete = app.querySelector('[data-followalong-complete]');
  const speed = app.querySelector('[data-followalong-speed]');
  const errorMessage = app.querySelector('[data-followalong-error]');
  function updateMediaState() {
    const ready = video.readyState >= HTMLMediaElement.HAVE_METADATA && !video.error;
    complete.disabled = speed.disabled = !ready;
    errorMessage.hidden = !video.error;
  }
  video.addEventListener('loadedmetadata', updateMediaState);
  video.addEventListener('error', updateMediaState);
  speed.addEventListener('change', () => { video.playbackRate = Number(speed.value); });
  updateMediaState();
  const player = app.querySelector('[data-csl-player]');
  if (player) {
    practicePlayerObserver = new MutationObserver(practiceReferenceAvailability);
    practicePlayerObserver.observe(player, { attributes: true, attributeFilter: ['data-state'] });
  }
  paintPracticeAnalysis();
  if (!practicePoseModule) import('./followalong-analysis.mjs').then(module => {
    practicePoseModule = module;
    paintPracticeAnalysis();
  }).catch(() => {});
  if (!isLibras() && !alignCslReview) import('./csl-practice-alignment.mjs').then(({ alignCslPractice }) => {
    alignCslReview = alignCslPractice;
    if (!isLibras() && practiceAnalysis.result) paintPracticeAnalysis();
  }).catch(() => {});
}

function finishFollowAlong() {
  const button = app.querySelector('[data-followalong-complete]');
  if (state.page !== 'feedback' || !button || button.disabled) return;
  if (!completed(state.scene, state.lesson)) {
    state.completed.push(key());
    persist();
  }
  if (state.returnPage === 'scene') returnToScene();
  else go(state.returnPage || 'journey');
  toast(followAlongText().done);
}
