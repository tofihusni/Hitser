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
import os
import queue
import socket
import tempfile
import time

import bpy

from . import server as _server_mod
from .motion import Pose, step

TICK = 1.0 / 30.0
PREVIEW_INTERVAL = 0.25  # s entre vistas previas (≈4 fps)
PREVIEW_WIDTH = 480
_server = None
_pose = None
_rec = None  # dict con t0, start_frame, last_frame, fps cuando se graba
_last_preview = 0.0
_was_playing = False
_playing = False
_preview_path = os.path.join(tempfile.gettempdir(), "phonecam_preview.jpg")


def _render_preview(scene):
    """Renderiza la vista de la cámara en baja resolución (Workbench, rápido) como JPEG."""
    r = scene.render
    img = r.image_settings
    saved = (r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage,
             img.file_format, img.quality, r.filepath)
    try:
        width = PREVIEW_WIDTH
        height = max(1, round(width * saved[2] / max(1, saved[1])))
        r.engine = "BLENDER_WORKBENCH"
        r.resolution_percentage = 100
        r.resolution_x = width
        r.resolution_y = height
        img.file_format = "JPEG"
        img.quality = 60
        r.filepath = _preview_path
        bpy.ops.render.render(write_still=True)
        with open(_preview_path, "rb") as f:
            _server.state.set_frame(f.read())
    finally:
        r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage = saved[:4]
        img.file_format, img.quality, r.filepath = saved[4], saved[5], saved[6]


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


def _key_camera(cam, frame):
    cam.keyframe_insert(data_path="location", frame=frame)
    cam.keyframe_insert(data_path="rotation_euler", frame=frame)
    cam.data.keyframe_insert(data_path="lens", frame=frame)


def _record_frame(scene, cam):
    """Inserta keyframes en el frame que corresponde al tiempo real transcurrido."""
    elapsed = time.monotonic() - _rec["t0"]
    frame = _rec["start_frame"] + round(elapsed * _rec["fps"])
    _key_camera(cam, frame)
    _rec["last_frame"] = max(_rec["last_frame"], frame)


def _on_frame_change(scene, *_):
    """Durante play con control activo: un keyframe por cuadro, sin huecos ni saltos.
    Corre después de que Blender evalúa el cuadro, así que lo que escribimos es lo que se ve."""
    if not _playing or _server is None or _pose is None or _rec is not None:
        return
    cam = scene.camera
    if cam is None:
        return
    dt = scene.render.fps_base / scene.render.fps  # segundos por cuadro
    step(_pose, _server.state.get_axes(time.monotonic()), dt)
    cam.location = (_pose.x, _pose.y, _pose.z)
    cam.rotation_euler = _pose.euler()
    cam.data.lens = _pose.lens
    _key_camera(cam, scene.frame_current)


def _redraw_views():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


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
    screen = bpy.context.screen
    global _was_playing, _playing
    playing = bool(screen is not None and screen.is_animation_playing)
    _playing = playing
    if _pose is None or (playing and not _was_playing):
        _pose = _pose_from_camera(cam)  # al dar play, partir de donde está la cámara ahora
    _was_playing = playing
    if playing:
        # Durante play la pose la aplica _on_frame_change, cuadro por cuadro.
        _redraw_views()
        return TICK

    axes = _server.state.get_axes(time.monotonic())
    step(_pose, axes, TICK)
    cam.location = (_pose.x, _pose.y, _pose.z)
    cam.rotation_euler = _pose.euler()
    cam.data.lens = _pose.lens
    if any(v != 0.0 for v in axes.values()) or _rec is not None:
        _redraw_views()  # los cambios desde un timer no refrescan el viewport solos

    if _rec is not None:
        _record_frame(scene, cam)

    _server.state.status = {
        "recording": _rec is not None,
        "frame": scene.frame_current if _rec is None else _rec["last_frame"],
    }

    # Vista previa para el celular. Se pausa mientras grabas para no frenar los keyframes.
    global _last_preview
    now = time.monotonic()
    if (scene.phone_cam_preview and _rec is None
            and now - _last_preview >= PREVIEW_INTERVAL):
        _last_preview = now
        try:
            _render_preview(scene)
        except Exception as e:  # no tumbar el control si falla el render
            print("phone_cam: vista previa falló:", e)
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
    if _on_frame_change not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_on_frame_change)


def _stop_all():
    global _server, _pose, _rec, _playing
    _playing = False
    if _on_frame_change in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_on_frame_change)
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
        cam = context.scene.camera
        if cam is not None and len(cam.constraints) > 0:
            self.report({"WARNING"},
                        "La cámara tiene constraints (p. ej. Track To): el stick derecho no la girará")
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
            cam = scene.camera
            if cam is not None and len(cam.constraints) > 0:
                box = layout.box()
                box.alert = True
                box.label(text="Cámara con constraints: el stick derecho no la girará.", icon="ERROR")
                box.label(text="Quita las restricciones en la pestaña de constraints.")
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
        layout.prop(scene, "phone_cam_preview")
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
    bpy.types.Scene.phone_cam_preview = bpy.props.BoolProperty(
        name="Vista en celular (puede parpadear)", default=False,
        description="Renderiza la vista de la cámara para el celular. Cambia el motor de render un momento, lo que puede hacer parpadear el viewport.")


def unregister():
    _stop_all()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    del bpy.types.Scene.phone_cam_port
    del bpy.types.Scene.phone_cam_output
    del bpy.types.Scene.phone_cam_preview
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
