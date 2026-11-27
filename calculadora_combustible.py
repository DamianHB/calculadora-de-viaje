#!/usr/bin/env python3
"""
Calculadora de consumo de combustible por tramos.

Calcula cuánto combustible (y cuánta plata) gasta un vehículo al recorrer
varios puntos, según:
  - Tipo de vehículo (moto, city car, sedán, SUV, camioneta, furgón, camión, bus)
  - Tipo de combustible (gasolina 93/95/97, diésel, GLP, GNC, híbrido, eléctrico)
  - Tipo de ruta (ciudad / mixta / carretera), carga extra y aire acondicionado

Los puntos se pueden ingresar como:
  1) Ciudades predefinidas de Chile (distancia por coordenadas + factor de camino)
  2) Coordenadas propias (latitud, longitud)
  3) Distancia manual en km para cada tramo

Uso:  python3 calculadora_combustible.py
Sin dependencias externas (solo Python 3.8+).

NOTA: los consumos y precios son valores de referencia aproximados.
Edita las tablas de abajo con los datos de tu vehículo o los precios del día.
"""

import math

# --------------------------------------------------------------------------
# Tablas de referencia (edítalas a gusto)
# --------------------------------------------------------------------------

# Consumo base en litros de gasolina cada 100 km (ruta mixta, sin carga extra)
VEHICULOS = {
    "1": ("Moto", 3.5),
    "2": ("City car / hatchback", 5.8),
    "3": ("Sedán", 7.5),
    "4": ("SUV", 9.5),
    "5": ("Camioneta (pickup)", 11.0),
    "6": ("Furgón / van", 12.0),
    "7": ("Camión", 30.0),
    "8": ("Bus", 35.0),
}

# factor: multiplica el consumo base equivalente en gasolina
# unidad: en qué se mide el combustible
# precio: precio de referencia por unidad (CLP)
# co2: kg de CO2 emitidos por unidad consumida
# Precios de referencia: mediana nacional de Bencina en Línea (CNE), noviembre 2026.
# La versión gráfica los reemplaza por el precio actual de las bencineras cercanas.
COMBUSTIBLES = {
    "1": {"nombre": "Gasolina 93", "factor": 1.00, "unidad": "L", "precio": 1620, "co2": 2.31},
    "2": {"nombre": "Gasolina 95", "factor": 0.99, "unidad": "L", "precio": 1660, "co2": 2.31},
    "3": {"nombre": "Gasolina 97", "factor": 0.98, "unidad": "L", "precio": 1700, "co2": 2.31},
    "4": {"nombre": "Diésel",      "factor": 0.80, "unidad": "L", "precio": 1630, "co2": 2.68},
    "5": {"nombre": "GLP (gas licuado)", "factor": 1.25, "unidad": "L", "precio": 720, "co2": 1.51},
    "6": {"nombre": "GNC (gas natural)", "factor": 0.75, "unidad": "m³", "precio": 710, "co2": 1.93},
    "7": {"nombre": "Híbrido (gasolina)", "factor": 0.65, "unidad": "L", "precio": 1620, "co2": 2.31},
    # Eléctrico: 1 L de gasolina ≈ 2.0 kWh de consumo eléctrico equivalente en la práctica
    "8": {"nombre": "Eléctrico",   "factor": 2.00, "unidad": "kWh", "precio": 200, "co2": 0.30},
}

RUTAS = {
    "1": ("Ciudad", 1.20),
    "2": ("Mixta", 1.00),
    "3": ("Carretera", 0.88),
}

# Las carreteras no son línea recta: distancia real ≈ distancia en línea recta × este factor
FACTOR_CAMINO = 1.25

# Algunas ciudades de Chile (lat, lon)
CIUDADES = {
    "arica": (-18.4783, -70.3126),
    "iquique": (-20.2307, -70.1357),
    "antofagasta": (-23.6509, -70.3975),
    "calama": (-22.4544, -68.9294),
    "copiapo": (-27.3668, -70.3314),
    "la serena": (-29.9027, -71.2519),
    "valparaiso": (-33.0472, -71.6127),
    "vina del mar": (-33.0245, -71.5518),
    "santiago": (-33.4489, -70.6693),
    "rancagua": (-34.1708, -70.7444),
    "talca": (-35.4264, -71.6554),
    "chillan": (-36.6066, -72.1034),
    "concepcion": (-36.8201, -73.0444),
    "los angeles": (-37.4697, -72.3537),
    "temuco": (-38.7359, -72.5904),
    "valdivia": (-39.8142, -73.2459),
    "osorno": (-40.5740, -73.1335),
    "puerto montt": (-41.4693, -72.9424),
    "coyhaique": (-45.5712, -72.0685),
    "punta arenas": (-53.1638, -70.9171),
}


# --------------------------------------------------------------------------
# Cálculos
# --------------------------------------------------------------------------

