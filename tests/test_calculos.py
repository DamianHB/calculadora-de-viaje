"""
Pruebas automáticas de la calculadora (no necesitan internet ni abrir la ventana).

Ejecutar desde la carpeta del proyecto:
    python3 -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import servicios  # noqa: E402
from calculadora_combustible import (  # noqa: E402
    COMBUSTIBLES, RUTAS, calcular_viaje, consumo_por_100km, duracion, haversine_km, num, pesos,
    resumen_viaje, tipo_por_velocidad,
)

BENCINA = dict(COMBUSTIBLES["1"], precio=1600)


class Consumo(unittest.TestCase):
    def test_consumo_base_en_ruta_mixta(self):
        self.assertAlmostEqual(consumo_por_100km(7.5, BENCINA, RUTAS["2"][1]), 7.5)

    def test_ciudad_gasta_mas_que_carretera(self):
        ciudad = consumo_por_100km(7.5, BENCINA, RUTAS["1"][1])
        carretera = consumo_por_100km(7.5, BENCINA, RUTAS["3"][1])
        self.assertGreater(ciudad, carretera)

    def test_carga_y_aire_aumentan_el_consumo(self):
        base = consumo_por_100km(7.5, BENCINA, 1.0)
        self.assertAlmostEqual(consumo_por_100km(7.5, BENCINA, 1.0, carga_kg=100), base * 1.06)
        self.assertAlmostEqual(consumo_por_100km(7.5, BENCINA, 1.0, aire=True), base * 1.07)

    def test_diesel_gasta_menos_litros(self):
        self.assertLess(consumo_por_100km(7.5, COMBUSTIBLES["4"], 1.0), consumo_por_100km(7.5, BENCINA, 1.0))

    def test_calcular_viaje_suma_tramos(self):
        filas, tot = calcular_viaje([("A", "B", 100), ("B", "C", 50)], 8.0, BENCINA)
        self.assertEqual(len(filas), 2)
        self.assertAlmostEqual(tot["km"], 150)
        self.assertAlmostEqual(tot["cantidad"], 12.0)
        self.assertAlmostEqual(tot["costo"], 12.0 * 1600)


class TipoDeCamino(unittest.TestCase):
    def test_por_velocidad(self):
        self.assertEqual(tipo_por_velocidad({"km": 10, "seg": 1800}), "1")    # 20 km/h → ciudad
        self.assertEqual(tipo_por_velocidad({"km": 50, "seg": 3600}), "2")    # 50 km/h → mixta
        self.assertEqual(tipo_por_velocidad({"km": 100, "seg": 3600}), "3")   # 100 km/h → carretera

    def test_sin_tiempo_usa_mixta(self):
        self.assertEqual(tipo_por_velocidad({"km": 10, "seg": None}), "2")
        self.assertEqual(tipo_por_velocidad(None), "2")


class Resumen(unittest.TestCase):
    rutas = [{"km": 100, "seg": 3600, "peaje": False}, {"km": 50, "seg": 1800, "peaje": False}]

    def test_solo_ida(self):
        r = resumen_viaje(self.rutas, lambda _r: 8.0, BENCINA)
        self.assertAlmostEqual(r["km"], 150)
        self.assertAlmostEqual(r["cantidad"], 12.0)
        self.assertAlmostEqual(r["costo"], 19200)
        self.assertEqual(r["segundos"], 5400)
        self.assertFalse(r["tiene_peajes"])

    def test_ida_y_vuelta_duplica(self):
        r = resumen_viaje(self.rutas, lambda _r: 8.0, BENCINA, veces=2)
        self.assertAlmostEqual(r["km"], 300)
        self.assertAlmostEqual(r["costo"], 38400)
        self.assertEqual(r["segundos"], 10800)

    def test_dividir_entre_personas(self):
        r = resumen_viaje(self.rutas, lambda _r: 8.0, BENCINA, personas=3)
        self.assertAlmostEqual(r["por_persona"], 6400)

    def test_consumo_distinto_por_tramo(self):
        r = resumen_viaje(self.rutas, lambda ruta: 10.0 if ruta["km"] == 50 else 6.0, BENCINA)
        self.assertAlmostEqual(r["cantidad"], 6.0 + 5.0)

    def test_peaje_sin_monto_no_se_suma(self):
        rutas = [{"km": 100, "seg": 3600, "peaje": True}]
        r = resumen_viaje(rutas, lambda _r: 8.0, BENCINA)
        self.assertTrue(r["tiene_peajes"])
        self.assertIsNone(r["peajes"])
        self.assertAlmostEqual(r["costo"], r["costo_combustible"])

    def test_peaje_con_monto_se_suma(self):
        rutas = [{"km": 100, "seg": 3600, "peaje": True, "peaje_clp": 2500}]
        r = resumen_viaje(rutas, lambda _r: 8.0, BENCINA, veces=2)
        self.assertEqual(r["peajes"], 5000)
        self.assertAlmostEqual(r["costo"], r["costo_combustible"] + 5000)

    def test_tiempo_desconocido(self):
        r = resumen_viaje([{"km": 10, "seg": None}], lambda _r: 8.0, BENCINA)
        self.assertIsNone(r["segundos"])


class Formato(unittest.TestCase):
    def test_pesos_y_numeros_al_estilo_chileno(self):
        self.assertEqual(pesos(1234567.4), "$1.234.567")
        self.assertEqual(num(1234.56, 1), "1.234,6")

    def test_duracion(self):
        self.assertEqual(duracion(None), "—")
        self.assertEqual(duracion(540), "9 min")
        self.assertEqual(duracion(10500), "2 h 55 min")

    def test_distancia_santiago_valparaiso(self):
        self.assertAlmostEqual(haversine_km((-33.4489, -70.6693), (-33.0472, -71.6127)), 98, delta=3)


class Rutas(unittest.TestCase):
    def test_polyline_de_google(self):
        self.assertEqual(servicios.decodificar_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"),
                         [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]])

    def opcion(self, seg, peaje, km=None):
        return {"seg": seg, "peaje": peaje, "km": km if km is not None else seg / 10}

    def test_descarta_rutas_mucho_mas_lentas(self):
        r = servicios._filtrar_por_tiempo([self.opcion(100, False), self.opcion(140, False)])
        self.assertEqual([o["seg"] for o in r], [100])

    def test_maximo_tres_rutas_ordenadas(self):
        r = servicios._filtrar_por_tiempo([self.opcion(s, False) for s in (120, 100, 110, 115, 105)])
        self.assertEqual([o["seg"] for o in r], [100, 105, 110])

    def test_mantiene_la_ruta_sin_peajes(self):
        r = servicios._filtrar_por_tiempo([self.opcion(100, True), self.opcion(105, True),
                                           self.opcion(110, True), self.opcion(120, False)])
        self.assertEqual(len(r), 3)
        self.assertEqual(r[0]["seg"], 100)
        self.assertTrue(any(o["peaje"] is False for o in r))

    def test_quita_rutas_repetidas(self):
        r = servicios._filtrar_por_tiempo([self.opcion(100, False, 10), self.opcion(110, False, 10.1)])
        self.assertEqual(len(r), 1)

    def test_rutas_aproximadas(self):
        puntos = [{"lat": -33.4489, "lon": -70.6693}, {"lat": -33.0472, "lon": -71.6127}]
        (opcion,), = servicios.rutas_aproximadas(puntos)
        self.assertTrue(opcion["aprox"])
        self.assertAlmostEqual(opcion["km"], 98 * 1.25, delta=4)


class Precios(unittest.TestCase):
    estaciones = [
        {"lat": -33.44, "lon": -70.65, "comuna": "Santiago", "precios": {"93": 1500, "DI": 1400}},
        {"lat": -33.45, "lon": -70.66, "comuna": "Santiago", "precios": {"A93": 1600}},
        {"lat": -35.43, "lon": -71.66, "comuna": "Talca", "precios": {"93": 1900}},
    ]

    def test_promedio_de_las_mas_cercanas(self):
        r = servicios.precio_cercano("1", -33.44, -70.65, cantidad=2, estaciones=self.estaciones)
        self.assertEqual(r["precio"], 1550)
        self.assertEqual(r["estaciones"], 2)
        self.assertEqual(r["comuna"], "Santiago")

    def test_otro_combustible(self):
        r = servicios.precio_cercano("4", -33.44, -70.65, estaciones=self.estaciones)
        self.assertEqual(r["precio"], 1400)

    def test_electrico_no_tiene_precio_de_bencinera(self):
        self.assertIsNone(servicios.precio_cercano("8", -33.44, -70.65, estaciones=self.estaciones))

    def test_resumir_datos_de_bencina_en_linea(self):
        crudo = [{"latitud": "-33.4", "longitud": "-70.6", "comuna": "X", "en_mantenimiento_bandera": 0,
                  "combustibles": [{"nombre_corto": "93", "precio": "1686.000"},
                                   {"nombre_corto": "97", "precio": "0"}]},
                 {"latitud": None, "longitud": "-70.6", "combustibles": []}]
        self.assertEqual(servicios._resumir_estaciones(crudo),
                         [{"lat": -33.4, "lon": -70.6, "comuna": "X", "direccion": "", "precios": {"93": 1686.0}}])

    def test_bencineras_cerca_de_la_ruta_de_la_mas_barata_a_la_mas_cara(self):
        estaciones = [
            {"lat": -33.4400, "lon": -70.6500, "comuna": "A", "direccion": "Cerca cara", "precios": {"93": 1600}},
            {"lat": -33.4405, "lon": -70.6450, "comuna": "A", "direccion": "Cerca barata", "precios": {"A93": 1500}},
            {"lat": -33.5000, "lon": -70.6500, "comuna": "B", "direccion": "Lejos", "precios": {"93": 1200}},
        ]
        camino = [[-33.44, -70.66 + i * 0.002] for i in range(11)]  # las rutas reales traen cientos de puntos
        r = servicios.bencineras_en_ruta("1", camino, estaciones=estaciones)
        self.assertEqual([b["direccion"] for b in r], ["Cerca barata", "Cerca cara"])  # la lejana no aparece
        self.assertEqual(servicios.bencineras_en_ruta("8", camino, estaciones=estaciones), [])  # eléctrico


class Sugerencias(unittest.TestCase):
    respuesta = {"features": [
        {"properties": {"name": "Plaza de Armas", "city": "Santiago", "state": "RM", "countrycode": "CL",
                        "osm_key": "place", "type": "locality"}, "geometry": {"coordinates": [-70.65, -33.43]}},
        {"properties": {"name": "Plaza de Armas", "city": "Santiago", "countrycode": "CL"},
         "geometry": {"coordinates": [-70.651, -33.431]}},
        {"properties": {"name": "Paradero Plaza de Armas", "osm_key": "highway", "osm_value": "bus_stop"},
         "geometry": {"coordinates": [-70.652, -33.432]}},
        {"properties": {"name": "Obelisco", "city": "Buenos Aires", "country": "Argentina", "countrycode": "AR",
                        "osm_key": "tourism"}, "geometry": {"coordinates": [-58.38, -34.6]}},
    ]}

    def setUp(self):
        servicios._cache_sugerencias.clear()

    def test_etiquetas_con_icono_y_distancia_sin_repetir_ni_paraderos(self):
        with mock.patch.object(servicios, "_pedir_json", return_value=self.respuesta):
            r = servicios.sugerencias("plaza", cerca_de=(-33.43, -70.65))
        self.assertEqual([s["etiqueta"] for s in r], ["🏙️  Plaza de Armas · Santiago · 0 m",
                                                      "🏛️  Obelisco · Buenos Aires, Argentina · 1137,6 km"])
        self.assertEqual(r[0]["nombre"], "Plaza de Armas, Santiago")
        self.assertEqual((r[0]["lat"], r[0]["lon"]), (-33.43, -70.65))

    def test_pide_a_photon_sin_paraderos_y_con_abreviaturas_expandidas(self):
        with mock.patch.object(servicios, "_pedir_json", return_value={"features": []}) as pedir:
            servicios.sugerencias("Av. Providencia #1234")
        url = pedir.call_args[0][0]
        self.assertIn("q=avenida+Providencia+1234", url)
        self.assertIn("osm_tag=%21highway%3Abus_stop", url)

    def test_memoria_evita_volver_a_preguntar_y_responde_al_instante(self):
        with mock.patch.object(servicios, "_pedir_json", return_value=self.respuesta) as pedir:
            servicios.sugerencias("plaza")
            servicios.sugerencias("plaza")
        self.assertEqual(pedir.call_count, 1)
        rapidas = servicios.sugerencias_en_memoria("plaza de arm")
        self.assertEqual([s["titulo"] for s in rapidas], ["Plaza de Armas"])
        self.assertEqual(servicios.sugerencias_en_memoria("otra cosa"), [])

    def test_normalizar_consulta(self):
        self.assertEqual(servicios.normalizar_consulta("Av. Providencia #1234"), "avenida Providencia 1234")
        self.assertEqual(servicios.normalizar_consulta("pje Los Aromos n°45"), "pasaje Los Aromos 45")
        self.assertEqual(servicios.normalizar_consulta("Gral. Bustamante"), "general Bustamante")

    def test_distancia_legible(self):
        self.assertEqual(servicios.distancia_legible(0.43), "450 m")
        self.assertEqual(servicios.distancia_legible(12.34), "12,3 km")


class CarpetaDeDatos(unittest.TestCase):
    def test_cada_sistema_usa_su_carpeta(self):
        with mock.patch.object(servicios.sys, "platform", "darwin"):
            self.assertIn("Application Support", str(servicios._carpeta_datos()))
        with mock.patch.object(servicios.sys, "platform", "win32"), \
             mock.patch.dict(servicios.os.environ, {"APPDATA": "C:/Users/x/AppData/Roaming"}):
            self.assertEqual(servicios._carpeta_datos(), Path("C:/Users/x/AppData/Roaming/NaviGo"))
        with mock.patch.object(servicios.sys, "platform", "linux"), \
             mock.patch.dict(servicios.os.environ, {"XDG_CONFIG_HOME": "/home/x/.config"}):
            self.assertEqual(servicios._carpeta_datos(), Path("/home/x/.config/navigo"))


class NombreNuevo(unittest.TestCase):
    def test_trae_los_datos_de_la_carpeta_con_el_nombre_anterior(self):
        import tempfile
        with tempfile.TemporaryDirectory() as raiz:
            anterior, nueva = Path(raiz) / "CalculadoraDeViaje", Path(raiz) / "NaviGo"
            anterior.mkdir()
            (anterior / "historial.json").write_text("[]", encoding="utf-8")
            self.assertTrue(servicios._traer_datos_anteriores(nueva, anterior))
            self.assertTrue((nueva / "historial.json").exists())
            self.assertTrue((anterior / "historial.json").exists())       # la anterior queda como respaldo
            self.assertFalse(servicios._traer_datos_anteriores(nueva, anterior))   # solo la primera vez


class Ajustes(unittest.TestCase):
    def test_guardar_y_leer(self):
        import tempfile
        with tempfile.TemporaryDirectory() as carpeta:
            with mock.patch.object(servicios, "CARPETA_DATOS", Path(carpeta)), \
                 mock.patch.object(servicios, "AJUSTES", Path(carpeta) / "ajustes.json"):
                self.assertEqual(servicios.leer_ajustes(), {})
                servicios.guardar_ajustes({"vehiculo": "4", "lugares": [{"nombre": "Casa", "lat": 1, "lon": 2}]})
                self.assertEqual(servicios.leer_ajustes()["lugares"][0]["nombre"], "Casa")


if __name__ == "__main__":
    unittest.main()
