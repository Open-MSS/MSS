# -*- coding: utf-8 -*-
"""

    tests._test.msui.test_editor
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    testscript for the config editor

    This file is part of MSS.

    :copyright: Copyright 2020 Vaibhav Mehra <veb7vmehra@gmail.com>
    :copyright: Copyright 2020-2027 by the MSS team, see AUTHORS.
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
import json
import os
from pathlib import Path

import pytest
import mock
from PyQt5 import QtCore, QtWidgets
from mslib.msui import editor


def test_import_config_reports_ignored_entries(qtbot, tmp_path):
    import_file = tmp_path / "import.json"
    import_file.write_text('{"num_labels": "12", "num_interpolation_points": 30}')
    window = editor.ConfigurationEditorWindow()
    with mock.patch("mslib.msui.editor.get_open_filename", return_value=str(import_file)), \
            mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
        window.import_config()
    assert m.call_count == 1
    assert "'num_labels': '12' has the wrong type" in m.call_args[0][2]
    assert window.statusbar.currentMessage() == "Imported config, 1 entries ignored"
    data = window.json_model.serialize()
    assert data["num_interpolation_points"] == 30
    assert data["num_labels"] == 10
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


def _editor_with_change(tmp_path, key="num_interpolation_points", value=30):
    """
    An editor window that saves to tmp_path, with one value changed by an import
    """
    import_file = tmp_path / "import.json"
    import_file.write_text(json.dumps({key: value}))
    window = editor.ConfigurationEditorWindow()
    window.path = str(tmp_path / "msui_settings.json")
    with mock.patch("mslib.msui.editor.get_open_filename", return_value=str(import_file)):
        window.import_config()
    assert window.check_modified()
    return window


def _editor_with_dummy_value(tmp_path):
    """
    An editor window that saves to tmp_path, with a dummy value added by the "+ Add" button
    """
    window = editor.ConfigurationEditorWindow()
    window.path = str(tmp_path / "msui_settings.json")
    window.optCb.setCurrentText("default_WMS")
    window.view.selectionModel().select(
        window.proxy_model.index(0, 0),
        QtCore.QItemSelectionModel.ClearAndSelect | QtCore.QItemSelectionModel.Rows)
    window.addOptBtn.click()
    assert window.validate_data() == (False, True)
    assert window.check_modified()
    return window


def test_save_config_and_restart(qtbot, tmp_path):
    """
    Saving changes asks for the restart, and the file is saved already when the restart signal
    arrives: the main window reads the config in its slot. Without a main window the signal is
    connected to nothing, so no restart changes the config of other tests (#1138)
    """
    window = _editor_with_change(tmp_path)
    window.show()
    saved_at_signal = []
    window.restartApplication.connect(
        lambda: saved_at_signal.append(json.loads(Path(window.path).read_text())["num_interpolation_points"]))
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m, \
            mock.patch.object(window, "_save_to_path", wraps=window._save_to_path) as save:
        assert window.save_config() is True
    assert "restart" in m.call_args_list[0][0][2]
    assert saved_at_signal == [30]
    save.assert_called_once_with(window.path)
    assert window.restart_on_save is False
    assert not window.isVisible()
    assert not window.check_modified()


# the real function: the qtbot fixture replaces it by a mock while a test runs
SHOW_WARNING = QtWidgets.QMessageBox.warning


def _close_and_answer(window, answer):
    """
    Close the window, call answer with the message box of the closing question, and return whether it closed
    """
    def answer_question():
        box = QtWidgets.QApplication.activeModalWidget()
        if isinstance(box, QtWidgets.QMessageBox):
            try:
                answer(box)
            finally:
                # ends the question in any case, so that the test can fail but not hang
                box.done(0)

    timer = QtCore.QTimer()
    timer.timeout.connect(answer_question)
    timer.start(50)
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", side_effect=SHOW_WARNING) as m:
        closed = window.close()
    timer.stop()
    assert m.call_count == 1
    return closed


@pytest.mark.parametrize("key, value", [
    ("num_interpolation_points", 30),
    ("default_WMS", ["https://wms-server-url.com"]),
    ("filepicker_default", "invalid"),
])
def test_dismiss_closing_question(qtbot, tmp_path, key, value):
    """
    The X of the closing question keeps the editor and its changes, for a changed, a dummy and an invalid value.
    Only No discards them (#3432)
    """
    window = _editor_with_change(tmp_path, key, value)
    window.show()
    assert not _close_and_answer(window, lambda box: box.close())
    assert window.isVisible()
    assert window.json_model.serialize()[key] == value

    assert _close_and_answer(window, lambda box: box.button(QtWidgets.QMessageBox.No).click())
    assert not window.isVisible()
    assert not Path(window.path).exists()


def test_save_config_with_dummy_value(qtbot, tmp_path):
    """
    Saving a dummy value asks first. The question names what is gray in the editor, the option (#3431)
    """
    window = _editor_with_dummy_value(tmp_path)
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No) as m:
        assert window.save_config() is False
    assert m.call_count == 1
    assert m.call_args[0][2].startswith("Dummy values detected (options highlighted in gray)\n")
    assert not Path(window.path).exists()


def test_save_config_declined(qtbot, tmp_path):
    """
    Declining the restart doesn't save and doesn't restart
    """
    window = _editor_with_change(tmp_path)
    emitted = mock.Mock()
    window.restartApplication.connect(emitted)
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        assert window.save_config() is False
    assert not Path(window.path).exists()
    emitted.assert_not_called()
    assert window.check_modified()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


def test_close_with_dummy_value(qtbot, tmp_path):
    """
    Closing the editor with an unsaved dummy value asks about the dummy value
    """
    window = _editor_with_dummy_value(tmp_path)
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No) as m:
        window.close()
    assert m.call_count == 1
    assert "Dummy keys/values found in config." in m.call_args[0][2]
    assert not Path(window.path).exists()


def test_close_with_saved_dummy_value(qtbot, tmp_path):
    """
    Closing the editor without changes doesn't ask about a dummy value that is saved already
    """
    window = _editor_with_dummy_value(tmp_path)
    window._save_to_path(window.path)
    assert window.validate_data() == (False, True)
    assert not window.check_modified()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m:
        window.close()
    assert m.call_count == 1
    assert m.call_args[0][2] == "Do you want to close the config editor?"


def test_close_with_change(qtbot, tmp_path):
    """
    Closing the editor with an unsaved change and no dummy value asks to save the change
    """
    window = _editor_with_change(tmp_path)
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No) as m:
        window.close()
    assert m.call_count == 1
    assert "Save Changes to default msui_settings.json?" in m.call_args[0][2]
    assert not Path(window.path).exists()


def test_close_and_decline_restart(qtbot, tmp_path):
    """
    Declining the restart while closing the editor doesn't save and keeps the editor open
    """
    window = _editor_with_change(tmp_path)
    window.show()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning",
                    side_effect=[QtWidgets.QMessageBox.Yes, QtWidgets.QMessageBox.No]) as m:
        window.close()
    assert "Save Changes to default msui_settings.json?" in m.call_args_list[0][0][2]
    assert "restart" in m.call_args_list[1][0][2]
    assert window.isVisible()
    assert not Path(window.path).exists()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


def test_close_without_restart(qtbot, tmp_path):
    """
    The main window sets restart_on_save to False before it closes the editor: a change is saved once,
    without asking for a restart
    """
    window = _editor_with_change(tmp_path)
    window.show()
    emitted = mock.Mock()
    window.restartApplication.connect(emitted)
    window.restart_on_save = False
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m, \
            mock.patch.object(window, "_save_to_path", wraps=window._save_to_path) as save:
        window.close()
    assert m.call_count == 1
    assert "Save Changes to default msui_settings.json?" in m.call_args[0][2]
    save.assert_called_once_with(window.path)
    emitted.assert_not_called()
    assert not window.isVisible()


def test_export_config(qtbot, tmp_path):
    """
    Export writes the changed values to the chosen file, without asking for a restart
    """
    window = _editor_with_change(tmp_path)
    export_file = tmp_path / "export.json"
    with mock.patch("mslib.msui.editor.get_save_filename", return_value=str(export_file)):
        window.export_config()
    assert json.loads(export_file.read_text())["num_interpolation_points"] == 30
    assert not Path(window.path).exists()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


# an ordinary change, and a dummy value as "+ Add" enters it
CHANGES = [("num_interpolation_points", 30), ("default_WMS", ["https://wms-server-url.com"])]


@pytest.mark.parametrize("key, value", CHANGES)
def test_close_after_export(qtbot, tmp_path, key, value):
    """
    An export doesn't save the settings: closing afterwards still asks to save the changes, and saves them
    """
    window = _editor_with_change(tmp_path, key, value)
    with mock.patch("mslib.msui.editor.get_save_filename", return_value=str(tmp_path / "export.json")):
        window.export_config()
    assert window.check_modified()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m:
        window.close()
    assert "save changes" in m.call_args_list[0][0][2].lower()
    assert json.loads(Path(window.path).read_text())[key] == value


@pytest.mark.parametrize("key, value", CHANGES)
def test_close_after_failed_save(qtbot, tmp_path, key, value):
    """
    After a save that failed the changes are still unsaved: closing asks to save them, and saves them
    """
    window = _editor_with_change(tmp_path, key, value)
    emitted = mock.Mock()
    window.restartApplication.connect(emitted)
    path = window.path
    window.path = str(tmp_path / "missing_folder" / "msui_settings.json")
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        with pytest.raises(FileNotFoundError):
            window.save_config()
    emitted.assert_not_called()
    assert window.check_modified()
    window.path = path
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m:
        window.close()
    assert "save changes" in m.call_args_list[0][0][2].lower()
    assert json.loads(Path(window.path).read_text())[key] == value


@pytest.mark.parametrize("key, value", CHANGES)
def test_failed_save_while_closing(qtbot, tmp_path, key, value):
    """
    When saving fails while the editor closes, it stays open and keeps the changes
    """
    window = _editor_with_change(tmp_path, key, value)
    window.show()
    window.path = str(tmp_path / "missing_folder" / "msui_settings.json")
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes), \
            qtbot.capture_exceptions() as exceptions:
        assert not window.close()
    assert [type_ for type_, _, _ in exceptions] == [FileNotFoundError]
    assert window.isVisible()
    assert window.check_modified()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


@pytest.mark.parametrize("key, value", CHANGES)
def test_save_config_without_restart(qtbot, tmp_path, key, value):
    """
    A save without a restart writes the changes, and they count as saved
    """
    window = _editor_with_change(tmp_path, key, value)
    window.restart_on_save = False
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        assert window.save_config() is True
    assert json.loads(Path(window.path).read_text())[key] == value
    assert not window.check_modified()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes) as m:
        window.close()
    assert m.call_count == 1
    assert "close the config editor" in m.call_args[0][2]


def _put_default_back(window, tmp_path):
    """
    Undo the change of _editor_with_change by importing the default value; the next save doesn't ask for a restart
    """
    import_file = tmp_path / "default.json"
    import_file.write_text(json.dumps({"num_interpolation_points": editor.default_options["num_interpolation_points"]}))
    with mock.patch("mslib.msui.editor.get_open_filename", return_value=str(import_file)):
        window.import_config()
    window.restart_on_save = False


def _export_and_put_default_back(window, tmp_path, export_path):
    """
    Export the change over the active settings file, then save the old value: this must write the file again
    """
    with mock.patch("mslib.msui.editor.get_save_filename", return_value=str(export_path)):
        window.export_config()
    assert json.loads(Path(window.path).read_text())["num_interpolation_points"] == 30
    assert not window.check_modified()
    _put_default_back(window, tmp_path)
    assert window.save_config()
    assert "num_interpolation_points" not in json.loads(Path(window.path).read_text())


def test_export_over_settings_file(qtbot, tmp_path):
    """
    An export over the active settings file is a save
    """
    window = _editor_with_change(tmp_path)
    _export_and_put_default_back(window, tmp_path, window.path)


def test_export_over_hard_link(qtbot, tmp_path):
    """
    An export over a hard link to the active settings file is a save
    """
    window = _editor_with_change(tmp_path)
    Path(window.path).write_text("{}")
    link = tmp_path / "link.json"
    os.link(window.path, link)
    _export_and_put_default_back(window, tmp_path, link)


def test_export_with_other_letter_case(qtbot, tmp_path):
    """
    Without a settings file, an export to its name in another letter case creates it, and is a save
    """
    if not Path(str(tmp_path).upper()).exists():
        pytest.skip("the file system is case-sensitive")
    window = _editor_with_change(tmp_path)
    assert not Path(window.path).exists()
    _export_and_put_default_back(window, tmp_path, tmp_path / "MSUI_settings.json")


def test_failed_export(qtbot, tmp_path):
    """
    A failed export to another file changes nothing: saved settings still count as saved
    """
    window = _editor_with_change(tmp_path)
    window.restart_on_save = False
    assert window.save_config()
    export_path = tmp_path / "missing_folder" / "export.json"
    with mock.patch("mslib.msui.editor.get_save_filename", return_value=str(export_path)):
        with pytest.raises(FileNotFoundError):
            window.export_config()
    assert not window.check_modified()


@pytest.mark.parametrize("method", ["save_config", "export_config"])
def test_save_old_value_after_failed_save(qtbot, tmp_path, method):
    """
    A failed save, or a failed export over the settings file, can leave a broken file: putting the old value back
    and saving repairs it
    """
    window = _editor_with_change(tmp_path)
    window.restart_on_save = False

    def write_half(self, data, **kwargs):
        self.write_bytes(data[:20].encode("utf8"))
        raise OSError("No space left on device")

    with mock.patch("mslib.msui.editor.get_save_filename", return_value=window.path), \
            mock.patch("mslib.msui.editor.Path.write_text", write_half), pytest.raises(OSError):
        getattr(window, method)()
    _put_default_back(window, tmp_path)
    assert window.save_config()
    assert "num_interpolation_points" not in json.loads(Path(window.path).read_text())


def test_bool_option_has_only_a_checkbox(qtbot):
    """
    A double click beside the checkbox of a boolean option opens no text field. The space key and a click on the
    checkbox change the value (#3449)
    """
    key = "MSCOLAB_skip_archived_operations"
    window = editor.ConfigurationEditorWindow()
    window.show()
    window.optCb.setCurrentText(key)
    view = window.view
    index = window.proxy_model.index(0, 1)
    assert window.json_model.serialize()[key] is False

    option = QtWidgets.QStyleOptionViewItem()
    option.initFrom(view)
    option.rect = view.visualRect(index)
    option.features |= QtWidgets.QStyleOptionViewItem.HasCheckIndicator
    checkbox = view.style().subElementRect(QtWidgets.QStyle.SE_ItemViewItemCheckIndicator, option, view)
    beside = option.rect.center()
    assert not checkbox.contains(beside)

    qtbot.mouseClick(view.viewport(), QtCore.Qt.LeftButton, pos=beside)
    qtbot.mouseDClick(view.viewport(), QtCore.Qt.LeftButton, pos=beside)
    assert view.currentIndex() == index
    assert view.viewport().findChildren(QtWidgets.QLineEdit) == []
    assert window.json_model.serialize()[key] is False

    qtbot.keyClick(view, QtCore.Qt.Key_Space)
    assert window.json_model.serialize()[key] is True
    qtbot.mouseClick(view.viewport(), QtCore.Qt.LeftButton, pos=checkbox.center())
    assert window.json_model.serialize()[key] is False


def _select_option(window, name):
    """Select the row of one option in the view, as clicking it would."""
    for row in range(window.proxy_model.rowCount(QtCore.QModelIndex())):
        index = window.proxy_model.index(row, 0)
        if index.data() == name:
            window.view.selectionModel().select(
                index, QtCore.QItemSelectionModel.ClearAndSelect | QtCore.QItemSelectionModel.Rows)
            return index
    raise AssertionError(f"option {name} is not in the view")


def _tick(window, name):
    """Tick the checkbox of a boolean option, as the user would."""
    for row in range(window.json_model.rowCount()):
        if window.json_model.index(row, 0).data() == name:
            window.json_model.itemFromIndex(window.json_model.index(row, 1)).setCheckState(QtCore.Qt.Checked)
            return
    raise AssertionError(f"option {name} is not in the model")


def test_restore_defaults_restores_a_checkbox(qtbot, tmp_path):
    """
    An option that is a checkbox keeps its value in the check state, not in the text beside it (#3457)
    """
    window = editor.ConfigurationEditorWindow()
    window.path = str(tmp_path / "msui_settings.json")
    _tick(window, "MSCOLAB_skip_archived_operations")
    assert window.json_model.serialize()["MSCOLAB_skip_archived_operations"] is True

    _select_option(window, "MSCOLAB_skip_archived_operations")
    window.restore_defaults()

    assert window.json_model.serialize()["MSCOLAB_skip_archived_operations"] is False
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()


def test_restore_defaults_with_the_option_filter_leaves_other_options_alone(qtbot, tmp_path):
    """
    Under the filter the selected row is a row of the proxy model, which is another option in
    the model behind it (#3457)
    """
    window = editor.ConfigurationEditorWindow()
    window.path = str(tmp_path / "msui_settings.json")
    _tick(window, "MSCOLAB_skip_archived_operations")
    before = window.json_model.serialize()["filepicker_default"]

    window.optCb.setCurrentText("MSCOLAB_skip_archived_operations")
    _select_option(window, "MSCOLAB_skip_archived_operations")
    window.restore_defaults()

    data = window.json_model.serialize()
    assert data["MSCOLAB_skip_archived_operations"] is False
    assert data["filepicker_default"] == before
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.No):
        window.close()
