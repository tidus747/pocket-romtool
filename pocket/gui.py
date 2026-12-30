"""One catalogue with two independent sources. All bulk I/O runs off the GUI thread."""

import json
import sqlite3
from datetime import datetime
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QMainWindow,
    QPlainTextEdit,
    QScrollArea,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
)

from . import i18n, panels, storage, devices
from .library import Library, Snapshot
from .cards import available_systems, open_cards, read_libraries
from .catalog import (
    apply_metadata,
    execute,
    export,
    image_bytes,
    plan,
    sort_key,
)
from .catalog import label as system_label
from .custom import assets, prepare
from .personalize import open_resources
from .i18n import tr
from .storage import Store, connect
from .ui import (
    COLORS,
    FIELDS,
    STATES,
    STYLE,
    Activity,
    Connection,
    Dialog,
    Editor,
    Job,
    SystemPicker,
    ask,
    box,
    button,
    image,
    label,
    line,
    row,
    translate_labels,
    user_image,
    warn,
)


def size(n):
    for unit in ["B", "KiB", "MiB", "GiB"]:
        if n < 1024 or unit == "GiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


class LibraryRows(QAbstractTableModel):
    """Keep row keys only. Format visible cells on demand."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.paths = []
        self.columns = 5
        self.titles = [
            tr("  TÍTULO"),
            tr("SISTEMA"),
            tr("ESTADO"),
            tr("NOTA"),
            tr("FALTA"),
            "SD",
        ]

    def replace(self, paths, combined):
        self.beginResetModel()
        self.paths = paths
        self.columns = 6 if combined else 5
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.paths)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.columns

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.titles[section]

    def data(self, index, role):
        if not index.isValid() or role not in (
            Qt.DisplayRole,
            Qt.ForegroundRole,
            Qt.ToolTipRole,
        ):
            return None
        w = self.window
        path = self.paths[index.row()]
        col = index.column()
        r = w.preferred(path)[1]
        if role == Qt.ToolTipRole:
            if col == 4:
                return ", ".join(FIELDS[k] for k in r.missing) or tr("Completa")
            return path
        if role == Qt.ForegroundRole:
            if col == 0:
                return None
            if col == 2:
                return QColor(COLORS[w.states[path]])
            if col == 4:
                return QColor("#ffbc84" if r.missing else "#a5ed8f")
            return QColor({1: "#9aa9bc", 3: "#f7cf71", 5: "#8bbaff"}[col])
        if col == 0:
            return " " + r.display_name
        if col == 1:
            return r.system.upper()
        if col == 2:
            return STATES[w.states[path]]
        if col == 3:
            try:
                return f"{float(r.data.get('rating', '')) * 10:.1f}"
            except ValueError:
                return "·"
        if col == 4:
            return " ".join(FIELDS[k][0] for k in r.missing) or "✓"
        return w.card_info(path).replace("SD ", "").replace(" + ", "+")


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        translate_labels()
        self.setWindowTitle("Pocket ROMtool")
        self.resize(1240, 716)
        self.setMinimumSize(1040, 610)
        self.pc = self.device = self.visual = self.ssh = None
        self.left, self.right, self.states, self.errors = {}, {}, {}, []
        self.cards, self.views = [], []
        self.resources = None
        self.resource_stores = {}
        self.library = None
        self.offline = False
        self.cached_systems = set()
        self.live_only = []
        self.cover_cache = OrderedDict()
        self.preview_store = None
        self.editor = None
        self.visible = []
        self.system = None
        self.busy = False
        self.config_path = (
            Path(QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation))
            / "profiles.json"
        )
        try:
            self.config = json.loads(self.config_path.read_text())
        except (OSError, ValueError):
            self.config = {}
        self.systems = tuple(self.config.get("systems", ()))
        self.temp = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        central, layout = box(True, space=0)
        self.setCentralWidget(central)
        side, s = box(style="side", margin=14, space=6)
        side.setFixedWidth(216)
        layout.addWidget(side)
        switch = button("EN" if i18n.LANG == "es" else "ES", self.language)
        switch.setFixedWidth(44)
        s.addWidget(row(label("▣  Pocket", "brand"), None, switch))
        s.addWidget(label(" R O M T O O L    /   0.2.8", "caps"))
        s.addSpacing(2)
        self.open_button = button(tr("＋  Abrir carpeta PC"), self.open_pc)
        s.addWidget(self.open_button)
        self.conn = button(tr("Conectar R36"), self.connect_dialog)
        s.addWidget(self.conn)
        self.manager = button(tr("Consolas"), self.open_manager)
        s.addWidget(self.manager)
        self.status = label(tr("Sin conexión"), "sub")
        s.addWidget(self.status)
        self.card = QComboBox()
        self.card.setMinimumContentsLength(8)
        self.card.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.card.currentIndexChanged.connect(self.choose_card)
        s.addWidget(self.card)
        self.card.hide()
        s.addSpacing(3)
        self.scope_button = button("", self.change_systems)
        self.update_scope_button()
        s.addWidget(self.scope_button)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.menu, self.links = box(style="side", space=2)
        scroll.setWidget(self.menu)
        s.addWidget(scroll, 1)
        for txt, fn in [
            (tr("Partidas y slots"), lambda: panels.open_saves(self)),
            (tr("Imágenes y temas"), lambda: open_resources(self)),
            (tr("Música del menú"), lambda: open_resources(self, music=True)),
            ("Pocket Tools", lambda: self.on_card(lambda: panels.scripts(self))),
            (tr("Copias y restauración"), self.backups),
            (tr("Diagnóstico XML"), self.doctor),
            (tr("Exportar CSV / JSON"), self.save),
        ]:
            action = button(txt, fn, "nav")
            s.addWidget(action)
            if fn not in (self.doctor, self.save):
                self.live_only.append(action)
        center, c = box(margin=16, space=12)
        layout.addWidget(center, 1)
        self.title = label(tr("Biblioteca"), "title")
        self.reload = button(tr("Actualizar"), self.reload_source)
        self.verify_button = button(tr("Verificar"), lambda: self.refresh(True))
        self.live_only.append(self.verify_button)
        self.syncbtn = button(tr("Revisar copia →"), self.sync, "primary")
        c.addWidget(
            row(
                self.title,
                None,
                self.reload,
                self.verify_button,
                self.syncbtn,
            )
        )
        self.stats = label(tr("Abre tu carpeta de ROMs o conecta una consola."), "sub")
        c.addWidget(self.stats)
        self.cache_note = label("", "green")
        self.cache_note.hide()
        c.addWidget(self.cache_note)
        self.query = line("", tr("Buscar título o archivo…"))
        self.query.setClearButtonEnabled(True)
        self.filter = QComboBox()
        self.filter.addItems([tr("Todos los estados")] + list(STATES.values()))
        self.pending = QComboBox()
        self.pending.addItems(
            [tr("Todos los datos"), tr("Incompletos")]
            + [tr("Sin ") + v.lower() for v in FIELDS.values()]
            + [tr("Listas M3U"), tr("Discos pendientes")]
        )
        for control in (self.filter, self.pending):
            control.currentIndexChanged.connect(self.render)
        self.query.textChanged.connect(self.render)
        c.addWidget(row(self.query, self.filter, self.pending))
        self.table = t = QTableView()
        self.library_rows = LibraryRows(self)
        t.setModel(self.library_rows)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setAlternatingRowColors(True)
        t.setShowGrid(False)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(40)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.horizontalHeader().setMinimumSectionSize(35)
        for i, width in enumerate([0, 80, 113, 60, 101]):
            if i:
                t.setColumnWidth(i, width)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.selectionModel().selectionChanged.connect(self.selection)
        t.doubleClicked.connect(lambda _: self.edit())
        c.addWidget(t, 1)
        self.bottom = label(
            tr("Selecciona con Ctrl o Mayús para preparar un lote."), "sub"
        )
        c.addWidget(self.bottom)
        info, d = box(style="info", margin=15, space=9)
        info.setFixedWidth(246)
        layout.addWidget(info)
        self.side = QComboBox()
        self.side.addItems([tr("Ficha preferente · PC"), tr("Ficha preferente · R36")])
        self.side.currentIndexChanged.connect(self.render)
        d.addWidget(self.side)
        self.cover = label(tr("Sin portada"), "sub")
        self.cover.setFixedHeight(195)
        self.cover.setAlignment(Qt.AlignCenter)
        d.addWidget(self.cover)
        self.name = label(tr("Tu colección"), "heading")
        self.meta = label("PC  /  R36", "green")
        self.path = label("", "sub")
        self.path.setWordWrap(True)
        self.desc = label(
            tr(
                "Cada subcarpeta de la biblioteca representa una consola. Prueba con gba, psx o snes."
            ),
            "sub",
        )
        self.desc.setWordWrap(True)
        self.desc.setAlignment(Qt.AlignTop)
        self.gaps = label("", "sub")
        self.gaps.setWordWrap(True)
        for w in (self.name, self.meta, self.path, self.desc, self.gaps):
            w.setMaximumWidth(215)
            d.addWidget(w, 1 if w == self.desc else 0)
        self.disc_button = button("", self.show_discs)
        self.disc_button.hide()
        d.addWidget(self.disc_button)
        self.edit_button = button(tr("Editar ficha y portada"), self.edit)
        self.game_saves = button(
            tr("Partidas del juego"), lambda: panels.open_saves(self, True)
        )
        d.addWidget(self.edit_button)
        d.addWidget(self.game_saves)
        self.live_only.extend([self.edit_button, self.game_saves])
        self.direction = QComboBox()
        self.direction.addItems([tr("Copiar  PC  →  R36"), tr("Copiar  R36  →  PC")])
        d.addWidget(self.direction)
        self.live_only.append(self.direction)
        self.build_menu()

    def language(self):
        if self.busy:
            return
        if getattr(self, "art_job", None) and self.art_job.isRunning():
            self.art_job.finished.connect(self.language)
            return
        lang = "en" if i18n.LANG == "es" else "es"
        if not self.temp:
            try:
                i18n.PREFERENCE.parent.mkdir(parents=True, exist_ok=True)
                i18n.PREFERENCE.write_text(lang)
            except OSError as exc:
                return warn(self, exc)
        i18n.configure(lang)
        # Rebuild translated controls while retaining the same open device and demo.
        self.timer.stop()
        w = Window()
        QApplication.instance().window = w
        w.setGeometry(self.geometry())
        w.pc, w.device, w.visual, w.ssh, w.temp = (
            self.pc,
            self.device,
            self.visual,
            self.ssh,
            self.temp,
        )
        w.library = self.library
        w.system = self.system
        w.systems = self.systems
        w.resources = self.resources
        w.resource_stores = self.resource_stores
        w.preview_store = self.preview_store
        w.set_cards(self.cards, self.card.currentIndex())
        self.ssh = self.temp = None
        if w.temp:
            w.open_button.setEnabled(False)
            w.conn.setEnabled(False)
        w.show()
        self.close()
        self.deleteLater()
        if self.offline:
            w.restore_library()
        else:
            w.refresh(bool(w.temp))

    def work(
        self,
        title,
        fn,
        done,
        owner=None,
        *,
        activity=False,
        cancellable=False,
        inline=None,
        allow_scope=False,
    ):
        if self.busy:
            return
        self.busy = True
        self.timer.stop()
        owner = owner or self.centralWidget()
        owner.setEnabled(False)
        self.bottom.setText(title + "…")
        job = Job(fn, self)
        self.job = job
        dialog = (
            Activity(owner.window(), title, job, cancellable, inline)
            if activity or inline is not None
            else None
        )
        if dialog:
            if allow_scope:
                dialog.offer_systems()
            dialog.setEnabled(True)
            dialog.show()
        challenges = []
        job.challenge.connect(challenges.append)
        result = []
        errors = []
        job.result.connect(result.append)
        job.failure.connect(errors.append)
        job.step.connect(
            lambda s: self.bottom.setText(
                self.bottom.fontMetrics().elidedText(
                    str(s).replace("\n", " · "),
                    Qt.ElideMiddle,
                    max(260, self.bottom.width() - 8),
                )
            )
        )

        def finish():
            if dialog:
                dialog.timer.stop()
                dialog.accept()
                dialog.deleteLater()
            self.busy = False
            owner.setEnabled(True)
            self.bottom.setText(tr("Listo"))
            job.fn = None
            job.deleteLater()
            if challenges:
                challenge = challenges[0]
                message = (
                    str(challenge)
                    + "\n\n"
                    + tr(
                        "Compara esta huella con la de la consola por otro medio. ¿Coincide y quieres guardarla para futuras conexiones?"
                    )
                )
                if ask(owner, tr("Primera conexión SSH"), message):
                    try:
                        challenge.remember()
                    except Exception as exc:
                        return warn(owner, exc)
                    self.work(
                        title,
                        fn,
                        done,
                        owner,
                        activity=activity,
                        cancellable=cancellable,
                        inline=inline,
                        allow_scope=allow_scope,
                    )
                return
            if dialog and dialog.cancelled:
                self.bottom.setText(
                    tr("Lectura cancelada. Pulsa Actualizar para reintentar.")
                )
                if dialog.change_scope:
                    self.change_systems()
                return
            if errors:
                return warn(owner, errors[0])
            try:
                done(result[0])
            except Exception as exc:
                warn(owner, exc)

        job.finished.connect(finish)
        job.start()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        self.timer.stop()
        if getattr(self, "art_job", None) and self.art_job.isRunning():
            event.ignore()
            self.art_job.finished.connect(self.close)
            return
        if self.ssh:
            self.ssh.close()
        if self.temp:
            self.temp.cleanup()
        event.accept()

    def set_offline(self, offline):
        self.offline = offline
        for button_ in self.live_only:
            button_.setEnabled(not offline)
        self.syncbtn.setEnabled(False)
        self.reload.setText(tr("Abrir PC") if offline else tr("Actualizar"))
        self.reload.setToolTip(
            tr("Leer la carpeta del PC y salir del modo sin conexión.")
            if offline
            else ""
        )
        self.cache_note.hide()

    def reload_source(self):
        if not self.offline:
            return self.refresh()
        live = self.config.get("pc")
        if not live or not Path(live).is_dir():
            return self.open_pc()
        try:
            self.use_pc(Store(live))
        except (OSError, ValueError) as exc:
            warn(self, exc)

    def use_pc(self, store):
        if self.offline:
            self.set_cards([])
            self.device = self.visual = None
            self.set_offline(False)
        self.pc = store
        self.refresh()

    def restore_library(self, device_id=None):
        """Startup and disconnected browsing never open an SSH or SD handle."""
        scope = self.systems
        if device_id:
            scope = ()
        elif self.offline and self.cards:
            device_id = self.cards[0].device_id
        self.update_scope_button()

        def restore(step):
            try:
                return self.library.restore(scope, step, device_id)
            except (sqlite3.Error, ValueError, TypeError) as exc:
                self.library.warning = str(exc)
                return None

        def ready(result):
            if result is None:
                if self.offline or device_id:
                    self.bottom.setText(tr("No se pudo abrir el índice guardado."))
                    return
                path = self.config.get("pc")
                if path and Path(path).is_dir():
                    return self.use_pc(Store(path))
                if self.library.warning:
                    self.bottom.setText(tr("No se pudo abrir el índice guardado."))
                return
            self.systems = scope
            self.update_scope_button()
            self.pc, cards, left, views, self.cached_systems, checked = result
            index = self.card.currentIndex()
            self.set_offline(True)
            self.device = self.visual = None
            self.set_cards(cards, index)
            self.left, self.views = left, views
            self.cover_cache.clear()
            self.conn.setText(tr("Conectar R36"))
            self.status.setText(tr("●  Sin conexión"))
            self.status.setToolTip(str(self.library.path))
            self.update_device_label()
            stamp = datetime.fromtimestamp(checked).strftime("%Y-%m-%d %H:%M")
            self.cache_note.setText(
                tr("Solo lectura · índice desde {} · conecta para actualizar").format(
                    stamp
                )
            )
            self.cache_note.show()
            self.choose_card()
            if scope and not self.states:
                self.bottom.setText(
                    tr("Sin datos guardados para esta selección. Conecta para leerla.")
                )

        self.work(tr("Abriendo biblioteca local"), restore, ready)

    def persist(self):
        if self.temp:
            return
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", dir=self.config_path.parent, delete=False
        ) as f:
            f.write(json.dumps(self.config, indent=2))
        Path(f.name).replace(self.config_path)

    def update_device_label(self):
        device = self.cards[0].device_id if self.cards else ""
        name = devices.label_for(self.config, device) if self.cards else tr("Consolas")
        if self.cards and not device:
            name = tr("Identificar consola")
        if self.temp or self.offline and not device:
            name = tr("Consolas")
        self.manager.setText(
            self.manager.fontMetrics().elidedText(name, Qt.ElideMiddle, 161)
        )
        self.manager.setToolTip(
            tr("Consolas") + (" · " + name + "\n" + device if device else "")
        )

    def open_manager(self):
        from .device_panel import DevicePanel

        panel = DevicePanel(self)
        panel.exec()
        panel.deleteLater()

    def update_scope_button(self):
        text = ", ".join(self.systems) or tr("Todos")
        self.scope_button.setToolTip(tr("Elegir sistemas") + " · " + text)
        short = self.scope_button.fontMetrics().elidedText(text, Qt.ElideRight, 72)
        self.scope_button.setText(tr("Sistemas · {}…").format(short))

    def pick_systems(self, owner, current, apply, config=None, secret=""):
        def load(step):
            if not config:
                if self.offline:
                    return self.cached_systems
                cards = self.cards or ([self.device] if self.device else [])
                return available_systems(self.pc, cards, step)
            if not config["root"]:
                return set()
            step(config["root"])
            ssh = self.login(config, secret) if not config["kind"] else None
            cards = []
            try:
                cards = open_cards(config, ssh)
                return available_systems(None if self.offline else self.pc, cards, step)
            finally:
                for card in cards:
                    card.close()
                if ssh:
                    ssh.close()

        def show(names):
            dlg = SystemPicker(owner, names, current)
            if dlg.exec():
                apply(dlg.systems)
            dlg.deleteLater()

        self.work(
            tr("Buscando sistemas"), load, show, owner, activity=True, cancellable=True
        )

    def change_systems(self):
        def apply(names):
            self.systems = tuple(names)
            self.system = None
            self.query.clear()
            self.filter.setCurrentIndex(0)
            self.pending.setCurrentIndex(0)
            self.config["systems"] = names
            if (
                self.cards
                and not self.offline
                and not self.temp
                and (last := self.config.get("last"))
            ):
                last["systems"] = names
                self.config.setdefault("profiles", {})[devices.profile_key(last)] = last
            try:
                self.persist()
            except OSError as exc:
                warn(self, exc)
            if self.offline:
                self.restore_library()
            else:
                self.refresh()

        self.pick_systems(self.centralWidget(), self.systems, apply)

    def open_pc(self):
        p = QFileDialog.getExistingDirectory(
            self, tr("Biblioteca local"), self.config.get("pc", "")
        )
        if p:
            try:
                store = Store(p)
                self.config["pc"] = p
                self.persist()
                self.use_pc(store)
            except Exception as exc:
                warn(self, exc)

    def login(self, c, password):
        return connect(
            c["host"], c["user"], c["port"], password, c["key"], interactive=True
        )

    def connect_dialog(self):
        if self.device and not self.offline:
            if not ask(
                self, tr("Desconectar"), tr("¿Desconectar el dispositivo actual?")
            ):
                return
            if self.ssh:
                self.ssh.close()
            self.ssh = self.device = self.visual = self.resources = None
            self.preview_store = None
            self.resource_stores.clear()
            self.set_cards([])
            self.left, self.right, self.states, self.errors = {}, {}, {}, []
            self.render()
            if self.library and not self.library.warning:
                self.restore_library()
            else:
                self.refresh()
            return
        profile = self.config.get("last", {})
        if self.offline and self.cards and (device := self.cards[0].device_id):
            if profile.get("device_id") != device:
                profile = next(
                    (
                        p
                        for p in self.config.get("profiles", {}).values()
                        if p.get("device_id") == device
                    ),
                    {},
                )
        dlg = Connection(self, dict(profile, systems=list(self.systems)))
        dlg.on_connect = lambda: self.open_connection(dlg)
        dlg.exec()
        dlg.on_connect = None
        dlg.deleteLater()

    def open_connection(self, dlg):
        try:
            config = dlg.config()
        except ValueError as exc:
            return warn(dlg, exc)
        password = dlg.fields["password"].text()

        pc_path = self.config.get("pc") if self.offline else None
        previous = self.config.get("profiles", {}).get(devices.profile_key(config), {})

        def load(step):
            pc = Store(pc_path) if pc_path and Path(pc_path).is_dir() else None
            step(config["host"] if not config["kind"] else config["root"])
            ssh = self.login(config, password) if not config["kind"] else None
            try:
                step(" · ".join(filter(None, [config["root"], config["root2"]])))
                cards = open_cards(config, ssh)
                vis = Store(config["visual"], ssh) if config["visual"] else None
                step(tr("Comprobando identidad…"))
                tags = devices.inspect(cards)
                devices.check_profile(previous, tags)
                if all(tags) or not any(tags):
                    devices.attach(cards, tags)
                return ssh, cards, vis, pc, tags
            except Exception:
                if ssh:
                    ssh.close()
                raise

        def ready(result):
            ssh, cards, vis, pc, tags = result
            if any(tags) and not all(tags) and not cards[0].device_id:
                # A partially registered pair requires opt-in, even on retry.
                from .device_panel import confirm_registration

                if not confirm_registration(dlg, cards, tags):
                    if ssh:
                        ssh.close()
                    return

                def complete(step):
                    try:
                        devices.register(cards, tags, step)
                        return result
                    except Exception:
                        if ssh:
                            ssh.close()
                        raise

                return self.work(
                    tr("Vinculando tarjetas"), complete, ready, dlg, activity=True
                )
            if self.offline:
                self.pc = pc
                self.set_offline(False)
            self.ssh, self.resources = ssh, devices.scope(vis, cards)
            self.resource_stores.clear()
            devices.remember(self.config, config, cards)
            self.set_cards(cards)
            self.systems = tuple(config["systems"])
            self.config["systems"] = config["systems"]
            self.system = None
            dlg.done(1)
            try:
                self.persist()
            except OSError as exc:
                warn(self, exc)
            self.refresh()

        self.work(tr("Conectando"), load, ready, dlg, activity=True)

    @property
    def combined(self):
        return len(self.cards) == 2 and self.card.currentIndex() == 0

    def on_card(self, action):
        if self.combined:
            return warn(self, tr("Elige SD 1 o SD 2 en el panel izquierdo."))
        return action()

    def set_cards(self, cards, index=0):
        self.cards = cards
        self.update_device_label()
        self.views = []
        self.card.blockSignals(True)
        self.card.clear()
        if len(cards) == 2:
            self.card.addItem(tr("Ambas tarjetas"))
            for i, store in enumerate(cards, 1):
                self.card.addItem(f"SD {i} · {store.root}")
                self.card.setItemData(i, store.root, Qt.ToolTipRole)
            self.card.setCurrentIndex(max(0, index))
        self.card.setVisible(len(cards) == 2)
        self.card.setToolTip(self.card.currentText())
        self.card.blockSignals(False)
        if cards:
            self.device = cards[max(0, self.card.currentIndex() - 1)]
            self.visual = self.resources or self.device

    def choose_card(self, *_):
        index = max(0, self.card.currentIndex())
        if self.cards:
            self.device = self.cards[max(0, index - 1)]
            self.visual = self.resources or self.device
            self.card.setToolTip(self.card.currentText())
        if not self.views:
            return
        view = self.views[index]
        self.right, self.states, self.errors = view.rows, view.states, view.errors
        self.build_menu()
        self.render()

    def card_info(self, path):
        if len(self.cards) != 2 or not self.views:
            return ""
        if not self.combined:
            return (
                f"SD {self.card.currentIndex()}"
                if self.views[self.card.currentIndex()].contains(path)
                else ""
            )
        return " + ".join(f"SD {i}" for i in (1, 2) if self.views[i].contains(path))

    def refresh(self, verify=False):
        if self.offline:
            return self.restore_library()
        self.cache_note.hide()
        self.update_scope_button()
        systems = self.systems
        self.conn.setText(tr("Desconectar") if self.device else tr("Conectar R36"))
        self.status.setText(
            "●  "
            + (
                "R36 · SSH"
                if self.ssh
                else "SD / USB"
                if self.device
                else tr("Solo local")
            )
        )
        if self.temp:
            self.status.setText(tr("●  Demo temporal"))
        cards = self.cards or ([self.device] if self.device else [])
        self.status.setToolTip("\n".join(s.root for s in [self.pc, *cards] if s))
        started = monotonic()
        self.cover_cache.clear()
        self.left, self.right, self.states, self.errors, self.views = {}, {}, {}, [], []
        self.render()
        self.clear_menu()

        def ready(result):
            self.left, self.views = result
            if self.ssh:
                mode = (
                    "SSH + Python"
                    if all(c.backend == "SSH + Python" for c in cards)
                    else "SFTP"
                )
                self.status.setText(f"●  {mode} · {monotonic() - started:.1f} s")
                self.status.setToolTip(
                    "\n".join(f"{c.root} · {c.backend}" for c in cards)
                )
            self.choose_card()
            if self.library:
                if self.library.warning:
                    self.cache_note.setText(
                        tr("Índice local no disponible · lectura directa")
                    )
                    self.cache_note.setToolTip(self.library.warning)
                else:
                    self.cache_note.setText(
                        tr(
                            "SQLite   ·   Sistemas sin cambios  {}   ·   Actualizados  {}"
                        ).format(self.library.reused, self.library.updated)
                    )
                    self.cache_note.setToolTip(str(self.library.path))
                self.cache_note.show()
            if systems and not any(view.states for view in self.views):
                self.bottom.setText(
                    tr(
                        "Sin juegos para la selección. Revisa los nombres de carpeta en Sistemas."
                    )
                )

        self.work(
            tr("Analizando"),
            lambda step: (self.library.refresh if self.library else read_libraries)(
                self.pc, cards, verify, step, systems
            ),
            ready,
            activity=True,
            cancellable=True,
            allow_scope=True,
        )

    def clear_menu(self):
        while self.links.count():
            widget = self.links.takeAt(0).widget()
            if widget:
                widget.deleteLater()

    def build_menu(self):
        from collections import Counter

        counts = Counter(p.split("/", 1)[0] for p in self.states)
        if self.system not in counts:
            self.system = None
        self.clear_menu()
        for system in [None] + sorted(counts, key=system_label):
            title = (
                system_label(system)
                if system
                else tr("Cargados")
                if self.systems
                else tr("Todos")
            )
            n = counts[system] if system else len(self.states)
            btn = button(
                f"{title}   {n}", lambda v=system: self.choose_system(v), "nav"
            )
            btn.setCheckable(True)
            btn.setChecked(self.system == system)
            self.links.addWidget(btn)
        self.links.addStretch()

    def choose_system(self, system):
        self.system = system
        self.build_menu()
        self.render()

    def preferred(self, p):
        device = self.device
        if self.combined and self.views and p not in self.views[1].rows:
            device = self.cards[1]
        for store, rows in ((device, self.right), (self.pc, self.left))[
            :: 1 if self.side.currentIndex() else -1
        ]:
            if p in rows:
                return store, rows[p]

    def render(self, *_, focus=None):
        query = self.query.text().casefold()
        state = self.filter.currentIndex()
        pending = self.pending.currentIndex()
        self.visible = []
        for p, st in self.states.items():
            r = self.preferred(p)[1]
            if self.system and self.system != r.system:
                continue
            if query and not any(g and g.matches(query) for _, g in self.sources(p)):
                continue
            if state and list(STATES)[state - 1] != st:
                continue
            if pending == 1 and not r.missing:
                continue
            if (
                2 <= pending < 2 + len(FIELDS)
                and list(FIELDS)[pending - 2] not in r.missing
            ):
                continue
            if pending >= 2 + len(FIELDS):
                if not any(
                    g
                    and g.discs
                    and (pending == 2 + len(FIELDS) or g.disc_count < len(g.discs))
                    for _, g in self.sources(p)
                ):
                    continue
            self.visible.append(p)
        t = self.table
        self.library_rows.replace(self.visible, self.combined)
        if self.combined:
            t.setColumnWidth(5, 54)
        self.title.setText(
            system_label(self.system) if self.system else tr("Biblioteca")
        )
        self.stats.setText(
            tr("{} visibles    /    {} PC    /    {} R36    /    {} avisos").format(
                len(self.visible), len(self.left), len(self.right), len(self.errors)
            )
        )
        if self.combined:
            self.stats.setText(self.stats.text() + tr(" · Elige una SD para copiar"))
        if self.visible:
            t.selectRow(self.visible.index(focus) if focus in self.visible else 0)
        else:
            self.selection()

    def selected(self):
        return [
            self.visible[x.row()]
            for x in self.table.selectionModel().selectedRows()
            if x.row() < len(self.visible)
        ]

    def selection(self, *_):
        paths = self.selected()
        self.bottom.setText(
            tr(
                "{} seleccionados   ·   P portada   M miniatura   S sinopsis   N nota"
            ).format(len(paths))
        )
        self.syncbtn.setEnabled(
            bool(
                paths
                and not self.offline
                and self.pc
                and self.device
                and not self.combined
            )
        )
        self.cover.clear()
        self.disc_button.hide()
        if not paths:
            for w in (self.name, self.path, self.meta, self.gaps, self.desc):
                w.clear()
            self.name.setText(tr("Sin selección"))
            self.desc.setText(
                tr(
                    "Elige una carpeta con subcarpetas por sistema o ajusta los filtros."
                )
            )
            return
        store, r = self.preferred(paths[0])
        if r.discs:
            self.disc_button.setText(
                tr("Ver discos · {}/{}").format(r.disc_count, len(r.discs))
            )
            self.disc_button.show()
        self.name.setText(
            self.name.fontMetrics().elidedText(r.name, Qt.ElideRight, 210)
        )
        self.name.setToolTip(r.name)
        self.meta.setText(
            ("PC" if store == self.pc else "R36")
            + "   /   "
            + r.system.upper()
            + "   /   "
            + size(r.size)
        )
        card = self.card_info(r.path)
        self.path.setText((card + " · " if card else "") + r.path[:60])
        self.path.setToolTip(store.root + "/" + r.path)
        desc = r.data.get("desc") or tr("Sin sinopsis")
        self.desc.setText((tr(desc) if self.temp else desc)[:148])
        self.desc.setToolTip(r.data.get("desc", ""))
        self.gaps.setText(
            tr("Falta · ") + ", ".join(FIELDS[k] for k in r.missing)
            if r.missing
            else tr("✓   Ficha completa")
        )
        self.cover.setText(tr("Sin portada"))
        if r.issue:
            self.gaps.setText(tr("Revisar · ") + r.issue[:65])
        if r.art and not self.busy:
            self.timer.start(140)

    def source_rows(self):
        if self.pc:
            yield "PC", self.left
        if self.combined and self.views:
            for i in (1, 2):
                yield f"SD {i}", self.views[i].rows
        elif self.device:
            name = f"SD {self.card.currentIndex()}" if len(self.cards) == 2 else "R36"
            yield name, self.right

    def sources(self, path):
        for name, rows in self.source_rows():
            yield name, rows.get(path)

    def show_discs(self):
        paths = self.selected()
        if not paths:
            return
        path = paths[0]
        game = self.preferred(path)[1]
        dlg = Dialog(self, game.name)
        dlg.resize(850, 460)
        dlg.layout_.addWidget(label(path, "sub"))
        tree = QTreeWidget()
        tree.setHeaderLabels(
            [tr("Disco y archivos"), tr("Origen"), tr("Estado"), tr("Tamaño")]
        )
        tree.setStyleSheet(
            "QTreeWidget {border:0;alternate-background-color:#151c26;selection-background-color:#263e36;}"
            "QTreeWidget::item {height:29px;border-bottom:1px solid #202934;}"
        )
        tree.setAlternatingRowColors(True)
        tree.setUniformRowHeights(True)
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate([0, 80, 110, 110]):
            if i:
                tree.setColumnWidth(i, width)
        for source, rows in self.source_rows():
            item = rows.get(path)
            if item and item.discs:
                discs, sizes = item.discs, item.parts
            elif any(d["path"] in rows for d in game.discs):
                # Show matching loose discs in the reference playlist's order.
                source += " *"
                discs, sizes = [], {}
                for ref in game.discs:
                    name = ref["path"]
                    loose = rows.get(name)
                    if loose:
                        sizes.update(loose.parts)
                    discs.append(
                        dict(
                            path=name,
                            files=list(loose.parts) if loose else [],
                            missing=([loose.issue] if loose.issue else [])
                            if loose
                            else [name],
                        )
                    )
            else:
                continue
            for number, disc in enumerate(discs, 1):
                missing = disc["missing"]
                files = disc["files"]
                name = disc["path"] or tr("Ruta no admitida")
                status = tr("Incompleto") if missing else tr("Presente")
                row_item = QTreeWidgetItem(
                    tree,
                    [
                        f"{number:02}   {name}",
                        source,
                        status,
                        size(sum(sizes[f] for f in files)),
                    ],
                )
                row_item.setToolTip(0, name)
                row_item.setForeground(2, QColor("#ff917d" if missing else "#bcf775"))
                for part in files:
                    if part != name:
                        child = QTreeWidgetItem(
                            row_item,
                            [part, source, tr("Presente"), size(sizes[part])],
                        )
                        child.setToolTip(0, part)
                for part in missing:
                    if part == name:
                        continue
                    child = QTreeWidgetItem(
                        row_item, [part, source, tr("Revisar"), "—"]
                    )
                    child.setToolTip(0, part)
                    child.setForeground(2, QColor("#ff917d"))
                row_item.setExpanded(bool(missing))
        dlg.layout_.addWidget(tree)
        dlg.layout_.addWidget(
            label(
                tr(
                    "Orden M3U · Despliega un disco para ver sus pistas. El asterisco indica discos sueltos sin esta lista."
                ),
                "sub",
            )
        )
        dlg.layout_.addWidget(button(tr("Cerrar"), dlg.accept))
        dlg.exec()
        dlg.deleteLater()

    def preview(self):
        if self.busy or not self.selected():
            return
        st, r = self.preferred(self.selected()[0])
        rel = r.art.get("image") or r.art.get("thumbnail")
        if not rel:
            return
        # A separate SFTP channel keeps selection responsive on Wi-Fi.
        key = (st, rel)
        if key in self.cover_cache:
            self.cover_cache.move_to_end(key)
            image(self.cover, self.cover_cache[key], 210, 192)
            return
        if getattr(self, "art_job", None) and self.art_job.isRunning():
            self.timer.start(180)
            return
        cached = isinstance(st, Snapshot)
        ssh = self.ssh if not cached and st.sftp else None

        def fetch():
            if not ssh:
                return image_bytes(st.read(rel), 480)
            # Only one art job runs at a time. Reuse its dedicated channel,
            # never the channel that edits the current card.
            tmp = self.preview_store
            if tmp and (tmp.ssh is not ssh or tmp.root != st.root):
                tmp.close()
                self.preview_store = tmp = None
            if not tmp:
                self.preview_store = tmp = Store(st.root, ssh)
            try:
                return image_bytes(tmp.read(rel), 480)
            except Exception:
                self.preview_store = None
                tmp.close()
                raise

        def read(_):
            if cached:
                return self.library.preview(st, rel)
            data = fetch()
            if self.library:
                self.library.preview(st, rel, data)
            return data

        def show(data):
            if not self.selected():
                return
            current, game = self.preferred(self.selected()[0])
            if (
                current is not st
                or game is not r
                or rel != (r.art.get("image") or r.art.get("thumbnail"))
            ):
                return
            if data:
                self.cover_cache[key] = data
                if len(self.cover_cache) > 32:
                    self.cover_cache.popitem(last=False)
                image(self.cover, data, 210, 192)
            else:
                self.cover.setText(
                    tr("Sin vista previa guardada") if cached else tr("No se pudo leer")
                )
            editor = self.editor
            if editor and editor.game is r and not editor.pics:
                if data:
                    image(editor.art, data, 140, 155)
                else:
                    editor.art.setText(tr("No se pudo leer"))

        if getattr(self, "art_job", None):
            self.art_job.deleteLater()
        self.art_job = Job(read, self)
        self.art_job.result.connect(show)
        self.art_job.failure.connect(lambda _: show(None))
        self.art_job.start()

    def report(self, title, text):
        dlg = Dialog(self, title)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        dlg.layout_.addWidget(view)
        dlg.resize(680, 460)
        dlg.end(tr("Cerrar"))
        dlg.exec()

    def doctor(self):
        self.report(
            tr("Diagnóstico XML"),
            "\n".join(self.errors) or tr("Sin incidencias detectadas."),
        )

    def save(self):
        path, fmt = QFileDialog.getSaveFileName(
            self,
            tr("Exportar selección visible"),
            "biblioteca.csv",
            "CSV (*.csv);;JSON (*.json)",
        )
        if not path:
            return
        try:
            if not path.lower().endswith((".json", ".csv")):
                path += ".json" if fmt.startswith("JSON") else ".csv"
            kind = "json" if path.lower().endswith(".json") else "csv"
            with Path(path).open(
                "x", encoding="utf-8-sig" if kind == "csv" else "utf-8", newline=""
            ) as out:
                comparison = (
                    (self.states, self.left, self.right)
                    if self.device and self.pc
                    else None
                )
                out.write(
                    export(
                        [self.preferred(p)[1] for p in self.visible],
                        kind,
                        comparison,
                        self.card_info if len(self.cards) == 2 else None,
                    )
                )
            self.bottom.setText(tr("Exportados {} títulos").format(len(self.visible)))
        except Exception as exc:
            warn(self, exc)

    def sync(self):
        if self.offline:
            return
        if self.combined:
            return warn(self, tr("Elige SD 1 o SD 2 en el panel izquierdo."))
        a, b, left, right = self.pc, self.device, self.left, self.right
        if self.direction.currentIndex():
            a, b, left, right = b, a, right, left
        paths = self.selected()

        def review(ops):
            files, changes = ops
            if not files and not changes:
                return warn(self, tr("Nada que completar."))
            dlg = Dialog(self, self.direction.currentText())
            dlg.resize(650, 490)
            dlg.layout_.addWidget(
                label(
                    tr("{} archivos de juego · {} + medios").format(
                        len(files), size(sum(files.values()))
                    ),
                    "green",
                )
            )
            view = QPlainTextEdit()
            view.setReadOnly(True)
            lines = [a.root + " → " + b.root, ""] + list(files)
            if self.device.device_id:
                lines.insert(
                    0,
                    devices.label_for(self.config, self.device.device_id)
                    + " · SD "
                    + self.device.card_id[:8],
                )
            for system, items in changes.items():
                lines.append("\n" + system + "/gamelist.xml")
                lines.extend(p + "  + " + ", ".join(v | art) for p, v, art in items)
            view.setPlainText("\n".join(lines))
            dlg.layout_.addWidget(view)
            dlg.layout_.addWidget(
                label(
                    tr(
                        "Cierra EmulationStation antes de copiar. Se conservan los campos existentes.\nUna interrupción puede dejar archivos ya copiados."
                    ),
                    "sub",
                )
            )
            dlg.end(tr("Confirmar copia"))
            if dlg.exec():
                self.work(
                    tr("Copiando"),
                    lambda step: execute(a, b, ops, step),
                    lambda _: self.refresh(),
                    activity=True,
                )

        def prepare_copy(step):
            if self.library and self.library.reused:
                return self.library.plan(a, b, left, right, paths, step)
            return plan(a, b, left, right, paths, progress=step)

        self.work(
            tr("Preparando plan"),
            prepare_copy,
            review,
            activity=True,
            cancellable=True,
        )

    def edit(self):
        if self.offline or not self.selected():
            return
        store, game = self.preferred(self.selected()[0])
        if self.combined and store != self.pc:
            return warn(self, tr("Elige SD 1 o SD 2 en el panel izquierdo."))
        if game.issue:
            return warn(self, game.issue)

        rel = game.art.get("image") or game.art.get("thumbnail")
        art = self.cover_cache.get((store, rel))
        dlg = self.editor = Editor(self, game, art)
        dlg.setWindowTitle(
            tr("Editar en ") + ("PC" if store == self.pc else "R36 · " + store.root)
        )
        if rel and not art:
            dlg.art.setText(tr("Cargando portada…"))
            self.timer.start(0)
        try:
            if not dlg.exec():
                return
            changes = [(game.path, dlg.values(), dlg.pics)]
        except ValueError as exc:
            return warn(self, exc)
        finally:
            self.editor = None
            dlg.deleteLater()

        def save(step):
            last = game.system + "/gamelist.xml"

            def stage(message):
                nonlocal last
                last = message
                step(message)

            committed = {}
            try:
                apply_metadata(
                    store,
                    game.system,
                    changes,
                    True,
                    expected_sha=game.xml_hash,
                    committed=committed,
                    progress=stage,
                )
            except (OSError, EOFError) as exc:
                detail = str(exc) or tr(
                    "Sin respuesta. Actualiza la biblioteca antes de reintentar."
                )
                raise IOError(f"{last}\n{detail}") from exc
            if self.library and "digest" in committed:
                step(tr("Guardando índice · {}").format(game.system))
                self.library.edited(
                    store, game, committed[game.path], committed["digest"]
                )
            return committed

        def saved(committed):
            if "digest" not in committed:
                return
            changes = committed[game.path]
            renamed = "name" in changes and game.name != changes["name"]
            game.data.update(changes)
            for k in ("image", "thumbnail"):
                if k in changes:
                    game.art[k] = game.system + "/" + changes[k].removeprefix("./")
            library = self.left if store is self.pc else self.right
            for other in library.values():
                if other.system == game.system:
                    other.xml_hash = committed["digest"]
            if renamed:
                self.resort_views()
            self.render(focus=game.path)
            self.bottom.setText(tr("Ficha guardada · ") + game.system + "/gamelist.xml")
            if self.library and self.library.warning:
                self.bottom.setText(tr("Ficha guardada. Actualiza el índice local."))
                self.bottom.setToolTip(self.library.warning)

        self.work(tr("Guardando"), save, saved, activity=True)

    def resort_views(self):
        for view in self.views:
            view.states = dict(
                sorted(
                    view.states.items(),
                    key=lambda item: sort_key(
                        self.left.get(item[0]) or view.rows[item[0]]
                    ),
                )
            )
        self.states = self.views[max(0, self.card.currentIndex())].states

    def backups(self):
        stores = {
            n: s
            for n, s in [
                ("PC", self.pc),
                ("R36", self.device),
                (tr("Recursos"), self.visual),
            ]
            if s
        }
        if len(self.cards) == 2:
            stores.pop("R36", None)
            if not self.resources:
                stores.pop(tr("Recursos"), None)
            stores.update(
                {f"SD {i} · {st.root}": st for i, st in enumerate(self.cards, 1)}
            )
        for path, base in self.resource_stores.items():
            if base not in stores.values():
                stores[path] = base
        if not stores:
            return warn(self, tr("Abre una biblioteca."))
        name, ok = QInputDialog.getItem(
            self, tr("Restaurar"), tr("Biblioteca"), list(stores), 0, False
        )
        if not ok:
            return
        store = stores[name]
        history = store.history()
        if not history:
            return warn(self, tr("No hay copias en este equipo para esa ruta."))
        items = [
            i
            + "  "
            + v["path"]
            + (tr("  (retirar lista nueva)") if v["before"] is None else "")
            for i, v in history.items()
        ]
        item, ok = QInputDialog.getItem(
            self, tr("Restaurar"), tr("Copia local"), items, 0, False
        )
        if ok and ask(
            self,
            tr("Restaurar"),
            tr("¿Restaurar ")
            + item
            + tr("? Las ROMs y los medios añadidos se conservarán."),
        ):
            self.work(
                tr("Restaurando"),
                lambda _: store.restore(item.split()[0]),
                lambda _: self.refresh(),
            )

    def visuals(self, owner, store, folder=""):
        if not store:
            return warn(self, tr("Conecta una consola o una tarjeta."))

        def choose(items):
            dlg = Dialog(owner, tr("Imágenes y temas"))
            dlg.resize(600, 490)
            dlg.layout_.addWidget(
                label(
                    store.root
                    + tr(" · archivos encontrados, selección activa sin confirmar"),
                    "sub",
                )
            )
            select = QComboBox()
            select.addItems(items)
            dlg.layout_.addWidget(select)
            pic = label()
            pic.setAlignment(Qt.AlignCenter)
            dlg.layout_.addWidget(pic, 1)

            def display():
                if select.currentText():
                    rel = select.currentText()
                    self.work(
                        tr("Leyendo"),
                        lambda _: image_bytes(store.read(rel), 650),
                        lambda data: image(pic, data, 510, 285),
                        dlg,
                    )

            def replace():
                try:
                    raw = user_image(dlg)
                except Exception as exc:
                    return warn(dlg, exc)
                if not raw:
                    return
                rel = select.currentText()

                def confirm(pair):
                    old, new = pair
                    image(pic, new, 510, 285)
                    if ask(
                        dlg,
                        tr("Aplicar imagen"),
                        tr("¿Sustituir ")
                        + rel
                        + tr(" con recorte centrado y copia local?"),
                    ):
                        self.work(
                            tr("Guardando"),
                            lambda _: store.edit(rel, old, new),
                            lambda _: display(),
                            dlg,
                        )
                    else:
                        display()

                self.work(
                    tr("Vista previa"), lambda _: prepare(store, rel, raw), confirm, dlg
                )

            select.currentIndexChanged.connect(display)
            change = button(tr("Cambiar imagen"), replace)
            change.setEnabled(bool(items))
            dlg.layout_.addWidget(change)
            dlg.end(tr("Cerrar"))
            if items:
                QTimer.singleShot(0, display)
            else:
                pic.setText(tr("Sin imágenes compatibles en esta ruta"))
            dlg.exec()

        self.work(
            tr("Buscando recursos"),
            lambda _: sorted(assets(store, folder, include_themes=False)),
            choose,
            owner,
            activity=True,
        )


def setup_demo(window):
    from . import storage
    from .demo import populate

    window.open_button.setEnabled(False)
    window.conn.setEnabled(False)
    window.library = None
    window.systems = ()
    window.temp = tempfile.TemporaryDirectory()
    root = Path(window.temp.name)
    storage.STATE = root / "state"
    populate(root)
    window.pc = Store(root / "pc")
    window.device = window.visual = Store(root / "device")
    window.refresh(True)


def launch(args):
    app = QApplication(sys.argv[:1])
    app.setApplicationName("pocket-romtool")
    app.setDesktopFileName("pocket-romtool")
    app.setWindowIcon(QIcon.fromTheme("pocket-romtool"))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    w = Window()
    w.library = Library(storage.STATE / "library.sqlite3")
    if args.system:
        w.systems = tuple(args.system)
        w.update_scope_button()
    w.show()
    if args.demo:
        setup_demo(w)
    elif args.root:
        w.pc = Store(args.root)
        if args.device:
            profile = dict(
                kind=1, profile="", root=args.device, root2="", systems=list(w.systems)
            )
            cards = open_cards(profile)
            tags = devices.inspect(cards)
            devices.check_profile(
                w.config.get("profiles", {}).get(args.device, {}), tags
            )
            devices.attach(cards, tags)
            devices.remember(w.config, profile, cards)
            w.set_cards(cards)
        w.refresh()
    else:
        w.restore_library()
    return app.exec()
