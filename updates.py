"""Mises à jour Windows sur publication d'une version stable."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QMessageBox, QPushButton

VERSION = Path(__file__).with_name("VERSION").read_text().strip()
REPO = "JoLaFripouille/jhr-bend-simulator"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"


def window_title(piece):
    return f"JHR Bend Simulator v{VERSION} · {piece}"


def version(tag):
    return tuple(map(int, tag.removeprefix("v").split(".")))


def available(releases):
    best = version(VERSION)
    result = None
    for release in releases:
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
            continue
        if version(tag) <= best:
            continue
        name = f"JHR-Bend-Setup-{tag[1:]}-x64.exe"
        url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        for asset in release["assets"]:
            digest = asset.get("digest") or ""
            if (asset["name"] == name and asset["state"] == "uploaded"
                    and asset["browser_download_url"] == url and 0 < asset["size"] < 1024**3
                    and re.fullmatch("sha256:[0-9a-f]{64}", digest)):
                best = version(tag)
                result = (tag, url, digest[7:], asset["size"])
    return result


def fetch(url):
    return urlopen(Request(url, headers={"User-Agent": "JHR-Bend/"+VERSION}), timeout=20)


def download(info):
    tag, url, digest, size = info
    folder = Path(os.environ["LOCALAPPDATA"])/"JHR"/"BendSimulator"/"updates"
    folder.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".part") as f:
        tmp = Path(f.name)
    try:
        with fetch(url) as stream, tmp.open("wb") as target:
            while chunk := stream.read(1024**2):
                if target.tell()+len(chunk) > size:
                    raise ValueError("Taille inattendue")
                h.update(chunk)
                target.write(chunk)
        if tmp.stat().st_size != size or h.hexdigest() != digest:
            raise ValueError("Contrôle SHA-256 en échec")
        dest = folder/url.rsplit("/", 1)[1]
        tmp.replace(dest)
        return dest
    finally:
        tmp.unlink(missing_ok=True)


class Result(QObject):
    ready = Signal(object)


class Job(QRunnable):
    def __init__(self, result, info):
        super().__init__()
        self.result, self.info = result, info

    def run(self):
        try:
            if self.info:
                data = download(self.info)
            else:
                with fetch(API) as stream:
                    data = available(json.loads(stream.read(4*1024**2)))
        except Exception as exc:
            data = exc
        self.result.ready.emit(data)


class UpdateButton(QPushButton):
    def __init__(self, parent):
        super().__init__("v"+VERSION, parent)
        if sys.platform == "darwin":
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            self.setToolTip("Voir les versions sur GitHub")
            self.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{REPO}/releases")))
            return
        self.setToolTip("Vérifier les mises à jour")
        self.result = Result()
        self.result.ready.connect(self.finished)
        self.info = None
        self.clicked.connect(self.choose)
        if getattr(sys, "frozen", False):
            QTimer.singleShot(3000, self.check)

    def check(self, manual=False):
        if self.isEnabled() and not self.info:
            self.start(None, manual)

    def start(self, info, manual):
        self.manual = manual
        self.setEnabled(False)
        if info:
            self.setText("Téléchargement…")
        QThreadPool.globalInstance().start(Job(self.result, info))

    def choose(self):
        if not self.info:
            self.check(True)
            return
        text = f"Installer JHR Bend {self.info[0]} ? L’application se fermera après vérification du fichier. Enregistrez votre travail avant de continuer."
        if QMessageBox.question(self, "Mise à jour", text) == QMessageBox.StandardButton.Yes:
            self.start(self.info, True)

    def finished(self, result):
        self.setEnabled(True)
        if isinstance(result, Path):
            try:
                shared = Path(sys.executable).is_relative_to(Path(os.environ["ProgramFiles"]))
                scope = "/ALLUSERS" if shared else "/CURRENTUSER"
                os.startfile(str(result), arguments=f"{scope} /SP- /SILENT /NORESTART /JHRUPDATE=1", cwd=str(result.parent))
                self.window().close()
                return
            except OSError as exc:
                result = exc
        if isinstance(result, Exception):
            self.info = None
            message = "Mise à jour indisponible. Version actuelle conservée.\n"+str(result)
            self.setToolTip(message)
            if self.manual:
                QMessageBox.warning(self, "JHR Bend", message)
        else:
            self.info = result
            if not result and self.manual:
                QMessageBox.information(self, "JHR Bend", "Aucune version stable plus récente avec installateur vérifiable.")
        if self.info:
            self.setToolTip("Installer "+self.info[0])
        self.setText("Mise à jour disponible" if self.info else "v"+VERSION)
