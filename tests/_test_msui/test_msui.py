# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_msui
    ~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to tests msui.msui

    This file is part of MSS.

    :copyright: Copyright 2017 Joern Ungermann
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


import datetime
import importlib
import json
import mock
import os
import sys
import argparse
import pytest
from pathlib import Path
from urllib.request import urlopen
from PyQt5 import QtCore, QtWidgets, QtTest, sip
from mslib import __version__
from tests.utils import shown_text
from tests.constants import ROOT_DIR, MSUI_CONFIG_PATH, MSUI_CONFIG_FILE_PATH
from mslib.msui import msui
from mslib.msui import flighttrack as ft
from mslib.msui import msui_mainwindow as msui_mw
from mslib.msui.aircraft import AIRCRAFT_DUMMY
from mslib.msui.utils.config import load_settings_qsettings
from tests.utils import ExceptionMock
from mslib.msui.utils.config import read_config_file, config_loader
import re


def test_main():
    with pytest.raises(SystemExit) as pytest_wrapped_e:
        with mock.patch("mslib.msui.msui.argparse.ArgumentParser.parse_args",
                        return_value=argparse.Namespace(version=True)):
            msui.main()
        assert pytest_wrapped_e.typename == "SystemExit"


def test_keep_config_file(qtbot):
    # in conftest we set always the mscolab_local_data_dir in the config file
    mscolab_local_data_dir = config_loader(dataset="mscolab_local_data_dir")
    _config = MSUI_CONFIG_FILE_PATH.read_text()
    assert _config == f'''{{
    "mscolab_local_data_dir": "{mscolab_local_data_dir}"
}}'''
    config = """{
            "MSCOLAB_skip_archived_operations": true
}"""
    MSUI_CONFIG_FILE_PATH.write_text(config)
    assert MSUI_CONFIG_FILE_PATH.exists()
    msui = msui_mw.MSUIMainWindow()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        msui.close()
    # after closing the window the config file should be the same as before
    _config = MSUI_CONFIG_FILE_PATH.read_text()
    assert _config == config


def test_config_warnings_are_shown(qtbot):
    MSUI_CONFIG_FILE_PATH.write_text('{"num_labels": "12", "default_WMS": "http://a.de"}')
    with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
        msui = msui_mw.MSUIMainWindow()
        qtbot.wait_until(lambda: m.call_count == 1)
        text = m.call_args[0][2]
        assert "'num_labels': '12' has the wrong type" in text
        assert "'default_WMS': 'http://a.de' is not a list" in text
        assert config_loader(dataset="num_labels") == 10

        MSUI_CONFIG_FILE_PATH.write_text('{"num_lables": 12}')
        msui.restart_application()
        assert m.call_count == 2
        assert "did you mean 'num_labels'?" in m.call_args[0][2]
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        msui.close()


def test_no_config_warnings_for_a_valid_config(qtbot):
    MSUI_CONFIG_FILE_PATH.write_text('{"num_labels": 12}')
    with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
        msui = msui_mw.MSUIMainWindow()
        qtbot.wait(50)
        msui.restart_application()
        assert m.call_count == 0
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        msui.close()


def test_config_warnings_not_shown_for_a_deleted_window(qtbot):
    MSUI_CONFIG_FILE_PATH.write_text('{"num_labels": "12"}')
    with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
        msui = msui_mw.MSUIMainWindow()
        sip.delete(msui)
        qtbot.wait(50)
        assert m.call_count == 0


@pytest.mark.parametrize("action", ["actionTopView", "actionSideView", "actionLinearView"])
def test_autoplot_refresh_after_closing_a_view(qtbot, action):
    """
    The autoplot dock of a view refreshes the other views through the main window. A closed view must not be
    reached: connected with .emit, msui crashed with a segmentation fault (#3365).
    """
    window = msui_mw.MSUIMainWindow()
    window.create_new_flight_track()
    window.show()
    getattr(window, action).trigger()
    getattr(window, action).trigger()
    closed, kept = (window.listViews.item(row).window for row in range(2))
    closed.handle_force_close()
    qtbot.wait_until(lambda: sip.isdeleted(closed))
    # an autoplot change in the remaining view refreshes all views through the main window
    with qtbot.wait_signal(kept.refresh_signal_send):
        kept.refresh_signal_emit.emit()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        window.close()


def test_multiple_times_save_filename(qtbot, tmp_path):
    msui = msui_mw.MSUIMainWindow()
    msui.show()
    msui.create_new_flight_track()
    filename = os.path.join(tmp_path, "example.ftml")
    assert os.path.exists(filename) is False
    # verify that we can save the file multiple times
    msui.save_flight_track(filename)
    saved = Path(filename).read_text()
    assert saved
    assert filename == msui.active_flight_track.get_filename()
    # Saving is synchronous. The file is emptied instead of comparing modification times: two saves within
    # one tick of the file system clock get the same time (#3331). The second save overwrites it, without
    # asking for a file name.
    Path(filename).write_text("")
    with mock.patch("mslib.msui.msui_mainwindow.get_save_filename", side_effect=AssertionError("asked for a name")):
        msui.save_handler()
    assert Path(filename).read_text() == saved

    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        msui.close()


