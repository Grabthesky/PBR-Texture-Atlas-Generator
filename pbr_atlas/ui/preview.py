"""Atlas preview: one zoomable/pannable view shared by all channels.

Switching the channel tab keeps the zoom and scroll position, so flipping between
Base Color / Normal / Roughness / Metallic makes any desynchronization easy to see.
"""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from ..core.atlas import AtlasSet
from ..core.channels import Channel, sort_channels
from .qt_utils import array_to_pixmap, checker_pixmap


class _LabelItem(QtWidgets.QGraphicsItem):
    """Screen-space label (does not scale with the zoom)."""

    def __init__(self, text: str, color: QtGui.QColor):
        super().__init__()
        self.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self._text, self._color = text, color
        self._font = QtGui.QFont()
        self._font.setPointSize(9)
        metrics = QtGui.QFontMetrics(self._font)
        self._rect = QtCore.QRectF(0, 0, metrics.horizontalAdvance(text) + 8, metrics.height() + 4)

    def boundingRect(self) -> QtCore.QRectF:
        return self._rect

    def paint(self, painter, option, widget=None) -> None:
        painter.fillRect(self._rect, QtGui.QColor(0, 0, 0, 170))
        painter.setPen(self._color)
        painter.setFont(self._font)
        painter.drawText(self._rect, Qt.AlignmentFlag.AlignCenter, self._text)


class _ZoomView(QtWidgets.QGraphicsView):
    MIN_ZOOM, MAX_ZOOM = 0.02, 64.0

    def __init__(self, scene: QtWidgets.QGraphicsScene):
        super().__init__(scene)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QtGui.QColor(40, 40, 40))

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        new_zoom = self.transform().m11() * factor
        if self.MIN_ZOOM <= new_zoom <= self.MAX_ZOOM:
            self.scale(factor, factor)

    def fit(self) -> None:
        if not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def actual_size(self) -> None:
        self.resetTransform()


