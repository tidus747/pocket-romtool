"""Portable identity controls and an opt-in, read-only firmware checklist."""

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QPlainTextEdit,
)

from . import devices, frontend, toolings
from .i18n import tr
from .ui import Dialog, ask, button, label, line, row, warn


def confirm_registration(owner, cards, tags):
    paths = [
        c.root + "/" + devices.MARKER for c, t in zip(cards, tags, strict=True) if not t
    ]
    device = next((t[0] for t in tags if t), None)
    text = (
        tr("Vincular a la consola {}").format(device[:8])
        if device
        else tr("Registrar esta consola")
    )
    text += (
        "\n\n"
        + tr("Se crearán estos archivos de identificación con códigos aleatorios.")
        + "\n"
        + "\n".join(paths)
    )
    text += "\n\n" + tr(
        "Solo continúa si todas las tarjetas son de la misma consola. Las copias anteriores siguen en el PC, separadas por ruta. ¿Continuar?"
    )
    return ask(owner, tr("Identificar consola"), text)


class DevicePanel(Dialog):
    def __init__(self, window):
        super().__init__(window, tr("Consolas"))
        self.app = window
        self.live = bool(window.cards and not window.offline and not window.temp)
        self.device = window.cards[0].device_id if window.cards else ""
        self.resize(625, 405)
        self.records = window.config.get("devices", {})
        self.select = QComboBox()
        self.select.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.select.setMinimumContentsLength(22)
        if self.live and not self.device:
            self.select.addItem(tr("Conectada · Sin identificar"), "")
        for code in self.records:
            self.select.addItem(devices.label_for(window.config, code), code)
        if self.device:
            if self.select.findData(self.device) < 0:
                self.select.addItem(
                    devices.label_for(window.config, self.device), self.device
                )
            self.select.setCurrentIndex(self.select.findData(self.device))
        self.rename = button(tr("Cambiar nombre"), self.name)
        self.layout_.addWidget(row(self.select, self.rename))
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.layout_.addWidget(self.details)
        self.note = label(
            tr(
                "Los identificadores viajan con las tarjetas. Una copia exacta de una SD conserva su identidad. Los nombres se guardan en este PC."
            ),
            "sub",
        )
        self.note.setWordWrap(True)
        self.layout_.addWidget(self.note)
        self.register = button(tr("Registrar consola"), self.name, "primary")
        self.browse = button(tr("Ver sin conexión"), self.offline)
        self.diagnostic = button(tr("Compatibilidad"), self.diagnose)
        self.layout_.addWidget(row(self.register, self.browse, self.diagnostic))
        self.layout_.addWidget(row(None, button(tr("Cerrar"), self.accept)))
        self.select.currentIndexChanged.connect(self.render)
        self.render()

    def reject(self):
        if not self.app.busy:
            super().reject()

    def render(self, *_):
        code = self.select.currentData()
        current = self.live and code == self.device
        self.register.setVisible(bool(current and not code))
        self.rename.setEnabled(bool(code))
        self.diagnostic.setEnabled(current)
        self.browse.setEnabled(
            bool(code and self.app.library and not self.live and not self.app.temp)
        )
        lines = []
        if code:
            lines.append("ID   " + code)
            if code in self.records:
                lines.append(
                    tr("Último transporte · ") + self.records[code]["transport"]
                )
            for name, profile in self.app.config.get("profiles", {}).items():
                if profile.get("device_id") == code:
                    lines.append(tr("Perfil") + " · " + name)
        if current:
            lines.append(tr("Conectada"))
            for i, card in enumerate(self.app.cards, 1):
                lines.append(f"SD {i}   {card.root}")
                if code:
                    lines.append("         " + card.card_id)
        elif code:
            lines.extend(
                "SD   " + uid for uid in self.records.get(code, {}).get("cards", [])
            )
            if self.live:
                lines.append(
                    tr("Desconecta la consola actual para abrir otra biblioteca.")
                )
        else:
            lines.append(
                tr(
                    "Conecta la consola por SSH o elige las tarjetas montadas para registrarla."
                )
            )
        self.details.setPlainText("\n".join(lines))

    def name(self):
        w = self.app
        code = self.select.currentData()
        initial = (
            self.records.get(code, {}).get("alias")
            or w.config.get("last", {}).get("profile")
            or "R36"
        )
        alias, ok = QInputDialog.getText(
            self, tr("Consolas"), tr("Nombre en este PC"), text=initial
        )
        alias = alias.strip()
        if not ok or not alias:
            return
        if code:
            w.config.setdefault("devices", {}).setdefault(code, {"transport": "—"})[
                "alias"
            ] = alias
            self.select.setItemText(
                self.select.currentIndex(), devices.label_for(w.config, code)
            )
            w.update_device_label()
            try:
                w.persist()
            except OSError as exc:
                warn(self, exc)
            return
        tags = [None] * len(w.cards)
        if not confirm_registration(self, w.cards, tags):
            return

        def ready(_):
            devices.remember(w.config, w.config["last"], w.cards, alias)
            devices.scope(w.resources, w.cards)
            w.resource_stores.clear()
            w.update_device_label()
            try:
                w.persist()
            except OSError as exc:
                warn(self, exc)
            self.accept()
            w.refresh()

        w.work(
            tr("Vinculando tarjetas"),
            lambda step: devices.register(w.cards, tags, step),
            ready,
            self,
            activity=True,
        )

    def offline(self):
        code = self.select.currentData()
        self.accept()
        self.app.restore_library(code)

    def diagnose(self):
        w = self.app
        profile = w.config["last"]

        def load(step):
            return check(w.cards, w.resources, profile, step)

        def show(result):
            dlg = Compatibility(self, result)
            dlg.exec()
            dlg.deleteLater()

        w.work(tr("Compatibilidad"), load, show, self, activity=True, cancellable=True)