def haversine_km(p1, p2):
    """Distancia en línea recta (km) entre dos coordenadas (lat, lon)."""
    lat1, lon1 = map(math.radians, p1)
    lat2, lon2 = map(math.radians, p2)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def consumo_por_100km(base_gasolina, combustible, factor_ruta, carga_kg=0, aire=False):
    """Consumo en unidades del combustible (L, m³ o kWh) cada 100 km."""
    consumo = base_gasolina * combustible["factor"] * factor_ruta
    consumo *= 1 + 0.06 * (carga_kg / 100)  # ~6% más por cada 100 kg extra
    if aire:
        consumo *= 1.07                      # ~7% más con aire acondicionado
    return consumo


def calcular_viaje(tramos, consumo_100km, combustible):
    """tramos: lista de (origen, destino, km). Devuelve filas y totales."""
    filas = []
    for origen, destino, km in tramos:
        cantidad = km * consumo_100km / 100
        filas.append({
            "origen": origen,
            "destino": destino,
            "km": km,
            "cantidad": cantidad,
            "costo": cantidad * combustible["precio"],
            "co2": cantidad * combustible["co2"],
        })
    totales = {k: sum(f[k] for f in filas) for k in ("km", "cantidad", "costo", "co2")}
    return filas, totales



# --------------------------------------------------------------------------
# Tipo de camino y formato de números (usado por la versión gráfica)
# --------------------------------------------------------------------------

VELOCIDAD_CIUDAD = 40      # km/h promedio: por debajo es ciudad
VELOCIDAD_CARRETERA = 70   # km/h promedio: por encima es carretera


def tipo_por_velocidad(opcion):
    """Clave de RUTAS ("1" ciudad, "2" mixta, "3" carretera) según la velocidad promedio del tramo."""
    if not opcion or not opcion.get("seg") or not opcion.get("km"):
        return "2"
    velocidad = opcion["km"] / (opcion["seg"] / 3600)
    if velocidad < VELOCIDAD_CIUDAD:
        return "1"
    return "3" if velocidad > VELOCIDAD_CARRETERA else "2"


def pesos(v):
    return f"${v:,.0f}".replace(",", ".")


