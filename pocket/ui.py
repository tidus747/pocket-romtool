"""Desktop controls and presentation."""

from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QThread, QTimer, Signal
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
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .catalog import LABELS, SKIP, image_bytes, label as system_label, validate_text
from .storage import relative
from .i18n import tr
from .providers import download, lookup
from .trust import UnknownHost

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
QPushButton#primary:disabled {background:#25313a;color:#9daab9;}
QPushButton#nav {text-align:left;background:transparent;border:none;padding:6px;color:#c5cfdd;}
QPushButton#nav:checked {background:#304732;color:#c7ff90;font-weight:bold;}
QPushButton#nav:hover {background:#273543;}
QListWidget#systems {border:1px solid #334052;border-radius:6px;outline:0;}
QListWidget#systems::item {padding:5px;}
QListWidget#systems::item:selected {background:#253b33;color:white;}
QListWidget#systems::indicator {width:13px;height:13px;border:1px solid #71869d;border-radius:3px;}
QListWidget#systems::indicator:checked {background:#b9fa79;border:2px solid #527352;}
QTableView {border:0;outline:0;selection-background-color:#253b33;selection-color:white;alternate-background-color:#141a21;}
QTableView::item {border-bottom:1px solid #202934;padding:3px;}
QHeaderView::section {background:#101419;border:none;border-bottom:1px solid #334052;color:#95a5b9;padding:7px 2px;font-size:11px;font-weight:bold;}
QScrollBar:vertical {background:#151b23;width:9px;}
QScrollBar::handle:vertical {background:#425367;min-height:20px;border-radius:4px;}
QScrollArea {border:0;}
QToolTip {color:white;background:#202935;}
"""


class Cancelled(Exception):
    pass


class Job(QThread):
    result = Signal(object)
    failure = Signal(str)
    step = Signal(str)
    challenge = Signal(object)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn
        self.latest = None

    def run(self):
        last = 0
        previous = ""

        def update(text):
            nonlocal last, previous
            if self.isInterruptionRequested():
                raise Cancelled
            now = monotonic()
            self.latest = (now, text)
            scope = text.partition("\n")[0]
            if now - last >= 0.08 or ("\n" in text and scope != previous):
                self.step.emit(text)
                last, previous = now, scope

        try:
            self.result.emit(self.fn(update))
        except Cancelled:
            pass
        except UnknownHost as exc:
            self.challenge.emit(exc)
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


class Activity(Dialog):
    """Show the current read even when the underlying dialog is modal."""

    def __init__(self, parent, title, job, cancellable, inline=None):
        super().__init__(parent, title)
        self.job = job
        self.cancelled = False
        self.change_scope = False
        if inline is None:
            self.setWindowFlag(Qt.WindowCloseButtonHint, False)
            self.setWindowModality(Qt.WindowModal)
            self.setFixedWidth(510)
        else:
            self.setWindowFlags(Qt.Widget)
            self.layout_.setContentsMargins(40, 25, 40, 25)
            self.layout_.insertStretch(0)
            inline.addWidget(self)
            inline.setCurrentWidget(self)
            self.finished.connect(lambda: inline.setCurrentIndex(0))
        self.detail = label(tr("Esperando respuesta…"))
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(52)
        self.layout_.addWidget(self.detail)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setFixedHeight(8)
        bar.setStyleSheet(
            "QProgressBar {background:#283744;border:0} QProgressBar::chunk {background:#b9fa79}"
        )
        self.layout_.addWidget(bar)
        self.clock = label("", "sub")
        self.stop = button(tr("Cancelar lectura"), self.cancel)
        self.stop.setVisible(cancellable)
        self.layout_.addWidget(row(self.clock, None, self.stop))
        if inline is not None:
            self.layout_.addStretch()
        self.shown = None
        self.start = self.last = monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.tick()
        job.step.connect(self.update_detail)

    def update_detail(self, message):
        self.tick()

    def tick(self):
        # If a slow read followed the last throttled signal immediately,
        # display the actual stage rather than the previous directory.
        latest = self.job.latest
        if not self.cancelled and latest and latest is not self.shown:
            self.shown = latest
            self.last, message = latest
            fm = self.detail.fontMetrics()
            self.detail.setText(
                "\n".join(
                    fm.elidedText(line, Qt.ElideMiddle, max(400, self.width() - 100))
                    for line in message.splitlines()[:3]
                )
            )
        now = monotonic()
        elapsed = int(now - self.start)
        idle = int(now - self.last)
        text = tr("Tiempo") + f"  {elapsed // 60:02}:{elapsed % 60:02}"
        if idle >= 5:
            text += tr(" · sin novedades desde hace {} s").format(idle)
        self.clock.setText(text)

    def offer_systems(self):
        self.choose = button(tr("Elegir sistemas…"), self.choose_instead)
        self.layout_.addWidget(self.choose)

    def choose_instead(self):
        self.change_scope = True
        self.cancel()

    def cancel(self):
        self.cancelled = True
        if hasattr(self, "choose"):
            self.choose.setEnabled(False)
        self.job.requestInterruption()
        self.stop.setEnabled(False)
        self.detail.setText(tr("Cancelando al terminar la lectura actual…"))

    def reject(self):
        if self.stop.isVisible() and self.stop.isEnabled():
            self.cancel()


def scope_names(text):
    if not text.strip():
        return []
    names = [name.strip() for name in text.split(",")]
    for name in names:
        if not name or name.startswith(".") or "/" in name or name.lower() in SKIP:
            raise ValueError(
                tr("Usa nombres de carpetas de sistemas, por ejemplo psx, gba.")
            )
        relative(name)
    return list(dict.fromkeys(names))


class SystemPicker(Dialog):
    """An empty scope means all. Only an explicit button can choose that here."""

    def __init__(self, parent, names, current):
        super().__init__(parent, tr("Elegir sistemas"))
        self.resize(490, 500)
        self.systems = list(current)
        self.search = line("", tr("Buscar por sistema o carpeta…"))
        self.layout_.addWidget(self.search)
        self.folders = QListWidget()
        self.folders.setObjectName("systems")
        self.layout_.addWidget(self.folders)
        self.items = {}
        for name in sorted(
            set(names or LABELS) | set(current), key=lambda s: (system_label(s), s)
        ):
            item = QListWidgetItem(f"{system_label(name)}   ·   {name}", self.folders)
            item.setCheckState(Qt.Checked if name in current else Qt.Unchecked)
            self.items[name] = item
        self.summary = label("", "sub")
        self.summary.setWordWrap(True)
        self.layout_.addWidget(self.summary)
        self.apply = button(
            tr("Usar selección"), lambda: self.finish(self.checked()), "primary"
        )
        self.all = button(tr("Todos"), lambda: self.finish([]))
        self.layout_.addWidget(
            row(
                button(tr("Cancelar"), self.reject),
                self.all,
                None,
                self.apply,
            )
        )
        self.search.textChanged.connect(self.filter_items)
        self.folders.itemChanged.connect(self.update_selection)
        self.apply.setDefault(True)
        self.update_selection()

    def checked(self):
        return [
            name for name, item in self.items.items() if item.checkState() == Qt.Checked
        ]

    def update_selection(self):
        selected = self.checked()
        self.apply.setEnabled(bool(selected))
        text = ", ".join(selected)
        self.summary.setToolTip(text)
        self.summary.setText(
            self.summary.fontMetrics().elidedText(
                text, Qt.ElideRight, max(self.width() - 50, 350)
            )
            if selected
            else tr("Marca las carpetas que quieres leer en el PC y en las tarjetas.")
        )

    def filter_items(self, text):
        for item in self.items.values():
            item.setHidden(text.casefold() not in item.text().casefold())

    def finish(self, systems):
        self.systems = systems
        self.accept()


class Connection(Dialog):
    def __init__(self, parent, config):
        super().__init__(parent, tr("Conectar biblioteca"))
        self.on_connect = None
        self.setMinimumWidth(530)
        self.layout_.setSpacing(7)
        form = QFormLayout()
        form.setVerticalSpacing(3)
        self.layout_.addLayout(form)
        profiles = parent.config.get("profiles", {})
        self.loaded = config
        self.profiles = QComboBox()
        self.profiles.addItems([tr("Última conexión")] + list(profiles))
        self.profiles.addItem(tr("＋ Nueva conexión"))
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
            ("root", tr("ROMs · SD 1"), tr("Ruta absoluta de la biblioteca")),
            ("root2", tr("ROMs · SD 2"), tr("Opcional · segunda tarjeta")),
            (
                "visual",
                tr("Recursos"),
                tr("Opcional · /roms o carpeta con themes y bgmusic"),
            ),
            (
                "es_dir",
                tr("Ajustes ES"),
                tr("Automático · ej. /home/ark/.emulationstation"),
            ),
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
                if key in ("key", "root", "root2", "visual", "es_dir")
                else field,
            )
        self.fields["es_dir"].setToolTip(
            tr(
                "Carpeta con es_settings.cfg. Prueba /home/ark/.emulationstation o /storage/.config/emulationstation."
            )
        )
        self.fields["visual"].setToolTip(
            tr(
                "Se examinan ambas SD. Añade otra ruta solo si tus recursos están fuera de ellas."
            )
        )
        self.scope = line(
            ", ".join(config.get("systems", parent.systems)), tr("Todos · ej. psx, gba")
        )
        self.scope.setClearButtonEnabled(True)
        form.addRow(
            tr("Sistemas"), row(self.scope, button(tr("Elegir…"), self.pick_systems))
        )
        self.note = label(
            tr(
                "Prueba /roms y /roms2. Busca themes y bgmusic en esas rutas. Diagnóstico SSH consulta la consola sin escribir."
            ),
            "sub",
        )
        self.note.setWordWrap(True)
        self.layout_.addWidget(self.note)
        self.diagnostic = button(tr("Diagnóstico SSH"), self.probe)
        self.layout_.addWidget(self.diagnostic)
        self.end(tr("Conectar"))

        def restore(i):
            if i == self.profiles.count() - 1:
                number = 1
                while f"R36 {number}" in profiles:
                    number += 1
                data = {"profile": f"R36 {number}", "kind": self.kind.currentIndex()}
            else:
                data = profiles[self.profiles.currentText()] if i else config
            self.loaded = data
            self.kind.setCurrentIndex(data.get("kind", 0))
            self.scope.setText(", ".join(data.get("systems", [])))
            for k, field in self.fields.items():
                field.setText(data.get(k, "22" if k == "port" else ""))

        self.profiles.currentIndexChanged.connect(restore)
        self.kind.currentIndexChanged.connect(self.toggle)
        self.toggle()

    def pick_systems(self):
        parent = self.parent()
        try:
            config = self.config()
        except ValueError as exc:
            return warn(self, exc)
        secret = self.fields["password"].text()
        parent.pick_systems(
            self,
            config["systems"],
            lambda names: self.scope.setText(", ".join(names)),
            config,
            secret,
        )

    def accept(self):
        if self.on_connect:
            self.on_connect()
        else:
            super().accept()

    def browse(self, key):
        if self.kind.currentIndex() or key == "key":
            return choose(self.fields[key], self, key == "key")
        import stat
        from pathlib import PurePosixPath

        from PySide6.QtWidgets import QInputDialog

        parent = self.parent()
        try:
            config = self.config()
        except ValueError as exc:
            return warn(self, exc)
        secret = self.fields["password"].text()
        start = config[key] or "/"
        if key == "es_dir" and start.endswith("/es_settings.cfg"):
            start = str(PurePosixPath(start).parent)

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

            self.parent().work(tr("Explorando"), load, pick, self, activity=True)

        show(start)

    def toggle(self):
        self.diagnostic.setEnabled(not self.kind.currentIndex())
        for k in ("host", "port", "user", "key", "password"):
            self.fields[k].setEnabled(not self.kind.currentIndex())

    def config(self):
        current = dict(
            kind=self.kind.currentIndex(),
            systems=scope_names(self.scope.text()),
            **{k: f.text().strip() for k, f in self.fields.items() if k != "password"},
        )

        if self.loaded.get("profile_key") and current["profile"] == self.loaded.get(
            "profile"
        ):
            current["profile_key"] = self.loaded["profile_key"]
        return current

    def probe(self):
        from .storage import probe

        if self.kind.currentIndex():
            return

        parent = self.parent()

        def read(_):
            with parent.login(self.config_cache, secret) as ssh:
                return probe(ssh)

        try:
            self.config_cache = self.config()
        except ValueError as exc:
            return warn(self, exc)
        secret = self.fields["password"].text()
        self.parent().work(
            tr("Diagnóstico"),
            read,
            lambda txt: self.parent().report(tr("Diagnóstico"), txt),
            self,
            activity=True,
        )


class Editor(Dialog):
    def __init__(self, parent, game, art):
        super().__init__(parent, tr("Editar ficha"))
        self.game = game
        self.pics = {}
        self.layout_.addWidget(label(game.path, "sub"))
        self.art = label()
        self.art.setFixedHeight(155)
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
                    tr("Portada"),
                    lambda _: download(url),
                    self.show_pic,
                    self,
                    activity=True,
                )

        self.parent().work(
            provider,
            lambda _: lookup(self.game, provider),
            results,
            self,
            activity=True,
        )

    def accept(self):
        try:
            self.values()
        except ValueError as exc:
            return warn(self, exc)
        super().accept()

    def values(self):
        validate_text({"name": self.name.text(), "desc": self.desc.toPlainText()})
        values = dict(
            name=self.name.text().strip(), desc=self.desc.toPlainText().strip()
        )
        if self.rating.text().strip():
            try:
                rating = float(self.rating.text().replace(",", ".")) / 10
                if not 0 <= rating <= 1:
                    raise ValueError
            except ValueError:
                raise ValueError(tr("La nota debe estar entre 0 y 10.")) from None
            values["rating"] = str(rating)
        return values
