"""Comparaison des reprises de croquage sur le montage courant."""
from copy import deepcopy
import numpy as np

from croquage_orders import variants, turns
from sheet_press import Reposition
from sheet_collision import ToolCheck


def remember(editor, part):
    d=part.design
    signature=(d.base.tolist(), d.t, d.material, d.v, deepcopy(d.edges), deepcopy(d.trims),
               deepcopy(part.cuts), deepcopy(part.corners))
    editor.sim_order=(signature,list(part.order))
    editor.sim_feeds=frozenset(part.feeds)


class _Moves:
    """Ne construire que les transferts atteints avant le rejet d'une variante."""
    def __init__(self, trial):
        self.trial=trial
        self.cache={}

    def __len__(self):
        return len(self.trial.order)-1

    def __getitem__(self,i):
        t=self.trial
        if not 0<=i<len(self):raise IndexError(i)
        if i not in self.cache:
            self.cache[i]=Reposition(t.pose(i,180-t.targets[i])[0],t.pose(i+1,0)[0],
                                     feed=i in t.part.feeds)
        return self.cache[i]


class Candidate:
    """Isoler les essais de l'ordre et de la barre de lecture affichés."""
    def __init__(self, trial, order, reverse):
        self.source=trial
        self.part=trial.part.reordered(order,reverse)
        self.order,self.targets=self.part.order,self.part.targets
        self.bend_lengths=[float(np.linalg.norm(b-a)) for _,a,b in self.part.lines]
        self.high_stops=set()
        self.moves=_Moves(self)

    def __getattr__(self,name):
        return getattr(self.source,name)

    def pose(self,i,a):
        return type(self.source).pose(self,i,a)

    def bend_phase(self,i,t):
        return type(self.source).bend_phase(self,i,t)

    def locate(self,i):
        return type(self.source).locate(self,i)

    def station_center(self,i):
        return type(self.source).station_center(self,i)


def score(check):
    # Une alerte outil et une alerte entre pans sont comptées séparément.
    return len(check.hits)+len(check.folds.events)


def useful_orders(part):
    from croquage import groups
    from itertools import permutations
    if part.seq.wings:
        from step_wing import orders
        yield from orders(part.seq)
        return
    if groups(part.design):
        yield from variants(part.design)
        return
    order=part.order
    yield order,part.reversed_passes
    # Retours avant supports, puis comparer les fermetures possibles.
    leaves=[k for k in order if k[1]]
    roots=[k for k in order if not k[1]]
    if leaves:
        yield leaves+roots,set()
        for short in roots:
            if len(part.design.edges[short[0]])==1:
                yield [short]+leaves+[k for k in roots if k!=short],set()
    for sides in permutations(dict.fromkeys(k[0] for k in order)):
        yield [k for side in sides for k in order if k[0]==side],set()


def mountings(trial,rows,capacity):
    from planning import sheet_line
    from tool_angles import DIES_BY_ANGLE,punches
    d=trial.part.design
    width=int(np.ceil(max(trial.bend_lengths)))
    limit=min(trial.targets)-trial.spring.value()
    for angle,table in sorted(DIES_BY_ANGLE.items(),reverse=True):
        if angle>limit or trial.opening not in table:continue
        die=table[trial.opening]
        for ref,_,pa,r in sorted(punches(),key=lambda row:row[0]!=trial.punch_ref):
            if pa>limit or r>d.r or (d.preferred_punch and d.preferred_punch!=ref):continue
            sizes=sheet_line(width,capacity,rows,ref,die)
            if sizes:yield ref,angle,die,sizes


def adopt(trial,option,check):
    if option is not trial:
        moves=list(option.moves)
        trial.part=trial.source_part=option.part
        trial.order,trial.targets=option.order,option.targets
        trial.bend_lengths=option.bend_lengths
        trial.moves=moves
        trial.turns=[np.degrees(m.angle) for m in moves]
        trial.high_stops.clear()
        trial.index=-1
        trial.slider.set_lines(option.part.lines)
    trial.punch_flips=check.flips.copy()


