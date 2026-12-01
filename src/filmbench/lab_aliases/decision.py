from collections import defaultdict

from ..semantics import outcome, text


def aliases(rows, lab):
    index = defaultdict(list)
    for item in rows:
        if item['lab'] in (lab, '*') and 0 < item['certainty'] <= 100:
            index[item['label']].append(item)
    return index


def resolve_token(token, index, lab):
    """Return the single formal process a token maps to, plus the winning rule.

    A token is only considered resolved when every equally strong dictionary
    entry agrees on one process. Conflicting or absent entries stay unresolved
    so an ambiguous word can never decide the bag route.
    """
    options = index[token]
    if not options:
        return None
    priority = lambda item: (item['lab'] == lab, item['certainty'])
    best = max(map(priority, options))
    choices = {entry['process'] for entry in options if priority(entry) == best}
    if len(choices) != 1:
        return None
    rule = max((entry for entry in options if entry['process'] in choices),
               key=lambda entry: (entry['lab'] == lab, entry['certainty'], entry['id']))
    return next(iter(choices)), rule


def translate(tokens, index, lab, *, start=0):
    resolved, unknown, provenance = {}, [], []
    for position, token in enumerate(tokens, start):
        answer = resolve_token(token, index, lab)
        if answer is None:
            unknown.append(token)
            continue
        process, rule = answer
        resolved[process] = min(resolved.get(process, position), position)
        provenance.append({
            'token': token, 'position': position, 'process': process,
            'label': rule['label'], 'alias_id': rule['id'],
            'lab': rule['lab'], 'certainty': rule['certainty'],
        })
    return resolved, unknown, provenance


def arbitrate(resolved, index, lab):
    """Collapse every process still on the bag to one deterministic route.

    The route never depends on the order the marks happen to be written: the
    strongest dictionary evidence wins, and an exact draw goes to the formal
    process name that sorts first.
    """
    if not resolved:
        return None, None
    ranked = []
    for process in resolved:
        rules = [rule for entries in index.values() for rule in entries
                 if rule['process'] == process and rule['lab'] in (lab, '*')
                 and 0 < rule['certainty'] <= 100]
        local = [rule for rule in rules if rule['lab'] == lab]
        pool = local or rules
        strongest = max(pool, key=lambda rule: rule['certainty'])
        ranked.append({
            'process': process,
            'max_certainty': strongest['certainty'],
            'lab_specific': bool(local),
        })
    order = sorted(ranked, key=lambda detail: (
        -detail['max_certainty'],
        0 if detail['lab_specific'] else 1,
        detail['process'],
    ))
    winner = order[0]
    tied = all(
        (detail['max_certainty'], detail['lab_specific'])
        == (winner['max_certainty'], winner['lab_specific'])
        for detail in order[1:]
    )
    basis = dict(winner)
    basis['tiebreak'] = 'process_name' if len(order) > 1 and tied else None
    basis['candidates'] = order
    return basis['process'], basis


def evaluate(rows, request, upstream, at):
    marking = upstream['bag_notation']
    lab = text(request, 'lab')
    rules = aliases(rows, lab)
    process, unknown, provenance = translate(marking['items'], rules, lab)
    excluded, unresolved_exclusions, exclusion_provenance = translate(
        marking['excluded'], rules, lab, start=len(marking['items']),
    )
    reasons = dict(marking['reasons'])
    if unresolved_exclusions:
        reasons['negation'] = 'unresolved_process_exclusion'
        process = {}
    surviving = {name: position for name, position in process.items() if name not in excluded}
    winner, basis = arbitrate(surviving, rules, lab)
    if len(surviving) > 1:
        reasons['route'] = 'multiple_processes_arbitrated'
    items = [winner] if winner is not None else []
    return outcome(
        items,
        reasons=reasons,
        unknown=unknown,
        blocks=sorted(excluded),
        width=marking['width'],
        lab=lab,
        provenance=sorted(provenance + exclusion_provenance,
                          key=lambda entry: (entry['position'], entry['token'])),
        arbitration=basis,
    )
