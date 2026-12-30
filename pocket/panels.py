"""Desktop workflows for save slots and device additions."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractListModel, QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QPlainTextEdit,
    QStackedLayout,
    QTableView,
)

from . import saves, toolings
from .catalog import image_bytes
from .i18n import tr
from .storage import Store
from .ui import Dialog, ask, box, button, image, label, line, row, warn


class SlotRows(QAbstractTableModel):
    """Format only rows Qt needs to paint, even with thousands of saves."""

    def __init__(self, parent):
        super().__init__(parent)
        self.items = []
        self.titles = [tr("Archivo"), tr("Tipo"), "KiB", tr("Modificado")]

    def replace(self, items):
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.titles)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.titles[section]

    def data(self, index, role):
        if not index.isValid():
            return None
        item = self.items[index.row()]
        if role == Qt.ToolTipRole:
            return item.path
        if role != Qt.DisplayRole:
            return None
        if index.column() == 0:
            return item.path
        if index.column() == 1:
            return item.kind
        if index.column() == 2:
            return f"{item.size / 1024:.1f}"
        if item.modified:
            try:
                return datetime.fromtimestamp(item.modified).strftime("%Y-%m-%d %H:%M")
            except (ValueError, OverflowError, OSError):
                pass
        return "—"


class VersionRows(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.items = []

    def replace(self, items):
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else max(1, len(self.items))

    def data(self, index, role):
        if not index.isValid():
            return None
        if not self.items:
            return (
                tr("Sin copias para esta selección") if role == Qt.DisplayRole else None
            )
        key, info = self.items[index.row()]
        if role == Qt.UserRole:
            return key
        if role == Qt.DisplayRole:
            return (
                info["created"][:19].replace("T", " ")
                + "   ·   "
                + info["path"]
                + "   ·   "
                + info["files"][info["path"]][:8]
            )


class Saves(Dialog):
    def __init__(self, parent, stores, game=""):
        super().__init__(parent, tr("Partidas y slots"))
        self.pages = QStackedLayout()
        self.layout_.addLayout(self.pages, 1)
        self.body, self.layout_ = box(space=12)
        self.pages.addWidget(self.body)
        self.stores = stores
        self.extra = []
        self.entries = []
        self.versions = {}
        self.resize(965, 570)
        self.reload = button(tr("Actualizar"), self.load)
        self.source = QComboBox()
        self.source.addItems(list(stores))
        self.search = line("", tr("Buscar por juego, ruta o slot"))
        self.game = game
        self.filter = button(tr("Ver todos"), self.reset)
        self.filter.setVisible(bool(game))
        self.layout_.addWidget(
            row(
                self.source,
                self.search,
                self.filter,
                self.reload,
                button(tr("Otra carpeta"), self.other),
            )
        )
        self.systems = parent.systems
        self.limit = QCheckBox(
            tr("Solo carpetas seleccionadas · {}").format(
                self.fontMetrics().elidedText(
                    ", ".join(self.systems), Qt.ElideRight, 440
                )
            )
        )
        self.limit.setToolTip(
            tr("Desmarca para buscar también en carpetas de guardado compartidas.")
        )
        self.limit.setChecked(bool(self.systems))
        self.limit.setVisible(bool(self.systems))
        self.limit.toggled.connect(self.load)
        self.layout_.addWidget(self.limit)
        self.active_systems = ()
        self.summary = label("", "sub")
        self.layout_.addWidget(self.summary)
        self.grid = g = QTableView()
        self.rows = SlotRows(g)
        g.setModel(self.rows)
        g.setSelectionBehavior(QAbstractItemView.SelectRows)
        g.setEditTriggers(QAbstractItemView.NoEditTriggers)
        g.setAlternatingRowColors(True)
        g.setShowGrid(False)
        g.verticalHeader().hide()
        g.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((90, 78, 150), 1):
            g.setColumnWidth(i, width)
        self.art = label("", "sub")
        self.art.setFixedSize(190, 172)
        self.art.setAlignment(Qt.AlignCenter)
        self.layout_.addWidget(row(g, self.art), 1)
        self.layout_.addWidget(
            row(
                button(tr("Ver captura"), self.preview),
                None,
                button(tr("Copiar visibles"), lambda: self.backup(True)),
                button(tr("Copiar selección"), lambda: self.backup(False), "primary"),
            )
        )
        self.history = QComboBox()
        self.version_rows = VersionRows(self.history)
        self.history.setModel(self.version_rows)
        self.history.setMinimumWidth(420)
        self.history.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.layout_.addWidget(label(tr("VERSIONES LOCALES · UTC"), "caps"))
        self.layout_.addWidget(
            row(
                self.history,
                button(tr("Exportar copia"), self.export),
                button(tr("Restaurar versión"), self.restore),
            )
        )
        self.note = label(
            tr(
                "Cierra el juego antes de copiar o restaurar. Usa el mismo núcleo y versión para los estados."
            ),
            "sub",
        )
        self.layout_.addWidget(self.note)
        self.end(tr("Cerrar"))
        self.source.currentIndexChanged.connect(self.load)
        self.search.textChanged.connect(self.render)
        self.grid.selectionModel().selectionChanged.connect(self.selection)
        self.finished.connect(self.cleanup)

    def cleanup(self, *_):
        for st in self.extra:
            st.close()

    def accept(self):
        if not self.parent().busy:
            super().accept()

    def reject(self):
        if self.pages.currentIndex() > 0:
            self.pages.currentWidget().reject()
        elif not self.parent().busy:
            super().reject()

    def other(self):
        parent = self.parent()
        if parent.temp:
            return warn(self, tr("Demo temporal"))
        if self.current.sftp:
            path, ok = QInputDialog.getText(
                self, "SFTP", tr("Ruta absoluta en la consola")
            )
            if not ok:
                return
            ssh = parent.ssh
        else:
            path = QFileDialog.getExistingDirectory(self, tr("Otra carpeta"))
            ssh = None
        if not path:
            return

        def add(st):
            self.extra.append(st)
            key = ("SSH " if ssh else "SD / PC ") + path
            self.stores[key] = (st, {})
            self.game = ""
            self.filter.hide()
            self.source.addItem(key)
            self.source.setCurrentIndex(self.source.count() - 1)

        def load(_):
            from .devices import attach, scope

            store = Store(path, ssh)
            try:
                if not attach([store]) and self.current.identity_roots:
                    scope(store, parent.cards)
                return store
            except Exception:
                store.close()
                raise

        parent.work(tr("Abriendo"), load, add, self, activity=True)

    def reset(self):
        self.game = ""
        self.filter.hide()
        self.render()

    def load(self, *_):
        self.current, library = self.stores[self.source.currentText()]
        scoped = self.current not in self.extra and bool(self.systems)
        self.limit.setVisible(scoped)
        self.active_systems = self.systems if scoped and self.limit.isChecked() else ()
        systems = self.active_systems
        self.entries = []
        self.versions = {}
        self.render()
        st = self.current

        source = self.source.currentText()
        self.summary.setText(
            tr("Lectura incompleta. Pulsa Actualizar para reintentar.")
        )

        def read(step):
            step(tr("Preparando lectura…") + "\n" + st.root)
            entries = saves.discover(st, library, step, systems=systems)
            versions = saves.history(st, step)
            step(
                tr("{} partidas · {} copias locales").format(
                    len(entries), len(versions)
                )
            )
            return entries, versions

        def done(result):
            self.entries, self.versions = result
            self.render()

        self.parent().work(
            tr("Buscando partidas")
            + " · "
            + self.fontMetrics().elidedText(source, Qt.ElideMiddle, 450),
            read,
            done,
            self.body,
            inline=self.pages,
            cancellable=True,
        )

    def render(self, *_):
        q = self.search.text().casefold()
        self.visible = [
            s
            for s in self.entries
            if (not self.game or s.game == self.game)
            and q in (s.path + " " + s.kind + " " + s.game).casefold()
        ]
        self.summary.setText(
            str(len(self.visible))
            + " / "
            + str(len(self.entries))
            + "   ·   "
            + self.current.root
            + ("   ·   " + self.game if self.game else "")
        )
        self.rows.replace(self.visible)
        self.selection()

    def selected(self):
        return [
            self.visible[x.row()] for x in self.grid.selectionModel().selectedRows()
        ]

    def selection(self, *_):
        self.art.setText(tr("Selecciona un slot"))
        selected = self.selected()
        if selected:
            self.art.setText(
                selected[0].kind
                + "\n"
                + (
                    tr("Captura disponible")
                    if selected[0].preview
                    else tr("Sin captura")
                )
            )
        selected_paths = {s.path for s in selected}
        items = []
        q = self.search.text().casefold()
        for key, info in self.versions.items():
            if (
                self.active_systems
                and info["path"].partition("/")[0] not in self.active_systems
            ):
                continue
            if selected_paths and info["path"] not in selected_paths:
                continue
            if self.game and self.game != info["game"]:
                continue
            if (
                q
                not in (
                    info["path"] + " " + info["kind"] + " " + info["game"]
                ).casefold()
            ):
                continue
            items.append((key, info))
        self.version_rows.replace(items)
        self.history.setCurrentIndex(0)

    def preview(self):
        selected = self.selected()
        if not selected or not selected[0].preview:
            return warn(self, tr("Sin captura"))
        self.parent().work(
            tr("Leyendo"),
            lambda _: image_bytes(self.current.read(selected[0].preview), 320),
            lambda data: image(self.art, data, 186, 170),
            self,
            activity=True,
        )

    def backup(self, all_visible):
        items = self.visible if all_visible else self.selected()
        if not items:
            return warn(self, tr("Selecciona una partida"))
        if not ask(
            self,
            tr("Crear copias locales"),
            str(len(items))
            + "   ·   "
            + str(sum(i.size for i in items) // 1024)
            + " KiB\n"
            + str(saves.vault(self.current)),
        ):
            return

        def run(step):
            for i, item in enumerate(items, 1):
                step(f"{i}/{len(items)} · {item.path}")
                saves.snapshot(self.current, item)

            return saves.history(self.current, step)

        def done(versions):
            self.versions = versions
            self.selection()
            self.summary.setText(tr("{} copias verificadas").format(len(items)))

        self.parent().work(tr("Copiando"), run, done, self, activity=True)

    def restore(self):
        key = self.history.currentData()
        if not key:
            return
        path = self.versions[key]["path"]
        if ask(
            self,
            tr("Restaurar versión"),
            self.history.currentText()
            + "\n→ "
            + self.current.root
            + "/"
            + path
            + "\n"
            + tr(
                "Se guardará una copia del progreso actual. Cierra el emulador antes de continuar."
            ),
        ):
            self.parent().work(
                tr("Restaurando"),
                lambda _: saves.restore(self.current, key),
                lambda _: self.load(),
                self,
                activity=True,
            )

    def export(self):
        key = self.history.currentData()
        if not key:
            return
        dest = QFileDialog.getExistingDirectory(self, tr("Exportar copia"))
        if not dest:
            return
        info = self.versions[key]

        def run(step):
            st = Store(saves.vault(self.current) / key)
            out = Store(dest)
            for path, digest in info["files"].items():
                with st.open(path) as f:
                    out.put(key + "/" + path, f, expected_digest=digest)

        self.parent().work(
            tr("Exportar copia"),
            run,
            lambda _: warn(self, dest + "/" + key),
            self,
            activity=True,
        )


def open_saves(window, selected=False):
    stores = {}
    if len(window.cards) == 2:
        for i, card in enumerate(window.cards, 1):
            stores[f"SD {i} · {card.root}"] = (
                card,
                window.views[i].rows if window.views else {},
            )
        preferred = window.device
        if selected and window.selected():
            preferred = window.preferred(window.selected()[0])[0]
        if preferred == window.cards[1]:
            stores = dict(reversed(stores.items()))
    elif window.device:
        stores["R36"] = (window.device, window.right)
    if window.pc:
        stores["PC"] = (window.pc, window.left)
    if not stores:
        return warn(window, tr("Abre una biblioteca."))
    game = ""
    if selected and window.selected():
        game = window.selected()[0]
        if window.preferred(game)[0] == window.pc:
            stores = {"PC": stores["PC"], **stores}
    dlg = Saves(window, stores, game)
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, lambda: dlg.isVisible() and dlg.load())
    dlg.exec()
    dlg.deleteLater()


def scripts(window):
    st = window.device
    if not st:
        return warn(window, tr("Conecta una consola o una tarjeta."))

    def show(folders):
        dlg = Dialog(window, tr("Herramientas de consola"))
        dlg.resize(735, 560)
        menu = QComboBox()
        menu.addItems([x for x in toolings.MENUS if x in folders or x == "toolings"])
        files = QComboBox()
        for path in sorted(toolings.BUNDLED.glob("*.sh")):
            files.addItem(path.name, path)
        code = QPlainTextEdit()
        code.setReadOnly(True)

        def select(*_):
            try:
                dlg.payload = toolings.script_data(files.currentData())
                code.setPlainText(dlg.payload.decode())
            except Exception as exc:
                dlg.payload = None
                code.clear()
                warn(dlg, exc)

        def custom():
            p = QFileDialog.getOpenFileName(
                dlg, tr("Script local"), "", "Shell (*.sh)"
            )[0]
            if p:
                files.addItem(Path(p).name, Path(p))
                files.setCurrentIndex(files.count() - 1)

        def deploy():
            name = files.currentText()
            dest = menu.currentText()
            data = dlg.payload
            if data and ask(
                dlg,
                tr("Copiar script"),
                st.root
                + "/"
                + dest
                + "/"
                + name
                + "\n"
                + tr(
                    "Revisa el código. Se copiará con permiso de ejecución. No se ejecutará ahora."
                ),
            ):
                window.work(
                    tr("Copiando"),
                    lambda _: toolings.install_script(st, dest, name, data),
                    lambda rel: warn(dlg, tr("Instalado") + " · " + rel),
                    dlg,
                )

        def export():
            root, ok = QInputDialog.getText(
                dlg,
                "EmulationStation",
                tr("Raíz de ROMs en la consola"),
                text=st.root if st.sftp else "",
            )
            if not ok:
                return
            try:
                xml = toolings.menu_fragment(root)
                path = QFileDialog.getSaveFileName(
                    dlg, tr("Exportar menú"), "pocket-system.xml", "XML (*.xml)"
                )[0]
                if path:
                    with Path(path).open("x", encoding="utf-8") as f:
                        f.write(xml)
            except Exception as exc:
                warn(dlg, exc)

        files.currentIndexChanged.connect(select)
        select()
        dlg.layout_.addWidget(row(files, button(tr("Script local"), custom), menu))
        dlg.layout_.addWidget(code, 1)
        note = label(
            tr(
                "Usa ports si tu firmware admite scripts. Para un menú aparte, elige toolings y exporta el fragmento XML. El programa no modifica es_systems.cfg."
            ),
            "sub",
        )
        note.setWordWrap(True)
        dlg.layout_.addWidget(note)
        dlg.layout_.addWidget(
            row(
                button(tr("Exportar menú"), export),
                None,
                button(tr("Copiar script"), deploy, "primary"),
            )
        )
        dlg.end(tr("Cerrar"))
        dlg.exec()

    window.work(tr("Leyendo"), lambda _: toolings.folders(st), show)


def music(window, owner, st, only):
    import shutil
    import tempfile

    from PySide6.QtCore import QProcess

    def show(items):
        dlg = Dialog(owner, tr("Música del menú"))
        dlg.layout_.addWidget(label(st.root + "/" + only, "green"))
        dlg.resize(650, 390)
        folder = QComboBox()
        folder.addItems(list(items))
        tracks = QComboBox()
        player = QProcess(dlg)
        player.setProgram(shutil.which("ffplay") or "ffplay")
        cache = tempfile.TemporaryDirectory()

        def stop():
            if player.state() != QProcess.NotRunning:
                player.kill()
                player.waitForFinished(2000)

        def refresh(*_):
            stop()
            tracks.clear()
            tracks.addItems(items.get(folder.currentText(), []))
            add_button.setEnabled(folder.currentText() in toolings.MUSIC)
            preview_button.setEnabled(bool(tracks.count()))
            replace_button.setEnabled(bool(tracks.count()))

        def play():
            if not shutil.which("ffplay"):
                return warn(
                    dlg, tr("Instala ffplay en el PC para escuchar las pistas.")
                )
            stop()
            name = tracks.currentText()
            rel = folder.currentText() + "/" + name
            fmt = Path(name).suffix.lower()[1:]

            def listen(data):
                path = Path(cache.name) / ("preview." + fmt)
                path.write_bytes(data)
                player.setArguments(
                    [
                        "-nodisp",
                        "-autoexit",
                        "-loglevel",
                        "error",
                        "-protocol_whitelist",
                        "file",
                        "-f",
                        fmt,
                        str(path),
                    ]
                )
                player.start()

            window.work(
                tr("Leyendo"), lambda _: st.read(rel, 64 * 1024 * 1024), listen, dlg
            )

        def done(_):
            dlg.accept()

        def add():
            path = QFileDialog.getOpenFileName(
                dlg, tr("Añadir pista"), "", "Audio (*.ogg *.mp3)"
            )[0]
            dest = folder.currentText()
            if path and ask(
                dlg, tr("Añadir pista"), st.root + "/" + dest + "/" + Path(path).name
            ):
                window.work(
                    tr("Copiando"),
                    lambda _: toolings.apply_pack(
                        st, [toolings.audio_plan(st, dest, path)]
                    ),
                    done,
                    dlg,
                )

        def replace():
            rel = folder.currentText() + "/" + tracks.currentText()
            ext = Path(rel).suffix.lower()
            path = QFileDialog.getOpenFileName(
                dlg, tr("Sustituir audio"), "", "Audio (*" + ext + ")"
            )[0]
            if not path or Path(path).suffix.lower() != ext:
                return
            if ask(dlg, tr("Guardar con copia"), path + "\n→ " + st.root + "/" + rel):

                def change(_):
                    new = toolings.audio_file(path)
                    if len(new) > 24 * 1024 * 1024:
                        raise ValueError(tr("Máximo 24 MB"))
                    st.edit(rel, st.read(rel), new)

                window.work(tr("Guardando"), change, done, dlg)

        note = label(
            tr(
                "Activa la música del frontend en los ajustes de sonido de la consola. La carpeta debe existir y ser compatible con el firmware."
            ),
            "sub",
        )
        note.setWordWrap(True)
        dlg.layout_.addWidget(note)
        dlg.layout_.addWidget(folder)
        dlg.layout_.addWidget(tracks)
        preview_button = button(tr("Escuchar en PC"), play)
        replace_button = button(tr("Sustituir audio"), replace)
        add_button = button(tr("Añadir pista"), add)
        dlg.layout_.addWidget(
            row(
                preview_button,
                button(tr("Parar"), stop),
                None,
                replace_button,
                add_button,
            )
        )
        if not items:
            dlg.layout_.addWidget(
                label(
                    tr("No se encontró una carpeta de música ni sonidos de tema."),
                    "sub",
                )
            )
        dlg.end(tr("Cerrar"))
        folder.currentIndexChanged.connect(refresh)
        tracks.currentIndexChanged.connect(lambda _: stop())
        refresh()
        try:
            dlg.exec()
        finally:
            stop()
            cache.cleanup()

    window.work(
        tr("Leyendo"),
        lambda _: toolings.audio_locations(st, only),
        show,
        owner,
        activity=True,
    )


def pack(window, owner, images, music):
    folder = QFileDialog.getExistingDirectory(owner, "Piensa 3D")
    if not folder:
        return

    def review(plans):
        view = Dialog(owner, "Pack · Piensa 3D")
        for st, rel, old, new in plans:
            view.layout_.addWidget(
                label(("↻ " if old is not None else "+ ") + st.root + "/" + rel)
            )
            if rel.endswith((".jpg", ".png")):
                art = label()
                image(art, new, 240, 135)
                view.layout_.addWidget(art)
        view.end(tr("Aplicar pack"))
        if view.exec():
            window.work(
                tr("Copiando"),
                lambda _: [
                    toolings.apply_pack(st, [(rel, old, new)])
                    for st, rel, old, new in plans
                ],
                lambda _: owner.reload(),
                owner,
            )

    window.work(
        tr("Vista previa"),
        lambda _: toolings.pack_plan(images, folder, audio=music, split=True),
        review,
        owner,
    )
