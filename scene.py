"""Adaptateur VTK. Le moteur de pliage reste indépendant de Qt et de VTK."""

from itertools import product

import vtkmodules.vtkInteractionStyle  # Enregistre les implémentations VTK.
import vtkmodules.vtkRenderingOpenGL2
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkFiltersCore import vtkPolyDataNormals, vtkTriangleFilter
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkRenderer

from geometry import die_profile, punch_profile


COLORS = {
    "sheet": (0.73, 0.81, 0.91),
    "punch_a": (0.99, 0.64, 0.24),
    "punch_b": (0.99, 0.64, 0.24),
    "die_a": (0.28, 0.65, 0.58),
    "die_b": (0.28, 0.65, 0.58),
}


def prism(faces, boundary, span):
    """Maille fermée. Les faces de capotage sont données dans le plan YZ."""
    points = vtkPoints()
    cells = vtkCellArray()
    indices = {}

    def add_face(vertices):
        cells.InsertNextCell(len(vertices))
        for vertex in vertices:
            if vertex not in indices:
                indices[vertex] = points.InsertNextPoint(*vertex)
            cells.InsertCellPoint(indices[vertex])

    left, right = span
    for face in faces:
        add_face([(left, y, z) for y, z in reversed(face)])
        add_face([(right, y, z) for y, z in face])
    for (y1, z1), (y2, z2) in zip(boundary, (*boundary[1:], boundary[0])):
        add_face([(left, y1, z1), (left, y2, z2), (right, y2, z2), (right, y1, z1)])
    data = vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(cells)
    return data


def actor_for(data):
    triangles = vtkTriangleFilter()
    triangles.SetInputData(data)
    normals = vtkPolyDataNormals()
    normals.SetInputConnection(triangles.GetOutputPort())
    normals.AutoOrientNormalsOn()
    mapper = vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    actor = vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetSpecular(0.18)
    actor.GetProperty().SetSpecularPower(24)
    return actor, triangles


def triangle_mesh(vertices, triangles):
    points = vtkPoints()
    points.SetDataTypeToDouble()
    for point in vertices:
        points.InsertNextPoint(*point)
    cells = vtkCellArray()
    for triangle in triangles:
        cells.InsertNextCell(3)
        for index in triangle:
            cells.InsertCellPoint(int(index))
    data = vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(cells)
    return data


class Scene(QVTKRenderWindowInteractor):
    def __init__(self, parent, sheet, tooling, setup, frame):
        super().__init__(parent)
        self.sheet = sheet
        self.renderer = vtkRenderer()
        self.renderer.SetBackground(0.10, 0.14, 0.18)
        self.renderer.SetBackground2(0.18, 0.23, 0.29)
        self.renderer.GradientBackgroundOn()
        window = self.GetRenderWindow()
        window.AddRenderer(self.renderer)
        window.SetMultiSamples(0)
        window.GetInteractor().SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        self.actors = {}
        self.tool_lengths = {}
        self.joints = []
        self.plate_source = None
        for key in COLORS:
            if key == "sheet":
                data = self.plate_mesh(frame)
            else:
                profile = punch_profile(tooling) if key.startswith("punch") else die_profile(tooling)
                segment = getattr(setup, key)
                self.tool_lengths[key] = segment.length
                data = prism((profile,), profile, (-segment.length / 2, segment.length / 2))
            actor, source = actor_for(data)
            self.actors[key] = actor
            self.renderer.AddActor(actor)
            if key == "sheet":
                self.plate_source = source

    def line_segments(self,group,tooling):
        """Les zones A et B restent réglables, les joints montrent les segments réels."""
        for actor,_ in self.joints:
            self.renderer.RemoveActor(actor)
        self.joints.clear()
        if len(group)<2:
            return
        x=-sum(group)/2
        for size in group[:-1]:
            x+=size
            for top,outline in ((True,punch_profile(tooling)),(False,die_profile(tooling))):
                points=vtkPoints()
                cells=vtkCellArray()
                cells.InsertNextCell(len(outline)+1)
                for y,z in outline:
                    cells.InsertCellPoint(points.InsertNextPoint(x,y,z))
                cells.InsertCellPoint(0)
                data=vtkPolyData()
                data.SetPoints(points)
                data.SetLines(cells)
                mapper=vtkPolyDataMapper()
                mapper.SetInputData(data)
                mapper.SetResolveCoincidentTopologyToPolygonOffset()
                mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-1,-1)
                actor=vtkActor()
                actor.SetMapper(mapper)
                actor.GetProperty().SetColor(.13,.21,.25)
                actor.PickableOff()
                self.joints.append((actor,top))
                self.renderer.AddActor(actor)

    def plate_mesh(self, frame):
        half = self.sheet.width / 2
        return prism(frame.strips, (*frame.outer, *reversed(frame.inner)), (-half, half))

    def update_frame(self, frame, setup, finding, transparent, imported=None):
        if imported is None:
            self.plate_source.SetInputData(self.plate_mesh(frame))
        else:
            vertices, triangles = imported
            self.plate_source.SetInputData(triangle_mesh(vertices, triangles))
        for joint,top in self.joints:
            joint.SetPosition(0,0,frame.punch_z if top else 0)
        for key, actor in self.actors.items():
            if key != "sheet":
                segment = getattr(setup, key)
                actor.SetScale(segment.length / self.tool_lengths[key], 1, 1)
                actor.SetPosition(segment.center, 0, frame.punch_z if key.startswith("punch") else 0)
            color = COLORS[key]
            if key in finding.actors:
                color = (1.0, 0.27, 0.27) if finding.kind == "collision" else (1.0, 0.76, 0.3)
            actor.GetProperty().SetColor(*color)
            actor.GetProperty().SetOpacity(0.32 if transparent and key.startswith("punch") else 1.0)
        self.renderer.ResetCameraClippingRange()
        self.GetRenderWindow().Render()

    def view(self, section=False):
        camera = self.renderer.GetActiveCamera()
        camera.SetFocalPoint(0, 0, 5)
        if section:
            camera.SetPosition(320, 0, 5)
        else:
            camera.SetPosition(470, 340, 370)
        camera.SetViewUp(0, 0, 1)
        camera.OrthogonalizeViewUp()
        camera.ParallelProjectionOn()
        self.fit(section)

    def fit(self, section=None):
        camera = self.renderer.GetActiveCamera()
        if section is None:
            section = abs(camera.GetDirectionOfProjection()[0]) > 0.999
        self.renderer.ResetCamera()
        if section:
            visible_size = max(
                self.actors["sheet"].GetBounds()[3] - self.actors["sheet"].GetBounds()[2],
                self.actors["sheet"].GetBounds()[5] - self.actors["sheet"].GetBounds()[4],
            )
            camera.SetParallelScale(max(48, visible_size * 0.65))
        else:
            bounds = self.renderer.ComputeVisiblePropBounds()
            direction = camera.GetDirectionOfProjection()
            up = camera.GetViewUp()
            horizontal = (
                direction[1] * up[2] - direction[2] * up[1],
                direction[2] * up[0] - direction[0] * up[2],
                direction[0] * up[1] - direction[1] * up[0],
            )
            aspect = max(self.width(), 1) / max(self.height(), 1)
            corners = tuple(product(bounds[:2], bounds[2:4], bounds[4:]))
            extents = []
            for axis in (horizontal, up):
                projected = [sum(a * b for a, b in zip(axis, corner)) for corner in corners]
                extents.append(max(projected) - min(projected))
            camera.SetParallelScale(0.61 * max(extents[0] / aspect, extents[1]))
        self.renderer.ResetCameraClippingRange()
        self.GetRenderWindow().Render()
