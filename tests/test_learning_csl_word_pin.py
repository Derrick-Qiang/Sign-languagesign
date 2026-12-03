import pytest

from slbridge.animation.word_composition import WordLibrary
from test_word_composition import word_bundle


def test_audited_course_can_pin_all_word_samples(word_bundle):
    root, _ = word_bundle
    library = WordLibrary(root)
    args = ('我去医院。', ['我', '去', '医院'])
    before = library.compose(*args)['motion']
    after = library.compose(*args, unit_ids=['a', 'b', 'd'])['motion']

    assert before['sha256'] != after['sha256']
    assert [unit['unit_id'] for unit in after['clip']['composition']['items']] == ['a', 'b', 'd']
    assert [unit['gloss'] for unit in after['clip']['composition']['items']] == args[1]
    assert before['clip']['frames'] == after['clip']['frames']
    assert library.compose(*args)['motion'] == before


@pytest.mark.parametrize('units', [['a', 'd', 'b'], ['a', 'b']])
def test_pinned_course_rejects_a_mismatched_gloss_sequence(word_bundle, units):
    root, _ = word_bundle
    with pytest.raises(ValueError, match='pinned|Pinned'):
        WordLibrary(root).compose('我去医院。', ['我', '去', '医院'], unit_ids=units)