def test_config_editor_blocks_the_other_windows(qtbot):
    """
    The configuration editor saves all settings it shows. While it is open, msui must not change the settings
    file underneath, e.g. add a loaded WMS server to its list, which saving would undo (#3318 review).
    """
    window = msui_mw.MSUIMainWindow()
    window.create_new_flight_track()
    window.show()
    QtTest.QTest.qWaitForWindowExposed(window)
    window.actionTopView.trigger()
    top = window.listViews.item(0).window
    QtTest.QTest.qWaitForWindowExposed(top)
    model = window.active_flight_track
    assert len(model.waypoints) == 2 and top.btRoundtrip.isEnabled()
    # a click as the window system delivers it; QTest.mouseClick on a widget bypasses the modality
    pos = top.btRoundtrip.mapTo(top, top.btRoundtrip.rect().center())

    window.open_config_editor()
    QtTest.QTest.qWaitForWindowExposed(window.config_editor)
    assert QtWidgets.QApplication.activeModalWidget() is window.config_editor
    QtTest.QTest.mouseClick(top.windowHandle(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos)
    assert len(model.waypoints) == 2

    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        window.config_editor.close()
    qtbot.wait_until(lambda: QtWidgets.QApplication.activeModalWidget() is None)
    QtTest.QTest.mouseClick(top.windowHandle(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos)
    assert len(model.waypoints) == 3
    top.hide()
    window.hide()


def test_open_ftml_that_is_no_flight_track(qtbot, tmp_path):
    """
    An FTML file that isn't a flight track gives a message, it raised IndexError in the check (#3336)
    """
    filename = tmp_path / "not_a_flight_track.ftml"
    filename.write_text("<a/>")
    window = msui_mw.MSUIMainWindow()
    count = window.listFlightTracks.count()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
        window.create_new_flight_track(filename=str(filename))
    critical.assert_called_once()
    assert window.listFlightTracks.count() == count
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        window.close()


AUTOPLOT_VIEWS = [("actionTopView", "topview"), ("actionSideView", "sideview"), ("actionLinearView", "linearview")]


class Test_FlightTracksOfAutoplot:
    """
    The flight tracks of an autoplot configuration are opened in the MSUI, and selecting a row of the
    autoplot flights activates the flight track of its file, also when it isn't open yet (#3215).
    """
    sample_ftml = os.path.join(os.path.dirname(__file__), "..", "data", "example.ftml")

    @pytest.fixture(autouse=True)
    def setup(self, qtbot, tmp_path):
        self.qtbot = qtbot
        self.tmp_path = tmp_path
        self.ftml = tmp_path / "example.ftml"
        self.ftml.write_bytes(Path(self.sample_ftml).read_bytes())
        (tmp_path / "sub").mkdir()
        self.other = tmp_path / "sub" / "other.ftml"
        self.other.write_bytes(Path(self.sample_ftml).read_bytes())
        self.window = msui_mw.MSUIMainWindow()
        self.window.create_new_flight_track()
        self.window.show()
        self.unsaved = self.window.active_flight_track
        self.view = None
        yield
        if self.view is not None:
            view = self.view
            view.handle_force_close()
            qtbot.wait_until(lambda: sip.isdeleted(view))
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
            self.window.close()

    def files(self):
        return [self.window.listFlightTracks.item(i).flighttrack_model.get_filename()
                for i in range(self.window.listFlightTracks.count())]

    def open_autoplot(self, action, module):
        """The autoplot dockwidget of a new view of <module>, opened by <action>."""
        autoplot = importlib.import_module(f"mslib.msui.{module}").AUTOPLOT
        getattr(self.window, action).trigger()
        self.view = self.window.listViews.item(0).window
        self.view.cbTools.setCurrentIndex(autoplot + 1)
        return self.view.docks[autoplot].widget()

    def load_configuration(self, dock, flights):
        config = self.tmp_path / "mssautoplot.json"
        secs = [["http://localhost/", "layer", "", "600.0"]]
        config.write_text(json.dumps({"automated_plotting_flights": flights, "automated_plotting_hsecs": secs,
                                      "automated_plotting_vsecs": secs, "automated_plotting_lsecs": secs}))
        with mock.patch("mslib.msui.autoplot_dockwidget.QFileDialog.getOpenFileName",
                        return_value=(str(config), "")):
            dock.configure_from_path(self.view, self.window.config_for_gui)

    def test_open_or_activate_by_file(self):
        item = self.window.open_or_activate_flight_track(self.ftml)
        assert self.window.active_flight_track is item.flighttrack_model
        assert item.flighttrack_model.get_filename() == str(self.ftml)
        self.window.activate_flight_track(self.window.listFlightTracks.item(0))
        # another spelling of the same file: the open flight track
        same = self.window.open_or_activate_flight_track(self.tmp_path / "sub" / ".." / "example.ftml")
        assert same is item
        assert self.window.active_flight_track is item.flighttrack_model
        self.window.activate_flight_track(self.window.listFlightTracks.item(0))
        assert self.window.open_or_activate_flight_track(self.other, activate=False) is not None
        assert self.window.active_flight_track is self.unsaved
        assert self.files() == [None, str(self.ftml), str(self.other)]

    def test_missing_file(self):
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            assert self.window.open_or_activate_flight_track(self.tmp_path / "missing.ftml") is None
        critical.assert_called_once()
        assert self.files() == [None]
        assert self.window.active_flight_track is self.unsaved

    def test_file_which_is_not_text_between_two_flight_tracks(self):
        """A file which can't be decoded gives one message, the other flight tracks are opened."""
        binary = self.tmp_path / "binary.ftml"
        binary.write_bytes(b"<\xff\xfe>")
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.window.open_flight_tracks([str(self.ftml), str(binary), str(self.other)])
        critical.assert_called_once()
        assert self.files() == [None, str(self.ftml), str(self.other)]
        assert self.window.active_flight_track is self.unsaved

    def test_flight_level_out_of_range_between_two_flight_tracks(self):
        """A flight level of 100 km and above gives one message, the other flight tracks are opened."""
        high = self.tmp_path / "high.ftml"
        high.write_text(self.ftml.read_text().replace('flightlevel="350"', 'flightlevel="4000"', 1))
        assert 'flightlevel="4000"' in high.read_text()
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.window.open_flight_tracks([str(self.ftml), str(high), str(self.other)])
        critical.assert_called_once()
        assert self.files() == [None, str(self.ftml), str(self.other)]
        assert self.window.active_flight_track is self.unsaved

    def test_comments_which_are_no_text_between_two_flight_tracks(self):
        """Comments msui can't read, an element instead of text, give one message, the others are opened."""
        element = self.tmp_path / "element.ftml"
        element.write_text(self.ftml.read_text().replace("<Comments>", "<Comments><b/>", 1))
        assert "<Comments><b/>" in element.read_text()
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.window.open_flight_tracks([str(self.ftml), str(element), str(self.other)])
        critical.assert_called_once()
        assert self.files() == [None, str(self.ftml), str(self.other)]
        assert self.window.active_flight_track is self.unsaved

    def test_row_of_a_file(self):
        self.window.update_treewidget_op_fl("flight", str(self.ftml))
        assert self.files() == [None, str(self.ftml)]
        opened = self.window.active_flight_track
        assert opened.get_filename() == str(self.ftml)
        self.window.activate_flight_track(self.window.listFlightTracks.item(0))
        self.window.update_treewidget_op_fl("flight", str(self.ftml))
        assert self.window.active_flight_track is opened
        assert self.files() == [None, str(self.ftml)]

    def test_row_of_a_flight_track_which_was_never_saved(self, monkeypatch):
        """Its row names "<name>.ftml" without a directory: found by its name, no file is opened."""
        self.window.open_or_activate_flight_track(self.ftml)
        # a file of that name in the current directory is not opened
        monkeypatch.chdir(self.tmp_path)
        self.window.update_treewidget_op_fl("flight", "example.ftml")
        assert self.files() == [None, str(self.ftml)]
        self.window.update_treewidget_op_fl("flight", f"{self.unsaved.name}.ftml")
        assert self.window.active_flight_track is self.unsaved
        assert self.files() == [None, str(self.ftml)]

    @pytest.mark.parametrize("action, module", AUTOPLOT_VIEWS)
    def test_configuration_opens_its_flight_tracks(self, action, module):
        (self.tmp_path / "broken.ftml").write_text("<a/>")
        flights = [["flight1", "07 Europe (cyl)", "", "example.ftml", "", ""],
                   ["example", "00 global (cyl)", "", "example.ftml", "", ""],
                   ["other", "00 global (cyl)", "", "sub/other.ftml", "", ""],
                   ["missing", "00 global (cyl)", "", "missing.ftml", "", ""],
                   ["broken", "00 global (cyl)", "", "broken.ftml", "", ""],
                   ["", "", "", "", "", ""]]
        dock = self.open_autoplot(action, module)
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.load_configuration(dock, flights)
        assert self.files() == [None, str(self.ftml), str(self.other)]
        # broken.ftml
        critical.assert_called_once()
        assert self.window.active_flight_track is self.unsaved
        # loaded again: nothing is opened twice
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical"):
            self.load_configuration(dock, flights)
        assert self.files() == [None, str(self.ftml), str(self.other)]

    @pytest.mark.parametrize("action, module", AUTOPLOT_VIEWS)
    def test_row_activates_the_flight_track_of_its_file(self, action, module):
        """The name of a row isn't the name of its flight track, the file decides."""
        dock = self.open_autoplot(action, module)
        self.load_configuration(dock, [["flight1", "07 Europe (cyl)", "", "example.ftml", "", ""],
                                       ["other", "00 global (cyl)", "", "sub/other.ftml", "", ""]])
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(0))
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(1))
        assert self.window.active_flight_track.get_filename() == str(self.other)
        assert self.files() == [None, str(self.ftml), str(self.other)]

    def test_row_activates_a_flight_track_which_was_closed(self):
        dock = self.open_autoplot("actionTopView", "topview")
        self.load_configuration(dock, [["flight1", "07 Europe (cyl)", "", "example.ftml", "", ""]])
        self.window.listFlightTracks.takeItem(1)
        assert self.files() == [None]
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(0))
        assert self.window.active_flight_track.get_filename() == str(self.ftml)

    def new_flight_track(self, name):
        """A new flight track, never saved, named <name>."""
        self.window.create_new_flight_track()
        item = self.window.listFlightTracks.item(self.window.listFlightTracks.count() - 1)
        item.flighttrack_model.name = name
        item.setText(name)
        return item.flighttrack_model

    def test_row_names_a_flight_track_whose_name_ends_with_ftml(self):
        """
        A flight track can be named "example.ftml", e.g. imported from "example.ftml.csv": its name
        matches first, "example.ftml" stands for the flight track "example" only when no flight track
        has that name.
        """
        literal = self.new_flight_track("example.ftml")
        plain = self.new_flight_track("example")
        self.window.update_treewidget_op_fl("flight", "example.ftml")
        assert self.window.active_flight_track is literal
        self.window.update_treewidget_op_fl("flight", "example")
        assert self.window.active_flight_track is plain
        # the row of the flight track "example.ftml" which the dockwidget adds
        self.window.update_treewidget_op_fl("flight", "example.ftml.ftml")
        assert self.window.active_flight_track is literal
        self.window.listFlightTracks.takeItem(1)
        self.window.update_treewidget_op_fl("flight", "example.ftml")
        assert self.window.active_flight_track is plain
        assert self.files() == [None, None]

    def test_row_of_a_flight_track_which_was_never_saved_after_saving_and_loading(self):
        """
        Loading the configuration resolves "<name>.ftml" of a flight track which was never saved
        against the directory of the configuration, no file is there: the row still finds it by its name.
        """
        dock = self.open_autoplot("actionTopView", "topview")
        self.load_configuration(dock, [])
        self.unsaved.name = "renamed"
        self.window.listFlightTracks.item(0).setText("renamed")
        dock.addToAutoplotButton.click()
        saved = self.tmp_path / "saved.json"
        with mock.patch("mslib.msui.autoplot_dockwidget.get_save_filename", return_value=str(saved)), \
                mock.patch("mslib.msui.autoplot_dockwidget.QMessageBox.information"):
            dock.update_config_file(self.window.config_for_gui)
        assert json.loads(saved.read_text())["automated_plotting_flights"][0][3] == "renamed.ftml"
        with mock.patch("mslib.msui.autoplot_dockwidget.QFileDialog.getOpenFileName",
                        return_value=(str(saved), "")):
            dock.configure_from_path(self.view, self.window.config_for_gui)
        assert self.window.config_for_gui["automated_plotting_flights"][0][3] == str(self.tmp_path / "renamed.ftml")
        self.window.open_or_activate_flight_track(self.ftml)
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(0))
        critical.assert_not_called()
        assert self.window.active_flight_track is self.unsaved
        assert self.files() == [None, str(self.ftml)]

    def test_removing_a_row_changes_no_flight_track(self):
        """
        Removing a row selects another one for a moment: that one neither activates its flight
        track nor opens its file.
        """
        dock = self.open_autoplot("actionTopView", "topview")
        self.load_configuration(dock, [["flight1", "07 Europe (cyl)", "", "example.ftml", "", ""],
                                       ["other", "00 global (cyl)", "", "sub/other.ftml", "", ""]])
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(0))
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        self.window.activate_flight_track(self.window.listFlightTracks.item(0))
        # other.ftml is closed
        self.window.listFlightTracks.takeItem(2)
        assert self.files() == [None, str(self.ftml)]
        dock.RemoveFromAutoplotButton.click()
        assert self.window.active_flight_track is self.unsaved
        assert self.files() == [None, str(self.ftml)]
        assert [row[0] for row in self.window.config_for_gui["automated_plotting_flights"]] == ["other"]
        assert dock.autoplotTreeWidget.topLevelItemCount() == 1
        assert not dock.autoplotTreeWidget.selectedItems()
        assert not dock.UploadAutoplotButton.isVisible()

    def click_row(self, dock, index):
        tree = dock.autoplotTreeWidget
        rect = tree.visualItemRect(tree.topLevelItem(index))
        # the row is wider than the viewport, its center can be outside
        pos = QtCore.QPoint(rect.left() + 5, rect.center().y())
        self.qtbot.mouseClick(tree.viewport(), QtCore.Qt.LeftButton, pos=pos)

    def test_click_on_the_selected_row_opens_its_closed_flight_track(self):
        """
        The row stays selected while its flight track is closed: clicking it again opens and activates
        it, without a change of the selection. A click on a row activates its flight track once.
        """
        dock = self.open_autoplot("actionTopView", "topview")
        self.load_configuration(dock, [["flight1", "07 Europe (cyl)", "", "example.ftml", "", ""]])
        with mock.patch.object(self.window, "activate_flight_track",
                               wraps=self.window.activate_flight_track) as activate:
            self.click_row(dock, 0)
        activate.assert_called_once()
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        # the active flight track can't be closed
        self.window.activate_flight_track(self.window.listFlightTracks.item(0))
        self.window.listFlightTracks.takeItem(1)
        assert self.files() == [None]
        assert dock.autoplotTreeWidget.selectedItems() == [dock.autoplotTreeWidget.topLevelItem(0)]
        self.click_row(dock, 0)
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        assert self.files() == [None, str(self.ftml)]

    def test_incomplete_rows(self):
        """A row without a file changes no flight track, one with a name only finds it by its name."""
        dock = self.open_autoplot("actionTopView", "topview")
        self.window.open_or_activate_flight_track(self.ftml, activate=False)
        self.load_configuration(dock, [[], ["example"]])
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(0))
        assert self.window.active_flight_track is self.unsaved
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(1))
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        assert self.files() == [None, str(self.ftml)]

    def test_add_a_row(self):
        """A new row is selected when it is added, its entry is in the configuration already."""
        dock = self.open_autoplot("actionTopView", "topview")
        self.load_configuration(dock, [])
        # a new flight track is added without a flight track
        dock.addToAutoplotButton.click()
        # one which was never saved, but renamed, with its name
        self.unsaved.name = "renamed"
        self.window.listFlightTracks.item(0).setText("renamed")
        dock.addToAutoplotButton.click()
        self.window.open_or_activate_flight_track(self.ftml)
        dock.addToAutoplotButton.click()
        flights = self.window.config_for_gui["automated_plotting_flights"]
        assert [row[3] for row in flights] == ["", "renamed.ftml", str(self.ftml)]
        assert self.window.active_flight_track.get_filename() == str(self.ftml)
        assert self.files() == [None, str(self.ftml)]
        # its row activates it by its name
        dock.autoplotTreeWidget.setCurrentItem(dock.autoplotTreeWidget.topLevelItem(1))
        assert self.window.active_flight_track is self.unsaved


