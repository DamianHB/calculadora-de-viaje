<p align="center"><img src="icono.png" alt="Ícono de NaviGo" width="96"></p>

<h1 align="center">NaviGo</h1>
<p align="center"><b>Tu viaje, con el costo real.</b></p>

Aplicación de escritorio para saber **cuánto combustible y dinero gastarás en un viaje**, con un
mapa al estilo de Google Maps y Waze. Pensada para usarse con los mínimos clics: escribes a dónde
vas y la ruta, el costo y los peajes aparecen solos.

<p align="center">
  <img src="docs/captura-principal.jpg" alt="NaviGo: mapa a pantalla completa con la ruta de Plaza de Armas a Viña del Mar en cian, una ruta alternativa en gris, burbujas con tiempo y costo, bencineras con su precio y un panel flotante con el total de $20.894" width="100%">
</p>

<p align="center">
  <img src="docs/captura-resultado.png" alt="Resultado del viaje: $20.894 en total, 9,1 litros, 125,2 km y 1 h 31 min; $6.965 por persona entre 3; peajes y TAG estimados en $7.070; bencinera más barata en la ruta; dos rutas para elegir con su costo" width="380">
  <br><em>Resultado: costo con peajes incluidos, cuánto paga cada uno, la bencina más barata en la ruta y rutas para elegir.</em>
</p>

## Funciones

**Mapa y rutas**
- Mapa moderno con zoom suave, **edificios en 3D** y la ruta dibujada con animación.
- **2 o 3 rutas alternativas** (solo las que tardan hasta un 30 % más que la más rápida), con
  burbujas de tiempo y costo; se elige una tocándola en el mapa o en la lista.
- **Pines arrastrables** para ajustar el lugar exacto de salida, paradas y llegada.
- **Bencineras con su precio** cerca de la ruta, con la más barata destacada (como en Waze).

**Direcciones con mínimos clics**
- Sugerencias **al instante** (tus lugares, viajes anteriores y búsquedas ya hechas) mientras llegan
  las de internet; entiende abreviaturas chilenas (av, pje, gral, stgo…).
- El origen viene relleno con el de tu último viaje y, al elegir el destino, todo se calcula solo.

**Costos**
- **Peajes y TAG estimados** (plazas de carretera y autopistas urbanas según horario), incluidos en
  el total y corregibles a mano; opción de ruta **sin peajes** cuando existe.
- **Precio de hoy** del combustible: promedio de las 10 bencineras más cercanas al origen.
- Detecta solo si el viaje es de **ciudad, mixto o carretera** y ajusta el consumo.
- **Ida y vuelta**, personas en el auto, equipaje y aire acondicionado.
- **Dividir el gasto** entre varias personas y **copiar el resumen** para WhatsApp.

**Trazabilidad**
- **Historial de viajes**: cada viaje queda guardado y se repite con un clic.
- **"Cómo se calculó"**: de dónde salió cada dato (lugares, rutas, peajes, precio y consumo) y la
  cuenta paso a paso. El historial se exporta a Excel (CSV).

**Diseño**
- Panel flotante que se adapta al tamaño de la ventana (abajo en ventanas angostas, como en el
  celular), paleta minimalista con acento cian y letra ajustable.
- También funciona sin internet, con distancias aproximadas y precios de referencia.

## Descargar

En la página de **Releases** de este repositorio están las versiones listas para usar:

| Sistema | Archivo |
|---|---|
| Mac con chip Apple (M1 o más nuevo), macOS 13+ | `NaviGo-macOS-Apple.dmg` |
| Windows 10 / 11 (64 bits) | `NaviGo-Windows.zip` |
| Linux de 64 bits (Ubuntu 22.04+ o similar) | `NaviGo-Linux.tar.gz` |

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
| `peajes.py` | Estimación de peajes y TAG con la tabla de tarifas 2026 (se actualiza cada enero) |
| `historial.py` | Historial de viajes con trazabilidad ("Cómo se calculó") y exportación a Excel |
| `mapa.py` | Mapa dentro de la ventana |
| `estilo.py` | Colores, textos y apariencia |
| `ventana.py` | La ventana: mapa a pantalla completa con panel flotante |
| `calculadora_combustible_gui.py` | Punto de partida de la versión gráfica |
| `construir.py` | Arma la aplicación independiente |
| `tests/` | Pruebas automáticas |

## Servicios que usa

Los cálculos se hacen en el propio computador. Estos servicios gratuitos solo entregan datos:

- **Mapa moderno (vectorial, 3D):** [MapLibre GL](https://maplibre.org) con el estilo de [OpenFreeMap](https://openfreemap.org); si no puede cargar, se usa el mapa clásico de [OpenStreetMap](https://www.openstreetmap.org/copyright)
- **Sugerencias de direcciones:** [Photon](https://photon.komoot.io)
- **Nombre de lugares:** [Nominatim](https://nominatim.org)
- **Rutas, alternativas y peajes:** [Valhalla](https://valhalla1.openstreetmap.de) (respaldo: [OSRM](https://project-osrm.org))
- **Precio del combustible y bencineras:** Bencina en Línea, Comisión Nacional de Energía de Chile
- **Tarifas de peajes y TAG 2026:** MOP y concesionarias (ver las fuentes en `peajes.py`); ubicación de las plazas: OpenStreetMap
- **Opcional:** Google Maps, si se configura una API key en el menú "Google Maps"

Son servidores públicos pensados para uso moderado: la app respeta sus límites de uso.
Los ajustes y lugares guardados quedan solo en el computador de cada persona.
