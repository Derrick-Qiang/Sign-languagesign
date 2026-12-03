const BILINGUAL = globalThis.SIGNBRIDGE_COURSES;
const COURSE_STORAGE = 'signbridge-learning-track-v1';
const PROGRESS_STORAGE = { csl: 'signbridge-8chapters-v1', libras: 'signbridge-libras-world-v1' };
const COURSE_LANGUAGES = ['zh-CN', 'en', 'pt-BR'];
const onLoopbackPreview = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);

const COURSE_TEXT = {
  'zh-CN': {
    settings:'课程与示范', csl:'中国手语 CSL', libras:'巴西手语 Libras', select:'选择课程',
    human:'真人视频', humanPolicy:'开启后可观看真人示范视频（当前支持 Libras）。',
    videoIdle:'真人视频已关闭。', videoLoading:'正在检查本机视频…', videoMissing:'未找到可用的真人参考视频。',
    videoReady:'真人参考视频', videoError:'参考视频暂时无法播放。', source:'来源', reference:'手语参考视频',
    sceneTap:count=>`点击白色热点，探索 ${count} 个关卡，每关学习一组相关词。`, label:'词项标签',
    courseSource:'日常实用巴西手语词汇', gloss:'手语词序',
    libraryTitle:'想学哪个词？', librarySearch:'搜索葡语、中文或场景', libraryTerms:'场景关卡', libraryIndex:'词汇索引',
    libraryDemo:'演示词汇', practiceMode:{demo:'观看示范后录制动作，回看对比练习。', recognition:'支持录制跟练与实时分析。'},
    wordCount:count=>`${count} 个词`, lessonCount:count=>`${count} 个关卡`, emptySearch:'没有匹配的关卡或词汇。',
    prototypeTitle:'课程简介', prototypeNote:(scenes,lessons,terms)=>`${scenes} 个互动场景 · ${lessons} 个关卡 · ${terms} 个常用词。`,
    stepCopy:{lesson:['词项教学','词义、使用情境与动作示范'], viewer:['3D 动作解析','多角度观察手语动作'], record:['跟练','录制或选择短片'], feedback:['练习反馈','回看自己的练习']},
    useCase:'什么时候用', watchFor:'观察重点', noTermVideo:'这个词可观看 3D 动作示范。',
    asset:'中国手语 3D 示范',
    motionTitle:'3D 动作演示', motionNote:'按手语词序演示，可点击下方词卡分段查看。',
    otherAvatar:'Libras 3D 示范', otherMotion:'该词条暂无 3D 动作示范。',
    onlineMotion:{note:'VLibras 词典示范', ready:'动作已就绪', starting:'正在加载动作…', playing:'正在播放',
      complete:'播放完成', stopped:'播放已停止', stop:'停止', retry:'重新加载', progress:'动作进度',
      framing:'取景', full:'标准', hands:'双手放大', leftHand:'跟随左手', rightHand:'跟随右手', face:'脸部放大', rotate:'拖动画面可旋转视角。',
      reset:'恢复取景',
      related:'当前展示相近词条的手语动作。',
      error:'3D 示范暂时无法加载，请检查网络后重试。', noProgress:'动作加载无响应，请重新播放。'},
    motionLoading:'正在加载 3D 动作…', motionError:'3D 动作暂时无法加载，可先查看下方词序。',
    useServer:'请通过本地服务打开以加载 3D 示范。', play:'播放', pause:'暂停', speed:'播放速度', normalSpeed:'正常', slowSpeed:'慢速', slowerSpeed:'更慢',
    position:'动作时间轴', angle:'角度', front:'正面', left:'左斜侧', right:'右斜侧', resetView:'恢复默认视角', viewOptions:'视角与取景',
    fullSentence:'整句', adjacentPair:'连练相邻两段', glossSegment:(word, index)=>`${word}，第 ${index} 段`,
    motionOpen:'打开 3D 动作演示',
    back:'返回', complete:'完成本次练习', recognized:'识别词项', recognitionOnline:'巴西手语识别已连接',
    simulatedRehearsal:'演示完成，打开摄像头或选择短片即可录制回看。',
    feedbackPreview:'完成一次录制或选择短片后，可在这里回看。', noLocalClip:'暂无可回看的片段。',
    scenesCount:'学习场景', lessons:'场景关卡', terms:'课程词汇', referenceCount:'真人参考视频',
  },
  en: {
    settings:'Courses and media', csl:'Chinese Sign Language', libras:'Brazilian Sign Language', select:'Choose a course',
    human:'Human videos', humanPolicy:'Show human reference videos when available (currently Libras).',
    videoIdle:'Human videos are off.', videoLoading:'Checking local clips…', videoMissing:'No reference videos available.',
    videoReady:'Reference video', videoError:'The reference video could not play.', source:'Source', reference:'Signing reference',
    sceneTap:count=>`Tap a white hotspot to open one of ${count} lessons. Each lesson teaches a group of related words.`, label:'Vocabulary label',
    courseSource:'Everyday Brazilian Sign Language vocabulary', gloss:'Sign sequence',
    libraryTitle:'What would you like to learn?', librarySearch:'Search Portuguese, meaning or scene', libraryTerms:'Scene lessons', libraryIndex:'Vocabulary index',
    libraryDemo:'Demo words', practiceMode:{demo:'Watch the sign, then record yourself to compare.', recognition:'Supports recording and practice analysis.'},
    wordCount:count=>`${count} words`, lessonCount:count=>`${count} lessons`, emptySearch:'No matching lessons or words.',
    prototypeTitle:'Course overview', prototypeNote:(scenes,lessons,terms)=>`${scenes} interactive scenes · ${lessons} lessons · ${terms} words.`,
    stepCopy:{lesson:['Vocabulary lesson','Meanings, situations and sign demonstrations'], viewer:['3D motion view','Inspect signs from multiple angles'], record:['Practice','Record or choose a clip'], feedback:['Practice feedback','Replay your practice']},
    useCase:'When to use it', watchFor:'What to watch for', noTermVideo:'A 3D demonstration is available for this sign.',
    asset:'CSL 3D avatar',
    motionTitle:'3D sign preview', motionNote:'Shown in sign order; tap a word below to replay a segment.',
    otherAvatar:'Libras 3D avatar', otherMotion:'3D demonstration is not yet available for this word.',
    onlineMotion:{note:'VLibras dictionary', ready:'Ready to play', starting:'Loading sign…', playing:'Playing',
      complete:'Playback complete', stopped:'Playback stopped', stop:'Stop', retry:'Reload avatar', progress:'Sign progress',
      framing:'Framing', full:'Standard', hands:'Both hands', leftHand:'Follow left hand', rightHand:'Follow right hand', face:'Face close-up', rotate:'Drag to rotate the view.',
      reset:'Reset framing',
      related:'Showing a closely related sign from the dictionary.',
      error:'Avatar could not load. Check your connection and try again.', noProgress:'The sign did not respond. Try playing it again.'},
    motionLoading:'Loading 3D motion…', motionError:'The 3D motion could not load. You can still view the sign sequence below.',
    useServer:'Open from the local server to load the 3D avatar.', play:'Play', pause:'Pause', speed:'Playback speed', normalSpeed:'Normal', slowSpeed:'Slow', slowerSpeed:'Slower',
    position:'Motion timeline', angle:'Angle', front:'Front', left:'Left oblique', right:'Right oblique', resetView:'Reset view', viewOptions:'Angle & framing',
    fullSentence:'Full sentence', adjacentPair:'Practice two signs', glossSegment:(word, index)=>`${word}, segment ${index}`,
    motionOpen:'Open 3D sign preview',
    back:'Back', complete:'Finish this practice', recognized:'Recognized term', recognitionOnline:'Libras recognition connected',
    simulatedRehearsal:'Demo complete. Open the camera or choose a clip to replay.',
    feedbackPreview:'Record or choose a clip to replay it here.', noLocalClip:'There is no clip to replay yet.',
    scenesCount:'Scenes', lessons:'Scene lessons', terms:'Course vocabulary', referenceCount:'Reference videos',
  },
  'pt-BR': {
    settings:'Cursos e demonstrações', csl:'Língua de Sinais Chinesa', libras:'Língua Brasileira de Sinais', select:'Escolha um curso',
    human:'Vídeos de sinalizantes', humanPolicy:'Exibe vídeos de sinalizantes quando disponíveis (atualmente Libras).',
    videoIdle:'Os vídeos estão desativados.', videoLoading:'Verificando os vídeos locais…', videoMissing:'Nenhum vídeo de referência disponível.',
    videoReady:'Vídeo de referência', videoError:'O vídeo não pôde ser reproduzido.', source:'Fonte', reference:'Referência do sinal',
    sceneTap:count=>`Toque nos pontos brancos para abrir uma das ${count} lições. Cada lição ensina um grupo de termos relacionados.`, label:'Rótulo do termo',
    courseSource:'Vocabulário cotidiano em Libras', gloss:'Ordem dos sinais',
    libraryTitle:'O que você quer aprender?', librarySearch:'Buscar termo, significado ou cenário', libraryTerms:'Lições por cenário', libraryIndex:'Índice de vocabulário',
    libraryDemo:'Demonstrações', practiceMode:{demo:'Observe o sinal e grave sua prática para comparar.', recognition:'Suporta gravação e análise da prática.'},
    wordCount:count=>`${count} termos`, lessonCount:count=>`${count} lições`, emptySearch:'Nenhuma lição ou termo correspondente.',
    prototypeTitle:'Sobre o curso', prototypeNote:(scenes,lessons,terms)=>`${scenes} cenários interativos · ${lessons} lições · ${terms} termos.`,
    stepCopy:{lesson:['Lição de vocabulário','Significados, situações e demonstrações de sinais'], viewer:['Análise 3D','Observe os sinais de vários ângulos'], record:['Prática','Grave ou escolha um vídeo'], feedback:['Feedback da prática','Reveja a sua prática']},
    useCase:'Quando usar', watchFor:'O que observar', noTermVideo:'Há uma demonstração em 3D para este sinal.',
    asset:'Avatar 3D de CSL',
    motionTitle:'Demonstração 3D', motionNote:'Mostrado na ordem dos sinais; toque em um termo abaixo para rever.',
    otherAvatar:'Avatar 3D de Libras', otherMotion:'Demonstração 3D ainda não disponível para este termo.',
    onlineMotion:{note:'Dicionário VLibras', ready:'Pronto para reproduzir', starting:'Carregando o sinal…', playing:'Em reprodução',
      complete:'Reprodução concluída', stopped:'Reprodução interrompida', stop:'Parar', retry:'Recarregar avatar', progress:'Progresso do sinal',
      framing:'Enquadramento', full:'Padrão', hands:'Ampliar mãos', leftHand:'Seguir mão esquerda', rightHand:'Seguir mão direita', face:'Ampliar rosto', rotate:'Arraste para girar a vista.',
      reset:'Restaurar enquadramento',
      related:'Mostrando um sinal relacionado do dicionário.',
      error:'Não foi possível carregar o avatar. Verifique a conexão e tente novamente.', noProgress:'O sinal não respondeu. Tente reproduzi-lo novamente.'},
    motionLoading:'Carregando movimento 3D…', motionError:'Não foi possível carregar o movimento 3D. A sequência de sinais continua disponível.',
    useServer:'Abra pelo servidor local para carregar o avatar 3D.', play:'Reproduzir', pause:'Pausar', speed:'Velocidade', normalSpeed:'Normal', slowSpeed:'Lento', slowerSpeed:'Mais lento',
    position:'Linha do tempo', angle:'Ângulo', front:'Frente', left:'Diagonal esquerda', right:'Diagonal direita', resetView:'Restaurar vista', viewOptions:'Ângulo e enquadramento',
    fullSentence:'Frase inteira', adjacentPair:'Praticar dois sinais', glossSegment:(word, index)=>`${word}, trecho ${index}`,
    motionOpen:'Abrir demonstração 3D',
    back:'Voltar', complete:'Concluir esta prática', recognized:'Termo reconhecido', recognitionOnline:'Reconhecimento de Libras conectado',
    simulatedRehearsal:'Demonstração concluída. Abra a câmera ou escolha um vídeo para rever.',
    feedbackPreview:'Grave ou escolha um vídeo para revê-lo aqui.', noLocalClip:'Ainda não há vídeo para rever.',
    scenesCount:'Cenários', lessons:'Lições por cenário', terms:'Vocabulário do curso', referenceCount:'Vídeos de referência',
  },
};

