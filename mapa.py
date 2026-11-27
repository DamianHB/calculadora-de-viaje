"""
Mapa interactivo dentro de la ventana (estilo Google Maps / Waze) y el puente que conecta sus
clics con Python.

Tres versiones del mapa (misma interfaz para Python):
  * Moderno (por defecto): mapa vectorial MapLibre GL con el estilo gratuito de OpenFreeMap,
    pintado con la paleta de la app: zoom suave, edificios 3D, ruta animada.
  * Clásico: Leaflet con OpenStreetMap suavizado (se usa solo si el moderno no puede cargar).
  * Google Maps: si hay API key.

Lo que dibuja: origen (punto cian que late), paradas y destino (pin rojo) que se pueden
arrastrar para ajustar el lugar exacto; la ruta elegida en cian y las alternativas en gris, con
burbujas de tiempo y costo (tocarlas elige la ruta); y las bencineras cercanas con su precio.
"""

import os
import sys
import urllib.parse

from PySide6.QtCore import QFile, QIODevice, QObject, Signal, Slot
from PySide6.QtWebEngineCore import QWebEnginePage

from servicios import CENTRO_INICIAL

DEBUG = bool(os.environ.get("CALC_DEBUG"))

ESTILO_VECTORIAL = "https://tiles.openfreemap.org/styles/positron"
MAPLIBRE = "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl"
LEAFLET = "https://unpkg.com/leaflet@1.9.4/dist/leaflet"


def _qwebchannel_js():
    f = QFile(":/qtwebchannel/qwebchannel.js")
    if f.open(QIODevice.ReadOnly):
        return bytes(f.readAll()).decode("utf-8")
    return ""


