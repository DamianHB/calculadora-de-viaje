#!/usr/bin/env python3
"""
Arma la Calculadora de viaje como aplicación independiente para el sistema donde se ejecuta
(no hace falta tener Python instalado para usar el resultado).

Uso:
    python3 -m pip install -r requirements.txt -r requirements-build.txt
    python3 construir.py

Resultado en la carpeta para_compartir/:
    macOS    Calculadora-de-viaje-macOS-<chip>.dmg
    Windows  Calculadora-de-viaje-Windows.zip
    Linux    Calculadora-de-viaje-Linux.tar.gz

Cada paquete incluye un archivo LEEME con las instrucciones de instalación.
GitHub Actions usa este mismo script (ver .github/workflows/construir.yml).
"""

import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path

NOMBRE = "Calculadora de viaje"
ARCHIVO = "Calculadora-de-viaje"
RAIZ = Path(__file__).resolve().parent
TRABAJO = RAIZ / "build"
SALIDA = RAIZ / "para_compartir"

LEEME_MAC = """CALCULADORA DE VIAJE
Calcula cuánto combustible y dinero gastarás en un viaje.

QUÉ NECESITAS
- Un Mac con {chip}.
- macOS 13 (Ventura) o más nuevo.
- Conexión a internet (para el mapa, las rutas y el precio de la bencina).

CÓMO INSTALARLA
1. Arrastra "Calculadora de viaje" a la carpeta "Applications" (Aplicaciones)
   que aparece al lado en esta misma ventana.
2. Abre la carpeta Aplicaciones y haz doble clic en "Calculadora de viaje".

LA PRIMERA VEZ QUE LA ABRES
Como la app no viene de la App Store, el Mac va a mostrar un aviso de seguridad
("no se pudo verificar..."). Es normal. Para abrirla:

  En macOS 15 (Sequoia) o más nuevo:
   1. En el aviso, presiona "Listo" (o "Aceptar").
   2. Abre "Ajustes del Sistema" > "Privacidad y seguridad".
   3. Baja hasta el final: verás "Se bloqueó Calculadora de viaje".
      Presiona "Abrir igualmente" y confirma con tu contraseña o Touch ID.
   4. En el siguiente aviso, presiona "Abrir igualmente".

  En macOS 13 o 14:
   1. Haz clic derecho (o Control + clic) sobre la app y elige "Abrir".
   2. En el aviso, presiona "Abrir".

Esto se hace una sola vez. Después se abre normal con doble clic.
"""

LEEME_WINDOWS = """CALCULADORA DE VIAJE
Calcula cuánto combustible y dinero gastarás en un viaje.

QUÉ NECESITAS
- Windows 10 u 11 de 64 bits.
- Conexión a internet (para el mapa, las rutas y el precio de la bencina).

CÓMO INSTALARLA
1. Haz clic derecho sobre el archivo .zip descargado y elige "Extraer todo...".
2. Elige dónde dejarla (por ejemplo, Documentos) y presiona "Extraer".
3. Entra a la carpeta "Calculadora de viaje" y haz doble clic en
   "Calculadora de viaje.exe".
   Consejo: clic derecho sobre el .exe > "Enviar a" > "Escritorio (crear acceso directo)"
   para tenerla siempre a mano.

LA PRIMERA VEZ QUE LA ABRES
Windows puede mostrar "Windows protegió su PC". Es normal, porque la app no viene
de la Microsoft Store. Presiona "Más información" y luego "Ejecutar de todas formas".
Esto se hace una sola vez.

No borres ni muevas los otros archivos de la carpeta: la app los necesita.
"""

LEEME_LINUX = """CALCULADORA DE VIAJE
Calcula cuánto combustible y dinero gastarás en un viaje.

QUÉ NECESITAS
- Linux de 64 bits (Ubuntu 22.04 o más nuevo, Debian 12, Fedora 38 o similares).
- Conexión a internet (para el mapa, las rutas y el precio de la bencina).

CÓMO INSTALARLA
1. Descomprime el archivo:   tar -xzf Calculadora-de-viaje-Linux.tar.gz
2. Abre la app:              "./Calculadora de viaje/Calculadora de viaje"
   (o haz doble clic en el archivo "Calculadora de viaje" dentro de la carpeta;
   si no abre, clic derecho > Propiedades > Permisos > "Permitir ejecutar").

SI ALGO NO SE VE BIEN
- Si los botones muestran cuadrados en vez de dibujos, instala la fuente de emojis:
    Ubuntu/Debian:  sudo apt install fonts-noto-color-emoji
    Fedora:         sudo dnf install google-noto-emoji-color-fonts
- Si la app no abre y aparece un error de "xcb", instala:
    Ubuntu/Debian:  sudo apt install libxcb-cursor0
"""


