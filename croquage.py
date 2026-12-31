"""Croquage par plis successifs, encodé dans les pans ordinaires du JSON."""
from dataclasses import dataclass
from math import floor, fsum, isfinite, radians, sin

from formed_profile import outside_setback


@dataclass(frozen=True)
class Croquage:
    side: int
    start: int
    end: int  # inclus
    outer_radius: float
    turn: float
    before: float
    after: float
    angles: tuple
    pitches: tuple

    @property
    def count(self):
        return len(self.angles)

    @property
    def pitch(self):
        return fsum(self.pitches) / (self.count - 1)


def groups(d):
    """Reconnaît deux demi-passes encadrant des passes et cordes égales."""
    # L'ordre de stockage des liaisons STEP ne décrit pas une suite de pans.
    if getattr(d,"step_mesh",None) and d.step_mesh.get("graph"):
        return []
    result = []
    for side, edge in enumerate(d.edges):
        profile = d.profiles[side]
        i = 0
        while i + 2 < len(edge):
            half = edge[i][1]
            j = i + 1
            while j < len(edge) and abs(edge[j][1] - 2*half) < 1e-7:
                j += 1
            if j < i+2 or j == len(edge) or abs(edge[j][1]-half) >= 1e-7:
                i += 1
                continue
            chords = profile.straights[i+1:j+1]
            angles = tuple(a for _, a in edge[i:j+1])
            turn = fsum(angles)
            if abs(turn) > 180+1e-7 or max(chords)-min(chords) > .001:
                i += 1
                continue
            radius = d.r+d.t + fsum(chords)/len(chords)/(2*sin(radians(abs(half))))
            bends = profile.bends
            pitches = tuple(float(profile.straights[k]+(bends[k-1].allowance+bends[k].allowance)/2)
                            for k in range(i+1, j+1))
            before = edge[i-1][0] if i else d.base[side//2]
            result.append(Croquage(side, i, j, radius, max(-180., min(180., turn)),
                                   float(before-bends[i].setback), edge[j][0]-bends[j].setback,
                                   angles, pitches))
            i = j+1
    return result


def group_at(d, side, index):
    return next((g for g in groups(d) if g.side == side and g.start <= index <= g.end), None)


def pass_count(d, outer_radius, turn, pitch=None):
    """Même choix du nombre de passes qu'Android, pas visé égal à l'épaisseur."""
    pitch = d.t if pitch is None else pitch
    if not isfinite(pitch) or pitch <= 0 or not 0 < abs(turn) <= 180:
        raise ValueError("Pas positif et angle entre 0° exclu et 180° requis.")
    if not isfinite(outer_radius) or outer_radius <= d.t+d.r:
        raise ValueError(f"Le rayon extérieur doit dépasser {d.r+d.t:g} mm.")
    radius = outer_radius-d.t
    a = radians(abs(turn))
    estimate = max(2, floor(min(258, (radius+.44*d.t)*a/pitch)))

    def error(m):
        chord = 2*(radius-d.r)*sin(a/(2*m))
        mean = chord + (d.r+.44*d.t)*a/m*(1-.5/m)
        return abs(mean-pitch)

    return 1 + min(range(max(2, estimate-1), estimate+2), key=error)


def apply_croquage(d, side, index, outer_radius, turn, before, after, pitch=None, *, count=None):
    """Retourne base et pans modifiés. Les droits vont du coin extérieur à la tangence."""
    if not 0 <= side < 4 or not 0 <= index <= len(d.edges[side]):
        raise ValueError("Sélectionnez un pan.")
    if not all(isfinite(x) and x > 0 for x in (before, after)):
        raise ValueError("Les deux droits doivent être positifs.")
    automatic = pass_count(d, outer_radius, turn, pitch)
    if count is None:
        count = automatic
    if type(count) is not int or count < 3:
        raise ValueError("Saisissez au moins trois passes entières.")
    if count > 256:
        raise ValueError("Limite de 256 passes par croquage. Augmentez le pas.")
    step = turn/(count-1)
    chord = 2*(outer_radius-d.t-d.r)*sin(radians(abs(step))/2)
    if chord < .001:
        raise ValueError("Plis trop rapprochés pour la précision du dessin.")
    base = list(map(float, d.base))
    edges = [list(items) for items in d.edges]
    edge = edges[side]
    group = group_at(d, side, index)
    start = group.start if group else index
    stop = group.end+1 if group else min(index+1, len(edge))
    angles = [step/2] + [step]*(count-2) + [step/2]
    backs = [outside_setback(d.r+d.t, a) for a in angles]
    if start:
        edge[start-1] = (before+backs[0], edge[start-1][1])
    else:
        base[side//2] = before+backs[0]
    lengths = [x+chord+y for x, y in zip(backs, backs[1:])] + [after+backs[-1]]
    edge[start:stop] = zip(lengths, angles)
    return base, edges


def remap_features(d, side, index, base, edges, cuts, projections):
    """Conserve les références des découpes, projections et retraits de rive."""
    group = group_at(d, side, index)
    start = group.start if group else index
    old = group.count if group else int(index < len(d.edges[side]))
    delta = len(edges[side])-len(d.edges[side])
    new = old+delta

    def remap(s, i):
        if s != side or i < start:
            return i
        if i >= start+old:
            return i+delta
        return start+new-1 if old == 1 else start+round((i-start)*(new-1)/(old-1))

    axis = side//2
    shift = float(d.base[axis]-base[axis])*(side%2-.5)
    updated = [list(c) for c in cuts]
    for cut in updated:
        if len(cut) > 5:
            cut[-1] = remap(*cut[-2:])
        if shift:
            cut[1+axis] += shift
            if cut[0] == "rect":
                cut[3+axis] += shift
    trims = {}
    for key, value in d.trims.items():
        s, i, end = map(int, key.split("/"))
        if s == side and start <= i < start+old:
            for k in range(new):
                if round(k*(old-1)/(new-1)) == i-start:
                    trims[f"{s}/{start+k}/{end}"] = value
        else:
            trims[f"{s}/{remap(s,i)}/{end}"] = value
    return updated, {(s, remap(s, i), a) for s, i, a in projections}, trims
