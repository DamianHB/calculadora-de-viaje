"""
Historial de viajes con trazabilidad.

Cada viaje calculado se guarda con todo lo necesario para saber de dónde salió el resultado:
lugares (y cómo se eligieron), rutas (servicio, opción elegida, peajes), precio del combustible
(fuente y hora), consumo (vehículo, carga, aire, tipo de camino) y la cuenta paso a paso.

Formato de un registro (dict):
    id, fecha (ISO local), version
    puntos:       [{nombre, lat, lon, fuente}]
    vehiculo:     {clave, nombre, consumo_base}
    combustible:  {clave, nombre, unidad}
    precio:       {valor, fuente, detalle, consultado (ISO o None)}
    condiciones:  {personas, carga_kg, aire, tipo_ruta, consumo_real, ida_y_vuelta}
    tramos:       [{desde, hasta, km, seg, peaje, via, fuente, tipo, consumo, litros, costo, opcion, opciones}]
    totales:      {km, litros, costo_combustible, peajes, costo, co2, segundos, personas, por_persona}

Se guarda en historial.json dentro de la carpeta de datos de la app (solo en este computador).
"""

import csv
import json
import uuid
from datetime import datetime

from calculadora_combustible import duracion, num, pesos
from servicios import CARPETA_DATOS

HISTORIAL = CARPETA_DATOS / "historial.json"
MAXIMO = 300          # viajes guardados como máximo (se borran los más antiguos)
VERSION_APP = "2.0"


def nuevo_id():
    return uuid.uuid4().hex[:12]


def ahora_iso():
    return datetime.now().replace(microsecond=0).isoformat()


# --------------------------------------------------------------- guardar y leer

def leer_historial():
    """Viajes guardados, del más reciente al más antiguo."""
    try:
        datos = json.loads(HISTORIAL.read_text(encoding="utf-8"))
        return [r for r in datos if isinstance(r, dict) and r.get("id")] if isinstance(datos, list) else []
    except (OSError, ValueError):
        return []


def _escribir(registros):
    try:
        HISTORIAL.parent.mkdir(parents=True, exist_ok=True)
        temporal = HISTORIAL.with_suffix(".tmp")
        temporal.write_text(json.dumps(registros[:MAXIMO], ensure_ascii=False, indent=1), encoding="utf-8")
        temporal.replace(HISTORIAL)  # escritura atómica
    except OSError:
        pass  # si no se puede guardar, la app sigue funcionando


def guardar_viaje(registro):
    """Agrega el viaje al inicio o, si ya existe (mismo id), lo actualiza y lo sube al inicio."""
    registros = [r for r in leer_historial() if r["id"] != registro["id"]]
    _escribir([registro] + registros)


def borrar_viaje(id_viaje):
    _escribir([r for r in leer_historial() if r["id"] != id_viaje])


def borrar_todo():
    _escribir([])


# ------------------------------------------------------------------ textos

def fecha_legible(iso):
    try:
        f = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return iso or "—"
    hoy = datetime.now().date()
    if f.date() == hoy:
        return f"Hoy, {f:%H:%M}"
    if (hoy - f.date()).days == 1:
        return f"Ayer, {f:%H:%M}"
    return f"{f:%d-%m-%Y %H:%M}"


def titulo_viaje(reg):
    puntos = reg.get("puntos") or []
    if len(puntos) < 2:
        return "Viaje"
    nombre = lambda p: p.get("nombre", "?").split(",")[0]  # noqa: E731 (solo el nombre corto)
    titulo = f"{nombre(puntos[0])} → {nombre(puntos[-1])}"
    if len(puntos) > 2:
        titulo += f" ({len(puntos) - 2} parada{'s' if len(puntos) > 3 else ''})"
    return titulo


def resumen_corto(reg):
    t = reg.get("totales", {})
    partes = [pesos(t.get("costo", 0)), f"{num(t.get('km', 0), 1)} km"]
    if t.get("segundos"):
        partes.append(duracion(t["segundos"]))
    partes.append(f"{reg.get('vehiculo', {}).get('nombre', '')}, {reg.get('combustible', {}).get('nombre', '')}")
    return " · ".join(partes)


def _unidad(reg):
    return reg.get("combustible", {}).get("unidad", "L")


