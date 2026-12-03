"""Prepare the local course preview from the existing chapter and motion assets."""

import argparse
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from prototypes.learning.paths import DEFAULT_PROJECT_ROOT, LearningPaths


ARCHIVE_SHA256 = '4d98380ac0fe08db90b042df63528ae9be5c96b93f492625ec27a015ea5edae5'


def write(paths, relative, data):
    path = paths.output_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


ANIMATION_FILES = (
    'stage.js', 'rig.js', 'retarget.js', 'stabilization.js', 'expression.mjs',
    'nonmanual.mjs', 'player-core.mjs', 'body-clearance.js', 'motion-geometry.mjs', 'NOTICE.md',
)
FRONTEND_FILES = (
    'bilingual.css', 'course-world.js', 'csl-player.mjs', 'followalong-live.mjs',
    'followalong-capture.mjs', 'followalong-analysis.mjs', 'csl-practice-alignment.mjs', 'csl-practice-live.mjs',
    'followalong.js', 'vlibras-player.mjs', 'handinhand-logo.png', 'handinhand-wordmark.png',
)
SCENE_FILES = ('market.webp', 'street.webp', 'service.webp')
PRACTICE_FILES = ('capture.mjs', 'i18n.mjs', 'realtime-client.mjs', 'realtime-capture.mjs', 'selection.mjs',
                  'video-frame-observer.mjs')
SOURCES_MANIFEST = 'build-sources.json'


def csl_display_repair(motion, avatar_sha256, entry):
    clip = motion['clip']
    frames = entry.get('frames')
    if (entry.get('id') != clip['id'] or entry.get('fps') != clip['fps']
            or not isinstance(frames, list) or len(frames) != clip['frames']
            or not (any(frames) or entry.get('left_rest'))):
        raise ValueError(f'Display repair does not match CSL motion {clip["id"]}')
    repair = {
        'id': 'v14a-csl-course-calibration-v1',
        'motion_sha256': motion['sha256'],
        'clip_id': clip['id'],
        'avatar_sha256': avatar_sha256,
        'fps': clip['fps'],
        'frames': frames,
    }
    if 'left_rest' in entry:
        repair['left_rest'] = entry['left_rest']
    repair['sha256'] = sha256(dump(repair).encode()).hexdigest()
    return repair


def csl_complete_take(original, raw, expected_sha256):
    """Replace a single-gloss lesson with a frozen, video-aligned pose track."""
    digest = sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError('Invalid complete CSL take checksum')

    take = json.loads(raw)
    clip = original['clip']
    composition = clip['composition']
    items = composition['items']
    poses = take['poses']
    source = take['source']
    start, stop = source['video_frame_range']
    if (len(items) != 1 or composition['transitions'] or
            take['base_motion_sha256'] != original['sha256'] or take['fps'] != clip['fps'] or
            type(start) is not int or type(stop) is not int or not 0 <= start < stop or
            stop - start != len(poses) or not 2 <= len(poses) <= 180 or
            any(len(pose) != len(original['parents']) for pose in poses) or
            any(len(rotation) != 3 or any(not math.isfinite(value) for value in rotation)
                for pose in poses for rotation in pose)):
        raise ValueError('Invalid complete CSL take timing, motion binding or poses')

    item = {
        'gloss': items[0]['gloss'], 'unit_id': 'take-' + digest[:24], 'sha256': digest,
        'source': source, 'source_frame_range': [start, stop], 'output_frame_range': [0, len(poses)],
        'selection_kind': 'video_aligned_whole_take',
    }
    revised_clip = {
        **clip, 'id': 'take-' + digest[:24], 'frames': len(poses), 'poses': poses,
        'source_kind': 'csl_video_aligned_take',
        'composition': {**composition, 'items': [item], 'source': source,
                        'source_frames_preserved': False},
    }
    canonical = json.dumps(revised_clip, ensure_ascii=False, allow_nan=False,
                           separators=(',', ':'), sort_keys=True)
    return {**original, 'clip': revised_clip, 'sha256': sha256(canonical.encode()).hexdigest()}


