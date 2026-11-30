"""Headless end-to-end test of the real window (offscreen Qt): import -> generate -> preview -> export."""

import os

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from pbr_atlas.core.channels import CHANNELS, Channel  # noqa: E402
from pbr_atlas.ui.main_window import MainWindow  # noqa: E402


REAL_ASK_UNSAVED_CHANGES = MainWindow.ask_unsaved_changes


@pytest.fixture(autouse=True)
def no_blocking_unsaved_prompt(monkeypatch):
    """Most tests close windows that have unsaved changes: answer 'Discard' instead of blocking on a dialog.
    Tests of the prompt itself override this."""
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("discard", False))


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield application
    # Destroy every widget while the QApplication still exists; otherwise Qt may crash at interpreter exit.
    for widget in QtWidgets.QApplication.topLevelWidgets():
        if isinstance(widget, MainWindow):
            widget.warn_unsaved_changes = False      # never show a modal prompt during cleanup
        widget.close()
        widget.deleteLater()
    QtWidgets.QApplication.processEvents()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def run_generation(window, timeout_ms=30000):
    loop = QtCore.QEventLoop()
    outcome = []
    window.generation_finished.connect(lambda ok: (outcome.append(ok), loop.quit()))
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    window.generate()
    loop.exec()
    assert outcome, "generation timed out"
    return outcome[0]


def test_full_workflow(app, sample_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    window = MainWindow()
    window.show()

    # drag & drop of the sample folder
    mime = QtCore.QMimeData()
    mime.setUrls([QtCore.QUrl.fromLocalFile(str(sample_dir))])
    drop = QtGui.QDropEvent(QtCore.QPointF(10, 10), QtCore.Qt.DropAction.CopyAction, mime,
                            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
    window.dropEvent(drop)
    assert len(window.library.entries) == 16
    assert window.library_panel.table.rowCount() == 16
    assert window.library_panel.tree.topLevelItemCount() == 4

    # manual correction through the real combo box of the table
    row = next(i for i, e in enumerate(window.library_panel._row_entries) if e.channel is Channel.METALLIC)
    entry = window.library_panel._row_entries[row]
    combo = window.library_panel.table.cellWidget(row, 3)
    combo.setCurrentIndex(0)                       # Unassigned
    QtWidgets.QApplication.processEvents()
    assert entry.channel is None
    combo = window.library_panel.table.cellWidget(row, 3)
    combo.setCurrentIndex(CHANNELS.index(Channel.METALLIC) + 1)   # back to Metallic
    QtWidgets.QApplication.processEvents()
    assert entry.channel is Channel.METALLIC and not entry.auto_detected

    # settings through the real widgets
    window.settings_panel.width_combo.setCurrentIndex(window.settings_panel.width_combo.findData(1024))
    window.settings_panel.height_combo.setCurrentIndex(window.settings_panel.height_combo.findData(1024))
    window.settings_panel.padding_spin.setValue(3)
    window.settings_panel.extrusion_spin.setValue(2)

    assert run_generation(window) is True
    result = window.result
    assert result.report.ok, result.report.format()
    assert result.atlas.size == (1024, 1024)
    assert set(result.atlas.images) == set(CHANNELS)
    assert window.regions_table.rowCount() == 4

    # preview: every channel tab renders a pixmap equal to the atlas
    for channel in CHANNELS:
        window.preview.select_channel(channel)
        pixmap = window.preview._pixmap_item.pixmap()
        assert (pixmap.width(), pixmap.height()) == (1024, 1024)
    assert len(window.preview._overlay_items) == 8   # a rectangle and a label per material

    # export
    files = window.export_to(tmp_path)
    assert len(files) == 5
    for channel in CHANNELS:
        exported = np.asarray(Image.open(tmp_path / f"atlas_{channel.file_suffix}.png").convert("RGBA"))
        assert np.array_equal(exported, result.atlas.images[channel])
    window.close()


def test_failure_is_reported_not_crashing(app, sample_dir, monkeypatch):
    messages = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: messages.append(a[2]))
    window = MainWindow()
    window.import_paths([sample_dir])
    window.settings_panel.width_combo.setCurrentIndex(window.settings_panel.width_combo.findData(256))
    window.settings_panel.height_combo.setCurrentIndex(window.settings_panel.height_combo.findData(256))
    assert run_generation(window) is False
    assert messages and "do not fit" in messages[0]
    assert window.result is None
    window.close()


def _wait_for_worker_to_finish(window, timeout_s=5.0):
    import time
    deadline = time.monotonic() + timeout_s
    while window._worker is not None and time.monotonic() < deadline:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.005)
    assert window._worker is None, "the finished signal was never processed"


