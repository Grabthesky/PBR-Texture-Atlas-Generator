"""Main window: wires the library panel, settings, background generation, preview and export."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .. import __version__
from ..core.channels import sort_channels
from ..core.export import export_atlases
from ..core.library import MaterialLibrary
from ..core.persistence import (
    PROJECT_EXTENSION, config_dir, Preferences, ProjectError, add_recent, apply_project, build_project_data,
    load_preferences, load_project, save_preferences, save_project,
)
from ..core.testdata import generate_test_materials
from ..resources import asset_path
from .library_panel import LibraryPanel
from .preview import AtlasPreview
from .settings_panel import SettingsPanel
from .workers import GenerateWorker, GenerationResult


class MainWindow(QtWidgets.QMainWindow):
    generation_finished = QtCore.Signal(bool)   # True = success (used by the automated GUI test)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PBR Texture Atlas Generator — prototype")
        self.resize(1500, 900)
        self.setWindowIcon(QtGui.QIcon(str(asset_path("icon.png"))))
        self.setAcceptDrops(True)

        self.library = MaterialLibrary()
        self.result: GenerationResult | None = None
        self._worker: GenerateWorker | None = None

        # left: library
        self.library_panel = LibraryPanel(self.library)
        self.library_panel.changed.connect(self._on_library_changed)

        # right: settings + actions + preview + report
        self.settings_panel = SettingsPanel()
        self.name_edit = QtWidgets.QLineEdit("atlas")
        self.name_edit.setToolTip("Base name of the exported files: <name>_BaseColor.png, ...")
        self.generate_btn = QtWidgets.QPushButton("Generate atlases")
        self.generate_btn.setStyleSheet("font-weight: bold; padding: 6px 14px;")
        self.generate_btn.clicked.connect(self.generate)
        self.export_btn = QtWidgets.QPushButton("Export PNG…")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_interactive)

        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(QtWidgets.QLabel("Export name:"))
        actions.addWidget(self.name_edit, 1)
        actions.addWidget(self.generate_btn)
        actions.addWidget(self.export_btn)

        self.preview = AtlasPreview()
        self.report_text = QtWidgets.QPlainTextEdit()
        self.report_text.setReadOnly(True)
        self.report_text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        self.regions_table = QtWidgets.QTableWidget(0, 9)
        self.regions_table.setHorizontalHeaderLabels(
            ["Material", "X", "Y", "W", "H", "Slot X", "Slot Y", "Slot W", "Slot H"])
        self.regions_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.regions_table.horizontalHeader().setStretchLastSection(True)
        self.regions_table.verticalHeader().setVisible(False)

        bottom_tabs = QtWidgets.QTabWidget()
        bottom_tabs.addTab(self.report_text, "Report && verification")
        bottom_tabs.addTab(self.regions_table, "Regions (shared by all channels)")

        right_split = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        right_split.addWidget(self.preview)
        right_split.addWidget(bottom_tabs)
        right_split.setSizes([560, 220])

        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.settings_panel)
        right_layout.addLayout(actions)
        right_layout.addWidget(right_split, 1)

        splitter = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.library_panel)
        splitter.addWidget(right)
        splitter.setSizes([680, 820])
        self.setCentralWidget(splitter)

        self.project_path: Path | None = None
        self.recent_projects: list[str] = []
        self.warn_unsaved_changes = True
        self._dirty = False
        self._build_menu()
        self.statusBar().showMessage("Import some textures to begin (File → Load sample test materials has a ready-made set)")
        self.load_saved_preferences()      # after the welcome text, so a settings warning stays visible

        # From here on, any change to the settings or the export name counts as an unsaved change.
        sp = self.settings_panel
        for combo in (sp.width_combo, sp.height_combo, sp.heuristic_combo):
            combo.currentIndexChanged.connect(self._mark_dirty)
        for spin in (sp.padding_spin, sp.extrusion_spin):
            spin.valueChanged.connect(self._mark_dirty)
        self.name_edit.textChanged.connect(self._mark_dirty)
        self._dirty = False
        self._update_title()

    # -- menu ----------------------------------------------------------------------------------------

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        for text, slot, shortcut in (
            ("New project", self.new_project_interactive, "Ctrl+N"),
            ("Open project…", self.open_project_interactive, "Ctrl+Shift+P"),
            ("Save project", self.save_project_interactive, "Ctrl+S"),
            ("Save project as…", lambda: self.save_project_interactive(save_as=True), "Ctrl+Shift+S"),
        ):
            file_menu.addAction(text, slot).setShortcut(shortcut)
        self.recent_menu = file_menu.addMenu("Open recent")
        self.recent_menu.aboutToShow.connect(self._rebuild_recent_menu)
        file_menu.addSeparator()
        for text, slot, shortcut in (
            ("Add images…", self.library_panel.choose_files, "Ctrl+O"),
            ("Add folder…", self.library_panel.choose_folder, "Ctrl+Shift+O"),
            ("Load sample test materials", self.load_sample_materials, None),
        ):
            action = file_menu.addAction(text, slot)
            if shortcut:
                action.setShortcut(shortcut)
        file_menu.addAction("Manage channels…", self.library_panel.manage_channels)
        file_menu.addAction("Group selected materials…", self.library_panel.group_selected)
        file_menu.addAction("Edit group of the selected material…", self.library_panel.edit_group)
        file_menu.addSeparator()
        gen = file_menu.addAction("Generate atlases", self.generate)
        gen.setShortcut("Ctrl+G")
        exp = file_menu.addAction("Export PNG…", self.export_interactive)
        exp.setShortcut("Ctrl+E")
        file_menu.addSeparator()
        self.warn_action = file_menu.addAction("Warn about unsaved changes")
        self.warn_action.setCheckable(True)
        self.warn_action.setChecked(True)
        self.warn_action.setToolTip("Ask before closing or replacing a project that has unsaved changes")
        self.warn_action.toggled.connect(self._on_warn_toggled)
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.close).setShortcut("Ctrl+Q")

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction("Open settings folder", self.open_settings_folder)
        help_menu.addAction("About…", self.show_about)

    # -- drag & drop ------------------------------------------------------------------------------------

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.import_paths(paths)

    # -- actions ------------------------------------------------------------------------------------------

    def import_paths(self, paths) -> None:
        report = self.library_panel.import_paths(paths)
        self.statusBar().showMessage(
            f"Imported {len(report.added)} image(s), skipped {len(report.skipped)} duplicate(s), "
            f"{len(report.errors)} error(s)")

    def load_sample_materials(self) -> None:
        folder = Path(tempfile.gettempdir()) / "pbr_atlas_samples"
        generate_test_materials(folder)
        self.import_paths([folder])

    def _refresh_preview_tabs(self) -> None:
        """A tab for EVERY channel (built-in and custom), generated or not."""
        assigned = {c for ov in self.library.overview() for c in ov.channels}
        self.preview.set_pending_channels(set(self.library.registry.channels), assigned)

    # -- help ---------------------------------------------------------------------------------------------

    def about_text(self) -> str:
        return (f"<b>PBR Texture Atlas Generator</b> {__version__}<br><br>"
                "Packs several PBR materials into one atlas per channel, keeping every channel in exactly "
                "the same position and size.<br><br>"
                f"Settings and logs: {config_dir()}")

    def show_about(self) -> None:
        QtWidgets.QMessageBox.about(self, "About PBR Texture Atlas Generator", self.about_text())

    def open_settings_folder(self) -> None:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def _pixmap_available(self) -> bool:
        """True when the preview currently shows a non-empty pixmap (used by the self-test)."""
        item = self.preview._pixmap_item
        return item is not None and not item.pixmap().isNull()

    # -- preferences (automatic) ---------------------------------------------------------------------

    def load_saved_preferences(self) -> list[str]:
        """Restore channels, atlas settings, export name and window size from the previous session."""
        prefs, warnings = load_preferences()
        if prefs is not None:
            warnings += self.library.registry.restore(prefs.channels)
            self.settings_panel.apply(prefs.settings)
            self.name_edit.setText(prefs.export_name)
            if prefs.window_geometry:
                self.restoreGeometry(QtCore.QByteArray.fromBase64(prefs.window_geometry.encode("ascii")))
            self.recent_projects = list(prefs.recent_projects)
            self.warn_unsaved_changes = prefs.warn_unsaved_changes
            self.warn_action.blockSignals(True)
            self.warn_action.setChecked(self.warn_unsaved_changes)
            self.warn_action.blockSignals(False)
            self.library_panel.refresh()
        self._refresh_preview_tabs()          # also without saved preferences: all channels get a tab
        self._rebuild_recent_menu()
        if warnings:
            self.statusBar().showMessage("Settings: " + " | ".join(warnings))
        return warnings

    def save_preferences(self) -> None:
        try:
            geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
            save_preferences(Preferences(
                channels=list(self.library.registry.channels),
                settings=self.settings_panel.settings(),
                export_name=self.name_edit.text(),
                window_geometry=geometry,
                recent_projects=self.recent_projects,
                warn_unsaved_changes=self.warn_unsaved_changes,
            ))
        except OSError as exc:   # read-only profile, full disk...: never block the user
            self.statusBar().showMessage(f"Could not save the settings: {exc}")

    # -- projects ----------------------------------------------------------------------------------------

    def _needs_save(self) -> bool:
        """Unsaved work worth asking about: something changed AND there is something to lose."""
        return self._dirty and (bool(self.library.entries) or self.project_path is not None)

    def _mark_dirty(self, *_args) -> None:
        self._dirty = True
        self._update_title()

    def _update_title(self) -> None:
        star = "*" if self._needs_save() else ""
        name = f"{self.project_path.stem} — " if self.project_path else ""
        self.setWindowTitle(f"{star}{name}PBR Texture Atlas Generator — prototype")

    def _on_warn_toggled(self, checked: bool) -> None:
        self.warn_unsaved_changes = checked
        self.save_preferences()

    # -- recent projects ------------------------------------------------------------------------------------

    def _remember_recent(self, path: str | Path) -> None:
        self.recent_projects = add_recent(self.recent_projects, path)
        self.save_preferences()
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self) -> None:
        menu = self.recent_menu
        menu.clear()
        if not self.recent_projects:
            menu.addAction("(no recent projects)").setEnabled(False)
            return
        for number, path in enumerate(self.recent_projects, start=1):
            p = Path(path)
            exists = p.exists()
            label = f"{number}. {p.name}   ({p.parent.name or p.parent})" + ("" if exists else "   — not found")
            action = menu.addAction(label.replace("&", "&&"), lambda _checked=False, path=path: self.open_recent(path))
            action.setStatusTip(path)
            action.setToolTip(path)
            action.setEnabled(exists)
        menu.addSeparator()
        menu.addAction("Clear list", self.clear_recent)

    def clear_recent(self) -> None:
        self.recent_projects = []
        self.save_preferences()
        self._rebuild_recent_menu()

    def open_recent(self, path: str) -> None:
        if not Path(path).exists():
            QtWidgets.QMessageBox.warning(self, "Project not found", f"This project no longer exists:\n{path}")
            self.recent_projects = [p for p in self.recent_projects if p != path]
            self.save_preferences()
            self._rebuild_recent_menu()
            return
        if self._confirm_discard_unsaved("opening another project"):
            self._open_with_dialogs(path)

    # -- unsaved changes ------------------------------------------------------------------------------------

    def _build_unsaved_box(self, action: str):
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setWindowTitle("Unsaved changes")
        box.setText("The project has unsaved changes.")
        box.setInformativeText(f"Do you want to save them before {action}?")
        buttons = {
            "save": box.addButton("Save", QtWidgets.QMessageBox.ButtonRole.AcceptRole),
            "discard": box.addButton("Discard", QtWidgets.QMessageBox.ButtonRole.DestructiveRole),
            "cancel": box.addButton("Cancel", QtWidgets.QMessageBox.ButtonRole.RejectRole),
        }
        box.setDefaultButton(buttons["save"])
        box.setEscapeButton(buttons["cancel"])
        remember = QtWidgets.QCheckBox("Don't remind me again")
        remember.setToolTip("Turn the reminder back on with File → Warn about unsaved changes")
        box.setCheckBox(remember)
        return box, buttons, remember

    def ask_unsaved_changes(self, action: str = "closing") -> tuple[str, bool]:
        """Show the reminder. Returns ("save" | "discard" | "cancel", dont_remind_again)."""
        box, buttons, remember = self._build_unsaved_box(action)
        box.exec()
        clicked = box.clickedButton()
        choice = next((name for name, button in buttons.items() if button is clicked), "cancel")
        return choice, remember.isChecked()

    def _save_before_leaving(self) -> bool:
        """Save the project (asking for a file name the first time). False if the user backed out."""
        path = self.project_path
        if path is None:
            chosen, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "Save project", "", f"PBR Atlas projects (*{PROJECT_EXTENSION})")
            if not chosen:
                return False
            path = Path(chosen)
        try:
            self.save_project(path)
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Save failed", str(exc))
            return False
        return True

    def _confirm_discard_unsaved(self, action: str) -> bool:
        """True when it is fine to continue (nothing to lose, reminder off, saved or discarded)."""
        if not (self.warn_unsaved_changes and self._needs_save()):
            return True
        choice, dont_remind = self.ask_unsaved_changes(action)
        if choice == "cancel" or (choice == "save" and not self._save_before_leaving()):
            return False
        if dont_remind:                     # only remembered when the user actually chose Save or Discard
            self.warn_action.setChecked(False)   # triggers _on_warn_toggled -> saved in the preferences
        return True

    def _clear_results(self) -> None:
        self.result = None
        self.export_btn.setEnabled(False)
        self.preview.set_atlas(None)
        self.report_text.clear()
        self.regions_table.setRowCount(0)

    def _show_loaded_state(self) -> None:
        self.library_panel.refresh()
        self._clear_results()
        self._refresh_preview_tabs()
        self._update_title()

    def new_project(self) -> None:
        self.library.clear()
        self.project_path = None
        self._show_loaded_state()
        self._dirty = False
        self._update_title()
        self.statusBar().showMessage("New project")

    def new_project_interactive(self) -> None:
        if self._confirm_discard_unsaved("starting a new project"):
            self.new_project()

    def open_project(self, path: str | Path) -> list[str]:
        """Replace the current materials by those of a project file. Returns warnings (missing files...)."""
        data, warnings = load_project(path)          # may raise ProjectError
        warnings += apply_project(self.library, data)
        self.settings_panel.apply(data.settings)
        self.name_edit.setText(data.export_name)
        self.project_path = Path(path)
        self._show_loaded_state()
        self._dirty = False                   # opening is not a change
        self._update_title()
        self._remember_recent(path)
        self.statusBar().showMessage(f"Opened {self.project_path.name}"
                                     + (f" — {len(warnings)} warning(s)" if warnings else ""))
        return warnings

    def save_project(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path else self.project_path
        if target is None:
            raise RuntimeError("No project file chosen")
        data = build_project_data(self.library, self.settings_panel.settings(), self.name_edit.text())
        saved = save_project(data, target)
        self.project_path = saved
        self._dirty = False
        self._update_title()
        self._remember_recent(saved)
        self.statusBar().showMessage(f"Project saved to {saved}")
        return saved

    def _show_warnings(self, title: str, warnings: list[str]) -> None:
        lines = warnings[:15] + ([f"... and {len(warnings) - 15} more"] if len(warnings) > 15 else [])
        QtWidgets.QMessageBox.warning(self, title, "\n".join(lines))

    def _open_with_dialogs(self, path: str | Path) -> bool:
        """Open a project, reporting problems in dialogs. False if it could not be opened."""
        try:
            warnings = self.open_project(path)
        except ProjectError as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot open the project", str(exc))
            return False
        if warnings:
            self._show_warnings("Project opened with warnings", warnings)
        return True

    def open_project_interactive(self) -> None:
        if not self._confirm_discard_unsaved("opening another project"):
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Open project", "", f"PBR Atlas projects (*{PROJECT_EXTENSION});;All files (*)")
        if path:
            self._open_with_dialogs(path)

    def handle_command_line(self, args: list[str]) -> None:
        """``app.exe project.pbratlas`` (what a double-click on a project will do) opens the project;
        any other arguments are images or folders to import."""
        if args and Path(args[0]).suffix.lower() == PROJECT_EXTENSION:
            self._open_with_dialogs(args[0])
            args = args[1:]
        if args:
            self.import_paths(args)

    def save_project_interactive(self, save_as: bool = False) -> None:
        path = None if save_as else self.project_path
        if path is None:
            chosen, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "Save project", "", f"PBR Atlas projects (*{PROJECT_EXTENSION})")
            if not chosen:
                return
            path = chosen
        try:
            self.save_project(path)
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Save failed", str(exc))

    def _on_library_changed(self) -> None:
        self._mark_dirty()
        self._refresh_preview_tabs()
        self.save_preferences()
        if self.result is not None:
            self.statusBar().showMessage("The material list changed — generate again to refresh the atlases")

    def _set_busy(self, busy: bool) -> None:
        self.generate_btn.setEnabled(not busy)
        self.settings_panel.setEnabled(not busy)
        self.library_panel.set_enabled_for_editing(not busy)
        self.export_btn.setEnabled(not busy and self.result is not None)

    def generate(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not self.library.entries:
            QtWidgets.QMessageBox.information(self, "Nothing to pack", "Import some texture images first.")
            return
        try:
            settings = self.settings_panel.settings()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid settings", str(exc))
            return
        self._set_busy(True)
        self.statusBar().showMessage("Generating atlases…")
        worker = GenerateWorker(self.library, settings, self)
        worker.succeeded.connect(self._on_generated)
        worker.failed.connect(self._on_failed)
        # Forget the thread only when it has really finished (and only if it is still the current
        # one): keeping a reference to a deleted QThread caused "C++ object already deleted".
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    @QtCore.Slot()
    def _on_worker_finished(self) -> None:
        # A plain bound-method slot (no lambda capturing the thread) avoids reference cycles that
        # could make Python's garbage collector destroy a QThread from the wrong thread.
        worker = self.sender()
        if worker is self._worker:
            self._worker = None
        if worker is not None:
            worker.deleteLater()

    def _on_generated(self, result: GenerationResult) -> None:
        self.result = result
        self._set_busy(False)
        self.preview.set_atlas(result.atlas)
        self._fill_regions(result)
        self.report_text.setPlainText(self._format_report(result))
        w, h = result.atlas.size
        verdict = "all synchronization checks passed" if result.report.ok else "VERIFICATION FAILED — see report"
        self.save_preferences()
        self.statusBar().showMessage(f"Generated {len(result.atlas.images)} atlases of {w}x{h} in "
                                     f"{result.seconds:.2f}s — {verdict}")
        self.generation_finished.emit(True)

    def _on_failed(self, message: str) -> None:
        self._set_busy(False)
        self.statusBar().showMessage("Generation failed")
        QtWidgets.QMessageBox.warning(self, "Cannot generate the atlases", message)
        self.generation_finished.emit(False)

    def _fill_regions(self, result: GenerationResult) -> None:
        table = self.regions_table
        table.setRowCount(0)
        for row, (name, p) in enumerate(result.atlas.layout.placements.items()):
            table.insertRow(row)
            values = [name, p.rect.x, p.rect.y, p.rect.w, p.rect.h, p.slot.x, p.slot.y, p.slot.w, p.slot.h]
            for col, value in enumerate(values):
                table.setItem(row, col, QtWidgets.QTableWidgetItem(str(value)))
        table.resizeColumnsToContents()

    @staticmethod
    def _format_report(result: GenerationResult) -> str:
        atlas = result.atlas
        layout, s = atlas.layout, atlas.settings
        w, h = atlas.size
        lines = [
            f"Atlas size        : {w} x {h}",
            f"Materials         : {len(layout.placements)}",
            f"Channels generated: {', '.join(c.label for c in sort_channels(atlas.images))}",
            f"Padding / extrusion: {s.padding}px / {s.extrusion}px  (margin per side: {s.margin}px)",
            f"Heuristic         : {s.heuristic.value if s.heuristic else 'best of all'}",
            f"Slot occupancy    : {layout.occupancy * 100:.1f}%   (content only: {layout.content_occupancy * 100:.1f}%)",
            f"Time              : {result.seconds:.2f}s",
            "",
        ]
        if layout.groups:
            lines.append("Groups (kept adjacent as rigid blocks):")
            for g in layout.groups.values():
                lines.append(f"  - {g.name}: {', '.join(g.members)}  [{g.direction}, align {g.align}]  "
                             f"block {g.rect.w}x{g.rect.h}, unused inside the block {layout.group_waste(g.name) * 100:.1f}%")
            lines.append("")
        lines += ["Synchronization verification:", result.report.format()]
        if atlas.warnings:
            lines += ["", "Warnings:"] + [f"  - {msg}" for msg in atlas.warnings]
        return "\n".join(lines)

    # -- export ------------------------------------------------------------------------------------------------

    def export_to(self, directory: str | Path) -> list[Path]:
        if self.result is None:
            raise RuntimeError("Generate the atlases first")
        files = export_atlases(self.result.atlas, directory, self.name_edit.text())
        self.statusBar().showMessage(f"Exported {len(files)} file(s) to {directory}")
        return files

    def export_interactive(self) -> None:
        if self.result is None:
            QtWidgets.QMessageBox.information(self, "Nothing to export", "Generate the atlases first.")
            return
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose the export folder")
        if not directory:
            return
        try:
            files = self.export_to(directory)
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Export failed", str(exc))
            return
        QtWidgets.QMessageBox.information(self, "Export complete",
                                          "Written:\n" + "\n".join(str(f) for f in files))

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if not self._confirm_discard_unsaved("closing"):
            event.ignore()
            return
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait()
        self._worker = None
        self.save_preferences()
        super().closeEvent(event)
