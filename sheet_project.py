"""Lot local de tôles. Un processus isolé par calcul de presse."""
import json
import sys
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import QProcess,QTimer,QUrl,Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QFileDialog,QLabel,QPushButton,QVBoxLayout,
    QHBoxLayout,QTableWidget,QTableWidgetItem,QHeaderView,QProgressBar,QMessageBox)


PROJECT_SETTINGS="jhr-bend-project.json"


def project_preset(source):
    settings=source.parent/PROJECT_SETTINGS
    if not settings.is_file():return None
    preset=json.loads(settings.read_text(encoding="utf-8-sig"))
    if preset!={"material":"Aluminium","t":3,"v":24}:
        raise ValueError("Préréglage projet invalide · attendu Aluminium 3 mm V24")
    return preset


def check_order(window, editor, initial):
    """Tester les retours avant la fermeture du profil, sur le même montage."""
    from croquage_review import Candidate, remember, score
    from sheet_collision import ToolCheck
    if not initial or not score(initial) or not getattr(editor.design, "step_mesh", None):
        return initial
    d=editor.design
    order=d.bend_order()
    lips=[key for key in order if key[1]==1]
    short=[key for key in order if key[0]>=2 and len(d.edges[key[0]])==1]
    wall=[key for key in order if key[1]==0 and len(d.edges[key[0]])==2]
    ends=[key for key in order if key[0]<2]
    if not lips or len(wall)!=1 or len(short)!=1:
        return initial
    candidate=Candidate(window, short+lips+wall+ends if ends else lips+short+wall, set())
    check=ToolCheck(candidate)
    if check.scan(candidate,limit=score(initial)) and score(check)<score(initial):
        remember(editor,candidate.part)
        return check
    return initial


