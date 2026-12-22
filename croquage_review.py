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
    check.attempts=attempts
    check.failed=failed
    return check
