"""Polish finalized SLRT words into a sentence."""
from __future__ import annotations

DRAFT_PROMPT = (
    '你是一名手语识别结果的语言整理助手。输入可能含识别误词、重复和遗漏，'
    '请先理解它试图表达的整体意思，删除造成句意不合理的词，再整理成符合常识的自然中文。'
    '保留明确的信息，不编造状态、动作、原因或结果。不要解释、提问，只返回JSON：'
    '{"status":"draft","text":"中文句子"}。'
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
    if status == 'insufficient':
        return {'status': status, 'text': ''}
    text = data.get('text')
    if status != 'draft' or not isinstance(text, str) or not text.strip() or len(text) > 1024:
        raise ValueError('Invalid gloss draft text')
    return {'status': 'draft', 'text': text.strip()}
