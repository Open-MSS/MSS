# -*- coding: utf-8 -*-
"""

    mslib.utils.msui_qt
    ~~~~~~~~~~~~~~~~~~~

    This module helps with qt

    This file is part of MSS.

    :copyright: Copyright 2017-2018 Joern Ungermann, Reimar Bauer
    :copyright: Copyright 2017-2026 by the MSS team, see AUTHORS.
    :license: APACHE-2.0, see LICENSE for details.

    Licensed under the Apache License, Version 2.0 (the "License");
    you may not use this file except in compliance with the License.
    You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

    Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS,
    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
    See the License for the specific language governing permissions and
    limitations under the License.
"""

import csv
import io
import logging
import os
import re
import platform
import sys
import traceback

from PyQt5 import QtCore, QtWidgets, QtGui  # noqa

from mslib.msui.utils.config import config_loader
from mslib.utils import FatalUserError


def get_open_filename_qt(*args):
    filename = QtWidgets.QFileDialog.getOpenFileName(*args)
    return filename[0] if isinstance(filename, tuple) else str(filename)


def get_open_filenames_qt(*args):
    """
    To select multiple files simultaneously
    """
    filenames = QtWidgets.QFileDialog.getOpenFileNames(*args)
    return filenames[0] if isinstance(filenames, tuple) else str(filenames)


def get_save_filename_qt(*args):
    _filename = QtWidgets.QFileDialog.getSaveFileName(*args)
    if isinstance(_filename, tuple):
        # ToDo when can this be only a str
        extension = re.sub(r'\w.*\(\*', '', _filename[1][:-1])
        filename = _filename[0]
        if not filename.endswith(extension):
            filename = f'{filename}{extension}'
        return filename
    return _filename


def get_pickertype(pickertype=None):
    if pickertype is None:
        return config_loader(dataset="filepicker_default")
    if pickertype not in ["qt", "default"]:
        raise FatalUserError(f"Unknown file picker type '{pickertype}'.")
    return pickertype


def get_open_filename(parent, title, dirname, filt, pickertype=None):
    pickertype = get_pickertype(pickertype)
    if pickertype in ["qt", "default"]:
        # qt filepicker takes file filters separated by ';;'
        filename = get_open_filename_qt(parent, title, os.path.expanduser(dirname), filt)
    else:
        raise FatalUserError(f"Unknown file picker type '{pickertype}'.")
    logging.debug("Selected '%s'", filename)
    if filename == "":
        filename = None
    return filename


def get_open_filenames(parent, title, dirname, filt, pickertype=None):
    """
    Opens multiple files simultaneously
    Currently implemented only in kmloverlay_dockwidget.py
    """
    pickertype = get_pickertype(pickertype)
    if pickertype in ["qt", "default"]:
        filename = get_open_filenames_qt(parent, title, os.path.expanduser(dirname), filt)
    else:
        raise FatalUserError(f"Unknown file picker type '{pickertype}'.")
    logging.debug("Selected '%s'", filename)
    if filename == []:
        filename = None
    return filename


def get_save_filename(parent, title, filename, filt, pickertype=None):
    pickertype = get_pickertype(pickertype)
    if pickertype in ["qt", "default"]:
        filename = get_save_filename_qt(parent, title, os.path.expanduser(filename), filt)
    else:
        raise FatalUserError(f"Unknown file picker type '{pickertype}'.")
    logging.debug("Selected '%s'", filename)
    if filename == "":
        filename = None
    return filename


def variant_to_string(variant):
    if isinstance(variant, QtCore.QVariant):
        return str(variant.value())
    return str(variant)


def variant_to_float(variant, locale=QtCore.QLocale()):
    if isinstance(variant, QtCore.QVariant):
        value = variant.value()
    else:
        value = variant

    if isinstance(value, (int, float)):
        return value
    try:
        float_value, ok = locale.toDouble(value)
        if not ok:
            raise ValueError
    except TypeError:  # neither float nor string, try Python conversion
        logging.error("Unexpected type in float conversion: %s=%s",
                      type(value), value)
        float_value = float(value)
    except ValueError:
        # Not parseable with the locale's decimal point, e.g. a plain "."
        # on a locale that expects a "," (QItemDelegate's default
        # setEditorData does not reformat the value for the locale).
        # Fall back to Python's locale-independent parser.
        float_value = float(value)
    return float_value


