"""Estimation par pièce. LVD Tooling Essentials p. 34, 35, 38 et 54."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,
                                QDoubleSpinBox,QSpinBox,QPushButton,QGroupBox)
from model import Sheet,Tooling
from press_cycle import Cycle
from atelier import check

MATERIALS={"À renseigner":None,"Autre matière":None,"Acier S235JRG2":1.0,"Acier S355J2G3":1.15,
           "Inox 304":1.35,"Inox 316":1.35,"Aluminium":None,"Aluminium 5754 H22 (< 4 mm)":.5,
           "Aluminium 5083 H111":.6}
# V, bord mini, charge maxi matrice et efforts de référence pour 2 et 3 mm.
DIES=[(12,9.5,500,{2:215}),(16,13,700,{2:160,3:360}),
      (20,16,750,{2:130,3:290}),(24,19,910,{2:106,3:240})]


def estimate(material,thickness,length,edge,capacity,limit_punch=400):
    factor=MATERIALS[material]
    if factor is None:
        return "Choisir une nuance pour comparer les matrices."
    if thickness not in (2,3):
        return "Épaisseur hors tableau intégré."
    results=[]
    for opening,minimum,limit,chart in DIES:
        if thickness not in chart:
            continue
        load=chart[thickness]*factor
        force=load*length/1000
        flags=[]
        if edge is None:
            flags.append("appui à vérifier")
        elif minimum>edge:
            flags.append("bord trop court")
        if load>limit_punch:
            flags.append("limite poinçon dépassée")
        if load>limit:
            flags.append("limite matrice dépassée")
        if capacity and force>capacity:
            flags.append("capacité presse dépassée")
        label=", ".join(flags) or ("candidat à vérifier" if capacity else "capacité presse inconnue")
        results.append(f"V{opening}   ·   {load:.0f} kN/m   ·   {force:.0f} kN   ·   {label}")
    return "\n".join(results)


class PieceTime(QDialog):
    def __init__(self,parent,signature,thickness,radius,length,edge,count,opening,atelier):
        super().__init__(parent)
        self.setWindowTitle("Matière et temps par pièce")
        self.setMinimumWidth(720)
        self.setStyleSheet("QWidget{background:#142231;color:white;font:10pt 'Segoe UI'} QDoubleSpinBox,QComboBox,QPushButton{padding:5px;background:#30475a} QGroupBox{padding-top:16px;margin-top:8px}")
        self.settings=QSettings("JHR","PliageDemo")
        self.settings.beginGroup(signature)
        self.count=count
        self.limit_punch=getattr(parent,"profile",{}).get("load_kN_m",400)
        self.args=(thickness,length,edge)
        self.atelier=atelier
        machine=atelier["machines"][atelier["active"]]
        self.capacity=1100 if machine["name"]=="LVD Easy-Form 110/30" else None
        self.prefix=machine["name"].replace("/","_")+"/"
        self.cycle=Cycle(159,Sheet(thickness=thickness,inner_radius=radius),Tooling(opening=opening))
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel(f"{machine['name']}   ·   STEP {thickness:g} mm   ·   R{radius:g}   ·   {count} plis   ·   Montage affiché V{opening}"))
        self.material=QComboBox()
        self.material.addItems(MATERIALS)
        self.material.setCurrentText(self.settings.value("material","À renseigner"))
        layout.addWidget(self.material)
        self.compare=QLabel()
        self.compare.setMinimumHeight(92)
        layout.addWidget(self.compare)
        border="Appui à vérifier" if edge is None else f"Bord mini {edge:g} mm"
        layout.addWidget(QLabel(f"Comparaison indicative {getattr(parent,'punch_ref','D10W R1')} · Pli maxi {length:g} mm · {border}\n"
                                 "Vérifier le rayon, les longueurs et les collisions. Le montage 3D reste inchangé."))
        if hasattr(parent,"die_ref"):
            layout.addWidget(QLabel("Montage affiché   ·   "+check(atelier,parent.die_ref,parent.punch_ref,parent.stations)))
        group=QGroupBox("Hypothèses de chiffrage par pièce")
        layout.addWidget(group)
        form=QFormLayout(group)
        self.spins={}
        for key,title,default in [
            ("press","Cycle presse par pli",round(self.cycle.duration,2)),
            ("move","Reprise entre deux plis",3.3),
            ("load","Chargement",0),("unload","Déchargement",0),
            ("real","Temps réel complet par pièce, hors réglage",0),
            ("setup","Réglage initial de la série",0),
            ("change","Temps par changement d’outil",0)]:
            control=QDoubleSpinBox()
            control.setRange(.01 if key=="press" else 0,3600)
            control.setSuffix(" s")
            if key=="real":
                control.setSpecialValueText("Utiliser l’estimation")
            control.setValue(float(self.settings.value(self.prefix+key,default)))
            control.valueChanged.connect(self.update_values)
            self.spins[key]=control
            form.addRow(title,control)
        self.changes=QSpinBox()
        self.changes.setRange(0,1000000)
        self.changes.setValue(int(self.settings.value(self.prefix+"changes",0)))
        self.changes.valueChanged.connect(self.update_values)
        form.addRow("Changements sur la série hors réglage initial",self.changes)
        self.changes.setToolTip("Montage fixe · 0 changement. Saisir uniquement les changements non inclus dans le chrono.")
        self.qty=QSpinBox()
        self.qty.setRange(1,1000000)
        self.qty.setValue(int(self.settings.value("quantity",1)))
        self.qty.valueChanged.connect(self.update_values)
        form.addRow("Quantité de pièces",self.qty)
        layout.addWidget(QLabel(f"Base indicative Easy-Form 110/30 · {self.cycle.duration:.2f} s/pli, maintien 0,25 s.\n"
            "Reprise initiale issue de l’animation. Ajuster avec vos chronos. 0 s = opération exclue."))
        self.total=QLabel()
        self.total.setStyleSheet("color:#ffcb78;font-size:12pt")
        layout.addWidget(self.total)
        source=QLabel('<a style="color:#80cfff" href="https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf#page=34">LVD · Efforts et nuances p. 34–35</a>   ·   <a style="color:#80cfff" href="https://www.lvdgroup.com/en/press-brakes/stand-alone-press-brakes/easy-form">Vitesses nominales Easy-Form</a>')
        source.setOpenExternalLinks(True)
        layout.addWidget(source)
        buttons=QHBoxLayout()
        layout.addLayout(buttons)
        for label,action in (("Annuler",self.reject),("Enregistrer",self.save)):
            button=QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        self.material.currentTextChanged.connect(self.update_values)
        self.update_values()

    def update_values(self):
        self.compare.setText(estimate(self.material.currentText(),*self.args,self.capacity,self.limit_punch))
        v={k:s.value() for k,s in self.spins.items()}
        press=self.count*v["press"]
        transfers=(self.count-1)*v["move"]
        total=press+transfers+v["load"]+v["unload"]
        unit=v["real"] or total
        mode="Chrono" if v["real"] else "Estimation"
        if not v["real"] and (not v["load"] or not v["unload"]):
            mode+=" partielle"
        extra=self.changes.value()*v["change"]
        self.seconds=unit*self.qty.value()+v["setup"]+extra
        hours,rest=divmod(round(self.seconds),3600)
        minutes,seconds=divmod(rest,60)
        duration=f"{hours:d} h {minutes:02} min {seconds:02} s"
        self.summary=f"{self.material.currentText()} · Ép. {self.args[0]:g} mm   ·   {mode} {unit:.2f} s/pièce   ·   {self.qty.value()} pièce(s)   ·   {duration}"
        self.total.setText(f"Presse {press:.2f} s   ·   Reprises {transfers:.2f} s   ·   Estimation {total:.2f} s/pièce\n"
                           f"Changements d’outil {self.changes.value()} × {v['change']:g} s = {extra:g} s   ·   Série avec réglage {duration}")

    def save(self):
        self.settings.setValue(self.prefix+"changes",self.changes.value())
        self.settings.setValue("quantity",self.qty.value())
        self.settings.setValue("material",self.material.currentText())
        for key,spin in self.spins.items():
            self.settings.setValue(self.prefix+key,spin.value())
        self.settings.sync()
        self.accept()
