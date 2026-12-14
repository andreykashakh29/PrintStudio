"""PrintStudio 7 — приложение для Canon PIXMA G3470."""
import os, sys, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def main():
    from PySide6.QtCore import Qt, QTranslator, QLibraryInfo, QLocale
    from PySide6.QtWidgets import QApplication, QMessageBox
    from printstudio import core

    if core.IS_WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PrintStudio.G3470.7")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(core.APP_NAME)
    app.setStyle("Fusion")
    tr = QTranslator()
    if tr.load(QLocale("ru"), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)

    def excepthook(t, v, tb):
        core.log_error("unhandled")
        try:
            with open(os.path.join(core.data_dir(), "error.log"), "a", encoding="utf-8") as f:
                f.write("".join(traceback.format_exception(t, v, tb)))
        except Exception:
            pass
        QMessageBox.warning(None, core.APP_NAME, f"Произошла ошибка:\n{v}\n\nПрограмма продолжит работу. "
                                                 f"Подробности — в журнале (Настройки → Открыть журнал ошибок).")
    sys.excepthook = excepthook

    from printstudio.mainwindow import MainWindow
    w = MainWindow()
    from PySide6.QtWidgets import QSystemTrayIcon
    if "--tray" in sys.argv and QSystemTrayIcon.isSystemTrayAvailable():
        core.settings()["tray"] = True
        w.hide()
    else:
        w.show()
    files = [a for a in sys.argv[1:] if os.path.isfile(a)]
    if files:
        w.route_files(files)
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import tempfile
        p = os.path.join(tempfile.gettempdir(), "printstudio_crash.log")
        with open(p, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, "PrintStudio не смог запуститься.\nПодробности: " + p, "PrintStudio", 0x10)
        except Exception:
            print(traceback.format_exc())
