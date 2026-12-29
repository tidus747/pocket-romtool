"""Desktop controls for per-resource routes and EmulationStation settings."""

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout

from . import frontend as es, panels
from .custom import theme_files, install
from .i18n import tr
from .ui import Dialog, ask, button, label, row, warn


def open_resources(window, music=False):
    if window.offline or not window.device:
        return warn(window, tr("Conecta una consola o una tarjeta."))
    cards = window.cards or [window.device]
    profile = window.config.get("last", {}) if window.cards and not window.temp else {}

    def show(layout):
        dlg = Resources(window, layout, profile)
        QTimer.singleShot(0, lambda: dlg.isVisible() and dlg.reload(play=music))
        dlg.exec()
        dlg.deleteLater()

    window.work(
        tr("Buscando recursos"),
        lambda step: es.discover(
            cards, window.resources, profile.get("es_dir", ""), step
        ),
        show,
        activity=True,
        cancellable=True,
    )


class Resources(Dialog):
    def __init__(self, window, layout, profile):
        super().__init__(window, tr("Personalización de la consola"))
        self.app = window
        self.routes = layout
        self.profile = profile
        self.setting = self.backup = None
        self.resize(690, 545)
        hint = label(
            tr(
                "Los destinos son independientes de la SD elegida para las ROMs. Comprueba las rutas antes de aplicar cambios."
            ),
            "sub",
        )
        hint.setWordWrap(True)
        self.layout_.addWidget(hint)
        form = QFormLayout()
        self.layout_.addLayout(form)
        self.inputs = {}
        for key, text in [
            ("themes", tr("Temas")),
            ("settings", tr("Ajustes ES")),
            ("music", tr("Música")),
            ("images", tr("Imágenes")),
        ]:
            options = getattr(layout, key)
            select = QComboBox()
            select.setMinimumContentsLength(20)
            select.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            select.addItem(tr("Elige un destino…") if options else tr("Sin detectar"))
            active = es.preferred(options, profile.get("destinations", {}).get(key))
            for target in options.values():
                select.addItem(target.title(), target.path)
                window.resource_stores[target.store.root] = target.store
                if target is active:
                    select.setCurrentIndex(select.count() - 1)
            select.setToolTip(select.currentText())
            select.currentIndexChanged.connect(
                lambda _, s=select: s.setToolTip(s.currentText())
            )
            self.inputs[key] = select
            form.addRow(text, select)
        save = button(tr("Guardar rutas"), self.save_paths)
        save.setEnabled(bool(profile))
        self.layout_.addWidget(
            row(button(tr("Ver rutas habituales"), self.hints), None, save)
        )
        self.active = label("", "green")
        self.active.setWordWrap(True)
        self.layout_.addWidget(self.active)
        self.themes = QComboBox()
        self.themes.setMinimumContentsLength(12)
        self.themes.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.apply = button(tr("Activar tema"), self.activate, "primary")
        self.undo = button(tr("Deshacer cambio"), self.restore)
        self.layout_.addWidget(row(self.themes, self.apply, self.undo))
        self.add = button(tr("Instalar tema local"), self.install)
        self.pictures = button(tr("Imágenes del tema"), self.theme_images)
        self.sounds = button(tr("Sonidos del tema"), self.theme_audio)
        self.layout_.addWidget(row(self.add, self.pictures, self.sounds))
        self.tracks = button(tr("Música del menú"), self.music)
        self.images = button(tr("Imágenes de carga"), self.visuals)
        self.layout_.addWidget(
            row(self.tracks, self.images, button("Pack · Piensa 3D", self.pack))
        )
        self.note = label("", "sub")
        self.note.setWordWrap(True)
        self.layout_.addWidget(self.note)
        self.layout_.addWidget(
            row(
                button(tr("Volver a leer"), self.reload),
                None,
                button(tr("Cerrar"), self.accept),
            )
        )
        self.themes.currentIndexChanged.connect(self.update_buttons)
        for key, combo in self.inputs.items():
            if key in ("themes", "settings"):
                combo.currentIndexChanged.connect(lambda _: self.reload())
            else:
                combo.currentIndexChanged.connect(self.update_buttons)
        self.update_buttons()

    def target(self, key):
        return getattr(self.routes, key).get(self.inputs[key].currentData())

    def reject(self):
        if not self.app.busy:
            super().reject()

    def hints(self):
        text = tr(
            "Temas · /roms/themes o /roms2/themes\nMúsica · /roms/bgmusic o /roms/music\nImágenes · launchimages, splash o splashscreens\n\nEn Ajustes ES indica la carpeta de es_settings.cfg. Prueba /home/ark/.emulationstation o /storage/.config/emulationstation. Con una SD montada, comprueba si tienes acceso a la partición del sistema.\n\nLas rutas marcadas como ES se detectan en los directorios de EmulationStation. Una carpeta nueva podría no estar reconocida por tu firmware."
        )
        if self.routes.warnings:
            text += "\n\n" + "\n".join(self.routes.warnings)
        warn(self, text)

    def save_paths(self):
        self.profile["destinations"] = {
            k: c.currentData() for k, c in self.inputs.items() if c.currentData()
        }
        self.app.config.setdefault("profiles", {})[
            self.profile.get("profile") or self.profile["root"]
        ] = self.profile
        try:
            self.app.persist()
        except OSError as exc:
            return warn(self, exc)
        self.note.setText(tr("Rutas guardadas en el perfil del PC."))

    def update_buttons(self, *_):
        name = self.themes.currentText()
        selected = bool(name and self.target("themes"))
        self.apply.setEnabled(
            bool(selected and self.setting and name != self.setting.name)
        )
        self.undo.setEnabled(bool(self.backup))
        self.add.setEnabled(bool(self.target("themes")))
        self.pictures.setEnabled(selected)
        self.sounds.setEnabled(selected)
        self.tracks.setEnabled(bool(self.target("music")))
        self.images.setEnabled(bool(self.target("images")))

    def reload(self, selection="", play=False):
        themes, config = self.target("themes"), self.target("settings")
        self.setting = self.backup = None
        self.themes.clear()
        self.active.setText(tr("Leyendo ajustes…"))
        self.update_buttons()

        def read(step):
            names = []
            setting = backup = None
            errors = []
            if themes:
                step(themes.path)
                try:
                    names = es.installed(themes)
                except (ValueError, OSError) as exc:
                    errors.append(str(exc))
            if config:
                step(config.path)
                try:
                    setting = es.current(config)
                    backup = es.previous(config, setting)
                except (ValueError, OSError) as exc:
                    errors.append(str(exc))
            return names, setting, backup, errors

        def done(result):
            names, self.setting, self.backup, errors = result
            self.themes.addItems(names)
            current = self.setting.name if self.setting else ""
            if (selection or current) in names:
                self.themes.setCurrentText(selection or current)
            self.active.setText(
                tr("Tema configurado · {}").format(current or tr("Sin confirmar"))
            )
            if not config:
                errors.append(
                    tr(
                        "Selecciona es_settings.cfg o indica su carpeta en Ajustes ES al conectar."
                    )
                )
            elif self.setting and current and current not in names:
                errors.append(
                    tr(
                        "El tema configurado no aparece en esta ruta. Comprueba la otra SD."
                    )
                )
            self.note.setText(
                " ".join(errors)
                or tr(
                    "Se muestra el valor guardado. El cambio se carga al iniciar EmulationStation."
                )
            )
            self.note.setToolTip("\n".join(self.routes.warnings + errors))
            self.update_buttons()
            if play and self.tracks.isEnabled():
                self.music()

        self.app.work(tr("Leyendo ajustes…"), read, done, self, activity=True)

    def install(self):
        target = self.target("themes")
        folder = QFileDialog.getExistingDirectory(
            self, tr("Tema de confianza con theme.xml")
        )
        if not folder:
            return
        name = Path(folder).name

        def confirm(files):
            if not ask(
                self,
                tr("Instalar tema"),
                tr(
                    "¿Copiar {} archivos en {}? La activación se realiza por separado."
                ).format(len(files), target.path + "/" + name),
            ):
                return

            def ready(_):
                target.exists = True
                self.reload(name)

            self.app.work(
                tr("Instalando"),
                lambda step: install(target.store, files, step),
                ready,
                self,
                activity=True,
            )

        self.app.work(
            tr("Validando tema…"),
            lambda _: theme_files(folder),
            confirm,
            self,
            activity=True,
        )

    def activate(self):
        themes, config, name = (
            self.target("themes"),
            self.target("settings"),
            self.themes.currentText(),
        )
        expected = self.setting
        if not (themes and config and expected and name):
            return
        message = tr(
            "Tema guardado · {} → {}\n{}\n{}\n\nCierra EmulationStation antes de continuar. Se guardará una copia en el PC. El ajuste elige por nombre, no por tarjeta. ¿Aplicar al próximo inicio?"
        ).format(expected.name, name, themes.path + "/" + name, config.path)
        if ask(self, tr("Activar tema"), message):
            self.app.work(
                tr("Guardando"),
                lambda step: es.activate(themes, name, config, expected, step),
                lambda _: self.reload(name),
                self,
                activity=True,
            )

    def restore(self):
        config = self.target("settings")
        ident = self.backup
        if (
            config
            and ident
            and ask(
                self,
                tr("Deshacer cambio"),
                tr(
                    "Cierra EmulationStation. ¿Restaurar la copia anterior de {}?"
                ).format(config.path),
            )
        ):
            self.app.work(
                tr("Restaurando"),
                lambda _: config.store.restore(ident),
                lambda _: self.reload(),
                self,
                activity=True,
            )

    def music(self):
        target = self.target("music")
        panels.music(self.app, self, target.store, target.folder)

    def visuals(self):
        self.app.visuals(self, self.target("images").store)

    def theme_images(self):
        self.app.visuals(
            self, self.target("themes").store, "themes/" + self.themes.currentText()
        )

    def theme_audio(self):
        panels.music(
            self.app,
            self,
            self.target("themes").store,
            "themes/" + self.themes.currentText(),
        )

    def pack(self):
        music = self.target("music")
        images = self.target("images")
        panels.pack(
            self.app,
            self,
            images.store if images else None,
            (music.store, music.folder) if music else None,
        )
