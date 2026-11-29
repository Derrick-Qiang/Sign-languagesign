"""Build Chinese drafts and review hints from finalized SLRT words."""
from __future__ import annotations

import re


_FACT = re.compile(r'[不没无别未勿我你他她它\d零一二三四五六七八九十百千万两几多少左右上下前后]|'
                   r'今天|昨天|明天|早上|上午|中午|下午|晚上|星期|时间|现在|已经')
_OPEN_END = frozenset(('要', '想', '想要', '需要', '打算', '必须'))
DRAFT_PROMPT = (
    '把手语识别词整理成自然、简洁的中文。调整词序，去掉识别重复，补表达所需的虚词，保留原意。'
    '只写原词支持的信息，别自行加入建议、理由或评价。缺少关键内容或有歧义时，简短说明要核对什么。'
    '只返回JSON。能成句时用{"status":"draft","text":"中文句子"}。'
    '需要核对时用{"status":"needs_review","review_hint":"具体需要核对的内容"}。'
)


def draft_evidence(words):
    if not isinstance(words, list) or not 1 <= len(words) <= 64:
        raise ValueError('Draft requires a bounded segment of finalized words')
    evidence = []
    for word in words:
        gloss = word.get('gloss') if isinstance(word, dict) else None
        if not isinstance(gloss, str) or not gloss.strip() or len(gloss) > 128 or gloss.strip() == '<blank>':
            raise ValueError('Invalid draft word')
        evidence.append({'gloss': gloss.strip(), 'soft_blank': word.get('soft_blank') is True})
    return evidence


def render_gloss_draft(data, evidence):
    if not isinstance(data, dict):
        raise ValueError('Invalid gloss draft structure')
    status = data.get('status')
    if status == 'needs_review':
        hint = data.get('review_hint', '')
        if not isinstance(hint, str):
            raise ValueError('Invalid gloss review hint')
        return {'status': status, 'text': '', 'reason': 'uncertain_meaning', 'review_hint': hint.strip()[:160]}
    if status == 'insufficient':
        return {'status': status, 'text': ''}
    text = data.get('text')
    if status != 'draft' or not isinstance(text, str) or not text.strip() or len(text) > 1024:
        raise ValueError('Invalid gloss draft text')
    last_word = evidence[-1]['gloss']
    if last_word in _OPEN_END:
        return {'status': 'needs_review', 'text': '', 'reason': 'incomplete_phrase',
                'review_hint': f'请核对句尾「{last_word}」指的是哪个动作。'}
    weak_fact = next((word['gloss'] for word in evidence
                      if word['soft_blank'] and _FACT.search(word['gloss'])), None)
    if weak_fact is not None:
        return {'status': 'needs_review', 'text': '', 'reason': 'protected_fact',
                'review_hint': f'请核对关键原词「{weak_fact}」。'}
    return {'status': 'draft', 'text': text.strip()}