def prepare_csl(paths, chapters):
    from prototypes.learning.csl_left_hand import build_left_rest_track
    from slbridge.animation.presentation import PresentationBundle
    from slbridge.animation.registry import MotionRegistry
    from slbridge.animation.word_composition import WordLibrary

    registry = MotionRegistry(paths.motion_archive, ARCHIVE_SHA256)
    presentation = PresentationBundle(paths.presentation_dir, registry.catalog()['assets'])
    catalog = presentation.catalog()
    avatar = catalog['avatar']
    write(paths, f'animation/presentation/{avatar}', presentation.resource(avatar)[0])
    write(paths, 'assets/csl-presentation.json', dump(catalog).encode())
    for name, path in {
        'model.glb': 'model.glb', 'three.module.js': 'three.module.js',
        'GLTFLoader.js': 'jsm/loaders/GLTFLoader.js',
        'BufferGeometryUtils.js': 'jsm/utils/BufferGeometryUtils.js',
    }.items():
        write(paths, f'animation/vendor/{path}', registry.resource(name)[0])
    for name in ANIMATION_FILES:
        write(paths, f'animation/static/{name}', (paths.animation_web_dir / name).read_bytes())
    write(paths, 'assets/ATTRIBUTION.md', (paths.presentation_dir / 'ATTRIBUTION.md').read_bytes())

    library = WordLibrary(paths.word_library_dir)
    repairs = {}
    word_sources = {}
    complete_takes = {}
    left_visibility = {}
    left_rest_pose = None
    if paths.csl_left_visibility.is_file():
        visibility = json.loads(paths.csl_left_visibility.read_text(encoding='utf-8'))
        if visibility['avatar_sha256'] != catalog['avatar_sha256']:
            raise ValueError('Left-hand visibility targets a different avatar')
        left_visibility = visibility['motions'].copy()
        left_rest_pose = visibility['rest_pose']
    if paths.csl_display_repairs.is_file():
        calibration = json.loads(paths.csl_display_repairs.read_text(encoding='utf-8'))
        if calibration['avatar_sha256'] != catalog['avatar_sha256']:
            raise ValueError('Course display repairs target a different avatar')
        repairs = calibration['motions'].copy()
        word_sources = calibration.get('word_sources', {}).copy()
        complete_takes = calibration.get('complete_takes', {}).copy()
    available = {}
    for chapter in chapters:
        for lesson in chapter['lessons']:
            sentence = lesson['sentence_id']
            glosses = lesson['gloss'].split()
            result = library.compose(lesson['sentence_zh'], glosses)
            if result['status'] != 'ready':
                print(f'{sentence}: missing {result["missing_glosses"]}')
                continue
            motion = result['motion']
            pinned = word_sources.pop(motion['sha256'], None)
            if pinned is not None:
                revised = library.compose(lesson['sentence_zh'], glosses, unit_ids=pinned['unit_ids'])['motion']
                if (revised['sha256'] != pinned['motion_sha256']
                        or revised['clip']['frames'] != motion['clip']['frames']):
                    raise ValueError(f'Pinned CSL sources do not match the audited motion for {sentence}')
                motion = revised
            take_digest = complete_takes.pop(sentence, None)
            if take_digest is not None:
                take = paths.csl_complete_takes_dir / f'{sentence}.json'
                if take.is_file():
                    motion = csl_complete_take(motion, take.read_bytes(), take_digest)
                else:
                    # Calibration for the local replacement must not be applied to the baseline.
                    take_id = 'take-' + take_digest[:24]
                    replacement = next((digest for digest, entry in repairs.items() if entry.get('id') == take_id), None)
                    if replacement is not None:
                        del repairs[replacement]
                        left_visibility.pop(replacement, None)
            clip = motion['clip']
            assert [item['gloss'] for item in clip['composition']['items']] == glosses
            path = f'assets/csl-motions/{sentence}.json'
            record = {'path': path, 'id': clip['id'], 'sha256': motion['sha256'], 'glosses': glosses}
            entry = repairs.pop(motion['sha256'], None)
            windows = left_visibility.pop(motion['sha256'], None)
            if windows is not None:
                entry = entry or {'id': clip['id'], 'fps': clip['fps'], 'frames': [None] * clip['frames']}
                entry = {**entry, 'left_rest': build_left_rest_track(clip, windows, left_rest_pose)}
            if entry is not None:
                repair = csl_display_repair(motion, catalog['avatar_sha256'], entry)
                motion = {**motion, 'display_repair': repair}
                record['displayRepairSha256'] = repair['sha256']
            available[sentence] = record
            write(paths, path, dump(motion).encode())
    if repairs or word_sources or complete_takes or left_visibility:
        raise ValueError('Some CSL calibration entries do not match the lesson assets')
    return available


def prepare_libras(paths):
    source = json.loads(paths.libras_course_metadata.read_text(encoding='utf-8'))
    classes = source['classes']
    entries = [
        {'id': int(word['id'].split(':')[1]), 'pt': word['portuguese'], 'zh': word['chinese']}
        for word in classes
    ]
    videos = source.get('videos')
    if not videos or not paths.libras_archive.is_file():
        return entries

    with ZipFile(paths.libras_archive) as archive:
        for word, entry in zip(classes, entries, strict=True):
            samples = sorted(
                (sample for sample in videos if sample['条目ID'] == word['id']),
                key=lambda sample: (archive.getinfo(sample['训练视频包内路径']).file_size, sample['样本ID']),
            )
            for sample in samples:
                member = sample['训练视频包内路径']
                raw = archive.read(member)
                if b'avc1' not in raw or b'moov' not in raw:
                    continue
                if sha256(raw).hexdigest() != sample['SHA256']:
                    raise ValueError(f'Unexpected checksum for {member}')
                entry['sample'] = {
                    'member': member, 'sha256': sample['SHA256'],
                    'id': sample['样本ID'], 'source': sample['原始来源路径'],
                }
                break
    return entries


def localized_copy(entry, key, term_id):
    values = entry[key]
    if not isinstance(values, list) or len(values) != 3 or not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError(f'Missing localized {key} for {term_id}')
    return values


