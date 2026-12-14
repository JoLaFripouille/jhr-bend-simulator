"""Reprises du U à essayer dans l'ordre de préférence du simulateur mobile."""
from math import floor

from croquage import groups


def _split(g, reverse, offset, alternate):
    """Chaque côté avance de son extrémité vers le centre, même après reprise."""
    ids = [(g.side, i) for i in range(g.end, g.start-1, -1)]
    if reverse:
        ids.reverse()
    n = len(ids)
    if alternate:
        reserve = max(0, min(n-4, 2*offset + n%2))
        k = (n-reserve)//2
    else:
        reserve = 0
        k = min(n//2+offset, max(1, n-2))
    for key in ids[:k]:
        yield key, not reverse
    for key in reversed(ids[k+reserve:]):
        yield key, reverse
    lo, hi = k, k+reserve-1
    while lo <= hi:
        yield ids[lo], not reverse
        if lo != hi:
            yield ids[hi], reverse
        lo += 1
        hi -= 1


def variants(d):
    """Produit (ordre, prises depuis le bout libre), sans modifier le modèle."""
    default = d.bend_order()
    arcs = groups(d)
    us = [g for g in arcs if abs(g.turn) >= 179.999]
    fixed = {(g.side, i) for g in arcs if abs(g.turn) < 179.999
             for i in range(g.start, g.end+1)}
    first = {(g.side, i) for g in us for i in range(g.end, g.end-g.count//2, -1)}
    yield default, fixed | first
    if not us:
        return

    # Une seule reprise en priorité. Élargir ensuite la zone alternée par
    # paires, jusqu'à environ 20 mm par côté en fonction du pas développé.
    reach = max(min(g.count//2-2, max(1, floor(20/g.pitch+.5))) for g in us)
    cases = [(0, False)]
    if all(g.count%2 for g in us):
        cases.append((1, False))
    cases.extend((k, True) for k in range(1, reach+1))
    slots = {key: i for i, key in enumerate(default)}
    seen = {tuple(default)}
    for offset, alternate in cases:
        for reverse in (False, True):
            order = default.copy()
            reversed_passes = fixed.copy()
            for g in us:
                indices = sorted(slots[g.side, i] for i in range(g.start, g.end+1))
                for pos, (key, flip) in zip(indices, _split(g, reverse, offset, alternate), strict=True):
                    order[pos] = key
                    if flip:
                        reversed_passes.add(key)
            signature = tuple(order)
            if signature not in seen:
                seen.add(signature)
                yield order, reversed_passes


def turns(part):
    result=[]
    for g in groups(part.design):
        if abs(g.turn)<179.999:continue
        for i,(a,b) in enumerate(zip(part.order,part.order[1:])):
            if (a[0]==b[0]==g.side and g.start<=a[1]<=g.end and g.start<=b[1]<=g.end
                    and (a in part.reversed_passes)!=(b in part.reversed_passes)):
                result.append(i)
    return result
