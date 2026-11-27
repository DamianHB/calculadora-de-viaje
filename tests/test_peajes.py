"""Pruebas de la estimación de peajes y TAG (sin internet)."""

import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import peajes  # noqa: E402


def recta(a, b, n=200):
    """Camino de prueba: n puntos en línea recta entre a y b."""
    return [[a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n] for i in range(n + 1)]


LO_PRADO = (-33.4569, -70.8985)


class Horario(unittest.TestCase):
    def test_punta_en_dias_habiles(self):
        self.assertEqual(peajes.banda_horaria(datetime(2026, 11, 27, 8, 30)), "punta")      # viernes 08:30
        self.assertEqual(peajes.banda_horaria(datetime(2026, 11, 27, 18, 0)), "punta")      # viernes 18:00
        self.assertEqual(peajes.banda_horaria(datetime(2026, 11, 27, 13, 0)), "normal")     # viernes 13:00
        self.assertEqual(peajes.banda_horaria(datetime(2026, 11, 28, 8, 30)), "normal")     # sábado

    def test_eleccion_de_la_persona(self):
        self.assertEqual(peajes.banda_horaria(datetime(2026, 11, 27, 13, 0), "saturacion"), "saturacion")


class Plazas(unittest.TestCase):
    def test_detecta_plaza_por_la_que_pasa_la_ruta(self):
        camino = recta((LO_PRADO[0], LO_PRADO[1] + 0.05), (LO_PRADO[0], LO_PRADO[1] - 0.05))
        self.assertEqual([p["nombre"] for p in peajes.plazas_en_ruta(camino)], ["Lo Prado"])

    def test_no_cuenta_plazas_lejanas(self):
        camino = recta((LO_PRADO[0] + 0.01, LO_PRADO[1] + 0.05), (LO_PRADO[0] + 0.01, LO_PRADO[1] - 0.05))
        self.assertEqual(peajes.plazas_en_ruta(camino), [])

    def test_tarifa_normal_punta_y_moto(self):
        camino = recta((LO_PRADO[0], LO_PRADO[1] + 0.05), (LO_PRADO[0], LO_PRADO[1] - 0.05))
        self.assertEqual(peajes.estimar_peajes(camino, None, "normal")["total"], 2700)
        self.assertEqual(peajes.estimar_peajes(camino, None, "punta")["total"], 4000)
        self.assertEqual(peajes.estimar_peajes(camino, None, "normal", clave_vehiculo="1")["total"], 810)
        self.assertEqual(peajes.estimar_peajes(camino, None, "normal", clave_vehiculo="7")["total"], 5400)


class Urbanas(unittest.TestCase):
    camino = recta((-33.43, -70.66), (-33.42, -70.60))

    def test_costanera_norte_por_km_segun_horario(self):
        tramo = [{"nombre": "Autopista Costanera Norte", "km": 10, "lat": -33.42, "lon": -70.63}]
        self.assertEqual(peajes.estimar_peajes(self.camino, tramo, "normal")["total"], 1070)
        self.assertEqual(peajes.estimar_peajes(self.camino, tramo, "punta")["total"], 2060)
        self.assertEqual(peajes.estimar_peajes(self.camino, tramo, "saturacion")["total"], 3120)

    def test_ruta_5_dentro_de_santiago_es_autopista_central(self):
        tramo = [{"nombre": "5", "km": 10, "lat": -33.50, "lon": -70.66}]
        detalle = peajes.estimar_peajes(self.camino, tramo, "normal")["detalle"]
        self.assertEqual(detalle[0]["nombre"], "Autopista Central")
        self.assertEqual(detalle[0]["monto"], 1040)

    def test_autopista_sin_tarifa_propia_usa_el_promedio(self):
        tramo = [{"nombre": "Autopista Vespucio Sur", "km": 10, "lat": -33.52, "lon": -70.60}]
        self.assertEqual(peajes.estimar_peajes(self.camino, tramo, "normal")["total"], 1050)


class Carreteras(unittest.TestCase):
    def test_ruta_68_no_se_cobra_como_autopista_urbana(self):
        camino = recta((LO_PRADO[0], LO_PRADO[1] + 0.05), (LO_PRADO[0], LO_PRADO[1] - 0.05))
        tramo = [{"nombre": "68, Ruta 68", "km": 40, "lat": -33.45, "lon": -70.85}]   # empieza dentro de Santiago
        e = peajes.estimar_peajes(camino, tramo, "normal")
        self.assertEqual(e["total"], 2700)   # solo la plaza Lo Prado
        self.assertEqual([d["nombre"] for d in e["detalle"]], ["Plaza Lo Prado"])

    def test_ruta_sin_plaza_identificada_usa_tarifa_por_km(self):
        tramo = [{"nombre": "78, Ruta 78", "km": 50, "lat": -33.6, "lon": -71.2}]
        self.assertEqual(peajes.estimar_peajes(recta((-33.6, -71.0), (-33.6, -71.4)), tramo, "normal")["total"], 1800)

    def test_ruta_5_sur_completa_lo_que_faltan_de_plazas(self):
        angostura = (-33.9076, -70.7312)
        camino = recta((angostura[0] + 0.05, angostura[1]), (angostura[0] - 0.05, angostura[1]))
        tramo = [{"nombre": "5, Ruta 5 Sur", "km": 200, "lat": -34.5, "lon": -70.9}]
        e = peajes.estimar_peajes(camino, tramo, "normal")
        self.assertEqual(e["total"], 200 * 55)   # 3.800 de Angostura + el resto por km
        self.assertEqual(e["detalle"][0]["monto"], 3800)

    def test_tramos_muy_cortos_no_cobran(self):
        tramo = [{"nombre": "78", "km": 1.5, "lat": -33.6, "lon": -71.2}]
        self.assertEqual(peajes.estimar_peajes(recta((-33.6, -71.0), (-33.6, -71.4)), tramo, "normal")["total"], 0)


if __name__ == "__main__":
    unittest.main()
