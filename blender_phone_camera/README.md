# Phone Camera Rig (add-on de Blender)

Controla la cámara de Blender desde el celular y graba el movimiento como keyframes.
Luego renderiza a MP4 para usarlo como referencia de movimiento en un generador de video.

## Instalar

1. Comprime la carpeta `blender_phone_camera/` como `blender_phone_camera.zip`
   (la carpeta debe llamarse así dentro del zip).
2. Blender → Edit → Preferences → Add-ons → Install from Disk → elige el zip.
3. Activa "Phone Camera Rig".

Probado contra la API de Blender 4.x (`bl_info` declara 4.0+).

## Usar

1. Abre una escena con una cámara activa (Scene Properties → Camera).
2. En el viewport: N → pestaña **Phone Cam** → **Iniciar control**.
3. Blender muestra un link `http://IP:8765/?t=...`. Celular y laptop en la misma red Wi‑Fi;
   abre el link en el celular.
4. Stick izquierdo: moverse. Stick derecho: mirar. Botones: subir, bajar, zoom.
5. **Grabar** en el celular o en Blender: cada frame guarda posición, rotación y lente
   como keyframes en tiempo real. **Parar** cierra la animación.
6. **Renderizar MP4**: exporta la animación a H.264 en la ruta de "Salida MP4".

## Limitaciones del MVP

- Sin giroscopio: iOS exige HTTPS para el sensor de orientación y aquí va por HTTP.
- El preview es el viewport de Blender; no hay video en vivo al celular.
- La pose inicial se toma de la cámara; si la cámara tiene rotación en roll, se ignora.
- Si ya hay keyframes de cámara, moverla fuera de grabación se pierde al cambiar de frame.
- El token va en el link: no compartas el link fuera de tu red.

## Pruebas (sin Blender)

```
cd blender_phone_camera
python3 -m unittest test_all -v
```
