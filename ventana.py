"""
Ventana principal de NaviGo, al estilo de Google Maps y Waze.

  * El mapa ocupa toda la ventana y encima flota un panel. En ventanas angostas el panel pasa
    abajo, como en el celular (diseño responsivo).
  * Mínimos clics: el origen viene del último viaje, al elegir el destino la ruta se calcula sola,
    el vehículo se recuerda y los viajes recientes se repiten con un clic.
  * Trazabilidad: cada viaje queda en el historial con el origen de cada dato ("Cómo se calculó").
"""

import json
import logging
from datetime import datetime

from PySide6.QtCore import QRect, QStringListModel, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QCompleter, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

import historial
import peajes
from calculadora_combustible import (
    CIUDADES, COMBUSTIBLES, RUTAS, VEHICULOS, consumo_por_100km, duracion, normalizar, num, pesos,
    resumen_viaje, tipo_por_velocidad,
)
from estilo import (
    AYUDA_RUTA, C, EMOJI_COMBUSTIBLE, EMOJI_RUTA, EMOJI_VEHICULO, EQUIPAJE, ESCALAS_LETRA, KG_POR_PASAJERO,
    NOMBRE_COMBUSTIBLE, NOMBRE_VEHICULO, UNIDAD_PLURAL, UNIDAD_TEXTO, Clicable, Ejecutor, estilo_escalado,
    etiqueta, insignia, limpiar_layout, sombra,
)
from mapa import PaginaMapa, Puente, html_mapa
from servicios import (
    CENTRO_INICIAL, CODIGOS_BENCINA, MARGEN_TIEMPO, buscar_direccion, calcular_rutas, guardar_ajustes,
    guardar_api_key, leer_ajustes, leer_api_key, nombre_de_lugar_google, nombre_de_lugar_osm,
    bencineras_en_ruta, distancia_legible, haversine_km, precio_cercano, rutas_aproximadas, sugerencias,
    sugerencias_en_memoria,
)

registro = logging.getLogger("calculadora")

FUENTE_BUSQUEDA = "búsqueda de direcciones (Photon, OpenStreetMap)"
FUENTE_CLIC = "clic en el mapa"
TIPOS_CAMINO = {"1": "ciudad", "2": "mixto", "3": "carretera"}


# ==========================================================================
# Piezas pequeñas
# ==========================================================================

def boton(texto, nombre=None, ayuda=None, accion=None):
    b = QPushButton(texto)
    if nombre:
        b.setObjectName(nombre)
    if ayuda:
        b.setToolTip(ayuda)
    b.setCursor(Qt.PointingHandCursor)
    if accion:
        b.clicked.connect(lambda _=False: accion())
    return b


def contador(spin, menos="Uno menos", mas="Uno más"):
    """[−] número [+] con botones grandes."""
    spin.setButtonSymbols(QSpinBox.NoButtons)
    spin.setAlignment(Qt.AlignCenter)
    spin.setObjectName("numero")
    spin.setFixedWidth(42)
    fila = QHBoxLayout()
    fila.setSpacing(4)
    fila.addWidget(boton("−", "contador", menos, lambda: spin.setValue(spin.value() - 1)))
    fila.addWidget(spin)
    fila.addWidget(boton("+", "contador", mas, lambda: spin.setValue(spin.value() + 1)))
    return fila


def segmentos(opciones, al_cambiar, defecto):
    """Selector segmentado (como en iOS): [Solo ida | Ida y vuelta]."""
    marco = QFrame(objectName="segmentos")
    fila = QHBoxLayout(marco)
    fila.setContentsMargins(3, 3, 3, 3)
    fila.setSpacing(2)
    grupo = QButtonGroup(marco)
    for clave, texto in opciones:
        b = boton(texto, "segmento")
        b.setCheckable(True)
        b.setChecked(clave == defecto)
        b.setProperty("clave", clave)
        grupo.addButton(b)
        fila.addWidget(b)
    grupo.buttonClicked.connect(lambda _b: al_cambiar())
    return marco, grupo


class Contenedor(QWidget):
    """Fondo de la ventana: avisa cuando cambia de tamaño para reacomodar el panel."""
    redimensionado = Signal()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.redimensionado.emit()


class CampoLugar(QLineEdit):
    """Campo de dirección con sugerencias mientras se escribe.

    1. Al instante: tus lugares, tus viajes anteriores, ciudades y búsquedas ya hechas (sin internet).
    2. Unos instantes después se suman los resultados de Photon (OpenStreetMap).
    Enter elige la primera sugerencia o, si no hay, busca la dirección.
    """
    elegido = Signal(object)   # dict del lugar
    vaciado = Signal()
    aviso = Signal(str)

    def __init__(self, texto_vacio, ejecutor, cerca_de, locales):
        super().__init__(objectName="campo")
        self.setPlaceholderText(texto_vacio)
        self.setClearButtonEnabled(True)
        self.ejecutor, self.cerca_de, self.locales = ejecutor, cerca_de, locales
        self.lugar = None
        self.sug, self.sug_lista, self.sug_texto = {}, [], ""
        self.modelo = QStringListModel(self)
        self.sugeridor = QCompleter(self.modelo, self)
        self.sugeridor.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.sugeridor.setMaxVisibleItems(8)
        self.sugeridor.popup().setObjectName("sugerencias")
        self.sugeridor.activated.connect(self._activado)
        self.setCompleter(self.sugeridor)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self._pedir)
        self.textEdited.connect(self._editado)
        self.returnPressed.connect(lambda: QTimer.singleShot(80, self._enter))

    def _mostrar(self, lista, texto):
        """Muestra la lista sin repetir lugares (mismo nombre o a menos de ~80 m)."""
        unicos = []
        for s in lista:
            if any(s["etiqueta"] == u["etiqueta"] or
                   (abs(s["lat"] - u["lat"]) < 0.0008 and abs(s["lon"] - u["lon"]) < 0.0008 and
                    normalizar(s["nombre"]).split(",")[0] == normalizar(u["nombre"]).split(",")[0])
                   for u in unicos):
                continue
            unicos.append(s)
        self.sug_lista, self.sug_texto = unicos[:8], texto
        self.sug = {s["etiqueta"]: s for s in self.sug_lista}
        self.modelo.setStringList(list(self.sug))
        if self.sug_lista and self.hasFocus():
            caja = self.parentWidget()  # la lista ocupa todo el ancho del recuadro de direcciones
            ancho = max(caja.width() - 40, self.width(), 340) if caja else max(self.width(), 340)
            self.sugeridor.complete(QRect(0, 0, ancho, self.height()))
        elif not self.sug_lista:
            self.sugeridor.popup().hide()

    def _editado(self, texto):
        if self.lugar is not None:   # al escribir encima, el lugar elegido deja de valer
            self.lugar = None
            self.vaciado.emit()
        texto = texto.strip()
        if not texto:
            self._mostrar([], "")
            return
        # Al instante, sin esperar a internet
        rapidas = self.locales(texto) + [dict(s, fuente=FUENTE_BUSQUEDA)
                                         for s in sugerencias_en_memoria(texto, self.cerca_de())]
        self._mostrar(rapidas, texto)
        if len(texto) >= 3:
            self.timer.start()

    def _pedir(self):
        texto = self.text().strip()
        if len(texto) < 3 or self.lugar:
            return

        def listo(resultado, error):
            if texto != self.text().strip() or self.lugar:
                return  # la persona siguió escribiendo
            remotas = [dict(s, fuente=FUENTE_BUSQUEDA) for s in resultado or []]
            self._mostrar(self.locales(texto) + remotas, texto)
        self.ejecutor.correr(sugerencias, listo, texto, self.cerca_de())

    def _activado(self, texto):
        texto = texto.data() if hasattr(texto, "data") else texto
        s = self.sug.get(texto)
        if s:
            lugar = {k: s[k] for k in ("nombre", "lat", "lon")}
            lugar["fuente"] = s.get("fuente", FUENTE_BUSQUEDA)
            QTimer.singleShot(0, lambda: self.fijar(lugar))

    def _enter(self):
        texto = self.text().strip()
        if self.lugar or not texto:
            return
        if texto in self.sug:
            return self._activado(texto)
        if self.sug_lista:
            return self._activado(self.sug_lista[0]["etiqueta"])

        def listo(resultado, error):
            if self.lugar or texto != self.text().strip():
                return
            if resultado:
                return self.fijar({**{k: resultado[0][k] for k in ("nombre", "lat", "lon")},
                                   "fuente": FUENTE_BUSQUEDA})
            clave = normalizar(texto)
            if clave in CIUDADES:  # sin internet: lista de ciudades incluida
                lat, lon = CIUDADES[clave]
                return self.fijar({"nombre": clave.title(), "lat": lat, "lon": lon,
                                   "fuente": "lista de ciudades incluida en la app"})
            self.aviso.emit("No pudimos buscar la dirección. Revisa tu conexión o toca el mapa." if error else
                            "No encontramos esa dirección. Prueba con calle, número y comuna, o toca el mapa.")
        self.ejecutor.correr(buscar_direccion, listo, texto, self.cerca_de())

    def fijar(self, lugar, emitir=True):
        self.lugar = lugar
        self.timer.stop()
        self.modelo.setStringList([])
        self.sugeridor.popup().hide()
        self.setText(lugar["nombre"] if lugar else "")
        self.setCursorPosition(0)
        if emitir:
            self.elegido.emit(lugar)


# ==========================================================================
# Ventana
# ==========================================================================

