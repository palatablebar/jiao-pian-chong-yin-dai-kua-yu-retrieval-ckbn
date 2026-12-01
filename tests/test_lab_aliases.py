from copy import deepcopy

from filmbench.lab_aliases.service import inspect, materialize, run
from filmbench.runtime import instant


ROWS = [{'id': 'c41', 'label': 'c-41', 'process': 'color', 'lab': 'pier', 'certainty': 100},
 {'id': 'colour', 'label': 'colour', 'process': 'color', 'lab': '*', 'certainty': 75},
 {'id': 'push', 'label': 'push', 'process': 'push', 'lab': '*', 'certainty': 90},
 {'id': 'e6', 'label': 'e-6', 'process': 'slide', 'lab': 'pier', 'certainty': 100},
 {'id': 'c41-jp', 'label': 'カラーネガ', 'process': 'color', 'lab': 'pier', 'certainty': 95},
 {'id': 'e6-jp', 'label': 'リバーサル', 'process': 'slide', 'lab': 'pier', 'certainty': 95}]
UPSTREAM = {'bag_notation': {'items': ['c-41', 'colour', '35mm'], 'reasons': {}, 'width': 35, 'excluded': ['push']}}
QUERY = {'label': 'Ｃ－４１ colour 35mm no push', 'lab': 'pier', 'dpi': 2400, 'at': '2026-12-01T08:00:00Z'}
AT = instant(QUERY['at'])
EXPECTED = {'items': ['color'], 'blocks': ['push']}


def test_current_lab_aliases_decision_matches_reference():
    receipt = inspect(deepcopy(ROWS), QUERY, UPSTREAM, AT)
    assert receipt['evaluated'] == len(ROWS)
    assert receipt['rejected'] == []
    for key, value in EXPECTED.items():
        assert receipt['decision'][key] == value


def test_duplicate_identifiers_leave_previous_revision_intact():
    accepted, rejected = materialize(ROWS, [ROWS[0], dict(ROWS[0], operation='remove')], allow_remove=True)
    assert sorted(row['id'] for row in accepted) == sorted(row['id'] for row in ROWS)
    assert [item['reason'] for item in rejected] == ['ambiguous_identifier', 'ambiguous_identifier']


def test_invalid_supplier_value_is_quarantined_at_its_row():
    accepted, rejected = materialize([], [dict(ROWS[0], label=None), *ROWS[1:]], allow_remove=False)
    assert {row['id'] for row in accepted} == {row['id'] for row in ROWS[1:]}
    assert len(rejected) == 1
    assert rejected[0]['row'] == 1
    assert rejected[0]['reason'].startswith('label:')


def test_temporal_window_is_half_open():
    effective, _ = materialize([], [dict(row, ends=QUERY['at']) for row in ROWS], allow_remove=False)
    assert len(effective) == len(ROWS)
    assert run(effective, QUERY, UPSTREAM, AT) == run([], QUERY, UPSTREAM, AT)


def test_delta_withdrawal_removes_only_its_object():
    baseline, _ = materialize([], ROWS, allow_remove=False)
    removed = ROWS[0]['id']
    accepted, rejected = materialize(baseline, [{'id': removed, 'operation': 'remove'}], allow_remove=True)
    assert [row['id'] for row in accepted] == sorted(row['id'] for row in baseline if row['id'] != removed)
    unchanged, duplicate = materialize(accepted, [{'id': removed, 'operation': 'remove'}], allow_remove=True)
    assert rejected == []
    assert duplicate[0]['reason'] == 'unknown_withdrawal'
    assert unchanged == accepted


def test_same_label_can_mean_different_process_at_two_labs():
    rows, request, upstream = deepcopy((ROWS, QUERY, UPSTREAM))
    request["lab"] = "uptown"
    rows[1]["process"] = "slide"
    decision = inspect(rows, request, upstream, AT)['decision']
    assert decision["items"] == ["slide"]
    assert decision["blocks"] == ["push"]


