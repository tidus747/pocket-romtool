"""Desktop controls and presentation."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .catalog import image_bytes
from .i18n import tr
from .providers import download, lookup

COLORS = {
    "pc": "#8bbaff",
    "device": "#d6a5ff",
    "equal": "#bcf775",
    "unchecked": "#b3c2d0",
    "conflict": "#ff917d",
    "blocked": "#ffc773",
}
STATES = {}
FIELDS = {}


def translate_labels():
    STATES.update(
        {
            "pc": tr("Solo PC"),
            "device": tr("Solo consola"),
            "unchecked": tr("Por verificar"),
            "equal": tr("Igual"),
            "conflict": tr("Conflicto"),
            "blocked": tr("Revisar"),
        }
    )
    FIELDS.update(
        {
            "image": tr("Portada"),
            "thumbnail": tr("Miniatura"),
            "rating": tr("Nota"),
            "desc": tr("Sinopsis"),
        }
    )


STYLE = """
* { font-family: "DejaVu Sans"; font-size: 13px; color: #e8edf6; }
QWidget { background: #101419; }
QWidget#side, QWidget#side QLabel, QWidget#info, QWidget#info QLabel { background: #181e26; }
QLabel { background:transparent; }
QLabel#brand {color:#b9fa79;font-size:20px; font-weight:bold;}
QLabel#title {font-size:23px;font-weight:bold;}
QLabel#sub {color:#99a9b9;font-size:12px;}
QLabel#caps {color:#92a3b8;font-size:11px; font-weight:bold;letter-spacing:1px;}
QLabel#heading {font-weight:bold;font-size:17px;}
QLabel#green {color:#b9fa79;font-weight:bold;}
QPushButton, QLineEdit, QComboBox, QTextEdit { background:#202935; border-radius:6px; border:1px solid #334052;padding:8px; }
QPushButton:hover, QComboBox:hover {background:#324255;}
QPushButton:disabled {color:#728191;}
QPushButton#primary {background:#b9fa79;color:#152417;font-weight:bold;border:0;padding:10px;}
QPushButton#primary:hover {background:#d1ffa5;}
QPushButton#nav {text-align:left;background:transparent;border:none;padding:6px;color:#c5cfdd;}
QPushButton#nav:checked {background:#304732;color:#c7ff90;font-weight:bold;}
QPushButton#nav:hover {background:#273543;}
QTableWidget {border:0;outline:0;selection-background-color:#253b33;selection-color:white;alternate-background-color:#141a21;}
QTableWidget::item {border-bottom:1px solid #202934;padding:3px;}
QHeaderView::section {background:#101419;border:none;border-bottom:1px solid #334052;color:#95a5b9;padding:7px 2px;font-size:11px;font-weight:bold;}
QScrollBar:vertical {background:#151b23;width:9px;}
QScrollBar::handle:vertical {background:#425367;min-height:20px;border-radius:4px;}
QScrollArea {border:0;}
QToolTip {color:white;background:#202935;}
"""


class Job(QThread):
    result = Signal(object)
    failure = Signal(str)
    step = Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.result.emit(self.fn(self.step.emit))
        except Exception as exc:
            self.failure.emit(str(exc) or type(exc).__name__)


def label(text="", style=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    return w


def button(text, fn, style=""):
    w = QPushButton(text)
    w.clicked.connect(lambda: fn())
    w.setObjectName(style)
    return w


def line(text="", hint=""):
    w = QLineEdit(text)
    w.setPlaceholderText(hint)
    return w


def box(horizontal=False, style="", margin=0, space=8):
    w = QWidget()
    w.setObjectName(style)
    lay = (QHBoxLayout if horizontal else QVBoxLayout)(w)
    lay.setContentsMargins(margin, margin, margin, margin)
    lay.setSpacing(space)
    return w, lay


def row(*items):
    w, layout = box(True)
    for item in items:
        if item:
            layout.addWidget(item)
        else:
            layout.addStretch()
    return w


def image(w, blob, width=200, height=226):
    w.clear()
    pix = QPixmap()
    if blob and pix.loadFromData(blob):
        w.setPixmap(
            pix.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
    else:
        w.setText(tr("Sin imagen"))
    w.setAlignment(Qt.AlignCenter)


def ask(parent, title, text):
    msg = QMessageBox(parent)
    msg.setWindowTitle(title)
    msg.setTextFormat(Qt.PlainText)
    msg.setText(text)
    msg.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
    msg.setDefaultButton(QMessageBox.Cancel)
    return msg.exec() == QMessageBox.Yes


def warn(parent, text):
    w = QMessageBox(parent)
    w.setTextFormat(Qt.PlainText)
    w.setText(str(text)[:2500])
    w.exec()


def choose(field, parent, file=False):
    path = (
        QFileDialog.getOpenFileName(parent, tr("Clave SSH"))[0]
        if file
        else QFileDialog.getExistingDirectory(parent, tr("Carpeta"), field.text())
    )
    if path:
        field.setText(path)


def user_image(parent):
    path = QFileDialog.getOpenFileName(
        parent, tr("Imagen"), "", tr("Imágenes (*.png *.jpg *.jpeg *.bmp *.webp)")
    )[0]
    if path:
        if Path(path).stat().st_size > 24000000:
            raise ValueError(tr("Máximo 24 MB"))
        return image_bytes(Path(path).read_bytes(), 4500)


class Dialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setSpacing(12)
        self.layout_.addWidget(label(title, "heading"))
        self.setMinimumWidth(440)

    def end(self, text=tr("Aceptar")):
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(text)
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.layout_.addWidget(buttons)


class Connection(Dialog):
    def __init__(self, parent, config):
        super().__init__(parent, tr("Conectar biblioteca"))
        form = QFormLayout()
        self.layout_.addLayout(form)
        profiles = parent.config.get("profiles", {})
        self.profiles = QComboBox()
        self.profiles.addItems([tr("Última conexión")] + list(profiles))
        form.addRow(tr("Recuperar"), self.profiles)
        self.kind = QComboBox()
        self.kind.addItems(["SSH / SFTP", tr("SD o USB montado")])
        self.kind.setCurrentIndex(config.get("kind", 0))
        form.addRow(tr("Transporte"), self.kind)
        self.fields = {}
        for key, text, hint in [
            ("profile", tr("Perfil"), tr("Mi R36 Plus")),
            ("host", tr("Equipo"), tr("IP o nombre")),
            ("port", tr("Puerto"), "22"),
            ("user", tr("Usuario"), tr("Usuario de la consola")),
            ("key", tr("Clave privada"), tr("Opcional · agente SSH por defecto")),
            ("password", tr("Contraseña"), tr("Opcional · solo esta sesión")),
            ("root", tr("Carpeta de ROMs"), tr("Ruta absoluta de la biblioteca")),
            ("visual", tr("Recursos"), tr("Opcional · carpeta con themes o splash")),
        ]:
            field = self.fields[key] = line(
                config.get(key, "22" if key == "port" else ""), hint
            )
            if key == "password":
                field.setEchoMode(QLineEdit.Password)
            form.addRow(
                text,
                row(
                    field,
                    button("…", lambda k=key: self.browse(k)),
                )
                if key in ("key", "root", "visual")
                else field,
            )
        self.note = label(
            tr(
                "Primero verifica la huella con OpenSSH. Usa Diagnóstico para localizar las carpetas sin escribir en la consola."
            ),
            "sub",
        )
        self.note.setWordWrap(True)
        self.layout_.addWidget(self.note)
        self.layout_.addWidget(button(tr("Diagnóstico SSH"), self.probe))
        self.end(tr("Conectar"))

        def restore(i):
            data = profiles[self.profiles.currentText()] if i else config
            self.kind.setCurrentIndex(data.get("kind", 0))
            for k, field in self.fields.items():
                field.setText(data.get(k, "22" if k == "port" else ""))

        self.profiles.currentIndexChanged.connect(restore)
        self.kind.currentIndexChanged.connect(self.toggle)
        self.toggle()

    def browse(self, key):
        if self.kind.currentIndex() or key == "key":
            return choose(self.fields[key], self, key == "key")
        import stat
        from pathlib import PurePosixPath

        from PySide6.QtWidgets import QInputDialog

        parent = self.parent()
        config = self.config()
        secret = self.fields["password"].text()
        start = config[key] or "/"

        def show(path):
            def load(_):
                with parent.login(config, secret) as ssh, ssh.open_sftp() as sftp:
                    sftp.get_channel().settimeout(25)
                    return sorted(
                        a.filename
                        for a in sftp.listdir_attr(path)
                        if stat.S_ISDIR(a.st_mode)
                        and "/" not in a.filename
                        and a.filename not in (".", "..")
                    )

            def pick(names):
                options = [tr("✓ Usar esta carpeta"), ".."] + names
                item, ok = QInputDialog.getItem(
                    self, tr("Explorar por SFTP"), path, options, 0, False
                )
                if not ok:
                    return
                if item == options[0]:
                    self.fields[key].setText(path)
                else:
                    show(
                        str(
                            PurePosixPath(path).parent
                            if item == ".."
                            else PurePosixPath(path) / item
                        )
                    )

            self.parent().work(tr("Explorando"), load, pick, self)

        show(start)

    def toggle(self):
        for k in ("host", "port", "user", "key", "password"):
            self.fields[k].setEnabled(not self.kind.currentIndex())

    def config(self):
        return dict(
            kind=self.kind.currentIndex(),
            **{k: f.text().strip() for k, f in self.fields.items() if k != "password"},
        )

    def probe(self):
        from .storage import probe

        if self.kind.currentIndex():
            return

        parent = self.parent()

        def read(_):
            with parent.login(self.config_cache, self.secret) as ssh:
                return probe(ssh)

        self.config_cache = self.config()
        self.secret = self.fields["password"].text()
        self.parent().work(
            tr("Diagnóstico"),
            read,
            lambda txt: self.parent().report(tr("Diagnóstico"), txt),
            self,
        )


class Editor(Dialog):
    def __init__(self, parent, game, art):
        super().__init__(parent, tr("Editar ficha"))
        self.game = game
        self.pics = {}
        self.layout_.addWidget(label(game.path, "sub"))
        self.art = label()
        image(self.art, art, 140, 155)
        self.layout_.addWidget(self.art)
        self.layout_.addWidget(
            row(
                button(tr("Elegir portada"), self.pick),
                button("Libretro", lambda: self.find("libretro")),
                button("IGDB", lambda: self.find("igdb")),
            )
        )
        self.name = line(game.name)
        try:
            score = str(round(float(game.data["rating"]) * 10, 3))
        except (KeyError, ValueError):
            score = ""
        self.rating = line(
            score,
            "0 – 10",
        )
        self.desc = QTextEdit()
        self.desc.setPlainText(game.data.get("desc", ""))
        self.desc.setMaximumHeight(108)
        form = QFormLayout()
        form.addRow(tr("Título"), self.name)
        form.addRow(tr("Nota / 10"), self.rating)
        form.addRow(tr("Sinopsis"), self.desc)
        self.layout_.addLayout(form)
        self.layout_.addWidget(
            label(
                tr(
                    "Una portada nueva también genera la miniatura.\nCierra EmulationStation antes de guardar en la consola."
                ),
                "sub",
            )
        )
        self.end(tr("Guardar con copia"))

    def pick(self):
        try:
            self.show_pic(user_image(self))
        except Exception as exc:
            warn(self, exc)

    def show_pic(self, blob):
        if blob:
            self.pics = dict(image=blob, thumbnail=blob)
            image(self.art, blob, 140, 155)

    def find(self, provider):
        from PySide6.QtWidgets import QInputDialog

        def results(items):
            if not items:
                return warn(self, tr("Sin resultados"))
            names = [a[0] for a in items]
            selection, ok = QInputDialog.getItem(
                self, provider, tr("Confirma juego y edición"), names, 0, False
            )
            if not ok:
                return
            _, values, url = items[names.index(selection)]
            if not self.desc.toPlainText():
                self.desc.setPlainText(values.get("desc", ""))
            if not self.rating.text() and "rating" in values:
                self.rating.setText(str(round(float(values["rating"]) * 10, 2)))
            if url and (
                not self.game.art.get("image")
                or ask(
                    self,
                    tr("Portada"),
                    tr("¿Previsualizar otra portada en lugar de la existente?"),
                )
            ):
                self.parent().work(
                    tr("Portada"), lambda _: download(url), self.show_pic, self
                )

        self.parent().work(
            provider, lambda _: lookup(self.game, provider), results, self
        )

    def values(self):
        values = dict(
            name=self.name.text().strip(), desc=self.desc.toPlainText().strip()
        )
        if self.rating.text().strip():
            values["rating"] = str(float(self.rating.text().replace(",", ".")) / 10)
        return values