MAPA_HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<style>
  html, body, #mapa { height: 100%; margin: 0; background: #F3F5F8;
                      font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  .origen { position: relative; width: 14px; height: 14px; border-radius: 50%; background: #00A6D6;
            border: 3px solid #fff; box-shadow: 0 1px 6px rgba(16,24,40,.4); cursor: grab; }
  .origen::after { content: ""; position: absolute; inset: -3px; border-radius: 50%;
                   border: 2px solid #00A6D6; animation: latido 2s ease-out infinite; }
  @keyframes latido { 0% { transform: scale(1); opacity: .8; } 100% { transform: scale(3.2); opacity: 0; } }
  .parada { width: 22px; height: 22px; border-radius: 50%; background: #fff; border: 2px solid #16202B;
            color: #16202B; font-size: 12px; font-weight: 700; display: flex; align-items: center;
            justify-content: center; box-shadow: 0 1px 5px rgba(16,24,40,.3); cursor: grab; }
  .destino { width: 30px; height: 40px; cursor: grab; filter: drop-shadow(0 2px 3px rgba(16,24,40,.35)); }
  .burbuja { white-space: nowrap; background: #fff; color: #16202B; border-radius: 10px; padding: 5px 9px;
             font-size: 13px; font-weight: 700; box-shadow: 0 2px 8px rgba(16,24,40,.25); cursor: pointer;
             animation: aparecer .25s ease-out; }
  .burbuja small { display: block; font-size: 11px; font-weight: 600; color: #5F6B7A; }
  .burbuja.activa { background: #00A6D6; color: #fff; }
  .burbuja.activa small { color: #E2F5FB; }
  .burbuja:hover { filter: brightness(.97); }
  .bencina { white-space: nowrap; background: #fff; color: #16202B; border-radius: 9px; padding: 3px 7px;
             font-size: 11px; font-weight: 700; box-shadow: 0 1px 5px rgba(16,24,40,.25); animation: aparecer .3s ease-out; }
  .bencina.barata { background: #12A150; color: #fff; }
  @keyframes aparecer { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }
  .leaflet-tile-pane { filter: saturate(0.45) brightness(1.04) contrast(0.92); }
  .leaflet-control-attribution { font-size: 10px; background: rgba(255,255,255,.7) !important; }
  .leaflet-bar a { width: 34px !important; height: 34px !important; line-height: 34px !important; }
  .leaflet-bar, .maplibregl-ctrl-group { border: none !important; box-shadow: 0 2px 8px rgba(16,24,40,.2) !important;
                                         border-radius: 10px !important; overflow: hidden; }
  .maplibregl-ctrl-group button { width: 34px; height: 34px; }
  .boton-mapa { font: 700 13px -apple-system, Helvetica, sans-serif; color: #16202B; }
  .boton-mapa.activo { color: #00A6D6; }
</style>
__HEAD__
<script>__QWEBCHANNEL__</script>
</head><body><div id="mapa"></div>
<script>
let puente = null, mapa = null, listo = false, pendiente = null;
let margen = { izq: 0, abajo: 0 };
new QWebChannel(qt.webChannelTransport, (canal) => { puente = canal.objects.puente; });
function clic(lat, lng) { if (puente) puente.mapaClic(lat, lng); }
function elegir(t, o) { if (puente) puente.elegirRuta(t, o); }
function mover(rol, n, lat, lng) { if (puente) puente.moverPunto(rol, n, lat, lng); }
function avisarError(msg) { if (puente) puente.errorMapa(msg); }
function avisarFallo(msg) { if (puente) puente.mapaFallo(String(msg)); }
function margenes(izq, abajo) { margen = { izq: izq, abajo: abajo }; }
const PIN = '<svg class="destino" viewBox="0 0 30 40"><path d="M15 38.5C15 38.5 2.5 24 2.5 15a12.5 12.5 0 1 1 25 0C27.5 24 15 38.5 15 38.5Z" fill="#E5484D" stroke="#fff" stroke-width="3"/><circle cx="15" cy="15" r="4.8" fill="#fff"/></svg>';
function marcador(p) {
  const d = document.createElement("div");
  d.title = p.nombre + " (puedes arrastrarlo para ajustar el lugar exacto)";
  if (p.rol === "origen") d.className = "origen";
  else if (p.rol === "destino") d.innerHTML = PIN;
  else { d.className = "parada"; d.textContent = p.n; }
  return d;
}
function elementoBurbuja(r) {
  const d = document.createElement("div");
  d.className = "burbuja" + (r.a ? " activa" : "");
  d.innerHTML = r.e + (r.s ? "<small>" + r.s + "</small>" : "");
  d.title = r.a ? "Ruta elegida" : "Toca para elegir esta ruta";
  return d;
}
function elementoBencina(b) {
  const d = document.createElement("div");
  d.className = "bencina" + (b.barata ? " barata" : "");
  d.textContent = "⛽ " + b.texto;
  d.title = (b.direccion || "Bencinera") + (b.comuna ? ", " + b.comuna : "") + " · " + b.texto;
  return d;
}
/* Dónde poner la burbuja: la ruta elegida en su mitad; cada alternativa donde más se aleja de la elegida. */
function puntoBurbuja(r, activas) {
  const c = r.c;
  if (r.a || !activas.length) return c[Math.floor(c.length / 2)];
  const ref = [];
  activas.forEach((x) => { const paso = Math.max(1, Math.floor(x.c.length / 80)); for (let i = 0; i < x.c.length; i += paso) ref.push(x.c[i]); });
  let mejor = c[Math.floor(c.length / 2)], max = -1;
  const paso = Math.max(1, Math.floor(c.length / 80));
  for (let i = paso; i < c.length - paso; i += paso) {
    let min = Infinity;
    for (const q of ref) { const d = (c[i][0] - q[0]) ** 2 + (c[i][1] - q[1]) ** 2; if (d < min) min = d; }
    if (min > max) { max = min; mejor = c[i]; }
  }
  return mejor;
}
__JS__
</script></body></html>
"""

# ------------------------------------------------------------------ mapa moderno (vectorial)

VECTOR_HEAD = f"""<link rel="stylesheet" href="{MAPLIBRE}.css">
<script src="{MAPLIBRE}.js"></script>"""

VECTOR_JS = """
let marcas = [], burbujas = [], bencinas = [], todo = [], firmaRutas = "", animacion = null, primerSimbolo;
const vacio = { type: "FeatureCollection", features: [] };
function webgl() { try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (e) { return false; } }
if (typeof maplibregl === "undefined" || !webgl()) {
  avisarFallo("Este computador no puede dibujar el mapa moderno (WebGL).");
} else {
  mapa = new maplibregl.Map({ container: "mapa", style: "__ESTILO__", center: [__LON__, __LAT__], zoom: 12,
                              attributionControl: false, maxPitch: 60, fadeDuration: 150 });
  mapa.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
  mapa.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
  class Botones {
    onAdd() {
      const div = document.createElement("div");
      div.className = "maplibregl-ctrl maplibregl-ctrl-group";
      const ver = document.createElement("button"), d3 = document.createElement("button");
      ver.className = d3.className = "boton-mapa"; ver.textContent = "⤢"; ver.title = "Ver todo el viaje";
      d3.textContent = "3D"; d3.title = "Inclinar el mapa y ver los edificios en 3D";
      ver.onclick = () => ajustar();
      d3.onclick = () => { const inclinado = mapa.getPitch() > 5;
        mapa.easeTo({ pitch: inclinado ? 0 : 55, bearing: inclinado ? 0 : -20, duration: 900 });
        d3.classList.toggle("activo", !inclinado); };
      div.append(ver, d3);
      return div;
    }
    onRemove() {}
  }
  mapa.addControl(new Botones(), "bottom-right");
  const espera = setTimeout(() => { if (!listo) avisarFallo("El mapa moderno tardó demasiado en cargar."); }, 15000);
  mapa.on("error", (e) => { if (!listo) { clearTimeout(espera); avisarFallo((e.error && e.error.message) || "error"); } });
  mapa.on("load", () => {
    clearTimeout(espera);
    personalizar();
    mapa.addSource("rutas", { type: "geojson", data: vacio });
    const ancho = (n) => ["interpolate", ["linear"], ["zoom"], 8, n * 0.6, 14, n, 18, n * 1.8];
    mapa.addLayer({ id: "rutas-alt", type: "line", source: "rutas", filter: ["==", ["get", "a"], false],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#A3AEBB", "line-width": ancho(6), "line-opacity": 0.9 } }, primerSimbolo);
    mapa.addLayer({ id: "rutas-borde", type: "line", source: "rutas", filter: ["==", ["get", "a"], true],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#ffffff", "line-width": ancho(10) } }, primerSimbolo);
    mapa.addLayer({ id: "rutas-act", type: "line", source: "rutas",
      filter: ["all", ["==", ["get", "a"], true], ["==", ["get", "recta"], false]],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#00A6D6", "line-width": ancho(6) } }, primerSimbolo);
    mapa.addLayer({ id: "rutas-recta", type: "line", source: "rutas",
      filter: ["all", ["==", ["get", "a"], true], ["==", ["get", "recta"], true]],
      layout: { "line-cap": "round" },
      paint: { "line-color": "#98A3B0", "line-width": 4, "line-dasharray": [0.5, 2] } }, primerSimbolo);
    let tocoRuta = false;
    mapa.on("click", "rutas-alt", (e) => { tocoRuta = true; const p = e.features[0].properties; elegir(p.t, p.o); });
    mapa.on("mouseenter", "rutas-alt", () => { mapa.getCanvas().style.cursor = "pointer";
                                              mapa.setPaintProperty("rutas-alt", "line-color", "#6B7785"); });
    mapa.on("mouseleave", "rutas-alt", () => { mapa.getCanvas().style.cursor = "";
                                              mapa.setPaintProperty("rutas-alt", "line-color", "#A3AEBB"); });
    mapa.on("click", (e) => {
      if (tocoRuta) { tocoRuta = false; return; }
      if (e.originalEvent.target.closest && e.originalEvent.target.closest(".maplibregl-marker")) return;
      clic(e.lngLat.lat, e.lngLat.lng);
    });
    listo = true;
    if (pendiente) dibujar(...pendiente);
  });
}
/* Colores del mapa a la medida de la app: fondo perla, calles blancas, agua cian claro. */
function personalizar() {
  const capas = mapa.getStyle().layers;
  primerSimbolo = (capas.find((c) => c.type === "symbol") || {}).id;
  const pintar = (id, prop, valor) => { if (mapa.getLayer(id)) mapa.setPaintProperty(id, prop, valor); };
  pintar("background", "background-color", "#F3F5F8");
  pintar("water", "fill-color", "#BFE4F1");
  pintar("waterway", "line-color", "#BFE4F1");
  pintar("park", "fill-color", "#DDF0E2");
  pintar("landcover_wood", "fill-color", "#DDF0E2");
  pintar("landuse_residential", "fill-color", "#EDF0F4");
  pintar("building", "fill-color", "#E3E7EC");
  ["highway_minor", "highway_major_inner", "highway_major_subtle", "highway_path"].forEach((id) => pintar(id, "line-color", "#FFFFFF"));
  ["highway_major_casing"].forEach((id) => pintar(id, "line-color", "#E1E6EC"));
  ["highway_motorway_inner", "highway_motorway_subtle", "highway_motorway_bridge_inner"].forEach((id) => pintar(id, "line-color", "#FBE5BC"));
  ["highway_motorway_casing", "highway_motorway_bridge_casing"].forEach((id) => pintar(id, "line-color", "#F0D29C"));
  capas.filter((c) => c.type === "symbol" && c.id.startsWith("label")).forEach((c) => pintar(c.id, "text-color", "#4A5563"));
  mapa.addLayer({ id: "edificios-3d", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 14.5,
    paint: { "fill-extrusion-color": "#DCE1E7", "fill-extrusion-opacity": 0.8,
             "fill-extrusion-height": ["coalesce", ["get", "render_height"], 8],
             "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0] } }, primerSimbolo);
}
function ajustar() {
  if (!todo.length) return;
  mapa.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });  // MapLibre guarda el margen: se limpia para no sumarlo dos veces
  const relleno = { left: margen.izq + 40, top: 50, right: 70, bottom: margen.abajo + 40 };
  if (todo.length === 1) { mapa.easeTo({ center: todo[0], zoom: Math.max(mapa.getZoom(), 15),
                                         offset: [margen.izq / 2, -margen.abajo / 2], duration: 800 }); return; }
  const b = todo.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds(todo[0], todo[0]));
  mapa.fitBounds(b, { padding: relleno, maxZoom: 16, duration: 900 });
}
function geo(rutas, fraccion) {
  return { type: "FeatureCollection", features: rutas.map((r) => {
    let c = r.c.map((p) => [p[1], p[0]]);
    if (r.a && fraccion < 1) c = c.slice(0, Math.max(2, Math.ceil(c.length * fraccion)));
    return { type: "Feature", properties: { t: r.t, o: r.o, a: r.a, recta: !!r.recta },
             geometry: { type: "LineString", coordinates: c } }; }) };
}
/* La ruta nueva se dibuja de origen a destino (como en Google Maps). */
function animarRutas(rutas) {
  if (animacion) cancelAnimationFrame(animacion);
  const inicio = performance.now(), dura = 750;
  const paso = (ahora) => {
    const f = Math.min(1, (ahora - inicio) / dura), suave = 1 - Math.pow(1 - f, 3);
    mapa.getSource("rutas").setData(geo(rutas, suave));
    if (f < 1) animacion = requestAnimationFrame(paso);
  };
  animacion = requestAnimationFrame(paso);
}
function dibujar(puntos, rutas, encuadrar, gasolineras) {
  if (!listo) { pendiente = [puntos, rutas, encuadrar, gasolineras]; return; }
  const firma = rutas.map((r) => r.t + ":" + r.o + ":" + r.c.length).join("|");
  if (firma !== firmaRutas && rutas.some((r) => r.a && !r.recta)) animarRutas(rutas);
  else { if (animacion) cancelAnimationFrame(animacion); mapa.getSource("rutas").setData(geo(rutas, 1)); }
  firmaRutas = firma;
  todo = [];
  rutas.forEach((r) => r.c.forEach((p) => todo.push([p[1], p[0]])));

  burbujas.forEach((m) => m.remove()); burbujas = [];
  const activas = rutas.filter((r) => r.a && !r.recta);
  rutas.filter((r) => r.e).forEach((r) => {
    const p = puntoBurbuja(r, activas), el = elementoBurbuja(r);
    el.addEventListener("click", (ev) => { ev.stopPropagation(); elegir(r.t, r.o); });
    burbujas.push(new maplibregl.Marker({ element: el, anchor: "bottom", offset: [0, -6] }).setLngLat([p[1], p[0]]).addTo(mapa));
  });

  bencinas.forEach((m) => m.remove()); bencinas = [];
  (gasolineras || []).forEach((b) => bencinas.push(
    new maplibregl.Marker({ element: elementoBencina(b), anchor: "bottom" }).setLngLat([b.lon, b.lat]).addTo(mapa)));

  marcas.forEach((m) => m.remove()); marcas = [];
  puntos.forEach((p) => {
    const m = new maplibregl.Marker({ element: marcador(p), anchor: p.rol === "destino" ? "bottom" : "center", draggable: true })
      .setLngLat([p.lon, p.lat]).addTo(mapa);
    m.on("dragend", () => { const ll = m.getLngLat(); mover(p.rol, p.n || 0, ll.lat, ll.lng); });
    marcas.push(m);
    todo.push([p.lon, p.lat]);
  });
  if (encuadrar) ajustar();
}
"""

# ------------------------------------------------------------------ mapa clásico (Leaflet)

LEAFLET_HEAD = f"""<link rel="stylesheet" href="{LEAFLET}.css">
<script src="{LEAFLET}.js"></script>"""

LEAFLET_JS = """
let capa = null, todo = [];
mapa = L.map("mapa", { zoomControl: false }).setView([__LAT__, __LON__], 12);
L.control.zoom({ position: "bottomright" }).addTo(mapa);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(mapa);
const Ver = L.Control.extend({ options: { position: "bottomright" }, onAdd: () => {
  const div = L.DomUtil.create("div", "leaflet-bar");
  div.innerHTML = '<a href="#" title="Ver todo el viaje">⤢</a>';
  L.DomEvent.on(div, "click", (e) => { L.DomEvent.stop(e); ajustar(); });
  return div; } });
new Ver().addTo(mapa);
mapa.on("click", (e) => clic(e.latlng.lat, e.latlng.lng));
listo = true;
function ajustar() {
  if (todo.length > 1) mapa.fitBounds(todo, { paddingTopLeft: [margen.izq + 40, 50],
                                             paddingBottomRight: [70, margen.abajo + 40], maxZoom: 16 });
  else if (todo.length === 1) mapa.setView(todo[0], Math.max(mapa.getZoom(), 15));
}
function icono(el, ancla) { return L.divIcon({ className: "", html: el.outerHTML, iconSize: null, iconAnchor: ancla }); }
function dibujar(puntos, rutas, encuadrar, gasolineras) {
  if (capa) capa.remove();
  capa = L.layerGroup().addTo(mapa);
  todo = [];
  const activas = rutas.filter((r) => r.a && !r.recta);
  rutas.filter((r) => !r.a).forEach((r) => {
    const l = L.polyline(r.c, { color: "#A3AEBB", weight: 6, opacity: 0.9, bubblingMouseEvents: false }).addTo(capa);
    l.on("click", () => elegir(r.t, r.o));
    todo.push(...r.c);
  });
  rutas.filter((r) => r.a).forEach((r) => {
    L.polyline(r.c, { color: "#ffffff", weight: 10, opacity: 0.95, interactive: false }).addTo(capa);
    L.polyline(r.c, { color: r.recta ? "#98A3B0" : "#00A6D6", weight: 6,
                      dashArray: r.recta ? "2 10" : null, lineCap: "round", interactive: false }).addTo(capa);
    todo.push(...r.c);
  });
  rutas.filter((r) => r.e).forEach((r) => {
    const m = L.marker(puntoBurbuja(r, activas), { bubblingMouseEvents: false, zIndexOffset: r.a ? 900 : 800,
      icon: L.divIcon({ className: "", html: '<div style="transform:translate(-50%,-100%)">' + elementoBurbuja(r).outerHTML + "</div>",
                        iconSize: [0, 0], iconAnchor: [0, 6] }) }).addTo(capa);
    m.on("click", () => elegir(r.t, r.o));
  });
  (gasolineras || []).forEach((b) => L.marker([b.lat, b.lon], { interactive: false,
    icon: L.divIcon({ className: "", html: '<div style="transform:translate(-50%,-100%)">' + elementoBencina(b).outerHTML + "</div>",
                      iconSize: [0, 0], iconAnchor: [0, 0] }) }).addTo(capa));
  puntos.forEach((p) => {
    const destino = p.rol === "destino";
    const m = L.marker([p.lat, p.lon], { draggable: true, zIndexOffset: 1000, autoPan: true,
      icon: icono(marcador(p), destino ? [15, 39] : [10, 10]) }).addTo(capa);
    m.on("dragend", () => { const ll = m.getLatLng(); mover(p.rol, p.n || 0, ll.lat, ll.lng); });
    todo.push([p.lat, p.lon]);
  });
  if (encuadrar) ajustar();
}
"""

# ------------------------------------------------------------------ Google Maps (con API key)

GOOGLE_HEAD = """<script>
window.gm_authFailure = () => avisarError("Google rechazó la API key del mapa. Revisa que la "
  + "'Maps JavaScript API' esté habilitada y que la key no tenga restricción de sitios web.");
</script>
<script async src="https://maps.googleapis.com/maps/api/js?key=__KEY__&loading=async&callback=initMap&language=es&region=CL"></script>"""

GOOGLE_JS = """
let objetos = [], AME = null, limites = null;
async function initMap() {
  const { Map } = await google.maps.importLibrary("maps");
  ({ AdvancedMarkerElement: AME } = await google.maps.importLibrary("marker"));
  mapa = new Map(document.getElementById("mapa"), {
    center: { lat: __LAT__, lng: __LON__ }, zoom: 12, mapId: "DEMO_MAP_ID", clickableIcons: false,
    streetViewControl: false, mapTypeControl: false, fullscreenControl: false,
    zoomControlOptions: { position: google.maps.ControlPosition.RIGHT_BOTTOM } });
  mapa.addListener("click", (e) => clic(e.latLng.lat(), e.latLng.lng()));
  listo = true;
  if (pendiente) dibujar(...pendiente);
}
function ajustar() {
  if (limites) mapa.fitBounds(limites, { left: margen.izq + 40, top: 50, right: 70, bottom: margen.abajo + 40 });
}
function dibujar(puntos, rutas, encuadrar, gasolineras) {
  if (!listo) { pendiente = [puntos, rutas, encuadrar, gasolineras]; return; }
  objetos.forEach((o) => (o.setMap ? o.setMap(null) : (o.map = null))); objetos = [];
  limites = new google.maps.LatLngBounds();
  const camino = (c) => c.map((x) => { limites.extend({ lat: x[0], lng: x[1] }); return { lat: x[0], lng: x[1] }; });
  const activas = rutas.filter((r) => r.a && !r.recta);
  rutas.filter((r) => !r.a).forEach((r) => {
    const l = new google.maps.Polyline({ map: mapa, path: camino(r.c), strokeColor: "#A3AEBB",
      strokeOpacity: 0.9, strokeWeight: 6, clickable: true });
    l.addListener("click", () => elegir(r.t, r.o));
    objetos.push(l);
  });
  rutas.filter((r) => r.a).forEach((r) => {
    objetos.push(new google.maps.Polyline({ map: mapa, path: camino(r.c), strokeColor: "#ffffff",
      strokeOpacity: 1, strokeWeight: 10, clickable: false, zIndex: 9 }));
    objetos.push(new google.maps.Polyline({ map: mapa, path: camino(r.c), strokeColor: r.recta ? "#98A3B0" : "#00A6D6",
      strokeOpacity: 1, strokeWeight: 6, clickable: false, zIndex: 10 }));
  });
  rutas.filter((r) => r.e).forEach((r) => {
    const p = puntoBurbuja(r, activas), el = elementoBurbuja(r);
    const m = new AME({ map: mapa, position: { lat: p[0], lng: p[1] }, content: el, zIndex: r.a ? 20 : 15 });
    m.addListener("click", () => elegir(r.t, r.o));
    objetos.push(m);
  });
  (gasolineras || []).forEach((b) => objetos.push(new AME({ map: mapa, position: { lat: b.lat, lng: b.lon },
                                                            content: elementoBencina(b), zIndex: 12 })));
  puntos.forEach((p) => { limites.extend({ lat: p.lat, lng: p.lon });
    const m = new AME({ map: mapa, position: { lat: p.lat, lng: p.lon }, content: marcador(p), title: p.nombre,
                        zIndex: 30, gmpDraggable: true });
    m.addListener("dragend", () => { const ll = m.position; mover(p.rol, p.n || 0, ll.lat, ll.lng); });
    objetos.push(m); });
  if (encuadrar && puntos.length > 1) ajustar();
  else if (encuadrar && puntos.length === 1) { mapa.panTo({ lat: puntos[0].lat, lng: puntos[0].lon }); mapa.setZoom(15); }
}
"""


def html_mapa(clave, vectorial=True):
    """Página del mapa: Google si hay API key; si no, el moderno (vectorial) o el clásico."""
    if clave:
        head, js = GOOGLE_HEAD.replace("__KEY__", urllib.parse.quote(clave)), GOOGLE_JS
    elif vectorial:
        head, js = VECTOR_HEAD, VECTOR_JS.replace("__ESTILO__", ESTILO_VECTORIAL)
    else:
        head, js = LEAFLET_HEAD, LEAFLET_JS
    js = js.replace("__LAT__", str(CENTRO_INICIAL[0])).replace("__LON__", str(CENTRO_INICIAL[1]))
    return (MAPA_HTML.replace("__HEAD__", head)
            .replace("__QWEBCHANNEL__", _qwebchannel_js())
            .replace("__JS__", js))


class Puente(QObject):
    """Conecta el JavaScript del mapa con Python."""
    clic = Signal(float, float)
    ruta = Signal(int, int)
    movido = Signal(str, int, float, float)
    error = Signal(str)
    fallo = Signal(str)

    @Slot(float, float)
    def mapaClic(self, lat, lng):
        self.clic.emit(lat, lng)

    @Slot(int, int)
    def elegirRuta(self, tramo, opcion):
        self.ruta.emit(tramo, opcion)

    @Slot(str, int, float, float)
    def moverPunto(self, rol, n, lat, lng):
        self.movido.emit(rol, n, lat, lng)

    @Slot(str)
    def errorMapa(self, msg):
        self.error.emit(msg)

    @Slot(str)
    def mapaFallo(self, msg):
        self.fallo.emit(msg)


class PaginaMapa(QWebEnginePage):
    def javaScriptConsoleMessage(self, nivel, mensaje, linea, origen):
        if DEBUG:
            print(f"[mapa] {mensaje} ({linea})", file=sys.stderr)
