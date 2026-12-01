"""
Servicios de internet que usa la calculadora:
  * Configuración guardada (API key de Google)
  * Sugerencias de direcciones (Photon) y nombre de lugares (Nominatim / Google)
  * Rutas con alternativas y peajes (Valhalla, OSRM de respaldo, o Google Routes API)
  * Precios de combustible (Bencina en Línea, CNE)

No depende de la interfaz gráfica, así que se puede probar por separado.
"""

import gzip
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

from calculadora_combustible import FACTOR_CAMINO, haversine_km, normalizar

registro = logging.getLogger("calculadora")

# De dónde sale cada dato (se muestra en "Cómo se calculó" y se guarda en el historial)
FUENTE_VALHALLA = "Valhalla (OpenStreetMap)"
FUENTE_OSRM = "OSRM (OpenStreetMap)"
FUENTE_GOOGLE = "Google Routes API"
FUENTE_APROX = "Distancia aproximada (línea recta × 1,25)"

def _carpeta_datos(nombre="NaviGo", nombre_linux="navigo"):
    """Carpeta donde cada sistema guarda los datos de las aplicaciones."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / nombre
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / nombre
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / nombre_linux


def _traer_datos_anteriores(nueva, anterior):
    """La app antes se llamaba "Calculadora de viaje": la primera vez se copian su historial, lugares
    y ajustes a la carpeta de NaviGo (la carpeta anterior queda intacta, como respaldo)."""
    if nueva.exists() or not anterior.is_dir():
        return False
    try:
        shutil.copytree(anterior, nueva)
        return True
    except OSError:
        return False


CARPETA_DATOS = _carpeta_datos()
_traer_datos_anteriores(CARPETA_DATOS, _carpeta_datos("CalculadoraDeViaje", "calculadora-de-viaje"))
CONFIG = CARPETA_DATOS / "config_mapa.json"
CONFIG_ANTIGUA = Path(__file__).with_name("config_mapa.json")

MARGEN_TIEMPO = 1.30   # alternativas: como máximo 30 % más lentas que la ruta más rápida
MAX_RUTAS = 3          # nunca más de 3 opciones por tramo
CENTRO_INICIAL = (-33.45, -70.66)  # Santiago

USER_AGENT = "NaviGo/2.0 (app de escritorio)"


# ==========================================================================
# Configuración (API key de Google, opcional)
# ==========================================================================

def leer_api_key():
    for archivo in (CONFIG, CONFIG_ANTIGUA):
        try:
            clave = json.loads(archivo.read_text()).get("google_api_key", "").strip()
        except (OSError, ValueError):
            continue
        if clave:
            return clave
    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()


def guardar_api_key(clave):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"google_api_key": clave.strip()}, indent=2))
    os.chmod(CONFIG, 0o600)


# ==========================================================================
# Conexión a servicios web
# ==========================================================================

class ErrorServicio(Exception):
    pass


def _mensaje_error(d):
    if not isinstance(d, dict):
        return ""
    err = d.get("error")
    if isinstance(err, dict):
        return err.get("message", "")
    return d.get("message", "") or (str(err) if err else "")


def _pedir_json(url, cuerpo=None, cabeceras=None, servicio="el servicio"):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, headers={"User-Agent": USER_AGENT, **(cabeceras or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            contenido = r.read()
        if contenido[:2] == b"\x1f\x8b":  # algunos servidores responden comprimido aunque no se pida
            contenido = gzip.decompress(contenido)
        try:
            return json.loads(contenido.decode("utf-8"))
        except ValueError:
            raise ErrorServicio(f"{servicio} respondió algo que no se pudo leer.")
    except urllib.error.HTTPError as e:
        try:
            msg = _mensaje_error(json.load(e))
        except ValueError:
            msg = ""
        registro.warning("%s respondió con error %s: %s", servicio, e.code, msg)
        raise ErrorServicio(f"{servicio} respondió con error {e.code}. {msg}".strip())
    except urllib.error.URLError as e:
        # El Python de macOS trae un LibreSSL antiguo que algunos servidores rechazan:
        # en ese caso se repite la consulta con curl (incluido en macOS, Windows 10+ y casi todo Linux).
        if "SSL" in str(e.reason):
            return _pedir_json_curl(url, datos, cabeceras, servicio)
        registro.warning("Sin conexión con %s: %s", servicio, e.reason)
        raise ErrorServicio(f"No hay conexión con {servicio} ({e.reason}).")


def _pedir_json_curl(url, datos, cabeceras, servicio):
    cmd = ["curl", "-sS", "--compressed", "--max-time", "20", "-A", USER_AGENT, "-w", "\n%{http_code}"]
    for k, v in (cabeceras or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    if datos is not None:
        cmd += ["--data-binary", "@-"]
    try:
        sin_ventana = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform.startswith("win") else {}
        r = subprocess.run(cmd + [url], input=datos, capture_output=True, timeout=30, **sin_ventana)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErrorServicio(f"No hay conexión con {servicio} ({e}).")
    if r.returncode != 0:
        raise ErrorServicio(f"No hay conexión con {servicio} ({r.stderr.decode(errors='ignore').strip()}).")
    cuerpo, _, codigo = r.stdout.decode("utf-8", errors="replace").rpartition("\n")
    try:
        d = json.loads(cuerpo)
    except ValueError:
        raise ErrorServicio(f"{servicio} respondió con error {codigo}.")
    if not codigo.startswith("2"):
        raise ErrorServicio(f"{servicio} respondió con error {codigo}. {_mensaje_error(d)}".strip())
    return d


def decodificar_polyline(cadena, precision=5):
    """Decodifica el formato 'encoded polyline' (Google/OSRM: precisión 5, Valhalla: 6) a [[lat, lon], ...]."""
    factor = 10 ** precision
    coords, i, lat, lon = [], 0, 0, 0
    while i < len(cadena):
        valores = []
        for _ in range(2):
            resultado, desplazamiento = 0, 0
            while True:
                b = ord(cadena[i]) - 63
                i += 1
                resultado |= (b & 0x1F) << desplazamiento
                desplazamiento += 5
                if b < 0x20:
                    break
            valores.append(~(resultado >> 1) if resultado & 1 else resultado >> 1)
        lat += valores[0]
        lon += valores[1]
        coords.append([lat / factor, lon / factor])
    return coords


# ---------------------------------------------------------------- lugares

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"

_nominatim_lock = threading.Lock()
_nominatim_ultima = [0.0]


# Abreviaturas chilenas que Photon no entiende: se expanden antes de buscar
ABREVIATURAS = {
    "av": "avenida", "av.": "avenida", "avda": "avenida", "avda.": "avenida", "avd": "avenida",
    "pje": "pasaje", "pje.": "pasaje", "psje": "pasaje", "pdte": "presidente", "pdte.": "presidente",
    "gral": "general", "gral.": "general", "stgo": "santiago", "sta": "santa", "sta.": "santa",
    "sto": "santo", "sto.": "santo", "dr": "doctor", "dr.": "doctor", "cdte": "comandante",
    "pob": "población", "pob.": "población", "cnel": "coronel", "tte": "teniente", "ptje": "pasaje",
}
# Resultados que estorban al buscar una dirección (paraderos, accesos de metro, andenes, entradas)
EXCLUIR_OSM = ("!highway:bus_stop", "!public_transport", "!railway:subway_entrance", "!railway:platform",
               "!highway:platform", "!entrance", "!railway:stop", "!railway:tram_stop")
_EXCLUIR_LOCAL = {("highway", "bus_stop"), ("railway", "subway_entrance"), ("railway", "platform"),
                  ("highway", "platform"), ("railway", "stop"), ("railway", "tram_stop")}

_cache_sugerencias = OrderedDict()   # (consulta, zona) → resultados (sin distancia)
_CACHE_MAXIMO = 400


def normalizar_consulta(texto):
    """'Av. Providencia #1234' → 'avenida Providencia 1234' (lo que Photon entiende mejor)."""
    texto = texto.replace("#", " ")
    texto = re.sub(r"(?i)\b(?:n[°º]|nro\.?|num\.?)\s*(?=\d)", " ", texto)
    return " ".join(ABREVIATURAS.get(p.lower(), p) for p in texto.split()).strip()


def distancia_legible(km):
    return f"{round(km * 1000 / 50) * 50:.0f} m" if km < 1 else f"{km:.1f} km".replace(".", ",")


_ICONOS_LUGAR = {"shop": "🛍️", "amenity": "📍", "tourism": "🏛️", "leisure": "🌳", "aeroway": "✈️",
                 "railway": "🚉", "office": "🏢", "building": "🏢", "historic": "🏛️", "healthcare": "🏥"}


def _icono(p):
    """Ícono según el tipo de resultado: comercio/lugar, calle, dirección con número o ciudad."""
    clave = p.get("osm_key")
    if clave in _ICONOS_LUGAR and p.get("name"):
        return _ICONOS_LUGAR[clave]
    if clave == "landuse" and p.get("name"):  # malls y zonas comerciales están mapeados como zonas
        return "🛍️" if p.get("osm_value") in ("retail", "commercial") else "📍"
    if clave == "highway" or p.get("type") == "street":
        return "🛣️"
    if p.get("housenumber") or p.get("type") == "house":
        return "🏠"
    if clave == "place" or p.get("type") in ("city", "district", "locality", "county", "state", "country"):
        return "🏙️"
    return "📍"


def _con_distancia(sugerencia, cerca_de):
    """Agrega a la etiqueta el ícono y la distancia desde el punto de referencia."""
    s = dict(sugerencia)
    km = haversine_km(cerca_de, (s["lat"], s["lon"])) if cerca_de else None
    s["km"] = km
    texto = f"{s.get('icono', '📍')}  {s['titulo']}"
    if s.get("detalle"):
        texto += f" · {s['detalle']}"
    if km is not None:
        texto += f" · {distancia_legible(km)}"
    s["etiqueta"] = texto
    return s


def _zona(cerca_de):
    return (round(cerca_de[0], 1), round(cerca_de[1], 1))


def sugerencias(texto, cerca_de=CENTRO_INICIAL):
    """Photon: sugerencias de direcciones mientras se escribe (con memoria de búsquedas)."""
    consulta = normalizar_consulta(texto)
    clave = (consulta.lower(), _zona(cerca_de))
    if clave in _cache_sugerencias:
        _cache_sugerencias.move_to_end(clave)
        return [_con_distancia(s, cerca_de) for s in _cache_sugerencias[clave]]
    parametros = urllib.parse.urlencode({"q": consulta, "limit": 9, "lat": cerca_de[0], "lon": cerca_de[1],
                                         "osm_tag": EXCLUIR_OSM}, doseq=True)
    d = _pedir_json(PHOTON_URL + "?" + parametros, servicio="Photon")
    resultado, vistos = [], set()
    for f in d.get("features", []):
        p = f.get("properties", {})
        if (p.get("osm_key"), p.get("osm_value")) in _EXCLUIR_LOCAL or p.get("osm_key") == "public_transport":
            continue
        lon, lat = f["geometry"]["coordinates"]
        calle = " ".join(x for x in (p.get("street"), p.get("housenumber")) if x)
        titulo = p.get("name") or calle
        ciudad = p.get("city") or p.get("county") or p.get("district")
        pais = p.get("country") if p.get("countrycode", "").upper() != "CL" else None
        partes = []
        for x in (calle, ciudad, None if ciudad else p.get("state"), pais):
            # sin repetir lo que ya dice el título ni partes duplicadas
            if x and x not in partes and x not in (titulo or "") and (titulo or "") not in x:
                partes.append(x)
        detalle = ", ".join(partes)
        clave_lugar = (titulo, ciudad)
        if not (titulo or detalle) or clave_lugar in vistos:
            continue
        vistos.add(clave_lugar)
        nombre = titulo if not ciudad or ciudad == titulo else f"{titulo}, {ciudad}"
        resultado.append({"titulo": titulo or detalle, "detalle": detalle if titulo else "", "icono": _icono(p),
                          "nombre": nombre or detalle, "lat": lat, "lon": lon})
        if len(resultado) == 6:
            break
    _cache_sugerencias[clave] = resultado
    while len(_cache_sugerencias) > _CACHE_MAXIMO:
        _cache_sugerencias.popitem(last=False)
    return [_con_distancia(s, cerca_de) for s in resultado]


def sugerencias_en_memoria(texto, cerca_de=CENTRO_INICIAL):
    """Sugerencias instantáneas (sin internet): resultados ya buscados que siguen calzando con lo escrito.

    Si antes se buscó "costanera" y ahora se escribe "costanera ce", muestra al tiro los resultados
    de "costanera" que contienen "ce", mientras llega la respuesta nueva.
    """
    consulta = normalizar(normalizar_consulta(texto))
    palabras = consulta.split()
    if not palabras:
        return []
    zona = _zona(cerca_de)
    mejor = None
    for (q, z), resultados in reversed(_cache_sugerencias.items()):
        q = normalizar(q)
        if z == zona and consulta.startswith(q) and (mejor is None or len(q) > len(mejor[0])):
            mejor = (q, resultados)
    if not mejor:
        return []
    calzan = [s for s in mejor[1]
              if all(p in normalizar(f"{s['titulo']} {s.get('detalle', '')}") for p in palabras)]
    return [_con_distancia(s, cerca_de) for s in calzan]


def _nominatim(ruta, parametros):
    """Consulta Nominatim respetando su límite de 1 consulta por segundo."""
    with _nominatim_lock:
        espera = 1.05 - (time.monotonic() - _nominatim_ultima[0])
        if espera > 0:
            time.sleep(espera)
        try:
            return _pedir_json(NOMINATIM_URL + ruta + "?" + urllib.parse.urlencode(
                {**parametros, "format": "jsonv2", "accept-language": "es"}), servicio="Nominatim")
        finally:
            _nominatim_ultima[0] = time.monotonic()


def nombre_de_lugar_osm(lat, lon):
    d = _nominatim("reverse", {"lat": lat, "lon": lon, "zoom": 17, "addressdetails": 1})
    if "error" in d:
        return None
    a = d.get("address") or {}
    calle = next((a[k] for k in ("road", "pedestrian", "suburb", "neighbourhood") if k in a), None)
    if calle and a.get("house_number"):
        calle = f"{calle} {a['house_number']}"
    ciudad = next((a[k] for k in ("city", "town", "village", "hamlet", "municipality", "county") if k in a), None)
    partes = [x for x in (calle, ciudad) if x]
    if partes:
        return ", ".join(dict.fromkeys(partes))
    return ", ".join((d.get("display_name") or "").split(", ")[:2]) or None


def nombre_de_lugar_google(lat, lon, clave):
    d = _pedir_json(GEOCODE_URL + "?" + urllib.parse.urlencode(
        {"latlng": f"{lat},{lon}", "key": clave, "language": "es"}), servicio="Google")
    if d.get("status") != "OK":
        return None
    return ", ".join(d["results"][0]["formatted_address"].split(", ")[:2])


# ------------------------------------------------------------------ rutas

VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

_valhalla_lock = threading.Lock()
_valhalla_ultima = [0.0]


def _filtrar_por_tiempo(opciones):
    """Deja la más rápida y, como alternativas, solo las que no tardan más de MARGEN_TIEMPO.
    Si la más rápida tiene peajes, procura dejar entre las opciones una ruta sin peajes
    (solo si también cumple el margen de tiempo)."""
    opciones.sort(key=lambda o: o["seg"])
    rapida = opciones[0]["seg"]
    elegidas = []
    for o in opciones:
        if o["seg"] > rapida * MARGEN_TIEMPO:
            continue
        if any(abs(o["km"] - e["km"]) < 0.3 and abs(o["seg"] - e["seg"]) < 60 for e in elegidas):
            continue  # prácticamente la misma ruta
        elegidas.append(o)
    sin_peaje = next((o for o in elegidas if o.get("peaje") is False), None)
    resultado = elegidas[:MAX_RUTAS]
    if sin_peaje and sin_peaje not in resultado:
        resultado[-1] = sin_peaje  # hay 3: la última alternativa cede su lugar a la ruta sin peajes
    return resultado


def _via_valhalla(leg):
    """Las 2 calles o rutas donde más kilómetros se recorren."""
    largo = {}
    for m in leg.get("maneuvers", []):
        for nombre in m.get("street_names", []):
            nombre = nombre.split(", Sector")[0].split(" Sector:")[0].strip(" ,")
            if nombre and not nombre.isdigit() and ":" not in nombre:
                largo[nombre] = largo.get(nombre, 0) + m.get("length", 0)
    return ", ".join(sorted(largo, key=largo.get, reverse=True)[:2])


def _valhalla(a, b, evitar_peajes):
    cuerpo = {
        "locations": [{"lat": a["lat"], "lon": a["lon"]}, {"lat": b["lat"], "lon": b["lon"]}],
        "costing": "auto",
        "costing_options": {"auto": {"use_tolls": 0 if evitar_peajes else 0.5}},
        "alternates": 0 if evitar_peajes else 2,
        "directions_options": {"units": "kilometers", "language": "es-ES"},
    }
    with _valhalla_lock:  # uso respetuoso del servidor público: máx. ~2 consultas por segundo
        espera = 0.5 - (time.monotonic() - _valhalla_ultima[0])
        if espera > 0:
            time.sleep(espera)
        try:
            d = _pedir_json(VALHALLA_URL, cuerpo, {"Content-Type": "application/json"},
                            servicio="el servicio de rutas (Valhalla)")
        finally:
            _valhalla_ultima[0] = time.monotonic()
    viajes = [d["trip"]] + [x["trip"] for x in d.get("alternates", [])] if "trip" in d else []
    opciones = []
    for t in viajes:
        leg = t["legs"][0]
        camino = decodificar_polyline(leg["shape"], precision=6)
        opciones.append({
            "km": t["summary"]["length"],
            "seg": int(t["summary"]["time"]),
            "camino": camino,
            "via": _via_valhalla(leg),
            "peaje": bool(t["summary"].get("has_toll")),
            "segmentos_peaje": _segmentos_peaje(leg, camino),
            "fuente": FUENTE_VALHALLA,
        })
    return opciones


def _segmentos_peaje(leg, camino):
    """Tramos de la ruta por vías con peaje: [{nombre, km, lat, lon}] (para estimar peajes y TAG).

    Cada tramo se corta donde entra o sale de Santiago, porque dentro de la ciudad se cobra TAG por km
    (por ejemplo, la Ruta 5 dentro de Santiago es Autopista Central) y fuera, en plazas de peaje.
    """
    from peajes import SANTIAGO  # import local: peajes no depende de servicios
    sur, norte, oeste, este = SANTIAGO
    dentro = lambda p: sur <= p[0] <= norte and oeste <= p[1] <= este  # noqa: E731
    segmentos = []
    for m in leg.get("maneuvers", []):
        if not (m.get("toll") and m.get("length")):
            continue
        nombre = ", ".join(m.get("street_names", [])) or "Autopista con peaje"
        i0 = min(m.get("begin_shape_index", 0), len(camino) - 1)
        i1 = min(m.get("end_shape_index", i0), len(camino) - 1)
        actual = {"nombre": nombre, "km": 0.0, "lat": camino[i0][0], "lon": camino[i0][1]}
        for a, b in zip(camino[i0:i1], camino[i0 + 1:i1 + 1]):
            if dentro(b) != dentro((actual["lat"], actual["lon"])) and actual["km"] > 0:
                segmentos.append(actual)
                actual = {"nombre": nombre, "km": 0.0, "lat": b[0], "lon": b[1]}
            actual["km"] += haversine_km(a, b)
        if actual["km"] > 0 or i1 == i0:
            actual["km"] = actual["km"] or m["length"]
            segmentos.append(actual)
    return segmentos


def alternativas_valhalla(a, b):
    opciones = _valhalla(a, b, evitar_peajes=False)
    if not opciones:
        raise ErrorServicio(f"No encontramos un camino en auto entre «{a['nombre']}» y «{b['nombre']}».")
    if all(o["peaje"] for o in opciones):
        try:
            opciones += [o for o in _valhalla(a, b, evitar_peajes=True) if not o["peaje"]]
        except ErrorServicio:
            pass  # la ruta sin peajes es un extra: si falla, seguimos con las demás
    return _filtrar_por_tiempo(opciones)


def alternativas_osrm(a, b):
    coords = f"{a['lon']:.6f},{a['lat']:.6f};{b['lon']:.6f},{b['lat']:.6f}"
    d = _pedir_json(OSRM_URL + coords + "?alternatives=3&overview=full&geometries=polyline&steps=true",
                    servicio="el servicio de rutas (OSRM)")
    if d.get("code") != "Ok" or not d.get("routes"):
        raise ErrorServicio(f"No encontramos un camino en auto entre «{a['nombre']}» y «{b['nombre']}».")
    return _filtrar_por_tiempo([{
        "km": r["distance"] / 1000,
        "seg": int(r["duration"]),
        "camino": decodificar_polyline(r["geometry"]),
        "via": r["legs"][0].get("summary", ""),
        "peaje": None,  # OSRM no informa peajes
        "fuente": FUENTE_OSRM,
    } for r in d["routes"]])


def _google(a, b, clave, evitar_peajes):
    def wp(p):
        return {"location": {"latLng": {"latitude": p["lat"], "longitude": p["lon"]}}}
    d = _pedir_json(ROUTES_URL, {
        "origin": wp(a), "destination": wp(b), "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE", "computeAlternativeRoutes": not evitar_peajes,
        "routeModifiers": {"avoidTolls": evitar_peajes},
        "extraComputations": ["TOLLS"],
        "languageCode": "es-419", "units": "METRIC",
    }, {
        "Content-Type": "application/json", "X-Goog-Api-Key": clave,
        "X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline,"
                            "routes.description,routes.travelAdvisory.tollInfo",
    }, servicio="Google")
    opciones = []
    for r in d.get("routes", []):
        peaje = r.get("travelAdvisory", {}).get("tollInfo")
        precio = None
        for p in (peaje or {}).get("estimatedPrice", []):
            if p.get("currencyCode") == "CLP":
                precio = int(p.get("units", 0)) + p.get("nanos", 0) / 1e9
        opciones.append({
            "km": r.get("distanceMeters", 0) / 1000,
            "seg": int(str(r.get("duration", "0s")).rstrip("s") or 0),
            "camino": decodificar_polyline(r["polyline"]["encodedPolyline"]),
            "via": r.get("description", ""),
            "peaje": peaje is not None,
            "peaje_clp": precio,
            "fuente": FUENTE_GOOGLE,
        })
    return opciones


def alternativas_google(a, b, clave):
    opciones = _google(a, b, clave, evitar_peajes=False)
    if not opciones:
        raise ErrorServicio(f"Google no encontró un camino en auto entre «{a['nombre']}» y «{b['nombre']}».")
    if all(o["peaje"] for o in opciones):
        try:
            opciones += [o for o in _google(a, b, clave, evitar_peajes=True) if not o["peaje"]]
        except ErrorServicio:
            pass
    return _filtrar_por_tiempo(opciones)


def alternativas_gratis(a, b):
    """Valhalla (con peajes y rutas sin peaje); si no responde, OSRM como respaldo."""
    try:
        return alternativas_valhalla(a, b)
    except ErrorServicio:
        return alternativas_osrm(a, b)


def calcular_rutas(puntos, clave):
    """Para cada tramo, devuelve 1 a 3 opciones de ruta ordenadas de la más rápida a la más lenta."""
    return [alternativas_google(a, b, clave) if clave else alternativas_gratis(a, b)
            for a, b in zip(puntos, puntos[1:])]


def rutas_aproximadas(puntos):
    return [[{"km": round(haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) * FACTOR_CAMINO, 1),
              "seg": None, "camino": [[a["lat"], a["lon"]], [b["lat"], b["lon"]]], "via": "", "aprox": True,
              "fuente": FUENTE_APROX}]
            for a, b in zip(puntos, puntos[1:])]


# ==========================================================================
# Búsqueda de respaldo (si Photon no responde, al apretar Enter)
# ==========================================================================

def buscar_direccion(texto, cerca_de=CENTRO_INICIAL):
    """Lista de lugares para un texto: Photon y, si falla, Nominatim (una sola búsqueda, no autocompletado)."""
    try:
        return sugerencias(texto, cerca_de)
    except ErrorServicio:
        d = _nominatim("search", {"q": texto, "limit": 3, "addressdetails": 1, "countrycodes": "cl"})
        return [{"etiqueta": r.get("display_name", texto), "nombre": ", ".join(r.get("display_name", texto).split(", ")[:2]),
                 "lat": float(r["lat"]), "lon": float(r["lon"])} for r in d]


# ==========================================================================
# Ajustes guardados (vehículo, combustible, precio, tamaño de letra, lugares frecuentes)
# ==========================================================================

AJUSTES = CARPETA_DATOS / "ajustes.json"


def leer_ajustes():
    try:
        datos = json.loads(AJUSTES.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_ajustes(datos):
    try:
        CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
        temporal = AJUSTES.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(AJUSTES)  # escritura atómica: nunca queda un archivo a medias
    except OSError:
        pass  # si no se puede guardar, la app sigue funcionando igual


# ==========================================================================
# Precio actual del combustible: Bencina en Línea (Comisión Nacional de Energía)
# Son los datos públicos que usa el sitio bencinaenlinea.cl (no requieren registro).
# ==========================================================================

BENCINA_EN_LINEA_URL = "https://api.bencinaenlinea.cl/api/busqueda_estacion_filtro"
CACHE_PRECIOS = CARPETA_DATOS / "precios_bencineras.json"
VIGENCIA_PRECIOS = 3 * 3600  # segundos: se vuelven a descargar cada 3 horas
FORMATO_PRECIOS = 2           # sube cuando cambia lo que se guarda de cada bencinera

# Clave de COMBUSTIBLES → códigos de Bencina en Línea (con "A" adelante = otra modalidad de atención)
CODIGOS_BENCINA = {
    "1": ("93", "A93"), "2": ("95", "A95"), "3": ("97", "A97"), "4": ("DI", "ADI"),
    "5": ("GLP",), "6": ("GNC",), "7": ("93", "A93"),  # híbrido: carga bencina 93
}

_precios_cache = {"hora": 0.0, "estaciones": None}
_precios_lock = threading.Lock()


def _resumir_estaciones(datos):
    """Deja solo lo necesario de cada bencinera: posición y precio por código de combustible."""
    estaciones = []
    for e in datos:
        try:
            lat, lon = float(e["latitud"]), float(e["longitud"])
        except (KeyError, TypeError, ValueError):
            continue
        precios = {}
        for c in e.get("combustibles") or []:
            try:
                precio = float(c.get("precio") or 0)
            except ValueError:
                continue
            if precio > 0:
                precios[c.get("nombre_corto")] = precio
        if precios and not e.get("en_mantenimiento_bandera"):
            estaciones.append({"lat": lat, "lon": lon, "comuna": e.get("comuna"),
                               "direccion": (e.get("direccion") or "").title(), "precios": precios})
    return estaciones


def estaciones_con_precio():
    """Bencineras con sus precios (usa una copia guardada de menos de 3 horas si existe)."""
    with _precios_lock:
        ahora = time.time()
        if _precios_cache["estaciones"] and ahora - _precios_cache["hora"] < VIGENCIA_PRECIOS:
            return _precios_cache["estaciones"]
        try:
            guardado = json.loads(CACHE_PRECIOS.read_text(encoding="utf-8"))
            if ahora - guardado["hora"] < VIGENCIA_PRECIOS and guardado.get("formato") == FORMATO_PRECIOS:
                _precios_cache.update(guardado)
                return guardado["estaciones"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        d = _pedir_json(BENCINA_EN_LINEA_URL, servicio="Bencina en Línea")
        estaciones = _resumir_estaciones(d.get("data", []) if isinstance(d, dict) else [])
        if not estaciones:
            raise ErrorServicio("Bencina en Línea no entregó precios.")
        _precios_cache.update(hora=ahora, estaciones=estaciones, formato=FORMATO_PRECIOS)
        try:
            CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
            CACHE_PRECIOS.write_text(json.dumps(_precios_cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return estaciones


def precio_cercano(clave_combustible, lat, lon, cantidad=10, estaciones=None):
    """Precio promedio del combustible en las `cantidad` bencineras más cercanas a (lat, lon).

    Devuelve {"precio", "estaciones", "distancia_km", "comuna"} o None si ese combustible
    no se vende en bencineras (eléctrico) o no hay datos.
    """
    codigos = CODIGOS_BENCINA.get(clave_combustible)
    if not codigos:
        return None
    if estaciones is None:
        estaciones = estaciones_con_precio()
    candidatas = []
    for e in estaciones:
        precios = [e["precios"][c] for c in codigos if c in e["precios"]]
        if precios:
            candidatas.append((haversine_km((lat, lon), (e["lat"], e["lon"])), min(precios), e.get("comuna")))
    if not candidatas:
        return None
    candidatas.sort()
    cerca = candidatas[:cantidad]
    return {
        "precio": round(sum(p for _, p, _ in cerca) / len(cerca)),
        "estaciones": len(cerca),
        "distancia_km": cerca[-1][0],
        "comuna": cerca[0][2],
        "fuente": "Bencina en Línea (Comisión Nacional de Energía)",
        "datos_de": _precios_cache["hora"] or None,  # cuándo se descargaron los precios (segundos epoch)
    }


def bencineras_en_ruta(clave_combustible, camino, max_km=0.8, cantidad=5, estaciones=None, separacion_km=0.4):
    """Bencineras a menos de `max_km` de la ruta, de la más barata a la más cara (para mostrarlas en el mapa).

    camino: [[lat, lon], ...] de la ruta elegida. Devuelve [{lat, lon, precio, direccion, comuna, km_ruta}].
    """
    codigos = CODIGOS_BENCINA.get(clave_combustible)
    if not codigos or len(camino) < 2:
        return []
    if estaciones is None:
        estaciones = estaciones_con_precio()
    paso = max(1, len(camino) // 400)          # basta con ~400 puntos de la ruta
    muestra = camino[::paso] + [camino[-1]]
    lats = [p[0] for p in muestra]
    lons = [p[1] for p in muestra]
    margen = max_km / 111 * 1.5
    sur, norte, oeste, este = min(lats) - margen, max(lats) + margen, min(lons) - margen, max(lons) + margen
    cerca = []
    for e in estaciones:
        if not (sur <= e["lat"] <= norte and oeste <= e["lon"] <= este):
            continue
        precios = [e["precios"][c] for c in codigos if c in e["precios"]]
        if not precios:
            continue
        km = min(haversine_km((e["lat"], e["lon"]), (p[0], p[1])) for p in muestra)
        if km <= max_km:
            cerca.append({"lat": e["lat"], "lon": e["lon"], "precio": min(precios), "km_ruta": km,
                          "direccion": e.get("direccion", ""), "comuna": e.get("comuna", "")})
    cerca.sort(key=lambda b: (b["precio"], b["km_ruta"]))
    elegidas = []
    for b in cerca:  # las más baratas, sin amontonar en el mapa dos que estén muy juntas
        if all(haversine_km((b["lat"], b["lon"]), (x["lat"], x["lon"])) >= separacion_km for x in elegidas):
            elegidas.append(b)
        if len(elegidas) == cantidad:
            break
    return elegidas
