bl_info = {
    "name": "Phone Camera Rig",
    "author": "Tofi",
    "version": (0, 1, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > Phone Cam",
    "description": "Controla la cámara desde el celular y graba el movimiento como keyframes",
    "category": "Camera",
}

import math
import queue
import socket
import time

import bpy

from . import server as _server_mod
from .motion import Pose, step

TICK = 1.0 / 30.0
_server = None
_pose = None
_rec = None  # dict con t0, start_frame, last_frame, fps cuando se graba


def _camera():
    return bpy.context.scene.camera


def _start_record(scene):
    global _rec
    cam = scene.camera
    if cam is None or _rec is not None:
        return
    _rec = {
        "t0": time.monotonic(),
        "start_frame": scene.frame_current,
        "last_frame": scene.frame_current,
        "fps": scene.render.fps / scene.render.fps_base,
    }


def _stop_record(scene):
    global _rec
    if _rec is None:
        return
    scene.frame_start = _rec["start_frame"]
    scene.frame_end = max(_rec["last_frame"], _rec["start_frame"] + 1)
    scene.frame_current = _rec["start_frame"]
    _rec = None


def _record_frame(scene, cam):
    """Inserta keyframes en el frame que corresponde al tiempo real transcurrido."""
    elapsed = time.monotonic() - _rec["t0"]
    frame = _rec["start_frame"] + round(elapsed * _rec["fps"])
    cam.keyframe_insert(data_path="location", frame=frame)
    cam.keyframe_insert(data_path="rotation_euler", frame=frame)
    cam.data.keyframe_insert(data_path="lens", frame=frame)
    _rec["last_frame"] = max(_rec["last_frame"], frame)


def _tick():
    global _pose
    if _server is None:
        return None  # detiene el timer
    scene = bpy.context.scene

    for name in _drain_commands():
        if name == "record_start":
            _start_record(scene)
        elif name == "record_stop":
            _stop_record(scene)

    cam = scene.camera
    if cam is None:
        return TICK
    if _pose is None:
        _pose = _pose_from_camera(cam)

    axes = _server.state.get_axes(time.monotonic())
    step(_pose, axes, TICK)
    cam.location = (_pose.x, _pose.y, _pose.z)
    cam.rotation_euler = _pose.euler()
    cam.data.lens = _pose.lens

    if _rec is not None:
        _record_frame(scene, cam)

    _server.state.status = {
        "recording": _rec is not None,
        "frame": scene.frame_current if _rec is None else _rec["last_frame"],
    }
    return TICK


def _drain_commands():
    names = []
    q = _server.state.commands
    while True:
        try:
            names.append(q.get_nowait())
        except queue.Empty:
            return names


def _pose_from_camera(cam):
    loc = cam.location
    rot = cam.rotation_euler
    return Pose(
        x=loc.x, y=loc.y, z=loc.z,
        yaw=rot.z,
        pitch=rot.x - math.pi / 2,
        lens=cam.data.lens,
    )


def _start_all(context):
    global _server, _pose
    if _server is not None:
        return
    if context.scene.camera is None:
        raise RuntimeError("La escena no tiene cámara activa")
    _pose = None
    _server = _server_mod.PhoneServer(port=context.scene.phone_cam_port)
    _server.start()
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=TICK, persistent=True)


def _stop_all():
    global _server, _pose, _rec
    if _server is not None:
        _server.stop()
    _server = None
    _pose = None
    _rec = None


def _lan_ip():
    # UDP sin enviar nada: el sistema elige la interfaz que sale a la red local.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "IP-de-tu-laptop"


def _link(context):
    if _server is None:
        return ""
    return f"http://{_lan_ip()}:{_server.port}/?t={_server.state.token}"


class PHONECAM_OT_start(bpy.types.Operator):
    bl_idname = "phonecam.start"
    bl_label = "Iniciar control"

    def execute(self, context):
        try:
            _start_all(context)
        except (RuntimeError, OSError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class PHONECAM_OT_copy_link(bpy.types.Operator):
    bl_idname = "phonecam.copy_link"
    bl_label = "Copiar link"

    def execute(self, context):
        link = _link(context)
        if not link:
            self.report({"ERROR"}, "Primero inicia el control")
            return {"CANCELLED"}
        context.window_manager.clipboard = link
        self.report({"INFO"}, "Link copiado al portapapeles")
        return {"FINISHED"}


class PHONECAM_OT_stop(bpy.types.Operator):
    bl_idname = "phonecam.stop"
    bl_label = "Detener control"

    def execute(self, context):
        _stop_all()
        return {"FINISHED"}


class PHONECAM_OT_rec_start(bpy.types.Operator):
    bl_idname = "phonecam.rec_start"
    bl_label = "Grabar"

    def execute(self, context):
        if _server is None:
            self.report({"ERROR"}, "Primero inicia el control")
            return {"CANCELLED"}
        _start_record(context.scene)
        return {"FINISHED"}


class PHONECAM_OT_rec_stop(bpy.types.Operator):
    bl_idname = "phonecam.rec_stop"
    bl_label = "Parar"

    def execute(self, context):
        _stop_record(context.scene)
        return {"FINISHED"}


class PHONECAM_OT_render_mp4(bpy.types.Operator):
    bl_idname = "phonecam.render_mp4"
    bl_label = "Renderizar MP4"

    def execute(self, context):
        scene = context.scene
        if _rec is not None:
            self.report({"WARNING"}, "Para la grabación antes de renderizar")
            return {"CANCELLED"}
        if scene.frame_end <= scene.frame_start:
            self.report({"ERROR"}, "No hay animación grabada")
            return {"CANCELLED"}
        r = scene.render
        r.image_settings.file_format = "FFMPEG"
        r.ffmpeg.format = "MPEG4"
        r.ffmpeg.codec = "H264"
        r.filepath = scene.phone_cam_output
        bpy.ops.render.render(animation=True)
        return {"FINISHED"}


class PHONECAM_PT_panel(bpy.types.Panel):
    bl_label = "Phone Cam"
    bl_idname = "PHONECAM_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Phone Cam"

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        col = layout.column(align=True)
        col.prop(scene, "phone_cam_port")
        if _server is None:
            col.operator("phonecam.start", icon="PLAY")
        else:
            col.operator("phonecam.stop", icon="PAUSE")
            layout.label(text="Abre en el celular:")
            box = layout.box()
            box.label(text=_link(context))
            layout.operator("phonecam.copy_link", icon="COPYDOWN")

        layout.separator()
        row = layout.row(align=True)
        row.operator("phonecam.rec_start", icon="REC")
        row.operator("phonecam.rec_stop", icon="SNAP_FACESEL")
        if _rec is not None:
            layout.label(text=f"Grabando… frame {_rec['last_frame']}", icon="REC")

        layout.separator()
        layout.prop(scene, "phone_cam_output")
        layout.operator("phonecam.render_mp4", icon="RENDER_ANIMATION")


CLASSES = (
    PHONECAM_OT_start,
    PHONECAM_OT_stop,
    PHONECAM_OT_copy_link,
    PHONECAM_OT_rec_start,
    PHONECAM_OT_rec_stop,
    PHONECAM_OT_render_mp4,
    PHONECAM_PT_panel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.phone_cam_port = bpy.props.IntProperty(
        name="Puerto", default=8765, min=1024, max=65535)
    bpy.types.Scene.phone_cam_output = bpy.props.StringProperty(
        name="Salida MP4", default="//phone_camera.mp4", subtype="FILE_PATH")


def unregister():
    _stop_all()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    del bpy.types.Scene.phone_cam_port
    del bpy.types.Scene.phone_cam_output
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
