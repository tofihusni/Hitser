"""Escena low poly de 5 s: un bartender sirviendo una copa, con cámara en dolly.

Uso (Blender 4.x, o bpy):
    python make_bar_scene.py -- <salida.mp4> [--still N] [--save-blend escena.blend]

--still N renderiza solo el frame N como PNG (para revisar sin render completo).
--save-blend guarda la escena como .blend sin renderizar (para mover la cámara a mano).
--no-dolly quita el movimiento de cámara del script; el personaje sigue animado.
Unidades en metros. 24 fps, 120 frames.
"""

import math
import sys

import bpy
from mathutils import Matrix

OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else (sys.argv[-1] if len(sys.argv) > 1 else "/tmp/bar.mp4")
STILL = int(sys.argv[sys.argv.index("--still") + 1]) if "--still" in sys.argv else None

FPS = 24
FRAMES = 120  # 5 s

# ---------- utilidades ----------

def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
        for item in list(block):
            block.remove(item)


def mat(name, color, rough=0.6, metal=0.0, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*color, 1.0)
        b.inputs["Emission Strength"].default_value = emit
    return m


def cube(name, loc, scale, m):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    o.data.materials.append(m)
    return o


def cyl(name, loc, radius, depth, m, verts=12, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(m)
    return o


def sphere(name, loc, radius, m):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=radius, location=loc)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(m)
    return o


def empty(name, loc):
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=loc, radius=0.08)
    o = bpy.context.object
    o.name = name
    return o


def attach(child, parent):
    """Hijo con posición LOCAL al padre: child.location es el offset desde el pivote.
    Se crea con loc = offset y luego se emparenta con inversa identidad."""
    child.parent = parent
    child.matrix_parent_inverse = Matrix.Identity(4)


def key(obj, prop, frame, value, index=-1):
    setattr(obj, prop, value) if index < 0 else None
    if index < 0:
        obj.keyframe_insert(data_path=prop, frame=frame)
    else:
        getattr(obj, prop)[index] = value
        obj.keyframe_insert(data_path=prop, index=index, frame=frame)


# ---------- escena ----------

clear_scene()

wood = mat("wood", (0.25, 0.14, 0.07), rough=0.7)
dark = mat("floor", (0.08, 0.07, 0.06), rough=0.9)
wall = mat("wall", (0.35, 0.22, 0.16), rough=0.9)
counter_m = mat("counter", (0.35, 0.22, 0.12), rough=0.5)
shirt = mat("shirt", (0.9, 0.9, 0.92), rough=0.8)
vest = mat("vest", (0.1, 0.1, 0.12), rough=0.7)
skin = mat("skin", (0.75, 0.55, 0.42), rough=0.8)
hair = mat("hair", (0.05, 0.03, 0.02), rough=0.9)
glass_m = mat("glass", (0.7, 0.8, 0.9), rough=0.15)
amber = mat("amber", (0.85, 0.45, 0.08), rough=0.1, emit=0.3)
bottle_m = mat("bottle_green", (0.1, 0.35, 0.2), rough=0.1)
bottle_b = mat("bottle_brown", (0.3, 0.15, 0.05), rough=0.1)
bottle_r = mat("bottle_red", (0.5, 0.05, 0.05), rough=0.1)
label_m = mat("label", (0.9, 0.85, 0.6), rough=0.5)

# piso y pared
cube("floor", (0, -0.5, -0.05), (6, 5, 0.1), dark)
cube("back_wall", (0, -1.6, 1.5), (6, 0.1, 3.0), wall)

# estante con botellas
cube("shelf", (0, -1.5, 1.9), (2.6, 0.3, 0.05), wood)
for i, (x, m) in enumerate([(-0.9, bottle_m), (-0.6, bottle_b), (-0.3, bottle_r),
                            (0.0, bottle_m), (0.3, bottle_b), (0.6, bottle_r), (0.9, bottle_m)]):
    cyl(f"shelf_bottle_{i}", (x, -1.5, 2.12), 0.04, 0.4, m, verts=8)

# barra
cube("counter", (0, 0.0, 0.5), (2.4, 0.6, 1.0), counter_m)
cube("counter_top", (0, 0.0, 1.02), (2.5, 0.65, 0.04), wood)

# bartender (detrás de la barra, mirando a la cámara)
BX, BY = 0.0, -0.7
cyl("torso", (BX, BY, 1.3), 0.2, 0.6, shirt, verts=10)
cube("vest", (BX, BY - 0.02, 1.28), (0.42, 0.26, 0.5), vest)
sphere("head", (BX, BY, 1.85), 0.13, skin)
cube("hair", (BX, BY, 1.94), (0.27, 0.27, 0.06), hair)

# brazo que sirve: pivote en el hombro -> brazo -> muñeca -> botella
SHOULDER = (BX + 0.22, BY, 1.5)
shoulder = empty("shoulder_pivot", SHOULDER)
upper = cyl("arm", (0, 0, -0.27), 0.06, 0.55, shirt, verts=8)
attach(upper, shoulder)
wrist = empty("wrist_pivot", (0, 0, -0.55))
attach(wrist, shoulder)
bottle_pour = cyl("pour_bottle", (0, 0, -0.18), 0.05, 0.36, bottle_b, verts=10)
bottle_pour.location = (0, 0, -0.18)
attach(bottle_pour, wrist)
neck = cyl("pour_bottle_neck", (0, 0, 0.14), 0.02, 0.1, bottle_b, verts=8)
attach(neck, bottle_pour)

