"""
Apariencia de la calculadora: paleta minimalista, hoja de estilo, textos con emojis y piezas
reutilizables de la interfaz.

Paleta: blanco y grises muy claros como base; un solo acento cian eléctrico (#00A6D6) para lo
importante (ruta elegida, botón principal, selección) y ámbar (#F5A524) solo para el costo.
"""

import re
import threading

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QLabel


class Ejecutor(QObject):
    """Corre consultas a internet en segundo plano para que la ventana no se congele."""
    _terminado = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self._terminado.connect(self._entregar)

    def correr(self, funcion, al_terminar, *args):
        def trabajo():
            try:
                resultado, error = funcion(*args), None
            except Exception as e:  # se informa al usuario en al_terminar
                resultado, error = None, e
            self._terminado.emit(al_terminar, resultado, error)
        threading.Thread(target=trabajo, daemon=True).start()

    @Slot(object, object, object)
    def _entregar(self, al_terminar, resultado, error):
        al_terminar(resultado, error)


C = {
    "fondo": "#F4F6F8",          # fondo de la ventana (casi no se ve: el mapa lo cubre)
    "superficie": "#FFFFFF",     # panel y tarjetas
    "suave": "#F2F5F8",          # campos, zonas secundarias
    "borde": "#E3E8EE",
    "texto": "#16202B",
    "texto2": "#5F6B7A",         # texto secundario
    "tenue": "#98A3B0",          # pistas, íconos apagados
    "acento": "#00A6D6",         # cian eléctrico: lo importante
    "acento_osc": "#0088B0",
    "acento_suave": "#E2F5FB",
    "ambar": "#F5A524",          # solo para el costo
    "ambar_suave": "#FFF4DE",
    "ambar_texto": "#8A5700",
    "verde": "#12A150",
    "verde_suave": "#E5F6EC",
    "rojo": "#E5484D",
    "rojo_suave": "#FDECEC",
}