def check(cards, resources, profile, step):
    """Report capabilities, not paths, hostnames, IDs or library contents."""
    for card in cards:
        devices.protect(card)
    layout = frontend.discover(cards, resources, profile.get("es_dir", ""), step)
    folders = [toolings.folders(c) for c in cards]
    report = {
        "transport": "SSH" if cards[0].ssh else "USB / SD",
        "cards": len(cards),
        "registered": bool(cards[0].device_id),
        "themes": sum(t.exists for t in layout.themes.values()),
        "images": sum(t.exists for t in layout.images.values()),
        "music": len(layout.music),
        "es_settings": len(layout.settings),
        "menus": sorted(set(toolings.MENUS).intersection(set().union(*folders))),
        "theme_set_readable": None,
        "wifi_tools": None,
    }
    config = frontend.preferred(
        layout.settings, profile.get("destinations", {}).get("settings")
    )
    if config:
        try:
            frontend.current(config)
            report["theme_set_readable"] = True
        except (ValueError, OSError):
            report["theme_set_readable"] = False
    if cards[0].ssh:
        from paramiko import SSHException

        step(tr("Comprobando herramientas Wi-Fi…"))
        try:
            _, out, _err = cards[0].ssh.exec_command(
                'for t in nmcli nmtui connmanctl; do command -v "$t" >/dev/null && echo "$t"; done',
                timeout=10,
            )
            # Only known tool names, even if the SSH server prints a banner.
            result = out.read(2048).decode(errors="replace").splitlines()
            report["wifi_tools"] = [
                t for t in ("nmcli", "nmtui", "connmanctl") if t in result
            ]
        except (OSError, EOFError, SSHException):
            pass
    return report


class Compatibility(Dialog):
    def __init__(self, parent, checks):
        super().__init__(parent, tr("Compatibilidad"))
        self.resize(610, 550)
        self.checks = checks
        summary = label(
            tr(
                "Carpetas detectadas · Temas {} · Música {} · Imágenes {} · Ajustes ES {}"
            ).format(
                checks["themes"],
                checks["music"],
                checks["images"],
                checks["es_settings"],
            ),
            "green",
        )
        summary.setWordWrap(True)
        self.layout_.addWidget(summary)
        value = checks["theme_set_readable"]
        status = (
            tr("Sin confirmar")
            if value is None
            else tr("Legible")
            if value
            else tr("Revisar")
        )
        tools = checks["wifi_tools"]
        wifi = (
            tr("Sin confirmar")
            if tools is None
            else ", ".join(tools) or tr("Sin detectar")
        )
        self.layout_.addWidget(label("ThemeSet · " + status + "     Wi-Fi · " + wifi))
        self.layout_.addWidget(
            label(
                tr("Menús") + " · " + (", ".join(checks["menus"]) or tr("Sin detectar"))
            )
        )
        note = label(
            tr(
                "La detección solo comprueba archivos y herramientas. Marca lo que hayas probado en la consola. El informe se queda en tu PC."
            ),
            "sub",
        )
        note.setWordWrap(True)
        self.layout_.addWidget(note)
        form = QFormLayout()
        self.layout_.addLayout(form)
        self.model = line("", tr("Opcional · modelo y revisión"))
        self.firmware = line("", tr("Opcional · distribución y versión"))
        for title, field in [(tr("Modelo"), self.model), ("Firmware", self.firmware)]:
            field.setMaxLength(80)
            form.addRow(title, field)
        self.fields = {}
        for key, title in [
            ("splash", tr("Imagen de arranque")),
            ("music", tr("Música del menú")),
            ("theme", tr("Tema tras reiniciar")),
            ("wifi", tr("Conexión Wi-Fi")),
            ("tools", "Pocket Tools"),
            ("restore", tr("Restauración tras reiniciar")),
        ]:
            pick = QComboBox()
            pick.addItems([tr("Sin probar"), tr("Funciona"), tr("Falla")])
            self.fields[key] = pick
            form.addRow(title, pick)
        self.layout_.addWidget(
            row(
                button(tr("Guardar informe JSON"), self.save, "primary"),
                button(tr("Cerrar"), self.accept),
            )
        )

    def data(self):
        return {
            "format": 1,
            "model": self.model.text().strip(),
            "firmware": self.firmware.text().strip(),
            "detected": self.checks,
            "tested": {
                k: ("untested", "pass", "fail")[v.currentIndex()]
                for k, v in self.fields.items()
            },
        }

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Guardar informe JSON"),
            "pocket-compatibility.json",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            with Path(path).open("x", encoding="utf-8") as f:
                json.dump(self.data(), f, indent=2)
                f.write("\n")
        except OSError as exc:
            return warn(self, exc)
        self.accept()
