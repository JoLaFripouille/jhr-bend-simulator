"""Éditeur du montage sur la longueur utile de la presse."""
from PySide6.QtCore import Qt,QSignalBlocker,QRectF
from PySide6.QtGui import QPainter,QColor
from PySide6.QtWidgets import (QWidget,QDialog,QDialogButtonBox,QHBoxLayout,QVBoxLayout,
    QComboBox,QLineEdit,QDoubleSpinBox,QLabel,QPushButton)
from manual_lines import alignment,place,remove_line


class Bed(QWidget):
    def __init__(self,editor):
        super().__init__(editor)
        self.e=editor
        self.setMinimumSize(720,145)
        self.drag=None

    def px(self,x):
        return 16+(self.width()-32)*(.5+x/(2*self.e.end))

    def paintEvent(self,event):
        e=self.e
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#0c1925"))
        p.setPen(QColor("#a8bdcd"))
        for j in range(5):
            x=e.end*(j/2-1)
            u=self.px(x)
            p.drawLine(int(u),28,int(u),120)
            p.drawText(QRectF(max(0,min(self.width()-68,u-34)),3,68,22),Qt.AlignCenter,f"{x:g}")
        p.fillRect(QRectF(16,87,self.width()-32,10),QColor("#476079"))
        for k,(x,group) in enumerate(e.plan.stations):
            a=self.px(x)
            for size in group:
                b=self.px(x+size)
                p.fillRect(QRectF(self.px(x),51,b-self.px(x)-1,16),QColor("#eba448"))
                p.fillRect(QRectF(self.px(x),71,b-self.px(x)-1,15),QColor("#37b8ab"))
                x+=size
            p.setPen(QColor("#fff089" if k==e.k else "#bed1df"))
            p.drawText(QRectF((a+b)/2-12,26,24,22),Qt.AlignCenter,str(k+1))
            if k==e.k:p.drawRect(QRectF(a-2,48,b-a+4,41))
        p.drawText(QRectF(0,104,self.width(),30),Qt.AlignCenter,e.caption)
        p.end()

    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:return
        u=event.position().x()
        for k,(x,g) in enumerate(self.e.plan.stations):
            if self.px(x)-2<=u<=self.px(x+sum(g))+2:
                self.e.select(k)
                self.drag=(u,x)
                return

    def mouseMoveEvent(self,event):
        if self.drag is None:return
        u,x=self.drag
        self.e.x.setValue(x+(event.position().x()-u)*2*self.e.end/(self.width()-32))

    def mouseReleaseEvent(self,event):
        self.drag=None