def _flush_deferred_deletes():
    QtWidgets.QApplication.processEvents()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    QtWidgets.QApplication.processEvents()


def test_generating_several_times_in_a_row(app, sample_dir, monkeypatch):
    """Regression: the second click on 'Generate' raised 'Internal C++ object already deleted'."""
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    window = MainWindow()
    window.import_paths([sample_dir])
    for _ in range(3):
        assert run_generation(window) is True
        _wait_for_worker_to_finish(window)           # queued 'finished' signal clears the reference
        _flush_deferred_deletes()
        assert window.generate_btn.isEnabled()
    # clicking while a worker exists but before the finished signal was processed is also safe
    assert run_generation(window) is True
    window.generate()
    window.generate()
    window.close()
    _flush_deferred_deletes()


def test_custom_channel_workflow_in_the_window(app, sample_dir, tmp_path, monkeypatch):
    import shutil
    from pbr_atlas.ui.channels_dialog import AddChannelDialog

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    extra = tmp_path / "extra"
    extra.mkdir()
    for name in ("checker_red", "stripes_green", "rings_blue", "dots_yellow"):
        shutil.copy(sample_dir / name / f"{name}_Roughness.png", extra / f"{name}_AO.png")

    window = MainWindow()
    window.import_paths([sample_dir, extra])
    panel = window.library_panel
    assert sum(1 for e in window.library.entries if e.channel is None) == 4   # AO unknown yet

    # the real dialog builds the channel (preset -> fields -> Channel)
    dialog = AddChannelDialog()
    dialog.preset.setCurrentIndex(dialog.preset.findText("Ambient Occlusion"))
    channel = dialog.build_channel()
    assert channel.label == "Ambient Occlusion" and "ao" in channel.keywords
    window.library.add_channel(channel)
    panel.on_channels_changed()
    assert all(e.channel is not None for e in window.library.entries)
    assert panel.table.cellWidget(0, 3).count() == 1 + 5          # Unassigned + 4 built-in + AO

    assert run_generation(window) is True
    result = window.result
    assert result.report.ok, result.report.format()
    assert len(result.atlas.images) == 5
    assert [window.preview.tabs.tabText(i) for i in range(window.preview.tabs.count())][-1] == "Ambient Occlusion"
    window.preview.select_channel(window.library.registry.channels[-1])
    assert window.preview._pixmap_item.pixmap().width() == result.atlas.size[0]

    files = window.export_to(tmp_path / "out")
    assert "atlas_AmbientOcclusion.png" in {f.name for f in files}
    window.close()


def test_new_channel_gets_a_tab_before_generating_and_can_be_edited(app, sample_dir, tmp_path, monkeypatch):
    import shutil
    from pbr_atlas.core.channels import Channel as Ch
    from pbr_atlas.ui.channels_dialog import AddChannelDialog, ChannelsDialog

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    extra = tmp_path / "extra"
    extra.mkdir()
    shutil.copy(sample_dir / "checker_red" / "checker_red_Roughness.png", extra / "checker_red_occlusion.png")

    window = MainWindow()
    window.import_paths([sample_dir, extra])
    tabs = window.preview.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        f"{c.label} (not generated)" for c in CHANNELS]                  # before generating: 4 pending tabs

    # 1) add a channel with the dialog -> its tab shows up immediately, no generation needed
    dialog = AddChannelDialog()
    dialog.preset.setCurrentIndex(dialog.preset.findText("Ambient Occlusion"))
    dialog.keywords.setText("ao")                                            # 'occlusion' not included yet
    window.library.add_channel(dialog.build_channel())
    window.library_panel.on_channels_changed()
    texts = [tabs.tabText(i) for i in range(tabs.count())]
    assert texts[-1] == "Ambient Occlusion (not generated)"
    window.preview.select_channel(window.library.registry.channels[-1])
    assert "no image is assigned" in window.preview.info.text()          # nothing assigned to AO yet
    assert next(e for e in window.library.entries if "occlusion" in e.path.name).channel is None

    # 2) edit it with the real dialogs: add a keyword -> the waiting image is assigned
    channels_dialog = ChannelsDialog(window.library)
    item = channels_dialog.list.topLevelItem(channels_dialog.list.topLevelItemCount() - 1)
    channel = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
    edit = AddChannelDialog(channels_dialog, channel, builtin=False)
    assert edit.name.text() == "Ambient Occlusion" and "ao" in edit.keywords.text()
    edit.keywords.setText("ao, occlusion")
    window.library.update_channel(channel, edit.build_channel())
    window.library_panel.on_channels_changed()
    assert next(e for e in window.library.entries if "occlusion" in e.path.name).channel == channel
    assert window.library.registry.channels[-1].keywords == ("ao", "occlusion")
    window.preview.select_channel(window.library.registry.channels[-1])
    assert "not generated yet" in window.preview.info.text()              # now it has an image

    # built-in channels: name and suffix are locked in the editor
    locked = AddChannelDialog(None, Ch.NORMAL, builtin=True)
    assert locked.name.isReadOnly() and locked.suffix.isReadOnly()
    assert locked.build_channel() == Ch.NORMAL

    # 3) generating turns the pending tab into a real atlas
    assert run_generation(window) is True
    assert window.result.report.ok
    texts = [tabs.tabText(i) for i in range(tabs.count())]
    assert "Ambient Occlusion" in texts and not any("not generated" in t for t in texts)
    window.close()


