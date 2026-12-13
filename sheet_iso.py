"""Vue axonométrique autonome pour la fiche de fabrication."""
import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkFiltersCore import vtkFeatureEdges
from vtkmodules.vtkRenderingCore import (
    vtkActor, vtkLight, vtkPolyDataMapper, vtkRenderer, vtkRenderWindow,
    vtkWindowToImageFilter,
)

from scene import actor_for, triangle_mesh


VIEWS={"Automatique":None,"Avant droit":(.48,-1.,.55),"Avant gauche":(-.48,-1.,.55),
       "Arrière droit":(.48,1.,.55),"Arrière gauche":(-.48,1.,.55),
       "Face":(0.,-1.,0.),"Dos":(0.,1.,0.),"Gauche":(-1.,0.,0.),"Droite":(1.,0.,0.)}


def iso_png(points, faces, orientation="Automatique"):
    """Image RGB sur fond blanc sans interaction avec la caméra de l’éditeur."""
    points = np.asarray(points, dtype=float)
    if not len(points) or not len(faces) or not np.isfinite(points).all():
        raise ValueError("Maillage vide ou non valide pour la vue 3D.")
    dx, dy, dz = np.ptp(points, axis=0)
    span = max(dx, dy, dz)
    if span <= 0:
        raise ValueError("Dimensions nulles pour la vue 3D.")
    points = points - (points.max(axis=0)+points.min(axis=0))/2
    data = triangle_mesh(points, faces)
    surface, _ = actor_for(data)
    prop = surface.GetProperty()
    prop.SetColor(.65, .76, .86)
    prop.SetAmbient(.38)
    prop.SetDiffuse(.68)
    prop.SetSpecular(.17)
    prop.SetInterpolationToPhong()
    renderer = vtkRenderer()
    renderer.SetBackground(1,1,1)
    renderer.AddActor(surface)

    # La plus grande dimension occupe la largeur de la fiche.
    direction = np.array(VIEWS[orientation] or ([.48,-1.,1.] if dx >= dy else [1.,.48,1.]))
    direction /= np.linalg.norm(direction)
    right = np.cross([0,0,1], direction)
    right /= np.linalg.norm(right)
    up = np.cross(direction, right)
    plane = np.column_stack((right,up))
    projected = points @ plane
    target = plane @ ((projected.min(axis=0)+projected.max(axis=0))/2)
    w, h = np.ptp(projected, axis=0)
    if min(w,h) <= 0:
        raise ValueError("Projection de la pièce dégénérée.")
    scale = min(2200/w, 1650/h)
    width, height = (int(np.ceil(v*scale))+36 for v in (w,h))
    camera = renderer.GetActiveCamera()
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(*target)
    camera.SetPosition(*(target+3*span*direction))
    camera.SetViewUp(*up)
    camera.SetParallelScale(height/(2*scale))
    for pos, power in ((direction+.65*up-.85*right,.83),(direction+right,.42)):
        light = vtkLight()
        light.SetLightTypeToSceneLight()
        light.SetPosition(*(pos*span))
        light.SetIntensity(power)
        renderer.AddLight(light)

    # Décaler localement le trait vers l’œil sans toucher aux réglages VTK globaux.
    edges = vtkFeatureEdges()
    edges.SetInputData(data)
    edges.SetFeatureAngle(25)
    edges.ColoringOff()
    mapper = vtkPolyDataMapper()
    mapper.SetInputConnection(edges.GetOutputPort())
    ink = vtkActor()
    ink.SetMapper(mapper)
    ink.SetPosition(*(direction*.65/scale))
    ink.GetProperty().SetColor(.11,.21,.31)
    ink.GetProperty().LightingOff()
    ink.GetProperty().SetLineWidth(4)
    renderer.AddActor(ink)
    renderer.ResetCameraClippingRange()

    window = vtkRenderWindow()
    window.SetOffScreenRendering(True)
    window.SetMultiSamples(0)
    window.SetSize(2*width,2*height)
    window.AddRenderer(renderer)
    try:
        window.Render()
        capture = vtkWindowToImageFilter()
        capture.SetInput(window)
        capture.ReadFrontBufferOff()
        capture.ShouldRerenderOff()
        capture.Update()
        pixels = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars())
        image = QImage(pixels.data, 2*width, 2*height, 6*width, QImage.Format.Format_RGB888)
        image = image.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation).mirrored(False, True)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise RuntimeError("Échec du rendu de la vue 3D.")
        return bytes(buffer.data())
    finally:
        window.Finalize()