class Editor(QDialog):
    def __init__(self,bar,add=False):
        super().__init__(bar)
        self.setWindowTitle("Lignes d’outillage · Glisser une ligne sur le tablier")
        self.w=w=bar.w
        self.plan=bar.copy_plan()
        self.end=min(1500.,w.part.station_stock[1]/2)
        self.k=self.plan.indices[w.index]
        from lvd import DATA
        catalog=DATA["lengths"]["TP"]
        self.allowed=set(catalog["solid"])|set(catalog["sets"]["550"])
        self.allowed.update(n for _,_,n,*_ in w.part.station_stock[0])
        box=QVBoxLayout(self)
        self.bed=Bed(self)
        box.addWidget(self.bed)
        def row():
            r=QHBoxLayout()
            box.addLayout(r)
            return r
        def button(r,text,fn):
            b=QPushButton(text)
            b.clicked.connect(lambda:fn())
            r.addWidget(b)
            return b
        r=row()
        self.lines=QComboBox()
        r.addWidget(self.lines,1)
        self.lines.activated.connect(self.select)
        button(r,"+ Ligne",self.add)
        self.delete=button(r,"Supprimer…",self.remove)
        r=row()
        self.x=QDoubleSpinBox()
        self.x.setDecimals(5)
        self.x.setSuffix(" mm")
        self.x.valueChanged.connect(self.move_line)
        r.addWidget(QLabel("Début X"))
        r.addWidget(self.x)
        for text,f in (("Tout à gauche",0.),("Centrer",.5),("Tout à droite",1.)):
            button(r,text,lambda f=f:self.x.setValue(-self.end+f*(2*self.end-sum(self.plan.stations[self.k][1]))))
        r=row()
        self.punch=QComboBox()
        self.die=QComboBox()
        for i in range(w.punch.count()):self.punch.addItem(w.punch.itemText(i),w.punch.itemData(i))
        for v,a,ref in w.dies:self.die.addItem(f"V{v} · {a}° · {ref}",(a,ref,v))
        for label,field in (("Poinçon",self.punch),("Matrice",self.die)):
            r.addWidget(QLabel(label))
            r.addWidget(field,1)
            field.activated.connect(self.tools)
        r=row()
        r.addWidget(QLabel("Segments (mm)"))
        self.sizes=QLineEdit()
        r.addWidget(self.sizes,1)
        self.sizes.textChanged.connect(self.resize_line)
        self.segment=QComboBox()
        for n in sorted(self.allowed):self.segment.addItem(f"{n:g} mm",n)
        r.addWidget(self.segment)
        button(r,"+ Segment",lambda:self.sizes.setText(self.sizes.text()+f" + {self.segment.currentData():g}"))
        button(r,"Retirer le dernier",lambda:self.sizes.setText(self.sizes.text().rsplit("+",1)[0].strip()))
        self.info=QLabel()
        self.info.setStyleSheet("color:#ffcb78")
        box.addWidget(self.info)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        self.ok=buttons.button(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.select(self.k)
        if add:self.add()

    def select(self,k):
        self.k=k
        self.x.setEnabled(True)
        x,group=self.plan.stations[k]
        ref,angle,die,v=self.plan.tools[k]
        self.punch.setCurrentIndex(self.punch.findData(ref))
        self.die.setCurrentIndex(next(i for i,(_,_,code) in enumerate(self.w.dies) if code==die))
        with QSignalBlocker(self.sizes):self.sizes.setText(" + ".join(f"{n:g}" for n in group))
        self.delete.setEnabled(len(self.plan.stations)>1)
        self.update_panel()

    def tools(self,*_):
        self.plan.tools[self.k]=(self.punch.currentData(),*self.die.currentData())
        self.update_panel()

    def update_panel(self):
        x,g=self.plan.stations[self.k]
        with QSignalBlocker(self.x):
            self.x.setRange(-self.end,self.end-sum(g))
            self.x.setValue(x)
        self.lines.clear()
        for j,(a,group) in enumerate(self.plan.stations):
            self.lines.addItem(f"Ligne {j+1} · {sum(group):g} mm · V{self.plan.tools[j][3]}")
        self.lines.setCurrentIndex(self.k)
        self.caption=f"Ligne {self.k+1}    ·    {sum(g):g} mm    ·    X {x:.2f} à {x+sum(g):.2f} mm"
        self.bed.update()
        issue=""
        for j,(a,group) in enumerate(self.plan.stations):
            if a< -self.end-1e-5 or a+sum(group)>self.end+1e-5:issue=f"Ligne {j+1} hors tablier"
            for h,(b,s) in enumerate(self.plan.stations[:j]):
                if min(a+sum(group),b+sum(s))-max(a,b)>1e-5:issue=f"Chevauchement des lignes {h+1} et {j+1}"
        if not self.x.isEnabled():issue="Vérifier les longueurs catalogue séparées par +."
        self.info.setText(issue or self.parent().stock_note(self.plan))
        self.ok.setEnabled(not issue)

    def move_line(self,x):
        if not self.x.isEnabled():return
        old,g=self.plan.stations[self.k]
        self.plan.stations[self.k]=(x,g)
        for i,j in enumerate(self.plan.indices):
            if j==self.k:self.plan.centers[i]+=x-old
        self.update_panel()

    def resize_line(self,text):
        try:group=tuple(float(s.strip().replace(",",".")) for s in text.split("+"))
        except ValueError:group=()
        valid=bool(group) and all(n in self.allowed for n in group) and sum(group)<=2*self.end
        self.x.setEnabled(valid)
        if not valid:
            self.info.setText("Vérifier les longueurs catalogue séparées par +.")
            self.ok.setEnabled(False)
            return
        lengths=self.w.bend_lengths
        sides={i:alignment(self.plan,i,lengths[i]) for i,j in enumerate(self.plan.indices) if j==self.k}
        x=min(self.plan.stations[self.k][0],self.end-sum(group))
        self.plan.stations[self.k]=(x,group)
        for i,s in sides.items():place(self.plan,i,self.k,lengths[i],s or 0)
        self.update_panel()

    def add(self):
        from planning import sheet_line
        import math
        w=self.w
        tool=self.plan.tools[self.k]
        rows,capacity=w.part.station_stock
        group=sheet_line(math.ceil(w.bend_lengths[w.index]),capacity,rows,tool[0],tool[2]) or self.plan.stations[self.k][1]
        free=-self.end
        for x,g in sorted(self.plan.stations):
            if x-free>=sum(group)+20:break
            free=x+sum(g)
        self.plan.stations.append((min(free+10,self.end-sum(group)),tuple(group)))
        self.plan.tools.append(tool)
        self.select(len(self.plan.stations)-1)

    def remove(self):
        from PySide6.QtWidgets import QInputDialog
        k=self.k
        target=next(j for j in range(len(self.plan.stations)) if j!=k)
        if k in self.plan.indices:
            choices={self.lines.itemText(j):j for j in range(len(self.plan.stations)) if j!=k}
            label,ok=QInputDialog.getItem(self,"Supprimer la ligne "+str(k+1),"Réaffecter ses plis à",list(choices),0,False)
            if not ok:return
            target=choices[label]
        remove_line(self.plan,k,target,self.w.bend_lengths)
        self.select(target-int(target>k))