def test_group_workflow_in_the_window(app, sample_dir, tmp_path, monkeypatch):
    from pbr_atlas.ui.group_dialog import GroupDialog

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    window = MainWindow()
    window.import_paths([sample_dir])
    panel = window.library_panel
    tree = panel.tree
    names = [tree.topLevelItem(i).data(0, QtCore.Qt.ItemDataRole.UserRole) for i in range(tree.topLevelItemCount())]
    assert len(names) == 4

    # one selected material is not enough
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    tree.topLevelItem(0).setSelected(True)
    panel.group_selected()
    assert shown and "at least two" in shown[0]

    # select two materials (one via a child channel row) and accept the real dialog
    tree.topLevelItem(2).child(1).setSelected(True)
    assert panel.selected_material_names() == [names[0], names[2]]
    opened = {}

    def fake_exec(self):
        opened["members"] = self.members()
        self.name.setText("pair")
        self.direction.setCurrentIndex(self.direction.findData("vertical"))
        self.align.setCurrentIndex(self.align.findData("center"))
        self._move(1)                                    # reorder inside the dialog: first -> second
        self.members_list.setCurrentRow(0)
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(GroupDialog, "exec", fake_exec)
    panel.group_selected()
    assert opened["members"] == [names[0], names[2]]
    (group,) = window.library.groups
    assert group.name == "pair" and group.direction == "vertical" and group.align == "center"
    assert tree.topLevelItem(0).text(3) == "▣ pair" and tree.topLevelItem(1).text(3) == ""
    assert "1 groups" in panel.summary.text()

    # generate: the group is one adjacent block, drawn in the preview and listed in the report
    assert run_generation(window) is True
    result = window.result
    assert result.report.ok, result.report.format()
    first, second = (result.atlas.layout.placements[n].slot for n in group.members)
    assert first.bottom == second.y                      # stacked, touching
    assert "Groups (kept adjacent" in window.report_text.toPlainText() and "pair" in window.report_text.toPlainText()
    assert len(window.preview._overlay_items) == 4 * 2 + 2   # per material + group outline and label
    assert any(c.name == "Grouped materials are adjacent and aligned" and c.passed for c in result.report.checks)

    # ungroup through the panel
    tree.clearSelection()
    tree.topLevelItem(0).setSelected(True)
    panel.ungroup_selected()
    assert window.library.groups == [] and tree.topLevelItem(0).text(3) == ""
    window.close()


def test_group_dialog_validation_and_reordering(app):
    from pbr_atlas.ui.group_dialog import GroupDialog

    dialog = GroupDialog(["a", "b", "c"], "Group 1")
    dialog.members_list.setCurrentRow(2)
    dialog._move(-1)
    dialog._move(-1)
    assert dialog.members() == ["c", "a", "b"]
    spec = dialog.spec()
    assert spec.members == ("c", "a", "b") and spec.direction == "horizontal" and spec.align == "start"
    dialog.name.setText("  ")
    with pytest.raises(ValueError):
        dialog.spec()
    dialog.deleteLater()


