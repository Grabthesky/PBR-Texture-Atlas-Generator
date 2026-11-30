"""Packing settings: atlas size, padding, extrusion, heuristic."""

from __future__ import annotations

from PySide6 import QtWidgets

from ..core.atlas import AtlasSettings
from ..core.packer import Heuristic

SIZES = (256, 512, 1024, 2048, 4096, 8192)


class SettingsPanel(QtWidgets.QGroupBox):
    def __init__(self, parent=None):
        super().__init__("Atlas settings", parent)
        self.width_combo = self._size_combo()
        self.height_combo = self._size_combo()
        self.padding_spin = QtWidgets.QSpinBox()
        self.padding_spin.setRange(0, 64)
        self.padding_spin.setValue(2)
        self.padding_spin.setToolTip("Empty pixels kept between the extruded edge and the neighbouring material")
        self.extrusion_spin = QtWidgets.QSpinBox()
        self.extrusion_spin.setRange(0, 64)
        self.extrusion_spin.setValue(2)
        self.extrusion_spin.setToolTip("Edge pixels replicated outwards around each material (avoids bleeding)")
        self.heuristic_combo = QtWidgets.QComboBox()
        self.heuristic_combo.addItem("Try all (tightest result)", None)
        for h in Heuristic:
            self.heuristic_combo.addItem(h.value, h)

        form = QtWidgets.QFormLayout(self)
        form.addRow("Width", self.width_combo)
        form.addRow("Height", self.height_combo)
        form.addRow("Padding (px)", self.padding_spin)
        form.addRow("Edge extrusion (px)", self.extrusion_spin)
        form.addRow("MaxRects heuristic", self.heuristic_combo)

    @staticmethod
    def _size_combo() -> QtWidgets.QComboBox:
        combo = QtWidgets.QComboBox()
        combo.addItem("Auto (power of two)", None)
        for size in SIZES:
            combo.addItem(f"{size}", size)
        combo.setToolTip("Auto picks the smallest power-of-two size in which everything fits")
        return combo

    @staticmethod
    def _select(combo: QtWidgets.QComboBox, value) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return
        combo.setCurrentIndex(0)          # unknown value (e.g. a size no longer offered) -> first entry

    def apply(self, settings: AtlasSettings) -> None:
        """Show ``settings`` in the widgets."""
        self._select(self.width_combo, settings.width)
        self._select(self.height_combo, settings.height)
        self._select(self.heuristic_combo, settings.heuristic)
        self.padding_spin.setValue(settings.padding)
        self.extrusion_spin.setValue(settings.extrusion)

    def settings(self) -> AtlasSettings:
        return AtlasSettings(
            width=self.width_combo.currentData(),
            height=self.height_combo.currentData(),
            padding=self.padding_spin.value(),
            extrusion=self.extrusion_spin.value(),
            heuristic=self.heuristic_combo.currentData(),
        )
