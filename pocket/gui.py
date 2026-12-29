"""One catalogue with two independent sources. All bulk I/O runs off the GUI thread."""

import json
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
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
    QTableWidget,
    QTableWidgetItem,
)

from . import i18n, panels
from .catalog import (
    apply_metadata,
    compare,
    execute,
    export,
    image_bytes,
    plan,
    scan,
)
from .catalog import label as system_label
from .custom import assets, install, prepare, theme_files
from .i18n import tr
from .storage import Store, connect
from .ui import (
    COLORS,
    FIELDS,
    STATES,
    STYLE,
    Connection,
    Dialog,
    Editor,
    Job,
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


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        translate_labels()
        self.setWindowTitle("Pocket ROMtool")
        self.resize(1240, 716)
        self.setMinimumSize(1040, 610)
        self.pc = self.device = self.visual = self.ssh = None
        self.left, self.right, self.states, self.errors = {}, {}, {}, []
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
        s.addWidget(label(" R O M T O O L    /   0.2", "caps"))
        s.addSpacing(2)
        self.open_button = button(tr("＋  Abrir carpeta PC"), self.open_pc)
        s.addWidget(self.open_button)
        self.conn = button(tr("Conectar R36"), self.connect_dialog)
        s.addWidget(self.conn)
        self.status = label(tr("Sin conexión"), "sub")
        s.addWidget(self.status)
        s.addSpacing(3)
        s.addWidget(label(tr(" SISTEMAS"), "caps"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.menu, self.links = box(style="side", space=2)
        scroll.setWidget(self.menu)
        s.addWidget(scroll, 1)
        for txt, fn in [
            (tr("Partidas y slots"), lambda: panels.open_saves(self)),
            (tr("Imágenes y temas"), self.visuals),
            (tr("Música del menú"), lambda: panels.music(self)),
            ("Pocket Tools", lambda: panels.scripts(self)),
            (tr("Copias y restauración"), self.backups),
            (tr("Diagnóstico XML"), self.doctor),
            (tr("Exportar CSV / JSON"), self.save),
        ]:
            s.addWidget(button(txt, fn, "nav"))
        center, c = box(margin=16, space=12)
        layout.addWidget(center, 1)
        self.title = label(tr("Biblioteca"), "title")
        self.syncbtn = button(tr("Revisar copia →"), self.sync, "primary")
        c.addWidget(
            row(
                self.title,
                None,
                button(tr("Actualizar"), self.refresh),
                button(tr("Verificar"), lambda: self.refresh(True)),
                self.syncbtn,
            )
        )
        self.stats = label(tr("Abre tu carpeta de ROMs o conecta una consola."), "sub")
        c.addWidget(self.stats)
        self.query = line("", tr("Buscar título o archivo…"))
        self.query.setClearButtonEnabled(True)
        self.filter = QComboBox()
        self.filter.addItems([tr("Todos los estados")] + list(STATES.values()))
        self.pending = QComboBox()
        self.pending.addItems(
            [tr("Todos los datos"), tr("Incompletos")]
            + [tr("Sin ") + v.lower() for v in FIELDS.values()]
        )
        for control in (self.filter, self.pending):
            control.currentIndexChanged.connect(self.render)
        self.query.textChanged.connect(self.render)
        c.addWidget(row(self.query, self.filter, self.pending))
        self.table = t = QTableWidget(0, 5)
        t.setHorizontalHeaderLabels(
            [tr("  TÍTULO"), tr("SISTEMA"), tr("ESTADO"), tr("NOTA"), tr("FALTA")]
        )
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
        t.itemSelectionChanged.connect(self.selection)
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
        d.addWidget(button(tr("Editar ficha y portada"), self.edit))
        d.addWidget(
            button(tr("Partidas del juego"), lambda: panels.open_saves(self, True))
        )
        self.direction = QComboBox()
        self.direction.addItems([tr("Copiar  PC  →  R36"), tr("Copiar  R36  →  PC")])
        d.addWidget(self.direction)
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
        w.system = self.system
        self.ssh = self.temp = None
        if w.temp:
            w.open_button.setEnabled(False)
            w.conn.setEnabled(False)
        w.show()
        self.close()
        self.deleteLater()
        w.refresh(bool(w.temp))

    def work(self, title, fn, done, owner=None):
        if self.busy:
            return
        self.busy = True
        self.timer.stop()
        owner = owner or self.centralWidget()
        owner.setEnabled(False)
        self.bottom.setText(title + "…")
        job = Job(fn, self)
        self.job = job
        result = []
        errors = []
        job.result.connect(result.append)
        job.failure.connect(errors.append)
        job.step.connect(lambda s: self.bottom.setText(str(s)[:75]))

        def finish():
            self.busy = False
            owner.setEnabled(True)
            self.bottom.setText(tr("Listo"))
            job.deleteLater()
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

    def persist(self):
        if self.temp:
            return
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(self.config, indent=2))

    def open_pc(self):
        p = QFileDialog.getExistingDirectory(
            self, tr("Biblioteca local"), self.config.get("pc", "")
        )
        if p:
            try:
                self.pc = Store(p)
                self.config["pc"] = p
                self.persist()
                self.refresh()
            except Exception as exc:
                warn(self, exc)

    def login(self, c, password):
        return connect(c["host"], c["user"], c["port"], password, c["key"])

    def connect_dialog(self):
        if self.device:
            if not ask(
                self, tr("Desconectar"), tr("¿Desconectar el dispositivo actual?")
            ):
                return
            if self.ssh:
                self.ssh.close()
            self.ssh = self.device = self.visual = None
            self.refresh()
            return
        dlg = Connection(self, self.config.get("last", {}))
        if not dlg.exec():
            return
        config = dlg.config()
        password = dlg.fields["password"].text()

        def load(_):
            ssh = self.login(config, password) if not config["kind"] else None
            try:
                dev = Store(config["root"], ssh)
                vis = Store(config["visual"], ssh) if config["visual"] else dev
                return ssh, dev, vis
            except Exception:
                if ssh:
                    ssh.close()
                raise

        def ready(result):
            self.ssh, self.device, self.visual = result
            self.config["last"] = config
            self.config.setdefault("profiles", {})[
                config["profile"] or config["root"]
            ] = config
            self.persist()
            self.refresh()

        self.work(tr("Conectando"), load, ready)

    def refresh(self, verify=False):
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
        self.status.setToolTip("\n".join(s.root for s in (self.pc, self.device) if s))
        self.left, self.right, self.states = {}, {}, {}
        self.render()

        def load(progress):
            progress(tr("Leyendo biblioteca local…"))
            left, le = scan(self.pc) if self.pc else ({}, [])
            progress(tr("Leyendo dispositivo…"))
            right, re = scan(self.device) if self.device else ({}, [])
            if verify:
                progress(tr("Calculando SHA-256 en ambos lados…"))
            return (
                left,
                right,
                compare(left, right, self.pc, self.device, verify),
                ["PC · " + v for v in le] + ["R36 · " + v for v in re],
            )

        def ready(result):
            self.left, self.right, self.states, self.errors = result
            self.build_menu()
            self.render()

        self.work(tr("Analizando"), load, ready)

    def build_menu(self):
        from collections import Counter

        counts = Counter(p.split("/", 1)[0] for p in self.states)
        if self.system not in counts:
            self.system = None
        while self.links.count():
            w = self.links.takeAt(0).widget()
            if w:
                w.deleteLater()
        for system in [None] + sorted(counts, key=system_label):
            title = system_label(system) if system else tr("Todos")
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
        for store, rows in ((self.device, self.right), (self.pc, self.left))[
            :: 1 if self.side.currentIndex() else -1
        ]:
            if p in rows:
                return store, rows[p]

    def render(self, *_):
        query = self.query.text().casefold()
        state = self.filter.currentIndex()
        pending = self.pending.currentIndex()
        self.visible = []
        for p, st in self.states.items():
            r = self.preferred(p)[1]
            if self.system and self.system != r.system:
                continue
            if query not in (p + " " + r.name).casefold():
                continue
            if state and list(STATES)[state - 1] != st:
                continue
            if pending == 1 and not r.missing:
                continue
            if pending >= 2 and list(FIELDS)[pending - 2] not in r.missing:
                continue
            self.visible.append(p)
        t = self.table
        t.blockSignals(True)
        t.setUpdatesEnabled(False)
        t.clearContents()
        t.setRowCount(len(self.visible))
        for i, p in enumerate(self.visible):
            r = self.preferred(p)[1]
            st = self.states[p]
            try:
                score = f"{float(r.data.get('rating', '')) * 10:.1f}"
            except ValueError:
                score = "·"
            gaps = " ".join(FIELDS[k][0] for k in r.missing)
            for j, value in enumerate(
                [" " + r.name, r.system.upper(), STATES[st], score, gaps or "✓"]
            ):
                cell = QTableWidgetItem(value)
                if j:
                    cell.setForeground(
                        QColor(
                            [
                                "",
                                "#9aa9bc",
                                COLORS[st],
                                "#f7cf71",
                                "#ffbc84" if gaps else "#a5ed8f",
                            ][j]
                        )
                    )
                cell.setToolTip(
                    p
                    if j != 4
                    else ", ".join(FIELDS[k] for k in r.missing) or tr("Completa")
                )
                t.setItem(i, j, cell)
        t.setUpdatesEnabled(True)
        t.blockSignals(False)
        self.title.setText(
            system_label(self.system) if self.system else tr("Biblioteca")
        )
        self.stats.setText(
            tr("{} visibles    /    {} PC    /    {} R36    /    {} avisos").format(
                len(self.visible), len(self.left), len(self.right), len(self.errors)
            )
        )
        if self.visible:
            t.selectRow(0)
        self.selection()

    def selected(self):
        return [
            self.visible[x.row()]
            for x in self.table.selectionModel().selectedRows()
            if x.row() < len(self.visible)
        ]

    def selection(self):
        paths = self.selected()
        self.bottom.setText(
            tr(
                "{} seleccionados   ·   P portada   M miniatura   S sinopsis   N nota"
            ).format(len(paths))
        )
        self.syncbtn.setEnabled(bool(paths and self.pc and self.device))
        self.cover.clear()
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
        self.path.setText(r.path[:60])
        self.path.setToolTip(r.path)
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

    def preview(self):
        if self.busy or not self.selected():
            return
        st, r = self.preferred(self.selected()[0])
        rel = r.art.get("image") or r.art.get("thumbnail")
        if not rel:
            return
        # A separate SFTP channel keeps selection responsive on Wi-Fi.
        self.preview_key = (st, r.path)
        if getattr(self, "art_job", None) and self.art_job.isRunning():
            self.timer.start(180)
            return
        ssh = self.ssh if st.sftp else None

        def read(_):
            tmp = Store(st.root, ssh) if ssh else st
            try:
                return image_bytes(tmp.read(rel), 480)
            finally:
                if ssh:
                    tmp.close()

        def show(data):
            if self.selected() and self.preferred(self.selected()[0]) == (st, r):
                image(self.cover, data, 210, 192)

        if getattr(self, "art_job", None):
            self.art_job.deleteLater()
        self.art_job = Job(read, self)
        self.art_job.result.connect(show)
        self.art_job.failure.connect(
            lambda _: self.cover.setText(tr("No se pudo leer"))
        )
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
                        [self.preferred(p)[1] for p in self.visible], kind, comparison
                    )
                )
            self.bottom.setText(tr("Exportados {} títulos").format(len(self.visible)))
        except Exception as exc:
            warn(self, exc)

    def sync(self):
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
                )

        self.work(
            tr("Preparando plan"), lambda _: plan(a, b, left, right, paths), review
        )

    def edit(self):
        if not self.selected():
            return
        store, game = self.preferred(self.selected()[0])
        if game.issue:
            return warn(self, game.issue)

        def open_editor(payload):
            art, xml = payload
            dlg = Editor(self, game, art)
            dlg.setWindowTitle(tr("Editar en ") + ("PC" if store == self.pc else "R36"))
            if dlg.exec():
                values = dlg.values()
                changes = [(game.path, values, dlg.pics)]
                self.work(
                    tr("Guardando"),
                    lambda _: apply_metadata(
                        store, game.system, changes, True, expected=xml
                    ),
                    lambda _: self.refresh(),
                )

        def read(_):
            art = (
                image_bytes(store.read(game.art["image"]))
                if game.art.get("image")
                else None
            )
            return art, store.optional(game.system + "/gamelist.xml")

        self.work(tr("Ficha"), read, open_editor)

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

    def visuals(self):
        store = self.visual
        if not store:
            return warn(self, tr("Conecta una consola o una tarjeta."))

        def choose(items):
            dlg = Dialog(self, tr("Imágenes y temas"))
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

            def add():
                folder = QFileDialog.getExistingDirectory(
                    dlg, tr("Tema de confianza con theme.xml")
                )
                if not folder:
                    return
                try:
                    files = theme_files(folder)
                except Exception as exc:
                    return warn(dlg, exc)
                if ask(
                    dlg,
                    tr("Instalar tema"),
                    tr(
                        "¿Copiar {} archivos en {}/themes/{}? Actívalo en EmulationStation."
                    ).format(len(files), store.root, Path(folder).name),
                ):
                    self.work(
                        tr("Instalando"),
                        lambda _: install(store, files),
                        lambda _: dlg.accept(),
                        dlg,
                    )

            select.currentIndexChanged.connect(display)
            change = button(tr("Cambiar imagen"), replace)
            change.setEnabled(bool(items))
            dlg.layout_.addWidget(
                row(
                    change,
                    button(tr("Instalar tema local"), add),
                    button("Pack", lambda: panels.pack(self, dlg)),
                )
            )
            dlg.end(tr("Cerrar"))
            if items:
                QTimer.singleShot(0, display)
            else:
                pic.setText(tr("Sin imágenes compatibles en esta ruta"))
            dlg.exec()

        self.work(tr("Buscando recursos"), lambda _: sorted(assets(store)), choose)


def setup_demo(window):
    from . import storage
    from .demo import populate

    window.open_button.setEnabled(False)
    window.conn.setEnabled(False)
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
    w.show()
    if args.demo:
        setup_demo(w)
    elif args.root:
        w.pc = Store(args.root)
        if args.device:
            w.device = w.visual = Store(args.device)
        w.refresh()
    elif w.config.get("pc") and Path(w.config["pc"]).is_dir():
        w.pc = Store(w.config["pc"])
        w.refresh()
    return app.exec()