def num(v, dec):
    return f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def duracion(segundos):
    if segundos is None:
        return "—"
    h, m = divmod(round(segundos / 60), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def resumen_viaje(rutas, consumo_de, combustible, veces=1, personas=1):
    """Totales de un viaje.

    rutas:       ruta elegida de cada tramo: dicts con "km", "seg" (o None) y opcionalmente
                 "peaje" (True/False/None) y "peaje_clp" (monto, si se conoce).
    consumo_de:  función que recibe una ruta y devuelve el consumo (unidad/100 km) para ella.
    combustible: dict de COMBUSTIBLES con el "precio" a usar.
    veces:       1 = solo ida, 2 = ida y vuelta.
    personas:    entre cuántas personas se divide el costo.
    """
    km = sum(r["km"] for r in rutas) * veces
    cantidad = sum(r["km"] * consumo_de(r) / 100 for r in rutas) * veces
    costo_combustible = cantidad * combustible["precio"]
    segundos = [r.get("seg") for r in rutas]
    con_peaje = [r for r in rutas if r.get("peaje")]
    montos = [r.get("peaje_clp") for r in con_peaje]
    peajes = sum(montos) * veces if con_peaje and None not in montos else None
    costo = costo_combustible + (peajes or 0)
    return {
        "km": km,
        "cantidad": cantidad,
        "costo_combustible": costo_combustible,
        "peajes": peajes,                     # None si no hay peajes o no se conoce el monto
        "tiene_peajes": bool(con_peaje),
        "costo": costo,
        "por_persona": costo / max(personas, 1),
        "co2": cantidad * combustible["co2"],
        "segundos": sum(segundos) * veces if rutas and None not in segundos else None,
    }


# --------------------------------------------------------------------------
# Entrada de datos
# --------------------------------------------------------------------------

def elegir(titulo, opciones, mostrar):
    print(f"\n{titulo}")
    for clave, valor in opciones.items():
        print(f"  {clave}) {mostrar(valor)}")
    while True:
        op = input("Opción: ").strip()
        if op in opciones:
            return opciones[op]
        print("  Opción no válida, intenta de nuevo.")


def pedir_numero(msg, defecto=None, minimo=0.0):
    while True:
        txt = input(msg).strip().replace(",", ".")
        if not txt and defecto is not None:
            return defecto
        try:
            valor = float(txt)
            if valor >= minimo:
                return valor
        except ValueError:
            pass
        print("  Ingresa un número válido.")


def normalizar(texto):
    reemplazos = str.maketrans("áéíóúñ", "aeioun")
    return texto.lower().strip().translate(reemplazos)


def pedir_tramos():
    print("\n¿Cómo quieres ingresar los puntos?")
    print("  1) Ciudades de Chile")
    print("  2) Coordenadas (lat, lon)")
    print("  3) Distancia manual de cada tramo")
    modo = ""
    while modo not in ("1", "2", "3"):
        modo = input("Opción: ").strip()

    if modo == "3":
        tramos = []
        n = int(pedir_numero("¿Cuántos tramos? ", minimo=1))
        for i in range(1, n + 1):
            origen = input(f"  Tramo {i} - origen: ").strip() or f"P{i}"
            destino = input(f"  Tramo {i} - destino: ").strip() or f"P{i + 1}"
            km = pedir_numero(f"  Tramo {i} - km: ", minimo=0.1)
            tramos.append((origen, destino, km))
        return tramos

    puntos = []  # (nombre, (lat, lon))
    if modo == "1":
        print("\nCiudades disponibles:", ", ".join(c.title() for c in CIUDADES))
        print("Escribe las ciudades en orden. Deja vacío para terminar (mínimo 2).")
        while True:
            nombre = normalizar(input(f"  Punto {len(puntos) + 1}: "))
            if not nombre:
                if len(puntos) >= 2:
                    break
                print("  Necesitas al menos 2 puntos.")
                continue
            if nombre in CIUDADES:
                puntos.append((nombre.title(), CIUDADES[nombre]))
            else:
                print("  Ciudad no encontrada en la lista.")
    else:
        print("\nIngresa coordenadas como 'lat, lon' (ej: -33.45, -70.66).")
        print("Deja vacío para terminar (mínimo 2).")
        while True:
            txt = input(f"  Punto {len(puntos) + 1}: ").strip()
            if not txt:
                if len(puntos) >= 2:
                    break
                print("  Necesitas al menos 2 puntos.")
                continue
            try:
                lat, lon = (float(x) for x in txt.split(","))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError
                puntos.append((f"P{len(puntos) + 1}", (lat, lon)))
            except ValueError:
                print("  Formato no válido.")

    return [
        (a[0], b[0], round(haversine_km(a[1], b[1]) * FACTOR_CAMINO, 1))
        for a, b in zip(puntos, puntos[1:])
    ]


# --------------------------------------------------------------------------
# Programa principal
# --------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("   CALCULADORA DE CONSUMO DE COMBUSTIBLE POR TRAMOS")
    print("=" * 60)

    nombre_veh, base = elegir("Tipo de vehículo:", VEHICULOS,
                              lambda v: f"{v[0]} (~{v[1]} L/100 km ref.)")
    combustible = dict(elegir("Tipo de combustible:", COMBUSTIBLES,
                              lambda c: f"{c['nombre']} ({c['unidad']})"))
    nombre_ruta, factor_ruta = elegir("Tipo de ruta:", RUTAS, lambda r: r[0])

    carga = pedir_numero("\nCarga extra en kg (pasajeros + equipaje) [0]: ", defecto=0.0)
    aire = input("¿Usas aire acondicionado? (s/n) [n]: ").strip().lower().startswith("s")

    consumo = consumo_por_100km(base, combustible, factor_ruta, carga, aire)
    u = combustible["unidad"]
    print(f"\nConsumo estimado: {consumo:.2f} {u}/100 km")
    propio = pedir_numero(
        f"Si conoces el consumo real de tu vehículo en {u}/100 km, ingrésalo "
        f"(Enter para usar el estimado): ", defecto=0.0)
    if propio > 0:
        consumo = propio

    precio = pedir_numero(
        f"Precio por {u} en CLP [{combustible['precio']}]: ", defecto=combustible["precio"])
    combustible["precio"] = precio

    tramos = pedir_tramos()
    filas, tot = calcular_viaje(tramos, consumo, combustible)

    # ---------- Resultado ----------
    print("\n" + "=" * 78)
    print(f" {nombre_veh} | {combustible['nombre']} | Ruta {nombre_ruta.lower()} | "
          f"{consumo:.2f} {u}/100 km")
    print("=" * 78)
    print(f"{'Tramo':<34}{'km':>9}{u:>10}{'Costo $':>13}{'CO2 kg':>10}")
    print("-" * 78)
    for f in filas:
        tramo = f"{f['origen']} → {f['destino']}"[:33]
        print(f"{tramo:<34}{f['km']:>9.1f}{f['cantidad']:>10.2f}"
              f"{f['costo']:>13,.0f}{f['co2']:>10.1f}".replace(",", "."))
    print("-" * 78)
    print(f"{'TOTAL':<34}{tot['km']:>9.1f}{tot['cantidad']:>10.2f}"
          f"{tot['costo']:>13,.0f}{tot['co2']:>10.1f}".replace(",", "."))
    print("=" * 78)
    if tot["km"]:
        print(f"Costo por km: ${tot['costo'] / tot['km']:,.0f}".replace(",", "."))
    print("* Distancias por coordenadas son aproximadas "
          f"(línea recta × {FACTOR_CAMINO}).")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\n¡Chao!")