function readCourseSetting(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; }
  catch { return fallback; }
}

function saveCourseSetting(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); }
  catch {}
}

let learningCourse = readCourseSetting(COURSE_STORAGE, 'csl') === 'libras' ? 'libras' : 'csl';
let localReferenceVideos = false;
let localReferenceState = 'idle';
let localReferenceIds = new Set();
let localReferenceRequest = null;
const failedReferences = new Set();
let releaseCourseViewer = null;
let librasTermIndex = 0;
const courseText = () => COURSE_TEXT[locale];
const isLibras = () => learningCourse === 'libras';
const courseName = () => isLibras() ? 'Libras' : 'CSL';
const courseDataset = () => isLibras() ? courseText().courseSource : {
  'zh-CN':'日常实用中国手语表达',
  'en':'Everyday Chinese Sign Language expressions',
  'pt-BR':'Expressões cotidianas em Língua de Sinais Chinesa',
}[locale];
const foldCourseSearch = value => value.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
const librasTermCount = () => SCENES.reduce((sum, scene) => sum + scene.lessons.reduce((n, lesson) => n + lesson.terms.length, 0), 0);

function courseSidebarNote() {
  const t = courseText();
  const note = isLibras() ? t.prototypeNote(SCENES.length, total, librasTermCount()) : followAlongText().overview(SCENES.length, total);
  return `<b>${esc(t.prototypeTitle)}</b><br>${esc(note)}`;
}

