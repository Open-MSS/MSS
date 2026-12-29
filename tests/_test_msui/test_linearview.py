# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_linearview
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to tests msui.linearview

    This file is part of MSS.

    :copyright: Copyright 2021 May Bär
    :copyright: Copyright 2021-2026 by the MSS team, see AUTHORS.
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

import mock
import pytest
from PyQt5 import QtTest, QtCore, QtWidgets
from mslib.msui import flighttrack as ft
import mslib.msui.linearview as tv
from mslib.msui.msui import MSUIMainWindow
from mslib.msui.viewplotter import _DEFAULT_SETTINGS_LINEARVIEW, LinearViewPlotter
from mslib.msui.utils.config import config_loader
from tests.utils import lsec_xml

WMS_REQUEST_TIMEOUT_MS = (config_loader(dataset="WMS_request_timeout") + 5) * 1000


class Test_MSS_LV_Options_Dialog:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        self.window = tv.MSUI_LV_Options_Dialog(settings=_DEFAULT_SETTINGS_LINEARVIEW)
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        yield
        self.window.hide()

    def test_show(self):
        pass

    def test_get(self):
        self.window.get_settings()


def test_plotter_draws_image_without_title():
    """
    The autoplot uses the plotter without a title for the figure
    """
    plotter = LinearViewPlotter()
    plotter.draw_image([lsec_xml(lats=[40., 60.], lons=[25., -10.], values=("42", "13"))])
    assert len(plotter.ax.lines) == 1


class Test_MSSLinearViewWindow:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        mainwindow = MSUIMainWindow()
        initial_waypoints = [ft.Waypoint(40., 25., 300), ft.Waypoint(60., -10., 400), ft.Waypoint(40., 10, 300)]

        waypoints_model = ft.WaypointsTableModel("")
        waypoints_model.insertRows(
            0, rows=len(initial_waypoints), waypoints=initial_waypoints)

        self.window = tv.MSUILinearViewWindow(model=waypoints_model, parent=mainwindow)
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        yield
        self.window.hide()

    def test_copy_figure_to_clipboard(self):
        QtWidgets.QApplication.clipboard().clear()
        self.window.mpl.navbar._actions['copy_figure'].trigger()
        image = QtWidgets.QApplication.clipboard().image()
        assert not image.isNull()

    def test_open_wms(self):
        self.window.cbTools.currentIndexChanged.emit(1)

    def test_mouse_over(self):
        # Test mouse over
        QtTest.QTest.mouseMove(self.window.mpl.canvas, QtCore.QPoint(782, 266), -1)
        QtTest.QTest.mouseMove(self.window.mpl.canvas, QtCore.QPoint(100, 100), -1)

    def test_draw_image_fills_waypoint_data(self):
        """
        The retrieved values are handed over to the flight track model, where
        the table view picks them up.
        """
        waypoints = self.window.waypoints_model.all_waypoint_data()
        self.window.mpl.canvas.draw_image([lsec_xml(
            lats=[wp.lat for wp in waypoints], lons=[wp.lon for wp in waypoints],
            values=("nan", "42", "13"))])

        assert self.window.waypoints_model.linear_data_columns == [("Mole fraction of ozone (Linear)", "ppmv")]
        assert [wp.linear_data for wp in waypoints] == [
            {}, {"Mole fraction of ozone (Linear)": 42.}, {"Mole fraction of ozone (Linear)": 13.}]

    def test_close_clears_only_its_own_waypoint_data(self):
        """
        With two linear views of one flight track, the table shows the data of the one that plotted last.
        Closing the other one keeps that data, closing the one that provided it clears it (#3343).
        """
        model = self.window.waypoints_model
        other = tv.MSUILinearViewWindow(model=model, parent=self.window.parent())
        other.show()
        try:
            QtTest.QTest.qWaitForWindowExposed(other)
            waypoints = model.all_waypoint_data()
            lats, lons = [wp.lat for wp in waypoints], [wp.lon for wp in waypoints]
            self.window.mpl.canvas.draw_image([lsec_xml(
                title="Ozone", lats=lats, lons=lons, values=("1", "2", "3"))])
            other.mpl.canvas.draw_image([lsec_xml(
                title="Temperature", unit="K", lats=lats, lons=lons, values=("250", "251", "252"))])
            assert model.linear_data_columns == [("Temperature", "K")]

            self.window.force_close = True
            self.window.close()
            assert model.linear_data_columns == [("Temperature", "K")]
            assert [wp.linear_data for wp in waypoints] == [{"Temperature": 250.}, {"Temperature": 251.},
                                                            {"Temperature": 252.}]

            other.force_close = True
            other.close()
            assert model.linear_data_columns == []
            assert [wp.linear_data for wp in waypoints] == [{}, {}, {}]
        finally:
            other.force_close = True
            other.close()

    def test_close_clears_waypoint_data(self):
        waypoints = self.window.waypoints_model.all_waypoint_data()
        self.window.mpl.canvas.draw_image([lsec_xml(
            lats=[wp.lat for wp in waypoints], lons=[wp.lon for wp in waypoints],
            values=("nan", "42", "13"))])

        self.window.force_close = True
        self.window.close()

        assert self.window.waypoints_model.linear_data_columns == []
        assert [wp.linear_data for wp in waypoints] == [{}, {}, {}]

    def test_switch_flight_track_updates_data(self):
        """
        On a switch to another flight track the values of the track that is
        not plotted here any more are dropped, and the plot of the new track
        is requested for its waypoints.
        """
        waypoints = self.window.waypoints_model.all_waypoint_data()
        self.window.mpl.canvas.draw_image([lsec_xml(
            lats=[wp.lat for wp in waypoints], lons=[wp.lon for wp in waypoints],
            values=("nan", "42", "13"))])
        previous = self.window.waypoints_model

        other = ft.WaypointsTableModel("other")
        other.insertRows(0, rows=2, waypoints=[ft.Waypoint(48.10, 10.27, 200),
                                               ft.Waypoint(52.32, 9.21, 200)])

        wms_control = self.window.docks[tv.WMS].widget()
        requested = []
        self.window.mpl.canvas.waypoints_interactor.signal_get_lsec.connect(
            lambda: requested.append(wms_control.waypoints_model))

        self.window.setFlightTrackModel(other)

        # the WMS control knows the new flight track when it is asked for a plot
        assert requested == [other]
        # the values of the previous flight track are outdated and gone
        assert previous.linear_data_columns == []
        assert [wp.linear_data for wp in waypoints] == [{}, {}, {}]

    @mock.patch("mslib.msui.linearview.MSUI_LV_Options_Dialog")
    def test_options(self, mockdlg):
        QtTest.QTest.mouseClick(self.window.lvoptionbtn, QtCore.Qt.LeftButton)
        assert mockdlg.call_count == 1
        assert mockdlg.return_value.setModal.call_count == 1
        assert mockdlg.return_value.exec_.call_count == 1
        assert mockdlg.return_value.destroy.call_count == 1