# to store config by QSettings
QtCore.QCoreApplication.setOrganizationName("msui")


# PyQt5 silently aborts on a Python Exception
def excepthook(type_, value, traceback_):
    """
    This dumps the error to console, logging (i.e. logfile), and tries to open a MessageBox for GUI users.
    """
    import mslib
    import mslib.utils
    tb = "".join(traceback.format_exception(type_, value, traceback_))
    traceback.print_exception(type_, value, traceback_)
    logging.critical("MSS Version: %s", mslib.__version__)
    logging.critical("Python Version: %s", sys.version)
    logging.critical("Platform: %s (%s)", platform.platform(), platform.architecture())
    logging.critical("Fatal error: %s", tb)

    if type_ is mslib.utils.FatalUserError:
        QtWidgets.QMessageBox.critical(
            None, "fatal error",
            plain_text_as_html(f"Fatal user error in MSS {mslib.__version__} on {platform.platform()}\n"
                               f"Python {sys.version}\n"
                               f"\n"
                               f"{value}"))
    else:
        QtWidgets.QMessageBox.critical(
            None, "fatal error",
            plain_text_as_html(f"Fatal error in MSS {mslib.__version__} on {platform.platform()}\n"
                               f"Python {sys.version}\n"
                               f"\n"
                               f"Please report bugs in MSS to https://github.com/Open-MSS/MSS\n"
                               f"\n"
                               f"Information about the fatal error:\n"
                               f"\n"
                               f"{tb}"))


def figure_to_clipboard(figure):
    """
    Render a Matplotlib figure to PNG and place it on the system clipboard,
    so it can be pasted into the mscolab chat, or any other application,
    without saving it to disk first.
    """
    buf = io.BytesIO()
    figure.savefig(buf, format="png")
    image = QtGui.QImage.fromData(buf.getvalue(), "PNG")
    QtWidgets.QApplication.clipboard().setImage(image)


def table_to_csv_clipboard(view):
    """
    Copy the content of a QTableView to the system clipboard as CSV text, so
    it can be pasted into a spreadsheet, or any other application, without
    saving it to disk first. Columns that are empty in every row are left
    out, e.g. those hidden behind a collapsed performance settings view.

    Numbers are formatted with the system locale's decimal point, the same
    one Qt's item views use to display a raw int/float value, so the copy
    matches what is shown on screen. Where that decimal point is a comma,
    the field delimiter switches to ";" (the usual European CSV/Excel
    convention) so the text stays unambiguous to parse.
    """
    model = view.model()
    rows = range(model.rowCount())
    locale = QtCore.QLocale()

    def cell_text(row, column):
        variant = model.index(row, column).data()
        value = variant.value() if isinstance(variant, QtCore.QVariant) else variant
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, (int, float)):
            return locale.toString(value)
        return str(value)

    columns = [column for column in range(model.columnCount())
               if any(cell_text(row, column).strip() for row in rows)]
    delimiter = ";" if locale.decimalPoint() == "," else ","
    buf = io.StringIO()
    csv_writer = csv.writer(buf, delimiter=delimiter)
    csv_writer.writerow(
        [variant_to_string(model.headerData(column, QtCore.Qt.Horizontal)).replace("\n", " ")
         for column in columns])
    for row in rows:
        csv_writer.writerow([cell_text(row, column) for column in columns])
    QtWidgets.QApplication.clipboard().setText(buf.getvalue())


def plain_text_as_html(text):
    """
    text for a tooltip or a static QMessageBox function, so that it is shown as it is, markup included

    Tooltips and message boxes guess with Qt.mightBeRichText whether a text is rich text. A text of a server or of
    another user, e.g. a WMS title, abstract or error message, or an exception message, that looks like markup is
    rendered and its resources are loaded, e.g. <img src="file://host/s/x.png">, which Windows fetches from an SMB
    share without any click. Such text is converted to rich text that shows it literally: line breaks are kept,
    runs of spaces are shown as one and the text wraps. Text that doesn't look like markup is shown as plain text
    anyway and is returned as it is.

    Every message box of msui with a text that is not a constant uses this, plain_text_message_box or show_popup;
    tests/_test_utils/test_qt.py checks that.
    """
    text = str(text)
    if not QtCore.Qt.mightBeRichText(text):
        return text
    return QtCore.Qt.convertFromPlainText(text, QtCore.Qt.WhiteSpaceNormal)


