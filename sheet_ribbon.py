"""Bandeau des commandes de création de tôle."""
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QPen
from PySide6.QtWidgets import QFrame,QHBoxLayout,QToolButton,QMenu


def icon(lines, dots=(), ring=False):
    pix=QPixmap(60,60)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2,2)
    p.setPen(QPen(QColor("#bde3fc"),1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    for line in lines:
        for i in range(0,len(line)-2,2):
            p.drawLine(*line[i:i+4])
    if ring:p.drawEllipse(4,4,22,22)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#54e0cf"))
    for x,y in dots:p.drawRect(x-2,y-2,4,4)
    p.end()
    return QIcon(pix)


def ribbon(owner):
    bar=QFrame()
    bar.setObjectName("tools")
    bar.setStyleSheet("""
        QFrame#tools{background:#101d29;border-bottom:1px solid #33495b}
        QToolButton{background:transparent;color:#e3eff7;border:0;border-bottom:3px solid transparent;padding:4px 8px;font:9pt 'Segoe UI'}
        QToolButton:hover{background:#263e51}
        QToolButton:checked{background:#254859;border-bottom:3px solid #54e0cf;color:white}
        QToolButton:disabled{color:#697e90}
        """)
    row=QHBoxLayout(bar)
    row.setContentsMargins(5,3,5,3)
    row.setSpacing(2)
    def item(name,callback,lines,dots=(),toggle=False,ring=False,tip=None):
        b=QToolButton()
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setIcon(icon(lines,dots,ring))
        b.setIconSize(QSize(26,26))
        b.setText(name)
        b.setToolTip(tip or name)
        b.setCheckable(toggle)
        if callback is not None:b.clicked.connect(callback)
        row.addWidget(b)
        return b
    def divider():
        rule=QFrame()
        rule.setFixedSize(1,38)
        rule.setStyleSheet("background:#364d5e")
        row.addSpacing(5)
        row.addWidget(rule)
        row.addSpacing(5)
    item("Ouvrir",owner.load,[(3,24,3,6,12,6,15,10,25,10,25,13),(3,24,8,13,28,13,23,24,3,24)])
    save=item("Enregistrer",owner.save,[(4,4,22,4,26,8,26,26,4,26,4,4),(9,4,9,12,20,12,20,4),(9,26,9,17,21,17,21,26)])
    from PySide6.QtWidgets import QMenu
    from PySide6.QtGui import QShortcut
    menu=QMenu(save)
    menu.addAction("Enregistrer sous…",lambda:owner.save(save_as=True))
    save.setMenu(menu)
    save.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
    save.setToolTip("Enregistrer · Ctrl+S")
    QShortcut("Ctrl+S",owner,activated=owner.save)
    QShortcut("Ctrl+Shift+S",owner,activated=lambda:owner.save(save_as=True))
    divider()
    owner.draw_button=item("Traçage",owner.toggle,[(4,22,11,7,20,20,26,6)],[(4,22),(11,7),(20,20),(26,6)],True,tip="Traçage tôle · Échap pour désélectionner")
    owner.reverse_button=item("Inverser pli",lambda checked:owner.activate_cut(5 if checked else 0),[(3,15,13,15,13,3),(13,19,13,26),(18,5,24,10,24,21,19,26),(17,20,19,26,26,25)],[(13,15)],toggle=True,tip="Cliquer sur un pli ou son aile dans la coupe")
    owner.remove_button=item("Retirer un pli",lambda checked:owner.activate_cut(4 if checked else 0),[(4,8,4,23,24,23),(15,10,26,10)],[(4,8)],toggle=True,tip="Sélectionner un pli dans la coupe pour le retirer")
    divider()
    owner.dim_button=item("Cote",lambda checked:owner.activate_cut(6 if checked else 0),[(3,6,3,24),(27,6,27,24),(3,14,27,14),(8,10,3,14,8,18),(22,10,27,14,22,18)],toggle=True,tip="Cliquer sur un pan incliné pour ajouter ou retirer une cote X ou Y")
    owner.cut_buttons={4:owner.remove_button,5:owner.reverse_button,6:owner.dim_button}
    for i,name,lines,dots in [
        (2,"Rectangle",[(4,7,26,7,26,23,4,23,4,7)],[(4,7),(26,23)]),
        (3,"Perçage",[(10,15,20,15),(15,10,15,20)],[(15,15)]),
        (1,"Coupe",[(5,5,5,25),(25,5,25,25),(2,15,10,15),(13,15,17,15),(20,15,28,15),(2,9,5,5,8,9),(22,9,25,5,28,9)],[(5,15),(25,15)])]:
        owner.cut_buttons[i]=item(name,lambda checked,n=i:owner.activate_cut(n if checked else 0),lines,dots,True,i==3)
    item("Annuler découpe",owner.undo_cut,[(11,5,4,12,11,19),(4,12,19,12,25,16,25,22,18,26)],tip="Annuler la dernière découpe ou le premier point")
    item("Coins du bac",owner.corner_dialog,[(4,26,4,4,26,4),(12,26,12,16),(16,12,26,12)],[(12,12)],tip="Jeu des ailes et dégagements de pliage")
    row.addStretch()
    simulate=item("Simuler",owner.simulate,[(7,4,26,15,7,26,7,4)])
    export=item("Export",None,[(4,17,4,26,26,26,26,17),(15,20,15,3),(8,10,15,3,22,10)],tip="Choisir le format d’export")
    menu=QMenu(export)
    menu.setStyleSheet("QMenu{background:#142231;color:white;border:1px solid #364d5e} QMenu::item{padding:8px 18px} QMenu::item:selected{background:#30526b}")
    menu.addAction("STEP · Tôle pliée").triggered.connect(lambda:owner.export("step"))
    menu.addAction("DXF · Développé").triggered.connect(lambda:owner.export("dxf"))
    menu.addAction("PDF · Plan de pliage A3").triggered.connect(lambda:owner.export("pdf"))
    export.setMenu(menu)
    export.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    owner.output_buttons=[simulate,export]
    owner.preview_button=item("Détacher 3D",lambda:owner.dock.attach() if owner.dock.isFloating() else owner.dock.setFloating(True),[(3,9,15,3,27,9,27,22,15,28,3,22,3,9,15,15,27,9),(15,15,15,28)],[(15,15)])
    return bar


def preview_ribbon(view,actions,home):
    st=view.stretch
    st.label.hide()
    st.amount.setFixedWidth(108)
    st.toggle.setText("Décaler")
    st.toggle.setToolTip("Décaler une face · Ctrl+clic ajoute ou retire une face")
    home.setText("Cadrer")
    st.flip.setText("Inverser")
    st.ok.setText("OK")
    st.all_button=QToolButton()
    st.all_button.setText("Coplanaires")
    st.all_button.setEnabled(False)
    st.all_button.setToolTip("Étendre la sélection aux faces et chants situés sur les mêmes plans")
    st.all_button.clicked.connect(st.select_all)
    actions.insertWidget(actions.indexOf(st.flip),st.all_button)
    actions.insertWidget(actions.indexOf(st.flip),st.align)
    st.cancel=QToolButton()
    st.cancel.setText("Annuler")
    st.cancel.setToolTip("Abandonner le déplacement (Échap)")
    st.cancel.clicked.connect(lambda:st.toggle.setChecked(False))
    actions.addWidget(st.cancel)
    view.fullscreen=QToolButton()
    view.fullscreen.setText("Plein écran")
    view.fullscreen.setToolTip("Plein écran · F11 pour basculer, Échap pour revenir")
    view.fullscreen.clicked.connect(st.owner.dock.toggle_full)
    actions.addWidget(view.fullscreen)
    view.fullscreen.hide()
    actions.setSpacing(2)
    for btn,lines in [
        (view.unfold.button,[(2,22,10,9,20,22,28,9),(3,26,27,26)]),
        (home,[(3,11,3,3,11,3),(19,3,27,3,27,11),(3,19,3,27,11,27),(19,27,27,27,27,19),(10,15,20,15),(15,10,15,20)]),
        (view.fullscreen,[(3,11,3,3,11,3),(19,3,27,3,27,11),(3,19,3,27,11,27),(19,27,27,27,27,19)]),
        (st.toggle,[(3,8,12,4,12,23,3,27,3,8),(12,14,28,14),(22,8,28,14,22,20)]),
        (st.all_button,[(4,4,13,4,13,13,4,13,4,4),(17,4,26,4,26,13,17,13,17,4),(4,17,13,17,13,26,4,26,4,17),(17,17,26,17,26,26,17,26,17,17)]),
        (st.align,[(4,4,26,4),(5,9,13,9,13,26,5,26,5,9),(18,9,25,9,25,19,18,19,18,9)]),
        (st.flip,[(3,10,26,10,20,4),(27,20,4,20,10,26)]),
        (st.ok,[(4,15,12,23,27,6)]),(st.cancel,[(6,6,24,24),(24,6,6,24)])]:
        btn.setIcon(icon(lines))
        btn.setIconSize(QSize(22,22))
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        btn.setStyleSheet("""QToolButton{background:#101d29;color:#e3eff7;border:0;border-bottom:2px solid transparent;padding:2px 3px;font:9pt 'Segoe UI'}
        QToolButton:hover{background:#263e51} QToolButton:checked{background:#254859;border-bottom:2px solid #54e0cf}
        QToolButton:disabled{color:#758a9c}""")
        actions.setStretch(actions.indexOf(btn),1)
    for control in (st.all_button,st.align,st.flip,st.ok,st.cancel):
        control.hide()
        st.toggle.toggled.connect(control.setVisible)
    for control in (view.unfold.button,home):
        st.toggle.toggled.connect(control.setHidden)
    for widget in (view,st.canvas,st.amount,st.amount.lineEdit(),st.toggle,st.cancel,
                   st.flip,st.all_button,st.align,st.ok,st.owner,st.owner.dock):
        widget.installEventFilter(st)