class Test_MSS_TutorialMode:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot, qapp):
        qapp.setApplicationDisplayName("MSUI")
        self.main_window = msui_mw.MSUIMainWindow(tutorial_mode=True)
        self.main_window.create_new_flight_track()
        self.main_window.show()
        self.main_window.shortcuts_dlg = msui_mw.MSUI_ShortcutsDialog(
            tutorial_mode=True)
        self.main_window.show_shortcuts(search_mode=True)
        self.tutorial_dir = Path(MSUI_CONFIG_PATH) / 'tutorial_images'
        yield
        self.main_window.hide()

    def test_tutorial_mode_flag_is_stored(self):
        assert self.main_window.shortcuts_dlg.tutorial_mode is True

    def test_tutorial_dir(self):
        dir_path = Path(self.tutorial_dir)
        assert dir_path.parent.exists()
        assert dir_path.name in [x.name for x in dir_path.parent.iterdir()]
        # seems we don't have a window manager in the test environment on github
        # checking only for a few
        common_images = [x.name for x in dir_path.iterdir()]
        assert 'menufile-file.png' in common_images
        assert 'msuimainwindow-operation-archive.png' in common_images
        assert 'msuimainwindow-work-asynchronously.png' in common_images
        assert 'msuimainwindow-connect.png' in common_images

    def test_show_shortcuts_hides_dialog_in_tutorial_mode(self):
        """In tutorial_mode the dialog must be hidden immediately after show_shortcuts()."""
        self.main_window.show_shortcuts()
        assert not self.main_window.shortcuts_dlg.isVisible()