ESTILO = f"""
QWidget {{ font-size: 14px; color: {C['texto']}; }}
QMainWindow, QWidget#contenedor {{ background: {C['fondo']}; }}
QFrame#panel {{ background: {C['superficie']}; border-radius: 18px; }}
QScrollArea, QWidget#pagina {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: #D5DCE4; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QLabel#marca {{ font-size: 16px; font-weight: 800; }}
QLabel#titulo_pagina {{ font-size: 17px; font-weight: 800; }}
QLabel#seccion {{ font-size: 12px; font-weight: 700; color: {C['texto2']}; letter-spacing: 0.5px; }}
QLabel#ayuda {{ color: {C['texto2']}; font-size: 12px; }}
QLabel#tenue {{ color: {C['tenue']}; font-size: 12px; }}
QLabel#estado {{ color: {C['acento_osc']}; font-weight: 600; font-size: 13px; }}
QLabel#error {{ color: {C['rojo']}; font-size: 13px; }}
QLabel#aviso {{ background: {C['ambar_suave']}; color: {C['ambar_texto']}; border-radius: 10px;
               padding: 8px 10px; font-size: 13px; }}
QLabel#vacio {{ color: {C['texto2']}; font-size: 13px; padding: 6px 2px; }}

QFrame#tarjeta {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 14px; }}
QFrame#campos {{ background: {C['suave']}; border-radius: 14px; }}
QLineEdit#campo {{ background: transparent; border: none; border-bottom: 1px solid {C['borde']};
                  border-radius: 0; padding: 9px 4px; font-size: 15px; }}
QLineEdit#campo:focus {{ border-bottom: 2px solid {C['acento']}; }}
QLabel#icono_origen {{ color: {C['acento']}; font-size: 15px; }}
QLabel#icono_destino {{ color: {C['rojo']}; font-size: 15px; }}
QLabel#icono_parada {{ color: {C['texto2']}; font-size: 13px; }}

QPushButton {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 10px;
              padding: 7px 12px; }}
QPushButton:hover {{ border-color: {C['acento']}; }}
QPushButton:disabled {{ color: {C['tenue']}; }}
QPushButton#icono {{ border: none; background: transparent; border-radius: 17px; font-size: 17px;
                    min-width: 34px; min-height: 34px; padding: 0; }}
QPushButton#icono:hover {{ background: {C['suave']}; }}
QPushButton#enlace {{ border: none; background: transparent; color: {C['acento_osc']}; text-align: left;
                     padding: 4px 2px; font-weight: 600; font-size: 13px; }}
QPushButton#enlace:hover {{ text-decoration: underline; }}
QPushButton#chip_vehiculo {{ background: {C['suave']}; border: none; border-radius: 18px; padding: 9px 14px;
                            text-align: left; font-weight: 600; }}
QPushButton#chip_vehiculo:hover {{ background: {C['acento_suave']}; }}
QPushButton#opcion {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 12px;
                     padding: 6px 2px; font-size: 13px; }}
QPushButton#opcion:checked {{ background: {C['acento_suave']}; border: 2px solid {C['acento']}; font-weight: 700; }}
QPushButton#segmento {{ background: transparent; border: none; border-radius: 9px; padding: 7px 10px;
                       color: {C['texto2']}; font-weight: 600; }}
QPushButton#segmento:checked {{ background: {C['superficie']}; color: {C['texto']}; }}
QFrame#segmentos {{ background: {C['suave']}; border-radius: 11px; }}
QPushButton#contador {{ border: none; background: {C['suave']}; border-radius: 16px; font-size: 18px;
                       font-weight: 700; min-width: 32px; min-height: 32px; padding: 0; }}
QPushButton#contador:hover {{ background: {C['acento_suave']}; }}
QPushButton#principal {{ background: {C['acento']}; color: white; border: none; border-radius: 12px;
                        font-size: 15px; font-weight: 700; padding: 11px; }}
QPushButton#principal:hover {{ background: {C['acento_osc']}; }}
QPushButton#principal:disabled {{ background: #9FD9EA; }}
QPushButton#secundario {{ background: {C['suave']}; border: none; border-radius: 12px; font-weight: 600;
                         padding: 11px; }}
QPushButton#secundario:hover {{ background: {C['acento_suave']}; }}
QPushButton#fila {{ background: transparent; border: none; border-radius: 10px; text-align: left;
                   padding: 9px 8px; }}
QPushButton#fila:hover {{ background: {C['suave']}; }}
QPushButton#lugar {{ background: {C['suave']}; border: none; border-radius: 16px; padding: 7px 12px;
                    font-weight: 600; }}
QPushButton#lugar:hover {{ background: {C['acento_suave']}; }}

QSpinBox, QDoubleSpinBox, QComboBox {{ background: {C['suave']}; border: 1px solid transparent;
    border-radius: 10px; padding: 7px 10px; min-height: 20px; }}
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {C['acento']}; background: white; }}
QSpinBox#numero {{ background: transparent; font-weight: 700; font-size: 15px; padding: 0; }}

QListView#sugerencias {{ background: white; border: 1px solid {C['borde']}; border-radius: 10px;
                        font-size: 14px; outline: 0; padding: 4px; }}
QListView#sugerencias::item {{ padding: 9px 8px; border-radius: 8px; }}
QListView#sugerencias::item:selected, QListView#sugerencias::item:hover {{
    background: {C['acento_suave']}; color: {C['texto']}; }}

QFrame#resumen {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 16px; }}
QLabel#total {{ font-size: 30px; font-weight: 800; }}
QLabel#total_icono {{ background: {C['ambar_suave']}; color: {C['ambar_texto']}; border-radius: 16px;
                     font-size: 18px; min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; }}
QLabel#cifras {{ color: {C['texto2']}; font-size: 13px; }}
QLabel#por_persona {{ font-size: 15px; }}
QFrame#linea {{ background: {C['borde']}; min-height: 1px; max-height: 1px; border: none; }}

QFrame#ruta {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 14px; }}
QFrame#ruta:hover {{ border: 1px solid {C['acento']}; }}
QFrame#ruta_activa {{ background: {C['acento_suave']}; border: 2px solid {C['acento']}; border-radius: 14px; }}
QLabel#ruta_tiempo {{ font-size: 18px; font-weight: 800; }}
QLabel#ruta_tiempo_activa {{ font-size: 18px; font-weight: 800; color: {C['acento_osc']}; }}
QLabel#ruta_costo {{ font-size: 16px; font-weight: 800; }}
QLabel#ruta_detalle {{ color: {C['texto2']}; font-size: 12px; }}
QLabel#insignia_acento {{ background: {C['acento_suave']}; color: {C['acento_osc']}; border-radius: 8px;
                         padding: 2px 7px; font-size: 11px; font-weight: 700; }}
QLabel#insignia_verde {{ background: {C['verde_suave']}; color: {C['verde']}; border-radius: 8px;
                        padding: 2px 7px; font-size: 11px; font-weight: 700; }}
QLabel#insignia_ambar {{ background: {C['ambar_suave']}; color: {C['ambar_texto']}; border-radius: 8px;
                        padding: 2px 7px; font-size: 11px; font-weight: 700; }}
QLabel#insignia_gris {{ background: {C['suave']}; color: {C['texto2']}; border-radius: 8px;
                       padding: 2px 7px; font-size: 11px; font-weight: 700; }}

QFrame#viaje {{ background: {C['superficie']}; border: 1px solid {C['borde']}; border-radius: 14px; }}
QFrame#viaje:hover {{ border: 1px solid {C['acento']}; }}
QLabel#viaje_titulo {{ font-weight: 700; font-size: 14px; }}
QLabel#viaje_costo {{ font-weight: 800; font-size: 15px; }}
QLabel#traza {{ background: {C['suave']}; border-radius: 12px; padding: 10px 12px; font-size: 13px; }}

QMenu {{ background: white; border: 1px solid {C['borde']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {C['acento_suave']}; color: {C['texto']}; }}
QToolTip {{ background: {C['texto']}; color: white; border: none; padding: 6px 8px; font-size: 12px; }}
"""

