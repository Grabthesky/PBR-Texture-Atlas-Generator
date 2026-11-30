"""Dialog to create a group of materials that must stay adjacent in the atlas."""

from __future__ import annotations

from PySide6 import QtWidgets
from PySide6.QtCore import Qt

from ..core.atlas import GroupSpec


class GroupDialog(QtWidgets.QDialog):
    """Create or edit a group. Checked materials (in list order) are the members.

    ``member_names`` are listed checked; ``extra_names`` are listed unchecked so that other
    materials can be added when editing. ``notes`` maps a material to a short remark (e.g. the
    group it is in now; ticking it moves it here).
    """

    def __init__(self, member_names: list[str], default_name: str, parent=None,
                 spec: GroupSpec | None = None, extra_names: list[str] | None = None,
                 notes: dict[str, str] | None = None):
        super().__init__(parent)
        self._notes = notes or {}
        self.setWindowTitle("Edit group" if spec else "Group materials")
        self.setMinimumWidth(420)

        self.name = QtWidgets.QLineEdit(default_name)
        self.direction = QtWidgets.QComboBox()
        self.direction.addItem("Horizontal — side by side", "horizontal")
        self.direction.addItem("Vertical — stacked", "vertical")
        self.align = QtWidgets.QComboBox()
        self.align.addItem("Start (top / left)", "start")
        self.align.addItem("Center", "center")
        self.align.addItem("End (bottom / right)", "end")

        self.members_list = QtWidgets.QListWidget()
        self.members_list.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        for name in member_names:
            self._add_item(name, True)
        for name in extra_names or []:
            self._add_item(name, False)
        if spec is not None:
            self.direction.setCurrentIndex(self.direction.findData(spec.direction))
            self.align.setCurrentIndex(self.align.findData(spec.align))
        up = QtWidgets.QPushButton("Move up")
        up.clicked.connect(lambda: self._move(-1))
        down = QtWidgets.QPushButton("Move down")
        down.clicked.connect(lambda: self._move(1))
        side = QtWidgets.QVBoxLayout()
        side.addWidget(up)
        side.addWidget(down)
        side.addStretch(1)
        members_row = QtWidgets.QHBoxLayout()
        members_row.addWidget(self.members_list, 1)
        members_row.addLayout(side)

        form = QtWidgets.QFormLayout()
        form.addRow("Group name", self.name)
        form.addRow("Direction", self.direction)
        form.addRow("Alignment", self.align)
        note = QtWidgets.QLabel(
            "The group is packed as one rigid block, so its members always stay next to each other "
            "(each keeps its own padding + extrusion). Order inside the group = order below.")
        note.setWordWrap(True)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QtWidgets.QLabel("Materials in the group (tick = member; order = order below):"))
        layout.addLayout(members_row)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _add_item(self, name: str, checked: bool) -> None:
        note = self._notes.get(name)
        item = QtWidgets.QListWidgetItem(f"{name}  ({note})" if note else name)
        item.setData(Qt.ItemDataRole.UserRole, name)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.members_list.addItem(item)

    def _move(self, delta: int) -> None:
        row = self.members_list.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.members_list.count():
            return
        item = self.members_list.takeItem(row)
        self.members_list.insertItem(target, item)
        self.members_list.setCurrentRow(target)

    def members(self) -> list[str]:
        """Checked materials, in the order shown."""
        items = [self.members_list.item(i) for i in range(self.members_list.count())]
        return [it.data(Qt.ItemDataRole.UserRole) for it in items if it.checkState() == Qt.CheckState.Checked]

    def spec(self) -> GroupSpec:
        return GroupSpec(self.name.text().strip(), tuple(self.members()),
                         self.direction.currentData(), self.align.currentData())

    def accept(self) -> None:
        try:
            self.spec()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid group", str(exc))
            return
        super().accept()