class Test_PerformanceSettingsOfAllFlightTracks:
    """
    There is one set of performance settings for all flight tracks: switching between flights, e.g.
    of the same day, keeps aircraft, weights and take off time (#3315 review).
    """

    @pytest.fixture(autouse=True)
    def setup(self, qtbot, tmp_path):
        self.window = msui.MSUIMainWindow()
        self.window.create_new_flight_track()
        self.window.create_new_flight_track()
        self.a, self.b = (self.window.listFlightTracks.item(i).flighttrack_model for i in range(2))
        self._activate(self.a)
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        self.window.actionTableView.trigger()
        self.table = self.window.listViews.item(0).window
        self.table.cbTools.currentIndexChanged.emit(2)
        self.dock = self.table.docks[1].widget()
        filename = tmp_path / "other.json"
        filename.write_text(json.dumps(dict(AIRCRAFT_DUMMY, name="OTHER", takeoff_weight=80000, empty_weight=50000)))
        with mock.patch("mslib.msui.performance_settings.get_open_filename", return_value=str(filename)):
            QtTest.QTest.mouseClick(self.dock.pbLoadPerformance, QtCore.Qt.LeftButton)
        yield
        self.table.hide()
        self.window.hide()

    def _activate(self, model):
        items = [self.window.listFlightTracks.item(i) for i in range(self.window.listFlightTracks.count())]
        self.window.activate_flight_track(next(item for item in items if item.flighttrack_model is model))

    def test_switch_keeps_the_settings(self):
        self.a.setData(self.a.index(0, ft.TIME_UTC), "2030-01-01 12:00:00")
        self.a.setData(self.a.index(0, ft.REM_FUEL), "20000")
        self._activate(self.b)
        settings = self.b.performance_settings
        assert (settings["aircraft"].name, settings["empty_weight"], settings["fuel"]) == ("OTHER", 50000, 20000)
        first = self.b.waypoints[0]
        assert (first.utc_time, first.rem_fuel) == (datetime.datetime(2030, 1, 1, 12), 20000)
        assert (self.dock.lbAircraftName.text(), self.dock.dsbEmptyWeight.value()) == ("OTHER", 50000)

    def test_edit_after_switch_keeps_the_aircraft(self):
        self._activate(self.b)
        self.b.setData(self.b.index(0, ft.TIME_UTC), "2030-01-01 12:00:00")
        assert load_settings_qsettings("performance", {})["aircraft"].name == "OTHER"
        self.window.create_new_flight_track()
        assert self.window.active_flight_track.performance_settings["aircraft"].name == "OTHER"
        self._activate(self.a)
        assert self.a.waypoints[0].utc_time == datetime.datetime(2030, 1, 1, 12)