function courseStepCopy(title, description, page) {
  if (page === 'lesson') return [followAlongText().steps[0], courseText().motionTitle];
  if (page === 'record') return [followAlongText().steps[1], courseText().stepCopy.record[1]];
  if (page === 'feedback') return [followAlongText().steps[2], courseText().stepCopy.feedback[1]];
  return isLibras() ? courseText().stepCopy[page] ?? [title, description] : [title, description];
}

function getLibrasScenes(lang) {
  const localeIndex = COURSE_LANGUAGES.indexOf(lang);
  return BILINGUAL.world.map(chapter => {
    const [title, category, desc] = chapter.labels[lang];
    return {
      id: chapter.id, title, category, desc, bg: chapter.bg, image: chapter.image,
      art: `<span class="chapter-art" style="background-image:url('${esc(chapter.image)}')" role="img" aria-label="${esc(title)}"></span>`,
      lessons: chapter.lessons.map(lesson => ({
        ...lesson, object: lesson.names[localeIndex], title: lesson.titles?.[localeIndex] ?? lesson.text,
        scenario: lesson.scenarios?.[localeIndex], observation: lesson.observations?.[localeIndex],
        terms: (lesson.terms ?? [lesson]).map(term => ({ ...term, clue: term.clues[localeIndex] })),
      })),
    };
  });
}

