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
    if preset!={"material":"Aluminium","t":3,"v":24} and not (
        isinstance(preset,dict) and set(preset)=={"material","t","v"}
        and preset["material"] in ("Inox 316","Inox 304","Acier S235JRG2")
        and preset["t"]==1.5 and preset["v"] in (12,16)):
        raise ValueError("Préréglage projet invalide · vérifier matière, épaisseur et V")
    return preset


def step_data(window,source,preset):
    from batch_step import read_design
    from atelier import load
    shop=load()
    machine=shop["machines"][shop["active"]]
    from step_import import step_faces, radius_pairs, has_oblique
    geometry=step_faces(source)
    pairs=radius_pairs(geometry[1],all_angles=True)
    angled=has_oblique(pairs)
    try:
        if angled:raise ValueError("Profil à angles variables")
        if preset and preset["material"]=="Inox 316" and len(pairs)==2:
            from step_u import u_design
            data=u_design(source,geometry)
        else:
            data=read_design(source,geometry)
    except ValueError:
        from step_drawing import batch_design
        from step_u import u_design
        from step_wing import identify
        if angled:
            data=batch_design(source,geometry=geometry)
        elif len(pairs)==2:
            try:data=u_design(source,geometry)
            except ValueError:data=batch_design(source,geometry=geometry)
        else:
            data=identify(geometry) or batch_design(source,geometry=geometry)

    if data is None:return None
    if preset:
        if not any(data["edges"]):return data
        if abs(data["t"]-preset["t"])>.0001:
            raise ValueError("Épaisseur STEP différente du préréglage projet")
        data=dict(data,material=preset["material"],v=preset["v"],
                  machine=machine["name"] if window.saved_machines else "Par défaut · 3 050 mm")
    return data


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
        data=step_data(window,source,preset)
        if data is None:
            from atelier import load
            from step_drawing import export_step_pdf
            shop=load()
            return export_step_pdf(source,folder,float(shop["machines"][shop["active"]]["length"]))
        if preset:
            if not any(data["edges"]):return dict(pdf="",folds=0,alerts=["Sans pli · ignorée"])
            alerts.append(f'{data["material"]} {data["t"]:g} mm · V{data["v"]:g}')
    else:
        data=json.loads(path.read_bytes())
    if (data.get("step_mesh") or {}).get("graph"):
        window.install_graph(data,requested_v=data.get("v"))
        alerts.extend([window.part.design.note,"Plan par panneaux non pris en charge · faisabilité non validée"])
        c=window.tool_check
        if c is None:alerts.append("Contrôle indisponible")
        else:
            alerts.extend(f"Pli {i+1} · {', '.join(names)}" for i,(_,names) in sorted(c.hits.items()))
            alerts.extend(f"Pli {i+1} · contact entre ailes" for i in sorted(c.folds.events))
            if getattr(c,"failed",0):alerts.append("Essais incomplets")
        return dict(pdf="",folds=len(window.order),alerts=alerts)
    if source.suffix.lower() in (".step",".stp"):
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
    if d.material=="Inox 316":
        alerts.append(d.note+" · faisabilité non validée")
        if d.n and not (d.step_mesh or {}).get("radius"):
            return dict(pdf="",folds=d.n,alerts=alerts+["Rayon source absent · plan non généré"])
    order=d.bend_order()
    flips=None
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
            d=editor.design
            d.mounted=(window.punch_ref,window.die_angle,window.die_ref)
            order=list(window.order)
            flips=[key in window.punch_flips for key in order]
            c=window.tool_check
            if max(window.bend_lengths)>float(editor.machine.currentData()) and "Capacité dépassée" not in alerts:
                alerts.append("Capacité dépassée")
            if c is None:
                flips=None
                alerts.append("Contrôle indisponible")
            else:
                if getattr(c,"failed",0):alerts.append("Essais incomplets")
                for i,(_,tools) in sorted(c.hits.items()):
                    alerts.append(f"Pli {i+1} · {', '.join(tools)} "+c.notes.get(i,""))
                for i,(_,over,_) in sorted(c.folds.events.items()):
                    alerts.append(f"Pli {i+1} · contact entre ailes"+(" au surpliage" if over else ""))
            if "Retrait maxi" in window.plan_note.text():alerts.append("Retrait du poinçon à confirmer")
            if not rows:alerts.append("Stock inconnu")
            elif any(sum(n*max(q-held,0) for k,r,n,q,held in rows if (k,r)==(kind,ref))<max(window.bend_lengths)
                     for kind,ref in (("Poinçon",window.punch_ref),("Matrice",window.die_ref))):
                alerts.append("Outillage à vérifier")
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
                order=order,punch_flips=flips,radius=d.r,
                search="Recherche non exhaustive" if flips is not None else "Simulation indisponible")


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
        actions=QHBoxLayout()
        box.addLayout(actions)
        self.simulate_button=QPushButton("Simuler la pièce")
        self.simulate_button.clicked.connect(self.simulate)
        self.simulate_button.setDefault(True)
        actions.addWidget(self.simulate_button)
        self.pdf_button=QPushButton("Ouvrir le PDF")
        self.pdf_button.clicked.connect(self.open_pdf)
        actions.addWidget(self.pdf_button)
        actions.addStretch()
        close=QPushButton("Fermer")
        close.clicked.connect(self.close)
        actions.addWidget(close)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.currentCellChanged.connect(self.update_buttons)
        self.progress=QProgressBar()
        box.addWidget(self.progress)
        self.status=QLabel("Double-clic sur un STEP pour simuler, sur un JSON pour modifier ou sur le PDF pour l’ouvrir.")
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

    def update_buttons(self,*_):
        i=self.table.currentRow()
        self.simulate_button.setEnabled(0<=i<len(self.files) and not self.proc)
        item=self.table.item(i,2) if i>=0 else None
        self.pdf_button.setEnabled(bool(item and item.text() and self.run and not self.proc))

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
        plans=self.folder/"Plans"
        runs=[d for d in plans.iterdir() if d.is_dir() and any(d.glob("*.pdf"))] if plans.is_dir() else []
        self.run=max(runs,key=lambda d:max(f.stat().st_mtime for f in d.glob("*.pdf")),default=None)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.files))
        for i,p in enumerate(self.files):
            self.cell(i,0,p.name)
            if self.run:
                pdf=self.run/(p.stem+".pdf")
                if pdf.is_file():
                    self.cell(i,2,pdf.name)
                    self.cell(i,3,"Plan existant · "+self.run.name)
        if self.files:self.table.setCurrentCell(0,0)
        self.progress.setRange(0,max(1,len(self.files)))
        self.progress.setValue(0)
        self.status.setText(f"{len(self.files)} pièce(s) · Double-clic sur un STEP pour simuler, sur un JSON pour modifier ou sur le PDF pour l’ouvrir.")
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
        proc.finished.connect(lambda code,status:self.piece_finished(proc,code))
        proc.errorOccurred.connect(lambda err:self.piece_finished(proc,-1) if err==QProcess.ProcessError.FailedToStart else None)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.setStandardOutputFile(QProcess.nullDevice())
        args=[] if getattr(sys,"frozen",False) else ["-B",str(Path(__file__).with_name("jhr_bend.py").resolve())]
        proc.start(sys.executable,args+["--batch-piece",str(p),str(self.run)])
        QTimer.singleShot(180000,proc,lambda:proc.kill() if proc.state()==QProcess.ProcessState.Running else None)

    def piece_finished(self,proc,code):
        from shiboken6 import isValid
        if self.proc is not proc or not isValid(proc) or not isValid(self):return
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

        except (OSError,ValueError,KeyError) as exc:self.cell(self.i,3,"Échec · "+str(exc))
        self.i+=1
        self.progress.setValue(self.i)
        self.next_piece()

    def stop(self):
        self.stopping=True
        self.controls[4].setEnabled(False)

    def open_path(self,path):
        if not path or not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.status.setText("Ouverture impossible · "+str(path or "Aucun plan disponible"))

    def open_history(self):
        self.open_path(self.folder/"Plans")

    def open_folder(self):
        self.open_path(self.run)

    def open_pdf(self):
        item=self.table.item(self.table.currentRow(),2)
        if self.run and item and item.text():self.open_path(self.run/item.text())
        else:self.status.setText("Aucun PDF pour cette pièce. Utilisez Simuler la pièce.")

    def inspect(self,i,j):
        if self.proc:return
        self.table.setCurrentCell(i,j)
        if j==2 and self.pdf_button.isEnabled():self.open_pdf()
        elif self.files[i].suffix.lower()==".json":self.parent().new_sheet(path=self.files[i])
        else:self.simulate()

    def simulate(self):
        from new_sheet import NewSheet
        i=self.table.currentRow()
        if self.proc or i<0:return
        source=self.files[i]
        window=self.parent()
        editor=NewSheet(window)
        try:
            self.status.setText("Lecture de "+source.name)
            self.status.repaint()
            data=None
            if source.suffix.lower()!=".json":
                data=step_data(window,source,project_preset(source))
                if not data or not any(data["edges"]):raise ValueError("Aucun pli simulable reconnu.")
                if (data.get("step_mesh") or {}).get("graph"):
                    with window.simulation_progress(self,"Préparation des panneaux"):
                        window.install_graph(data,requested_v=data.get("v"))
                    editor.deleteLater()
                    self.accept()
                    return
            editor.load_design(source,strict=True,import_data=data)
            if not editor.design or not editor.design.n:raise ValueError("Pièce sans pli.")
            editor.simulate()
            if window.editor is editor:
                self.accept()
                return
            self.status.setText("Simulation indisponible · "+source.name)
        except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
            self.status.setText(f"{source.name} · {exc}")
        editor.deleteLater()

    def reject(self):
        if self.proc:
            self.stop()
            self.status.setText("Arrêt après la pièce en cours.")
        super().reject()
