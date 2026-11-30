"""Dialog to inspect, add and remove channels (e.g. Ambient Occlusion, Alpha, Height)."""

from __future__ import annotations

import dataclasses

from PySide6 import QtGui, QtWidgets
from PySide6.QtCore import Qt

from ..core.channels import CHANNEL_PRESETS, Channel, sanitize_suffix
from ..core.library import MaterialLibrary


def _swatch_style(color: QtGui.QColor) -> str:
    return f"background-color: rgb({color.red()},{color.green()},{color.blue()}); border: 1px solid #888;"


class AddChannelDialog(QtWidgets.QDialog):
    """Form that builds a Channel (use ``build_channel()`` after ``exec()``).

    With ``channel`` given it edits that channel instead: the key stays the same, and for a
    built-in channel the name and file suffix are locked.
    """

    def __init__(self, parent=None, channel: Channel | None = None, builtin: bool = False):
        super().__init__(parent)
        self._editing = channel
        self.setWindowTitle("Edit channel" if channel else "Add channel")
        self.setMinimumWidth(480)
        self._default = QtGui.QColor(255, 255, 255)

        self.preset = QtWidgets.QComboBox()
        self.preset.addItem("Custom…", None)
        for p in CHANNEL_PRESETS:
            self.preset.addItem(p.label, p)
        self.preset.currentIndexChanged.connect(self._apply_preset)

        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("e.g. Ambient Occlusion")
        self.suffix = QtWidgets.QLineEdit()
        self.suffix.setPlaceholderText("file suffix, e.g. AmbientOcclusion")
        self.keywords = QtWidgets.QLineEdit()
        self.keywords.setPlaceholderText("file-name words, comma separated: ao, occlusion")
        self.keywords.setToolTip("Files ending in one of these words (Brick_AO.png) are assigned to this channel")
        self.color_btn = QtWidgets.QPushButton()
        self.color_btn.setFixedWidth(60)
        self.color_btn.clicked.connect(self._pick_color)
        self.color_btn.setToolTip("Value used for materials that do not have this channel")
        self.background = QtWidgets.QComboBox()
        self.background.addItem("Same as the default value", "same")
        self.background.addItem("Black", "black")
        self.background.addItem("Transparent", "transparent")

        form = QtWidgets.QFormLayout()
        form.addRow("Preset", self.preset)
        form.addRow("Name", self.name)
        form.addRow("File suffix", self.suffix)
        form.addRow("Keywords", self.keywords)
        form.addRow("Value when missing", self.color_btn)
        form.addRow("Unused atlas area", self.background)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self._refresh_swatch()
        self.name.textEdited.connect(self._sync_suffix)
        if channel is not None:
            self._load(channel)
            self.preset.setCurrentIndex(0)
            form.removeRow(self.preset)
            self.name.setReadOnly(builtin)
            self.suffix.setReadOnly(builtin)
            self.name.textEdited.disconnect(self._sync_suffix)

    def _sync_suffix(self, text: str) -> None:
        self.suffix.setText(sanitize_suffix(text.title().replace(" ", "")))

    def _refresh_swatch(self) -> None:
        self.color_btn.setStyleSheet(_swatch_style(self._default))

    def _pick_color(self) -> None:
        color = QtWidgets.QColorDialog.getColor(self._default, self, "Value used when a material lacks this channel")
        if color.isValid():
            self._default = color
            self._refresh_swatch()

    def _load(self, p: Channel) -> None:
        self.name.setText(p.label)
        self.suffix.setText(p.file_suffix)
        self.keywords.setText(", ".join(p.keywords))
        self._default = QtGui.QColor(*p.default_color[:3])
        self._refresh_swatch()
        if p.background_color == p.default_color:
            mode = "same"
        elif p.background_color == (0, 0, 0, 255):
            mode = "black"
        elif p.background_color[3] == 0:
            mode = "transparent"
        else:
            mode = "same"
        self.background.setCurrentIndex(self.background.findData(mode))

    def _apply_preset(self) -> None:
        p: Channel | None = self.preset.currentData()
        if p is not None:
            self._load(p)

    def build_channel(self) -> Channel:
        default = (self._default.red(), self._default.green(), self._default.blue(), 255)
        mode = self.background.currentData()
        background = {"same": default, "black": (0, 0, 0, 255), "transparent": (0, 0, 0, 0)}[mode]
        built = Channel.custom(
            self.name.text(),
            [k for k in self.keywords.text().split(",") if k.strip()],
            default, background, self.suffix.text() or None,
            include_name_keyword=self._editing is None,   # when editing, the list is exactly what you typed
        )
        if self._editing is not None:  # editing never changes the channel identity
            built = dataclasses.replace(built, key=self._editing.key, order=self._editing.order)
        return built

    def accept(self) -> None:
        try:
            self.build_channel()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid channel", str(exc))
            return
        super().accept()


class ChannelsDialog(QtWidgets.QDialog):
    def __init__(self, library: MaterialLibrary, parent=None):
        super().__init__(parent)
        self.library = library
        self.setWindowTitle("Channels")
        self.resize(520, 340)
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Channel", "Type", "File suffix", "Keywords"])
        self.list.setRootIsDecorated(False)
        self.add_btn = QtWidgets.QPushButton("Add channel…")
        self.add_btn.clicked.connect(self.add_channel)
        self.edit_btn = QtWidgets.QPushButton("Edit selected…")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.list.itemDoubleClicked.connect(lambda *_: self.edit_selected())
        self.remove_btn = QtWidgets.QPushButton("Remove selected")
        self.remove_btn.clicked.connect(self.remove_selected)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.add_btn)
        row.addWidget(self.edit_btn)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        row.addWidget(close)
        note = QtWidgets.QLabel("Every channel gets its own atlas, packed with exactly the same layout. "
                                "Double-click a channel to edit it (keywords, colours…). Built-in channels cannot be removed or renamed.")
        note.setWordWrap(True)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(note)
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        self._refresh()

    def _refresh(self) -> None:
        self.list.clear()
        for c in self.library.registry.channels:
            builtin = self.library.registry.is_builtin(c)
            item = QtWidgets.QTreeWidgetItem(
                [c.label, "Built-in" if builtin else "Custom", c.file_suffix, ", ".join(c.keywords)])
            item.setData(0, Qt.ItemDataRole.UserRole, c)
            self.list.addTopLevelItem(item)
        for col in range(3):
            self.list.resizeColumnToContents(col)

    def add_channel(self) -> None:
        dialog = AddChannelDialog(self)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            try:
                self.library.add_channel(dialog.build_channel())
            except ValueError as exc:
                QtWidgets.QMessageBox.warning(self, "Cannot add the channel", str(exc))
            self._refresh()

    def edit_selected(self) -> None:
        items = self.list.selectedItems()
        if not items:
            QtWidgets.QMessageBox.information(self, "Edit channel", "Select a channel first.")
            return
        channel = items[0].data(0, Qt.ItemDataRole.UserRole)
        builtin = self.library.registry.is_builtin(channel)
        dialog = AddChannelDialog(self, channel, builtin)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            try:
                self.library.update_channel(channel, dialog.build_channel())
            except ValueError as exc:
                QtWidgets.QMessageBox.warning(self, "Cannot edit the channel", str(exc))
            self._refresh()

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            channel = item.data(0, Qt.ItemDataRole.UserRole)
            if self.library.registry.is_builtin(channel):
                QtWidgets.QMessageBox.information(self, "Built-in channel",
                                                  f"{channel.label} is built in and cannot be removed.")
                continue
            self.library.remove_channel(channel)
        self._refresh()
