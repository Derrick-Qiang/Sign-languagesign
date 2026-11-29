"""Localized product messages for the /communicate surface.

Codes stay stable across languages; browsers send Accept-Language (or the
page appends ?lang=) so the same failure reads in the chosen UI language.
"""
from __future__ import annotations

LANGUAGES = ('zh', 'en', 'pt')
DEFAULT_LANGUAGE = 'zh'

MESSAGES = {
    'recognition_not_configured': {
        'zh': '识别服务尚未配置',
        'en': 'Recognition service is not configured',
        'pt': 'Serviço de reconhecimento não configurado'},
    'recognition_unavailable': {
        'zh': '识别服务暂不可用',
        'en': 'Recognition service is temporarily unavailable',
        'pt': 'Serviço de reconhecimento temporariamente indisponível'},
    'recognition_not_configured_text': {
        'zh': '识别服务尚未配置。文字回复仍可使用。',
        'en': 'Recognition is not configured. Text replies are still available.',
        'pt': 'O reconhecimento não está configurado. As respostas por texto continuam disponíveis.'},
    'invalid_video_type': {
        'zh': '请选择MP4、MOV、AVI、MKV或WebM视频。',
        'en': 'Choose an MP4, MOV, AVI, MKV or WebM video.',
        'pt': 'Escolha um vídeo MP4, MOV, AVI, MKV ou WebM.'},
    'recognition_busy': {
        'zh': '上一段还在识别，请稍后再试。',
        'en': 'The previous clip is still being recognized; try again shortly.',
        'pt': 'O clipe anterior ainda está sendo reconhecido; tente novamente em instantes.'},
    'invalid_content_length': {
        'zh': '无法读取视频长度，请重新上传。',
        'en': 'Could not read the video length; upload it again.',
        'pt': 'Não foi possível ler a duração do vídeo; envie novamente.'},
    'video_too_large': {
        'zh': '视频文件过大，请使用128MB以内的短视频。',
        'en': 'The video is too large; use a short clip under 128 MB.',
        'pt': 'O vídeo é muito grande; use um clipe curto de até 128 MB.'},
    'video_empty': {
        'zh': '视频内容为空，请重新选择。',
        'en': 'The video is empty; choose another file.',
        'pt': 'O vídeo está vazio; escolha outro arquivo.'},
    'video_unrecognizable': {
        'zh': '这段视频无法识别。请使用15秒以内、双手清楚可见的视频。',
        'en': 'This video could not be recognized. Use a clip under 15 seconds with both hands clearly visible.',
        'pt': 'Este vídeo não pôde ser reconhecido. Use um clipe de até 15 segundos com as duas mãos bem visíveis.'},
    'recognition_service_updated': {
        'zh': '识别服务已更新，请重新识别这段视频。',
        'en': 'The recognition service was updated; recognize this clip again.',
        'pt': 'O serviço de reconhecimento foi atualizado; reconheça este clipe novamente.'},
    'recognition_unreachable': {
        'zh': '无法连接识别服务。文字回复仍可使用。',
        'en': 'Cannot reach the recognition service. Text replies are still available.',
        'pt': 'Não foi possível conectar ao serviço de reconhecimento. As respostas por texto continuam disponíveis.'},
    'recording_unsupported': {
        'zh': '浏览器录制暂不可识别，请上传MP4视频。',
        'en': 'Browser recordings cannot be recognized yet; upload an MP4 video.',
        'pt': 'Gravações do navegador ainda não podem ser reconhecidas; envie um vídeo MP4.'},
    'recording_unreadable': {
        'zh': '无法读取录制视频，请重新录制。',
        'en': 'The recording could not be read; record it again.',
        'pt': 'Não foi possível ler a gravação; grave novamente.'},
    'recording_too_long': {
        'zh': '请将这段视频缩短到15秒以内。',
        'en': 'Shorten this video to 15 seconds or less.',
        'pt': 'Reduza este vídeo para 15 segundos ou menos.'},
    'recording_processing_unavailable': {
        'zh': '录制视频处理暂不可用，请上传MP4视频。',
        'en': 'Recording processing is temporarily unavailable; upload an MP4 video.',
        'pt': 'O processamento de gravações está temporariamente indisponível; envie um vídeo MP4.'},
    'recording_processing_timeout': {
        'zh': '处理视频用时过长，请换一段更短的视频。',
        'en': 'Processing took too long; try a shorter video.',
        'pt': 'O processamento demorou demais; tente um vídeo mais curto.'},
    'recording_invalid': {
        'zh': '录制视频无法读取，请重新录制或上传MP4。',
        'en': 'The recording could not be read; record it again or upload an MP4.',
        'pt': 'Não foi possível ler a gravação; grave novamente ou envie um MP4.'},
    'capability_changed': {
        'zh': '识别能力已变化，请刷新后重试。',
        'en': 'Recognition capabilities changed; refresh and try again.',
        'pt': 'Os recursos de reconhecimento mudaram; atualize e tente novamente.'},
    'recognition_result_mismatch': {
        'zh': '识别结果与本次输入不一致，请重新识别。',
        'en': 'The result does not match this input; recognize it again.',
        'pt': 'O resultado não corresponde a esta entrada; reconheça novamente.'},
    'recognition_result_format': {
        'zh': '识别返回格式已变化，请重新识别。',
        'en': 'The recognition response format changed; recognize it again.',
        'pt': 'O formato da resposta de reconhecimento mudou; reconheça novamente.'},
    'live_connection_ended': {
        'zh': '实时识别连接已结束，请检查服务后重新开始。',
        'en': 'The live recognition connection ended; check the service and start again.',
        'pt': 'A conexão de reconhecimento ao vivo terminou; verifique o serviço e comece novamente.'},
    'demo_catalog_changed': {
        'zh': '示范目录已变化，请重新加载对应服务。',
        'en': 'The demo catalog changed; reload the corresponding service.',
        'pt': 'O catálogo de demonstrações mudou; recarregue o serviço correspondente.'},
    'demo_unavailable': {
        'zh': '这条示范已变化或暂不可用，请重新选择。',
        'en': 'This demo changed or is temporarily unavailable; choose another.',
        'pt': 'Esta demonstração mudou ou está temporariamente indisponível; escolha outra.'},
}


def language(value: str | None) -> str:
    """Pick the best supported UI language from an Accept-Language value."""
    tags = (value or '').lower().replace('_', '-').split(',')
    for tag in tags:
        code = tag.split(';')[0].strip().split('-')[0]
        if code in LANGUAGES:
            return code
    return DEFAULT_LANGUAGE


def message(code: str, value: str | None = None) -> str:
    """Translate a stable code; unknown codes fall back to their own text."""
    entry = MESSAGES.get(code)
    if not entry:
        return code
    return entry.get(language(value), entry[DEFAULT_LANGUAGE])