EMOJI_VEHICULO = {"1": "🏍️", "2": "🚗", "3": "🚘", "4": "🚙", "5": "🛻", "6": "🚐", "7": "🚚", "8": "🚌"}
NOMBRE_VEHICULO = {"1": "Moto", "2": "Auto chico", "3": "Sedán", "4": "SUV", "5": "Camioneta",
                   "6": "Furgón", "7": "Camión", "8": "Bus"}
EMOJI_COMBUSTIBLE = {"1": "⛽", "2": "⛽", "3": "⛽", "4": "🛢️", "5": "🔥", "6": "💨", "7": "🌿", "8": "🔌"}
NOMBRE_COMBUSTIBLE = {"1": "Bencina 93", "2": "Bencina 95", "3": "Bencina 97", "4": "Diésel",
                      "5": "Gas (GLP)", "6": "Gas natural", "7": "Híbrido", "8": "Eléctrico"}
EMOJI_RUTA = {"1": "🏙️", "2": "🔀", "3": "🛣️"}
AYUDA_RUTA = {"1": "Mucho semáforo y tráfico", "2": "Un poco de todo", "3": "Autopista o ruta"}
UNIDAD_TEXTO = {"L": "litro", "m³": "m³", "kWh": "kWh"}
UNIDAD_PLURAL = {"L": "litros", "m³": "m³", "kWh": "kWh"}

EQUIPAJE = [("Poco equipaje", 10), ("Maletas", 40), ("Mucha carga", 120)]
KG_POR_PASAJERO = 75


def limpiar_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            limpiar_layout(item.layout())


def etiqueta(texto, nombre=None, ajustar=True, rica=False):
    lbl = QLabel(texto)
    if nombre:
        lbl.setObjectName(nombre)
    lbl.setWordWrap(ajustar)
    if rica:
        lbl.setTextFormat(Qt.RichText)
    return lbl


def insignia(texto, color="acento"):
    return QLabel(texto, objectName=f"insignia_{color}")


def sombra(widget, intensidad=0.16, radio=28):
    efecto = QGraphicsDropShadowEffect(widget)
    efecto.setBlurRadius(radio)
    efecto.setOffset(0, 4)
    efecto.setColor(QColor(16, 24, 40, round(255 * intensidad)))
    widget.setGraphicsEffect(efecto)


class Clicable(QFrame):
    """Marco que responde a un clic (tarjetas de ruta y de viaje)."""
    clic = Signal()

    def mousePressEvent(self, evento):
        if evento.button() == Qt.LeftButton:
            self.clic.emit()


ESCALAS_LETRA = (0.9, 1.0, 1.15, 1.3, 1.5)  # tamaños de letra que se eligen en el menú


def estilo_escalado(escala=1.0):
    """La hoja de estilo con todos los tamaños de letra multiplicados por `escala`."""
    return re.sub(r"font-size: (\d+)px",
                  lambda m: f"font-size: {round(int(m.group(1)) * escala)}px", ESTILO)


def aplicar_tema_claro(app, escala=1.0):
    app.setStyle("Fusion")
    p = QPalette()
    for rol, color in ((QPalette.Window, C["fondo"]), (QPalette.WindowText, C["texto"]),
                       (QPalette.Base, "#ffffff"), (QPalette.AlternateBase, C["suave"]),
                       (QPalette.Text, C["texto"]), (QPalette.Button, "#ffffff"),
                       (QPalette.ButtonText, C["texto"]), (QPalette.Highlight, C["acento"]),
                       (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, C["texto"]),
                       (QPalette.ToolTipText, "#ffffff"), (QPalette.PlaceholderText, C["tenue"])):
        p.setColor(rol, QColor(color))
    app.setPalette(p)
    app.setStyleSheet(estilo_escalado(escala))
