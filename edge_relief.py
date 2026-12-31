"""Relief illustratif des chants libres, indépendant du maillage de contrôle."""
import numpy as np


class EdgeRelief:
    """Les coordonnées à plat localisent le chant, les poses fournissent son axe."""

    def __init__(self, part, order, flat, lines):
        self.ids = np.empty(0, dtype=int)
        if not hasattr(part, "seq") or len(lines) != len(order):
            return
        t = part.thickness
        # Sur un chant mal discrétisé, un triangle peut enjamber tout un
        # arrondi. Le déformer créerait une fausse intersection à l'entaille.
        span = np.ptp(flat[part.tri], axis=1)
        unsafe = []
        for dim in (0, 1):
            bad = (span[:, dim] < .01) & (span[:, 1-dim] > t) & (span[:, 2] > t/2)
            mask = np.zeros(len(flat), dtype=bool)
            mask[part.tri[bad]] = True
            unsafe.append(mask)
        slots, anchors, offsets, passes = [], [], [], []
        targets = np.ones(len(order))
        for i, ((side, n), (axis, start, end)) in enumerate(zip(order, lines)):
            if axis not in ("X","Y"):
                continue
            if part.seq.paired and i == 0:
                # Deux tronçons disjoints, les bornes de ligne ne suffisent pas.
                continue
            bend = part.design.profiles[side].bends[n]
            targets[i] = abs(bend.turn)
            arc = bend.allowance
            theta = np.radians(targets[i])
            if theta < 1e-6 or arc <= 0:
                continue
            rn = arc / theta
            inside = rn - bend.inner_radius
            if not 0 < inside < t:
                continue
            dim = 0 if axis == "X" else 1
            lo, hi = sorted((start[dim], end[dim]))
            if hi-lo < 2*t:
                continue
            # Ne pas séparer les deux lèvres d'une micro-face STEP.
            dist = flat[:, 1-dim] - start[1-dim]
            axial = flat[:, dim]
            ends = np.minimum(abs(axial-lo), abs(axial-hi)) < .005
            ids = np.flatnonzero(ends & (abs(dist) < arc/2 - 1e-5))
            if not len(ids):
                continue
            # Deux points homologues fixent la direction même au retournement.
            a = ids[np.argmin(abs(axial[ids]-lo) + abs(dist[ids]))]
            b = ids[np.argmin(abs(axial[ids]-hi) + abs(dist[ids]) +
                              abs(flat[ids, 2]-flat[a, 2]))]
            if abs(axial[a]-lo) > .005 or abs(axial[b]-hi) > .005:
                continue
            if np.linalg.norm(np.delete(flat[b]-flat[a], dim)) > .005:
                continue
            # Déformation longitudinale relative à la fibre neutre. Le gain
            # latéral est une hypothèse visuelle, sans étalonnage matière.
            depth = t/2 - np.sign(bend.turn)*flat[ids, 2]
            strain = (inside-depth)/rn
            envelope = np.cos(np.pi*dist[ids]/arc)**2
            gain = .25*t*min(1., targets[i]/90.)
            offset = gain*np.clip(strain, -.5, .5)*envelope
            left = axial[ids] < (lo+hi)/2
            for edge in (left, ~left):
                if unsafe[dim][ids[edge]].any():
                    offset[edge] = 0.
            if not offset.any():
                continue
            slots.append(ids)
            offsets.append(np.where(left, -offset, offset))
            anchors.append((a, b))
            passes.append(i)
        if slots:
            ids = np.concatenate(slots)
            # Écarter les sommets attribués à deux plis différents.
            valid = np.bincount(ids)[ids] == 1
            self.ids = ids[valid]
            self.weights = np.concatenate(offsets)[valid, None]
            self.anchors = np.array(anchors).T
            self.passes = np.array(passes)
            self.targets = targets
            self.groups = np.repeat(np.arange(len(slots)), list(map(len, slots)))[valid]

    def deform(self, points, i, angle, scale=1.):
        """Retourne le relief à cette passe sans écrire dans les points de calcul."""
        if not self.ids.size or not scale or i < 0:
            return points
        a, b = self.anchors
        axes = points[b]-points[a]
        progress = np.where(self.passes < i, 1.,
                            np.where(self.passes == i, abs(angle)/self.targets[self.passes], 0.))
        if not progress.any():
            return points
        length = np.maximum(np.linalg.norm(axes, axis=1), 1e-9)
        axes *= (progress*scale/length)[:, None]
        result = points.copy()
        result[self.ids] += axes[self.groups]*self.weights
        return result