class Test_MSS_AboutDialog:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        self.window = msui_mw.MSUI_AboutDialog()
        yield
        self.window.hide()

    def test_milestone_url(self):
        with urlopen(self.window.milestone_url) as f:
            text = f.read().decode("utf-8")
        expected_version = __version__
        # GitHub puts a space after the query in the search field
        pattern = rf'value="is:closed milestone:{re.escape(expected_version)}\s*"'
        assert re.search(pattern, text), f"Expected milestone format not found: {expected_version}"


class Test_MSS_ShortcutDialog:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        self.main_window = msui_mw.MSUIMainWindow()
        self.main_window.show()
        self.shortcuts = msui_mw.MSUI_ShortcutsDialog()
        yield
        self.shortcuts.hide()
        self.main_window.hide()

    def test_shortcuts_present(self):
        # Assert list gets filled properly
        self.shortcuts.fill_list()
        assert self.shortcuts.treeWidget.topLevelItemCount() == 1
        self.shortcuts.leShortcutFilter.setText("Nothing")
        self.shortcuts.filter_shortcuts()
        assert self.shortcuts.treeWidget.topLevelItem(0).isHidden()

        # Assert changing display type works
        self.shortcuts.cbAdvanced.click()
        old_text = self.shortcuts.treeWidget.topLevelItem(0).child(1).text(0)
        self.shortcuts.cbDisplayType.setCurrentIndex(2)
        assert self.shortcuts.treeWidget.topLevelItem(0).child(1).text(0) != old_text

        # Assert double clicking works
        self.shortcuts.cbNoShortcut.setCheckState(True)
        self.shortcuts.leShortcutFilter.setText("actionConfiguration")
        for i in range(self.shortcuts.treeWidget.topLevelItem(0).childCount()):
            child = self.shortcuts.treeWidget.topLevelItem(0).child(i)
            if not child.isHidden():
                self.shortcuts.double_clicked(child)
                self.shortcuts.fill_list()
                break
        assert self.shortcuts.treeWidget.topLevelItemCount() == 2

    def test_tooltips_show_widget_texts_as_text(self):
        # texts of labels can come from a server, e.g. the title of a WMS layer, and are shown as plain text there
        markup = '<img src="file://attacker.example/share/x.png">'
        label = QtWidgets.QLabel(self.main_window)
        label.setObjectName("markupLabel")
        label.setTextFormat(QtCore.Qt.PlainText)
        label.setText(f"Title {markup}")
        label.setToolTip(f"<b>bold</b> {markup}")
        self.shortcuts.cbNoShortcut.setCheckState(True)
        self.shortcuts.fill_list()
        items = [header.child(i) for header in (self.shortcuts.treeWidget.topLevelItem(j)
                                                for j in range(self.shortcuts.treeWidget.topLevelItemCount()))
                 for i in range(header.childCount())]
        item = next(item for item in items if item.source_object is label)
        lines = [" ".join(line.split()) for line in shown_text(item.toolTip(0)).splitlines()]
        # the tooltip of the label is rich text, its markup is not shown; the label shows its text as plain text
        assert lines[:2] == ["ToolTip: bold", f"Text: Title {markup}"]

    @pytest.mark.parametrize("text", ["T<300K> mean", "R&amp;D", "Press <Ctrl> to plot"])
    def test_tooltips_keep_plain_texts(self, text):
        # texts Qt shows as plain text are shown as they are, also in a widget with automatic text format
        label = QtWidgets.QLabel(self.main_window)
        label.setObjectName("plainLabel")
        label.setText(text)
        label.setToolTip(text)
        self.shortcuts.cbNoShortcut.setCheckState(True)
        self.shortcuts.fill_list()
        items = [header.child(i) for header in (self.shortcuts.treeWidget.topLevelItem(j)
                                                for j in range(self.shortcuts.treeWidget.topLevelItemCount()))
                 for i in range(header.childCount())]
        item = next(item for item in items if item.source_object is label)
        assert shown_text(item.toolTip(0)).splitlines()[:2] == [f"ToolTip: {text}", f"Text: {text}"]

    # ToDo we need a test for reset_highlight when e.g. Transparent was selected and afterwards topview was destroyed


