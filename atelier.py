"""Fiches de presses et tables de stock partagées localement."""
import json
from pathlib import Path
from PySide6.QtCore import QSignalBlocker, Qt, QSaveFile, QIODevice
from PySide6.QtWidgets import (QDialog,QHBoxLayout,QVBoxLayout,QLabel,QLineEdit,QComboBox,
    QPushButton,QInputDialog,QTableWidget,QTableWidgetItem,QSpinBox,QMessageBox,QHeaderView)

import os
import sys

FILE=Path(__file__).with_name("atelier.json")
if getattr(sys,"frozen",False):
    FILE=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"JHR"/"BendSimulator"/"atelier.json"
    FILE.parent.mkdir(parents=True,exist_ok=True)
# Longueurs montées sur M01, distinctes de l'inventaire physique.
STATIONS=((-1500,(510,510,510,510,510,40)),(1355,(120,25)))
PUNCH="TP00001"
DIE="TP00099"
def load(path=FILE):
    if path.exists():
        data=json.loads(path.read_text(encoding="utf8"))
        if data.get("machines"):
            return data
    return dict(active=0,machines=[dict(name="LVD Easy-Form 110/30",length=3050,stock="Table 1")],
                stocks={"Table 1":[]})


def select_machine(path,previous,index):
    original=path.read_bytes()
    if json.loads(original)!=previous:
        raise ValueError("Les fiches ont changé. La liste a été actualisée.")
    if index==previous["active"]:
        return previous
    data=dict(previous,active=index)
    raw=json.dumps(data,ensure_ascii=False,indent=2).encode()
    target=QSaveFile(str(path))
    if not target.open(QIODevice.OpenModeFlag.WriteOnly) or target.write(raw)!=len(raw) or not target.commit():
        raise OSError(target.errorString())
    return data


def needs_for(die,punch=PUNCH,stations=STATIONS):
    from collections import Counter
    sizes=Counter(n for _,group in stations for n in group)
    return {(kind,ref,n):q for kind,ref in (("Poinçon",punch),("Matrice",die)) for n,q in sizes.items()}

def check(data,die=DIE,punch=PUNCH,stations=STATIONS):
    needs=needs_for(die,punch,stations)
    machine=data['machines'][data['active']]
    rows=data['stocks'][machine['stock']]
    available={(kind,ref,n):q-held for kind,ref,n,q,held in rows}
    missing=sum(max(0,qty-available[key]) for key,qty in needs.items() if key in available)
    unknown=len(needs.keys()-available.keys())
    issues=[]
    width=max(x+sum(group) for x,group in stations)-min(x for x,_ in stations)
    if machine['length']<width:
        issues.append(f"ligne de {width:g} mm trop longue")
    if missing:
        issues.append(f"{missing} segment(s) manquant(s)")
    if unknown:
        issues.append("stock à renseigner")
    return " · ".join(issues) or "Longueur et quantités suffisantes"