def test_editing_an_existing_group_in_the_window(app, sample_dir, monkeypatch):
    from pbr_atlas.ui.group_dialog import GroupDialog

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    window = MainWindow()
    window.import_paths([sample_dir])
    panel, tree, lib = window.library_panel, window.library_panel.tree, window.library
    a, b, c, d = lib.material_names()
    lib.group_materials([a, b], name="tiles", direction="horizontal", align="start")
    lib.group_materials([c, d], name="other")
    panel.refresh()

    # nothing selected / material without group -> friendly message, no dialog
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(GroupDialog, "exec", lambda self: pytest.fail("dialog must not open"))
    panel.edit_group()
    assert shown and "belongs to a group" in shown[0]

    seen = {}

    def fake_exec(self):
        seen["title"] = self.windowTitle()
        seen["name"] = self.name.text()
        seen["direction"] = self.direction.currentData()
        seen["members"] = self.members()
        seen["labels"] = [self.members_list.item(i).text() for i in range(self.members_list.count())]
        self.name.setText("tiles v2")
        self.direction.setCurrentIndex(self.direction.findData("vertical"))
        self.align.setCurrentIndex(self.align.findData("end"))
        item = self.members_list.item(2)                        # an extra material, unchecked at first
        item.setCheckState(QtCore.Qt.CheckState.Checked)
        self.members_list.setCurrentRow(2)
        self._move(-2)                                          # new member to the front
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(GroupDialog, "exec", fake_exec)
    tree.clearSelection()
    tree.topLevelItem(1).setSelected(True)                       # material b (member of 'tiles')
    panel.edit_group()
    assert seen["title"] == "Edit group" and seen["name"] == "tiles"           # dialog was pre-filled
    assert seen["direction"] == "horizontal" and seen["members"] == [a, b]
    assert any("now in other" in text for text in seen["labels"])              # extras show their current group
    (tiles, other_left) = (lib.groups[0], lib.groups[1:])
    assert tiles.name == "tiles v2" and tiles.direction == "vertical" and tiles.align == "end"
    assert len(tiles.members) == 3 and c in tiles.members or d in tiles.members
    assert tree.topLevelItem(0).text(3) == "▣ tiles v2"

    # double-clicking the Group cell opens the same editor
    seen.clear()
    tree.itemDoubleClicked.emit(tree.topLevelItem(0), 3)
    assert seen["name"] == "tiles v2"
    seen.clear()
    tree.itemDoubleClicked.emit(tree.topLevelItem(0), 0)                        # other columns do not
    assert not seen

    assert run_generation(window) is True
    assert window.result.report.ok, window.result.report.format()
    window.close()


def test_channels_and_settings_are_remembered_between_sessions(app, sample_dir, tmp_path, monkeypatch):
    from pbr_atlas.core.channels import CHANNEL_PRESETS, Channel as Ch
    from pbr_atlas.core.persistence import config_dir

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    first = MainWindow()
    ao = first.library.add_channel(CHANNEL_PRESETS[0])
    first.library.update_channel(Ch.NORMAL, Ch.custom("n", ["normal", "bumpmap"], (7, 8, 9, 255)))
    first.library_panel.on_channels_changed()
    first.settings_panel.width_combo.setCurrentIndex(first.settings_panel.width_combo.findData(2048))
    first.settings_panel.padding_spin.setValue(9)
    first.settings_panel.extrusion_spin.setValue(4)
    first.settings_panel.heuristic_combo.setCurrentIndex(2)
    first.name_edit.setText("my scene")
    first.resize(1234, 777)
    first.close()                                                         # closing saves automatically
    assert (config_dir() / "settings.json").exists()

    second = MainWindow()                                                 # a brand new session
    labels = [c.label for c in second.library.registry.channels]
    assert labels[-1] == "Ambient Occlusion" and len(labels) == 5
    assert second.library.registry.get("normal").keywords[-2:] != ()      # edited keywords came back
    assert "bumpmap" in second.library.registry.get("normal").keywords
    s = second.settings_panel.settings()
    assert (s.width, s.height, s.padding, s.extrusion) == (2048, None, 9, 4) and s.heuristic is not None
    assert second.name_edit.text() == "my scene"
    second.import_paths([sample_dir])                                     # the restored channel is usable
    assert second.library_panel.table.cellWidget(0, 3).count() == 1 + 5
    second.close()


