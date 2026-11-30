"""Small helpers to move pixels between numpy / PIL and Qt."""

from __future__ import annotations

import numpy as np
from PIL import Image
from PySide6 import QtGui


def array_to_pixmap(arr: np.ndarray) -> QtGui.QPixmap:
    """RGBA uint8 array (H, W, 4) -> QPixmap (the pixel data is copied)."""
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    image = QtGui.QImage(arr.data, w, h, w * 4, QtGui.QImage.Format.Format_RGBA8888)
    return QtGui.QPixmap.fromImage(image.copy())


def pil_to_pixmap(img: Image.Image) -> QtGui.QPixmap:
    return array_to_pixmap(np.asarray(img.convert("RGBA")))


def checker_pixmap(cell: int = 8) -> QtGui.QPixmap:
    pm = QtGui.QPixmap(cell * 2, cell * 2)
    pm.fill(QtGui.QColor(70, 70, 70))
    painter = QtGui.QPainter(pm)
    painter.fillRect(0, 0, cell, cell, QtGui.QColor(95, 95, 95))
    painter.fillRect(cell, cell, cell, cell, QtGui.QColor(95, 95, 95))
    painter.end()
    return pm