def libras_term(entry, term_id, *, reference_id=None):
    gloss = entry['vlibrasGloss']
    if not isinstance(gloss, str) or not re.fullmatch(r'[\w-]+', gloss):
        raise ValueError(f'Invalid VLibras dictionary key for {term_id}')
    return {
        'id': term_id, 'text': entry['pt'], 'zh': entry['zh'], 'en': entry['en'],
        'vlibrasGloss': gloss, 'vlibrasRelated': entry.get('vlibrasRelated', False),
        'referenceId': reference_id, 'clues': localized_copy(entry, 'clues', term_id),
    }


def prepare_libras_world(paths, entries):
    from PIL import Image

    words = {entry['id']: entry for entry in entries}
    data = json.loads((paths.frontend_dir / 'libras-world.json').read_text(encoding='utf-8'))
    chapters = []
    seen = set()
    for chapter in data['chapters']:
        image = f'assets/libras-world/{chapter["image"]}'
        lessons = []
        with Image.open(paths.frontend_dir / image) as art:
            width, height = art.size
            for level, hotspot in enumerate(chapter['hotspots']):
                term_id = hotspot['word']
                primary = libras_term(hotspot | words[term_id], term_id, reference_id=term_id)
                terms = [primary]
                for entry in hotspot['vocabulary']:
                    slug = entry['id']
                    if not isinstance(slug, str) or not re.fullmatch(r'[a-z]+(?:-[a-z]+)*', slug):
                        raise ValueError(f'Invalid Libras vocabulary ID: {slug}')
                    terms.append(libras_term(entry, slug))
                for term in terms:
                    if term['id'] in seen:
                        raise ValueError(f'Repeated Libras term {term["id"]}')
                    seen.add(term['id'])
                if len(terms) < 2 or len({term['text'] for term in terms}) != len(terms):
                    raise ValueError(f'A Libras lesson requires distinct terms: {term_id}')
                x, y, w, h = hotspot['bbox']
                if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
                    raise ValueError(f'Invalid normalized hotspot for {term_id}')
                anchor = hotspot.get('anchor', [x + w / 2, y + h / 2])
                if not (x < anchor[0] < x + w and y < anchor[1] < y + h):
                    raise ValueError(f'Invalid marker for {term_id}')
                thumb = art.crop((round(x * width), round(y * height), round((x + w) * width), round((y + h) * height)))
                thumb.thumbnail((180, 180))
                thumbnail = f'assets/libras-world/term-{term_id}.webp'
                thumb.save(paths.output_dir / thumbnail, 'WEBP', quality=87)
                lessons.append({
                    'level': level + 1, 'hotspot_id': f'{chapter["id"]}-{term_id}',
                    'sentence_id': f'item:{term_id}', 'referenceId': term_id,
                    'text': primary['text'], 'gloss': primary['text'], 'zh': primary['zh'], 'vlibrasGloss': primary['vlibrasGloss'],
                    'terms': terms,
                    **{key: localized_copy(hotspot, key, term_id) for key in ('names', 'titles', 'scenarios', 'observations')},
                    'thumbnail': thumbnail, 'variants': [],
                    'bbox_normalized': dict(zip(('x', 'y', 'width', 'height'), (x, y, w, h))),
                    'anchor_normalized': dict(zip(('x', 'y'), anchor)),
                })
        chapters.append({key: chapter[key] for key in ('id', 'labels', 'bg')} | {'image': image, 'lessons': lessons})
    if not words.keys() <= seen:
        raise ValueError('The Libras world must cover every term in the course pack')
    return chapters


