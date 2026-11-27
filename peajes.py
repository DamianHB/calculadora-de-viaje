"""
Estimación del costo de peajes y TAG de una ruta en Chile (tarifas 2026).

Cómo se calcula:
  1. Plazas de peaje de carretera: si la ruta pasa por una plaza conocida (a menos de 60 m de su
     ubicación), se cobra su tarifa. Ubicaciones: OpenStreetMap (barrier=toll_booth).
  2. Autopistas urbanas de Santiago (TAG, cobro por pórtico): km recorridos × tarifa por km según
     el horario: fuera de punta (TBFP), punta (TBP) o saturación (TS).
  3. Carreteras con peaje donde no se identificó ninguna plaza (por ejemplo Ruta 78, que cobra por
     pórticos "free flow"): km × tarifa promedio por km de esa ruta.
  4. Se ajusta por tipo de vehículo (moto, auto/camioneta, camión/bus).

Es una ESTIMACIÓN: el cobro real por pórtico, los horarios exactos de punta y saturación y los
reajustes pueden cambiar el valor. Las tarifas se reajustan cada enero: actualizar TARIFAS_AÑO,
PLAZAS y AUTOPISTAS_URBANAS con los valores publicados por el MOP y las concesionarias.

Fuentes (consultadas en noviembre de 2026):
  * Plazas: Chócale, "Peajes 2026: conoce las tarifas" (feb-2026), elaborado con los datos de
    cada concesionaria y el MOP.
  * Autopistas urbanas: tarifas por km 2026 publicadas por Costanera Norte y Autopista Central
    (Meganoticias, Autofact, El Ágora); el resto usa el promedio de ambas.
  * Rutas sin plaza identificada: tarifas por tramo de chilepeajes.cl (abr-2026) divididas por su largo.
"""

from datetime import datetime

from calculadora_combustible import haversine_km, num, pesos

TARIFAS_AÑO = 2026
FUENTE = (f"tabla de tarifas {TARIFAS_AÑO} de la app (MOP y concesionarias, vía Chócale y "
          "concesionarias urbanas); ubicación de plazas: OpenStreetMap")

# Plazas de peaje troncales (autos y camionetas). punta = None si la plaza no tiene tarifa punta.
PLAZAS = [
    # Ruta 5 Norte
    {"nombre": "Lampa", "ruta": "Ruta 5 Norte", "lat": -33.2357, "lon": -70.7589, "normal": 900, "punta": None},
    {"nombre": "Las Vegas", "ruta": "Ruta 5 Norte", "lat": -32.8436, "lon": -70.9893, "normal": 2900, "punta": None},
    {"nombre": "El Melón", "ruta": "Ruta 5 Norte", "lat": -32.6296, "lon": -71.2307, "normal": 2900, "punta": None},
    {"nombre": "Pichidangui", "ruta": "Ruta 5 Norte", "lat": -32.1749, "lon": -71.5209, "normal": 2900, "punta": None},
    {"nombre": "Punta Colorada", "ruta": "Ruta 5 Norte", "lat": -29.3711, "lon": -71.0731, "normal": 3150, "punta": None},
    {"nombre": "Cachiyuyo", "ruta": "Ruta 5 Norte", "lat": -29.0867, "lon": -70.9170, "normal": 3150, "punta": None},
    {"nombre": "Totoral", "ruta": "Ruta 5 Norte", "lat": -27.9971, "lon": -70.5658, "normal": 2900, "punta": None},
    # Ruta 5 Sur
    {"nombre": "Angostura", "ruta": "Ruta 5 Sur", "lat": -33.9076, "lon": -70.7312, "normal": 3800, "punta": None},
    {"nombre": "Santa Clara", "ruta": "Ruta 5 Sur", "lat": -36.9093, "lon": -72.3421, "normal": 3400, "punta": None},
    {"nombre": "Las Maicas", "ruta": "Ruta 5 Sur", "lat": -37.8065, "lon": -72.3309, "normal": 3400, "punta": None},
    {"nombre": "Púa", "ruta": "Ruta 5 Sur", "lat": -38.3628, "lon": -72.3860, "normal": 3600, "punta": None},
    {"nombre": "Quepe", "ruta": "Ruta 5 Sur", "lat": -38.9158, "lon": -72.6241, "normal": 3600, "punta": None},
    {"nombre": "Lanco", "ruta": "Ruta 5 Sur", "lat": -39.4804, "lon": -72.8064, "normal": 3600, "punta": None},
    {"nombre": "La Unión", "ruta": "Ruta 5 Sur", "lat": -40.2281, "lon": -72.9388, "normal": 3600, "punta": None},
    # Ruta 68 (Santiago - Valparaíso / Viña del Mar)
    {"nombre": "Lo Prado", "ruta": "Ruta 68", "lat": -33.4569, "lon": -70.8985, "normal": 2700, "punta": 4000},
    {"nombre": "Zapata", "ruta": "Ruta 68", "lat": -33.3711, "lon": -71.2998, "normal": 2700, "punta": 4000},
    # Ruta 57 (Los Libertadores)
    {"nombre": "Las Canteras", "ruta": "Ruta 57", "lat": -33.3108, "lon": -70.7023, "normal": 1400, "punta": None},
    {"nombre": "San José", "ruta": "Ruta 57", "lat": -33.2701, "lon": -70.7355, "normal": 1400, "punta": None},
    {"nombre": "Chacabuco", "ruta": "Ruta 57", "lat": -33.0008, "lon": -70.6872, "normal": 3300, "punta": None},
    # Otras rutas
    {"nombre": "Las Cardas", "ruta": "Ruta 43", "lat": -30.3302, "lon": -71.2439, "normal": 3700, "punta": None},
    {"nombre": "Huinanco", "ruta": "Ruta 146", "lat": -36.9603, "lon": -72.7284, "normal": 3900, "punta": None},
    {"nombre": "Puentes Negros", "ruta": "Ruta 146", "lat": -37.1113, "lon": -72.2714, "normal": 550, "punta": None},
    {"nombre": "Agua Amarilla", "ruta": "Ruta 152", "lat": -36.7300, "lon": -72.8602, "normal": 4400, "punta": None},
]

