"""
Mapa interactivo dentro de la ventana: página web (OpenStreetMap/Leaflet o Google Maps)
y el puente que conecta sus clics con Python.
"""

import os
import sys
import urllib.parse

from PySide6.QtCore import QFile, QIODevice, QObject, Signal, Slot
from PySide6.QtWebEngineCore import QWebEnginePage

from servicios import CENTRO_INICIAL

DEBUG = bool(os.environ.get("CALC_DEBUG"))


def _qwebchannel_js():
    f = QFile(":/qtwebchannel/qwebchannel.js")
    if f.open(QIODevice.ReadOnly):
        return bytes(f.readAll()).decode("utf-8")
    return ""


MAPA_HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<style>
  html, body, #mapa { height: 100%; margin: 0; }
  .pin { width: 30px; height: 30px; border-radius: 50%; background: #2563eb; color: #fff;
         font: bold 14px -apple-system, Helvetica, sans-serif; display: flex; align-items: center;
         justify-content: center; border: 3px solid #fff; box-shadow: 0 2px 6px rgba(0,0,0,.45); }
  .pin.ini { background: #16a34a; }
  .pin.fin { background: #dc2626; }
</style>
__HEAD__
<script>__QWEBCHANNEL__</script>
</head><body><div id="mapa"></div>
<script>
let puente = null, mapa = null, listo = false, pendiente = null;
new QWebChannel(qt.webChannelTransport, (canal) => { puente = canal.objects.puente; });
function clic(lat, lng) { if (puente) puente.mapaClic(lat, lng); }
function elegir(t, o) { if (puente) puente.elegirRuta(t, o); }
function avisarError(msg) { if (puente) puente.errorMapa(msg); }
function pin(n, total) {
  const d = document.createElement("div");
  d.className = "pin" + (n === 1 ? " ini" : (n === total && total > 1 ? " fin" : ""));
  d.textContent = n;
  return d;
}
__JS__
</script></body></html>
"""

OSM_HEAD = """<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>"""

OSM_JS = """
let capa = null;
mapa = L.map("mapa").setView([__LAT__, __LON__], 11);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
  { maxZoom: 19, attribution: "&copy; OpenStreetMap" }).addTo(mapa);
mapa.on("click", (e) => clic(e.latlng.lat, e.latlng.lng));
listo = true;
function dibujar(puntos, rutas, encuadrar) {
  if (capa) capa.remove();
  capa = L.layerGroup().addTo(mapa);
  const todo = [];
  rutas.filter((r) => !r.a).forEach((r) => {
    const l = L.polyline(r.c, { color: "#64748b", weight: 7, opacity: 0.55, bubblingMouseEvents: false }).addTo(capa);
    l.bindTooltip("Ruta alternativa: haz clic para elegirla", { sticky: true });
    l.on("click", () => elegir(r.t, r.o));
    l.on("mouseover", () => l.setStyle({ opacity: 0.9 }));
    l.on("mouseout", () => l.setStyle({ opacity: 0.55 }));
    todo.push(...r.c);
  });
  rutas.filter((r) => r.a).forEach((r) => {
    L.polyline(r.c, { color: "#ffffff", weight: 11, opacity: 0.9, interactive: false }).addTo(capa);
    L.polyline(r.c, { color: r.recta ? "#64748b" : "#2563eb", weight: 6,
                      dashArray: r.recta ? "8 10" : null, interactive: false }).addTo(capa);
    todo.push(...r.c);
  });
  puntos.forEach((p, i) => L.marker([p.lat, p.lon], { title: p.nombre,
    icon: L.divIcon({ className: "", html: pin(i + 1, puntos.length).outerHTML,
                      iconSize: [30, 30], iconAnchor: [15, 15] }) }).addTo(capa));
  puntos.forEach((p) => todo.push([p.lat, p.lon]));
  if (encuadrar && todo.length > 1) mapa.fitBounds(todo, { padding: [50, 50], maxZoom: 15 });
  else if (encuadrar && todo.length === 1) mapa.setView(todo[0], Math.max(mapa.getZoom(), 14));
}
"""

GOOGLE_HEAD = """<script>
window.gm_authFailure = () => avisarError("Google rechazó la API key del mapa. Revisa que la "
  + "'Maps JavaScript API' esté habilitada y que la key no tenga restricción de sitios web.");
</script>
<script async src="https://maps.googleapis.com/maps/api/js?key=__KEY__&loading=async&callback=initMap&language=es&region=CL"></script>"""

GOOGLE_JS = """
let objetos = [], AME = null;
async function initMap() {
  const { Map } = await google.maps.importLibrary("maps");
  ({ AdvancedMarkerElement: AME } = await google.maps.importLibrary("marker"));
  mapa = new Map(document.getElementById("mapa"), {
    center: { lat: __LAT__, lng: __LON__ }, zoom: 11, mapId: "DEMO_MAP_ID",
    clickableIcons: false, streetViewControl: false });
  mapa.addListener("click", (e) => clic(e.latLng.lat(), e.latLng.lng()));
  listo = true;
  if (pendiente) dibujar(...pendiente);
}
function dibujar(puntos, rutas, encuadrar) {
  if (!listo) { pendiente = [puntos, rutas, encuadrar]; return; }
  objetos.forEach((o) => (o.setMap ? o.setMap(null) : (o.map = null))); objetos = [];
  const b = new google.maps.LatLngBounds(); let n = 0;
  const camino = (c) => c.map((x) => { b.extend({ lat: x[0], lng: x[1] }); n++; return { lat: x[0], lng: x[1] }; });
  rutas.filter((r) => !r.a).forEach((r) => {
    const l = new google.maps.Polyline({ map: mapa, path: camino(r.c), strokeColor: "#64748b",
      strokeOpacity: 0.55, strokeWeight: 7, clickable: true });
    l.addListener("click", () => elegir(r.t, r.o));
    objetos.push(l);
  });
  rutas.filter((r) => r.a).forEach((r) => objetos.push(new google.maps.Polyline({ map: mapa,
    path: camino(r.c), strokeColor: r.recta ? "#64748b" : "#2563eb", strokeOpacity: 0.95, strokeWeight: 6,
    clickable: false, zIndex: 10 })));
  puntos.forEach((p, i) => { b.extend({ lat: p.lat, lng: p.lon }); n++;
    objetos.push(new AME({ map: mapa, position: { lat: p.lat, lng: p.lon },
                           content: pin(i + 1, puntos.length), title: p.nombre })); });
  if (encuadrar && n > 1) mapa.fitBounds(b, 60);
  else if (encuadrar && n === 1) { mapa.panTo(b.getCenter()); mapa.setZoom(14); }
}
"""


def html_mapa(clave):
    if clave:
        head, js = GOOGLE_HEAD.replace("__KEY__", urllib.parse.quote(clave)), GOOGLE_JS
    else:
        head, js = OSM_HEAD, OSM_JS
    js = js.replace("__LAT__", str(CENTRO_INICIAL[0])).replace("__LON__", str(CENTRO_INICIAL[1]))
    return (MAPA_HTML.replace("__HEAD__", head)
            .replace("__QWEBCHANNEL__", _qwebchannel_js())
            .replace("__JS__", js))


class Puente(QObject):
    """Conecta el JavaScript del mapa con Python."""
    clic = Signal(float, float)
    ruta = Signal(int, int)
    error = Signal(str)

    @Slot(float, float)
    def mapaClic(self, lat, lng):
        self.clic.emit(lat, lng)

    @Slot(int, int)
    def elegirRuta(self, tramo, opcion):
        self.ruta.emit(tramo, opcion)

    @Slot(str)
    def errorMapa(self, msg):
        self.error.emit(msg)


class PaginaMapa(QWebEnginePage):
    def javaScriptConsoleMessage(self, nivel, mensaje, linea, origen):
        if DEBUG:
            print(f"[mapa] {mensaje} ({linea})", file=sys.stderr)