def automatic(trial,progress,stock=None):
    """Recherche bornée à V constant. Comparer les cycles sans modifier la scène."""
    from tool_angles import die_section
    from itertools import islice
    tools=list(mountings(trial,*stock)) if stock is not None else []
    if not tools:
        tools=[(trial.punch_ref,trial.die_angle,trial.die_ref,trial.stations[0][1])]
    best=None
    seen=set()
    failed=0
    fixed_contacts=set()
    budget=96 if len(trial.order)<=6 else 24
    for order,reverse in islice(useful_orders(trial.part),budget):
        for ref,angle,die,sizes in tools:
            half=sum(sizes)/2
            # Même matrice, même pose imposée et même portée.
            die_key=(tuple(order),frozenset(reverse),die,half)
            if die_key in fixed_contacts:continue
            pending=[set()]
            clear_strokes=set()
            while pending and len(seen)<budget:
                flips=pending.pop(0)
                key=(tuple(order),frozenset(reverse),ref,angle,tuple(sizes),frozenset(flips))
                if key in seen:continue
                seen.add(key)
                try:
                    opt=Candidate(trial,order,reverse)
                    opt.stations=[(-half,sizes)]
                    opt.profile=trial.profiles[ref]
                    opt.punch_flips=flips
                    opt.die_shape=lambda:die_section(trial.opening,angle)
                    c=ToolCheck(opt,(-half,half))
                    c.clear_strokes=clear_strokes
                    def report(message,value):
                        if progress:progress(f"Essai {len(seen)} · {message}",value)
                    limit=max(1,best[0][0]+int(best[0][1]>0)) if best and flips else None
                    complete=c.scan(opt,progress=report,limit=limit)
                    # Le milieu du transfert ne dépend pas des trajectoires de retrait.
                    if any("matrice" in names and (20<=pos%200<=75 or 116<=pos%200<=174)
                           for pos,names in c.hits.values()):
                        fixed_contacts.add(die_key)
                    if not complete:
                        if die_key in fixed_contacts:break
                        blocked={order[i] for i,(_,names) in c.hits.items() if "poinçon" in names}
                        if not blocked:continue
                        if len(order)==2 and flips==set(order):
                            pending.extend([{order[0]},{order[1]}])
                        continue
                except (ValueError,RuntimeError):
                    failed+=1
                    continue
                blocked={order[i] for i,(_,names) in c.hits.items() if "poinçon" in names}
                if not flips and blocked:
                    pending.append(set(order))
                    if blocked!=set(order):pending.append(blocked)
                if len(order)==2 and flips==set(order):
                    pending.extend([{order[0]},{order[1]}])
                switches=sum((a in flips)!=(b in flips) for a,b in zip(order,order[1:]))
                rank=(score(c),switches)
                if best is None or rank<best[0]:
                    best=rank,opt,c,(ref,angle,die,sizes)
                if rank==(0,0) or (die_key in fixed_contacts and score(c)==1):break
            if len(seen)>=budget or (best and best[0]==(0,0)):break
        if len(seen)>=budget or (best and best[0]==(0,0)):break
    if best is None:raise ValueError("Aucun cycle contrôlable")
    _,option,check,mount=best
    adopt(trial,option,check)
    check.attempts=len(seen)
    check.failed=failed
    check.mount=mount
    return check


def choose(trial,progress=None,*,orders=None):
    """Privilégier la fermeture centrale puis arrêter au premier cycle sans alerte."""
    best=None
    attempts=0
    failed=0
    for order,reverse in (variants(trial.part.design) if orders is None else orders):
        attempts+=1
        option=trial if order==trial.order and reverse==trial.part.reversed_passes else Candidate(trial,order,reverse)
        def report(message,value):
            if progress:progress(f"U · essai {attempts} · {message}",value)
        try:
            check=ToolCheck(option)
            if not check.scan(option,progress=report,limit=score(best[1]) if best else None):
                continue
            if best is None or score(check)<score(best[1]):
                best=option,check
                if score(check)==0:break
        except (ValueError,RuntimeError):
            failed+=1
            continue
    if best is None:raise ValueError("Aucune séquence contrôlable")
    option,check=best
    adopt(trial,option,check)
    check.attempts=attempts
    check.failed=failed
    return check
