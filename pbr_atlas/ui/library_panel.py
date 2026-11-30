"""Imported materials: overview tree + editable file table (manual channel/material correction)."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from ..core.channels import Channel
from ..core.library import ImageEntry, ImportReport, MaterialLibrary
from ..core.imageio import SUPPORTED_EXTENSIONS
from .channels_dialog import ChannelsDialog
from .group_dialog import GroupDialog
from .qt_utils import pil_to_pixmap

COL_THUMB, COL_FILE, COL_MATERIAL, COL_CHANNEL, COL_SIZE, COL_STATUS = range(6)


class LibraryPanel(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, library: MaterialLibrary, parent=None):
        super().__init__(parent)
        self.library = library
        self._row_entries: list[ImageEntry] = []
        self._refreshing = False

        self.add_btn = QtWidgets.QPushButton("Add images…")
        self.add_btn.clicked.connect(self.choose_files)
        self.folder_btn = QtWidgets.QPushButton("Add folder…")
        self.folder_btn.clicked.connect(self.choose_folder)
        self.remove_btn = QtWidgets.QPushButton("Remove selected")
        self.remove_btn.clicked.connect(self.remove_selected)
        self.clear_btn = QtWidgets.QPushButton("Clear all")
        self.clear_btn.clicked.connect(self.clear_all)
        self.group_btn = QtWidgets.QPushButton("Group selected…")
        self.group_btn.setToolTip("Keep the selected materials (Ctrl/Shift+click) next to each other in the atlas")
        self.group_btn.clicked.connect(self.group_selected)
        self.edit_group_btn = QtWidgets.QPushButton("Edit group…")
        self.edit_group_btn.setToolTip("Change name, members, order, direction or alignment of the selected "
                                       "material's group (or double-click its Group cell)")
        self.edit_group_btn.clicked.connect(self.edit_group)
        self.ungroup_btn = QtWidgets.QPushButton("Ungroup")
        self.ungroup_btn.setToolTip("Dissolve the group of the selected materials")
        self.ungroup_btn.clicked.connect(self.ungroup_selected)
        self.channels_btn = QtWidgets.QPushButton("Channels…")
        self.channels_btn.setToolTip("Add custom channels (ambient occlusion, alpha, height, ...)")
        self.channels_btn.clicked.connect(self.manage_channels)

        buttons = QtWidgets.QHBoxLayout()
        for b in (self.add_btn, self.folder_btn, self.remove_btn, self.clear_btn, self.channels_btn):
            buttons.addWidget(b)
        group_buttons = QtWidgets.QHBoxLayout()
        group_buttons.addWidget(self.group_btn)
        group_buttons.addWidget(self.edit_group_btn)
        group_buttons.addWidget(self.ungroup_btn)
        group_buttons.addStretch(1)

        hint = QtWidgets.QLabel("Drag & drop images or folders anywhere in this window. Channels are detected from the "
                                "file names; fix them in the table below. Use “Channels…” to add custom ones.")
        hint.setWordWrap(True)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Material / channel", "File", "Size", "Group"])
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setIconSize(QtCore.QSize(32, 32))
        self.tree.setColumnWidth(0, 190)
        self.tree.setColumnWidth(1, 220)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_tree_menu)

        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["", "File", "Material", "Channel", "Size", "Status"])
        self.table.setIconSize(QtCore.QSize(32, 32))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_THUMB, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(COL_THUMB, 40)
        header.setSectionResizeMode(COL_FILE, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_MATERIAL, QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(COL_MATERIAL, 125)
        self.table.setColumnWidth(COL_CHANNEL, 105)
        self.table.setColumnWidth(COL_SIZE, 70)
        header.setSectionResizeMode(COL_STATUS, QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(COL_STATUS, 130)

        self.summary = QtWidgets.QLabel()

        splitter = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        top = QtWidgets.QWidget()
        top_layout = QtWidgets.QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addWidget(QtWidgets.QLabel("<b>Materials</b>"))
        top_layout.addLayout(group_buttons)
        top_layout.addWidget(self.tree)
        bottom = QtWidgets.QWidget()
        bottom_layout = QtWidgets.QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.addWidget(QtWidgets.QLabel("<b>Imported images</b> (edit Material / Channel to correct the assignment)"))
        bottom_layout.addWidget(self.table)
        splitter.addWidget(top)
        splitter.addWidget(bottom)
        splitter.setSizes([300, 300])

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(hint)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.summary)
        self.refresh()

    # -- importing / removing -----------------------------------------------------------------

    def import_paths(self, paths: Iterable[str | Path]) -> ImportReport:
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            report = self.library.add_paths(paths)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.refresh()
        self.changed.emit()
        if report.errors:
            lines = [f"{p.name}: {msg}" for p, msg in report.errors[:15]]
            if len(report.errors) > 15:
                lines.append(f"... and {len(report.errors) - 15} more")
            QtWidgets.QMessageBox.warning(self, "Some files could not be imported", "\n".join(lines))
        return report

    def choose_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add texture images", "",
                                                          f"Images ({patterns});;All files (*)")
        if files:
            self.import_paths(files)

    def choose_folder(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Add a folder of textures (searched recursively)")
        if folder:
            self.import_paths([folder])

    def manage_channels(self) -> None:
        dialog = ChannelsDialog(self.library, self)
        dialog.exec()
        self.on_channels_changed()

    def on_channels_changed(self) -> None:
        """Refresh after channels were added/removed (and re-detect still-unassigned images)."""
        self.library.redetect_unassigned()
        self.refresh()
        self.changed.emit()

    def selected_material_names(self) -> list[str]:
        """Selected materials in tree order (a selected channel row counts for its material)."""
        wanted = set()
        for item in self.tree.selectedItems():
            top = item.parent() or item
            wanted.add(top.data(0, Qt.ItemDataRole.UserRole))
        ordered = []
        for i in range(self.tree.topLevelItemCount()):
            name = self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
            if name in wanted:
                ordered.append(name)
        return ordered

    def group_selected(self) -> None:
        names = self.selected_material_names()
        if len(names) < 2:
            QtWidgets.QMessageBox.information(
                self, "Group materials", "Select at least two materials in the list (Ctrl+click or Shift+click).")
            return
        dialog = GroupDialog(names, self.library.next_group_name(), self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        spec = dialog.spec()
        try:
            self.library.group_materials(spec.members, spec.name, spec.direction, spec.align)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot create the group", str(exc))
            return
        self.refresh()
        self.changed.emit()

    def edit_group(self, group_name: str | None = None) -> None:
        """Edit a group: by name, or the group of the selected material(s)."""
        if not isinstance(group_name, str):
            names = self.selected_material_names()
            group = next((g for n in names if (g := self.library.group_of(n))), None)
        else:
            group = next((g for g in self.library.groups if g.name == group_name), None)
        if group is None:
            QtWidgets.QMessageBox.information(
                self, "Edit group",
                "Select a material that belongs to a group (or double-click its Group cell).")
            return
        in_group = set(group.members)
        extra = [ov.name for ov in self.library.overview() if ov.name not in in_group]
        notes = {n: f"now in {g.name}" for n in extra if (g := self.library.group_of(n))}
        dialog = GroupDialog(list(group.members), group.name, self, spec=group, extra_names=extra, notes=notes)
        dialog.name.setText(group.name)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        try:
            self.library.update_group(group.name, dialog.spec())
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot edit the group", str(exc))
            return
        self.refresh()
        self.changed.emit()

    def _on_tree_double_clicked(self, item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if column == 3 and item.parent() is None:
            group = self.library.group_of(item.data(0, Qt.ItemDataRole.UserRole))
            if group is not None:
                self.edit_group(group.name)

    def _show_tree_menu(self, pos) -> None:
        menu = QtWidgets.QMenu(self)
        menu.addAction("Group selected…", self.group_selected)
        menu.addAction("Edit group…", self.edit_group)
        menu.addAction("Ungroup", self.ungroup_selected)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def ungroup_selected(self) -> None:
        groups = {g.name for n in self.selected_material_names() if (g := self.library.group_of(n))}
        if not groups:
            QtWidgets.QMessageBox.information(self, "Ungroup", "None of the selected materials is in a group.")
            return
        for name in groups:
            self.library.ungroup(name)
        self.refresh()
        self.changed.emit()

    def selected_entries(self) -> list[ImageEntry]:
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self._row_entries[r] for r in rows if r < len(self._row_entries)]

    def remove_selected(self) -> None:
        entries = self.selected_entries()
        if entries:
            self.library.remove(entries)
            self.refresh()
            self.changed.emit()

    def clear_all(self) -> None:
        if self.library.entries:
            self.library.clear()
            self.refresh()
            self.changed.emit()

    # -- editing handlers ------------------------------------------------------------------------

    def _channel_edited(self, entry: ImageEntry, channel: Channel | None) -> None:
        if self._refreshing or entry.channel is channel:
            return
        self.library.set_channel(entry, channel)
        self._schedule_refresh()

    def _material_edited(self, entry: ImageEntry, text: str) -> None:
        text = text.strip()
        if self._refreshing or not text or text == entry.material:
            return
        self.library.set_material(entry, text)
        self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        # Rebuild after the signal handler returns (the sender widget is destroyed by refresh()).
        QtCore.QTimer.singleShot(0, self._refresh_and_notify)

    def _refresh_and_notify(self) -> None:
        self.library.prune_groups()
        self.refresh()
        self.changed.emit()

    # -- views ------------------------------------------------------------------------------------

    def refresh(self) -> None:
        self._refreshing = True
        try:
            self._refresh_tree()
            self._refresh_table()
        finally:
            self._refreshing = False

    def _refresh_tree(self) -> None:
        self.tree.clear()
        bold = QtGui.QFont()
        bold.setBold(True)
        gray = QtGui.QBrush(QtGui.QColor(140, 140, 140))
        red = QtGui.QBrush(QtGui.QColor(220, 70, 70))
        for ov in self.library.overview():
            rw, rh = ov.reference_size
            group = self.library.group_of(ov.name)
            top = QtWidgets.QTreeWidgetItem([
                ov.name, f"{len(ov.channels)}/{len(self.library.registry.channels)} channels", f"{rw}×{rh}",
                f"▣ {group.name}" if group else ""])
            top.setFont(0, bold)
            top.setData(0, Qt.ItemDataRole.UserRole, ov.name)
            for channel in self.library.registry.channels:
                entries = ov.channels.get(channel)
                if entries:
                    e = entries[0]
                    size = f"{e.width}×{e.height}"
                    if (e.width, e.height) != (rw, rh):
                        size += f" → resized to {rw}×{rh}"
                    file_text = e.path.name + (f"  (+{len(entries) - 1} conflicting)" if len(entries) > 1 else "")
                    child = QtWidgets.QTreeWidgetItem([channel.label, file_text, size])
                    child.setIcon(0, QtGui.QIcon(pil_to_pixmap(e.thumbnail)))
                    if len(entries) > 1:
                        for col in range(3):
                            child.setForeground(col, red)
                else:
                    child = QtWidgets.QTreeWidgetItem([channel.label, "— missing (default value is used)", ""])
                    for col in range(3):
                        child.setForeground(col, gray)
                top.addChild(child)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)

        entries = self.library.entries
        unassigned = sum(1 for e in entries if e.channel is None)
        conflicts = len(self.library.conflicts())
        self.summary.setText(
            f"{len(self.library.overview())} materials · {len(entries)} images · "
            f"{unassigned} unassigned (ignored) · {conflicts} conflicts · {len(self.library.groups)} groups"
        )

    def _refresh_table(self) -> None:
        self.table.setRowCount(0)
        self._row_entries = list(self.library.entries)
        names = self.library.material_names()
        registry_channels = list(self.library.registry.channels)
        conflicting = {id(e) for es in self.library.conflicts().values() for e in es}
        orange = QtGui.QBrush(QtGui.QColor(230, 150, 30))
        red = QtGui.QBrush(QtGui.QColor(220, 70, 70))

        for row, entry in enumerate(self._row_entries):
            self.table.insertRow(row)
            self.table.setRowHeight(row, 38)

            thumb = QtWidgets.QTableWidgetItem()
            thumb.setIcon(QtGui.QIcon(pil_to_pixmap(entry.thumbnail)))
            self.table.setItem(row, COL_THUMB, thumb)

            file_item = QtWidgets.QTableWidgetItem(entry.path.name)
            file_item.setToolTip(str(entry.path))
            self.table.setItem(row, COL_FILE, file_item)

            material_combo = QtWidgets.QComboBox()
            material_combo.setEditable(True)
            material_combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
            material_combo.addItems(names)
            material_combo.setCurrentText(entry.material)
            commit = lambda e=entry, c=material_combo: self._material_edited(e, c.currentText())
            material_combo.lineEdit().editingFinished.connect(commit)
            material_combo.textActivated.connect(lambda _t, commit=commit: commit())
            self.table.setCellWidget(row, COL_MATERIAL, material_combo)

            channel_combo = QtWidgets.QComboBox()
            channel_combo.addItem("Unassigned", None)
            for channel in registry_channels:
                channel_combo.addItem(channel.label, channel)
            channel_combo.setCurrentIndex(
                0 if entry.channel is None else registry_channels.index(entry.channel) + 1)
            channel_combo.currentIndexChanged.connect(
                lambda _i, e=entry, c=channel_combo: self._channel_edited(e, c.currentData()))
            self.table.setCellWidget(row, COL_CHANNEL, channel_combo)

            self.table.setItem(row, COL_SIZE, QtWidgets.QTableWidgetItem(f"{entry.width}×{entry.height}"))

            if id(entry) in conflicting:
                text, brush = "Duplicate material+channel", red
            elif entry.channel is None:
                text, brush = "Unassigned – ignored", orange
            else:
                text, brush = ("Auto-detected" if entry.auto_detected else "Manual"), None
            if entry.notes:
                text += " · " + entry.notes[0].split(": ", 1)[-1]
            status = QtWidgets.QTableWidgetItem(text)
            if brush is not None:
                status.setForeground(brush)
            self.table.setItem(row, COL_STATUS, status)

    def set_enabled_for_editing(self, enabled: bool) -> None:
        for widget in (self.add_btn, self.folder_btn, self.remove_btn, self.clear_btn, self.channels_btn,
                       self.group_btn, self.edit_group_btn, self.ungroup_btn, self.table):
            widget.setEnabled(enabled)