class Ventana(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NaviGo")
        self.resize(1360, 860)
        self.setMinimumSize(640, 520)

        # Estado
        self.api_key = leer_api_key()
        self.ajustes = leer_ajustes()
        self.lugares = [l for l in self.ajustes.get("lugares", []) if {"nombre", "lat", "lon"} <= set(l)]
        self.escala = self.ajustes.get("escala", 1.0) if self.ajustes.get("escala") in ESCALAS_LETRA else 1.0
        self.origen, self.destino, self.paradas = None, None, []
        self.version = 0
        self.opciones, self.eleccion, self.aprox = None, [], False
        self.precio_info = {}
        self.precio_manual = False
        self._poniendo_precio = False
        self._cargando = True
        self.salida_precio = None
        self.viaje_id = None
        self.registro_actual = None
        self.plegado = False
        self.mapa_vectorial = self.ajustes.get("mapa", "moderno") != "clasico"
        self.bencineras, self._llave_bencinas = [], None
        self.peaje_manual = None      # monto de peajes escrito por la persona para el viaje actual
        self._cache_peajes = {}
        self.ejecutor = Ejecutor()

        self.timer_calc = QTimer(self, singleShot=True, interval=400)
        self.timer_calc.timeout.connect(self.calcular)
        self.timer_guardar = QTimer(self, singleShot=True, interval=600)
        self.timer_guardar.timeout.connect(self._guardar_ajustes)
        self.timer_historial = QTimer(self, singleShot=True, interval=1500)
        self.timer_historial.timeout.connect(self._guardar_en_historial)
        self.timer_acomodar = QTimer(self, singleShot=True, interval=0)
        self.timer_acomodar.timeout.connect(self._acomodar)

        # Mapa a pantalla completa + panel flotante
        self.contenedor = Contenedor(objectName="contenedor")
        self.contenedor.redimensionado.connect(self._acomodar)
        self._crear_mapa()
        self.panel = QFrame(self.contenedor, objectName="panel")
        sombra(self.panel)
        lp = QVBoxLayout(self.panel)
        lp.setContentsMargins(0, 0, 0, 0)
        self.paginas = QStackedWidget()
        lp.addWidget(self.paginas)
        self.paginas.addWidget(self._pagina_principal())
        self.paginas.addWidget(self._pagina_historial())
        self.paginas.addWidget(self._pagina_detalle())
        self.setCentralWidget(self.contenedor)

        QShortcut(QKeySequence.Find, self, activated=lambda: self.campo_destino.setFocus())

        self._aplicar_ajustes_guardados()
        self._origen_inicial()
        self._refrescar_inicio()
        self._cargar_mapa()
        if self.escala != 1.0:
            QApplication.instance().setStyleSheet(estilo_escalado(self.escala))
        self._cargando = False
        self.actualizar_precio()
        self._puntos_cambiaron(encuadrar=True, calcular=False)
        QTimer.singleShot(0, self.campo_destino.setFocus)

    # =============================================================== mapa
    def _crear_mapa(self):
        self.mapa = QWebEngineView(self.contenedor)
        self.mapa.setPage(PaginaMapa(self.mapa))
        self.mapa.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        self.puente = Puente()
        self.puente.clic.connect(self.clic_en_mapa)
        self.puente.ruta.connect(self.elegir_ruta)
        self.puente.movido.connect(self.punto_movido)
        self.puente.fallo.connect(self._mapa_fallo)
        self.puente.error.connect(lambda m: QMessageBox.warning(self, "Google Maps", m))
        self.canal = QWebChannel(self.mapa.page())
        self.canal.registerObject("puente", self.puente)
        self.mapa.page().setWebChannel(self.canal)
        self.mapa.loadFinished.connect(lambda ok: (self._acomodar(), self._dibujar(encuadrar=True)))

    def _cargar_mapa(self):
        self.mapa.setHtml(html_mapa(self.api_key, self.mapa_vectorial), QUrl("https://localhost/"))

    def _mapa_fallo(self, motivo):
        """Si el mapa moderno no puede cargar (sin WebGL o sin conexión), se usa el clásico."""
        if self.mapa_vectorial and not self.api_key:
            registro.warning("Mapa moderno no disponible (%s): se usa el clásico", motivo)
            self.mapa_vectorial = False
            self._cargar_mapa()

    def alternar_tipo_mapa(self):
        self.mapa_vectorial = not self.mapa_vectorial
        self._cargar_mapa()
        self.btn_menu.setMenu(self._menu())
        self._guardar_ajustes()

    def _acomodar(self):
        """Diseño responsivo: panel flotante a la izquierda en ventanas anchas, abajo en las angostas."""
        w, h = self.contenedor.width(), self.contenedor.height()
        self.mapa.setGeometry(0, 0, w, h)
        ancho = min(round(392 * max(self.escala, 1.0)), w - 24)
        lateral = w >= ancho + 380
        if not lateral:
            ancho = w - 16
        pagina = self.paginas.currentWidget()
        contenido = pagina.widget() if isinstance(pagina, QScrollArea) else pagina
        lay = contenido.layout()
        natural = (lay.heightForWidth(ancho - 10) if lay.hasHeightForWidth() else lay.sizeHint().height()) + 6
        if lateral:
            alto = max(min(natural, h - 32), 120)
            self.panel.setGeometry(16, 16, ancho, alto)
            izq, abajo = 16 + ancho, 0
        else:
            tope = h - 140 if self.plegado or self.paginas.currentIndex() else max(int(h * 0.55), 260)
            alto = max(min(natural, tope, h - 100), 120)
            self.panel.setGeometry(8, h - alto - 8, ancho, alto)
            izq, abajo = 0, alto + 8
        self.panel.raise_()
        modo = "lateral" if lateral else "inferior"
        reencuadrar = modo != getattr(self, "_modo", modo)  # el panel cambió de lugar: la ruta no debe quedar tapada
        self._modo = modo
        self.mapa.page().runJavaScript(f"typeof margenes === 'function' && margenes({izq}, {abajo});"
                                       + (" typeof ajustar === 'function' && ajustar();" if reencuadrar else ""))

    def _reacomodar(self):
        self.timer_acomodar.start()
        QTimer.singleShot(60, self._acomodar)  # una segunda vez, cuando el texto ya se acomodó

    # ==================================================== página principal
    def _pagina_principal(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        contenido = QWidget(objectName="pagina")
        lay = QVBoxLayout(contenido)
        lay.setContentsMargins(16, 12, 14, 16)
        lay.setSpacing(12)

        # Cabecera
        cab = QHBoxLayout()
        cab.addWidget(etiqueta(f"Navi<span style='color:{C['acento']}'>Go</span>", "marca", ajustar=False, rica=True))
        cab.addStretch()
        cab.addWidget(boton("🕘", "icono", "Historial de viajes", self.abrir_historial))
        self.btn_menu = boton("⋯", "icono", "Más opciones")
        self.btn_menu.setMenu(self._menu())
        self.btn_menu.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
        cab.addWidget(self.btn_menu)
        self.btn_plegar = boton("▴", "icono", "Achicar el panel para ver más mapa", self.plegar)
        cab.addWidget(self.btn_plegar)
        lay.addLayout(cab)

        # Origen, paradas y destino
        self.campos = QFrame(objectName="campos")
        self.grilla_campos = QGridLayout(self.campos)
        self.grilla_campos.setContentsMargins(12, 4, 6, 8)
        self.grilla_campos.setHorizontalSpacing(8)
        self.grilla_campos.setVerticalSpacing(2)
        self.campo_origen = self._nuevo_campo("¿Desde dónde sales?")
        self.campo_destino = self._nuevo_campo("¿A dónde vas?")
        self.campos_paradas = []
        self._armar_campos()
        lay.addWidget(self.campos)
        fila = QHBoxLayout()
        fila.addWidget(boton("＋ Agregar parada", "enlace", "Agregar un punto intermedio", self.agregar_parada))
        fila.addStretch()
        fila.addWidget(etiqueta("o toca el mapa", "tenue", ajustar=False))
        lay.addLayout(fila)
        self.lbl_aviso_campo = etiqueta("", "error")
        self.lbl_aviso_campo.hide()
        lay.addWidget(self.lbl_aviso_campo)

        # Todo lo de abajo se oculta al achicar el panel
        self.cuerpo = QWidget()
        lc = QVBoxLayout(self.cuerpo)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.setSpacing(12)
        self.chip_vehiculo = boton("", "chip_vehiculo", "Cambiar vehículo, combustible, personas o precio",
                                   self.alternar_editor)
        lc.addWidget(self.chip_vehiculo)
        self.editor = self._editor_vehiculo()
        self.editor.hide()
        lc.addWidget(self.editor)
        self.lbl_estado = etiqueta("", "estado")
        self.lbl_estado.hide()
        lc.addWidget(self.lbl_estado)
        self.inicio = QWidget()
        self.lay_inicio = QVBoxLayout(self.inicio)
        self.lay_inicio.setContentsMargins(0, 0, 0, 0)
        self.lay_inicio.setSpacing(4)
        lc.addWidget(self.inicio)
        self.resultado = self._seccion_resultado()
        self.resultado.hide()
        lc.addWidget(self.resultado)
        self.lbl_servicio = etiqueta("", "tenue")
        lc.addWidget(self.lbl_servicio)
        lay.addWidget(self.cuerpo)
        lay.addStretch()
        scroll.setWidget(contenido)
        return scroll

    def _menu(self):
        menu = QMenu(self)
        for texto, accion in (("Letra más grande", lambda: self.cambiar_letra(1)),
                              ("Letra más chica", lambda: self.cambiar_letra(-1)),
                              (None, None),
                              ("Historial de viajes", self.abrir_historial),
                              ("Exportar historial a Excel (CSV)…", self.exportar_historial),
                              (None, None),
                              ("Usar mapa clásico" if self.mapa_vectorial else "Usar mapa moderno (3D)",
                               self.alternar_tipo_mapa),
                              ("Usar Google Maps (API key)…", self.configurar_api_key)):
            if texto is None:
                menu.addSeparator()
            else:
                a = QAction(texto, self)
                a.triggered.connect(accion)
                menu.addAction(a)
        return menu

    def _nuevo_campo(self, texto_vacio):
        campo = CampoLugar(texto_vacio, self.ejecutor, self._cerca_de, self._sugerencias_locales)
        campo.elegido.connect(lambda lugar, c=campo: self._lugar_elegido(c, lugar))
        campo.vaciado.connect(lambda c=campo: self._lugar_elegido(c, None))
        campo.aviso.connect(self._mostrar_aviso_campo)
        return campo

    def _armar_campos(self):
        """Filas: ● origen / ○ paradas / 📍 destino, con ⇅ para invertir y ☆ para guardar."""
        g = self.grilla_campos
        while g.count():
            item = g.takeAt(0)
            if item.widget() and not isinstance(item.widget(), CampoLugar):
                item.widget().deleteLater()
            elif item.widget():
                item.widget().setParent(None)
        filas = ([("●", "icono_origen", self.campo_origen, None)] +
                 [("○", "icono_parada", c, i) for i, c in enumerate(self.campos_paradas)] +
                 [("●", "icono_destino", self.campo_destino, None)])
        for r, (simbolo, nombre, campo, i_parada) in enumerate(filas):
            g.addWidget(etiqueta(simbolo, nombre, ajustar=False), r, 0)
            g.addWidget(campo, r, 1)
            if i_parada is not None:
                g.addWidget(boton("✕", "icono", "Quitar esta parada",
                                  lambda k=i_parada: self.quitar_parada(k)), r, 2)
            else:
                estrella = boton("☆", "icono", "Guardar en mis lugares", lambda c=campo: self.guardar_lugar(c))
                g.addWidget(estrella, r, 2)
        g.addWidget(boton("⇅", "icono", "Invertir origen y destino", self.invertir), 0, 3, len(filas), 1)
        self._actualizar_estrellas()

    def _actualizar_estrellas(self):
        g = self.grilla_campos
        for r in range(g.rowCount()):
            campo = g.itemAtPosition(r, 1)
            boton_r = g.itemAtPosition(r, 2)
            if campo and boton_r and isinstance(campo.widget(), CampoLugar) and boton_r.widget().text() in "☆★":
                lugar = campo.widget().lugar
                guardado = bool(lugar) and self._es_lugar_guardado(lugar)
                boton_r.widget().setText("★" if guardado else "☆")
                boton_r.widget().setEnabled(bool(lugar) and not guardado)
                boton_r.widget().setToolTip("Ya está en tus lugares" if guardado else "Guardar en mis lugares")

    def _editor_vehiculo(self):
        marco = QFrame(objectName="tarjeta")
        lay = QVBoxLayout(marco)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)

        lay.addWidget(etiqueta("VEHÍCULO", "seccion"))
        w, self.g_vehiculo = self._grupo_opciones(
            [(k, f"{EMOJI_VEHICULO[k]}\n{NOMBRE_VEHICULO[k]}", f"{v[0]}: gasta cerca de {v[1]} L cada 100 km")
             for k, v in VEHICULOS.items()], 4, self._ajustes_cambiaron, "3")
        lay.addWidget(w)
        lay.addWidget(etiqueta("COMBUSTIBLE", "seccion"))
        w, self.g_combustible = self._grupo_opciones(
            [(k, f"{EMOJI_COMBUSTIBLE[k]}\n{NOMBRE_COMBUSTIBLE[k]}", c["nombre"]) for k, c in COMBUSTIBLES.items()],
            4, self._al_cambiar_combustible, "1")
        lay.addWidget(w)

        fila = QGridLayout()
        fila.setHorizontalSpacing(14)
        fila.addWidget(etiqueta("PERSONAS EN EL AUTO", "seccion"), 0, 0)
        fila.addWidget(etiqueta("AIRE ACONDICIONADO", "seccion"), 0, 1)
        self.sp_personas = QSpinBox(minimum=1, maximum=60, value=1)
        fila.addLayout(contador(self.sp_personas, "Una persona menos", "Una persona más"), 1, 0, Qt.AlignLeft)
        w, self.g_aire = segmentos([("no", "No"), ("si", "Sí")], self._ajustes_cambiaron, "no")
        fila.addWidget(w, 1, 1)
        lay.addLayout(fila)

        self.lbl_precio = etiqueta("PRECIO POR LITRO", "seccion")
        lay.addWidget(self.lbl_precio)
        fila = QHBoxLayout()
        self.sp_precio = QDoubleSpinBox(decimals=0, maximum=100000, singleStep=10, prefix="$ ")
        self.sp_precio.setButtonSymbols(QDoubleSpinBox.NoButtons)
        fila.addWidget(self.sp_precio, 1)
        self.btn_precio_hoy = boton("↻ Precio de hoy", "secundario",
                                    "Usar el promedio de hoy de las bencineras cercanas al origen",
                                    lambda: self.actualizar_precio(forzar=True))
        fila.addWidget(self.btn_precio_hoy)
        lay.addLayout(fila)
        self.lbl_fuente_precio = etiqueta("", "ayuda")
        lay.addWidget(self.lbl_fuente_precio)

        self.btn_mas = boton("Más opciones ▸", "enlace", None, self._alternar_mas)
        lay.addWidget(self.btn_mas)
        self.mas = QWidget()
        lm = QVBoxLayout(self.mas)
        lm.setContentsMargins(0, 0, 0, 0)
        lm.setSpacing(8)
        lm.addWidget(etiqueta("TIPO DE CAMINO", "seccion"))
        w, self.g_ruta = self._grupo_opciones(
            [("auto", "🤖 Automático", "Lo detectamos con la velocidad de cada tramo de la ruta")] +
            [(k, f"{EMOJI_RUTA[k]} {n}", AYUDA_RUTA[k]) for k, (n, _) in RUTAS.items()],
            4, self._ajustes_cambiaron, "auto", alto=40)
        lm.addWidget(w)
        fila = QGridLayout()
        fila.setHorizontalSpacing(14)
        fila.addWidget(etiqueta("EQUIPAJE", "seccion"), 0, 0)
        self.lbl_propio = etiqueta("CONSUMO REAL (L/100 KM)", "seccion")
        fila.addWidget(self.lbl_propio, 0, 1)
        self.cb_equipaje = QComboBox()
        for texto, kg in EQUIPAJE:
            self.cb_equipaje.addItem(texto, kg)
        fila.addWidget(self.cb_equipaje, 1, 0)
        self.sp_propio = QDoubleSpinBox(decimals=1, maximum=200, singleStep=0.5)
        self.sp_propio.setSpecialValueText("No lo sé")
        self.sp_propio.setButtonSymbols(QDoubleSpinBox.NoButtons)
        fila.addWidget(self.sp_propio, 1, 1)
        lm.addLayout(fila)
        lm.addWidget(etiqueta("HORARIO PARA PEAJES Y TAG", "seccion"))
        self.cb_horario = QComboBox()
        for clave, texto in (("auto", "Según la hora actual"), ("normal", "Fuera de punta"),
                             ("punta", "Hora punta"), ("saturacion", "Saturación (el más caro)")):
            self.cb_horario.addItem(texto, clave)
        lm.addWidget(self.cb_horario)
        self.lbl_estimado = etiqueta("", "ayuda")
        lm.addWidget(self.lbl_estimado)
        self.mas.hide()
        lay.addWidget(self.mas)
        lay.addWidget(boton("Listo", "principal", None, self.alternar_editor))

        for señal in (self.sp_personas.valueChanged, self.cb_equipaje.currentIndexChanged,
                      self.sp_precio.valueChanged, self.sp_propio.valueChanged,
                      self.cb_horario.currentIndexChanged):
            señal.connect(self._ajustes_cambiaron)
        self.sp_precio.valueChanged.connect(self._precio_editado)
        return marco

    def _grupo_opciones(self, items, columnas, al_cambiar, defecto, alto=52):
        contenedor = QWidget()
        grid = QGridLayout(contenedor)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        grupo = QButtonGroup(contenedor)
        for i, (clave, texto, ayuda) in enumerate(items):
            b = boton(texto, "opcion", ayuda)
            b.setCheckable(True)
            b.setMinimumHeight(alto)
            b.setProperty("clave", clave)
            b.setChecked(clave == defecto)
            grupo.addButton(b)
            grid.addWidget(b, i // columnas, i % columnas)
        grupo.buttonClicked.connect(lambda _b: al_cambiar())
        return contenedor, grupo

    def _seccion_resultado(self):
        sec = QWidget()
        lay = QVBoxLayout(sec)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        tarjeta = QFrame(objectName="resumen")
        lt = QVBoxLayout(tarjeta)
        lt.setContentsMargins(16, 14, 16, 14)
        lt.setSpacing(10)
        fila = QHBoxLayout()
        fila.setSpacing(10)
        icono = etiqueta("$", "total_icono", ajustar=False)
        icono.setAlignment(Qt.AlignCenter)
        fila.addWidget(icono, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.lbl_total = etiqueta("—", "total", ajustar=False)
        self.lbl_cifras = etiqueta("", "cifras")
        col.addWidget(self.lbl_total)
        col.addWidget(self.lbl_cifras)
        fila.addLayout(col, 1)
        lt.addLayout(fila)

        w, self.g_viaje = segmentos([("ida", "Solo ida"), ("vuelta", "Ida y vuelta")], self._ajustes_cambiaron, "ida")
        lt.addWidget(w)
        fila = QHBoxLayout()
        fila.addWidget(etiqueta("👥 Dividir entre", None, ajustar=False))
        self.sp_dividir = QSpinBox(minimum=1, maximum=60, value=1)
        fila.addLayout(contador(self.sp_dividir, "Una persona menos", "Una persona más"))
        fila.addStretch()
        self.lbl_por_persona = etiqueta("", "por_persona", ajustar=False, rica=True)
        fila.addWidget(self.lbl_por_persona)
        lt.addLayout(fila)
        self.sp_dividir.valueChanged.connect(self._ajustes_cambiaron)
        self.sp_personas.valueChanged.connect(self.sp_dividir.setValue)

        self.lbl_peaje = etiqueta("", "aviso", rica=True)
        self.lbl_peaje.hide()
        lt.addWidget(self.lbl_peaje)
        self.btn_peaje = boton("✏️ Corregir el monto de peajes", "enlace",
                               "Si sabes cuánto pagas (por ejemplo, por tu cuenta del TAG), escríbelo",
                               self.editar_peajes)
        self.btn_peaje.hide()
        lt.addWidget(self.btn_peaje)
        self.lbl_aviso = etiqueta("", "aviso")
        self.lbl_aviso.hide()
        lt.addWidget(self.lbl_aviso)
        self.lbl_bencina = etiqueta("", "ayuda", rica=True)
        self.lbl_bencina.hide()
        lt.addWidget(self.lbl_bencina)

        fila = QHBoxLayout()
        fila.addWidget(boton("📋 Copiar resumen", "principal", "Para pegarlo en WhatsApp o un correo",
                             self.copiar_resumen), 1)
        self.btn_traza = boton("ⓘ Cómo se calculó", "secundario", "Ver de dónde sale cada dato",
                               self.alternar_traza)
        fila.addWidget(self.btn_traza)
        lt.addLayout(fila)
        self.lbl_copiado = etiqueta("", "ayuda")
        self.lbl_copiado.hide()
        lt.addWidget(self.lbl_copiado)
        self.lbl_traza = etiqueta("", "traza", rica=True)
        self.lbl_traza.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_traza.hide()
        lt.addWidget(self.lbl_traza)
        lay.addWidget(tarjeta)

        self.lista_rutas = QVBoxLayout()
        self.lista_rutas.setSpacing(8)
        lay.addLayout(self.lista_rutas)
        return sec

    # ======================================================= historial
    def _cabecera(self, titulo, volver, extra=None):
        fila = QHBoxLayout()
        fila.addWidget(boton("←", "icono", "Volver", volver))
        lbl = etiqueta(titulo, "titulo_pagina")
        fila.addWidget(lbl, 1)
        if extra:
            fila.addWidget(extra)
        return fila, lbl

    def _pagina_con_scroll(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        contenido = QWidget(objectName="pagina")
        lay = QVBoxLayout(contenido)
        lay.setContentsMargins(16, 12, 14, 16)
        lay.setSpacing(10)
        scroll.setWidget(contenido)
        return scroll, lay

    def _pagina_historial(self):
        scroll, lay = self._pagina_con_scroll()
        menu = QMenu(self)
        for texto, accion in (("Exportar a Excel (CSV)…", self.exportar_historial),
                              ("Borrar todo el historial…", self.borrar_historial)):
            a = QAction(texto, self)
            a.triggered.connect(accion)
            menu.addAction(a)
        mas = boton("⋯", "icono", "Exportar o borrar")
        mas.setMenu(menu)
        mas.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
        cab, _ = self._cabecera("Historial de viajes", self.volver_principal, mas)
        lay.addLayout(cab)
        lay.addWidget(etiqueta("Cada viaje guarda de dónde salió cada dato: lugares, rutas, precio y consumo.",
                               "ayuda"))
        self.lista_historial = QVBoxLayout()
        self.lista_historial.setSpacing(8)
        lay.addLayout(self.lista_historial)
        lay.addStretch()
        return scroll

    def _pagina_detalle(self):
        scroll, lay = self._pagina_con_scroll()
        cab, self.lbl_detalle_titulo = self._cabecera("", lambda: self.abrir_historial())
        lay.addLayout(cab)
        self.lbl_detalle_resumen = etiqueta("", "ayuda")
        lay.addWidget(self.lbl_detalle_resumen)
        self.lbl_detalle_traza = etiqueta("", "traza", rica=True)
        self.lbl_detalle_traza.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_detalle_traza)
        fila = QHBoxLayout()
        fila.addWidget(boton("↻ Repetir viaje", "principal", "Calcularlo de nuevo con los precios de hoy",
                             self.repetir_viaje), 1)
        fila.addWidget(boton("📋 Copiar detalle", "secundario", None, self.copiar_detalle))
        lay.addLayout(fila)
        lay.addWidget(boton("Borrar este viaje del historial", "enlace", None, self.borrar_viaje_actual))
        lay.addStretch()
        return scroll

    def abrir_historial(self):
        limpiar_layout(self.lista_historial)
        viajes = historial.leer_historial()
        if not viajes:
            self.lista_historial.addWidget(etiqueta("Todavía no hay viajes. Cuando calcules uno, aparecerá aquí.",
                                                    "vacio"))
        for reg in viajes:
            tarjeta = Clicable(objectName="viaje")
            tarjeta.setCursor(Qt.PointingHandCursor)
            tarjeta.clic.connect(lambda r=reg: self.abrir_detalle(r))
            lt = QGridLayout(tarjeta)
            lt.setContentsMargins(12, 10, 12, 10)
            lt.setVerticalSpacing(2)
            lt.addWidget(etiqueta(historial.titulo_viaje(reg), "viaje_titulo"), 0, 0)
            costo = etiqueta(pesos(reg.get("totales", {}).get("costo", 0)), "viaje_costo", ajustar=False)
            lt.addWidget(costo, 0, 1, Qt.AlignRight)
            t = reg.get("totales", {})
            detalle = f"{historial.fecha_legible(reg.get('fecha'))} · {num(t.get('km', 0), 1)} km"
            if t.get("segundos"):
                detalle += f" · {duracion(t['segundos'])}"
            lt.addWidget(etiqueta(detalle, "ayuda"), 1, 0, 1, 2)
            self.lista_historial.addWidget(tarjeta)
        self.paginas.setCurrentIndex(1)
        self._reacomodar()

    def abrir_detalle(self, reg):
        self.reg_detalle = reg
        self.lbl_detalle_titulo.setText(historial.titulo_viaje(reg))
        self.lbl_detalle_resumen.setText(historial.resumen_corto(reg))
        self.lbl_detalle_traza.setText(self._html_traza(reg))
        self.paginas.setCurrentIndex(2)
        self._reacomodar()

    def volver_principal(self):
        self.paginas.setCurrentIndex(0)
        self._refrescar_inicio()
        self._reacomodar()

    def repetir_viaje(self, reg=None):
        reg = reg or self.reg_detalle
        puntos = [dict(p) for p in reg.get("puntos", [])]
        if len(puntos) < 2:
            return
        c = reg.get("condiciones", {})
        self._cargando = True
        self._marcar(self.g_vehiculo, reg.get("vehiculo", {}).get("clave"))
        if reg.get("combustible", {}).get("clave") != self._clave(self.g_combustible):
            self._marcar(self.g_combustible, reg.get("combustible", {}).get("clave"))
            self._al_cambiar_combustible()
        self.sp_personas.setValue(int(c.get("personas", 1)))
        self._marcar(self.g_aire, "si" if c.get("aire") else "no")
        self._marcar(self.g_viaje, "vuelta" if c.get("ida_y_vuelta") else "ida")
        self._cargando = False
        self.origen, self.destino, self.paradas = puntos[0], puntos[-1], puntos[1:-1]
        self.campos_paradas = [self._nuevo_campo("Parada") for _ in self.paradas]
        self._armar_campos()
        self.campo_origen.fijar(self.origen, emitir=False)
        self.campo_destino.fijar(self.destino, emitir=False)
        for campo, p in zip(self.campos_paradas, self.paradas):
            campo.fijar(p, emitir=False)
        self.volver_principal()
        self._actualizar_chip()
        self._puntos_cambiaron(encuadrar=True)

    def borrar_viaje_actual(self):
        r = QMessageBox.question(self, "Borrar viaje", "¿Borrar este viaje del historial? No se puede deshacer.")
        if r == QMessageBox.Yes:
            historial.borrar_viaje(self.reg_detalle["id"])
            self.abrir_historial()

    def borrar_historial(self):
        r = QMessageBox.question(self, "Borrar historial",
                                 "¿Borrar todos los viajes del historial? No se puede deshacer.")
        if r == QMessageBox.Yes:
            historial.borrar_todo()
            self.abrir_historial()

    def exportar_historial(self):
        viajes = historial.leer_historial()
        if not viajes:
            QMessageBox.information(self, "Exportar", "Todavía no hay viajes en el historial.")
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar historial", "historial_de_viajes.csv",
                                              "Planilla CSV (*.csv)")
        if ruta:
            historial.exportar_csv(viajes, ruta)
            QMessageBox.information(self, "Exportar", f"Listo: se guardaron {len(viajes)} viajes.\n"
                                                      "Puedes abrir el archivo con Excel o Numbers.")

    def copiar_detalle(self):
        lineas = [historial.titulo_viaje(self.reg_detalle)] + \
                 [f"{i} {t}" for i, t in historial.texto_trazabilidad(self.reg_detalle)]
        QApplication.clipboard().setText("\n".join(lineas))

    @staticmethod
    def _html_traza(reg):
        return "<br>".join(f"{icono}&nbsp; {texto}" for icono, texto in historial.texto_trazabilidad(reg))

    # ===================================================== ajustes guardados
    def _clave(self, grupo):
        b = grupo.checkedButton()
        return b.property("clave") if b else None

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
        self.sp_personas.setValue(int(a.get("personas", a.get("pasajeros", 0) + 1) or 1))
        self.cb_equipaje.setCurrentIndex(min(max(int(a.get("equipaje", 0) or 0), 0), self.cb_equipaje.count() - 1))
        self.sp_propio.setValue(float(a.get("propio", 0) or 0))
        self.cb_horario.setCurrentIndex(max(self.cb_horario.findData(a.get("horario", "auto")), 0))
        self._al_cambiar_combustible()
        if a.get("precio_manual") and a.get("precio"):
            self._poner_precio(float(a["precio"]))
            self._marcar_precio_manual()
        self._actualizar_chip()

    def _guardar_ajustes(self):
        if self._cargando:
            return
        guardar_ajustes({
            "vehiculo": self._clave(self.g_vehiculo), "combustible": self._clave(self.g_combustible),
            "ruta": self._clave(self.g_ruta), "aire": self._clave(self.g_aire), "viaje": self._clave(self.g_viaje),
            "personas": self.sp_personas.value(), "equipaje": self.cb_equipaje.currentIndex(),
            "propio": self.sp_propio.value(), "precio": self.sp_precio.value(), "precio_manual": self.precio_manual,
            "escala": self.escala, "lugares": self.lugares,
            "mapa": "moderno" if self.mapa_vectorial else "clasico",
            "horario": self.cb_horario.currentData(),
        })

    def _origen_inicial(self):
        """El origen parte relleno: el del último viaje o, si no hay, tu lugar "Casa"."""
        viajes = historial.leer_historial()
        lugar = None
        if viajes and viajes[0].get("puntos"):
            lugar = dict(viajes[0]["puntos"][0], fuente="tu último viaje")
        else:
            casa = next((l for l in self.lugares if normalizar(l["nombre"]) == "casa"), None)
            if casa:
                lugar = dict(casa, fuente="mis lugares")
        if lugar:
            self.origen = lugar
            self.campo_origen.fijar(lugar, emitir=False)

    def closeEvent(self, evento):
        self._guardar_ajustes()
        if self.timer_historial.isActive():
            self._guardar_en_historial()
        super().closeEvent(evento)

    def cambiar_letra(self, delta):
        i = ESCALAS_LETRA.index(self.escala) if self.escala in ESCALAS_LETRA else 1
        self.escala = ESCALAS_LETRA[min(max(i + delta, 0), len(ESCALAS_LETRA) - 1)]
        QApplication.instance().setStyleSheet(estilo_escalado(self.escala))
        self._reacomodar()
        self.timer_guardar.start()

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

    # ========================================================== vehículo
    def alternar_editor(self):
        self.editor.setVisible(not self.editor.isVisible())
        self._actualizar_chip()
        self._reacomodar()

    def _alternar_mas(self):
        self.mas.setVisible(not self.mas.isVisible())
        self.btn_mas.setText("Menos opciones ▾" if self.mas.isVisible() else "Más opciones ▸")
        self._reacomodar()

    def plegar(self):
        self.plegado = not self.plegado
        self.cuerpo.setVisible(not self.plegado)
        self.btn_plegar.setText("▾" if self.plegado else "▴")
        self.btn_plegar.setToolTip("Mostrar el panel completo" if self.plegado else "Achicar el panel para ver más mapa")
        self._reacomodar()

    def _actualizar_chip(self):
        v, c = self._clave(self.g_vehiculo), self._clave(self.g_combustible)
        u = COMBUSTIBLES[c]["unidad"]
        flecha = "▴" if self.editor.isVisible() else "▾"
        personas = self.sp_personas.value()
        self.chip_vehiculo.setText(f"{EMOJI_VEHICULO[v]} {NOMBRE_VEHICULO[v]}  ·  {NOMBRE_COMBUSTIBLE[c]}  ·  "
                                   f"{pesos(self.sp_precio.value())}/{UNIDAD_TEXTO[u] if u != 'L' else 'L'}  ·  "
                                   f"👥 {personas}    {flecha}")

    def _combustible(self):
        c = dict(COMBUSTIBLES[self._clave(self.g_combustible)])
        c["precio"] = self.sp_precio.value()
        return c

    def _carga(self):
        return (self.sp_personas.value() - 1) * KG_POR_PASAJERO + self.cb_equipaje.currentData()

    def _tipo_ruta(self, opcion=None):
        clave = self._clave(self.g_ruta)
        if clave != "auto":
            return clave
        return tipo_por_velocidad(opcion) if opcion else "2"

    def _consumo_estimado(self, tipo=None):
        return consumo_por_100km(VEHICULOS[self._clave(self.g_vehiculo)][1], self._combustible(),
                                 RUTAS[tipo or self._tipo_ruta()][1], self._carga(), self._clave(self.g_aire) == "si")

    def _consumo(self, opcion=None):
        propio = self.sp_propio.value()
        return propio if propio > 0 else self._consumo_estimado(self._tipo_ruta(opcion))

    def _al_cambiar_combustible(self):
        c = COMBUSTIBLES[self._clave(self.g_combustible)]
        u = c["unidad"]
        self.precio_manual = False
        self._poner_precio(c["precio"])
        self.precio_info = {"valor": c["precio"], "fuente": "precio de referencia de la app",
                            "detalle": "", "consultado": None}
        self.sp_precio.setSuffix(f" por {UNIDAD_TEXTO[u]}")
        self.lbl_precio.setText(f"PRECIO POR {UNIDAD_TEXTO[u].upper()}")
        self.lbl_propio.setText(f"CONSUMO REAL ({u}/100 KM)")
        if not self._cargando:
            self.actualizar_precio()
        self._ajustes_cambiaron()

    def _ajustes_cambiaron(self):
        u = COMBUSTIBLES[self._clave(self.g_combustible)]["unidad"]
        self.lbl_estimado.setText(f"Estimamos {num(self._consumo_estimado(), 1)} {UNIDAD_PLURAL[u]} cada 100 km "
                                  "en camino mixto (en el resultado se ajusta a cada tramo).")
        self._actualizar_chip()
        if self.opciones:
            self._mostrar_resultado()
            self.timer_historial.start()
        self.timer_guardar.start()

    # ======================================================= precio de hoy
    def _poner_precio(self, valor):
        self._poniendo_precio = True
        self.sp_precio.setValue(valor)
        self._poniendo_precio = False

    def _marcar_precio_manual(self):
        self.precio_manual = True
        self.precio_info = {"valor": self.sp_precio.value(), "fuente": "precio escrito por ti",
                            "detalle": "", "consultado": None}
        self.lbl_fuente_precio.setText("✏️ Estás usando un precio que escribiste tú.")
        self.btn_precio_hoy.setVisible(self._clave(self.g_combustible) in CODIGOS_BENCINA)

    def _precio_editado(self):
        if not self._poniendo_precio and not self._cargando:
            self._marcar_precio_manual()

    def actualizar_precio(self, forzar=False):
        """Precio promedio de hoy de las 10 bencineras más cercanas al origen (Bencina en Línea, CNE)."""
        if self.precio_manual and not forzar:
            return
        clave = self._clave(self.g_combustible)
        if clave not in CODIGOS_BENCINA:
            self.lbl_fuente_precio.setText("Escribe cuánto pagas por kWh (en tu cuenta de la luz o en el cargador).")
            self.btn_precio_hoy.setVisible(False)
            return
        lat, lon = (self.origen["lat"], self.origen["lon"]) if self.origen else CENTRO_INICIAL
        lugar = self.origen["nombre"].split(",")[0] if self.origen else "Santiago centro"
        self.salida_precio = (lat, lon)
        self.lbl_fuente_precio.setText("Buscando el precio de hoy en las bencineras cercanas…")

        def listo(resultado, error):
            if self._clave(self.g_combustible) != clave or (self.precio_manual and not forzar):
                return
            if error or not resultado:
                self.lbl_fuente_precio.setText("No pudimos obtener el precio de hoy: usamos uno de referencia.")
                self.btn_precio_hoy.setVisible(True)
                return
            self.precio_manual = False
            self._poner_precio(resultado["precio"])
            consultado = (datetime.fromtimestamp(resultado["datos_de"]).replace(microsecond=0).isoformat()
                          if resultado.get("datos_de") else None)
            self.precio_info = {
                "valor": resultado["precio"], "fuente": resultado.get("fuente", "Bencina en Línea"),
                "detalle": (f"promedio de {resultado['estaciones']} bencineras a menos de "
                            f"{num(resultado['distancia_km'], 1)} km de {lugar}"),
                "consultado": consultado,
            }
            self.lbl_fuente_precio.setText(f"📍 Promedio de hoy en {resultado['estaciones']} bencineras cerca de "
                                           f"{lugar} (Bencina en Línea, CNE).")
            self.btn_precio_hoy.setVisible(False)
            registro.info("Precio %s: %s (%s)", clave, resultado["precio"], self.precio_info["detalle"])
            self._ajustes_cambiaron()
        self.ejecutor.correr(precio_cercano, listo, clave, lat, lon)

    # ============================================================ lugares
    def _cerca_de(self):
        p = self.origen or self.destino
        return (p["lat"], p["lon"]) if p else CENTRO_INICIAL

    def _sugerencias_locales(self, texto):
        """Sugerencias que no necesitan internet: mis lugares, viajes anteriores y ciudades de Chile."""
        palabras = normalizar(texto).split()
        if not palabras:
            return []
        cerca = self._cerca_de()
        calza = lambda nombre: all(p in normalizar(nombre) for p in palabras)  # noqa: E731

        def armar(icono, nombre, lat, lon, fuente):  # el ícono dice de dónde viene: ⭐ mis lugares, 🕘 viaje anterior
            km = haversine_km(cerca, (lat, lon))
            return {"etiqueta": f"{icono}  {nombre} · {distancia_legible(km)}",
                    "nombre": nombre, "lat": lat, "lon": lon, "fuente": fuente}
        resultado = [armar("⭐", l["nombre"], l["lat"], l["lon"], "mis lugares")
                     for l in self.lugares if calza(l["nombre"])]
        vistos = set()
        for reg in historial.leer_historial()[:40]:
            for p in reg.get("puntos", []):
                clave = normalizar(p.get("nombre", ""))
                if clave and clave not in vistos and calza(p["nombre"]):
                    vistos.add(clave)
                    resultado.append(armar("🕘", p["nombre"], p["lat"], p["lon"], "un viaje anterior"))
        for clave, (lat, lon) in CIUDADES.items():
            if len(palabras[0]) >= 3 and calza(clave):
                resultado.append(armar("🏙️", clave.title(), lat, lon, "lista de ciudades de la app"))
        return resultado[:4]

    def _mostrar_aviso_campo(self, texto):
        self.lbl_aviso_campo.setText(texto)
        self.lbl_aviso_campo.setVisible(bool(texto))
        self._reacomodar()

    def _lugar_elegido(self, campo, lugar):
        self._mostrar_aviso_campo("")
        if campo is self.campo_origen:
            self.origen = lugar
        elif campo is self.campo_destino:
            self.destino = lugar
        elif campo in self.campos_paradas:
            self.paradas[self.campos_paradas.index(campo)] = lugar
        self._actualizar_estrellas()
        self._puntos_cambiaron(encuadrar=lugar is not None)
        if lugar and campo is self.campo_origen and not self.destino:
            self.campo_destino.setFocus()

    def clic_en_mapa(self, lat, lon):
        """Un clic completa el primer campo vacío (origen, parada o destino); si todos están llenos, cambia el destino."""
        lugar = {"nombre": "📍 Punto en el mapa", "lat": lat, "lon": lon, "fuente": FUENTE_CLIC}
        if self.origen is None:
            campo = self.campo_origen
        else:
            vacia = next((c for c, p in zip(self.campos_paradas, self.paradas) if p is None), None)
            campo = vacia or self.campo_destino
        campo.fijar(lugar, emitir=True)

        def listo(nombre, error):
            if nombre and campo.lugar is lugar:
                lugar["nombre"] = nombre
                lugar["fuente"] = f"{FUENTE_CLIC} (nombre: {'Google' if self.api_key else 'Nominatim, OpenStreetMap'})"
                campo.setText(nombre)
                campo.setCursorPosition(0)
                if self.opciones:
                    self._mostrar_resultado()
        if self.api_key:
            self.ejecutor.correr(nombre_de_lugar_google, listo, lat, lon, self.api_key)
        else:
            self.ejecutor.correr(nombre_de_lugar_osm, listo, lat, lon)

    def invertir(self):
        self.origen, self.destino = self.destino, self.origen
        self.paradas.reverse()
        self.campo_origen.fijar(self.origen, emitir=False)
        self.campo_destino.fijar(self.destino, emitir=False)
        for campo, p in zip(self.campos_paradas, self.paradas):
            campo.fijar(p, emitir=False)
        self._actualizar_estrellas()
        self._puntos_cambiaron(encuadrar=True)

    def agregar_parada(self):
        if len(self.paradas) >= 8:
            return
        campo = self._nuevo_campo(f"Parada {len(self.paradas) + 1}")
        self.campos_paradas.append(campo)
        self.paradas.append(None)
        self._armar_campos()
        campo.setFocus()
        self._reacomodar()

    def quitar_parada(self, i):
        campo = self.campos_paradas.pop(i)
        del self.paradas[i]
        campo.deleteLater()
        self._armar_campos()
        self._puntos_cambiaron()
        self._reacomodar()

    def _es_lugar_guardado(self, lugar):
        return any(abs(l["lat"] - lugar["lat"]) < 1e-5 and abs(l["lon"] - lugar["lon"]) < 1e-5 for l in self.lugares)

    def guardar_lugar(self, campo):
        lugar = campo.lugar
        if not lugar or self._es_lugar_guardado(lugar):
            return
        nombre, ok = QInputDialog.getText(
            self, "Guardar en mis lugares", "¿Con qué nombre lo guardas? (por ejemplo: Casa, Trabajo)",
            QLineEdit.Normal, lugar["nombre"].replace("📍 ", "").split(",")[0])
        if ok and nombre.strip():
            self.lugares.append({"nombre": nombre.strip(), "lat": lugar["lat"], "lon": lugar["lon"]})
            self._actualizar_estrellas()
            self._refrescar_inicio()
            self._guardar_ajustes()

    def _usar_lugar(self, lugar):
        """Un clic en un lugar guardado: va al origen si está vacío; si no, al destino."""
        campo = self.campo_origen if self.origen is None else self.campo_destino
        campo.fijar(dict(lugar, fuente="mis lugares"))

    def quitar_lugar(self, lugar):
        r = QMessageBox.question(self, "Quitar lugar", f"¿Quitar «{lugar['nombre']}» de tus lugares?")
        if r == QMessageBox.Yes:
            self.lugares.remove(lugar)
            self._actualizar_estrellas()
            self._refrescar_inicio()
            self._guardar_ajustes()

    def _refrescar_inicio(self):
        """Pantalla inicial: viajes recientes y lugares guardados (un clic para usarlos)."""
        limpiar_layout(self.lay_inicio)
        recientes, vistos = [], set()
        for reg in historial.leer_historial():
            titulo = historial.titulo_viaje(reg)
            if titulo not in vistos and len(reg.get("puntos", [])) >= 2:
                vistos.add(titulo)
                recientes.append(reg)
            if len(recientes) == 4:
                break
        if recientes:
            self.lay_inicio.addWidget(etiqueta("RECIENTES", "seccion"))
            for reg in recientes:
                texto = f"🕘  {historial.titulo_viaje(reg)}    {pesos(reg.get('totales', {}).get('costo', 0))}"
                self.lay_inicio.addWidget(boton(texto, "fila", "Repetir este viaje con los precios de hoy",
                                                lambda r=reg: self.repetir_viaje(r)))
        if self.lugares:
            self.lay_inicio.addSpacing(6)
            self.lay_inicio.addWidget(etiqueta("MIS LUGARES", "seccion"))
            grilla = QGridLayout()
            grilla.setSpacing(6)
            for i, lugar in enumerate(self.lugares):
                b = boton(f"⭐ {lugar['nombre']}", "lugar", "Usar este lugar (clic derecho para quitarlo)",
                          lambda l=lugar: self._usar_lugar(l))
                b.setContextMenuPolicy(Qt.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda _p, l=lugar: self.quitar_lugar(l))
                grilla.addWidget(b, i // 3, i % 3)
            self.lay_inicio.addLayout(grilla)
        if not recientes and not self.lugares:
            self.lay_inicio.addWidget(etiqueta("👋 Escribe a dónde vas o toca el mapa. La ruta y el costo "
                                               "aparecen solos.", "vacio"))
        self._reacomodar()

    def _puntos(self):
        return [p for p in [self.origen] + self.paradas + [self.destino] if p]

    def _puntos_cambiaron(self, encuadrar=False, calcular=True):
        self.version += 1
        self.opciones, self.eleccion = None, []
        self.viaje_id = None
        self.bencineras, self._llave_bencinas = [], None
        self.peaje_manual, self._cache_peajes = None, {}
        self.resultado.hide()
        self.lbl_estado.hide()
        completo = self.origen is not None and self.destino is not None and None not in self.paradas
        self.inicio.setVisible(not completo)
        self._dibujar(encuadrar=encuadrar)
        if self.origen and self.salida_precio != (self.origen["lat"], self.origen["lon"]):
            self.actualizar_precio()
        if completo and calcular:
            self.timer_calc.start()  # la ruta se calcula sola, sin botón
        self._reacomodar()

    # ============================================================== rutas
    def calcular(self):
        self.timer_calc.stop()
        puntos = self._puntos()
        if self.origen is None or self.destino is None or len(puntos) < 2:
            return
        version = self.version
        self.lbl_estado.setText("Buscando las mejores rutas…")
        self.lbl_estado.show()
        self._reacomodar()

        def listo(resultado, error):
            if version != self.version:
                return  # los lugares cambiaron mientras se calculaba
            self.lbl_estado.hide()
            self.aprox = error is not None
            self.opciones = resultado if not error else rutas_aproximadas(puntos)
            self.eleccion = [0] * len(self.opciones)
            self.viaje_id = historial.nuevo_id()
            if self.aprox:
                registro.warning("Rutas aproximadas: %s", error)
                self.lbl_aviso.setText("Sin conexión con el servicio de rutas: usamos una distancia aproximada.")
            self.lbl_aviso.setVisible(self.aprox)
            self._mostrar_resultado(encuadrar=True)
            self.timer_historial.start()
        self.ejecutor.correr(calcular_rutas, listo, puntos, self.api_key)

    def elegir_ruta(self, tramo, opcion):
        if self.opciones and 0 <= tramo < len(self.opciones) and 0 <= opcion < len(self.opciones[tramo]):
            self.eleccion[tramo] = opcion
            self._mostrar_resultado()
            self.timer_historial.start()

    def _mostrar_resultado(self, encuadrar=False):
        combustible = self._combustible()
        u = combustible["unidad"]
        veces = 2 if self._clave(self.g_viaje) == "vuelta" else 1
        personas = self.sp_dividir.value()
        elegidas = [self._con_peaje(ops[i]) for ops, i in zip(self.opciones, self.eleccion)]
        if self.peaje_manual is not None:   # monto escrito por la persona: reemplaza la estimación
            elegidas = [dict(o, peaje_clp=self.peaje_manual if k == 0 else 0, peaje=bool(self.peaje_manual),
                             peajes_detalle=[f"Escrito por ti: {pesos(self.peaje_manual)}"] if k == 0 else [])
                        for k, o in enumerate(elegidas)]
        r = resumen_viaje(elegidas, self._consumo, combustible, veces, personas)

        self.lbl_total.setText(pesos(r["costo"]))
        cifras = [f"{num(r['cantidad'], 1)} {UNIDAD_PLURAL[u]}", f"{num(r['km'], 1)} km"]
        if r["segundos"]:
            cifras.append(duracion(r["segundos"]))
        self.lbl_cifras.setText(" · ".join(cifras) + ("  ·  ida y vuelta" if veces == 2 else ""))
        self.lbl_por_persona.setText(f"<b>{pesos(r['por_persona'])}</b> c/u" if personas > 1 else "")

        if r["tiene_peajes"]:
            hay_sin = any(o.get("peaje") and any(x.get("peaje") is False for x in ops)
                          for ops, o in zip(self.opciones, elegidas))
            if self.peaje_manual is not None:
                texto = f"💳 Peajes y TAG: <b>{pesos(r['peajes'])}</b> (lo escribiste tú), incluidos en el total."
            elif r["peajes"] is not None:
                vuelta = " (ida y vuelta)" if veces == 2 else ""
                texto = (f"💳 Peajes y TAG ≈ <b>{pesos(r['peajes'])}</b>{vuelta}, incluidos en el total. "
                         f"Estimado con tarifas {peajes.TARIFAS_AÑO}, horario {peajes.BANDAS[self._banda_peajes()]}.")
            else:
                texto = "💳 Esta ruta usa autopistas con peaje o TAG, pero no pudimos estimar el monto."
            if hay_sin:
                texto += " Hay una opción sin peajes."
            self.lbl_peaje.setText(texto)
        self.lbl_peaje.setVisible(r["tiene_peajes"] or self.peaje_manual is not None)
        self.btn_peaje.setVisible(r["tiene_peajes"] or self.peaje_manual is not None)
        self.btn_peaje.setText("↺ Volver al valor estimado" if self.peaje_manual is not None
                               else "✏️ Corregir el monto de peajes")

        self.registro_actual = self._armar_registro(elegidas, r, veces, combustible)
        self.lbl_traza.setText(self._html_traza(self.registro_actual))
        self.lbl_copiado.hide()
        self._dibujar_tarjetas_rutas(combustible)
        self._buscar_bencineras()
        self.resultado.show()
        self.inicio.hide()
        self._dibujar(encuadrar=encuadrar)
        self._reacomodar()

    def _banda_peajes(self):
        return peajes.banda_horaria(eleccion=self.cb_horario.currentData())

    def _peaje(self, o):
        """Peajes y TAG estimados de una opción de ruta: (monto o None si no se puede estimar, detalle)."""
        if o.get("aprox"):
            return None, []
        if o.get("fuente") == "Google Routes API" and o.get("peaje_clp") is not None:
            return o["peaje_clp"], [f"Estimado por Google: {pesos(o['peaje_clp'])}"]
        if o.get("peaje") is False:
            return 0, []
        llave = (id(o), self._banda_peajes(), self._clave(self.g_vehiculo))
        if llave not in self._cache_peajes:
            self._cache_peajes[llave] = peajes.estimar_peajes(o["camino"], o.get("segmentos_peaje"),
                                                              llave[1], llave[2])
        e = self._cache_peajes[llave]
        if o.get("peaje") and e["total"] == 0:
            return None, []   # se sabe que hay peaje, pero no por cuál plaza o autopista
        return e["total"], [d["texto"] for d in e["detalle"]]

    def _con_peaje(self, o):
        monto, detalle = self._peaje(o)
        return dict(o, peaje_clp=monto, peaje=o.get("peaje") or bool(monto), peajes_detalle=detalle)

    def _costo_opcion(self, o, combustible):
        return o["km"] * self._consumo(o) / 100 * combustible["precio"] + (self._peaje(o)[0] or 0)

    def editar_peajes(self):
        """Corregir el monto de peajes del viaje (o volver al estimado si ya se había corregido)."""
        if self.peaje_manual is not None:
            self.peaje_manual = None
        else:
            actual = self.registro_actual["totales"]["peajes"] if self.registro_actual else 0
            veces = 2 if self._clave(self.g_viaje) == "vuelta" else 1
            monto, ok = QInputDialog.getInt(
                self, "Peajes y TAG", "¿Cuánto pagas de peajes y TAG en este viaje (solo ida)?\n"
                "Escribe 0 si no pagas.", round((actual or 0) / veces), 0, 1_000_000, 100)
            if not ok:
                return
            self.peaje_manual = monto
        self._mostrar_resultado()
        self.timer_historial.start()

    def _dibujar_tarjetas_rutas(self, combustible):
        limpiar_layout(self.lista_rutas)
        puntos = self._puntos()
        varios = len(self.opciones) > 1
        for t, ops in enumerate(self.opciones):
            a, b = puntos[t], puntos[t + 1]
            titulo = f"TRAMO {t + 1} · {a['nombre'].split(',')[0]} → {b['nombre'].split(',')[0]}" if varios else (
                "RUTAS" if len(ops) > 1 else "RUTA")
            self.lista_rutas.addWidget(etiqueta(titulo.upper(), "seccion"))
            costos = [self._costo_opcion(o, combustible) for o in ops]
            rapida = ops[0].get("seg")
            for i, o in enumerate(ops):
                self.lista_rutas.addWidget(self._tarjeta_ruta(t, i, o, ops, costos, rapida))
            if len(ops) == 1 and not ops[0].get("aprox"):
                self.lista_rutas.addWidget(etiqueta("No hay otra ruta igual de rápida "
                                                    f"(hasta {round((MARGEN_TIEMPO - 1) * 100)} % más lenta).", "tenue"))

    def _tarjeta_ruta(self, t, i, o, ops, costos, rapida):
        activa = i == self.eleccion[t]
        tarjeta = Clicable(objectName="ruta_activa" if activa else "ruta")
        tarjeta.setCursor(Qt.PointingHandCursor)
        tarjeta.clic.connect(lambda: self.elegir_ruta(t, i))
        g = QGridLayout(tarjeta)
        g.setContentsMargins(14, 10, 14, 10)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(3)
        if o.get("aprox"):
            tiempo = "≈ " + f"{num(o['km'], 1)} km"
        else:
            tiempo = duracion(o["seg"])
            if i > 0 and rapida:
                extra = (round(o["seg"] / 60) - round(rapida / 60)) * 60
                if extra > 0:
                    tiempo += f"  <span style='font-size:12px;color:#5F6B7A;font-weight:600'>+{duracion(extra)}</span>"
        lbl = etiqueta(tiempo, "ruta_tiempo_activa" if activa else "ruta_tiempo", ajustar=False, rica=True)
        g.addWidget(lbl, 0, 0)
        g.addWidget(etiqueta(pesos(costos[i]), "ruta_costo", ajustar=False), 0, 1, Qt.AlignRight)
        detalle = f"{num(o['km'], 1)} km" + (f" · por {o['via']}" if o.get("via") else "")
        g.addWidget(etiqueta(detalle, "ruta_detalle"), 1, 0, 1, 2)
        insignias = QHBoxLayout()
        insignias.setSpacing(4)
        if o.get("aprox"):
            insignias.addWidget(insignia("Aproximada", "gris"))
        else:
            if i == 0 and len(ops) > 1:
                insignias.addWidget(insignia("Más rápida", "acento"))
            if len(ops) > 1 and costos[i] == min(costos) and i != 0:
                insignias.addWidget(insignia("Más económica", "verde"))
            monto_peaje = self._peaje(o)[0]
            if o.get("peaje") is True or monto_peaje:
                insignias.addWidget(insignia(f"TAG ≈ {pesos(monto_peaje)}" if monto_peaje else "Peaje / TAG", "ambar"))
            elif o.get("peaje") is False and any(x.get("peaje") for x in ops):
                insignias.addWidget(insignia("Sin peajes", "verde"))
            if self._clave(self.g_ruta) == "auto" and self.sp_propio.value() == 0:
                tipo = tipo_por_velocidad(o)
                insignias.addWidget(insignia(f"{EMOJI_RUTA[tipo]} {TIPOS_CAMINO[tipo]}", "gris"))
        insignias.addStretch()
        g.addLayout(insignias, 2, 0, 1, 2)
        return tarjeta

    def _armar_registro(self, elegidas, r, veces, combustible):
        """Registro de trazabilidad del viaje actual (ver historial.py)."""
        puntos = self._puntos()
        c_clave, v_clave = self._clave(self.g_combustible), self._clave(self.g_vehiculo)
        tramos = []
        for t, (o, ops) in enumerate(zip(elegidas, self.opciones)):
            consumo = self._consumo(o)
            litros = o["km"] * consumo / 100
            tramos.append({
                "desde": puntos[t]["nombre"], "hasta": puntos[t + 1]["nombre"],
                "km": round(o["km"], 2), "seg": o.get("seg"), "peaje": o.get("peaje"), "peaje_clp": o.get("peaje_clp"),
                "via": o.get("via", ""), "fuente": o.get("fuente", ""),
                "peajes_detalle": o.get("peajes_detalle", []),
                "tipo": TIPOS_CAMINO[self._tipo_ruta(o)] if not self.sp_propio.value() else None,
                "consumo": round(consumo, 3), "litros": round(litros, 3),
                "costo": round(litros * combustible["precio"] + (o.get("peaje_clp") or 0)),
                "opcion": self.eleccion[t], "opciones": len(ops),
            })
        return {
            "id": self.viaje_id or historial.nuevo_id(), "fecha": historial.ahora_iso(), "version": historial.VERSION_APP,
            "puntos": [{k: p.get(k) for k in ("nombre", "lat", "lon", "fuente")} for p in puntos],
            "vehiculo": {"clave": v_clave, "nombre": NOMBRE_VEHICULO[v_clave], "consumo_base": VEHICULOS[v_clave][1]},
            "combustible": {"clave": c_clave, "nombre": NOMBRE_COMBUSTIBLE[c_clave], "unidad": combustible["unidad"]},
            "precio": dict(self.precio_info, valor=combustible["precio"]),
            "condiciones": {"personas": self.sp_personas.value(), "carga_kg": self._carga(),
                            "aire": self._clave(self.g_aire) == "si", "tipo_ruta": self._clave(self.g_ruta),
                            "consumo_real": self.sp_propio.value() or None, "ida_y_vuelta": veces == 2},
            "tramos": tramos,
            "peajes": {"banda": peajes.BANDAS[self._banda_peajes()], "manual": self.peaje_manual is not None,
                       "fuente": "escrito por ti" if self.peaje_manual is not None else peajes.FUENTE},
            "totales": {"km": r["km"], "litros": r["cantidad"], "costo_combustible": r["costo_combustible"],
                        "peajes": r["peajes"], "costo": r["costo"], "co2": r["co2"], "segundos": r["segundos"],
                        "personas": self.sp_dividir.value(), "por_persona": r["por_persona"]},
        }

    def _buscar_bencineras(self):
        """Bencineras a menos de 800 m de la ruta elegida, con su precio (como en Waze)."""
        clave = self._clave(self.g_combustible)
        if not self.opciones or self.aprox or clave not in CODIGOS_BENCINA:
            self.bencineras, self._llave_bencinas = [], None
            self.lbl_bencina.hide()
            return
        llave = (self.version, tuple(self.eleccion), clave)
        if llave == self._llave_bencinas:
            return
        self._llave_bencinas = llave
        camino = [p for ops, i in zip(self.opciones, self.eleccion) for p in ops[i]["camino"]]

        def listo(resultado, error):
            if llave != self._llave_bencinas:
                return
            if error or not resultado:
                self.bencineras = []
                self.lbl_bencina.hide()
            else:
                barata = resultado[0]
                self.bencineras = [{"lat": b["lat"], "lon": b["lon"], "texto": pesos(b["precio"]),
                                    "barata": b["precio"] == barata["precio"], "direccion": b["direccion"],
                                    "comuna": b["comuna"]} for b in resultado]
                lugar = ", ".join(x for x in (barata["direccion"], barata["comuna"]) if x) or "una bencinera"
                texto = (f"⛽ Más barata en tu ruta: <b>{pesos(barata['precio'])}</b> en {lugar} "
                         f"(a {distancia_legible(barata['km_ruta'])} de la ruta)")
                ahorro = self.sp_precio.value() - barata["precio"]
                if ahorro >= 10:
                    texto += f", {pesos(ahorro)} menos por {UNIDAD_TEXTO[COMBUSTIBLES[clave]['unidad']]}"
                self.lbl_bencina.setText(texto + ".")
                self.lbl_bencina.show()
            self._dibujar()
            self._reacomodar()
        self.ejecutor.correr(bencineras_en_ruta, listo, clave, camino)

    def punto_movido(self, rol, n, lat, lon):
        """Se arrastró un pin en el mapa: ese lugar queda en la posición exacta y se recalcula."""
        if rol == "origen":
            campo = self.campo_origen
        elif rol == "destino":
            campo = self.campo_destino
        elif 0 < n <= len(self.campos_paradas):
            campo = self.campos_paradas[n - 1]
        else:
            return
        lugar = {"nombre": "📍 Punto ajustado en el mapa", "lat": lat, "lon": lon,
                 "fuente": "ajustado arrastrando el pin en el mapa"}
        campo.fijar(lugar)

        def listo(nombre, error):
            if nombre and campo.lugar is lugar:
                lugar["nombre"] = nombre
                lugar["fuente"] += f" (nombre: {'Google' if self.api_key else 'Nominatim, OpenStreetMap'})"
                campo.setText(nombre)
                campo.setCursorPosition(0)
                if self.opciones:
                    self._mostrar_resultado()
                else:
                    self._dibujar()
        if self.api_key:
            self.ejecutor.correr(nombre_de_lugar_google, listo, lat, lon, self.api_key)
        else:
            self.ejecutor.correr(nombre_de_lugar_osm, listo, lat, lon)

    def _guardar_en_historial(self):
        if self.registro_actual and self.opciones and self.viaje_id:
            historial.guardar_viaje(self.registro_actual)
            registro.info("Viaje guardado: %s · %s", historial.titulo_viaje(self.registro_actual),
                          historial.resumen_corto(self.registro_actual))

    def alternar_traza(self):
        self.lbl_traza.setVisible(not self.lbl_traza.isVisible())
        self.btn_traza.setText("ⓘ Ocultar detalle" if self.lbl_traza.isVisible() else "ⓘ Cómo se calculó")
        self._reacomodar()

    def copiar_resumen(self):
        reg = self.registro_actual
        if not reg:
            return
        t, c = reg["totales"], reg["condiciones"]
        u = reg["combustible"]["unidad"]
        lineas = [f"🚗 {' → '.join(p['nombre'] for p in reg['puntos'])}" + (" (ida y vuelta)" if c["ida_y_vuelta"] else ""),
                  f"🛣️ {num(t['km'], 1)} km" + (f" · ⏱️ {duracion(t['segundos'])}" if t["segundos"] else ""),
                  f"⛽ {num(t['litros'], 1)} {UNIDAD_PLURAL[u]} de {reg['combustible']['nombre']} a "
                  f"{pesos(reg['precio']['valor'])} por {UNIDAD_TEXTO[u]}",
                  f"💰 Total: {pesos(t['costo'])}"]
        if t["personas"] > 1:
            lineas.append(f"👥 Entre {t['personas']}: {pesos(t['por_persona'])} cada uno")
        if any(x.get("peaje") for x in reg["tramos"]):
            lineas.append(f"💳 Peajes y TAG ≈ {pesos(t['peajes'])} (incluidos)" if t["peajes"]
                          else "💳 La ruta tiene peajes o TAG (no incluidos)")
        QApplication.clipboard().setText("\n".join(lineas))
        self.lbl_copiado.setText("✅ Copiado. Pégalo en WhatsApp o donde quieras.")
        self.lbl_copiado.show()
        self._reacomodar()

    # =============================================================== mapa
    def _dibujar(self, encuadrar=False):
        puntos = self._puntos()
        marcas = []
        for p in puntos:
            if p is self.origen:
                rol = "origen"
            elif p is self.destino:
                rol = "destino"
            else:
                rol = "parada"
            marcas.append({"nombre": p["nombre"], "lat": p["lat"], "lon": p["lon"], "rol": rol,
                           "n": self.paradas.index(p) + 1 if rol == "parada" else 0})
        rutas = []
        if self.opciones:
            combustible = self._combustible()
            for t, (ops, sel) in enumerate(zip(self.opciones, self.eleccion)):
                for i, o in enumerate(ops):
                    aprox = bool(o.get("aprox"))
                    rutas.append({"c": o["camino"], "t": t, "o": i, "a": i == sel, "recta": aprox,
                                  "e": "" if aprox or len(ops) == 1 and len(self.opciones) > 1 else duracion(o["seg"]),
                                  "s": pesos(self._costo_opcion(o, combustible))})
        elif len(puntos) > 1:
            rutas.append({"c": [[p["lat"], p["lon"]] for p in puntos], "t": -1, "o": -1, "a": True, "recta": True,
                          "e": "", "s": ""})
        args = ", ".join(json.dumps(x, ensure_ascii=False) for x in (marcas, rutas, encuadrar, self.bencineras))
        self.mapa.page().runJavaScript(f"typeof dibujar === 'function' && dibujar({args});")