def test_a_corrupt_settings_file_does_not_stop_the_application(app, monkeypatch):
    from pbr_atlas.core.persistence import config_dir

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    config_dir().mkdir(parents=True)
    (config_dir() / "settings.json").write_text("{ this is not json")
    window = MainWindow()
    assert len(window.library.registry.channels) == 4
    assert "Settings" in window.statusBar().currentMessage()
    window.close()


def test_project_save_and_open_in_the_window(app, sample_dir, tmp_path, monkeypatch):
    import shutil
    from pbr_atlas.core.channels import CHANNEL_PRESETS

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    textures = tmp_path / "proj" / "textures"
    shutil.copytree(sample_dir, textures)

    window = MainWindow()
    window.import_paths([textures])
    window.library.add_channel(CHANNEL_PRESETS[0])
    a, b, c, d = window.library.material_names()
    window.library.group_materials([a, c], name="tiles", direction="vertical")
    window.library_panel.refresh()
    window.settings_panel.padding_spin.setValue(5)
    window.name_edit.setText("level1")
    saved = window.save_project(tmp_path / "proj" / "level1")
    assert saved.name == "level1.pbratlas" and "level1" in window.windowTitle()
    window.close()

    other = MainWindow()                                                   # another session opens it
    warnings = other.open_project(saved)
    assert warnings == []
    assert len(other.library.entries) == 16 and other.library.groups[0].name == "tiles"
    assert other.settings_panel.padding_spin.value() == 5 and other.name_edit.text() == "level1"
    assert other.library_panel.tree.topLevelItem(0).text(3) == "▣ tiles"
    assert "level1" in other.windowTitle() and other.result is None
    assert run_generation(other) is True and other.result.report.ok

    # saving again without a path reuses the project file; 'new project' clears everything
    assert other.save_project() == saved
    other.new_project()
    assert other.library.entries == [] and other.library.groups == [] and other.project_path is None
    assert other.library_panel.tree.topLevelItemCount() == 0 and not other.export_btn.isEnabled()
    other.close()


def test_opening_a_broken_project_is_reported_without_changing_the_session(app, sample_dir, tmp_path):
    from pbr_atlas.core.persistence import ProjectError

    window = MainWindow()
    window.import_paths([sample_dir])
    bad = tmp_path / "bad.pbratlas"
    bad.write_text("{ nope")
    with pytest.raises(ProjectError):
        window.open_project(bad)
    assert len(window.library.entries) == 16                               # untouched
    window.close()


# ======================================================================================================
# Preview tabs, unsaved-changes reminder, recent projects, command line
# ======================================================================================================

def _tab_texts(window):
    tabs = window.preview.tabs
    return [tabs.tabText(i) for i in range(tabs.count())]


def test_every_channel_has_a_preview_tab_even_with_nothing_imported(app):
    from pbr_atlas.core.channels import CHANNEL_PRESETS, Channel as Ch

    window = MainWindow()                                                   # no preferences, no project
    assert _tab_texts(window) == [f"{c.label} (not generated)" for c in CHANNELS]
    assert "no image is assigned" in window.preview.info.text()

    # the reported bug: with a custom channel, the built-in ones must not disappear
    window.library.add_channel(CHANNEL_PRESETS[0])
    window.library_panel.on_channels_changed()
    window.close()
    reopened = MainWindow()                                                 # new session, no project loaded
    assert _tab_texts(reopened) == [f"{c.label} (not generated)" for c in CHANNELS] + ["Ambient Occlusion (not generated)"]
    reopened.close()


def test_channels_without_images_keep_their_tab_after_generating(app, sample_dir, tmp_path):
    import shutil
    base_only = tmp_path / "base_only"
    base_only.mkdir()
    shutil.copy(sample_dir / "checker_red" / "checker_red_BaseColor.png", base_only)
    window = MainWindow()
    window.import_paths([base_only])
    assert run_generation(window) is True
    assert _tab_texts(window) == ["Base Color", "Normal (not generated)", "Roughness (not generated)",
                                  "Metallic (not generated)"]
    window.preview.select_channel(Channel.NORMAL)
    assert "no image is assigned" in window.preview.info.text()
    window.close()


def test_no_reminder_when_there_is_nothing_to_lose(app, monkeypatch):
    asked = []
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": asked.append(action) or ("cancel", False))
    window = MainWindow()
    window.settings_panel.padding_spin.setValue(9)          # a settings-only change with no materials/project
    assert window.close() is True and asked == []


