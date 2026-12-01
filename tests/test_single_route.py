import pytest

from filmbench.runtime import Conflict, Missing
from filmbench.workflow import open_store


def dual_request(at='2026-12-01T08:00:00Z'):
    return {'label': 'Ｃ－４１ E-6 カラーネガ 35mm', 'lab': 'pier', 'dpi': 2400, 'at': at}


def test_dual_marked_bag_is_served_on_a_single_process_route(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    receipt = store.decide(dual_request())
    assert receipt['status'] == 'served'
    result = receipt['result']
    assert len(result['items']) == 1
    assert result['setup']['process'] == 'c41-standard'
    assert result['label'] == 'C-d01-2400'
    assert result['reasons']['route'] == 'multiple_processes_arbitrated'


def test_route_does_not_change_when_the_same_marks_are_reshuffled(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    first = store.decide(dual_request())
    swapped = dict(dual_request(), label='E-6 カラーネガ Ｃ－４１ 35mm')
    second = store.decide(swapped)
    assert first['result']['setup']['process'] == second['result']['setup']['process']
    assert first['result']['label'] == second['result']['label']


def test_cross_language_alias_keeps_the_actual_process_and_is_receivable(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    request = dict(dual_request(), label='反转片 リバーサル 35mm')
    receipt = store.decide(request)
    alias_trace = next(step for step in receipt['trace'] if step['channel'] == 'lab_aliases')
    # The Japanese alias maps to the formal slide process, so the E-6 ticket wins.
    assert receipt['result']['setup']['process'] == 'e6-low'
    assert receipt['result']['label'] == 'E-s04-2400'
    assert alias_trace['revision'] == 'baseline'
    assert store.receipt(receipt['receipt']) == receipt


def test_alias_evidence_is_readable_from_the_alias_channel_history(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    store.decide(dual_request())
    records = store.browse('lab_aliases', {'at': dual_request()['at']})['records']
    rules = {row['id']: row for row in records}
    assert rules['e6']['process'] == 'slide'
    assert rules['c41-jp']['label'] == 'カラーネガ'
    assert rules['c41-jp']['process'] == 'color'
    assert rules['e6-zh']['label'] == '反转片'
    assert rules['e6-zh']['process'] == 'slide'


def test_failed_alias_publication_preserves_the_existing_label(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    before = store.decide(dual_request())
    head = next(step['revision'] for step in before['trace'] if step['channel'] == 'lab_aliases')
    with pytest.raises((Conflict, Missing, ValueError)):
        store.publish('lab_aliases', {
            'revision': 'rejected-dictionary',
            'effective': '2026-12-01T09:00:00Z',
            'expected': 'stale-head',
            'mode': 'delta',
            'rows': [{'id': 'c41', 'label': 'c-41', 'process': 'slide',
                      'lab': 'pier', 'certainty': 100}],
        })
    assert store.history('lab_aliases')[0]['revision'] == head
    assert store.decide(dual_request())['result']['label'] == before['result']['label']


def test_dictionary_update_then_rollback_keeps_old_bag_process_valid(tmp_path):
    store = open_store(tmp_path / 'service.sqlite')
    original = store.decide(dual_request())
    head = next(step['revision'] for step in original['trace'] if step['channel'] == 'lab_aliases')
    store.publish('lab_aliases', {
        'revision': 'dictionary-v2',
        'effective': '2026-12-01T09:10:00Z',
        'expected': head,
        'mode': 'delta',
        'rows': [{'id': 'c41-jp', 'label': 'カラーネガ', 'process': 'color',
                  'lab': 'pier', 'certainty': 99}],
    })
    refreshed = open_store(tmp_path / 'service.sqlite')
    updated = refreshed.decide(dict(dual_request(), at='2026-12-01T09:10:00Z'))
    assert updated['result']['setup']['process'] == 'c41-standard'
    refreshed.rollback('lab_aliases', {
        'revision': head,
        'expected': 'dictionary-v2',
        'effective': '2026-12-01T09:20:00Z',
    })
    restored = open_store(tmp_path / 'service.sqlite').decide(
        dict(dual_request(), at='2026-12-01T09:20:00Z'))
    assert restored['result'] == original['result']
