"""
Apariencia de la calculadora: colores, hoja de estilo, textos con emojis y piezas
reutilizables de la interfaz.
"""

import re
import threading

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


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
    "fondo": "#eef2f7", "tarjeta": "#ffffff", "texto": "#1f2937", "suave": "#64748b",
    "borde": "#d5dce6", "primario": "#2563eb", "primario_osc": "#1d4ed8", "seleccion": "#dbeafe",
    "verde": "#16a34a", "rojo": "#dc2626", "aviso_fondo": "#fef3c7", "aviso_texto": "#92400e",
}

ESTILO = f"""
QWidget {{ font-size: 15px; color: {C['texto']}; }}
QMainWindow, QScrollArea, QWidget#panel {{ background: {C['fondo']}; }}
QFrame#tarjeta {{ background: {C['tarjeta']}; border: 1px solid {C['borde']}; border-radius: 16px; }}
QLabel#titulo {{ font-size: 26px; font-weight: 800; }}
QLabel#subtitulo {{ color: {C['suave']}; font-size: 15px; }}
QLabel#paso {{ font-size: 19px; font-weight: 800; color: {C['primario']}; }}
QLabel#pregunta {{ font-weight: 700; margin-top: 6px; }}
QLabel#ayuda {{ color: {C['suave']}; font-size: 13px; }}
QLabel#aviso {{ background: {C['aviso_fondo']}; color: {C['aviso_texto']}; border-radius: 10px; padding: 10px; }}
QLabel#vacio {{ color: {C['suave']}; font-style: italic; padding: 8px; }}
QLabel#estado {{ color: {C['primario']}; font-weight: 600; }}
QPushButton {{ background: white; border: 1px solid {C['borde']}; border-radius: 10px; padding: 8px 14px; }}
QPushButton:hover {{ border: 1px solid {C['primario']}; }}
QPushButton#opcion {{ padding: 8px 4px; font-size: 14px; }}
QPushButton#opcion:checked {{ background: {C['seleccion']}; border: 2px solid {C['primario']}; font-weight: 700; }}
QPushButton#principal {{ background: {C['primario']}; color: white; border: none; border-radius: 12px;
                         font-size: 19px; font-weight: 800; padding: 16px; }}
QPushButton#principal:hover {{ background: {C['primario_osc']}; }}
QPushButton#principal:disabled {{ background: #94a3b8; }}
QPushButton#contador {{ font-size: 22px; font-weight: 700; min-width: 44px; min-height: 40px; padding: 0; }}
QPushButton#mini {{ padding: 4px 10px; font-size: 14px; border-radius: 8px; min-width: 28px; }}
QPushButton#letra {{ font-size: 17px; font-weight: 800; padding: 6px 12px; border-radius: 10px; }}
QPushButton#lugar {{ background: #fff7ed; border: 1px solid #fed7aa; border-radius: 16px; padding: 6px 12px;
                     font-weight: 600; text-align: left; }}
QPushButton#lugar:hover {{ border: 1px solid #f97316; }}
QPushButton#quitar_lugar {{ border: none; background: transparent; color: {C['suave']}; padding: 2px 6px;
                            font-size: 14px; }}
QPushButton#copiar {{ background: #25d366; color: white; border: none; border-radius: 12px; font-size: 16px;
                      font-weight: 800; padding: 12px; }}
QPushButton#copiar:hover {{ background: #1ebe5b; }}
QLabel#ok {{ color: #15803d; font-weight: 600; }}
QPushButton#enlace {{ border: none; background: transparent; color: {C['primario']}; text-align: left;
                      padding: 4px 0; font-weight: 600; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: white; border: 1px solid {C['borde']};
    border-radius: 10px; padding: 8px 10px; min-height: 22px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 2px solid {C['primario']}; }}
QLineEdit#buscador {{ font-size: 16px; padding: 12px; }}
QListView#sugerencias {{ background: white; border: 1px solid {C['borde']}; font-size: 15px; outline: 0; }}
QListView#sugerencias::item {{ padding: 9px 8px; border-bottom: 1px solid #eef2f7; }}
QListView#sugerencias::item:selected, QListView#sugerencias::item:hover {{ background: {C['seleccion']}; color: {C['texto']}; }}
QFrame#punto {{ background: {C['fondo']}; border-radius: 10px; }}
QFrame#dividir {{ background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 12px; }}
QLabel#cada_uno {{ font-size: 19px; color: #065f46; padding-left: 8px; }}
QFrame#cifra {{ background: {C['fondo']}; border-radius: 12px; }}
QLabel#cifra_valor {{ font-size: 23px; font-weight: 800; }}
QLabel#cifra_titulo {{ color: {C['suave']}; font-size: 13px; }}
QLabel#tramo {{ font-weight: 700; margin-top: 8px; }}
QFrame#ruta {{ background: white; border: 1px solid {C['borde']}; border-radius: 12px; }}
QFrame#ruta:hover {{ border: 1px solid {C['primario']}; }}
QFrame#ruta_activa {{ background: {C['seleccion']}; border: 2px solid {C['primario']}; border-radius: 12px; }}
QToolTip {{ background: {C['texto']}; color: white; border: none; padding: 6px; font-size: 13px; }}
QSplitter::handle {{ background: {C['borde']}; }}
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

EQUIPAJE = [("Poco (mochilas)", 10), ("Normal (maletas)", 40), ("Mucho (carga)", 120)]
KG_POR_PASAJERO = 75


def limpiar_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            limpiar_layout(item.layout())


def etiqueta(texto, nombre=None, ajustar=True):
    lbl = QLabel(texto)
    if nombre:
        lbl.setObjectName(nombre)
    lbl.setWordWrap(ajustar)
    return lbl


def tarjeta(titulo):
    marco = QFrame(objectName="tarjeta")
    lay = QVBoxLayout(marco)
    lay.setContentsMargins(18, 16, 18, 18)
    lay.setSpacing(10)
    lay.addWidget(etiqueta(titulo, "paso"))
    return marco, lay


class OpcionRuta(QFrame):
    elegida = Signal()

    def mousePressEvent(self, evento):
        self.elegida.emit()


ESCALAS_LETRA = (0.9, 1.0, 1.15, 1.3, 1.5)  # tamaños que se eligen con los botones A− / A+


def estilo_escalado(escala=1.0):
    """La hoja de estilo con todos los tamaños de letra multiplicados por `escala`."""
    return re.sub(r"font-size: (\d+)px",
                  lambda m: f"font-size: {round(int(m.group(1)) * escala)}px", ESTILO)


def aplicar_tema_claro(app, escala=1.0):
    app.setStyle("Fusion")
    p = QPalette()
    for rol, color in ((QPalette.Window, C["fondo"]), (QPalette.WindowText, C["texto"]),
                       (QPalette.Base, "#ffffff"), (QPalette.AlternateBase, C["fondo"]),
                       (QPalette.Text, C["texto"]), (QPalette.Button, "#ffffff"),
                       (QPalette.ButtonText, C["texto"]), (QPalette.Highlight, C["primario"]),
                       (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, C["texto"]),
                       (QPalette.ToolTipText, "#ffffff"), (QPalette.PlaceholderText, "#94a3b8")):
        p.setColor(rol, QColor(color))
    app.setPalette(p)
    app.setStyleSheet(estilo_escalado(escala))
