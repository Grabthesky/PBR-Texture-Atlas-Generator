"""Entry point.

    python main.py [project.pbratlas] [image-or-folder ...]
    python main.py --selftest        # checks the installation and exits (0 = OK)
"""

import sys

from pbr_atlas.crashlog import install_excepthook


def _show_crash_dialog(text: str, log_path) -> None:
    from PySide6.QtWidgets import QApplication, QMessageBox

    if QApplication.instance() is None:
        return
    box = QMessageBox(QMessageBox.Icon.Critical, "Unexpected error",
                      "Something went wrong. The details were saved to:\n" + str(log_path) +
                      "\n\nYou can keep working, but consider saving your project.")
    box.setDetailedText(text)
    box.exec()


def _set_windows_app_id() -> None:
    """Lets Windows show the application's own icon in the taskbar (instead of Python's)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PBRAtlasGenerator.App")
        except Exception:
            pass


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    selftest = "--selftest" in args
    args = [a for a in args if a != "--selftest"]

    install_excepthook(None if selftest else _show_crash_dialog)
    _set_windows_app_id()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from pbr_atlas.resources import asset_path

    app = QApplication([sys.argv[0]])
    app.setApplicationName("PBR Texture Atlas Generator")
    app.setWindowIcon(QIcon(str(asset_path("icon.png"))))

    if selftest:
        from pbr_atlas.selftest import run_selftest
        return run_selftest()

    from pbr_atlas.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    if args:
        window.handle_command_line(args)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
