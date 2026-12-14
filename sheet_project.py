"""Lot local de tôles. Un processus isolé par calcul de presse."""
import json
import sys
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import QProcess,QTimer,QUrl,Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QFileDialog,QLabel,QPushButton,QVBoxLayout,
    QHBoxLayout,QTableWidget,QTableWidgetItem,QHeaderView,QProgressBar,QMessageBox)


def sheet_file(source):
    if source.suffix.lower()==".json":return source
    from batch_step import read_design
    data=read_design(source)
    raw=json.dumps(data,ensure_ascii=False).encode()
    path=source.with_suffix(".json")
    with path.open("xb") as f:f.write(raw)
    return path


def calculate(window,source,folder):
    from new_sheet import NewSheet
    from sheet_pdf import export_pdf,plan_sequence
    from tool_angles import common_tools,SPRING_HIGH,SPRING_DEFAULT
    import shutil
    path=sheet_file(source)
    editor=NewSheet(window)
    editor.load_design(path,strict=True)
    d=editor.design
    if d is None:raise ValueError("Géométrie à vérifier")
    rows=editor.inventory[editor.machine.currentIndex()]
    alerts=[]
    raw=json.loads(path.read_bytes())
    if raw.get("machine")!=editor.machine.currentText():alerts.append("Machine absente")
    if d.material=="À renseigner":alerts.append("Matière et V à confirmer")
    if d.n:
        delta=SPRING_HIGH.get(d.material,SPRING_DEFAULT)[0]
        pair=common_tools(d,rows,delta,references=True)
        if not pair:alerts.append("Outillage inconnu · simulation indisponible")
        else:
            window.install_sheet(editor)
            c=window.tool_check
            if max(window.bend_lengths)>float(editor.machine.currentData()):alerts.append("Capacité dépassée")
            if c is None:alerts.append("Contrôle indisponible")
            else:
                for i,(_,tools) in sorted(c.hits.items()):
                    alerts.append(f"Pli {i+1} · {', '.join(tools)} "+c.notes.get(i,""))
                for i,(_,over,_) in sorted(c.folds.events.items()):
                    alerts.append(f"Pli {i+1} · contact entre ailes"+(" au surpliage" if over else ""))
            if "Retrait maxi" in window.plan_note.text():alerts.append("Retrait du poinçon à confirmer")
            if not rows:alerts.append("Stock inconnu")
            elif common_tools(d,rows,delta)[1]:alerts.append("Outillage à vérifier")
    else:alerts.append("Sans pli")
    out=folder/(path.stem+".pdf")
    if out.exists():raise FileExistsError("Nom de plan déjà utilisé")
    shutil.copyfile(path,folder/path.name)
    export_pdf(out,d,editor.cuts,editor.corners,editor.rep.text().strip() or path.stem,
               editor.sections,rows,plan_sequence(editor),offsets=editor.print_layout)
    return dict(pdf=out.name,folds=d.n,alerts=alerts)


def worker(window,source,folder):
    try:
        result=calculate(window,source,folder)
    except json.JSONDecodeError as exc:
        result={"error":f"JSON illisible · ligne {exc.lineno}"}
    except Exception as exc:
        result={"error":str(exc) or type(exc).__name__}
    (folder/(source.stem+".controle.txt")).write_text(json.dumps(result,ensure_ascii=False),"utf8")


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
        self.status=QLabel("Un JSON par pièce · Double-clic sur la pièce pour la modifier ou sur le PDF pour l’ouvrir.")
        box.addWidget(self.status)
        self.update_buttons()

    def update_buttons(self):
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
            if not p.is_file():continue
            if p.suffix.lower()==".json":
                try:
                    if not {"base","edges","t","v"}<=json.loads(p.read_bytes()).keys():continue
                except (ValueError,AttributeError,OSError):pass
                pieces[p.stem.lower()]=p
            elif p.suffix.lower() in (".step",".stp"):pieces.setdefault(p.stem.lower(),p)
        self.files=list(pieces.values())
        self.location.setText(str(self.folder))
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
        self.i=self.count=self.review=0
        self.stopping=False
        for i in range(len(self.files)):
            for j in (1,2,3):self.cell(i,j,"")
        self.progress.setValue(0)
        self.next_piece()

    def next_piece(self):
        if self.stopping or self.i==len(self.files):
            self.proc=None
            self.status.setText(f"{self.count} PDF · {self.review} à vérifier · {self.i-self.count} échec(s) · {len(self.files)-self.i} en attente")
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
            self.count+=1
            self.review+=bool(data["alerts"])
            self.cell(self.i,1,data["folds"])
            self.cell(self.i,2,data["pdf"])
            self.cell(self.i,3," · ".join(data["alerts"]) or "Aucun contact détecté")
            self.table.resizeRowToContents(self.i)
            self.files[self.i]=self.files[self.i].with_suffix(".json")
            self.cell(self.i,0,self.files[self.i].name)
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
        if j==2:
            item=self.table.item(i,2)
            if item and item.text():QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run/item.text())))
        elif self.files[i].suffix.lower()==".json":
            self.parent().new_sheet(path=self.files[i])

    def reject(self):
        if self.proc:
            self.stop()
            self.status.setText("Arrêt après la pièce en cours.")
        else:super().reject()
