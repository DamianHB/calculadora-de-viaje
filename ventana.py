"""
Ventana principal de la calculadora de viaje (paso 1: vehículo, paso 2: recorrido, paso 3: resultado).
"""

import json

from PySide6.QtCore import QStringListModel, Qt, QTimer, QUrl
from PySide6.QtGui import QAction
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QCompleter, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QSplitter, QVBoxLayout, QWidget,
)

from calculadora_combustible import (
    CIUDADES, COMBUSTIBLES, RUTAS, VEHICULOS, consumo_por_100km, duracion, normalizar, num, pesos,
    resumen_viaje, tipo_por_velocidad,
)
from estilo import (
    ESCALAS_LETRA, estilo_escalado, AYUDA_RUTA, EMOJI_COMBUSTIBLE, EMOJI_RUTA, EMOJI_VEHICULO, EQUIPAJE, KG_POR_PASAJERO,
    NOMBRE_COMBUSTIBLE, NOMBRE_VEHICULO, UNIDAD_PLURAL, UNIDAD_TEXTO, Ejecutor, OpcionRuta,
    etiqueta, limpiar_layout, tarjeta,
)
from mapa import PaginaMapa, Puente, html_mapa
from servicios import (
    CENTRO_INICIAL, CODIGOS_BENCINA, MARGEN_TIEMPO, buscar_direccion, calcular_rutas, guardar_ajustes,
    guardar_api_key, leer_ajustes, leer_api_key, nombre_de_lugar_google, nombre_de_lugar_osm,
    precio_cercano, rutas_aproximadas, sugerencias,
)