class Test_LinearViewWMS:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot, mswms_server, tmp_path):
        mainwindow = MSUIMainWindow()
        self.url = mswms_server
        self.tempdir = tmp_path

        initial_waypoints = [ft.Waypoint(40., 25., 0), ft.Waypoint(60., -10., 0), ft.Waypoint(40., 10, 0)]
        waypoints_model = ft.WaypointsTableModel("")
        waypoints_model.insertRows(
            0, rows=len(initial_waypoints), waypoints=initial_waypoints)
        self.window = tv.MSUILinearViewWindow(model=waypoints_model, parent=mainwindow)
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        self.window.cbTools.currentIndexChanged.emit(1)
        self.wms_control = self.window.docks[0].widget()
        self.wms_control.multilayers.cbWMS_URL.setEditText("")
        yield
        self.window.hide()

    def query_server(self, qtbot, url):
        QtTest.QTest.keyClicks(self.wms_control.multilayers.cbWMS_URL, url)
        with qtbot.wait_signal(self.wms_control.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.wms_control.multilayers.btGetCapabilities, QtCore.Qt.LeftButton)

    def test_server_getmap_after_remove(self, qtbot):
        """
        "remove" keeps the title of the figure, the name of the flight track, and the next image is displayed
        """
        figure = self.window.mpl.canvas.plotter.fig
        figure.suptitle("example flight")
        self.query_server(qtbot, self.url)
        QtTest.QTest.mouseClick(self.wms_control.btClearMap, QtCore.Qt.LeftButton)
        with qtbot.wait_signal(self.wms_control.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.wms_control.btGetMap, QtCore.Qt.LeftButton)
        assert figure._suptitle.get_text() == "example flight"

    def test_server_getmap(self, qtbot):
        """
        assert that a getmap call to a WMS server displays an image
        """
        self.query_server(qtbot, self.url)
        with qtbot.wait_signal(self.wms_control.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.wms_control.btGetMap, QtCore.Qt.LeftButton)
        # the retrieved data is offered as a column of the table view
        assert len(self.window.waypoints_model.linear_data_columns) == 1

    def test_clear_map_clears_the_data(self, qtbot):
        """Clearing the plot also takes its data out of the table view (#3375)"""
        self.query_server(qtbot, self.url)
        with qtbot.wait_signal(self.wms_control.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.wms_control.btGetMap, QtCore.Qt.LeftButton)
        model = self.window.waypoints_model
        assert len(model.linear_data_columns) == 1
        QtTest.QTest.mouseClick(self.wms_control.btClearMap, QtCore.Qt.LeftButton)
        assert model.linear_data_columns == []
        assert all(wp.linear_data == {} for wp in model.waypoints)