def patch_page(source):
    def replace(pattern, value, expected=3):
        nonlocal source
        source, count = re.subn(pattern, value, source)
        if count != expected:
            raise ValueError(f'Expected {expected} matches for {pattern}, got {count}')

    replace(r'function liveCamTick\(ts\)\{[\s\S]*?\n\}\nasync function startLiveCamera',
            'function liveCamTick(ts){practiceCameraTick(ts)}\nasync function startLiveCamera', 1)
    replace(r'184\*SCENE_BASE\.length', '184*SCENES.length')
    replace(r'<p class="sub">(?:来自真实 CSL-Daily 训练语料的示例|Examples from the CSL-Daily training corpus|Exemplos do corpus de treino CSL-Daily)</p>',
            '<p class="sub">${esc(courseDataset())}</p>')
    replace(r'(<h1 class="h1">)([^<]+)(</h1><p class="sub">\$\{esc\(courseDataset\(\)\)\}</p>)',
            lambda m: m[1] + "${esc(isLibras()?courseText().libraryTitle:'" + m[2] + "')}" + m[3])
    replace(r'(placeholder|aria-label)="(搜索中文、Gloss 或场景|Search meaning, Chinese, Gloss or scene|Buscar significado, chinês, Gloss ou cenário|搜索语句|Search expressions|Buscar expressões)"',
            lambda m: m[1] + '="${esc(isLibras()?courseText().librarySearch:' + repr(m[2]) + ')}"', 6)
    for slot, label in [('sentences', 'libraryTerms'), ('words', 'libraryIndex')]:
        extra = "${isLibras()?librasLibraryDemoTab():''}" if slot == 'words' else ''
        replace(rf"(onclick=\"state\.lib='{slot}';render\(\)\">)([^<]+)</button>",
                lambda m: m[1] + '${esc(isLibras()?courseText().' + label + ':' + repr(m[2]) + ')}</button>' + extra)
    replace(r"\['eye','[^']+','[^']+','quiz'\],", '')
    replace(r'<h1>(?:AI 跟练|AI practice|Prática com IA)</h1>', '<h1>${esc(followAlongText().practice)}</h1>')
    replace(r'\$\{stage\}/4', '${stage}/3')
    replace(r'\[1,2,3,4\]\.map\(i=>`<span', '[1,2,3].map(i=>`<span')
    replace('录制约 3 秒，也可以提前结束。', '做完即可停止，最长录制 12 秒。', 1)
    replace(r'Records for about 3 seconds\. You can stop early\.', 'Stop when you finish signing. Record up to 12 seconds.', 1)
    replace(r'A gravação dura cerca de 3 segundos e pode ser encerrada antes\.',
            'Pare quando terminar de sinalizar. Grave até 12 segundos.', 1)
    replace(r"(<button class=\"bluebtn\" onclick=\"openViewer\(\)\">\$\{ico\('cube'\)\} )([^<]+?)( \$\{ico\('right'\)\}</button>)",
            lambda m: "${isLibras()&&currentLesson().vlibrasGloss?'':`" + m[1]
                      + "${isLibras()?esc(courseText().motionOpen):'" + m[2] + "'}" + m[3] + '`}')
    replace(r'<div class="small">(?:中国手语|Chinese Sign Language|Língua de Sinais Chinesa)(?= · )',
            '<div class="small">${esc(courseText()[learningCourse])}')
    replace(r'<div class="card"><div class="row between"><span class="small">CSV[^<]*</span><b>19,528</b>.*?<b>1,999</b></div></div>',
            lambda m: '${isLibras()?librasProfileStats():cslProfileStats()}')
    replace(r'<div class="row"><span class="chip">\$\{l\.gloss\.split\(\x27 \x27\)\.length\}.*?\$\{l\.signers.*?</span></div>',
            lambda m: '${isLibras()?librasLessonLabel():`' + m[0] + '`}')
    replace(r'<div class="phrase">\$\{esc\(l\.text\)\}</div>(<div class="small sourcezh">\$\{esc\(l\.zh\)\}</div>)?(?=\$\{isLibras\(\)\?librasLessonLabel)',
            lambda m: '<div class="phrase">${esc(isLibras()?l.title:l.text)}</div>' +
            ('${isLibras()?"":`' + m[1] + '`}' if m[1] else ''))

    replacements = [
        ('</style></head>', '</style><link rel="stylesheet" href="./bilingual.css"></head>'),
        ('</aside></div><script>', '</aside></div><script src="./assets/course-data.js"></script>\n<script src="./course-world.js"></script>\n<script src="./followalong.js"></script>\n<script>'),
        ('function getScenes(lang){', 'function getScenes(lang){if(isLibras())return getLibrasScenes(lang);'),
        ('let SCENES=getScenes(locale),T=SCENE_T[locale];', 'let SCENES,T=SCENE_T[locale];'),
        ('\nlet state={', '\nSCENES=getScenes(locale);\nlet state={'),
        ('function updateLibrary(...args){return localized[locale].updateLibrary(...args)}',
         'function updateLibrary(...args){return isLibras()?updateLibrasLibrary():localized[locale].updateLibrary(...args)}'),
        ("document.querySelector('.side .note').innerHTML=SIDE[locale].note",
         "document.querySelector('.side .note').innerHTML=courseSidebarNote()"),
        ('''  document.getElementById('steps').innerHTML=STEP_DATA[locale].map(([n,title,description,page])=>
    `<button type="button" class="step ${state.page===page?'active':''}" onclick="stepGo('${page}')"><span class="stepnum">${n}</span><span class="grow"><b>${esc(title)}</b><small>${esc(description)}</small></span>${ico('right')}</button>`
  ).join('');''', '''  document.getElementById('steps').innerHTML=STEP_DATA[locale].map(([n,baseTitle,baseDescription,page])=>{
    const [title,description]=courseStepCopy(baseTitle,baseDescription,page);
    return `<button type="button" class="step ${state.page===page?'active':''}" onclick="stepGo('${page}')"><span class="stepnum">${n}</span><span class="grow"><b>${esc(title)}</b><small>${esc(description)}</small></span>${ico('right')}</button>`;
  }).join('');'''),
        ("try{const p=JSON.parse(localStorage.getItem('signbridge-8chapters-v1')||'null');if(p){state.saved=p.saved||[];state.completed=p.completed||[]}}catch(e){}",
         'loadCourseProgress();'),
        ("const persist=()=>{try{localStorage.setItem('signbridge-8chapters-v1',JSON.stringify({saved:state.saved,completed:state.completed}))}catch(e){}};",
         'const persist=saveCourseProgress;'),
        ('const total=SCENES.reduce(', 'let total=SCENES.reduce('),
        ('${SCENE_IMAGES[s]}', '${courseSceneImage(s)}'),
        ('${HOTSPOT_THUMBS[s][l]}', '${courseHotspotImage(s,l)}'),
        ('${esc(t.tap)}</p></header>', '${esc(isLibras()?courseText().sceneTap(m):t.tap)}</p></header>'),
        ('${esc(t.id)} · ${esc(e.sentence_id)}', '${isLibras()?esc(courseText().wordCount(e.terms.length)):`${esc(t.id)} · ${esc(e.sentence_id)}`}'),
        ('${esc(t.label)} · CSL', '${esc(t.label)} · ${courseName()}'),
        ('''<div class="explore-expr-card"><div class="label">${esc(t.label)} · ${courseName()}</div><p class="explore-expr-main">${esc(e.text)}</p>''',
         '''<div class="explore-expr-card"><div class="label">${esc(isLibras()?courseText().libraryTerms:t.label)} · ${courseName()}</div><p class="explore-expr-main">${esc(isLibras()?e.title:e.text)}</p>'''),
        ('''${locale==='zh-CN'?'':`<p class="explore-expr-sub" lang="zh-Hans">${esc(e.zh)}</p>`}''',
         '''${isLibras()?`<p class="explore-expr-sub">${esc(e.scenario)}</p>`:locale!=='zh-CN'?`<p class="explore-expr-sub" lang="zh-Hans">${esc(e.zh)}</p>`:''}'''),
        ('''${e.gloss.split(/\\s+/).map(g=>`<span class="explore-gloss-chip">${esc(g)}</span>`).join('')}''',
         '''${(isLibras()?e.terms.map(term=>term.text):e.gloss.split(/\\s+/)).map(g=>`<span class="explore-gloss-chip">${esc(g)}</span>`).join('')}'''),
        ("stepIcons=['play','eye','camera','spark']", "stepIcons=['play','camera','spark']"),
        ('${t.steps.map((label,i)=>', '${followAlongText().steps.map((label,i)=>'),
        ("ico(done&&i===3?'check':stepIcons[i])", "ico(done&&i===2?'check':stepIcons[i])"),
        ('done?t.review:j.lessons[next].text', 'done?t.review:isLibras()?j.lessons[next].title:j.lessons[next].text'),
        ('detail:{chapter:s+1,level:l+1,sentence_id:', 'detail:{sign_language:learningCourse,chapter:s+1,level:l+1,sentence_id:'),
        ('function language(...args){return localized[locale].language(...args)}', 'function language(){openLearningSettings()}'),
        ('function header(...args){return localized[locale].header(...args)}',
         '''function header(...args){return localized[locale].header(...args).replace(/<button class="language"[^>]*>[\\s\\S]*?<\\/button>/,courseSwitchButton())}'''),
        ('function lessonDemoBlock(){', 'function lessonDemoBlock(){\n  if(isLibras())return librasLessonDemo();\n  if(courseMotion())return cslGlossCard();'),
        ('<span class="cam-target-text">${esc(l.text)}</span>',
         '<span class="cam-target-text">${esc(coursePracticeTarget(l,!isLive||!ready))}</span>'),
        ('<dl><dt>${esc(d.semTarget)}</dt><dd>${esc(currentLesson().text)}</dd></dl>',
         '<dl><dt>${esc(d.semTarget)}</dt><dd>${esc(coursePracticeTarget(currentLesson(),isLocal))}</dd></dl>'),
        ('<b>${esc(l.text)}</b><span class="small">${esc(SCENES[i].category)}</span>',
         '<b>${esc(isLibras()?l.title:l.text)}</b><span class="small">${esc(SCENES[i].category)}</span>'),
        ('function quizHintBlock(){const t=dt();', 'function quizHintBlock(){if(courseMotion())return cslQuizHint();const t=dt();'),
        ("function openLesson(s,l,ret='journey'){", "function openLesson(s,l,ret='journey',term=0){if(isLibras())librasTermIndex=term;"),
        ("function goQuiz(){state.page='quiz';state.quizChoice=null;state.quizChecked=false;render();preloadMediaPipeModels()}",
         'function goQuiz(){goRecord()}'),
        ('function lesson(...args){return localized[locale].lesson(...args)}', 'function lesson(){return followAlongLesson()}'),
        ('function record(...args){return localized[locale].record(...args)}', 'function record(){return followAlongRecord()}'),
        ('function feedback(...args){return localized[locale].feedback(...args)}', 'function feedback(){return followAlongReview()}'),
        ('function stopLiveCamera(){', 'function stopLiveCamera(){\n  resetPracticeCamera();'),
        ('function clearPracticeClip(){', 'function clearPracticeClip(){\n  resetPracticeAnalysis();'),
        ('  const frames=liveCam.capturedFrames;\n  stopLiveCamera();',
         '  const frames=liveCam.capturedFrames;\n  reportPracticeCaptureFile(file);\n  stopLiveCamera();'),
        ("practiceClip.notice=state.recorded?'':'rejected';\n  render();",
         "practiceClip.notice=state.recorded?'':'rejected';\n  if(file)reviewFollowAlong();else render();"),
        ('  keepPracticeFile(file);\n  state.recorded=true;\n  render();',
         '  keepPracticeFile(file);\n  state.recorded=true;\n  reviewFollowAlong();'),
        ('    liveCam.stream=stream;\n    const v=', '''    liveCam.stream=stream;
    configurePracticeCamera();
    const track=stream.getVideoTracks()[0];
    if(!track||track.readyState==='ended'){
      handlePracticeCameraEnd(stream);
      return;
    }
    track.addEventListener('ended',()=>handlePracticeCameraEnd(stream),{once:true});
    const v='''),
        ('function isValidLandmark(pt){', 'function isValidLandmark(pt,checkVisibility=true){'),
        ('  if(pt.visibility!==undefined&&pt.visibility<0.35)return false;',
         '  if(checkVisibility&&pt.visibility!==undefined&&pt.visibility<0.35)return false;'),
        ('        if(isValidLandmark(hPts[a])&&isValidLandmark(hPts[b])){',
         '        if(isValidLandmark(hPts[a],false)&&isValidLandmark(hPts[b],false)){'),
        ('        if(isValidLandmark(hPts[i])){', '        if(isValidLandmark(hPts[i],false)){'),
        ("  if(opts.uncertain)ctx.setLineDash([7,5]);",
         "  if(opts.uncertain)ctx.setLineDash([7,5]);\n  if(opts.liveContrast){ctx.shadowBlur=4;ctx.shadowColor='#10251d'}"),
        ("    ctx.strokeStyle='#f7dc4f';ctx.lineWidth=Math.max(1.8,(opts.lineW||3.2)*0.72);",
         "    ctx.strokeStyle=opts.liveContrast?'#72f6dc':'#f7dc4f';ctx.lineWidth=Math.max(1.8,(opts.lineW||3.2)*0.72);"),
        ("          ctx.fillStyle=(i%4===0&&i>0)?'#fff29c':'#ffe566';",
         "          ctx.fillStyle=opts.liveContrast?'#c6fff4':(i%4===0&&i>0)?'#fff29c':'#ffe566';"),
        ("    if(practiceClip.connection==='online'&&!canSubmitPracticeClip())return t.webm;\n", ''),
        ("state.camSource=state.camSourcePref||'live';", "state.camSource='live';"),
        ('let camPlayer={raf:0,start:0,elapsed:0,duration:3200};', 'let camPlayer={raf:0,start:0,elapsed:0,duration:12000};'),
        ('function viewer(...args){return localized[locale].viewer(...args)}',
         'function viewer(...args){return isLibras()||(!view.fromSimulatedFeedback&&courseMotion())?courseViewerPage():localized[locale].viewer(...args)}'),
        ("returnPage:prev,loop:false,mirror:false};state.page='viewer';", "returnPage:prev,loop:false,mirror:false,fromSimulatedFeedback:fromFeedback};state.page='viewer';"),
        ("state.page=target==='feedback'?'feedback':target==='record'?'record':'lesson';render()}",
         "state.page=['feedback','record','quiz'].includes(target)?target:'lesson';render()}"),
        ('function render(){', "function render(){\n  disposeCourseViewer();\n  stopCourseReferenceVideo();\n  disposeFollowAlongReview();\n  app.querySelector('.followalong-video')?.pause();\n  app.dataset.course=learningCourse;"),
        ("if(state.page==='viewer')setupView();", "if(!setupCourseViewer()&&state.page==='viewer')setupView();"),
        ("if(state.page==='record')setupCam();", "if(state.page==='record'){setupCam();paintPracticeLive()}"),
        ("if(state.page==='feedback')setupFeedback();", "if(state.page==='feedback')setupFollowAlongReview();"),
        ("function stepGo(p){if(p==='journey')go('journey');else if(p==='scene')openScene(state.scene);else{let [s,l]=findNext();openLesson(s,l);if(p==='viewer')openViewer();if(p==='record')goRecord();if(p==='feedback'){state.page='feedback';render()}}}",
         'function stepGo(p){followAlongStep(p)}'),
        ("window.addEventListener('pagehide',()=>{", "window.addEventListener('pagehide',()=>{\n  disposeCourseViewer();\n  stopCourseReferenceVideo();"),
        ('  practiceClip.controller=new RecognitionController({onState:update=>{', '  if(!RecognitionController)return;\n  practiceClip.controller=new RecognitionController({onState:update=>{'),
        ("  practiceClip.connection='checking';", "  const course=learningCourse;\n  practiceClip.connection='checking';"),
        ("    const csl=data?.languages?.find(language=>language.id==='csl');\n    practiceClip.connection=csl?.ready&&['gloss_sequence','text'].includes(csl.task_type)?'online':'offline';",
         "    if(course!==learningCourse)return;\n    const route=data?.languages?.find(language=>language.id===course);\n    const tasks=course==='csl'?['gloss_sequence','text']:['classification'];\n    practiceClip.connection=route?.ready&&tasks.includes(route.task_type)?'online':'offline';"),
        ("  }catch{\n    practiceClip.connection='offline';", "  }catch{\n    if(course!==learningCourse)return;\n    practiceClip.connection='offline';"),
        ("practiceClip.controller.recognize(practiceClip.file,'csl');", "practiceClip.controller.recognize(practiceClip.file,learningCourse);"),
        ("  if(state.camSource==='live')practiceClip.result={status:'local'};", "  if(state.camSource==='live'||isLibras())practiceClip.result={status:'local'};"),
        ("const outputLabel=data?.output_kind==='gloss_sequence'?t.gloss:data?.output_kind==='text'?t.translation:null;",
         "const outputLabel=data?.output_kind==='gloss_sequence'?t.gloss:data?.output_kind==='text'?t.translation:data?.output_kind==='classification'?courseText().recognized:null;"),
        ("const output=update.status==='ready'&&outputLabel&&data.text.trim();", '''const outputLocale=isLibras()?(data?.translations?.[locale]?locale:'pt-BR'):'zh-Hans';
  const output=update.status==='ready'&&outputLabel&&((isLibras()&&data.translations?.[outputLocale])||data.text).trim();'''),
        ('<output lang="zh-Hans">${esc(output)}</output>', '<output lang="${outputLocale}">${esc(output)}</output>'),
        ("const isLocal=update.status==='local';", "const isPreview=update.status==='preview',isLocal=update.status==='local'||isPreview;"),
        ('if(output)message=t.checkResult;', 'if(isPreview)message=courseText().feedbackPreview;\n  else if(output)message=t.checkResult;'),
        ("else if(isLocal)message=practiceClip.file?", "else if(isLocal&&isLibras()&&state.camSource==='demo')message=courseText().simulatedRehearsal;\n  else if(isLocal)message=practiceClip.file?"),
        ("const replay=practiceClip.url?renderPracticeVideo():'<canvas id=\"cmpUserCanvas\" width=\"360\" height=\"315\"></canvas>';",
         '''const replay=practiceClip.url?renderPracticeVideo():isLibras()&&!practiceClip.frames.length
    ? `<p class="course-asset-pending">${esc(courseText().noLocalClip)}</p>`
    : '<canvas id="cmpUserCanvas" width="360" height="315"></canvas>';'''),
        ('<figure><div class="compare-card"><canvas id="cmpRefCanvas" width="360" height="315"></canvas></div><figcaption>${esc(t.reference)}</figcaption></figure>',
         '''<figure><div class="compare-card">${isLibras()?(hasCourseReference()?courseReferenceVideo():`<p class="course-asset-pending">${esc(referenceStatus())}</p>`):`<canvas id="cmpRefCanvas" width="360" height="315"></canvas>`}</div><figcaption>${esc(t.reference)}</figcaption></figure>'''),
        ('id="cmpPlayBtn" onclick="toggleComparePlay()" aria-label="${esc(t.playReference)}">',
         'id="cmpPlayBtn" onclick="toggleComparePlay()" aria-label="${esc(t.playReference)}" ${isLibras()&&!hasCourseReference()&&!practiceClip.frames.length?\'disabled\':\'\'}>'),
        ("if(pb)pb.innerHTML=ico(comparePlayer.playing?'pause':'play');",
         "const reference=app.querySelector('.practice-replay [data-local-reference]');\n  if(pb)pb.innerHTML=ico((reference?!reference.paused:comparePlayer.playing)?'pause':'play');"),
        ("comparePlayer.playing=!matchMedia('(prefers-reduced-motion: reduce)').matches;comparePlayer.last=0;",
         "comparePlayer.playing=(!isLibras()||practiceClip.frames.length>0)&&!matchMedia('(prefers-reduced-motion: reduce)').matches;comparePlayer.last=0;"),
        ("function toggleComparePlay(){", '''function toggleComparePlay(){
  const reference=app.querySelector('.practice-replay [data-local-reference]');
  if(reference){
    if(reference.paused)reference.play().catch(()=>{});else reference.pause();
    return;
  }'''),
        ('  if(practiceClip.result||mode===', '''  if(practiceClip.result?.status==='local'){
    return `<div class="footer-actions fb-pills"><button type="button" class="pill-retry" onclick="goRecord()">${esc(t.retryPill)}</button><button type="button" class="pill-next" onclick="finish()">${esc(courseText().complete)}</button></div>`;
  }
  if(practiceClip.result||mode===''' ),
        ('  if(practiceClip.result)return skipFeedback();', "  if(practiceClip.result&&practiceClip.result.status!=='local')return skipFeedback();"),
        ('''  if (location.pathname==='/learning-demo/') {
    try {
      const [{CameraCapture},{RecognitionController}]=await Promise.all([
        import('/communicate/capture.mjs'),import('/communicate/recognition-controller.mjs')
      ]);
      enablePracticeRecognition(CameraCapture,RecognitionController);
    } catch (error) {
      console.warn('SignBridge recognition connection could not be initialized.',error);
    }
  }''',
         '''  if (location.protocol!=='file:') {
    try {
      const gatewayMode=location.pathname==='/learning-demo/';
      const [{CameraCapture},{PracticeCaptureGate},{observeVideoFrames},{CslPracticeLive,practiceCameraCrop}]=await Promise.all([
        import(gatewayMode?'/communicate/capture.mjs':'./assets/practice/capture.mjs'),
        import('./followalong-capture.mjs'),
        import(gatewayMode?'/communicate/video-frame-observer.mjs':'./assets/practice/video-frame-observer.mjs'),
        import('./csl-practice-live.mjs'),
      ]);
      practiceCamera.Gate=PracticeCaptureGate;
      practiceCamera.observeVideoFrames=observeVideoFrames;
      practiceCslLive.Session=CslPracticeLive;
      practiceCslLive.cameraCrop=practiceCameraCrop;
      configurePracticeCamera();
      const {RecognitionController}=gatewayMode
        ? await import('/communicate/recognition-controller.mjs') : {};
      enablePracticeRecognition(CameraCapture,RecognitionController);
    } catch (error) {
      console.warn('SignBridge practice could not be initialized.',error);
    }
  }'''),
    ]
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError(f'Expected exactly one prototype anchor: {old}')
        source = source.replace(old, new, 1)
    return source



