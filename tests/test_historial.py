"""Pruebas del historial de viajes y de la trazabilidad (sin internet ni ventana)."""

import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import historial  # noqa: E402


def registro_ejemplo(id_viaje="abc123", costo=1214, personas=3, vuelta=False):
    return {
        "id": id_viaje, "fecha": "2026-11-27T09:41:00", "version": "2.0",
        "puntos": [{"nombre": "Plaza de Armas, Santiago", "lat": -33.4374, "lon": -70.6512, "fuente": "búsqueda"},
                   {"nombre": "Costanera Center, Providencia", "lat": -33.418, "lon": -70.6067, "fuente": "clic en el mapa"}],
        "vehiculo": {"clave": "3", "nombre": "Sedán", "consumo_base": 7.5},
        "combustible": {"clave": "1", "nombre": "Bencina 93", "unidad": "L"},
        "precio": {"valor": 1527, "fuente": "Bencina en Línea", "detalle": "promedio de 10 bencineras",
                   "consultado": "2026-11-27T08:53:49"},
        "condiciones": {"personas": personas, "carga_kg": 160, "aire": False, "tipo_ruta": "auto",
                        "consumo_real": None, "ida_y_vuelta": vuelta},
        "tramos": [{"desde": "Plaza de Armas", "hasta": "Costanera Center", "km": 8.1, "seg": 780, "peaje": True,
                    "peaje_clp": None, "via": "Autopista Costanera Norte", "fuente": "Valhalla (OpenStreetMap)",
                    "tipo": "ciudad", "consumo": 9.82, "litros": 0.795, "costo": costo, "opcion": 0, "opciones": 2}],
        "totales": {"km": 8.1, "litros": 0.795, "costo_combustible": costo, "peajes": None, "costo": costo,
                    "co2": 1.84, "segundos": 780, "personas": personas, "por_persona": costo / personas},
    }


class Guardado(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.parche = mock.patch.object(historial, "HISTORIAL", Path(self.carpeta.name) / "historial.json")
        self.parche.start()

    def tearDown(self):
        self.parche.stop()
        self.carpeta.cleanup()

    def test_vacio_al_comienzo(self):
        self.assertEqual(historial.leer_historial(), [])

    def test_guardar_actualiza_el_mismo_viaje_y_lo_sube(self):
        historial.guardar_viaje(registro_ejemplo("a", 100))
        historial.guardar_viaje(registro_ejemplo("b", 200))
        historial.guardar_viaje(registro_ejemplo("a", 150))   # se cambió la ruta del viaje "a"
        viajes = historial.leer_historial()
        self.assertEqual([v["id"] for v in viajes], ["a", "b"])
        self.assertEqual(viajes[0]["totales"]["costo"], 150)

    def test_maximo_de_viajes(self):
        with mock.patch.object(historial, "MAXIMO", 3):
            for i in range(5):
                historial.guardar_viaje(registro_ejemplo(str(i)))
        self.assertEqual([v["id"] for v in historial.leer_historial()], ["4", "3", "2"])

    def test_borrar(self):
        historial.guardar_viaje(registro_ejemplo("a"))
        historial.guardar_viaje(registro_ejemplo("b"))
        historial.borrar_viaje("a")
        self.assertEqual([v["id"] for v in historial.leer_historial()], ["b"])
        historial.borrar_todo()
        self.assertEqual(historial.leer_historial(), [])

    def test_archivo_danado_no_rompe_la_app(self):
        historial.HISTORIAL.write_text("{esto no es json", encoding="utf-8")
        self.assertEqual(historial.leer_historial(), [])


class Textos(unittest.TestCase):
    def test_titulo(self):
        self.assertEqual(historial.titulo_viaje(registro_ejemplo()), "Plaza de Armas → Costanera Center")
        reg = registro_ejemplo()
        reg["puntos"].insert(1, {"nombre": "Parada", "lat": 0, "lon": 0})
        self.assertEqual(historial.titulo_viaje(reg), "Plaza de Armas → Costanera Center (1 parada)")

    def test_trazabilidad_cuenta_de_donde_sale_cada_dato(self):
        texto = "\n".join(t for _, t in historial.texto_trazabilidad(registro_ejemplo()))
        for esperado in ("Calculado el 27-11-2026 a las 09:41", "Origen: Plaza de Armas", "búsqueda",
                         "Destino: Costanera Center", "clic en el mapa", "Valhalla (OpenStreetMap)",
                         "ruta 1 de 2 (la más rápida)", "con peaje/TAG", "Bencina en Línea",
                         "datos de las 08:53", "3 personas", "camino: ciudad", "8,1 km × 9,8 L/100 km",
                         "$1.214", "÷ 3 personas = $405"):
            self.assertIn(esperado, texto)

    def test_trazabilidad_ida_y_vuelta_y_consumo_propio(self):
        reg = registro_ejemplo(vuelta=True)
        reg["condiciones"]["consumo_real"] = 8.5
        texto = "\n".join(t for _, t in historial.texto_trazabilidad(reg))
        self.assertIn("ida y vuelta: × 2", texto)
        self.assertIn("8,5 L/100 km, escrito por ti", texto)


class Exportar(unittest.TestCase):
    def test_csv_para_excel_en_espanol(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "historial.csv"
            historial.exportar_csv([registro_ejemplo()], ruta)
            contenido = ruta.read_text(encoding="utf-8-sig")
            filas = list(csv.reader(contenido.splitlines(), delimiter=";"))
        self.assertEqual(filas[0], historial.COLUMNAS)
        fila = dict(zip(filas[0], filas[1]))
        self.assertEqual(fila["Origen"], "Plaza de Armas, Santiago")
        self.assertEqual(fila["Km"], "8,1")
        self.assertEqual(fila["Costo total"], "1214")
        self.assertEqual(fila["Costo por persona"], "405")
        self.assertEqual(fila["Servicio de rutas"], "Valhalla (OpenStreetMap)")
        self.assertEqual(fila["Tiene peajes"], "Sí")


if __name__ == "__main__":
    unittest.main()