function courseSceneImage(scene) {
  return isLibras() ? SCENES[scene].image : SCENE_IMAGES[scene];
}

function courseHotspotImage(scene, lesson) {
  return isLibras() ? SCENES[scene].lessons[lesson].thumbnail : HOTSPOT_THUMBS[scene][lesson];
}

function librasPracticeMode(term = currentLibrasTerm()) {
  return term.referenceId == null ? 'demo' : 'recognition';
}

function librasLibraryDemoTab() {
  const active = state.lib === 'demo';
  return `<button type="button" class="${active ? 'active' : ''}" aria-pressed="${active}"
    data-libras-library-mode="demo" onclick="state.lib='demo';render()">${esc(courseText().libraryDemo)}</button>`;
}

function updateLibrasLibrary() {
  const t = courseText();
  const query = foldCourseSearch(state.query);
  const demoOnly = state.lib === 'demo';
  const wordList = demoOnly || state.lib === 'words';
  document.getElementById('qClear')?.classList.toggle('hide', !state.query);
  const rows = [];
  SCENES.forEach((scene, s) => {
    if (state.filter !== 'all' && state.filter !== scene.id) return;
    scene.lessons.forEach((lesson, l) => {
      const context = [lesson.title, lesson.object, scene.title, scene.category].join(' ');
      const groupMatch = foldCourseSearch(context).includes(query);
      const matching = lesson.terms.flatMap((term, index) => {
        if (demoOnly && librasPracticeMode(term) !== 'demo') return [];
        const matchesTerm = foldCourseSearch([term.text, term.zh, term.en, term.vlibrasGloss].join(' ')).includes(query);
        return groupMatch || matchesTerm ? [index] : [];
      });
      (wordList ? matching : matching.slice(0, 1)).forEach(index => {
        const term = lesson.terms[index];
        const title = wordList ? term.text : lesson.title;
        const subtitle = wordList ? [librasTermMeaning(term), lesson.title].filter(Boolean).join(' · ')
          : lesson.terms.map(entry => entry.text).join(' · ');
        rows.push({ title, html: `<button type="button" class="library-row" onclick="openLesson(${s},${l},'library',${index})">
          <span class="thumb">${scene.art}</span><span class="grow"><b>${esc(title)}</b><span class="small">${esc(subtitle)}</span></span>${ico('right')}</button>` });
      });
    });
  });
  if (wordList) rows.sort((first, second) => first.title.localeCompare(second.title, 'pt-BR'));
  const count = wordList ? t.wordCount(rows.length) : t.lessonCount(rows.length);
  document.getElementById('libresults').innerHTML = `<div class="sectiontitle"><span>${esc(count)}</span></div>` +
    (rows.length ? rows.map(row => row.html).join('') : `<div class="empty">${esc(t.emptySearch)}</div>`);
}