def test_reminder_cancel_keeps_the_window_open(app, sample_dir, monkeypatch):
    asked = []
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes",
                        lambda self, action="closing": asked.append(action) or ("cancel", True))
    window = MainWindow()
    window.import_paths([sample_dir])
    assert window.windowTitle().startswith("*")             # the title flags unsaved changes
    window.show()
    assert window.close() is False and window.isVisible()
    assert asked == ["closing"]
    assert window.warn_unsaved_changes is True              # Cancel never records 'don't remind me'
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("discard", False))
    assert window.close() is True


def test_reminder_save_without_a_project_asks_for_a_file(app, sample_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("save", False))
    window = MainWindow()
    window.import_paths([sample_dir])
    window.show()

    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))    # user backs out
    assert window.close() is False and window.isVisible()

    target = tmp_path / "closing-save"
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    assert window.close() is True
    assert (tmp_path / "closing-save.pbratlas").exists()


def test_reminder_save_with_an_existing_project_overwrites_it(app, sample_dir, tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("save", False))
    window = MainWindow()
    window.import_paths([sample_dir])
    project = window.save_project(tmp_path / "p")
    assert not window.windowTitle().startswith("*")          # saved -> no star
    assert window.close() is True and window._needs_save() is False   # nothing changed: no prompt needed

    window = MainWindow()
    window.open_project(project)
    window.settings_panel.padding_spin.setValue(13)
    assert window.windowTitle().startswith("*") and window._needs_save()
    assert window.close() is True                            # 'Save' answered by the stub
    assert json.loads(project.read_text())["atlas_settings"]["padding"] == 13


def test_dont_remind_me_again_is_remembered_and_reversible(app, sample_dir, monkeypatch):
    from pbr_atlas.core.persistence import load_preferences

    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("discard", True))
    window = MainWindow()
    window.import_paths([sample_dir])
    assert window.close() is True
    assert window.warn_unsaved_changes is False and not window.warn_action.isChecked()
    assert load_preferences()[0].warn_unsaved_changes is False

    asked = []
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": asked.append(action) or ("cancel", False))
    second = MainWindow()                                    # next session: no reminder any more
    assert second.warn_unsaved_changes is False and not second.warn_action.isChecked()
    second.import_paths([sample_dir])
    assert second.close() is True and asked == []

    third = MainWindow()                                     # File -> Warn about unsaved changes turns it back on
    third.warn_action.setChecked(True)
    assert load_preferences()[0].warn_unsaved_changes is True
    third.import_paths([sample_dir])
    assert third.close() is False and asked == ["closing"]
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("discard", False))
    assert third.close() is True