# Autopistas urbanas de Santiago: $/km para autos (fuera de punta, punta, saturación)
AUTOPISTAS_URBANAS = {
    "Costanera Norte": (107, 206, 312),
    "Autopista Central": (104, 208, 312),
}
URBANA_PROMEDIO = (105, 207, 312)  # Vespucio Norte/Sur/Oriente, Nororiente, túneles: promedio de las anteriores
SANTIAGO = (-33.72, -33.28, -70.90, -70.42)  # sur, norte, oeste, este

# Carreteras sin plaza identificada: $/km para autos (tarifa por tramo ÷ largo del tramo)
POR_KM_INTERURBANO = {"78": 36, "68": 69, "57": 50, "5S": 55, "5N": 48}
# En la Ruta 5 la tabla no tiene todas las plazas: se usa el mayor entre las plazas conocidas y km × tarifa
RUTAS_PLAZAS_INCOMPLETAS = {"5S", "5N"}
POR_KM_DEFECTO = 50

# Multiplicador por tipo de vehículo (claves de VEHICULOS): moto, camión y bus
FACTOR_VEHICULO = {"1": 0.3, "7": 2.0, "8": 2.0}

BANDAS = {"normal": "fuera de punta", "punta": "punta", "saturacion": "saturación"}
DISTANCIA_PLAZA_KM = 0.06


def banda_horaria(cuando=None, eleccion="auto"):
    """Horario tarifario: 'normal', 'punta' o 'saturacion'.

    En automático usa la hora: días hábiles de 07:00 a 10:00 y de 17:00 a 20:00 es punta;
    el resto, fuera de punta. (La saturación la decretan las autopistas en ciertos pórticos:
    solo se usa si la persona la elige.)
    """
    if eleccion in BANDAS:
        return eleccion
    cuando = cuando or datetime.now()
    if cuando.weekday() < 5 and (7 <= cuando.hour < 10 or 17 <= cuando.hour < 20):
        return "punta"
    return "normal"


def _en_santiago(lat, lon):
    sur, norte, oeste, este = SANTIAGO
    return sur <= lat <= norte and oeste <= lon <= este


def _autopista_urbana(nombre):
    n = nombre.lower()
    if "costanera norte" in n or "kennedy" in n:
        return "Costanera Norte"
    if "central" in n or "velásquez" in n or "velasquez" in n or n.split(",")[0].strip() == "5":
        return "Autopista Central"
    return None


def _ruta_interurbana(nombre, lat):
    """'68', '78', '57', '5S' o '5N' según el nombre del tramo (None si no es una carretera conocida)."""
    partes = [p.strip() for p in nombre.replace("Ruta", "").split(",")]
    for numero in ("78", "68", "57"):
        if numero in partes:
            return numero
    if "5" in partes:
        if "Norte" in nombre:
            return "5N"
        if "Sur" in nombre:
            return "5S"
        return "5N" if lat > SANTIAGO[1] else "5S"
    return None


def _clave_plaza(plaza):
    ruta = plaza["ruta"].replace("Ruta ", "")
    return {"5 Norte": "5N", "5 Sur": "5S"}.get(ruta, ruta)