class Test_MSSSideViewWindow:
    # temporary file paths to test open feature
    sample_path = os.path.join(os.path.dirname(__file__), "..", "data")
    open_csv = os.path.join(sample_path, "example.csv")
    open_ftml = os.path.join(sample_path, "example.ftml")
    open_txt = os.path.join(sample_path, "example.txt")
    open_fls = os.path.join(sample_path, "flitestar.txt")
    # temporary file paths to test save feature
    save_csv = os.path.join(ROOT_DIR, "example.csv")
    save_ftml = os.path.join(ROOT_DIR, "example.ftml")
    save_ftml = save_ftml.replace('\\', '/')
    save_txt = os.path.join(ROOT_DIR, "example.txt")
    # import/export plugins
    import_plugins = {
        "TXT": ["txt", "mslib.plugins.io.text", "load_from_txt"],
        "FliteStar": ["txt", "mslib.plugins.io.flitestar", "load_from_flitestar"],
    }
    export_plugins = {
        "Text": ["txt", "mslib.plugins.io.text", "save_to_txt"],
        # "KML": ["kml", "mslib.plugins.io.kml", "save_to_kml"],
        # "GPX": ["gpx", "mslib.plugins.io.gpx", "save_to_gpx"]
    }

    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        self.sample_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            '../',
            'data/')

        self.window = msui.MSUIMainWindow()
        self.window.create_new_flight_track()
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        yield
        config_file = os.path.join(
            self.sample_path,
            'empty_msui_settings.json',
        )
        read_config_file(path=config_file)
        for i in range(self.window.listViews.count()):
            self.window.listViews.item(i).window.hide()
        self.window.hide()

    def test_no_updater(self):
        assert not hasattr(self.window, "updater")

    def test_app_start(self):
        pass

    def test_new_flightrack(self):
        assert self.window.listFlightTracks.count() == 1
        self.window.actionNewFlightTrack.trigger()
        assert self.window.listFlightTracks.count() == 2

    def test_open_topview(self):
        assert self.window.listViews.count() == 0
        self.window.actionTopView.trigger()
        assert self.window.listViews.count() == 1

    def test_open_sideview(self):
        assert self.window.listViews.count() == 0
        self.window.actionSideView.trigger()
        assert self.window.listViews.count() == 1

    def test_open_tableview(self):
        assert self.window.listViews.count() == 0
        self.window.actionTableView.trigger()
        assert self.window.listViews.count() == 1

    def test_open_linearview(self):
        assert self.window.listViews.count() == 0
        self.window.actionLinearView.trigger()
        self.window.listViews.itemActivated.emit(self.window.listViews.item(0))
        assert self.window.listViews.count() == 1

    def test_open_about(self):
        self.window.actionAboutMSUI.trigger()

    def test_open_config(self):
        self.window.actionConfiguration.trigger()
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
            self.window.config_editor.close()

    def test_open_shortcut(self):
        self.window.actionShortcuts.trigger()

    @pytest.mark.parametrize("save_file", [[save_ftml]])
    def test_plugin_saveas(self, save_file):
        with mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=self.export_plugins):
            self.window.add_export_plugins("qt")
        with mock.patch("mslib.msui.msui_mainwindow.get_save_filename", return_value=save_file[0]) as mocksave:
            assert self.window.listFlightTracks.count() == 1
            assert mocksave.call_count == 0
            self.window.last_save_directory = ROOT_DIR
            self.window.actionSaveActiveFlightTrackAs.trigger()
            assert mocksave.call_count == 1
            assert os.path.exists(save_file[0])
            os.remove(save_file[0])

    @pytest.mark.parametrize("name", [("example.ftml", "actionImportFlightTrackFTML", 5),
                                      ("example.csv", "actionImportFlightTrackCSV", 5),
                                      ("example.txt", "actionImportFlightTrackTXT", 5),
                                      ("flitestar.txt", "actionImportFlightTrackFliteStar", 10)])
    def test_plugin_import(self, name):
        with mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=self.import_plugins):
            self.window.add_import_plugins("qt")
        assert self.window.listFlightTracks.count() == 1
        file_path = str(Path(self.sample_path) / name[0])
        with mock.patch("mslib.msui.msui_mainwindow.get_open_filenames", return_value=[file_path]) as mockopen:
            for action in self.window.menuImportFlightTrack.actions():
                if action.objectName() == name[1]:
                    action.trigger()
                    break
            assert mockopen.call_count == 1
            assert self.window.listFlightTracks.count() == 2
            assert self.window.active_flight_track.name == name[0].split(".")[0]
            assert len(self.window.active_flight_track.waypoints) == name[2]

    @pytest.mark.parametrize("save_file", [[save_ftml, "actionExportFlightTrackFTML"],
                                           [save_txt, "actionExportFlightTrackText"]])
    def test_plugin_export(self, save_file):
        with mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=self.export_plugins):
            self.window.add_export_plugins("qt")
        with mock.patch("mslib.msui.msui_mainwindow.get_save_filename", return_value=save_file[0]) as mocksave:
            assert self.window.listFlightTracks.count() == 1
            assert mocksave.call_count == 0
            self.window.last_save_directory = ROOT_DIR
            obj_name = save_file[1]
            for action in self.window.menuExportActiveFlightTrack.actions():
                if obj_name == action.objectName():
                    action.trigger()
                    break
            assert mocksave.call_count == 1
            assert os.path.exists(save_file[0])
            os.remove(save_file[0])

    def test_plugin_from_config_dir(self):
        module_name = "msui_test_config_dir_plugin"
        plugin_file = MSUI_CONFIG_PATH / f"{module_name}.py"
        plugin_file.write_text(
            "from mslib.plugins.io.text import load_from_txt, save_to_txt  # noqa: F401\n")
        importlib.invalidate_caches()
        plugins = {"ConfigDirText": ["txt", module_name, "load_from_txt"]}
        try:
            with mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=plugins), \
                    mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critbox:
                self.window.add_import_plugins("qt")
                plugins["ConfigDirText"][2] = "save_to_txt"
                self.window.add_export_plugins("qt")
            assert critbox.call_count == 0
            assert "ConfigDirText" in self.window.import_plugins
            assert "ConfigDirText" in self.window.export_plugins
        finally:
            self.window.remove_plugins()
            sys.modules.pop(module_name, None)
            plugin_file.unlink()

    @mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=export_plugins)
    def test_add_plugins(self, mockopen):
        assert len(self.window.menuImportFlightTrack.actions()) == 3
        assert len(self.window.menuExportActiveFlightTrack.actions()) == 2
        assert len(self.window.import_plugins) == 0
        assert len(self.window.export_plugins) == 0

        self.window.remove_plugins()
        self.window.add_import_plugins("qt")
        self.window.add_export_plugins("qt")
        assert len(self.window.import_plugins) == 1
        assert len(self.window.export_plugins) == 1
        assert len(self.window.menuImportFlightTrack.actions()) == 4
        assert len(self.window.menuExportActiveFlightTrack.actions()) == 3

        self.window.remove_plugins()
        with mock.patch("importlib.import_module", new=ExceptionMock(Exception()).raise_exc), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critbox:
            self.window.add_import_plugins("qt")
            self.window.add_export_plugins("qt")
            assert critbox.call_count == 2
            # QMessageBox.critical needs parent, title and text
            assert [len(call.args) for call in critbox.call_args_list] == [3, 3]

        self.window.remove_plugins()
        with mock.patch("mslib.msui.ms"
                        "ui.MSUIMainWindow.add_plugin_submenu",
                        new=ExceptionMock(Exception()).raise_exc), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critbox:
            self.window.add_import_plugins("qt")
            self.window.add_export_plugins("qt")
            assert critbox.call_count == 2

        self.window.remove_plugins()
        assert len(self.window.import_plugins) == 0
        assert len(self.window.export_plugins) == 0
        assert len(self.window.menuImportFlightTrack.actions()) == 3
        assert len(self.window.menuExportActiveFlightTrack.actions()) == 2

    @mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes)
    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Yes)
    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    @mock.patch("mslib.msui.msui_mainwindow.get_save_filename", return_value=save_ftml)
    @mock.patch("mslib.msui.msui_mainwindow.get_open_filenames", return_value=[save_ftml])
    def test_flight_track_io(self, mockload, mocksave, mockq, mocki, mockw):
        self.window.actionCloseSelectedFlightTrack.trigger()
        assert mocki.call_count == 1
        self.window.actionNewFlightTrack.trigger()
        self.window.listFlightTracks.setCurrentRow(0)
        assert self.window.listFlightTracks.count() == 2
        tmp_ft = self.window.active_flight_track
        self.window.active_flight_track = self.window.listFlightTracks.currentItem().flighttrack_model
        self.window.actionCloseSelectedFlightTrack.trigger()
        assert mocki.call_count == 2
        self.window.last_save_directory = self.sample_path
        self.window.actionSaveActiveFlightTrack.trigger()
        self.window.active_flight_track = tmp_ft
        self.window.actionCloseSelectedFlightTrack.trigger()
        assert self.window.listFlightTracks.count() == 1
        self.window.actionImportFlightTrackFTML.trigger()
        assert self.window.listFlightTracks.count() == 2
        assert os.path.exists(self.save_ftml)
        os.remove(self.save_ftml)