def plain_text_message_box(icon, title, text, buttons, parent):
    """
    A QMessageBox that shows text as plain text, for a message box that has to be built, e.g. for its default button
    """
    box = QtWidgets.QMessageBox(icon, title, str(text), buttons, parent)
    box.setTextFormat(QtCore.Qt.PlainText)
    return box


def show_popup(parent, title, message, icon=0):
    """
        title: Title of message box
        message: Display Message, shown as plain text, it often comes from a server
        icon: 0 = Error Icon, 1 = Information Icon
    """
    if icon == 0:
        QtWidgets.QMessageBox.critical(parent, title, plain_text_as_html(message))
    elif icon == 1:
        QtWidgets.QMessageBox.information(parent, title, plain_text_as_html(message))


# TableView drag and drop
def dropEvent(self, event):
    target_row = self.indexAt(event.pos()).row()
    if target_row == -1:
        target_row = self.model().rowCount() - 1
    source_row = event.source().currentIndex().row()
    wps = [self.model().waypoints[source_row]]
    if target_row > source_row:
        self.model().insertRows(target_row + 1, 1, waypoints=wps)
        self.model().removeRows(source_row)
    elif target_row < source_row:
        self.model().removeRows(source_row)
        self.model().insertRows(target_row, 1, waypoints=wps)
    event.accept()


def dragEnterEvent(self, event):
    event.accept()


