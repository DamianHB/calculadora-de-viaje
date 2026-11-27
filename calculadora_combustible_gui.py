#!/usr/bin/env python3
"""
Calculadora de viaje — cuánto combustible y dinero gastarás, con mapa.

Uso:  python3 calculadora_combustible_gui.py   (o doble clic en "Calculadora de viaje.app")
      Requiere PySide6 una vez:  python3 -m pip install --user PySide6==6.10.3

Pensada para que cualquier persona la use en 3 pasos:
  1) Elegir el vehículo (botones grandes con dibujos).
  2) Escribir direcciones (aparecen sugerencias) o hacer clic en el mapa.
  3) Ver el resultado y, si hay, elegir entre 2 o 3 rutas rápidas por tramo.

Archivos:
  calculadora_combustible.py  Tablas (vehículos, combustibles, precios) y fórmulas.
  servicios.py                Servicios de internet: direcciones, rutas, peajes, precios.
  mapa.py                     Mapa dentro de la ventana.
  estilo.py                   Colores, textos e íconos de la interfaz.
  ventana.py                  La ventana con los 3 pasos.
  tests/                      Pruebas automáticas:  python3 -m unittest discover tests

Servicios gratis y sin llave:
  * Mapa: OpenStreetMap
  * Sugerencias de direcciones al escribir: Photon (photon.komoot.io)
  * Nombre del lugar al hacer clic en el mapa: Nominatim
  * Rutas, alternativas, peajes y ruta sin peajes: Valhalla (respaldo: OSRM)
  * Precio actual del combustible: Bencina en Línea (Comisión Nacional de Energía)
Opcional: con una API key de Google Maps (menú "Google Maps") usa el mapa y las rutas de Google.
"""

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from estilo import aplicar_tema_claro
from ventana import Ventana


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Calculadora de viaje")
    icono = Path(__file__).with_name("icono.png")
    if icono.exists():
        app.setWindowIcon(QIcon(str(icono)))  # ícono en el Dock
    aplicar_tema_claro(app)
    ventana = Ventana()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
