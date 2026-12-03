"""Lógica de movimiento de cámara. Python puro, sin bpy, para poder probarla fuera de Blender."""

import math
from dataclasses import dataclass

SPEED = 2.0          # m/s de desplazamiento horizontal con stick izquierdo a fondo
UP_SPEED = 1.5       # m/s de subir/bajar
ROT_SPEED = 1.2      # rad/s de giro con stick derecho a fondo
LENS_RATE = 40.0     # mm/s de zoom
PITCH_MAX = 1.3      # rad, evita voltear la cámara
LENS_MIN = 8.0
LENS_MAX = 200.0
DEADZONE = 0.05

AXES = ("mx", "my", "rx", "ry", "up", "lens")


@dataclass
class Pose:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0    # rotación alrededor de Z (mundo)
    pitch: float = 0.0  # 0 = mirando horizontal; positivo = mirando arriba
    lens: float = 50.0  # mm

    def euler(self):
        """Euler XYZ de Blender. Con X = 90° la cámara mira en +Y en yaw 0."""
        return (math.pi / 2 + self.pitch, 0.0, self.yaw)


def sanitize(value):
    v = max(-1.0, min(1.0, float(value)))
    return 0.0 if abs(v) < DEADZONE else v


def step(pose, axes, dt):
    """Avanza la pose según los ejes del celular. Modifica y devuelve pose."""
    mx = sanitize(axes.get("mx", 0))
    my = sanitize(axes.get("my", 0))
    rx = sanitize(axes.get("rx", 0))
    ry = sanitize(axes.get("ry", 0))
    up = sanitize(axes.get("up", 0))
    lens = sanitize(axes.get("lens", 0))

    # Giro: stick derecho. Derecha = girar a la derecha (yaw disminuye).
    pose.yaw -= rx * ROT_SPEED * dt
    pose.pitch = max(-PITCH_MAX, min(PITCH_MAX, pose.pitch + ry * ROT_SPEED * dt))

    # Desplazamiento relativo a donde mira la cámara en horizontal.
    fwd_x, fwd_y = -math.sin(pose.yaw), math.cos(pose.yaw)
    right_x, right_y = math.cos(pose.yaw), math.sin(pose.yaw)
    pose.x += (fwd_x * my + right_x * mx) * SPEED * dt
    pose.y += (fwd_y * my + right_y * mx) * SPEED * dt
    pose.z += up * UP_SPEED * dt

    pose.lens = max(LENS_MIN, min(LENS_MAX, pose.lens + lens * LENS_RATE * dt))
    return pose
