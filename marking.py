"""Marquage visuel aligné sur le flanc avant de chaque segment."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QImage, QPainter
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersSources import vtkPlaneSource
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkTexture


def marking(text, length, center, face, height, maximum):
    image = QImage(1024, 240, QImage.Format.Format_RGBA8888)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(75)
    painter.setFont(font)
    for dx, dy in ((-2,0),(2,0),(0,-2),(0,3),(0,0)):
        color = "#ffe4af" if dx or dy else "#17140f"
        painter.setPen(color)
        painter.drawText(image.rect().translated(dx, dy), Qt.AlignmentFlag.AlignCenter,
                         f"{text}\n{length} mm")
    painter.end()
    pixels = np.frombuffer(image.bits(), dtype=np.uint8).reshape(240,1024,4)
    data = vtkImageData()
    data.SetDimensions(1024,240,1)
    data.GetPointData().SetScalars(numpy_to_vtk(pixels[::-1].copy().reshape(-1,4), deep=True))
    texture = vtkTexture()
    texture.SetInputData(data)
    texture.InterpolateOn()
    texture.MipmapOn()
    # Maintenir la résolution des lettres en vue rasante.
    texture.SetMaximumAnisotropicFiltering(16)
    width = min(length*0.93, maximum*1024/240, 178)
    half = width*120/1024
    plane = vtkPlaneSource()
    plane.SetOrigin(center+width/2, face+0.04, height-half)
    plane.SetPoint1(center-width/2, face+0.04, height-half)
    plane.SetPoint2(center+width/2, face+0.04, height+half)
    mapper = vtkPolyDataMapper()
    mapper.SetInputConnection(plane.GetOutputPort())
    # Décalage en profondeur réservé au marquage, sans traverser les autres pièces.
    mapper.SetResolveCoincidentTopologyToPolygonOffset()
    mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-1, -4)
    actor = vtkActor()
    actor.SetMapper(mapper)
    actor.SetTexture(texture)
    actor.GetProperty().LightingOff()
    actor.GetProperty().BackfaceCullingOn()
    actor.PickableOff()
    return actor


def flank(section):
    right = max(y for y,z in section)
    levels = [z for y,z in section if right-y < 0.05]
    return right, (max(levels)+min(levels))/2, max(levels)-min(levels)
