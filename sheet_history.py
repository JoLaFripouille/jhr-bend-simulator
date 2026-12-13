"""Historique de la tôle. Les vues et le maillage sont reconstruits par l'éditeur."""
from collections import deque
from contextlib import ExitStack
from copy import deepcopy

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QKeySequence,QShortcut


class SheetHistory:
    def __init__(self,owner):
        self.owner=owner
        self.past=deque(maxlen=100)
        self.future=[]
        self.current=None
        self.busy=False
        for keys,callback in (("Ctrl+Z",self.undo),("Ctrl+Y",self.redo),("Ctrl+Shift+Z",self.redo)):
            shortcut=QShortcut(QKeySequence(keys),owner)
            shortcut.activated.connect(callback)

    def state(self):
        o=self.owner
        return ([f.value() for f in o.base],o.t.value(),o.mat.currentText(),
                o.v.currentText(),o.edges,o.cuts,o.trims,o.corners,o.projections)

    def record(self):
        if self.busy:return
        state=self.state()
        if self.current==state:return
        if self.current is not None:
            self.past.append(self.current)
        self.future.clear()
        self.current=deepcopy(state)

    def restore(self,state):
        o=self.owner
        o.finish()
        base,t,mat,v,edges,cuts,trims,corners,projections=deepcopy(state)
        with ExitStack() as stack:
            for field in [*o.base,o.t,o.mat,o.v]:
                stack.enter_context(QSignalBlocker(field))
            for field,value in zip(o.base,base):field.setValue(value)
            o.last_base=base
            o.t.setValue(t)
            o.mat.setCurrentText(mat)
            o.v.setCurrentText(v)
        o.edges,o.cuts,o.trims,o.corners=edges,cuts,trims,corners
        o.projections=projections
        self.current=state
        o.rows()
        o.section.setFocus()

    def undo(self):
        o=self.owner
        if o.plan.start is not None:
            o.tool()
            return
        if o.sketch and o.sketch.history:
            self.busy=True
            try:o.sketch.undo()
            finally:self.busy=False
            if self.past:
                self.future.append(self.current)
                self.past.pop()
            self.current=deepcopy(self.state())
        elif self.current!=self.state():
            self.restore(self.current)
        elif self.past:
            self.future.append(self.current)
            self.restore(self.past.pop())

    def redo(self):
        if self.future:
            self.past.append(self.current)
            self.restore(self.future.pop())