function loadCourseProgress() {
  const stored = readCourseSetting(PROGRESS_STORAGE[learningCourse], null);
  if (stored) {
    state.saved = Array.isArray(stored.saved) ? stored.saved : [];
    state.completed = Array.isArray(stored.completed) ? stored.completed : [];
    return;
  }
  state.saved = [];
  state.completed = [];
  if (!isLibras()) return;
  const practiced = readCourseSetting('signbridge-libras-v1', []);
  if (!Array.isArray(practiced)) return;
  for (const chapter of SCENES) {
    chapter.lessons.forEach((lesson, index) => {
      if (lesson.referenceId !== null && practiced.includes(lesson.referenceId)) state.completed.push(chapter.id + ':' + index);
    });
  }
}

function saveCourseProgress() {
  saveCourseSetting(PROGRESS_STORAGE[learningCourse], { saved: state.saved, completed: state.completed });
}

function courseSwitchButton() {
  return `<button class="language" type="button" aria-haspopup="dialog" aria-label="${esc(courseText().settings)}"
    onclick="language()"><span class="flag">${isLibras() ? '🇧🇷' : '🇨🇳'}</span><span class="course-switch-name">${courseName()}</span>${ico('down')}</button>`;
}

function openLearningSettings(returnFocus = false) {
  activeSheet = { type: 'signLanguage' };
  const t = courseText();
  const status = { idle: t.videoIdle, loading: t.videoLoading, available: t.videoReady, unavailable: t.videoMissing };
  openSheet(`<h2 class="h2">${esc(t.settings)}</h2><p class="sub">${esc(t.select)}</p>
    ${['csl', 'libras'].map(id => `<button type="button" class="card course-option" data-course-option="${id}"
      aria-pressed="${id === learningCourse}" onclick="selectLearningCourse('${id}')">
      <span aria-hidden="true">${id === 'csl' ? '🇨🇳' : '🇧🇷'}</span><b>${esc(t[id])}</b>
      ${id === learningCourse ? ico('check') : ico('right')}</button>`).join('')}
    <div class="card course-media-setting"><label for="reference-video-toggle"><b>${esc(t.human)}</b>
      <input id="reference-video-toggle" type="checkbox" role="switch" ${localReferenceVideos ? 'checked' : ''}
        onchange="setLocalReferenceVideos(this.checked)"></label>
      <p class="small">${esc(t.humanPolicy)}</p><p class="small" role="status">${esc(status[localReferenceState])}</p>
    </div>`);
  if (returnFocus) document.getElementById('reference-video-toggle')?.focus({ preventScroll: true });
}

function selectLearningCourse(next) {
  if (!Object.hasOwn(PROGRESS_STORAGE, next)) return;
  closeSheet();
  if (next === learningCourse) return;
  stopAllDemos();
  clearPracticeClip();
  learningCourse = next;
  saveCourseSetting(COURSE_STORAGE, next);
  SCENES = getScenes(locale);
  total = SCENES.reduce((count, chapter) => count + chapter.lessons.length, 0);
  Object.assign(state, { page:'journey', scene:0, lesson:0, returnPage:'journey', query:'', filter:'all', lib:'sentences', recording:false });
  journeyTop = sceneTop = 0;
  loadCourseProgress();
  practiceClip.connection = 'offline';
  practiceClip.supportsWebm = false;
  updateLocaleChrome();
  render();
  refreshPracticeRecognition();
}

async function setLocalReferenceVideos(enabled) {
  localReferenceRequest?.abort();
  localReferenceVideos = enabled;
  localReferenceIds = new Set();
  localReferenceState = enabled ? 'loading' : 'idle';
  failedReferences.clear();
  render();
  openLearningSettings(true);
  if (!enabled) return;

  const request = new AbortController();
  localReferenceRequest = request;
  try {
    if (!onLoopbackPreview) throw new Error('local preview required');
    const response = await fetch('/local/reference-videos', { signal: request.signal, cache: 'no-store' });
    if (!response.ok) throw new Error('local references unavailable');
    const payload = await response.json();
    if (request.signal.aborted) return;
    localReferenceIds = new Set(payload.libras);
  } catch {
    if (request.signal.aborted) return;
  } finally {
    if (localReferenceRequest === request) localReferenceRequest = null;
  }
  localReferenceState = localReferenceIds.size ? 'available' : 'unavailable';
  render();
  if (activeSheet?.type === 'signLanguage') openLearningSettings(true);
}