class AtlasPreview(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._atlas: AtlasSet | None = None
        self._pixmaps: dict[Channel, QtGui.QPixmap] = {}
        self._overlay_items: list[QtWidgets.QGraphicsItem] = []
        self._slot_items: list[QtWidgets.QGraphicsItem] = []
        self._pixmap_item: QtWidgets.QGraphicsPixmapItem | None = None
        self._tab_channels: list[Channel] = []
        self._pending: set[Channel] = set()
        self._assigned: set[Channel] = set()
        self._info_text = "No atlas generated yet"
        self._checker_item: QtWidgets.QGraphicsRectItem | None = None

        self.tabs = QtWidgets.QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.scene = QtWidgets.QGraphicsScene(self)
        self.view = _ZoomView(self.scene)

        self.show_regions = QtWidgets.QCheckBox("Material regions")
        self.show_regions.setChecked(True)
        self.show_regions.toggled.connect(self._refresh_overlays)
        self.show_slots = QtWidgets.QCheckBox("Slots (padding + extrusion)")
        self.show_slots.toggled.connect(self._refresh_overlays)
        fit_btn = QtWidgets.QPushButton("Fit")
        fit_btn.clicked.connect(self.view.fit)
        actual_btn = QtWidgets.QPushButton("100%")
        actual_btn.clicked.connect(self.view.actual_size)
        self.info = QtWidgets.QLabel("No atlas generated yet")

        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self.show_regions)
        bar.addWidget(self.show_slots)
        bar.addStretch(1)
        bar.addWidget(self.info)
        bar.addWidget(fit_btn)
        bar.addWidget(actual_btn)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)
        layout.addWidget(self.view, 1)
        layout.addLayout(bar)

    # -- public -------------------------------------------------------------------------

    def set_atlas(self, atlas: AtlasSet | None) -> None:
        previous = self._current_or_none()
        self._atlas = atlas
        self._pixmaps.clear()
        self.scene.clear()
        self._overlay_items, self._slot_items = [], []
        self._pixmap_item = self._checker_item = None
        if atlas is None:
            self._info_text = "No atlas generated yet"
            self._rebuild_tabs(previous)
            return

        w, h = atlas.size
        self.scene.setSceneRect(QtCore.QRectF(-20, -20, w + 40, h + 40))
        self._checker_item = self.scene.addRect(QtCore.QRectF(0, 0, w, h), QtGui.QPen(Qt.PenStyle.NoPen),
                                                QtGui.QBrush(checker_pixmap()))
        self._checker_item.setZValue(-1)
        self._pixmap_item = self.scene.addPixmap(QtGui.QPixmap())
        self._build_overlays(atlas)
        self._info_text = f"{w}x{h} px   occupancy {atlas.layout.occupancy * 100:.1f}%"
        self._rebuild_tabs(previous)
        self.view.resetTransform()
        self.view.fit()

    def set_pending_channels(self, channels, assigned=None) -> None:
        """Channels that should have a tab even though no atlas exists for them yet.

        ``assigned`` = the channels that have at least one image (used only for the hint text)."""
        self._pending = set(channels)
        self._assigned = set(channels) if assigned is None else set(assigned)
        self._rebuild_tabs(self._current_or_none())

    def current_channel(self) -> Channel:
        return self._tab_channels[self.tabs.currentIndex()]

    def select_channel(self, channel: Channel) -> None:
        self.tabs.setCurrentIndex(self._tab_channels.index(channel))

    # -- internals --------------------------------------------------------------------------

    def _current_or_none(self) -> Channel | None:
        i = self.tabs.currentIndex()
        return self._tab_channels[i] if 0 <= i < len(self._tab_channels) else None

    def _is_generated(self, channel: Channel) -> bool:
        return self._atlas is not None and channel in self._atlas.images

    def _rebuild_tabs(self, keep: Channel | None) -> None:
        """One tab per generated channel, plus one per pending (assigned but not yet generated) channel."""
        generated = set(self._atlas.images) if self._atlas is not None else set()
        self._tab_channels = sort_channels(generated | self._pending)
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for channel in self._tab_channels:
            self.tabs.addTab(channel.label if channel in generated else f"{channel.label} (not generated)")
        index = self._tab_channels.index(keep) if keep in self._tab_channels else 0
        if self._tab_channels:
            self.tabs.setCurrentIndex(index)
        self.tabs.blockSignals(False)
        if self._tab_channels:
            self._show_channel(self._tab_channels[index])
        else:
            self.info.setText(self._info_text)

    def _on_tab_changed(self, index: int) -> None:
        if 0 <= index < len(self._tab_channels):
            self._show_channel(self._tab_channels[index])

    def _show_channel(self, channel: Channel) -> None:
        if not self._is_generated(channel):
            if self._pixmap_item is not None:
                self._pixmap_item.setPixmap(QtGui.QPixmap())
            if channel in self._assigned:
                self.info.setText(f"{channel.label}: not generated yet — press “Generate atlases”")
            else:
                self.info.setText(f"{channel.label}: no image is assigned to this channel")
            return
        if channel not in self._pixmaps:
            self._pixmaps[channel] = array_to_pixmap(self._atlas.images[channel])
        if self._pixmap_item is not None:
            self._pixmap_item.setPixmap(self._pixmaps[channel])
        self.info.setText(self._info_text)

    def _build_overlays(self, atlas: AtlasSet) -> None:
        for index, (name, placement) in enumerate(atlas.layout.placements.items()):
            color = QtGui.QColor.fromHsv((index * 67) % 360, 200, 255)
            pen = QtGui.QPen(color, 2)
            pen.setCosmetic(True)
            r = placement.rect
            rect_item = self.scene.addRect(QtCore.QRectF(r.x, r.y, r.w, r.h), pen)
            label = _LabelItem(f"{name}  {r.w}x{r.h} @ ({r.x},{r.y})", color)
            label.setPos(r.x, r.y)
            self.scene.addItem(label)
            self._overlay_items.extend([rect_item, label])

            slot_pen = QtGui.QPen(color, 1, Qt.PenStyle.DashLine)
            slot_pen.setCosmetic(True)
            s = placement.slot
            self._slot_items.append(self.scene.addRect(QtCore.QRectF(s.x, s.y, s.w, s.h), slot_pen))
        for name, group in atlas.layout.groups.items():
            pen = QtGui.QPen(QtGui.QColor(255, 255, 255), 3, Qt.PenStyle.DashDotLine)
            pen.setCosmetic(True)
            r = group.rect
            self._overlay_items.append(self.scene.addRect(QtCore.QRectF(r.x, r.y, r.w, r.h), pen))
            label = _LabelItem(f"group: {name}", QtGui.QColor(255, 255, 255))
            label.setPos(r.x, r.bottom)
            self.scene.addItem(label)
            self._overlay_items.append(label)
        self._refresh_overlays()

    def _refresh_overlays(self) -> None:
        for item in self._overlay_items:
            item.setVisible(self.show_regions.isChecked())
        for item in self._slot_items:
            item.setVisible(self.show_slots.isChecked())