def ejecutar(*cmd):
    print("+", " ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], check=True)


def probar():
    """No arma nada si alguna prueba automática falla."""
    resultado = unittest.TextTestRunner(verbosity=1).run(
        unittest.defaultTestLoader.discover(str(RAIZ / "tests")))
    if not resultado.wasSuccessful():
        sys.exit("Hay pruebas que fallan: no se armó la aplicación.")


def pyinstaller():
    if sys.platform == "darwin":
        icono = RAIZ / "icono.icns"
    else:
        icono = RAIZ / "icono.png"  # PyInstaller lo convierte a .ico en Windows (necesita Pillow)
    ejecutar(
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", NOMBRE, "--icon", icono,
        "--osx-bundle-identifier", "cl.calculadora-de-viaje",
        "--add-data", f"{RAIZ / 'icono.png'}{os.pathsep}.",
        "--exclude-module", "tkinter", "--exclude-module", "unittest", "--exclude-module", "pyflakes",
        "--workpath", TRABAJO / "pyinstaller", "--distpath", TRABAJO / "dist", "--specpath", TRABAJO,
        RAIZ / "calculadora_combustible_gui.py",
    )
    return TRABAJO / "dist"


def empaquetar_mac(dist):
    app = dist / f"{NOMBRE}.app"
    plist = app / "Contents" / "Info.plist"
    datos = plistlib.loads(plist.read_bytes())
    datos.update(LSMinimumSystemVersion="13.0", CFBundleShortVersionString=version(),
                 CFBundleDisplayName=NOMBRE, NSHighResolutionCapable=True)
    plist.write_bytes(plistlib.dumps(datos))
    ejecutar("codesign", "--force", "--deep", "-s", "-", app)  # firma ad hoc (sin cuenta de Apple)

    chip = "Apple" if platform.machine() == "arm64" else "Intel"
    carpeta = TRABAJO / "dmg"
    shutil.rmtree(carpeta, ignore_errors=True)
    carpeta.mkdir(parents=True)
    ejecutar("ditto", app, carpeta / app.name)
    (carpeta / "Applications").symlink_to("/Applications")
    texto_chip = "chip Apple (M1, M2, M3, M4 o más nuevo)" if chip == "Apple" else "procesador Intel"
    (carpeta / "LEEME - Cómo instalar.txt").write_text(LEEME_MAC.format(chip=texto_chip), encoding="utf-8")
    destino = SALIDA / f"{ARCHIVO}-macOS-{chip}.dmg"
    destino.unlink(missing_ok=True)
    ejecutar("hdiutil", "create", "-volname", NOMBRE, "-srcfolder", carpeta, "-ov", "-format", "UDZO", destino)
    return destino


def empaquetar_windows(dist):
    (dist / NOMBRE / "LEEME - Cómo instalar.txt").write_text(LEEME_WINDOWS, encoding="utf-8")
    destino = SALIDA / f"{ARCHIVO}-Windows"
    return Path(shutil.make_archive(str(destino), "zip", root_dir=dist, base_dir=NOMBRE))


def empaquetar_linux(dist):
    (dist / NOMBRE / "LEEME - Cómo instalar.txt").write_text(LEEME_LINUX, encoding="utf-8")
    destino = SALIDA / f"{ARCHIVO}-Linux.tar.gz"
    with tarfile.open(destino, "w:gz") as tar:
        tar.add(dist / NOMBRE, arcname=NOMBRE)
    return destino


def version():
    """Versión desde la etiqueta de git (por ejemplo v1.2 → 1.2) o 1.0 si no hay."""
    etiqueta = os.environ.get("GITHUB_REF_NAME", "")
    if etiqueta.startswith("v"):
        return etiqueta[1:]
    return "1.0"


def main():
    probar()
    shutil.rmtree(TRABAJO, ignore_errors=True)
    SALIDA.mkdir(exist_ok=True)
    dist = pyinstaller()
    if sys.platform == "darwin":
        paquete = empaquetar_mac(dist)
    elif sys.platform.startswith("win"):
        paquete = empaquetar_windows(dist)
    else:
        paquete = empaquetar_linux(dist)
    tamano = paquete.stat().st_size / 1e6
    print(f"\nListo: {paquete} ({tamano:.0f} MB)")


if __name__ == "__main__":
    main()