class Ventana(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Calculadora de viaje")
        self.resize(1440, 900)

        self.api_key = leer_api_key()
        self.puntos = []        # [{"nombre", "lat", "lon"}]
        self.version = 0        # cambia cada vez que se modifican los puntos
        self.opciones = None    # por tramo: lista de 1-3 rutas
        self.eleccion = []      # por tramo: índice de la ruta elegida
        self.aprox = False
        self.sug = {}           # etiqueta → sugerencia
        self.sug_lista = []
        self.sug_texto = ""
        self.ejecutor = Ejecutor()
        self.ajustes = leer_ajustes()
        self.lugares = [l for l in self.ajustes.get("lugares", []) if {"nombre", "lat", "lon"} <= set(l)]
        self.escala = self.ajustes.get("escala", 1.0) if self.ajustes.get("escala") in ESCALAS_LETRA else 1.0
        self.precio_manual = False   # True cuando la persona escribió el precio a mano
        self._poniendo_precio = False
        self._cargando = True        # evita guardar mientras se aplican los ajustes guardados
        self.salida_precio = None    # punto con el que se buscó el último precio
        self.ultimo_resumen = None

        self.timer_sug = QTimer(self, singleShot=True, interval=350)
        self.timer_sug.timeout.connect(self._pedir_sugerencias)
        self.timer_calc = QTimer(self, singleShot=True, interval=700)
        self.timer_calc.timeout.connect(self.calcular)
        self.timer_guardar = QTimer(self, singleShot=True, interval=600)
        self.timer_guardar.timeout.connect(self._guardar_ajustes)

        self._menu()
        divisor = QSplitter(Qt.Horizontal)
        divisor.addWidget(self._panel_izquierdo())
        divisor.addWidget(self._panel_mapa())
        divisor.setStretchFactor(1, 1)
        divisor.setSizes([520, 920])
        self.setCentralWidget(divisor)
        self.divisor = divisor

        self._aplicar_ajustes_guardados()
        self._refrescar_puntos()
        self._refrescar_lugares()
        self._cargar_mapa()
        if self.escala != 1.0:
            self._aplicar_letra()
        self._cargando = False
        self.actualizar_precio()

    # ====================================================== ajustes guardados
    def _marcar(self, grupo, clave):
        for b in grupo.buttons():
            if b.property("clave") == clave:
                b.setChecked(True)

    def _aplicar_ajustes_guardados(self):
        a = self.ajustes
        for grupo, nombre in ((self.g_vehiculo, "vehiculo"), (self.g_combustible, "combustible"),
                              (self.g_ruta, "ruta"), (self.g_aire, "aire"), (self.g_viaje, "viaje")):
            if a.get(nombre):
                self._marcar(grupo, a[nombre])
        self.sp_pasajeros.setValue(int(a.get("pasajeros", 0) or 0))
        self.cb_equipaje.setCurrentIndex(min(max(int(a.get("equipaje", 0) or 0), 0), self.cb_equipaje.count() - 1))
        self.sp_propio.setValue(float(a.get("propio", 0) or 0))
        self._al_cambiar_combustible()
        if a.get("precio_manual") and a.get("precio"):
            self._poner_precio(float(a["precio"]))
            self._marcar_precio_manual()

    def _guardar_ajustes(self):
        if self._cargando:
            return
        guardar_ajustes({
            "vehiculo": self._clave(self.g_vehiculo), "combustible": self._clave(self.g_combustible),
            "ruta": self._clave(self.g_ruta), "aire": self._clave(self.g_aire),
            "viaje": self._clave(self.g_viaje), "pasajeros": self.sp_pasajeros.value(),
            "equipaje": self.cb_equipaje.currentIndex(), "propio": self.sp_propio.value(),
            "precio": self.sp_precio.value(), "precio_manual": self.precio_manual,
            "escala": self.escala, "lugares": self.lugares,
        })

    def closeEvent(self, evento):
        self._guardar_ajustes()
        super().closeEvent(evento)

    def cambiar_letra(self, delta):
        i = ESCALAS_LETRA.index(self.escala) if self.escala in ESCALAS_LETRA else 1
        self.escala = ESCALAS_LETRA[min(max(i + delta, 0), len(ESCALAS_LETRA) - 1)]
        self._aplicar_letra()
        self.timer_guardar.start()

    def _aplicar_letra(self):
        """Aplica el tamaño de letra y ensancha el panel de los pasos para que nada quede cortado."""
        QApplication.instance().setStyleSheet(estilo_escalado(self.escala))
        ancho = round(520 * max(self.escala, 1.0))
        self.scroll.setMinimumWidth(round(470 * max(self.escala, 1.0)))
        total = sum(self.divisor.sizes()) or self.width()
        self.divisor.setSizes([ancho, max(total - ancho, 400)])
        if self.width() < ancho + 600:
            self.resize(ancho + 600, self.height())

    # ========================================================= precio de hoy
    def _poner_precio(self, valor):
        self._poniendo_precio = True
        self.sp_precio.setValue(valor)
        self._poniendo_precio = False

    def _marcar_precio_manual(self):
        self.precio_manual = True
        self.lbl_fuente_precio.setText("✏️ Estás usando un precio que escribiste tú.")
        self.btn_precio_hoy.setVisible(self._clave(self.g_combustible) in CODIGOS_BENCINA)

    def _precio_editado(self):
        if not self._poniendo_precio and not self._cargando:
            self._marcar_precio_manual()

    def actualizar_precio(self, forzar=False):
        """Pone el precio promedio de hoy de las 10 bencineras más cercanas al punto de salida."""
        if self.precio_manual and not forzar:
            return
        clave = self._clave(self.g_combustible)
        if clave not in CODIGOS_BENCINA:
            self.lbl_fuente_precio.setText("Escribe cuánto pagas por kWh (en tu cuenta de la luz o en el "
                                           "cargador). Viene con un valor de referencia.")
            self.btn_precio_hoy.setVisible(False)
            return
        salida = self.puntos[0] if self.puntos else None
        lat, lon = (salida["lat"], salida["lon"]) if salida else CENTRO_INICIAL
        lugar = "tu punto de salida" if salida else "Santiago centro"
        self.salida_precio = (lat, lon)
        self.lbl_fuente_precio.setText("🔎 Buscando el precio de hoy en las bencineras cercanas…")

        def listo(resultado, error):
            if self._clave(self.g_combustible) != clave or (self.precio_manual and not forzar):
                return  # la persona cambió algo mientras se buscaba
            if error or not resultado:
                self.lbl_fuente_precio.setText("⚠️ No pudimos obtener el precio de hoy. Usamos un precio de "
                                               "referencia: cámbialo por el que ves en la bencinera.")
                self.btn_precio_hoy.setVisible(True)
                return
            self.precio_manual = False
            self._poner_precio(resultado["precio"])
            self.lbl_fuente_precio.setText(
                f"📍 Precio promedio de hoy en {resultado['estaciones']} bencineras cerca de {lugar} "
                "(datos de Bencina en Línea, CNE). Puedes cambiarlo si quieres.")
            self.btn_precio_hoy.setVisible(False)
            self._ajustes_cambiaron()
        self.ejecutor.correr(precio_cercano, listo, clave, lat, lon)

    # ======================================================= lugares frecuentes
    def _refrescar_lugares(self):
        limpiar_layout(self.grilla_lugares)
        self.marco_lugares.setVisible(bool(self.lugares))
        for i, lugar in enumerate(self.lugares):
            caja = QWidget()
            fila = QHBoxLayout(caja)
            fila.setContentsMargins(0, 0, 0, 0)
            fila.setSpacing(0)
            b = QPushButton(f"⭐ {lugar['nombre']}", objectName="lugar")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Agregar «{lugar['nombre']}» al viaje")
            b.clicked.connect(lambda _=False, l=lugar: self._agregar(l["nombre"], l["lat"], l["lon"], centrar=True))
            quitar = QPushButton("✕", objectName="quitar_lugar")
            quitar.setToolTip("Quitar de mis lugares")
            quitar.setCursor(Qt.PointingHandCursor)
            quitar.clicked.connect(lambda _=False, k=i: self.quitar_lugar(k))
            fila.addWidget(b, 1)
            fila.addWidget(quitar)
            self.grilla_lugares.addWidget(caja, i // 2, i % 2)

    def _es_lugar_guardado(self, punto):
        return any(abs(l["lat"] - punto["lat"]) < 1e-5 and abs(l["lon"] - punto["lon"]) < 1e-5 for l in self.lugares)

    def guardar_lugar(self, i):
        p = self.puntos[i]
        if self._es_lugar_guardado(p):
            return
        nombre, ok = QInputDialog.getText(
            self, "Guardar en mis lugares",
            "¿Con qué nombre quieres guardar este lugar?\n(por ejemplo: Casa, Trabajo, Casa de la abuela)",
            QLineEdit.Normal, p["nombre"].lstrip("📍 "))
        nombre = nombre.strip()
        if ok and nombre:
            self.lugares.append({"nombre": nombre, "lat": p["lat"], "lon": p["lon"]})
            self._refrescar_lugares()
            self._refrescar_puntos()
            self._guardar_ajustes()

    def quitar_lugar(self, i):
        lugar = self.lugares[i]
        r = QMessageBox.question(self, "Quitar lugar", f"¿Quitar «{lugar['nombre']}» de tus lugares?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            del self.lugares[i]
            self._refrescar_lugares()
            self._refrescar_puntos()
            self._guardar_ajustes()

    # ========================================================= copiar resumen
    def _texto_resumen(self):
        r = self.ultimo_resumen
        if not r:
            return ""
        c = r["combustible"]
        u = c["unidad"]
        lineas = [f"🚗 Viaje: {' → '.join(r['puntos'])}" + (" (ida y vuelta)" if r["veces"] == 2 else ""),
                  f"🛣️ {num(r['km'], 1)} km" + (f" · ⏱️ {duracion(r['segundos'])}" if r["segundos"] else ""),
                  f"⛽ {num(r['cantidad'], 1)} {UNIDAD_PLURAL[u]} de {NOMBRE_COMBUSTIBLE[self._clave(self.g_combustible)]}"
                  f" a {pesos(c['precio'])} por {UNIDAD_TEXTO[u]}",
                  f"💰 Total: {pesos(r['costo'])}"]
        if r["personas"] > 1:
            lineas.append(f"👥 Entre {r['personas']} personas: {pesos(r['por_persona'])} cada uno")
        if r["tiene_peajes"]:
            lineas.append("💳 Incluye peajes estimados" if r["peajes"] is not None
                          else "💳 La ruta tiene peajes o TAG (no incluidos en el total)")
        return "\n".join(lineas)

    def copiar_resumen(self):
        texto = self._texto_resumen()
        if texto:
            QApplication.clipboard().setText(texto)
            self.lbl_copiado.setText("✅ Copiado. Ahora ábrelo en WhatsApp (o donde quieras) y pégalo.")

    # =============================================================== armado
    def _menu(self):
        menu = self.menuBar().addMenu("Google Maps")
        accion = QAction("Usar Google Maps (API key)…", self)
        accion.triggered.connect(self.configurar_api_key)
        menu.addAction(accion)

    def _grupo_opciones(self, items, columnas, al_cambiar, defecto):
        contenedor = QWidget()
        grid = QGridLayout(contenedor)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        grupo = QButtonGroup(contenedor)
        for i, (clave, texto, ayuda) in enumerate(items):
            b = QPushButton(texto, objectName="opcion", checkable=True)
            b.setToolTip(ayuda)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(62)
            b.setProperty("clave", clave)
            b.setChecked(clave == defecto)
            grupo.addButton(b)
            grid.addWidget(b, i // columnas, i % columnas)
        grupo.buttonClicked.connect(lambda _b: al_cambiar())
        return contenedor, grupo

    def _panel_izquierdo(self):
        panel = QWidget(objectName="panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(18, 16, 18, 24)
        lay.setSpacing(14)

        cabecera = QHBoxLayout()
        cabecera.addWidget(etiqueta("⛽ Calculadora de viaje", "titulo"), 1)
        for texto, delta, ayuda in (("A−", -1, "Letra más chica"), ("A+", 1, "Letra más grande")):
            b = QPushButton(texto, objectName="letra")
            b.setToolTip(ayuda)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, d=delta: self.cambiar_letra(d))
            cabecera.addWidget(b)
        lay.addLayout(cabecera)
        lay.addWidget(etiqueta("Descubre cuánto combustible y dinero gastarás en tu viaje. "
                               "Solo sigue los 3 pasos.", "subtitulo"))

        # ---------------- Paso 1: vehículo
        t1, l1 = tarjeta("① Tu vehículo")
        l1.addWidget(etiqueta("¿Qué vehículo vas a usar?", "pregunta"))
        w, self.g_vehiculo = self._grupo_opciones(
            [(k, f"{EMOJI_VEHICULO[k]}\n{NOMBRE_VEHICULO[k]}", f"{v[0]}: gasta cerca de {v[1]} L cada 100 km")
             for k, v in VEHICULOS.items()], 4, self._ajustes_cambiaron, "3")
        l1.addWidget(w)

        l1.addWidget(etiqueta("¿Qué combustible usa?", "pregunta"))
        w, self.g_combustible = self._grupo_opciones(
            [(k, f"{EMOJI_COMBUSTIBLE[k]}\n{NOMBRE_COMBUSTIBLE[k]}", c["nombre"])
             for k, c in COMBUSTIBLES.items()], 4, self._al_cambiar_combustible, "1")
        l1.addWidget(w)

        l1.addWidget(etiqueta("¿Por dónde vas a manejar más?", "pregunta"))
        w, self.g_ruta = self._grupo_opciones(
            [("auto", "🤖 Automático\nLo calculamos con la ruta",
              "Según la velocidad promedio de cada tramo sabemos si es ciudad, mixto o carretera")] +
            [(k, f"{EMOJI_RUTA[k]} {n}\n{AYUDA_RUTA[k]}", AYUDA_RUTA[k]) for k, (n, _) in RUTAS.items()],
            2, self._ajustes_cambiaron, "auto")
        l1.addWidget(w)

        fila = QGridLayout()
        fila.setHorizontalSpacing(12)
        fila.addWidget(etiqueta("👥 Pasajeros (sin contar al conductor)", "pregunta"), 0, 0)
        fila.addWidget(etiqueta("🧳 Equipaje", "pregunta"), 0, 1)
        self.sp_pasajeros = QSpinBox(minimum=0, maximum=60)
        self.sp_pasajeros.setButtonSymbols(QSpinBox.NoButtons)
        self.sp_pasajeros.setAlignment(Qt.AlignCenter)
        contador = QHBoxLayout()
        contador.setSpacing(6)
        for simbolo, paso in (("−", -1), (None, 0), ("+", 1)):
            if simbolo is None:
                contador.addWidget(self.sp_pasajeros, 1)
                continue
            b = QPushButton(simbolo, objectName="contador")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Quitar un pasajero" if paso < 0 else "Agregar un pasajero")
            b.clicked.connect(lambda _=False, d=paso: self.sp_pasajeros.setValue(self.sp_pasajeros.value() + d))
            contador.addWidget(b)
        self.cb_equipaje = QComboBox()
        for texto, kg in EQUIPAJE:
            self.cb_equipaje.addItem(texto, kg)
        fila.addLayout(contador, 1, 0)
        fila.addWidget(self.cb_equipaje, 1, 1)
        l1.addLayout(fila)

        l1.addWidget(etiqueta("❄️ ¿Vas a usar aire acondicionado?", "pregunta"))
        w, self.g_aire = self._grupo_opciones(
            [("no", "Sin aire", "Sin aire acondicionado"),
             ("si", "Con aire (gasta un poco más)", "El aire acondicionado aumenta el consumo cerca de un 7 %")],
            2, self._ajustes_cambiaron, "no")
        for b in self.g_aire.buttons():
            b.setMinimumHeight(46)
        l1.addWidget(w)

        self.lbl_precio = etiqueta("💲 Precio del combustible por litro", "pregunta")
        l1.addWidget(self.lbl_precio)
        self.sp_precio = QDoubleSpinBox(decimals=0, maximum=100000, singleStep=10, prefix="$ ")
        self.sp_precio.setButtonSymbols(QDoubleSpinBox.NoButtons)
        l1.addWidget(self.sp_precio)
        self.lbl_fuente_precio = etiqueta("Buscando el precio de hoy en las bencineras cercanas…", "ayuda")
        l1.addWidget(self.lbl_fuente_precio)
        self.btn_precio_hoy = QPushButton("🔄 Usar el precio de hoy de las bencineras cercanas", objectName="enlace")
        self.btn_precio_hoy.setCursor(Qt.PointingHandCursor)
        self.btn_precio_hoy.clicked.connect(lambda: self.actualizar_precio(forzar=True))
        self.btn_precio_hoy.setVisible(False)
        l1.addWidget(self.btn_precio_hoy)

        self.btn_mas = QPushButton("▸ Más opciones (si conoces el consumo de tu vehículo)", objectName="enlace")
        self.btn_mas.setCursor(Qt.PointingHandCursor)
        self.btn_mas.clicked.connect(self._mostrar_mas_opciones)
        l1.addWidget(self.btn_mas)
        self.marco_mas = QWidget()
        lm = QVBoxLayout(self.marco_mas)
        lm.setContentsMargins(0, 0, 0, 0)
        self.lbl_propio = etiqueta("¿Cuánto gasta tu vehículo cada 100 km?", "pregunta")
        self.sp_propio = QDoubleSpinBox(decimals=1, maximum=200, singleStep=0.5)
        self.sp_propio.setSpecialValueText("No lo sé (usar estimado)")
        self.sp_propio.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.lbl_estimado = etiqueta("", "ayuda")
        lm.addWidget(self.lbl_propio)
        lm.addWidget(self.sp_propio)
        lm.addWidget(self.lbl_estimado)
        self.marco_mas.setVisible(False)
        l1.addWidget(self.marco_mas)
        lay.addWidget(t1)

        for señal in (self.sp_pasajeros.valueChanged, self.cb_equipaje.currentIndexChanged,
                      self.sp_precio.valueChanged, self.sp_propio.valueChanged):
            señal.connect(self._ajustes_cambiaron)
        self.sp_precio.valueChanged.connect(self._precio_editado)

        # ---------------- Paso 2: recorrido
        t2, l2 = tarjeta("② Tu recorrido")
        l2.addWidget(etiqueta("Escribe una dirección y elige una de las sugerencias que aparecen. "
                              "También puedes hacer clic directamente en el mapa.", "ayuda"))
        fila = QHBoxLayout()
        self.buscador = QLineEdit(objectName="buscador")
        self.buscador.setClearButtonEnabled(True)
        self.btn_agregar = QPushButton("➕ Agregar")
        self.btn_agregar.setCursor(Qt.PointingHandCursor)
        self.btn_agregar.setMinimumHeight(46)
        fila.addWidget(self.buscador, 1)
        fila.addWidget(self.btn_agregar)
        l2.addLayout(fila)

        self.modelo_sug = QStringListModel(self)
        self.completer = QCompleter(self.modelo_sug, self)
        self.completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.completer.setMaxVisibleItems(6)
        self.completer.popup().setObjectName("sugerencias")
        self.completer.activated.connect(self._sugerencia_elegida)
        self.buscador.setCompleter(self.completer)
        self.buscador.textEdited.connect(lambda _t: self.timer_sug.start())
        self.buscador.returnPressed.connect(lambda: QTimer.singleShot(80, self.agregar_escrito))
        self.btn_agregar.clicked.connect(self.agregar_escrito)

        self.lbl_buscando = etiqueta("", "ayuda")
        l2.addWidget(self.lbl_buscando)
        self.marco_lugares = QWidget()
        ll = QVBoxLayout(self.marco_lugares)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(etiqueta("⭐ Mis lugares (toca uno para agregarlo al viaje)", "pregunta"))
        self.grilla_lugares = QGridLayout()
        self.grilla_lugares.setSpacing(6)
        ll.addLayout(self.grilla_lugares)
        l2.addWidget(self.marco_lugares)
        self.lista_puntos = QVBoxLayout()
        self.lista_puntos.setSpacing(6)
        l2.addLayout(self.lista_puntos)
        self.btn_borrar = QPushButton("🗑️ Borrar todos los puntos", objectName="enlace")
        self.btn_borrar.setCursor(Qt.PointingHandCursor)
        self.btn_borrar.clicked.connect(self.limpiar)
        l2.addWidget(self.btn_borrar)
        l2.addWidget(etiqueta("↩️ ¿Vas y vuelves por el mismo camino?", "pregunta"))
        w, self.g_viaje = self._grupo_opciones(
            [("ida", "➡️ Solo ida", "Calcula solo el viaje de ida"),
             ("vuelta", "🔁 Ida y vuelta", "Suma también el regreso por el mismo camino")],
            2, self._ajustes_cambiaron, "ida")
        for b in self.g_viaje.buttons():
            b.setMinimumHeight(46)
        l2.addWidget(w)
        lay.addWidget(t2)

        # ---------------- Botón principal
        self.btn_calcular = QPushButton("Calcular mi viaje", objectName="principal")
        self.btn_calcular.setCursor(Qt.PointingHandCursor)
        self.btn_calcular.clicked.connect(self.calcular)
        lay.addWidget(self.btn_calcular)
        self.lbl_estado = etiqueta("", "estado")
        lay.addWidget(self.lbl_estado)

        # ---------------- Paso 3: resultado
        self.t3, l3 = tarjeta("③ Resultado")
        cifras = QGridLayout()
        cifras.setSpacing(10)
        self.cifras, self.cifras_titulo = {}, {}
        for i, clave in enumerate(("costo", "cantidad", "km", "tiempo")):
            marco = QFrame(objectName="cifra")
            lc = QVBoxLayout(marco)
            lc.setContentsMargins(14, 10, 14, 10)
            valor = etiqueta("—", "cifra_valor", ajustar=False)
            titulo = etiqueta("", "cifra_titulo")
            lc.addWidget(valor)
            lc.addWidget(titulo)
            cifras.addWidget(marco, i // 2, i % 2)
            self.cifras[clave], self.cifras_titulo[clave] = valor, titulo
        l3.addLayout(cifras)

        # ¿Cuánto paga cada uno?
        marco_div = QFrame(objectName="dividir")
        ld = QVBoxLayout(marco_div)
        ld.setContentsMargins(14, 12, 14, 12)
        ld.addWidget(etiqueta("👥 ¿Entre cuántas personas dividen el gasto?", "pregunta"))
        fila = QHBoxLayout()
        self.sp_dividir = QSpinBox(minimum=1, maximum=60, value=1)
        self.sp_dividir.setButtonSymbols(QSpinBox.NoButtons)
        self.sp_dividir.setAlignment(Qt.AlignCenter)
        self.sp_dividir.setFixedWidth(70)
        for simbolo, paso in (("−", -1), (None, 0), ("+", 1)):
            if simbolo is None:
                fila.addWidget(self.sp_dividir)
                continue
            b = QPushButton(simbolo, objectName="contador")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, d=paso: self.sp_dividir.setValue(self.sp_dividir.value() + d))
            fila.addWidget(b)
        self.lbl_cada_uno = etiqueta("", "cada_uno")
        fila.addWidget(self.lbl_cada_uno, 1)
        ld.addLayout(fila)
        l3.addWidget(marco_div)

        self.btn_copiar = QPushButton("📋 Copiar resumen para WhatsApp", objectName="copiar")
        self.btn_copiar.setCursor(Qt.PointingHandCursor)
        self.btn_copiar.setToolTip("Copia el resumen del viaje para pegarlo en WhatsApp, un correo o un mensaje")
        self.btn_copiar.clicked.connect(self.copiar_resumen)
        l3.addWidget(self.btn_copiar)
        self.lbl_copiado = etiqueta("", "ok")
        l3.addWidget(self.lbl_copiado)
        self.sp_dividir.valueChanged.connect(self._ajustes_cambiaron)
        self.sp_pasajeros.valueChanged.connect(lambda v: self.sp_dividir.setValue(v + 1))

        self.lbl_extra = etiqueta("", "ayuda")
        l3.addWidget(self.lbl_extra)
        self.lbl_peaje = etiqueta("", "aviso")
        self.lbl_peaje.setVisible(False)
        l3.addWidget(self.lbl_peaje)
        self.lbl_aviso = etiqueta("", "aviso")
        self.lbl_aviso.setVisible(False)
        l3.addWidget(self.lbl_aviso)
        l3.addWidget(etiqueta("🧭 Rutas para cada tramo", "pregunta"))
        l3.addWidget(etiqueta(f"Elegimos la más rápida. Si hay otras rutas que tardan poco más "
                              f"(hasta un {round((MARGEN_TIEMPO - 1) * 100)} % más), puedes tocarlas aquí "
                              "o en las líneas grises del mapa.", "ayuda"))
        self.lista_rutas = QVBoxLayout()
        self.lista_rutas.setSpacing(6)
        l3.addLayout(self.lista_rutas)
        self.t3.setVisible(False)
        lay.addWidget(self.t3)

        self.lbl_servicio = etiqueta("", "ayuda")
        lay.addWidget(self.lbl_servicio)
        lay.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(470)
        self.scroll = scroll
        return scroll

    def _panel_mapa(self):
        panel = QWidget(objectName="panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(etiqueta("👆 Haz clic en el mapa para agregar un punto. Las líneas grises son "
                               "rutas alternativas: haz clic en una para elegirla.", "ayuda"))

        self.mapa = QWebEngineView()
        self.mapa.setPage(PaginaMapa(self.mapa))
        self.mapa.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        self.puente = Puente()
        self.puente.clic.connect(self.agregar_por_clic)
        self.puente.ruta.connect(self.elegir_ruta)
        self.puente.error.connect(lambda m: QMessageBox.warning(self, "Google Maps", m))
        self.canal = QWebChannel(self.mapa.page())
        self.canal.registerObject("puente", self.puente)
        self.mapa.page().setWebChannel(self.canal)
        self.mapa.loadFinished.connect(lambda ok: self._dibujar(encuadrar=True))

        marco = QFrame(objectName="tarjeta")
        lm = QVBoxLayout(marco)
        lm.setContentsMargins(4, 4, 4, 4)
        lm.addWidget(self.mapa)
        lay.addWidget(marco, 1)
        return panel

    # ========================================================== ajustes
    def _clave(self, grupo):
        return grupo.checkedButton().property("clave")

    def _combustible(self):
        c = dict(COMBUSTIBLES[self._clave(self.g_combustible)])
        c["precio"] = self.sp_precio.value()
        return c

    def _carga(self):
        return self.sp_pasajeros.value() * KG_POR_PASAJERO + self.cb_equipaje.currentData()

    def _tipo_ruta(self, opcion=None):
        """Clave de RUTAS: la elegida por el usuario o, en modo automático, según la velocidad del tramo."""
        clave = self._clave(self.g_ruta)
        if clave != "auto":
            return clave
        return tipo_por_velocidad(opcion) if opcion else "2"

    def _consumo_estimado(self, tipo=None):
        return consumo_por_100km(
            VEHICULOS[self._clave(self.g_vehiculo)][1], self._combustible(),
            RUTAS[tipo or self._tipo_ruta()][1], self._carga(), self._clave(self.g_aire) == "si")

    def _consumo(self, opcion=None):
        propio = self.sp_propio.value()
        return propio if propio > 0 else self._consumo_estimado(self._tipo_ruta(opcion))

    def _al_cambiar_combustible(self):
        c = COMBUSTIBLES[self._clave(self.g_combustible)]
        u = c["unidad"]
        self.precio_manual = False  # el precio escrito a mano era para el combustible anterior
        self._poner_precio(c["precio"])
        self.sp_precio.setSuffix(f" por {UNIDAD_TEXTO[u]}")
        self.lbl_precio.setText(f"💲 Precio del combustible por {UNIDAD_TEXTO[u]}")
        self.lbl_propio.setText(f"¿Cuántos {UNIDAD_PLURAL[u]} gasta tu vehículo cada 100 km?")
        if not self._cargando:
            self.actualizar_precio()
        self._ajustes_cambiaron()

    def _ajustes_cambiaron(self):
        u = COMBUSTIBLES[self._clave(self.g_combustible)]["unidad"]
        self.lbl_estimado.setText(f"Según lo que elegiste, estimamos {num(self._consumo_estimado(), 1)} "
                                  f"{UNIDAD_PLURAL[u]} cada 100 km.")
        if self.opciones:
            self._mostrar_resultado()
        self.timer_guardar.start()

    def _mostrar_mas_opciones(self):
        visible = not self.marco_mas.isVisible()
        self.marco_mas.setVisible(visible)
        self.btn_mas.setText(("▾" if visible else "▸") +
                             " Más opciones (si conoces el consumo de tu vehículo)")

    def _actualizar_servicio(self):
        if self.api_key:
            self.lbl_servicio.setText("Mapas y rutas: Google Maps. Sugerencias de direcciones: Photon (OpenStreetMap).")
        else:
            self.lbl_servicio.setText("Mapas y rutas gratuitos de OpenStreetMap (Valhalla, Photon y Nominatim). "
                                      "Se necesita internet.")

    def configurar_api_key(self):
        texto = ("Opcional: pega tu API key de Google Maps para usar el mapa y las rutas de Google.\n\n"
                 "En Google Cloud Console habilita: Maps JavaScript API, Routes API y Geocoding API.\n"
                 "Déjalo vacío para usar OpenStreetMap (gratis, sin llave).")
        clave, ok = QInputDialog.getText(self, "API key de Google Maps", texto, QLineEdit.Password, self.api_key)
        if ok:
            guardar_api_key(clave)
            self.api_key = leer_api_key()
            self._cargar_mapa()
            self._puntos_cambiaron()

    def _cargar_mapa(self):
        self._actualizar_servicio()
        self.mapa.setHtml(html_mapa(self.api_key), QUrl("https://localhost/"))

    # ====================================================== sugerencias
    def _cerca_de(self):
        return (self.puntos[-1]["lat"], self.puntos[-1]["lon"]) if self.puntos else CENTRO_INICIAL

    def _pedir_sugerencias(self):
        texto = self.buscador.text().strip()
        if len(texto) < 3:
            self.modelo_sug.setStringList([])
            return

        def listo(resultado, error):
            if texto != self.buscador.text().strip():
                return  # el usuario siguió escribiendo
            self.sug_lista = resultado or []
            self.sug_texto = texto
            self.sug = {s["etiqueta"]: s for s in self.sug_lista}
            self.modelo_sug.setStringList(list(self.sug))
            if self.sug_lista and self.buscador.hasFocus():
                self.completer.complete()
        self.ejecutor.correr(sugerencias, listo, texto, self._cerca_de())

    def _sugerencia_elegida(self, texto):
        texto = texto.data() if hasattr(texto, "data") else texto
        s = self.sug.get(texto)
        if s:
            self._agregar(s["nombre"], s["lat"], s["lon"], centrar=True)
            QTimer.singleShot(0, self._limpiar_buscador)

    def _limpiar_buscador(self):
        self.buscador.clear()
        self.modelo_sug.setStringList([])
        self.sug, self.sug_lista = {}, []

    def agregar_escrito(self):
        texto = self.buscador.text().strip()
        if not texto:
            return
        if texto in self.sug:
            return self._sugerencia_elegida(texto)
        if self.sug_lista and self.sug_texto == texto:
            return self._sugerencia_elegida(self.sug_lista[0]["etiqueta"])

        self.lbl_buscando.setText("🔎 Buscando la dirección…")

        def listo(resultado, error):
            self.lbl_buscando.setText("")
            if error:
                clave = normalizar(texto)
                if clave in CIUDADES:  # sin internet: lista de ciudades incluida
                    self._agregar(clave.title(), *CIUDADES[clave], centrar=True)
                    self._limpiar_buscador()
                else:
                    self.lbl_buscando.setText("⚠️ No pudimos buscar la dirección. Revisa tu conexión a internet "
                                              "o haz clic en el mapa.")
                return
            if not resultado:
                self.lbl_buscando.setText("No encontramos esa dirección. Prueba escribiéndola de otra forma "
                                          "(por ejemplo: calle, número y comuna) o haz clic en el mapa.")
                return
            s = resultado[0]
            self._agregar(s["nombre"], s["lat"], s["lon"], centrar=True)
            self._limpiar_buscador()
        self.ejecutor.correr(buscar_direccion, listo, texto, self._cerca_de())

    # =========================================================== puntos
    def _agregar(self, nombre, lat, lon, centrar=False):
        self.puntos.append({"nombre": nombre, "lat": lat, "lon": lon})
        self._puntos_cambiaron(encuadrar=centrar)
        return self.puntos[-1]

    def agregar_por_clic(self, lat, lon):
        punto = self._agregar("📍 Punto en el mapa", lat, lon)

        def listo(nombre, error):
            if nombre and punto in self.puntos:
                punto["nombre"] = nombre
                self._refrescar_puntos()
                if self.opciones:
                    self._mostrar_resultado()
                else:
                    self._dibujar()
        if self.api_key:
            self.ejecutor.correr(nombre_de_lugar_google, listo, lat, lon, self.api_key)
        else:
            self.ejecutor.correr(nombre_de_lugar_osm, listo, lat, lon)

    def mover(self, i, delta):
        j = i + delta
        if 0 <= j < len(self.puntos):
            self.puntos[i], self.puntos[j] = self.puntos[j], self.puntos[i]
            self._puntos_cambiaron()

    def quitar(self, i):
        del self.puntos[i]
        self._puntos_cambiaron()

    def limpiar(self):
        if self.puntos:
            self.puntos.clear()
            self._puntos_cambiaron()

    def _puntos_cambiaron(self, encuadrar=False):
        self.version += 1
        self.opciones = None
        self.t3.setVisible(False)
        self.lbl_estado.setText("")
        self._refrescar_puntos()
        self._dibujar(encuadrar=encuadrar)
        if self.puntos and self.salida_precio != (self.puntos[0]["lat"], self.puntos[0]["lon"]):
            self.actualizar_precio()  # precio de las bencineras cercanas al nuevo punto de salida
        if len(self.puntos) >= 2:
            self.timer_calc.start()  # calcula solo, sin tener que apretar el botón

    def _refrescar_puntos(self):
        limpiar_layout(self.lista_puntos)
        n = len(self.puntos)
        self.buscador.setPlaceholderText(
            "¿Desde dónde sales? Escribe una dirección…" if n == 0 else
            "¿A dónde vas? Escribe una dirección…" if n == 1 else
            "¿Quieres agregar otra parada? Escribe una dirección…")
        self.btn_borrar.setVisible(n > 0)
        if not n:
            self.lista_puntos.addWidget(etiqueta("Todavía no hay puntos. Empieza por el lugar de salida.", "vacio"))
            return
        for i, p in enumerate(self.puntos):
            fila = QFrame(objectName="punto")
            lf = QHBoxLayout(fila)
            lf.setContentsMargins(10, 6, 6, 6)
            if i == 0:
                marca = "🟢 Salida"
            elif i == n - 1:
                marca = "🔴 Llegada"
            else:
                marca = f"🔵 Parada {i}"
            texto = etiqueta(f"<b>{marca}</b><br>{p['nombre']}")
            texto.setTextFormat(Qt.RichText)
            lf.addWidget(texto, 1)
            guardado = self._es_lugar_guardado(p)
            estrella = QPushButton("★" if guardado else "☆", objectName="mini")
            estrella.setToolTip("Ya está en tus lugares" if guardado else
                                "Guardar en mis lugares (para usarlo otra vez con un toque)")
            estrella.setCursor(Qt.PointingHandCursor)
            estrella.setEnabled(not guardado)
            estrella.clicked.connect(lambda _=False, k=i: self.guardar_lugar(k))
            lf.addWidget(estrella)
            for simbolo, ayuda, accion, activo in (
                    ("↑", "Mover hacia arriba", lambda _=False, k=i: self.mover(k, -1), i > 0),
                    ("↓", "Mover hacia abajo", lambda _=False, k=i: self.mover(k, 1), i < n - 1),
                    ("✕", "Quitar este punto", lambda _=False, k=i: self.quitar(k), True)):
                b = QPushButton(simbolo, objectName="mini")
                b.setToolTip(ayuda)
                b.setCursor(Qt.PointingHandCursor)
                b.setEnabled(activo)
                b.clicked.connect(accion)
                lf.addWidget(b)
            self.lista_puntos.addWidget(fila)
        if n == 1:
            self.lista_puntos.addWidget(etiqueta("Ahora agrega el lugar a donde vas.", "vacio"))

    # ============================================================ rutas
    def calcular(self):
        self.timer_calc.stop()
        if len(self.puntos) < 2:
            self.lbl_estado.setText("👉 Primero agrega el lugar de salida y el de llegada (paso ②).")
            return
        puntos, version = [dict(p) for p in self.puntos], self.version
        self.btn_calcular.setEnabled(False)
        self.btn_calcular.setText("Buscando las mejores rutas…")
        self.lbl_estado.setText("")

        def listo(resultado, error):
            self.btn_calcular.setEnabled(True)
            self.btn_calcular.setText("Calcular mi viaje")
            if version != self.version:
                return  # los puntos cambiaron mientras se calculaba
            self.aprox = error is not None
            self.opciones = resultado if not error else rutas_aproximadas(puntos)
            self.eleccion = [0] * len(self.opciones)
            self.lbl_aviso.setVisible(self.aprox)
            if self.aprox:
                self.lbl_aviso.setText("⚠️ No pudimos consultar las rutas (revisa tu conexión a internet). "
                                       f"Mostramos una distancia aproximada.\nDetalle: {error}")
            self._mostrar_resultado(encuadrar=True)
            QTimer.singleShot(100, lambda: self.scroll.ensureWidgetVisible(self.t3))
        self.ejecutor.correr(calcular_rutas, listo, puntos, self.api_key)

    def elegir_ruta(self, tramo, opcion):
        if self.opciones and 0 <= tramo < len(self.opciones) and 0 <= opcion < len(self.opciones[tramo]):
            self.eleccion[tramo] = opcion
            self._mostrar_resultado()

    def _mostrar_resultado(self, encuadrar=False):
        combustible = self._combustible()
        u = combustible["unidad"]
        veces = 2 if self._clave(self.g_viaje) == "vuelta" else 1
        automatico = self._clave(self.g_ruta) == "auto" and self.sp_propio.value() == 0
        elegidas = [ops[i] for ops, i in zip(self.opciones, self.eleccion)]
        pares = list(zip(self.puntos, self.puntos[1:]))

        # Totales (cada tramo con su propio consumo según su tipo de camino)
        personas = self.sp_dividir.value()
        r = resumen_viaje(elegidas, self._consumo, combustible, veces, personas)
        km, cantidad, co2, tiempo = r["km"], r["cantidad"], r["co2"], r["segundos"]
        costo, peajes, con_peaje = r["costo"], r["peajes"], r["tiene_peajes"]
        self.ultimo_resumen = dict(r, veces=veces, personas=personas, combustible=combustible,
                                   puntos=[p["nombre"] for p in self.puntos])

        sufijo = " (ida y vuelta)" if veces == 2 else ""
        self.cifras["costo"].setText(pesos(costo))
        self.cifras["cantidad"].setText(f"{num(cantidad, 1)} {UNIDAD_PLURAL[u]}")
        self.cifras["km"].setText(f"{num(km, 1)} km")
        self.cifras["tiempo"].setText(duracion(tiempo))
        self.cifras_titulo["costo"].setText(f"💰 Costo total{sufijo}")
        self.cifras_titulo["cantidad"].setText(f"⛽ Combustible{sufijo}")
        self.cifras_titulo["km"].setText(f"🛣️ Distancia{sufijo}")
        self.cifras_titulo["tiempo"].setText(f"⏱️ Tiempo manejando{sufijo}")

        self.lbl_cada_uno.setText(f"Pagas tú: <b>{pesos(costo)}</b>" if personas == 1 else
                                  f"Cada uno paga <b>{pesos(r['por_persona'])}</b>")
        self.lbl_cada_uno.setTextFormat(Qt.RichText)

        por_km = pesos(costo / km) if km else "—"
        consumo_prom = cantidad / km * 100 if km else self._consumo()
        texto = (f"Eso es {por_km} por kilómetro. En este viaje tu vehículo gasta en promedio "
                 f"{num(consumo_prom, 1)} {UNIDAD_PLURAL[u]} cada 100 km y emite {num(co2, 1)} kg de CO₂.")
        if automatico and tiempo:
            velocidad = km / (tiempo / 3600)
            tipo = tipo_por_velocidad({"km": km, "seg": tiempo})
            descripcion = {"1": "de ciudad", "2": "mixto (ciudad y carretera)", "3": "de carretera"}[tipo]
            texto += (f" Detectamos que es un viaje {descripcion}, con una velocidad promedio de "
                      f"{round(velocidad)} km/h, y calculamos el consumo según eso.")
        self.lbl_extra.setText(texto)

        self.lbl_copiado.setText("")
        if con_peaje:
            hay_sin_peaje = any(o.get("peaje") and any(x.get("peaje") is False for x in ops)
                                for ops, o in zip(self.opciones, elegidas))
            aviso = "💳 Tu ruta pasa por peajes o autopistas con TAG. "
            aviso += (f"Incluimos {pesos(peajes)} de peajes estimados por Google." if peajes is not None
                      else "Ese costo no está incluido en el total.")
            if hay_sin_peaje:
                aviso += " Más abajo hay una opción sin peajes que puedes elegir."
            self.lbl_peaje.setText(aviso)
        self.lbl_peaje.setVisible(bool(con_peaje))

        limpiar_layout(self.lista_rutas)
        for t, ((a, b), ops) in enumerate(zip(pares, self.opciones)):
            self.lista_rutas.addWidget(etiqueta(f"Tramo {t + 1}: {a['nombre']} → {b['nombre']}", "tramo"))
            rapida = ops[0]["seg"]
            for o_i, o in enumerate(ops):
                activa = o_i == self.eleccion[t]
                marco = OpcionRuta(objectName="ruta_activa" if activa else "ruta")
                marco.setCursor(Qt.PointingHandCursor)
                marco.setToolTip("Esta es la ruta elegida" if activa else "Haz clic para elegir esta ruta")
                marco.elegida.connect(lambda t=t, o=o_i: self.elegir_ruta(t, o))
                lm = QVBoxLayout(marco)
                lm.setContentsMargins(12, 8, 12, 8)
                lm.setSpacing(2)
                if o.get("aprox"):
                    titulo = "📏 Distancia aproximada (en línea recta)"
                elif o_i == 0:
                    titulo = f"⭐ Más rápida · {duracion(o['seg'])}"
                else:
                    extra = (round(o["seg"] / 60) - round(rapida / 60)) * 60  # igual a lo que se muestra
                    titulo = f"Opción {o_i + 1} · {duracion(o['seg'])} (+{duracion(extra)})"
                if activa:
                    titulo = "✔ " + titulo
                costo_o = o["km"] * self._consumo(o) / 100 * combustible["precio"] + (o.get("peaje_clp") or 0)
                detalle = f"{num(o['km'], 1)} km · {pesos(costo_o)}"
                if o.get("peaje") is True:
                    detalle += " · 💳 con peaje/TAG"
                elif o.get("peaje") is False:
                    detalle += " · ✅ sin peajes"
                if automatico and o.get("seg"):
                    tipo = tipo_por_velocidad(o)
                    detalle += f" · {EMOJI_RUTA[tipo]} {RUTAS[tipo][0].lower()}"
                if o.get("via"):
                    detalle += f" · por {o['via']}"
                lm.addWidget(etiqueta(f"<b>{titulo}</b>"))
                lm.addWidget(etiqueta(detalle, "ayuda"))
                self.lista_rutas.addWidget(marco)
            if len(ops) == 1 and not ops[0].get("aprox"):
                self.lista_rutas.addWidget(etiqueta("No hay otra ruta igual de rápida para este tramo.", "ayuda"))

        self.t3.setVisible(True)
        self._dibujar(encuadrar=encuadrar)

    # ============================================================= mapa
    def _dibujar(self, encuadrar=False):
        rutas = []
        if self.opciones:
            for t, (ops, sel) in enumerate(zip(self.opciones, self.eleccion)):
                for o_i, o in enumerate(ops):
                    rutas.append({"c": o["camino"], "t": t, "o": o_i, "a": o_i == sel,
                                  "recta": bool(o.get("aprox"))})
        elif len(self.puntos) > 1:
            rutas.append({"c": [[p["lat"], p["lon"]] for p in self.puntos], "t": -1, "o": -1,
                          "a": True, "recta": True})
        puntos = [{"nombre": p["nombre"], "lat": p["lat"], "lon": p["lon"]} for p in self.puntos]
        args = ", ".join(json.dumps(x, ensure_ascii=False) for x in (puntos, rutas, encuadrar))
        self.mapa.page().runJavaScript(f"typeof dibujar === 'function' && dibujar({args});")
