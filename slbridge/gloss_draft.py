"""Build and validate Chinese drafts from timed SLRT word evidence."""
from __future__ import annotations

import math
import re


_CONNECTORS = frozenset(('的', '地', '得', '在', '里', '有', '是', '吗', '呢', '，', '。', '？', '！', '、'))
_FACT = re.compile(r'[不没无别未勿我你他她它\d零一二三四五六七八九十百千万两几多少左右上下前后]|'
                   r'今天|昨天|明天|早上|上午|中午|下午|晚上|星期|时间|现在|已经')
DRAFT_PROMPT = (
    '你整理的是手语模型的分词证据。词槽的第0个选择是已定原词，其他候选仅是同一时段的视觉备选。'
    '按词槽选择并排列成可核对的中文草稿。每个词槽必须且只能引用一次。'
    '对于否定、人称、数量、时间和方向，保留原词及原词序。'
    '只输出JSON，不直接写中文句子。parts数组允许{"slot":0,"choice":0}，'
    '以及这组连接成分或标点之一：的 地 得 在 里 有 是 吗 呢 ， 。 ？ ！ 、。'
    '可用格式为{"status":"draft","parts":[{"slot":0,"choice":0},"。"]}。'
    '语义冲突或证据不足时返回{"status":"insufficient","parts":[]}。'
)


def _probability(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def _gloss(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 128 and value != '<blank>'


def draft_evidence(words):
    if not isinstance(words, list) or not 1 <= len(words) <= 64:
        raise ValueError('Draft requires a bounded segment of finalized words')
    evidence = []
    for slot, word in enumerate(words):
        if not isinstance(word, dict) or not _gloss(word.get('gloss')) or not _probability(word.get('score')):
            raise ValueError('Invalid draft word')
        interval = word.get('time_range')
        if (not isinstance(interval, list) or len(interval) != 2
                or not all(type(v) in (float, int) and math.isfinite(v) for v in interval)
                or not 0 <= interval[0] <= interval[1]):
            raise ValueError('Invalid draft word interval')
        candidates = word.get('candidates', [])
        if not isinstance(candidates, list) or len(candidates) > 10:
            raise ValueError('Invalid draft alternatives')
        names = {word['gloss']}
        choices = [{'gloss': word['gloss'], 'score': word['score']}]
        for candidate in candidates:
            if (not isinstance(candidate, dict) or not _gloss(candidate.get('gloss'))
                    or not _probability(candidate.get('probability'))):
                raise ValueError('Invalid draft alternative')
            if candidate['gloss'] not in names:
                names.add(candidate['gloss'])
                choices.append({'gloss': candidate['gloss'], 'score': candidate['probability']})
        evidence.append({'slot': slot, 'time_range': list(interval), 'choices': choices,
                         'soft_blank': word.get('soft_blank') is True})
    return evidence


def render_gloss_draft(data, evidence):
    if (not isinstance(data, dict) or set(data) != {'status', 'parts'}
            or data['status'] not in ('draft', 'insufficient') or not isinstance(data['parts'], list)):
        raise ValueError('Invalid gloss draft structure')
    parts = data['parts']
    if data['status'] == 'insufficient' and not parts:
        return {'status': 'insufficient', 'text': ''}
    if data['status'] != 'draft' or not 1 <= len(parts) <= len(evidence) * 3 + 2:
        raise ValueError('Invalid draft parts')
    seen = set()
    order = []
    locked = False
    candidate_used = False
    fact_conflict = False
    text = []
    for part in parts:
        if isinstance(part, str) and part in _CONNECTORS:
            text.append(part)
            continue
        if (not isinstance(part, dict) or set(part) != {'slot', 'choice'}
                or type(part['slot']) is not int or type(part['choice']) is not int):
            raise ValueError('Draft part must reference a word slot')
        slot, choice = part['slot'], part['choice']
        if not 0 <= slot < len(evidence) or slot in seen:
            raise ValueError('Draft slot is invalid or repeated')
        word = evidence[slot]
        if not 0 <= choice < len(word['choices']):
            raise ValueError('Draft candidate is outside visual evidence')
        original = word['choices'][0]['gloss']
        chosen = word['choices'][choice]['gloss']
        protects_fact = bool(_FACT.search(original) or _FACT.search(chosen))
        locked |= protects_fact
        candidate_used |= choice != 0
        fact_conflict |= protects_fact and (choice != 0 or word['soft_blank'])
        seen.add(slot)
        order.append(slot)
        text.append(chosen)
    if len(seen) != len(evidence):
        raise ValueError('Draft must retain every word slot')
    if fact_conflict or (locked and order != sorted(order)):
        return {'status': 'needs_review', 'text': '', 'reason': 'protected_fact'}
    rendered = ''.join(text)
    if len(rendered) > 1024:
        raise ValueError('Draft exceeds the text budget')
    return {'status': 'draft', 'text': rendered, 'candidate_used': candidate_used}