def plazas_en_ruta(camino, distancia_km=DISTANCIA_PLAZA_KM):
    """Plazas de la tabla por las que pasa la ruta (camino: [[lat, lon], ...])."""
    if len(camino) < 2:
        return []
    margen = 0.01
    sur = min(p[0] for p in camino) - margen
    norte = max(p[0] for p in camino) + margen
    oeste = min(p[1] for p in camino) - margen
    este = max(p[1] for p in camino) + margen
    encontradas = []
    for plaza in PLAZAS:
        if not (sur <= plaza["lat"] <= norte and oeste <= plaza["lon"] <= este):
            continue
        cerca = [p for p in camino if abs(p[0] - plaza["lat"]) < 0.01 and abs(p[1] - plaza["lon"]) < 0.01]
        if any(haversine_km((plaza["lat"], plaza["lon"]), (p[0], p[1])) <= distancia_km for p in cerca):
            encontradas.append(plaza)
    return encontradas


def estimar_peajes(camino, segmentos=None, banda="normal", clave_vehiculo="3"):
    """Estima los peajes y TAG de una ruta.

    camino:     [[lat, lon], ...] de la ruta.
    segmentos:  tramos con peaje que informa el servicio de rutas: [{nombre, km, lat, lon}] (o None).
    Devuelve {"total": pesos, "detalle": [{"nombre", "texto", "monto"}], "banda": ...}.
    """
    factor = FACTOR_VEHICULO.get(clave_vehiculo, 1.0)
    detalle = []

    for plaza in plazas_en_ruta(camino):
        tarifa = plaza["punta"] if banda in ("punta", "saturacion") and plaza["punta"] else plaza["normal"]
        monto = round(tarifa * factor)
        horario = " (punta)" if tarifa == plaza["punta"] else ""
        detalle.append({"nombre": f"Plaza {plaza['nombre']}", "monto": monto,
                        "texto": f"Plaza {plaza['nombre']} ({plaza['ruta']}){horario}: {pesos(monto)}"})
    plazas_por_ruta = {}
    for d, plaza in zip(detalle, plazas_en_ruta(camino)):
        plazas_por_ruta[_clave_plaza(plaza)] = plazas_por_ruta.get(_clave_plaza(plaza), 0) + d["monto"]

    urbanas, interurbanas = {}, {}
    for s in segmentos or []:
        ruta = _ruta_interurbana(s["nombre"], s["lat"])
        urbano = _en_santiago(s["lat"], s["lon"])
        if urbano and ruta not in ("68", "78", "57"):
            nombre = _autopista_urbana(s["nombre"]) or "Otras autopistas urbanas"
            urbanas[nombre] = urbanas.get(nombre, 0) + s["km"]
        elif ruta:
            interurbanas[ruta] = interurbanas.get(ruta, 0) + s["km"]

    i = {"normal": 0, "punta": 1, "saturacion": 2}[banda]
    for nombre, km in urbanas.items():
        tarifa = AUTOPISTAS_URBANAS.get(nombre, URBANA_PROMEDIO)[i]
        monto = round(km * tarifa * factor)
        detalle.append({"nombre": nombre, "monto": monto,
                        "texto": f"{nombre}: {num(km, 1)} km × {pesos(tarifa)}/km ({BANDAS[banda]}) = {pesos(monto)}"})
    for ruta, km in interurbanas.items():
        if km < 3:
            continue  # tramos muy cortos suelen ser accesos laterales, no un cobro de la ruta
        tarifa = POR_KM_INTERURBANO.get(ruta, POR_KM_DEFECTO)
        por_km = round(km * tarifa * factor)
        cobrado = plazas_por_ruta.get(ruta, 0)
        nombre_ruta = {"5S": "Ruta 5 Sur", "5N": "Ruta 5 Norte"}.get(ruta, f"Ruta {ruta}")
        if cobrado and ruta not in RUTAS_PLAZAS_INCOMPLETAS:
            continue  # ya se cobraron sus plazas
        if por_km > cobrado:
            extra = por_km - cobrado
            motivo = "otras plazas y pórticos" if cobrado else "plazas y pórticos"
            detalle.append({"nombre": nombre_ruta, "monto": extra,
                            "texto": f"{nombre_ruta} ({motivo}): {num(km, 0)} km × {pesos(tarifa)}/km"
                                     + (f" − {pesos(cobrado)} ya contados" if cobrado else "")
                                     + f" ≈ {pesos(extra)}"})
    return {"total": sum(d["monto"] for d in detalle), "detalle": detalle, "banda": banda}