function stopCourseReferenceVideo() {
  const video = app.querySelector('[data-local-reference]');
  if (!video) return;
  video.onerror = null;
  video.pause();
  video.removeAttribute('src');
  video.load();
}

function currentLibrasTerm() {
  const terms = currentLesson().terms;
  return terms[librasTermIndex] ?? terms[0];
}

function hasCourseReference(term) {
  if (!isLibras() || !localReferenceVideos) return false;
  const { referenceId:id } = term ?? currentLibrasTerm();
  return localReferenceIds.has(id) && !failedReferences.has(id);
}

function referenceVideoFailed(video) {
  if (video !== app.querySelector('[data-local-reference]')) return;
  failedReferences.add(Number(video.dataset.localReference));
  render();
}

function courseReferenceVideo(term = currentLibrasTerm()) {
  const t = courseText();
  return `<figure class="course-reference">
    <video data-local-reference="${term.referenceId}" controls playsinline preload="metadata" aria-label="${esc(t.reference)}"
      src="/local/libras-video/${term.referenceId}" onerror="referenceVideoFailed(this)"
      onplay="renderCompareFrame()" onpause="renderCompareFrame()"></video>
    <figcaption class="small">${esc(t.videoReady)} <a href="https://zenodo.org/records/21398895" target="_blank" rel="noreferrer">${esc(t.source)}</a></figcaption>
  </figure>`;
}

function referenceStatus(term = currentLibrasTerm()) {
  const t = courseText();
  const id = term.referenceId;
  if (id === null) return t.noTermVideo;
  if (failedReferences.has(id)) return t.videoError;
  return { idle:t.videoIdle, loading:t.videoLoading, available:t.videoMissing, unavailable:t.videoMissing }[localReferenceState];
}

function librasLessonLabel() {
  return `<div class="row"><span class="chip">Libras</span><span class="small">${esc(courseText().wordCount(currentLesson().terms.length))}</span></div>`;
}

function librasTermMeaning(term) {
  return { 'zh-CN':term.zh, en:term.en }[locale];
}

function coursePracticeTarget(lesson, grouped) {
  return grouped && isLibras() ? lesson.terms.map(term => term.text).join(' · ') : lesson.text;
}

function librasReference(term) {
  if (hasCourseReference(term)) return courseReferenceVideo(term);
  return localReferenceVideos && term.referenceId != null
    ? `<div class="notice" role="status">${ico('info')}<span>${esc(referenceStatus(term))}</span></div>` : '';
}

function librasLessonDemo() {
  const t = courseText();
  const lesson = currentLesson();
  const term = currentLibrasTerm();
  const mode = librasPracticeMode(term);
  return `<div class="libras-term-tabs" role="group" aria-label="${esc(t.terms)}">
    ${lesson.terms.map((entry, i) => `<button type="button" data-libras-term="${i}" aria-pressed="${entry===term}"
      lang="pt-BR" onclick="selectLibrasTerm(${i})">${esc(entry.text)}</button>`).join('')}
    </div><p class="libras-meaning" data-libras-meaning aria-live="polite" ${librasTermMeaning(term)?'':'hidden'}>${esc(librasTermMeaning(term) ?? '')}</p>
    <p class="small libras-mode-note" data-libras-practice-mode="${mode}" aria-live="polite">${esc(t.practiceMode[mode])}</p>
    ${lesson.scenario ? `<dl class="card libras-guide">
      <div><dt>${esc(t.useCase)}</dt><dd data-libras-term-clue>${esc(term.clue || lesson.scenario)}</dd></div>
      <div><dt>${esc(t.watchFor)}</dt><dd>${esc(lesson.observation)}</dd></div>
    </dl>` : ''}
    ${courseMotionCard({ term })}
    <div data-libras-reference>${librasReference(term)}</div>`;
}