# copa y licor
GX, GY = 0.2, -0.15
cyl("glass", (GX, GY, 1.055), 0.042, 0.11, glass_m, verts=14)
liquid = cyl("liquid", (GX, GY, 1.035), 0.037, 0.06, amber, verts=14)

# chorro: cilindro delgado que se escala solo en los frames de servir
stream = cyl("stream", (GX, GY, 1.3), 0.008, 0.5, amber, verts=6)

# ---------- animación del brazo ----------

# hombro: sube el brazo hacia la copa
shoulder.rotation_mode = "XYZ"
shoulder.rotation_euler = (math.radians(35), 0, 0)
shoulder.keyframe_insert("rotation_euler", frame=1)
shoulder.rotation_euler = (math.radians(70), 0, 0)
shoulder.keyframe_insert("rotation_euler", frame=40)
shoulder.rotation_euler = (math.radians(75), 0, 0)
shoulder.keyframe_insert("rotation_euler", frame=60)
shoulder.rotation_euler = (math.radians(35), 0, 0)
shoulder.keyframe_insert("rotation_euler", frame=110)
shoulder.rotation_euler = (math.radians(35), 0, 0)
shoulder.keyframe_insert("rotation_euler", frame=FRAMES)

# muñeca: inclina la botella para servir (frames 45-95)
wrist.rotation_mode = "XYZ"
for f, a in [(1, 0), (45, 0), (60, -95), (80, -100), (95, 0), (FRAMES, 0)]:
    wrist.rotation_euler = (math.radians(a), 0, 0)
    wrist.keyframe_insert("rotation_euler", frame=f)

# chorro visible solo mientras se sirve
for f, s in [(1, 0.0001), (58, 0.0001), (62, 1.0), (92, 1.0), (96, 0.0001), (FRAMES, 0.0001)]:
    stream.scale = (1.0, 1.0, s)
    stream.keyframe_insert("scale", frame=f)
stream.location = (GX, GY, 1.3)

# ---------- cámara en dolly ----------

target = empty("cam_target", (0.05, -0.45, 1.25))
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 35
cam = bpy.data.objects.new("cam", cam_data)
bpy.context.scene.collection.objects.link(cam)
bpy.context.scene.camera = cam

cam.location = (-1.5, 1.1, 1.35)
if "--no-dolly" not in sys.argv:  # --no-dolly: cámara fija, la mueves tú con el celular
    cam.keyframe_insert("location", frame=1)
    cam.location = (-0.95, 0.85, 1.4)
    cam.keyframe_insert("location", frame=FRAMES)
    cam.location = (-1.5, 1.1, 1.35)

if "--no-dolly" in sys.argv:
    # Sin constraint: la cámara gira libre con el stick derecho. Se alinea una vez hacia el objetivo.
    from mathutils import Vector
    direction = Vector(target.location) - Vector(cam.location)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
else:
    track = cam.constraints.new("TRACK_TO")  # dolly: la cámara siempre mira a la copa
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

# ---------- luces y mundo ----------

bpy.ops.object.light_add(type="AREA", location=(0.0, -0.3, 2.6))
area = bpy.context.object
area.data.energy = 500
area.data.size = 2.0
area.rotation_euler = (math.radians(90), 0, 0)

bpy.ops.object.light_add(type="AREA", location=(-1.2, -0.6, 1.6))
fill = bpy.context.object
fill.data.energy = 120
fill.data.size = 1.2
fill.rotation_euler = (math.radians(90), 0, math.radians(-40))

bpy.ops.object.light_add(type="SUN", location=(2, -2, 4))
sun = bpy.context.object
sun.data.energy = 1.2
sun.rotation_euler = (math.radians(50), 0, math.radians(30))

world = bpy.data.worlds.new("world")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.02, 0.025, 1)
bpy.context.scene.world = world

# ---------- render ----------

scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = FRAMES
scene.render.fps = FPS
scene.render.resolution_x = 960
scene.render.resolution_y = 540
if hasattr(scene, 'eevee'):
    scene.eevee.taa_render_samples = 16
scene.render.resolution_percentage = 100

for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH"):
    try:
        scene.render.engine = engine
        break
    except TypeError:
        continue
print("motor:", scene.render.engine)

if "--save-blend" in sys.argv:
    path = sys.argv[sys.argv.index("--save-blend") + 1]
    bpy.ops.wm.save_as_mainfile(filepath=path)
    print("blend:", path)
elif STILL is not None:
    scene.frame_set(STILL)
    scene.render.filepath = OUT if OUT.endswith(".png") else OUT + ".png"
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    print("still:", scene.render.filepath)
else:
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.filepath = OUT
    bpy.ops.render.render(animation=True)
    print("video:", OUT)