def calculate(window,source,folder):
    source,folder=Path(source),Path(folder)
    if source.parent.resolve()==folder.resolve():
        raise ValueError("Choisir un dossier de sortie distinct des sources.")
    folder.mkdir(parents=True,exist_ok=True)
    out=folder/(source.stem+".pdf")
    if out.exists():raise FileExistsError("Nom de plan déjà utilisé")
    path=source
    preset=project_preset(source)
    alerts=[]
    if source.suffix.lower() in (".step",".stp"):
        from batch_step import read_design
        from atelier import load
        shop=load()
        machine=shop["machines"][shop["active"]]
        capacity=float(machine["length"])
        try:
            data=read_design(source)
        except ValueError:
            from step_drawing import batch_design,export_step_pdf
            data=batch_design(source)
            if data is None:return export_step_pdf(source,folder,capacity)
        if preset:
            if not any(data["edges"]):return dict(pdf="",folds=0,alerts=["Sans pli · ignorée"])
            if abs(data["t"]-preset["t"])>.0001:
                raise ValueError("Épaisseur STEP différente du préréglage 3 mm")
            data=dict(data,material=preset["material"],v=preset["v"],
                      machine=machine["name"] if window.saved_machines else "Par défaut · 3 050 mm")
            alerts.append("Aluminium 3 mm · V24 · rayon estimé")
        path=folder/(source.stem+".json")
        with path.open("x",encoding="utf8") as f:json.dump(data,f,ensure_ascii=False)
    from new_sheet import NewSheet
    from sheet_pdf import export_pdf,plan_sequence
    from tool_angles import common_tools,punches,SPRING_HIGH,SPRING_DEFAULT
    import shutil
    editor=NewSheet(window)
    editor.load_design(path,strict=True)
    d=editor.design
    if d is None:raise ValueError("Géométrie à vérifier")
    rows=editor.inventory[editor.machine.currentIndex()]
    raw=json.loads(path.read_bytes())
    if raw.get("machine")!=editor.machine.currentText():alerts.append("Machine absente")
    if d.material=="À renseigner":alerts.append("Matière et V à confirmer")
    if d.n:
        delta=SPRING_HIGH.get(d.material,SPRING_DEFAULT)[0]
        pair=common_tools(d,rows,delta,references=True)
        longest=max(sum(d.half[1-i//2]) for i,edge in enumerate(d.edges) if edge)
        if longest>float(editor.machine.currentData()):alerts.append("Capacité dépassée")
        if pair:
            angle=min(180-abs(turn) for edge in d.edges for _,turn in edge)
            punch_angle=next(pa for ref,_,pa,_ in punches() if ref==pair[0])
            if max(pair[1],punch_angle)>round(angle,5)-delta:
                alerts.append("Angle incompatible avec le surpliage estimé")
                pair=None
                d.mounted=None
        if not pair:alerts.append("Outillage inconnu · simulation indisponible")
        else:
            window.install_sheet(editor)
            if (window.punch_ref,window.die_angle,window.die_ref)!=pair:
                raise ValueError("Montage différent de la sélection du plan")
            d.mounted=pair
            c=check_order(window,editor,window.tool_check)
            if max(window.bend_lengths)>float(editor.machine.currentData()) and "Capacité dépassée" not in alerts:
                alerts.append("Capacité dépassée")
            if c is None:alerts.append("Contrôle indisponible")
            else:
                for i,(_,tools) in sorted(c.hits.items()):
                    alerts.append(f"Pli {i+1} · {', '.join(tools)} "+c.notes.get(i,""))
                for i,(_,over,_) in sorted(c.folds.events.items()):
                    alerts.append(f"Pli {i+1} · contact entre ailes"+(" au surpliage" if over else ""))
            if "Retrait maxi" in window.plan_note.text():alerts.append("Retrait du poinçon à confirmer")
            if not rows:alerts.append("Stock inconnu")
            elif common_tools(d,rows,delta)[1]:alerts.append("Outillage à vérifier")
    elif preset:return dict(pdf="",folds=0,alerts=["Sans pli · ignorée"])
    else:alerts.append("Sans pli")
    if path==source:
        with path.open("rb") as src,(folder/path.name).open("xb") as dst:
            shutil.copyfileobj(src,dst)
    if getattr(d,"step_mesh",None):
        from sheet_playback import Sequence
        from sheet_contacts import FoldContacts
        seq=Sequence(d,editor.cuts,editor.corners)
        flat=seq.frame(0)
        scan=FoldContacts(seq)
        if any(scan.detect(i,flat) for i in range(d.n)):
            alerts.append("Recouvrement à plat · contrôler les angles")
        if path==source and d.material=="Aluminium" and d.t==3 and d.v==24:
            alerts.insert(0,"Aluminium 3 mm · V24 · rayon estimé")
        if max(d.flat)>4000:alerts.append("Développé supérieur à 4 m")
        d.batch_notes=[msg for msg in alerts if not msg.startswith("Pli ")]
        for term in ("poinçon","matrice","contact entre ailes"):
            nums=[msg.split()[1] for msg in alerts if msg.startswith("Pli ") and term in msg]
            if nums:d.batch_notes.append(("" if term.startswith("contact") else "Contact ")+term+" · plis "+", ".join(nums))
    export_pdf(out,d,editor.cuts,editor.corners,editor.rep.text().strip() or path.stem,
               editor.sections,rows,plan_sequence(editor),offsets=editor.print_layout)
    return dict(pdf=out.name,folds=d.n,alerts=alerts,flat=d.flat.tolist(),
                tools=getattr(d,"mounted",None),
                order=(plan_sequence(editor) or (d.bend_order(),None))[0],radius=d.r)


def worker(window,source,folder):
    if source.parent.resolve()==folder.resolve():
        raise ValueError("Choisir un dossier de sortie distinct des sources.")
    folder.mkdir(parents=True,exist_ok=True)
    report=folder/(source.stem+".controle.txt")
    if report.exists():raise FileExistsError("Contrôle déjà présent")
    try:
        result=calculate(window,source,folder)
    except json.JSONDecodeError as exc:
        result={"error":f"JSON illisible · ligne {exc.lineno}"}
    except Exception as exc:
        result={"error":str(exc) or type(exc).__name__}
    with report.open("x",encoding="utf8") as f:json.dump(result,f,ensure_ascii=False)


class Project(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Projet de tôles")
        self.resize(930,560)
        self.folder=self.run=self.proc=None
        self.files=[]
        box=QVBoxLayout(self)
        self.location=QLabel("Choisis un dossier de projet, puis ajoute tes tôles.")
        box.addWidget(self.location)
        bar=QHBoxLayout()
        box.addLayout(bar)
        self.controls=[]
        for title,slot in [("Dossier projet…",self.choose),("Ajouter des tôles…",self.add),
                           ("Actualiser",self.reload),("Générer les plans",self.start),
                           ("Arrêter après cette pièce",self.stop),("Voir les plans",self.open_folder)]:
            button=QPushButton(title)
            button.clicked.connect(slot)
            bar.addWidget(button)
            self.controls.append(button)
        self.preset_button=QPushButton("Alu 3 mm · V24")
        self.preset_button.clicked.connect(self.apply_preset)
        bar.addWidget(self.preset_button)
        self.history=QPushButton("Historique des plans")
        self.history.clicked.connect(self.open_history)
        bar.addWidget(self.history)
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(["Pièce","Plis","PDF","Contrôle indicatif"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.inspect)
        box.addWidget(self.table)
        self.progress=QProgressBar()
        box.addWidget(self.progress)
        self.status=QLabel("Double-clic sur un JSON pour modifier la pièce ou sur un PDF pour ouvrir le plan.")
        box.addWidget(self.status)
        self.update_buttons()

    def apply_preset(self):
        if not self.folder or self.proc:return
        target=self.folder/PROJECT_SETTINGS
        try:
            if target.exists():
                project_preset(self.folder/"piece.step")
                return
            with target.open("x", encoding="utf8") as file:
                json.dump(dict(material="Aluminium",t=3,v=24),file)
            self.reload()
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Préréglage",str(exc))

    def update_buttons(self):
        self.preset_button.setEnabled(bool(self.folder and not self.proc and
                                          not (self.folder/PROJECT_SETTINGS).exists()))
        self.history.setEnabled(bool(self.folder and (self.folder/"Plans").is_dir()))
        for b,ok in zip(self.controls,[True,self.folder,self.folder,self.files,False,self.run]):
            b.setEnabled(bool(ok) if not self.proc else b==self.controls[4])

    def choose(self):
        name=QFileDialog.getExistingDirectory(self,"Ouvrir ou créer un dossier de projet")
        if name:
            self.folder=Path(name)
            self.run=None
            self.reload()

    def add(self):
        import shutil
        names,_=QFileDialog.getOpenFileNames(self,"Ajouter des pièces","","Tôles (*.json *.step *.stp)")
        failed=[]
        for name in names:
            src=Path(name)
            target=self.folder/src.name
            if target==src:continue
            if any(target.with_suffix(s).exists() for s in (".step",".stp",".json")):
                failed.append(src.name)
                continue
            try:
                with src.open("rb") as f,target.open("xb") as out:shutil.copyfileobj(f,out)
            except OSError:failed.append(src.name)
        self.reload()
        if failed:QMessageBox.warning(self,"Fichiers ignorés","Nom déjà utilisé ou copie impossible\n"+"\n".join(failed))

    def reload(self):
        pieces={}
        for p in sorted(self.folder.iterdir()):
            if not p.is_file() or p.name.lower()==PROJECT_SETTINGS:continue
            if p.suffix.lower()==".json":
                try:
                    if not {"base","edges","t","v"}<=json.loads(p.read_bytes()).keys():continue
                except (ValueError,AttributeError,OSError):pass
                pieces[p.stem.lower()]=p
            elif p.suffix.lower() in (".step",".stp"):pieces.setdefault(p.stem.lower(),p)
        self.files=list(pieces.values())
        self.location.setText(str(self.folder))
        if (self.folder/PROJECT_SETTINGS).exists():
            try:
                project_preset(self.folder/"piece.step")
                self.location.setText(f"{self.folder} · STEP aluminium 3 mm V24 · plats ignorés")
            except (ValueError,OSError) as exc:
                self.location.setText(f"{self.folder} · {exc}")
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.files))
        for i,p in enumerate(self.files):self.cell(i,0,p.name)
        self.progress.setRange(0,max(1,len(self.files)))
        self.progress.setValue(0)
        self.status.setText(f"{len(self.files)} pièce(s) · Double-clic sur un JSON pour modifier la pièce ou sur un PDF pour ouvrir le plan.")
        self.update_buttons()

    def cell(self,i,j,text):
        item=QTableWidgetItem(str(text))
        item.setToolTip(str(text))
        self.table.setItem(i,j,item)

    def start(self):
        if self.proc or not self.files:return
        self.run=self.folder/"Plans"/datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
        try:self.run.mkdir(parents=True)
        except OSError as exc:
            self.run=None
            QMessageBox.warning(self,"Projet",str(exc))
            return
        self.i=self.count=self.review=self.skipped=0
        self.stopping=False
        for i in range(len(self.files)):
            for j in (1,2,3):self.cell(i,j,"")
        self.progress.setValue(0)
        self.next_piece()

    def next_piece(self):
        if self.stopping or self.i==len(self.files):
            self.proc=None
            self.status.setText(f"{self.count} PDF · {self.review} à vérifier · {self.skipped} ignorée(s) · {self.i-self.count-self.skipped} échec(s) · {len(self.files)-self.i} en attente")
            self.update_buttons()
            return
        p=self.files[self.i]
        self.status.setText(f"Calcul {self.i+1}/{len(self.files)} · {p.name}")
        self.table.selectRow(self.i)
        self.cell(self.i,3,"Calcul en cours…")
        proc=self.proc=QProcess(self)
        self.update_buttons()
        proc.finished.connect(lambda code,status:self.done(proc,code))
        proc.errorOccurred.connect(lambda err:self.done(proc,-1) if err==QProcess.ProcessError.FailedToStart else None)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.setStandardOutputFile(QProcess.nullDevice())
        args=[] if getattr(sys,"frozen",False) else ["-B",str(Path(__file__).with_name("jhr_bend.py").resolve())]
        proc.start(sys.executable,args+["--batch-piece",str(p),str(self.run)])
        QTimer.singleShot(180000,proc,lambda:proc.kill() if proc.state()==QProcess.ProcessState.Running else None)

    def done(self,proc,code):
        if self.proc is not proc:return
        proc.deleteLater()
        result=self.run/(self.files[self.i].stem+".controle.txt")
        try:
            if code!=0:raise ValueError("Calcul interrompu")
            data=json.loads(result.read_bytes())
            if "error" in data:raise ValueError(data["error"])
            if data["pdf"]:
                if not (self.run/data["pdf"]).is_file():raise ValueError("PDF absent")
                self.count+=1
                self.review+=bool(data["alerts"])
            else:self.skipped+=1
            self.cell(self.i,1,data["folds"])
            self.cell(self.i,2,data["pdf"])
            model=self.run/(self.files[self.i].stem+".json")
            note="Aucun contact détecté" if model.is_file() else "Pièce finie · sans simulation"
            self.cell(self.i,3," · ".join(data["alerts"]) or note)
            self.table.resizeRowToContents(self.i)
            if self.files[self.i].suffix.lower()!=".json" and model.is_file():
                self.files[self.i]=model
                self.cell(self.i,0,model.name)
        except (OSError,ValueError,KeyError) as exc:self.cell(self.i,3,"Échec · "+str(exc))
        self.i+=1
        self.progress.setValue(self.i)
        self.next_piece()

    def stop(self):
        self.stopping=True
        self.controls[4].setEnabled(False)

    def open_history(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder/"Plans")))

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run)))

    def inspect(self,i,j):
        if self.proc:return
        if j==2 or self.files[i].suffix.lower()!=".json":
            item=self.table.item(i,2)
            if item and item.text():QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run/item.text())))
        elif self.files[i].suffix.lower()==".json":
            self.parent().new_sheet(path=self.files[i])

    def reject(self):
        if self.proc:
            self.stop()
            self.status.setText("Arrêt après la pièce en cours.")
        else:super().reject()