class CheckableComboBox(QtWidgets.QComboBox):
    """
    Multiple Choice ComboBox taken from QGIS
    """

    # Subclass Delegate to increase item height
    class Delegate(QtWidgets.QStyledItemDelegate):
        def sizeHint(self, option, index):
            size = super().sizeHint(option, index)
            size.setHeight(20)
            return size

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Make the combo editable to set a custom text, but readonly
        self.setEditable(True)
        self.lineEdit().setReadOnly(True)
        # Make the lineedit the same color as QPushButton
        palette = QtWidgets.QApplication.palette()
        palette.setBrush(QtGui.QPalette.Base, palette.button())
        self.lineEdit().setPalette(palette)

        # Use custom delegate
        self.setItemDelegate(CheckableComboBox.Delegate())

        # Update the text when an item is toggled
        self.model().dataChanged.connect(self.updateText)

        # Hide and show popup when clicking the line edit
        self.lineEdit().installEventFilter(self)
        self.closeOnLineEditClick = False

        # Prevent popup from closing when clicking on an item
        self.view().viewport().installEventFilter(self)

        self.empty_text = ""

    def resizeEvent(self, event):
        # Recompute text to elide as needed
        self.updateText()
        super().resizeEvent(event)

    def eventFilter(self, obj, event):
        if obj == self.lineEdit():
            if event.type() == QtCore.QEvent.MouseButtonRelease:
                if self.closeOnLineEditClick:
                    self.hidePopup()
                else:
                    self.showPopup()
                return True
            return False

        if obj == self.view().viewport():
            if event.type() == QtCore.QEvent.MouseButtonRelease:
                index = self.view().indexAt(event.pos())
                item = self.model().item(index.row())

                if item.checkState() == QtCore.Qt.Checked:
                    item.setCheckState(QtCore.Qt.Unchecked)
                else:
                    item.setCheckState(QtCore.Qt.Checked)
                return True
        return False

    def showPopup(self):
        super().showPopup()
        # When the popup is displayed, a click on the lineedit should close it
        self.closeOnLineEditClick = True

    def hidePopup(self):
        super().hidePopup()
        # Used to prevent immediate reopening when clicking on the lineEdit
        self.startTimer(100)
        # Refresh the display text when closing
        self.updateText()

    def timerEvent(self, event):
        # After timeout, kill timer, and re-enable click on line edit
        self.killTimer(event.timerId())
        self.closeOnLineEditClick = False

    def updateText(self):
        texts = []
        for i in range(self.model().rowCount()):
            if self.model().item(i).checkState() == QtCore.Qt.Checked:
                texts.append(self.model().item(i).text())
        text = ", ".join(texts)
        if len(text) == 0:
            text = self.empty_text

        self.lineEdit().setText(text)

    def addItem(self, text, data=None):
        item = QtGui.QStandardItem()
        item.setText(text)
        if data is None:
            item.setData(text)
        else:
            item.setData(data)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
        item.setData(QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
        self.model().appendRow(item)

    def addItems(self, texts, datalist=None):
        for i, text in enumerate(texts):
            try:
                data = datalist[i]
            except (TypeError, IndexError):
                data = None
            self.addItem(text, data)

    def currentData(self):
        # Return the list of selected items data
        res = []
        for i in range(self.model().rowCount()):
            if self.model().item(i).checkState() == QtCore.Qt.Checked:
                res.append(self.model().item(i).data())
        return res


class NoLayersError(Exception):
    def __init__(self, message="No Layers found in WMS get capabilities"):
        self.message = message
        super().__init__(self.message)


class Worker(QtCore.QThread):
    """
    Can be used to run a function through a QThread without much struggle,
    and receive the return value or exception through signals.
    Beware not to modify the parents connections through the function.
    You may change the GUI, but it may sometimes not update until the Worker is done.
    """
    # Static set of the running workers, so that Python doesn't delete a running thread (segfault)
    workers = set()
    finished = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(Exception)

    def __init__(self, function):
        super().__init__()
        self.function = function
        # pyqtSignals don't work without an application eventloop running
        if QtCore.QCoreApplication.startingUp():
            self.finished = NonQtCallback()
            self.failed = NonQtCallback()

        self.failed.connect(lambda e: self._update_gui())
        self.finished.connect(lambda x: self._update_gui())
        # QThread's own finished signal, which the result signal above shadows. It is emitted after run()
        # returned, so its queued call comes after the queued result (#3371).
        super().finished.connect(self._release)

    def start(self, *args, **kwargs):
        # Kept while it runs; a worker that is never started isn't kept for good (#3337). QThread.start does
        # nothing while the thread runs.
        if not self.isRunning():
            Worker.workers.add(self)
        super().start(*args, **kwargs)

    def _release(self):
        # Released only after its thread has ended and its result has been delivered: released while the thread
        # was still finishing, the worker could be deleted with it, losing the result or aborting the process.
        if self.isRunning():
            # started again in the meantime, the end of that run releases it
            return
        self.wait()
        Worker.workers.discard(self)

    def run(self):
        try:
            result = self.function()
            # ToDo the capbilities worker member needs the possibility to terminate itself.
            # ToDo refactoring needed
            # The name is matched instead of the class, this module may not import
            # mslib.msui (see the gui-isolation contract in setup.cfg). The service
            # classes in mslib.msui.wms_control are named accordingly.
            if "MSUIWebMapService" in repr(result) and not result.contents:
                raise NoLayersError
            else:
                self.finished.emit(result)
        except Exception as e:
            self.failed.emit(e)
        finally:
            # Without an event loop (see __init__) the queued release is never delivered, it is released here as
            # before (#3354 review).
            if isinstance(self.failed, NonQtCallback):
                Worker.workers.discard(self)

    @staticmethod
    def create(function, on_success=None, on_failure=None, start=True):
        """
        Create, connect and directly execute a Worker in a single line.
        Inspired by QThread.create only available in C++17.
        """
        worker = Worker(function)
        if on_success:
            worker.finished.connect(on_success)
        if on_failure:
            worker.failed.connect(on_failure)
        if start:
            worker.start()
        return worker

    @staticmethod
    def _update_gui():
        """
        Iterate through all windows and update them.
        Useful for when a thread modifies the GUI.
        Happens automatically at the end of a Worker.
        """
        for window in QtWidgets.QApplication.allWindows():
            window.requestUpdate()


class NonQtCallback:
    """
    Small mock of pyqtSignal to work without the QT eventloop.
    Callbacks are run on the same thread as the caller of emit, as opposed to the caller of connect.
    Keep in mind if this causes issues.
    """

    def __init__(self):
        self.callbacks = []

    def connect(self, function):
        self.callbacks.append(function)

    def emit(self, *args):
        for cb in self.callbacks:
            try:
                cb(*args)
            except Exception:
                # like a Qt slot: the other callbacks still run, but the failure isn't hidden
                logging.exception("callback %r failed", cb)


sys.excepthook = excepthook