function selectLibrasTerm(index) {
  const term = currentLesson().terms[index];
  if (!term || index === librasTermIndex) return;
  stopCourseReferenceVideo();
  librasTermIndex = index;
  app.querySelectorAll('[data-libras-term]').forEach(button =>
    button.setAttribute('aria-pressed', String(Number(button.dataset.librasTerm) === index)));
  const meaning = app.querySelector('[data-libras-meaning]');
  meaning.textContent = librasTermMeaning(term) ?? '';
  meaning.hidden = !meaning.textContent;
  const mode = librasPracticeMode(term);
  const note = app.querySelector('[data-libras-practice-mode]');
  note.dataset.librasPracticeMode = mode;
  note.textContent = courseText().practiceMode[mode];
  const clue = app.querySelector('[data-libras-term-clue]');
  if (clue) clue.textContent = term.clue || currentLesson().scenario;
  const player = app.querySelector('[data-vlibras-player]');
  player.dataset.vlibrasPlayer = term.vlibrasGloss;
  player.querySelector('[data-motion-fallback] .gloss').textContent = term.vlibrasGloss;
  player.querySelector('[data-motion-related]').hidden = !term.vlibrasRelated;
  player.dispatchEvent(new Event('signbridge:term-change'));
  app.querySelector('[data-libras-reference]').innerHTML = librasReference(term);
}

function librasProfileStats() {
  const t = courseText();
  return `<div class="card"><div class="row between"><span class="small">${esc(t.lessons)}</span><b>${total}</b></div>
    <div class="divider"></div><div class="row between"><span class="small">${esc(t.terms)}</span><b>${librasTermCount()}</b></div>
    <div class="divider"></div><div class="row between"><span class="small">${esc(t.referenceCount)}</span><b>${BILINGUAL.referenceCount}</b></div></div>`;
}

function cslProfileStats() {
  const t = courseText();
  return `<div class="card"><div class="row between"><span class="small">${esc(t.scenesCount)}</span><b>${SCENES.length}</b></div>
    <div class="divider"></div><div class="row between"><span class="small">${esc(t.lessons)}</span><b>${total}</b></div></div>`;
}

function courseMotion() {
  return isLibras() ? undefined : BILINGUAL.csl[currentLesson()?.sentence_id];
}

function courseGlossChips() {
  return currentLesson().gloss.split(/\s+/).map(gloss => `<span class="gloss">${esc(gloss)}</span>`).join('');
}

function cslGlossCard() {
  const t = courseText();
  return `<section class="card csl-gloss-card"><div class="label">${esc(t.gloss)}</div>
    <div class="csl-gloss-list">${courseGlossChips()}</div></section>`;
}

function cslQuizHint() {
  return `<button class="pill" type="button" onclick="openViewer()">${ico('cube')} ${esc(courseText().motionOpen)}</button>`;
}