class Workshop(QDialog):
    def __init__(self,parent,catalog,path=FILE):
        super().__init__(parent)
        self.die_ref=getattr(parent,"die_ref",DIE)
        self.punch_ref=getattr(parent,"punch_ref",PUNCH)
        self.stations=getattr(parent,"stations",STATIONS)
        self.needs=needs_for(self.die_ref,self.punch_ref,self.stations)
        self.path=path
        self.original=path.read_bytes() if path.exists() else None
        self.data=load(path)
        self.setWindowTitle("Atelier · Presses et outillages")
        self.resize(1020,660)
        self.setStyleSheet("QWidget{background:#142231;color:#eaf1fa;font:10pt 'Segoe UI'} QSpinBox,QComboBox,QLineEdit,QPushButton,QHeaderView::section{background:#30475a;padding:6px} QPushButton:hover{background:#46718b} QTableWidget{gridline-color:#30475a}")
        self.labels={ref:f"{name} R{p['radius']} {p['angle']}°" for p in catalog['profiles']
                     for ref,name in p['refs'].items()}
        from tool_angles import die_labels
        self.dies=die_labels()
        layout=QVBoxLayout(self)
        from profile_editor import library
        self.custom=library()
        for code,item in self.custom.items():
            labels=self.labels if item["kind"]=="Poinçon" else self.dies
            labels[code]=f"{item['brand']} · DXF · {item['length']} mm"
        def line(*widgets):
            row=QHBoxLayout()
            for item in widgets:
                row.addWidget(QLabel(item) if isinstance(item,str) else item)
            layout.addLayout(row)
        def button(text,slot):
            b=QPushButton(text)
            b.clicked.connect(slot)
            return b
        self.machine=QComboBox()
        self.machine.addItems([m["name"] for m in self.data["machines"]])
        self.machine.setCurrentIndex(self.data['active'])
        self.length=QSpinBox()
        self.length.setRange(1,100000)
        self.length.setSuffix(" mm")
        line("Presse",self.machine,button("+ Presse",self.new_machine),button("Renommer",self.rename),
             "Longueur maximale",self.length)
        self.stock=QComboBox()
        self.stock.addItems(self.data["stocks"].keys())
        line("Table d’outils",self.stock,button("+ Nouvelle table",self.new_stock))
        self.info=QLabel()
        layout.addWidget(self.info)
        self.kind=QComboBox()
        self.kind.addItems(["Poinçon","Matrice"])
        self.ref=QComboBox()
        self.ref.setEditable(True)
        self.ref.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.size=QSpinBox()
        self.size.setRange(1,100000)
        self.size.setValue(510)
        self.size.setSuffix(" mm")
        self.ref.currentTextChanged.connect(self.custom_size)
        self.kind.currentIndexChanged.connect(self.references)
        self.references()
        line(self.kind,self.ref,self.size,button("+ Segment",self.add_row),button("Retirer la ligne",self.remove_row))
        self.grid=QTableWidget(0,7)
        self.grid.setHorizontalHeaderLabels(["Type","Référence","Longueur","Stock","Indisponibles","Disponibles","Besoin montage"])
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.grid.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        self.grid.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.grid)
        layout.addWidget(QLabel("Quantités en segments. « ? » indique un stock inconnu. Saisir 0 pour une longueur absente."))
        self.result=QLabel()
        self.result.setStyleSheet("color:#ffcb78")
        line(self.result,button("Annuler",self.reject),button("Enregistrer",self.save))
        self.machine.currentIndexChanged.connect(self.choose)
        self.stock.currentTextChanged.connect(self.assign)
        self.length.valueChanged.connect(self.set_length)
        self.choose(self.machine.currentIndex())

    def custom_size(self,text):
        item=self.custom.get(text.split(" · ")[0])
        if item and item["kind"]==self.kind.currentText():
            self.size.setValue(item["length"])

    def references(self):
        self.ref.clear()
        labels=self.labels if self.kind.currentIndex()==0 else self.dies
        for code,title in labels.items():
            self.ref.addItem(f"{code} · {title}",code)
        self.ref.setToolTip("Choisir une référence ou saisir une référence atelier")

    def ask(self,title,existing):
        text,ok=QInputDialog.getText(self,title,"Nom")
        text=text.strip()
        if ok and text:
            if text.casefold() not in {name.casefold() for name in existing}:
                return text
            QMessageBox.warning(self,title,"Ce nom est déjà utilisé.")

    def rename(self):
        name=self.ask("Renommer la presse",[m["name"] for m in self.data["machines"]])
        if name:
            self.current["name"]=name
            self.machine.setItemText(self.machine.currentIndex(),name)
            self.populate()

    def new_machine(self):
        name=self.ask("Nouvelle presse",[m["name"] for m in self.data["machines"]])
        if not name:
            return
        length,ok=QInputDialog.getInt(self,"Nouvelle presse","Longueur maximale en mm",3000,1,100000)
        if not ok:
            return
        options=["+ Créer une table"]+list(self.data['stocks'])
        stock,ok=QInputDialog.getItem(self,"Table d’outils","Nouvelle table ou stock partagé",options,0,False)
        if not ok:
            return
        if stock==options[0]:
            stock=self.create_table()
            if not stock:
                return
        self.data["machines"].append(dict(name=name,length=length,stock=stock))
        self.machine.addItem(name)
        self.machine.setCurrentIndex(self.machine.count()-1)

    def create_table(self):
        name=self.ask("Nouvelle table",self.data["stocks"])
        if name:
            self.data["stocks"][name]=[]
            self.stock.addItem(name)
        return name

    def new_stock(self):
        name=self.create_table()
        if name:
            self.stock.setCurrentText(name)

    def choose(self,i):
        self.data['active']=i
        self.current=self.data["machines"][i]
        with QSignalBlocker(self.stock),QSignalBlocker(self.length):
            self.stock.setCurrentText(self.current["stock"])
            self.length.setValue(self.current["length"])
        self.populate()

    def set_length(self,n):
        self.current['length']=n
        self.result.setText(check(self.data,self.die_ref,self.punch_ref,self.stations))

    def assign(self,name):
        self.current['stock']=name
        self.populate()

    def add_row(self):
        ref=self.ref.currentText().split(" · ")[0].strip().upper()
        if not ref:
            return
        key=(self.kind.currentText(),ref,self.size.value())
        if key not in self.keys:
            self.rows.append([*key,0,0])
            self.populate()
        i=self.keys.index(key)
        self.grid.selectRow(i)
        self.grid.cellWidget(i,3).setFocus()

    def remove_row(self):
        i=self.grid.currentRow()
        if i>=0:
            self.rows[:]=[r for r in self.rows if tuple(r[:3])!=self.keys[i]]
            self.populate()

    def populate(self):
        stock=self.current["stock"]
        users=[m["name"] for m in self.data["machines"] if m['stock']==stock]
        self.info.setText("Table utilisée par " + " · ".join(users))
        self.rows=self.data["stocks"][stock]
        entries={tuple(r[:3]):r[3:] for r in self.rows}
        self.keys=list(dict.fromkeys([*self.needs,*entries]))
        self.grid.setRowCount(0)
        self.grid.setRowCount(len(self.keys))
        for i,key in enumerate(self.keys):
            kind,ref,n=key
            title=(self.labels if kind=="Poinçon" else self.dies).get(ref,"")
            for col,text in ((0,kind),(1,f"{ref}  {title}"),(2,f"{n} mm"),(5,""),(6,str(self.needs.get(key,0)))):
                item=QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.grid.setItem(i,col,item)
            q,held=entries.get(key,(-1,0))
            for col,value in ((3,q),(4,held)):
                spin=QSpinBox()
                spin.setRange(-1 if col==3 else 0,9999)
                if col==3:
                    spin.setSpecialValueText("?")
                spin.setValue(value)
                self.grid.setCellWidget(i,col,spin)
                spin.valueChanged.connect(lambda _,i=i:self.update_row(i))
            self.grid.setRowHeight(i,40)
            self.update_row(i)
        self.result.setText(check(self.data,self.die_ref,self.punch_ref,self.stations))

    def update_row(self,i):
        key=self.keys[i]
        q=self.grid.cellWidget(i,3).value()
        held=self.grid.cellWidget(i,4)
        with QSignalBlocker(held):
            held.setMaximum(max(q,0))
            held.setEnabled(q>0)
        self.rows[:]=[row for row in self.rows if tuple(row[:3])!=key]
        if q>=0:
            self.rows.append([*key,q,held.value()])
        self.grid.item(i,5).setText(str(q-held.value()) if q>=0 else "?")
        self.result.setText(check(self.data,self.die_ref,self.punch_ref,self.stations))

    def save(self):
        if (self.path.read_bytes() if self.path.exists() else None)!=self.original:
            QMessageBox.warning(self,"Table modifiée","Rouvrir la fiche pour récupérer les modifications enregistrées ailleurs.")
            return
        raw=json.dumps(self.data,ensure_ascii=False,indent=2).encode()
        if raw!=self.original:
            target=QSaveFile(str(self.path))
            if not target.open(QIODevice.OpenModeFlag.WriteOnly) or target.write(raw)!=len(raw) or not target.commit():
                QMessageBox.warning(self,"Enregistrement impossible",target.errorString())
                return
        self.accept()
