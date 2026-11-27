# ⛽ Calculadora de viaje

Aplicación de escritorio para saber **cuánto combustible y dinero gastarás en un viaje**.
Pensada para que cualquier persona la use en 3 pasos, con botones grandes y textos simples.

1. **Tu vehículo:** moto, auto, SUV, camioneta, camión, bus… y el combustible (bencina 93/95/97,
   diésel, GLP, GNC, híbrido o eléctrico).
2. **Tu recorrido:** escribe direcciones (aparecen sugerencias) o haz clic en el mapa.
3. **Resultado:** costo total, litros, distancia, tiempo y cuánto paga cada persona.

<p align="center">
  <img src="docs/captura-principal.jpg" alt="Ventana de la Calculadora de viaje: elección del vehículo y del combustible a la izquierda, y la ruta entre Plaza de Armas y Costanera Center dibujada en el mapa a la derecha" width="100%">
</p>

<p align="center">
  <img src="docs/captura-resultado.png" alt="Resultado del viaje: costo total de $1.214, 0,8 litros, 8,1 km y 13 minutos; cada una de 3 personas paga $405; aviso de peajes y dos rutas para elegir, una de ellas sin peajes" width="420">
  <br><em>Resultado: costo, cuánto paga cada uno, aviso de peajes y rutas para elegir.</em>
</p>

## Funciones

- Mapa con rutas reales por carretera y **2 o 3 rutas alternativas** (solo las que tardan
  hasta un 30 % más que la más rápida).
- **Aviso de peajes/TAG** y opción de ruta **sin peajes** cuando existe.
- **Precio de hoy** del combustible: promedio de las 10 bencineras más cercanas al punto de salida.
- Detecta solo si el viaje es de **ciudad, mixto o carretera** y ajusta el consumo.
- **Ida y vuelta**, pasajeros, equipaje y aire acondicionado.
- **Dividir el gasto** entre varias personas y **copiar el resumen** para WhatsApp.
- **Mis lugares** (Casa, Trabajo…), recuerda tus ajustes y permite **agrandar la letra (A+ / A−)**.
- También funciona sin internet, con distancias aproximadas y precios de referencia.

## Descargar

En la página de **Releases** de este repositorio están las versiones listas para usar:

| Sistema | Archivo |
|---|---|
| Mac con chip Apple (M1 o más nuevo), macOS 13+ | `Calculadora-de-viaje-macOS-Apple.dmg` |
| Windows 10 / 11 (64 bits) | `Calculadora-de-viaje-Windows.zip` |
| Linux de 64 bits (Ubuntu 22.04+ o similar) | `Calculadora-de-viaje-Linux.tar.gz` |

Cada archivo trae un **LEEME** con los pasos de instalación. La primera vez, el sistema muestra
un aviso de seguridad porque la app no está firmada; el LEEME explica cómo abrirla igual.

## Usar desde el código

Requiere Python 3.9 o más nuevo.

```bash
python3 -m pip install -r requirements.txt
python3 calculadora_combustible_gui.py
```

También hay una versión para la terminal, sin mapa: `python3 calculadora_combustible.py`.

## Armar la aplicación

```bash
python3 -m pip install -r requirements.txt -r requirements-build.txt
python3 construir.py
```

El resultado queda en `para_compartir/`. Se arma para el sistema donde se ejecuta el comando.
GitHub Actions ([`.github/workflows/construir.yml`](.github/workflows/construir.yml)) lo hace
automáticamente para macOS, Windows y Linux en cada cambio, y publica en Releases cuando se crea
una etiqueta de versión (por ejemplo `v1.0`).

## Pruebas

```bash
python3 -m unittest discover tests
```

## Archivos

| Archivo | Qué contiene |
|---|---|
| `calculadora_combustible.py` | Tablas de vehículos y combustibles, fórmulas de consumo y versión de terminal |
| `servicios.py` | Conexión a los servicios de internet: direcciones, rutas, peajes y precios |
| `mapa.py` | Mapa dentro de la ventana |
| `estilo.py` | Colores, textos y apariencia |
| `ventana.py` | La ventana con los 3 pasos |
| `calculadora_combustible_gui.py` | Punto de partida de la versión gráfica |
| `construir.py` | Arma la aplicación independiente |
| `tests/` | Pruebas automáticas |

## Servicios que usa

Los cálculos se hacen en el propio computador. Estos servicios gratuitos solo entregan datos:

- **Mapa:** [OpenStreetMap](https://www.openstreetmap.org/copyright)
- **Sugerencias de direcciones:** [Photon](https://photon.komoot.io)
- **Nombre de lugares:** [Nominatim](https://nominatim.org)
- **Rutas, alternativas y peajes:** [Valhalla](https://valhalla1.openstreetmap.de) (respaldo: [OSRM](https://project-osrm.org))
- **Precio del combustible:** Bencina en Línea, Comisión Nacional de Energía de Chile
- **Opcional:** Google Maps, si se configura una API key en el menú "Google Maps"

Son servidores públicos pensados para uso moderado: la app respeta sus límites de uso.
Los ajustes y lugares guardados quedan solo en el computador de cada persona.