def copy_frontend(paths):
    """Publish browser sources and record the maintainer-owned input for each copy."""
    files = {name: paths.frontend_dir / name for name in FRONTEND_FILES}
    files.update({
        f'assets/libras-world/{name}': paths.frontend_dir / 'assets/libras-world' / name
        for name in SCENE_FILES
    })
    files.update({
        f'assets/practice/{name}': paths.communication_web_dir / name
        for name in PRACTICE_FILES
    })
    for relative, source in files.items():
        write(paths, relative, source.read_bytes())
    return files


def digest_file(path):
    digest = sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def record_sources(paths, copies, counts, *, has_libras_references):
    inputs = {
        'chapter_html': paths.chapter_html,
        'libras_world': paths.frontend_dir / 'libras-world.json',
        'libras_course': paths.libras_course_metadata,
        'csl_motion_archive': paths.motion_archive,
        'csl_word_library': paths.word_library_dir / 'manifest.json',
        'csl_presentation': paths.presentation_dir / 'manifest.json',
    }
    if has_libras_references:
        inputs['libras_reference_archive'] = paths.libras_archive
    if paths.csl_display_repairs.is_file():
        inputs['csl_display_repairs'] = paths.csl_display_repairs
        calibration = json.loads(paths.csl_display_repairs.read_text(encoding='utf-8'))
        for sentence in calibration.get('complete_takes', {}):
            take = paths.csl_complete_takes_dir / f'{sentence}.json'
            if take.is_file():
                inputs[f'csl_complete_take_{sentence}'] = take
    if paths.csl_left_visibility.is_file():
        inputs['csl_left_visibility'] = paths.csl_left_visibility
    copies.update({f'animation/static/{name}': paths.animation_web_dir / name for name in ANIMATION_FILES})
    copies['assets/ATTRIBUTION.md'] = paths.presentation_dir / 'ATTRIBUTION.md'

    def source_record(path):
        return {'path': path.relative_to(paths.project_root).as_posix(), 'sha256': digest_file(path)}

    files = sorted(path for path in paths.output_dir.rglob('*') if path.is_file())
    write(paths, SOURCES_MANIFEST, (json.dumps({
        'schema_version': 1,
        'counts': counts,
        'inputs': {name: source_record(path) for name, path in inputs.items()},
        'copies': {name: source_record(path) for name, path in copies.items()},
        'outputs': {path.relative_to(paths.output_dir).as_posix(): digest_file(path) for path in files},
    }, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode())


def build(paths):
    source = paths.chapter_html.read_text(encoding='utf-8')
    offset = re.search(r'^const SCENE_BASE=', source, re.M).end()
    chapters, _ = json.JSONDecoder().raw_decode(source[offset:])
    html = patch_page(source)
    copies = copy_frontend(paths)
    libras = prepare_libras(paths)
    world = prepare_libras_world(paths, libras)
    csl = prepare_csl(paths, chapters)
    write(paths, 'assets/course-data.js', ('globalThis.SIGNBRIDGE_COURSES = ' + dump({
        'csl': csl, 'world': world, 'referenceCount': sum('sample' in item for item in libras),
    }) + ';\n').encode())
    write(paths, 'assets/libras-sources.json', dump({item['id']: item['sample'] for item in libras if 'sample' in item}).encode())
    write(paths, 'index.html', html.encode())
    lessons = [lesson for chapter in world for lesson in chapter['lessons']]
    counts = {
        'csl_actions': len(csl),
        'libras_scenes': len(world),
        'libras_lessons': len(lessons),
        'libras_terms': sum(len(lesson['terms']) for lesson in lessons),
    }
    record_sources(paths, copies, counts, has_libras_references=any('sample' in item for item in libras))
    return counts


def prepare(paths):
    """Build off to the side, keeping the previous release if preparation fails."""
    output = paths.output_dir
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError(f'Output must be a regular directory: {output}')
    if output.is_dir() and any(output.iterdir()) and not (output / SOURCES_MANIFEST).is_file():
        raise ValueError(f'Output directory contains files outside a learning preview build: {output}')

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.learning-preview-', dir=output.parent) as temporary:
        stage = Path(temporary) / 'release'
        counts = build(replace(paths, output_dir=stage))
        backup = Path(temporary) / 'previous'
        if output.is_dir():
            output.rename(backup)
        try:
            stage.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=DEFAULT_PROJECT_ROOT, help='SignBridge checkout root')
    parser.add_argument('--output-dir', type=Path, help='Release directory, relative to the project root if not absolute')
    args = parser.parse_args(argv)
    counts = prepare(LearningPaths(project_root=args.project_root, output_dir=args.output_dir))
    print('{csl_actions} CSL actions, {libras_scenes} Libras scenes, {libras_lessons} Libras lessons, '
          '{libras_terms} Libras terms'.format(**counts))


if __name__ == '__main__':
    main()