function courseMotionCard({ term = isLibras() ? currentLibrasTerm() : null } = {}) {
  const t = courseText();
  const cslMotion = courseMotion();
  const vlibrasGloss = term?.vlibrasGloss;
  const available = Boolean(cslMotion || vlibrasGloss);
  const player = vlibrasGloss ? `data-vlibras-player="${esc(vlibrasGloss)}"` : cslMotion ? 'data-csl-player' : '';
  const disabled = cslMotion ? '' : 'disabled';
  const placeholder = available ? '' : `<p class="course-asset-pending">${ico('cube')}<span>${esc(t.otherMotion)}</span></p>`;
  const speed = `<select class="locale-select" data-motion-speed ${disabled} aria-label="${esc(t.speed)}"><option value=".5" selected>${esc(t.normalSpeed)}</option><option value=".4">${esc(t.slowSpeed)}</option><option value=".3">${esc(t.slowerSpeed)}</option></select>`;
  const framing = (choices) => `<div class="motion-view-row"><span class="small">${esc(t.onlineMotion.framing)}</span>
    <div class="seg${choices.length === 4 ? ' motion-follow-options' : ''}" role="group" aria-label="${esc(t.onlineMotion.framing)}">${choices.map(focus =>
      `<button type="button" aria-pressed="${focus==='full'}" data-motion-focus="${focus}">${esc(t.onlineMotion[focus])}</button>`).join('')}</div></div>`;
  const controls = vlibrasGloss ? `<div class="row between motion-transport">
    <button type="button" disabled class="secondary" data-motion-play>${esc(t.play)}</button>
    <button type="button" disabled class="secondary" data-motion-stop>${esc(t.onlineMotion.stop)}</button>
    <output data-motion-elapsed aria-label="${esc(t.onlineMotion.progress)}">–</output>${speed}</div>
    <button type="button" class="secondary" data-motion-retry hidden>${esc(t.onlineMotion.retry)}</button>
    <details class="motion-view-drawer">
      <summary>${esc(t.viewOptions)}</summary>
      <div class="motion-view-controls">
        ${framing(['full','hands','face'])}
        <div class="motion-view-footer"><p class="small csl-stage-note">${esc(t.onlineMotion.rotate)}</p>
          <button type="button" class="motion-reset" data-motion-reset>${esc(t.onlineMotion.reset)}</button></div>
      </div>
    </details>` : `
    <div class="csl-gloss-list" data-motion-gloss></div>
    <div class="motion-transport">
      <input data-motion-time type="range" min="0" max="1" value="0" step="0.01" ${disabled} aria-label="${esc(t.position)}">
      <div class="row between"><button type="button" ${disabled} class="secondary" data-motion-play>${esc(t.play)}</button>
      <output data-motion-elapsed aria-label="${esc(t.position)}">${available?'0:00 / 0:00':'–'}</output>${speed}</div>
    </div>
    <details class="motion-view-drawer">
      <summary>${esc(t.viewOptions)}</summary>
      <div class="motion-view-controls">
        <div class="motion-view-row"><span class="small">${esc(t.angle)}</span>
          <div class="seg" role="group" aria-label="${esc(t.angle)}">${['front','left','right'].map(angle =>
            `<button type="button" aria-pressed="${angle === 'front'}" data-motion-angle="${angle}">${esc(t[angle])}</button>`).join('')}</div>
        </div>
        ${framing(['full','hands','leftHand','rightHand'])}
        <div class="motion-view-footer"><p class="small csl-stage-note">${esc(t.onlineMotion.rotate)}</p><button type="button" class="motion-reset" data-motion-reset>${esc(t.resetView)}</button></div>
      </div>
    </details>`;
  return `<section class="csl-player card" data-course-player ${player} data-state="${available?'loading':'pending'}" aria-label="${esc(t.motionTitle)}">
      <div class="csl-player-stage" data-stage ${vlibrasGloss?'data-motion-focus="full"':''}>${placeholder}</div>
      <p class="small" data-motion-status role="status" ${available?'':'hidden'}>${esc(t.motionLoading)}</p>
      <div class="csl-gloss-list" data-motion-fallback aria-label="${esc(cslMotion?t.gloss:t.label)}">${vlibrasGloss ? `<span class="gloss" lang="pt-BR">${esc(vlibrasGloss)}</span>` : courseGlossChips()}</div>
      ${vlibrasGloss ? `<p class="small" data-motion-related ${term.vlibrasRelated?'':'hidden'}>${esc(t.onlineMotion.related)}</p>` : ''}
      <div class="csl-player-controls" data-motion-controls ${cslMotion?'hidden':''}>${controls}</div>
    </section>`;
}

function courseViewerPage() {
  const t = courseText();
  return `<header class="page-head"><button class="iconbtn" type="button" onclick="viewerBack()" aria-label="${esc(t.back)}">${ico('left')}</button>
    <div class="grow"><div class="headtitle">${esc(t.motionTitle)}</div><div class="small">${esc(isLibras()?currentLibrasTerm().text:currentLesson().text)}</div></div></header>
    <div class="scroll"><div class="content">${courseMotionCard()}</div></div>`;
}

function disposeCourseViewer() {
  releaseCourseViewer?.();
  releaseCourseViewer = null;
}

function setupCourseViewer() {
  const container = app.querySelector('[data-course-player]');
  if (!container) {
    if (isLibras() && (state.page === 'scene' || state.page === 'library') && location.protocol !== 'file:') {
      import('./vlibras-player.mjs').then(({ preloadVlibrasPlayer }) => {
        if (isLibras()) preloadVlibrasPlayer();
      }).catch(() => {});
    }
    return false;
  }
  const gloss = container.dataset.vlibrasPlayer;
  if (!gloss && !container.hasAttribute('data-csl-player')) return true;
  const strings = courseText();
  if (location.protocol === 'file:') {
    container.dataset.state = 'unavailable';
    container.querySelector('[data-motion-status]').textContent = strings.useServer;
    return true;
  }
  const task = new AbortController();
  releaseCourseViewer = () => task.abort();
  const player = gloss ? import('./vlibras-player.mjs').then(module => module.mountVlibrasPlayer)
    : import('./csl-player.mjs').then(module => module.mountCslPlayer);
  player.then(mount => {
    if (task.signal.aborted) return;
    return gloss ? mount(container, strings, task.signal) : mount(container, courseMotion(), strings, task.signal);
  }).catch(() => {
    if (task.signal.aborted) return;
    container.dataset.state = 'error';
    container.querySelector('[data-motion-status]').textContent = gloss ? strings.onlineMotion.error : strings.motionError;
  });
  return true;
}
