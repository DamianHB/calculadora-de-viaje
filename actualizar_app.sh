#!/bin/bash
# Copia la versión actual del programa dentro de "NaviGo.app".
# Ejecútalo cada vez que cambies algún archivo .py:
#   bash actualizar_app.sh
set -e
cd "$(dirname "$0")"
DESTINO="NaviGo.app/Contents/Resources"
python3 -m unittest discover -s tests -q   # no actualiza la app si alguna prueba falla
rm -f "$DESTINO"/*.py
cp calculadora_combustible.py servicios.py historial.py peajes.py mapa.py estilo.py ventana.py calculadora_combustible_gui.py icono.png "$DESTINO/"
touch "NaviGo.app"
echo "Listo: la app tiene la versión actual del programa."