def test_replacing_a_project_also_asks_first(app, sample_dir, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": asked.append(action) or ("cancel", False))
    window = MainWindow()
    window.import_paths([sample_dir])
    window.new_project_interactive()
    assert asked == ["starting a new project"] and len(window.library.entries) == 16     # cancelled: kept

    other = tmp_path / "o.pbratlas"
    clean = MainWindow()
    clean.import_paths([sample_dir])
    clean._dirty = False                                                                  # (e.g. just saved)
    clean.new_project_interactive()
    assert clean.library.entries == []                                                    # nothing to lose -> no prompt
    assert asked == ["starting a new project"]
    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", lambda self, action="closing": ("discard", False))
    window.new_project_interactive()
    assert window.library.entries == [] and not window.windowTitle().startswith("*")


def test_the_real_reminder_dialog_has_save_discard_cancel_and_a_checkbox(app, monkeypatch):
    window = MainWindow()
    box, buttons, remember = window._build_unsaved_box("closing")
    assert [b.text() for b in buttons.values()] == ["Save", "Discard", "Cancel"]
    assert remember.text() == "Don't remind me again" and not remember.isChecked()
    assert "before closing" in box.informativeText()

    def fake_exec(self):                                   # the user ticks the box and presses Discard
        self.checkBox().setChecked(True)
        next(b for b in self.buttons() if b.text() == "Discard").click()
        return 0

    monkeypatch.setattr(MainWindow, "ask_unsaved_changes", REAL_ASK_UNSAVED_CHANGES)
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", fake_exec)
    assert window.ask_unsaved_changes("closing") == ("discard", True)

    def fake_exec_cancel(self):
        next(b for b in self.buttons() if b.text() == "Cancel").click()
        return 0

    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", fake_exec_cancel)
    assert window.ask_unsaved_changes("closing") == ("cancel", False)
    window.close()


def test_recent_projects_list(app, sample_dir, tmp_path, monkeypatch):
    from pbr_atlas.core.persistence import load_preferences

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected warning dialog"))
    window = MainWindow()
    window.recent_menu.aboutToShow.emit()
    assert [a.text() for a in window.recent_menu.actions()] == ["(no recent projects)"]

    window.import_paths([sample_dir])
    first = window.save_project(tmp_path / "one")
    second = window.save_project(tmp_path / "two")
    assert window.recent_projects == [str(second), str(first)]               # most recent first
    window.save_project(first)                                               # saving again moves it to the top
    assert window.recent_projects == [str(first), str(second)]
    assert load_preferences()[0].recent_projects == [str(first), str(second)]  # persisted at once

    window.recent_menu.aboutToShow.emit()
    labels = [a.text() for a in window.recent_menu.actions() if a.text()]
    assert labels[0].startswith("1. one.pbratlas") and labels[1].startswith("2. two.pbratlas")
    assert labels[-1] == "Clear list"

    window.new_project()
    window.recent_menu.actions()[1].trigger()                                # open the 2nd entry from the menu
    assert window.project_path == second and len(window.library.entries) == 16
    assert window.recent_projects[0] == str(second)

    # a project that disappeared is shown disabled; trying to open it reports and forgets it
    second.unlink()
    window.recent_menu.aboutToShow.emit()
    entry = next(a for a in window.recent_menu.actions() if "two.pbratlas" in a.text())
    assert not entry.isEnabled() and "not found" in entry.text()
    warned = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    window.open_recent(str(second))
    assert warned and str(second) not in window.recent_projects

    window.clear_recent()
    assert window.recent_projects == [] and load_preferences()[0].recent_projects == []
    window.close()


def test_recent_projects_survive_a_restart_and_are_capped(app, sample_dir, tmp_path):
    window = MainWindow()
    window.import_paths([sample_dir])
    paths = [window.save_project(tmp_path / f"p{i:02d}") for i in range(13)]
    assert window.recent_projects == [str(p) for p in reversed(paths)][:10]   # capped at 10
    window.close()
    again = MainWindow()
    assert again.recent_projects == [str(p) for p in reversed(paths)][:10]
    again.recent_menu.aboutToShow.emit()
    assert len([a for a in again.recent_menu.actions() if a.text().startswith(tuple("0123456789"))]) == 10
    again.close()


def test_command_line_opens_a_project_or_imports_images(app, sample_dir, tmp_path, monkeypatch):
    import shutil
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    seed = MainWindow()
    seed.import_paths([sample_dir])
    project = seed.save_project(tmp_path / "level")
    seed.close()

    window = MainWindow()                                    # `app.exe level.pbratlas` (double-click)
    window.handle_command_line([str(project)])
    assert window.project_path == project and len(window.library.entries) == 16 and not warnings
    assert not window.windowTitle().startswith("*")
    window.close()

    extra = tmp_path / "extra"
    extra.mkdir()
    shutil.copy(sample_dir / "checker_red" / "checker_red_Normal.png", extra / "other_Normal.png")
    mixed = MainWindow()                                     # project first, then more images to import
    mixed.handle_command_line([str(project), str(extra)])
    assert len(mixed.library.entries) == 17 and mixed.project_path == project
    mixed.close()

    plain = MainWindow()                                     # only images/folders: just import them
    plain.handle_command_line([str(sample_dir)])
    assert len(plain.library.entries) == 16 and plain.project_path is None
    plain.close()

    bad = tmp_path / "broken.pbratlas"
    bad.write_text("{ nope")
    broken = MainWindow()                                    # a broken project is reported, the app still starts
    broken.handle_command_line([str(bad)])
    assert warnings and "Cannot read" in warnings[0] and broken.library.entries == []
    broken.close()


def test_window_has_an_icon_and_help_menu(app):
    window = MainWindow()
    assert not window.windowIcon().isNull()
    menus = {a.text().replace("&", ""): a.menu() for a in window.menuBar().actions()}
    assert set(menus) == {"File", "Help"}
    assert [a.text() for a in menus["Help"].actions()] == ["Open settings folder", "About…"]
    from pbr_atlas import __version__
    assert __version__ in window.about_text() and "Settings and logs" in window.about_text()
    window.close()
