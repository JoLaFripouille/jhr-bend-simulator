"""Placement manuel des plis STEP sur les lignes montées."""
from copy import deepcopy
from PySide6.QtWidgets import QWidget,QHBoxLayout,QLabel,QPushButton,QComboBox,QMenu
from PySide6.QtCore import QSignalBlocker


def place(plan,i,line,length,side):
    x,sizes=plan.stations[line]
    width=sum(sizes)
    plan.indices[i]=line
    plan.centers[i]=x+width/2+side*(width-length)/2


def alignment(plan,i,length):
    x,sizes=plan.stations[plan.indices[i]]
    delta=plan.centers[i]-x-sum(sizes)/2
    for side in (0,-1,1):
        if abs(delta-side*(sum(sizes)-length)/2)<1e-5:return side
    return None


def remove_line(plan,line,target,lengths):
    if target==line or not 0<=target<len(plan.stations):raise ValueError("Ligne de destination invalide")
    for i,k in enumerate(plan.indices):
        if k==line:place(plan,i,target,lengths[i],alignment(plan,i,lengths[i]) or 0)
    plan.stations.pop(line)
    if plan.tools:plan.tools.pop(line)
    plan.indices=[k-int(k>line) for k in plan.indices]


class LineBar(QWidget):
    def __init__(self,w):
        super().__init__()
        self.w=w
        self.part=None
        self.original=None
        self.dirty=False
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(4)
        self.title=QLabel()
        row.addWidget(self.title)
        self.lines=QComboBox()
        self.lines.activated.connect(self.assign)
        row.addWidget(self.lines)
        def button(label,slot=None):
            b=QPushButton(label)
            if slot:b.clicked.connect(slot)
            row.addWidget(b)
            return b
        self.sides={}
        for side,label in enumerate(("Gauche","Centre","Droite"),-1):
            b=button(label,lambda _,s=side:self.assign(self.lines.currentIndex(),s))
            b.setCheckable(True)
            self.sides[side]=b
        button("Tablier…",lambda:self.edit(False))
        menu=QMenu(self)
        menu.addAction("Ajouter une ligne…",lambda:self.edit(True))
        menu.addAction("Modifier la ligne…",lambda:self.edit(False))
        self.delete=menu.addAction("Supprimer la ligne…",self.remove)
        self.single=menu.addAction("Tous les plis sur cette ligne",self.only)
        button("Lignes").setMenu(menu)
        self.validate=button("Contrôler",self.review)
        button("Recalculer",self.search).setToolTip("Chercher les positions sur les lignes conservées, à ordre de plis constant")
        self.reset=button("Rétablir",self.restore)
        self.reset.setToolTip("Revenir aux positions et aux lignes du montage initial")
        self.short=QLabel()
        self.short.setStyleSheet("color:#ffcb78")
        row.addWidget(self.short)
        row.addStretch()
        self.hide()

    def sync(self,i):
        w=self.w
        if self.part is not w.part:
            self.part=w.part
            self.original=None
            self.dirty=False
        plan=getattr(w.part,"layout",None)
        self.setVisible(plan is not None)
        if plan is None:return
        self.title.setText(w.bend_label(i))
        with QSignalBlocker(self.lines):
            self.lines.clear()
            for k,(x,sizes) in enumerate(plan.stations):
                self.lines.addItem(f"Ligne {k+1} · {sum(sizes):g} mm")
                self.lines.setItemData(k,f"X {x:g} mm · "+" + ".join(map(str,sizes)),3)
            self.lines.setCurrentIndex(plan.indices[i])
        side=alignment(plan,i,w.bend_lengths[i])
        for s,b in self.sides.items():b.setChecked(s==side)
        self.delete.setEnabled(len(plan.stations)>1)
        self.single.setEnabled(len(plan.stations)>1)
        self.reset.setEnabled(self.original is not None)
        self.validate.setEnabled(self.dirty or w.tool_check is None)
        self.validate.setText("Contrôler *" if self.dirty else "Contrôler")
        short=[str(j+1) for j,k in enumerate(plan.indices)
               if w.bend_lengths[j]>sum(plan.stations[k][1])+1e-5]
        self.short.setText(f"Ligne courte · {len(short)} pli(s)" if short else "")
        self.short.setToolTip("Appui incomplet · plis "+", ".join(short))

    def assign(self,line,side=None):
        w=self.w
        i=w.index
        if side is None and line==w.part.layout.indices[i]:return
        plan=deepcopy(w.part.layout)
        if side is None:side=alignment(plan,i,w.bend_lengths[i]) or 0
        place(plan,i,line,w.bend_lengths[i],side)
        self.apply(plan)

    def only(self):
        plan=deepcopy(self.w.part.layout)
        keep=self.lines.currentIndex()
        for k in reversed(range(len(plan.stations))):
            if k!=keep:
                remove_line(plan,k,keep,self.w.bend_lengths)
                if k<keep:keep-=1
        self.apply(plan)

    def remove(self):
        from PySide6.QtWidgets import QInputDialog
        self.w.stop()
        k=self.lines.currentIndex()
        plan=deepcopy(self.w.part.layout)
        choices={self.lines.itemText(j):j for j in range(len(plan.stations)) if j!=k}
        label,ok=QInputDialog.getItem(self,"Supprimer la ligne "+str(k+1),
            "Réaffecter ses plis à",list(choices),0,False)
        if ok:
            remove_line(plan,k,choices[label],self.w.bend_lengths)
            self.apply(plan)

    def copy_plan(self):
        w=self.w
        plan=deepcopy(w.part.layout)
        if not plan.tools:plan.tools=[(w.punch_ref,w.die_angle,w.die_ref,w.opening)]*len(plan.stations)
        return plan

    def stock_note(self,plan):
        from collections import Counter
        from atelier import needs_for
        rows,_=self.w.part.station_stock
        if not rows:return "Montage théorique · stock à vérifier"
        stock={(k,r,n):q-held for k,r,n,q,held in rows}
        needs=Counter()
        for station,(p,_,d,_) in zip(plan.stations,plan.tools):
            needs.update(needs_for(d,p,[station]))
        missing=sum(max(0,n-stock.get(key,0)) for key,n in needs.items())
        return f"{missing} segment(s) manquant(s) ou non renseigné(s)" if missing else "Quantités disponibles"

    def active_tool(self,i):
        w=self.w
        plan=getattr(w.part,"layout",None)
        if not getattr(plan,"tools",None):return
        w.punch_ref,w.die_angle,w.die_ref,w.opening=plan.tools[plan.indices[i]]
        w.profile=w.profiles[w.punch_ref]
        w.sync_die()
        with QSignalBlocker(w.punch):w.punch.setCurrentIndex(w.punch.findData(w.punch_ref))
        if w.quote is not None:w.show_radii()
        from updates import window_title
        w.setWindowTitle(window_title(f"{w.piece_name} · V{w.opening}"))

    def set_tool(self,tool):
        plan=self.copy_plan()
        plan.tools[plan.indices[self.w.index]]=tool
        self.apply(plan)

    def edit(self,add):
        from bed_editor import Editor
        self.w.stop()
        dialog=Editor(self,add)
        if dialog.exec():self.apply(dialog.plan)
        dialog.deleteLater()

    def remember(self):
        if self.original is None:
            self.original=self.copy_plan()
            self.directions=(self.w.part.reversed_passes.copy(),self.w.punch_flips.copy())

    def restore(self):
        self.w.part.reversed_passes,self.w.punch_flips=self.directions
        self.apply(self.original,force=True)

    def reshape(self,plan):
        from bend_rule import development_radius as estimated_radius,simulation_delta
        from sheet_press import SheetPress
        from dataclasses import replace
        import numpy as np
        w=self.w
        if not getattr(w.part.seq,"graph",None):return
        d=deepcopy(w.part.design)
        bends=d.profiles[0].bends
        material=w.quote.material.currentText()
        changed=False
        for i,(_,n) in enumerate(w.order):
            ref,_,_,v=plan.tools[plan.indices[i]] if plan.tools else (w.punch_ref,None,None,w.opening)
            nose=w.profiles[ref]["radius"]
            r=estimated_radius(material,v,nose,d.t) or max(nose,d.t)
            b=bends[n]
            offset=simulation_delta(material,v,nose,d.t,b.turn)
            if b.inner_radius==r and d.sim_offsets[n]==offset:continue
            d.sim_offsets[n]=offset
            k=.44 if d.trial_k is None else d.trial_k
            bends[n]=replace(b,inner_radius=r,allowance=(r+k*d.t)*np.radians(b.turn))
            changed=True
        if not changed:return
        d.r=min(b.inner_radius for b in bends)
        part=SheetPress(d,w.part.cuts,w.part.corners,order=w.order,reversed_passes=w.part.reversed_passes)
        part.station_stock=w.part.station_stock
        part.layout=w.part.layout
        part.design.flat=part.seq.graph.size.copy()
        w.part=w.source_part=self.part=part
        w.sim_design=part.design
        w.slider.set_lines(part.lines)

    def apply(self,plan,force=False):
        w=self.w
        w.stop()
        if not force and (plan==w.part.layout or plan==self.copy_plan()):
            self.sync(w.index)
            return
        self.remember()
        if force:self.original=None
        changed=plan.stations!=w.stations or plan.tools!=w.part.layout.tools
        self.reshape(plan)
        w.part.layout=plan
        w.stations=plan.stations
        self.active_tool(w.index)
        if changed:
            with QSignalBlocker(w.horns):w.horns.setChecked(False)
            w.horns.setEnabled(len(plan.stations)==1 and sum(plan.stations[0][1])>=150)
            w.remount_tools()
            w.show_machine()
        w.moves=w.sheet_transfers()
        self.dirty=True
        from sheet_collision import ToolCheck
        from sheet_contacts import FoldContacts
        w.tool_check=ToolCheck(w)
        w.tool_check.folds=FoldContacts(w.part.seq)
        w.slider.alerts.clear()
        w.slider.update()
        for i,b in enumerate(w.bends):
            w.contact_buttons[i].hide()
            b.setStyleSheet("padding:4px")
            b.setToolTip("")
            b.setText(w.bend_caption(i,w.part.lines[i][0]))
        w.show_layout(plan)
        if plan.tools:w.machine_label.setText(self.stock_note(plan))
        w.check_warning.setText("Aperçu · cycle à contrôler")
        w.check_warning.show()
        pos=w.render_position
        if pos%200>90 or pos%200<20:pos=w.index*200+20
        w.index=-1
        w.jump_to_angle(int(pos))
        self.sync(w.index)

    def review(self):
        self.w.spring_changed(manual=True)
        return self.w.tool_check is not None

    def search(self):
        from PySide6.QtWidgets import QMessageBox
        from croquage_review import Candidate
        from sheet_collision import ToolCheck
        w=self.w
        w.stop()
        try:
            with w.simulation_progress(w,"Recherche sur les lignes conservées"):
                progress=getattr(w,"load_progress",None) or (lambda *args:None)
                plan=self.copy_plan()
                reverse=set(w.part.reversed_passes)
                flips=set(w.punch_flips)
                opt=Candidate(w,w.order,reverse)
                opt.part.layout=plan
                opt.punch_flips=flips
                probe=ToolCheck(opt)
                for i,key in enumerate(w.order):
                    progress(f"Placement · pli {i+1}/{len(w.order)}",int(28*i/len(w.order)))
                    length=w.bend_lengths[i]
                    positions=[(plan.indices[i],plan.centers[i])]
                    for j,(start,g) in enumerate(plan.stations):
                        for side in (0,-1,1):
                            positions.append((j,start+sum(g)/2+side*(sum(g)-length)/2))
                    best=None
                    for j,x in dict.fromkeys(positions):
                        p,angle,_,v=plan.tools[j]
                        current=w.station_index(i)
                        if j!=current and (v!=plan.tools[current][3] or w.profiles[p]["radius"]!=w.profiles[plan.tools[current][0]]["radius"]):continue
                        first,g=plan.stations[j]
                        if (x-length/2<first-2.00001 or x+length/2>first+sum(g)+2.00001
                            or max(angle,w.profiles[p]["angle"])>w.targets[i]-w.spring.value()+1e-5):continue
                        plan.indices[i],plan.centers[i]=j,x
                        for backwards in (key in reverse,key not in reverse):
                            (opt.part.reversed_passes.add if backwards else opt.part.reversed_passes.discard)(key)
                            poses={}
                            for inverted in (key in flips,key not in flips):
                                (probe.flips.add if inverted else probe.flips.discard)(key)
                                count=0
                                volume=0
                                for phase in (20,70,45,84,32,58):
                                    if phase not in poses:poses[phase]=opt.pose(i,opt.bend_phase(i,phase)[0])
                                    hits=probe.check(*poses[phase],i)
                                    if hits:
                                        count+=1
                                        volume+=sum(h.volume() for h in hits.values())
                                        if best and count>best[0][0]:break
                                rank=(count,volume)
                                if best is None or rank<best[0]:best=rank,j,x,backwards,inverted
                                if not count:break
                            if best[0][0]==0:break
                        if best and not best[0][0]:break
                    if best is None:
                        raise ValueError(f"Pli {i+1} · aucune ligne assez longue et compatible avec l’angle sous charge.")
                    _,j,x,backwards,inverted=best
                    plan.indices[i],plan.centers[i]=j,x
                    (reverse.add if backwards else reverse.discard)(key)
                    (flips.add if inverted else flips.discard)(key)
                    opt.part.reversed_passes=reverse.copy()
                def run(candidate,start,width):
                    c=ToolCheck(candidate)
                    c.scan(candidate,progress=lambda m,n:progress(m,start+int(width*n/100)))
                    return c
                def score(c):return len(c.hits)+len(c.folds.events)
                same=plan==self.copy_plan() and reverse==w.part.reversed_passes and flips==w.punch_flips
                c=w.tool_check if same and not self.dirty and w.tool_check else run(opt,28,69 if same else 38)
                if not same and score(c):
                    baseline=w.tool_check if not self.dirty and w.tool_check else run(w,66,32)
                    if score(baseline)<score(c):
                        c=baseline
                        same=True
                if not same:
                    self.remember()
                    w.part.reversed_passes=reverse
                    w.punch_flips=flips
                    w.part.layout=plan
                    w.stations=plan.stations
                    w.moves=list(opt.moves)
                    import numpy as np
                    w.turns=[np.degrees(m.angle) for m in w.moves]
                w.index=-1
                w.spring_changed(precomputed=c,manual=True)
                w.show_layout(w.part.layout)
                w.plan_note.setText(w.plan_note.text()+f"\nRecherche à ordre fixe · {score(c)} alerte(s)")
                problems=set(c.hits)|set(c.folds.events)
                if problems:w.show_collision(min(problems))
        except (ValueError,RuntimeError) as error:
            QMessageBox.warning(w,"Recherche interrompue",str(error))