def _decide(rows, tokens, lab='pier', excluded=()):
    request = dict(QUERY, lab=lab)
    upstream = {'bag_notation': {'items': list(tokens), 'reasons': {}, 'width': 35,
                                 'excluded': list(excluded)}}
    return inspect(deepcopy(rows), request, upstream, AT)['decision']


def test_dual_marked_bag_lands_on_exactly_one_process_route():
    decision = _decide(ROWS, ['c-41', 'e-6', '35mm'])
    assert decision['items'] == ['color']
    assert len(decision['items']) == 1
    assert decision['reasons']['route'] == 'multiple_processes_arbitrated'
    assert {candidate['process'] for candidate in decision['arbitration']['candidates']} == {
        'color', 'slide'}
    assert decision['arbitration']['process'] == 'color'


def test_arbitration_is_independent_of_marking_order():
    left = _decide(ROWS, ['c-41', 'e-6', '35mm'])
    right = _decide(ROWS, ['e-6', 'c-41', '35mm'])
    assert left['items'] == right['items'] == ['color']
    assert left['arbitration'] == right['arbitration']


def test_exact_evidence_draw_falls_back_to_the_formal_process_name():
    rows = [{'id': 'a', 'label': 'a-mark', 'process': 'alpha', 'lab': 'pier', 'certainty': 90},
            {'id': 'b', 'label': 'b-mark', 'process': 'beta', 'lab': 'pier', 'certainty': 90}]
    decision = _decide(rows, ['a-mark', 'b-mark'])
    assert decision['items'] == ['alpha']
    assert decision['arbitration']['tiebreak'] == 'process_name'


def test_higher_certainty_alias_wins_without_using_the_name_tiebreak():
    rows = [{'id': 'a', 'label': 'a-mark', 'process': 'alpha', 'lab': 'pier', 'certainty': 80},
            {'id': 'b', 'label': 'b-mark', 'process': 'beta', 'lab': 'pier', 'certainty': 95}]
    decision = _decide(rows, ['a-mark', 'b-mark'])
    assert decision['items'] == ['beta']
    assert decision['arbitration']['tiebreak'] is None


def test_cross_language_aliases_resolve_to_the_formal_process_with_evidence():
    decision = _decide(ROWS, ['カラーネガ', 'リバーサル', '35mm'])
    assert decision['items'] == ['color']
    evidence = {entry['token']: entry for entry in decision['provenance']}
    assert evidence['カラーネガ']['process'] == 'color'
    assert evidence['カラーネガ']['alias_id'] == 'c41-jp'
    assert evidence['リバーサル']['process'] == 'slide'
    assert evidence['リバーサル']['alias_id'] == 'e6-jp'


def test_provenance_points_back_to_the_dictionary_rule_for_every_token():
    decision = _decide(ROWS, ['c-41', 'e-6'])
    rules = {(entry['token'], entry['process']): (entry['alias_id'], entry['lab'], entry['certainty'])
             for entry in decision['provenance']}
    assert rules[('c-41', 'color')] == ('c41', 'pier', 100)
    assert rules[('e-6', 'slide')] == ('e6', 'pier', 100)


def test_negated_process_is_removed_before_arbitration():
    decision = _decide(ROWS, ['c-41', 'e-6', '35mm'], excluded=['e-6'])
    assert decision['items'] == ['color']
    assert decision['blocks'] == ['slide']
    assert 'route' not in decision['reasons']


def test_unresolved_token_never_becomes_a_route():
    decision = _decide(ROWS, ['mystery'])
    assert decision['items'] == []
    assert decision['unknown'] == ['mystery']
    assert decision['arbitration'] is None


def test_conflicting_alias_for_a_token_stays_unresolved():
    rows = [{'id': 'one', 'label': 'dup', 'process': 'color', 'lab': 'pier', 'certainty': 90},
            {'id': 'two', 'label': 'dup', 'process': 'slide', 'lab': 'pier', 'certainty': 90}]
    decision = _decide(rows, ['dup'])
    assert decision['items'] == []
    assert decision['unknown'] == ['dup']