def texto_trazabilidad(reg):
    """Explicación paso a paso de cómo se calculó el viaje: lista de (ícono, texto)."""
    u = _unidad(reg)
    lineas = []
    try:
        f = datetime.fromisoformat(reg["fecha"])
        lineas.append(("📅", f"Calculado el {f:%d-%m-%Y} a las {f:%H:%M}."))
    except (KeyError, TypeError, ValueError):
        pass

    # Lugares
    puntos = reg.get("puntos") or []
    for i, p in enumerate(puntos):
        rol = "Origen" if i == 0 else ("Destino" if i == len(puntos) - 1 else f"Parada {i}")
        fuente = f" — {p['fuente']}" if p.get("fuente") else ""
        lineas.append(("📍", f"{rol}: {p.get('nombre', '?')} ({p.get('lat', 0):.5f}, {p.get('lon', 0):.5f}){fuente}."))

    # Rutas
    for i, t in enumerate(reg.get("tramos") or []):
        partes = [f"{num(t.get('km', 0), 1)} km"]
        if t.get("seg"):
            partes.append(duracion(t["seg"]))
        if t.get("opciones", 1) > 1:
            cual = "la más rápida" if t.get("opcion", 0) == 0 else "elegida por ti"
            partes.append(f"ruta {t.get('opcion', 0) + 1} de {t['opciones']} ({cual})")
        if t.get("peaje") is True:
            partes.append("con peaje/TAG (no incluido)" if not t.get("peaje_clp") else
                          f"peaje estimado {pesos(t['peaje_clp'])}")
        elif t.get("peaje") is False:
            partes.append("sin peajes")
        if t.get("via"):
            partes.append(f"por {t['via']}")
        prefijo = f"Tramo {i + 1}: " if len(reg.get("tramos", [])) > 1 else "Ruta: "
        lineas.append(("🛣️", f"{prefijo}{' · '.join(partes)} — {t.get('fuente', '?')}."))

    # Peajes y TAG
    detalle_peajes = [d for t in reg.get("tramos") or [] for d in t.get("peajes_detalle") or []]
    if detalle_peajes:
        info = reg.get("peajes", {})
        horario = f" (horario {info['banda']})" if info.get("banda") and not info.get("manual") else ""
        texto = f"Peajes y TAG{horario}: " + "; ".join(detalle_peajes)
        if info.get("fuente"):
            texto += f" — {info['fuente']}"
        lineas.append(("💳", texto + "."))

    # Precio
    pr = reg.get("precio", {})
    texto = f"Precio: {pesos(pr.get('valor', 0))} por {u} de {reg.get('combustible', {}).get('nombre', '')}"
    if pr.get("detalle"):
        texto += f", {pr['detalle']}"
    texto += f" — {pr.get('fuente', '?')}"
    if pr.get("consultado"):
        try:
            texto += f", datos de las {datetime.fromisoformat(pr['consultado']):%H:%M del %d-%m-%Y}"
        except ValueError:
            pass
    lineas.append(("⛽", texto + "."))

    # Consumo
    c = reg.get("condiciones", {})
    v = reg.get("vehiculo", {})
    if c.get("consumo_real"):
        lineas.append(("🚘", f"Consumo: {num(c['consumo_real'], 1)} {u}/100 km, escrito por ti."))
    else:
        tipos = sorted({t.get("tipo") for t in reg.get("tramos", []) if t.get("tipo")})
        texto = (f"Consumo: {v.get('nombre', '?')} (base {num(v.get('consumo_base', 0), 1)} L/100 km en bencina) · "
                 f"{c.get('personas', 1)} persona{'s' if c.get('personas', 1) != 1 else ''} y equipaje "
                 f"(+{round(c.get('carga_kg', 0))} kg) · {'con' if c.get('aire') else 'sin'} aire acondicionado")
        if tipos:
            origen = " (detectado por la velocidad de la ruta)" if c.get("tipo_ruta") == "auto" else ""
            texto += f" · camino: {', '.join(tipos)}{origen}"
        lineas.append(("🚘", texto + "."))

    # Cuenta
    for i, t in enumerate(reg.get("tramos") or []):
        prefijo = f"Tramo {i + 1}: " if len(reg.get("tramos", [])) > 1 else ""
        lineas.append(("🧮", f"{prefijo}{num(t.get('km', 0), 1)} km × {num(t.get('consumo', 0), 1)} {u}/100 km = "
                             f"{num(t.get('litros', 0), 2)} {u} × {pesos(pr.get('valor', 0))} = {pesos(t.get('costo', 0))}."))
    tot = reg.get("totales", {})
    cuenta = f"Total: {pesos(tot.get('costo_combustible', 0))} en combustible"
    if c.get("ida_y_vuelta"):
        cuenta += " (ida y vuelta: × 2)"
    if tot.get("peajes"):
        cuenta += f" + {pesos(tot['peajes'])} de peajes"
    cuenta += f" = {pesos(tot.get('costo', 0))}"
    if tot.get("personas", 1) > 1:
        cuenta += f"; ÷ {tot['personas']} personas = {pesos(tot.get('por_persona', 0))} cada una"
    lineas.append(("💰", cuenta + "."))
    return lineas


# --------------------------------------------------------------- exportar

COLUMNAS = ["Fecha", "Origen", "Paradas", "Destino", "Km", "Minutos", "Ida y vuelta", "Vehículo", "Combustible",
            "Consumo promedio (por 100 km)", "Cantidad", "Unidad", "Precio por unidad", "Fuente del precio",
            "Costo combustible", "Peajes", "Costo total", "Personas", "Costo por persona", "Servicio de rutas",
            "Tiene peajes", "CO2 (kg)"]


def _decimal(valor, decimales=1):
    """Número con coma decimal, como lo espera Excel en español."""
    return f"{valor:.{decimales}f}".replace(".", ",") if valor is not None else ""


def exportar_csv(registros, ruta):
    """Guarda el historial en un CSV que Excel en español abre bien (separador ; y coma decimal)."""
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUMNAS)
        for r in registros:
            puntos = r.get("puntos") or [{}]
            t = r.get("totales", {})
            c = r.get("condiciones", {})
            tramos = r.get("tramos") or []
            km = t.get("km") or 0
            w.writerow([
                r.get("fecha", ""), puntos[0].get("nombre", ""),
                " | ".join(p.get("nombre", "") for p in puntos[1:-1]), puntos[-1].get("nombre", ""),
                _decimal(km), round((t.get("segundos") or 0) / 60) or "", "Sí" if c.get("ida_y_vuelta") else "No",
                r.get("vehiculo", {}).get("nombre", ""), r.get("combustible", {}).get("nombre", ""),
                _decimal(t.get("litros", 0) / km * 100 if km else None), _decimal(t.get("litros"), 2), _unidad(r),
                round(r.get("precio", {}).get("valor", 0)), r.get("precio", {}).get("fuente", ""),
                round(t.get("costo_combustible", 0)), round(t["peajes"]) if t.get("peajes") else "",
                round(t.get("costo", 0)), t.get("personas", 1), round(t.get("por_persona", 0)),
                ", ".join(sorted({x.get("fuente", "") for x in tramos})),
                "Sí" if any(x.get("peaje") for x in tramos) else "No", _decimal(t.get("co2"), 1),
            ])
