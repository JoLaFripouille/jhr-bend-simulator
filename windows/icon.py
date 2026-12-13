from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from PIL import Image

app = QApplication([])
image = QIcon("jhr-bend.svg").pixmap(256,256).toImage()
Image.fromqimage(image).save("windows/jhr-bend.ico",sizes=[(s,s) for s in (16,24,32,48,64,128,256)])
