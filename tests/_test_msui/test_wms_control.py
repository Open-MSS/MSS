# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_wms_control
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to tests msui.wms_control

    This file is part of MSS.

    :copyright: Copyright 2017 Joern Ungermann
    :copyright: Copyright 2017-2027 by the MSS team, see AUTHORS.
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

import os
import json
import mock
import logging
import pytest
import hashlib
import urllib
import socket
import threading
from xml.sax.saxutils import quoteattr
from PyQt5 import QtCore, QtTest, QtWidgets
from mslib.msui import flighttrack as ft
from mslib.msui.utils.config import config_loader, modify_config_file
from mslib.msui.utils.qt import Worker
from mslib.utils import FatalUserError
import mslib.msui.wms_control as wc
from tests.utils import shown_text
from mslib.msui.utils import constants
from mslib.msui.utils.service_manager import service_cache_key, strip_request_params

WMS_REQUEST_TIMEOUT_MS = (config_loader(dataset="WMS_request_timeout") + 5) * 1000


class HSecViewMockup(mock.Mock):
    get_crs = mock.Mock(return_value="EPSG:4326")
    getBBOX = mock.Mock(return_value=(0, 0, 10, 10))
    get_plot_size_in_px = mock.Mock(return_value=(200, 100))


class VSecViewMockup(mock.Mock):
    get_crs = mock.Mock(return_value="VERT:LOGP")
    getBBOX = mock.Mock(return_value=(3, 500, 3, 10))
    get_plot_size_in_px = mock.Mock(return_value=(200, 100))


def press_in_url_list(combo, url, key=QtCore.Qt.Key_Delete):
    """Opens the list of the URL combo box, highlights url and presses key."""
    combo.showPopup()
    combo.view().setCurrentIndex(combo.model().index(combo.findText(url), 0))
    QtTest.QTest.keyClick(combo.view(), key)
    combo.hidePopup()


def combo_urls(window):
    combo = window.multilayers.cbWMS_URL
    return [combo.itemText(i) for i in range(combo.count())]


@pytest.fixture
def hsec_widget(qtbot, tmp_path):
    """Returns a function creating a top view WMS control widget."""
    def create():
        window = wc.HSecWMSControlWidget(view=HSecViewMockup(), wms_cache=tmp_path)
        qtbot.addWidget(window)
        return window
    return create


def test_url_list_is_the_config_list(hsec_widget):
    modify_config_file({"default_WMS": ["http://a/", "http://b/"]})
    window = hsec_widget()
    assert combo_urls(window) == ["http://a/", "http://b/"]
    # the most recently used server is selected at startup
    assert window.multilayers.cbWMS_URL.currentText() == "http://a/"


@pytest.mark.parametrize("entered_url, url, before, after", [
    # a new server goes on top
    ("http://new/", "http://new/", ["http://a/", "http://b/"], ["http://new/", "http://a/", "http://b/"]),
    # a listed server moves to the top
    ("http://b/", "http://b/", ["http://a/", "http://b/"], ["http://b/", "http://a/"]),
    # the address the server answered from replaces the one entered
    ("http://b", "http://b/", ["http://a/", "http://b"], ["http://b/", "http://a/"]),
    # also if both are listed
    ("http://b", "http://b/", ["http://a/", "http://b", "http://b/"], ["http://b/", "http://a/"]),
], ids=["new", "listed", "renamed", "renamed-listed"])
def test_with_loaded_wms_url(entered_url, url, before, after):
    assert wc.with_loaded_wms_url(before, entered_url, url) == after


def load_stub_server(window, url):
    """Adds a server without layers to the layer tree of window, as loading its capabilities does."""
    window.multilayers.add_wms(mock.Mock(url=url))


def add_url(window, url):
    window.change_wms_urls(lambda urls: wc.with_loaded_wms_url(urls, url, url))


def test_change_wms_urls_reads_the_file(hsec_widget):
    modify_config_file({"default_WMS": ["http://a/"]})
    window = hsec_widget()
    # e.g. after an autoplot run, which reads its own configuration file
    config_loader()["default_WMS"] = ["http://stale/"]
    add_url(window, "http://new/")
    assert config_loader(dataset="default_WMS") == ["http://new/", "http://a/"]
    assert combo_urls(window) == ["http://new/", "http://a/"]


def test_change_wms_urls_without_change_shows_the_file(hsec_widget):
    modify_config_file({"default_WMS": ["http://a/", "http://b/"]})
    window = hsec_widget()
    constants.MSUI_SETTINGS.write_text(json.dumps({"default_WMS": ["http://edited/", "http://a/"]}))
    with mock.patch("mslib.msui.wms_control.modify_config_file") as modify:
        add_url(window, "http://edited/")
    modify.assert_not_called()
    assert combo_urls(window) == ["http://edited/", "http://a/"]


def test_url_list_is_shared_by_views_of_one_kind(hsec_widget, qtbot, tmp_path):
    modify_config_file({"default_WMS": ["http://a/", "http://b/"], "default_VSEC_WMS": ["http://a/", "http://b/"]})
    window, other = hsec_widget(), hsec_widget()
    side = wc.VSecWMSControlWidget(view=VSecViewMockup(), wms_cache=tmp_path)
    qtbot.addWidget(side)
    for view in (other, side):
        load_stub_server(view, "http://a/")
    other.multilayers.cbWMS_URL.setEditText("http://typed/")
    add_url(window, "http://new/")
    assert combo_urls(other) == ["http://new/", "http://a/", "http://b/"]
    # the text being entered in the other view stays
    assert other.multilayers.cbWMS_URL.currentText() == "http://typed/"
    assert combo_urls(side) == ["http://a/", "http://b/"]

    # removing a server unloads it in all views of the kind
    other.multilayers.cbWMS_URL.setEditText("http://a/")
    assert other.multilayers.pbViewCapabilities.isEnabled()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes):
        press_in_url_list(window.multilayers.cbWMS_URL, "http://a/")
    assert "http://a/" not in other.multilayers.layers
    assert not other.multilayers.pbViewCapabilities.isEnabled()
    other.view_capabilities()
    assert "http://a/" in side.multilayers.layers


@pytest.mark.parametrize("error", [PermissionError("read-only"), FatalUserError("invalid JSON")],
                         ids=["read-only", "invalid"])
def test_url_list_not_saved_warns_once(hsec_widget, monkeypatch, error):
    monkeypatch.setattr(wc, "_wms_url_save_warning_shown", False)
    modify_config_file({"default_WMS": ["http://a/", "http://b/"]})
    window = hsec_widget()
    with mock.patch("mslib.msui.wms_control.modify_config_file", side_effect=error), \
            mock.patch("PyQt5.QtWidgets.QMessageBox.warning") as warning:
        add_url(window, "http://new/")
        with mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes):
            press_in_url_list(window.multilayers.cbWMS_URL, "http://a/")
    warning.assert_called_once()
    assert config_loader(dataset="default_WMS") == ["http://a/", "http://b/"]
    assert combo_urls(window) == ["http://a/", "http://b/"]


@pytest.mark.parametrize("key", [QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace], ids=["delete", "backspace"])
def test_delete_in_url_list(hsec_widget, key):
    modify_config_file({"default_WMS": ["http://a/", "http://b/", "http://c/"]})
    window = hsec_widget()
    combo = window.multilayers.cbWMS_URL
    combo.setCurrentIndex(combo.findText("http://b/"))
    with mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No):
        press_in_url_list(combo, "http://a/", key)
    assert config_loader(dataset="default_WMS") == ["http://a/", "http://b/", "http://c/"]
    with mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes):
        press_in_url_list(combo, "http://a/", key)
        assert config_loader(dataset="default_WMS") == ["http://b/", "http://c/"]
        assert combo_urls(window) == ["http://b/", "http://c/"]
        assert combo.currentText() == "http://b/"
        # the selected server is not loaded again by Get Capabilities
        press_in_url_list(combo, "http://b/", key)
        assert combo.currentText() == ""
    assert config_loader(dataset="default_WMS") == ["http://c/"]


def test_delete_in_url_list_keeps_a_change_made_while_asking(hsec_widget):
    modify_config_file({"default_WMS": ["http://a/", "http://b/"]})
    window, other = hsec_widget(), hsec_widget()

    def question(*args, **kwargs):
        add_url(other, "http://new/")
        return QtWidgets.QMessageBox.Yes
    with mock.patch("PyQt5.QtWidgets.QMessageBox.question", side_effect=question):
        press_in_url_list(window.multilayers.cbWMS_URL, "http://a/")
    assert config_loader(dataset="default_WMS") == ["http://new/", "http://b/"]


def test_delete_last_url_in_url_list(hsec_widget):
    modify_config_file({"default_WMS": ["http://a/"]})
    window = hsec_widget()
    with mock.patch("PyQt5.QtWidgets.QMessageBox.question") as question, \
            mock.patch("PyQt5.QtWidgets.QMessageBox.information") as information:
        press_in_url_list(window.multilayers.cbWMS_URL, "http://a/")
    question.assert_not_called()
    # tells why nothing happens (#3318 review)
    information.assert_called_once()
    assert "last server" in information.call_args[0][2]
    assert config_loader(dataset="default_WMS") == ["http://a/"]


def test_cache_serves_listed_servers_only(hsec_widget, monkeypatch):
    modify_config_file({"default_WMS": ["http://a/", "http://listed/"]})
    window = hsec_widget()
    cache = window.service_manager._cache
    for url in ("http://listed/", "http://unlisted/"):
        monkeypatch.setitem(cache, service_cache_key(url), mock.Mock(url=url))
    with mock.patch.object(window, "activate_wms") as activate_wms, \
            mock.patch("mslib.msui.wms_control.modify_config_file") as modify:
        window.multilayers.cbWMS_URL.setEditText("http://unlisted/")
        activate_wms.assert_not_called()
        window.multilayers.cbWMS_URL.setEditText("http://listed/")
        activate_wms.assert_called_once()
    modify.assert_not_called()


def test_startup_activates_the_first_server_once(qtbot, tmp_path, monkeypatch):
    modify_config_file({"default_WMS": ["http://a/", "http://b/"]})
    monkeypatch.setitem(wc.WMSServiceManager()._cache, service_cache_key("http://a/"), mock.Mock(url="http://a/"))
    with mock.patch.object(wc.HSecWMSControlWidget, "activate_wms") as activate_wms:
        window = wc.HSecWMSControlWidget(view=HSecViewMockup(), wms_cache=tmp_path)
        qtbot.addWidget(window)
    activate_wms.assert_called_once()


class WMSControlWidgetSetup:
    @pytest.fixture(autouse=True)
    def _with_mswms_server(self, mswms_server):
        self.url = mswms_server
        parsed_url = urllib.parse.urlparse(self.url)
        self.scheme, self.host, self.port = parsed_url.scheme, parsed_url.hostname, parsed_url.port

    def _setup(self, widget_type, tmp_path):
        if widget_type == "hsec":
            self.view = HSecViewMockup()
        else:
            self.view = VSecViewMockup()
        self.tempdir = tmp_path
        if widget_type == "hsec":
            self.window = wc.HSecWMSControlWidget(view=self.view, wms_cache=self.tempdir)
        else:
            initial_waypoints = [ft.Waypoint(40., 25., 0), ft.Waypoint(60., -10., 0), ft.Waypoint(40., 10, 0)]
            waypoints_model = ft.WaypointsTableModel("")
            waypoints_model.insertRows(0, rows=len(initial_waypoints), waypoints=initial_waypoints)
            self.window = wc.VSecWMSControlWidget(
                view=self.view, wms_cache=self.tempdir, waypoints_model=waypoints_model)
        self.window.show()

        # Remove all previous cached URLs
        for url in self.window.multilayers.layers.copy():
            server = self.window.multilayers.listLayers.findItems(url, QtCore.Qt.MatchFixedString)[0]
            self.window.multilayers.delete_server(server)

        QtTest.QTest.qWaitForWindowExposed(self.window)
        QtTest.QTest.mouseClick(self.window.cbCacheEnabled, QtCore.Qt.LeftButton)

    def _teardown(self):
        self.window.hide()

    def query_server(self, qtbot, url):
        while len(self.window.multilayers.cbWMS_URL.currentText()) > 0:
            QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, QtCore.Qt.Key_Backspace)
        QtTest.QTest.keyClicks(self.window.multilayers.cbWMS_URL, url)
        with qtbot.wait_signal(self.window.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.multilayers.btGetCapabilities, QtCore.Qt.LeftButton)


class Test_HSecWMSControlWidget(WMSControlWidgetSetup):
    @pytest.fixture(autouse=True)
    def setup(self, qtbot, tmp_path):
        self._setup("hsec", tmp_path)
        yield
        self._teardown()

    def test_capabilities_worker_is_released_after_a_cancel(self, qtbot):
        """Cancelling disconnected the capabilities worker, also from its release: it was kept for good (#3371)"""
        worker = self.window.capabilities_worker
        self.window.stop_capabilities_retrieval()
        worker.function = lambda: None
        worker.start()
        assert worker.wait(10000)
        qtbot.wait_until(lambda: worker not in Worker.workers)

    def test_no_server(self, qtbot):
        """
        assert that a message box informs about server troubles
        """
        # get a free port which we haven't used
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((self.host, 0))
        port = sock.getsockname()[1]
        sock.close()
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as mock_critical:
            self.query_server(qtbot, f"{self.scheme}://{self.host}:{port}")
            qtbot.wait_until(mock_critical.assert_called_once)

    def test_no_schema(self, qtbot):
        """
        assert that a message box informs about server troubles
        """
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as mock_critical:
            self.query_server(qtbot, f"{self.host}:{self.port}")
            qtbot.wait_until(mock_critical.assert_called_once)

    def test_invalid_schema(self, qtbot):
        """
        assert that a message box informs about server troubles
        """
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as mock_critical:
            self.query_server(qtbot, f"hppd://{self.host}:{self.port}")
            qtbot.wait_until(mock_critical.assert_called_once)

    def test_invalid_url(self, qtbot):
        """
        assert that a message box informs about server troubles
        """
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as mock_critical:
            self.query_server(qtbot, f"{self.scheme}://???{self.host}:{self.port}")
            qtbot.wait_until(mock_critical.assert_called_once)

    def test_connection_error(self, qtbot):
        """
        assert that a message box informs about server troubles
        """
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as mock_critical:
            self.query_server(qtbot, f"{self.scheme}://.....{self.host}:{self.port}")
            qtbot.wait_until(mock_critical.assert_called_once)

    def test_leftrow_is_selected_without_a_layer(self, qtbot):
        """
        A row of the autoplot dockwidget can be selected before this widget is connected
        to a server. There is no layer to apply the valid time to then, which must not
        end in an AttributeError on None.
        """
        assert self.window.multilayers.get_current_layer() is None
        self.window.leftrow_is_selected("2012-10-17T12:00:00Z")

    def test_forward_backward_clicks(self, qtbot):
        """
        a step forward followed by a step back restores times, level and the selected entries
        """
        self.query_server(qtbot, self.url)
        window = self.window
        assert window.cbAutoUpdate.isChecked()
        # every step updates the maps automatically; mocked, so no request outlives the test (#1138)
        with mock.patch.object(window, "get_all_maps") as get_all_maps:
            for fwd, back, widget in [(window.init_time_fwd_click, window.init_time_back_click, window.dteInitTime),
                                      (window.valid_time_fwd_click, window.valid_time_back_click,
                                       window.dteValidTime)]:
                before = widget.dateTime()
                get_all_maps.reset_mock()
                fwd()
                assert widget.dateTime() > before
                back()
                assert widget.dateTime() == before
                assert get_all_maps.call_count == 2
            for fwd, back, widget in [(window.level_fwd_click, window.level_back_click, window.cbLevel),
                                      (window.cb_valid_time_fwd_click, window.cb_valid_time_back_click,
                                       window.cbValidTime)]:
                assert widget.count() > 1
                widget.setCurrentIndex(0)
                fwd()
                assert widget.currentIndex() == 1
                back()
                assert widget.currentIndex() == 0
                back()
                assert widget.currentIndex() == 0
                widget.setCurrentIndex(widget.count() - 1)
                fwd()
                assert widget.currentIndex() == widget.count() - 1
            # the layer of the test data has a single init time, both steps stay on it
            assert window.cbInitTime.count() == 1
            window.cbInitTime.setCurrentIndex(0)
            window.cb_init_time_fwd_click()
            assert window.cbInitTime.currentIndex() == 0
            window.cb_init_time_back_click()
            assert window.cbInitTime.currentIndex() == 0
        assert window.secs_from_timestep("3 hours") == 3 * 3600
        with pytest.raises(ValueError):
            window.secs_from_timestep("Wrong")

    def test_server_abort_getmap(self, qtbot):
        """
        assert that an aborted getmap call does not change the displayed image
        """
        self.query_server(qtbot, self.url)
        fetcher = self.window.fetcher
        real_fetch_map = fetcher.fetch_map
        release = threading.Event()

        def fetch_map(*args, **kwargs):
            img = real_fetch_map(*args, **kwargs)
            assert release.wait(WMS_REQUEST_TIMEOUT_MS / 1000)
            return img

        # The GUI handles finished before the test's slot, connected here after continue_retrieve_image.
        with mock.patch.object(fetcher, "fetch_map", fetch_map), \
                qtbot.wait_signal(fetcher.finished, timeout=WMS_REQUEST_TIMEOUT_MS) as finished:
            try:
                QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)
                qtbot.wait_until(self.window.pdlg.isVisible, timeout=WMS_REQUEST_TIMEOUT_MS)
                self.window.pdlg.cancel()
                assert self.window.pdlg.wasCanceled()
            finally:
                release.set()

        images = finished.args[0]
        assert images and images[0] is not None
        assert finished.args[-1] == self.window.expected_img
        assert self.view.draw_image.call_count == 0
        assert self.view.draw_legend.call_count == 0
        assert self.view.draw_metadata.call_count == 0

    def test_server_getmap(self, qtbot):
        """
        assert that a getmap call to a WMS server displays an image
        """
        self.query_server(qtbot, self.url)

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_autoplot_row_selection_keeps_one_fetcher(self, qtbot):
        """
        Selecting a row of the autoplot dock requests the maps through the existing fetchers; it added a new pair
        of fetchers on every selection, so each request went to the server once more (#3332)
        """
        self.query_server(qtbot, self.url)
        url = list(self.window.multilayers.layers)[0]
        layer = self.window.multilayers.listLayers.topLevelItem(0).child(0).text(0).split(" | ")[-1]
        for _ in range(3):
            with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
                self.window.row_is_selected(url, layer, "", "", "top")
            assert self.window.receivers(self.window.fetch) == 1
            assert self.window.receivers(self.window.prefetch) == 1

    def test_autoplot_row_selection_exact_layer(self, qtbot):
        """
        A row of the autoplot dock selects the layer of its server with exactly its name. A name that only ends
        like the name of a layer selects nothing and leaves the dock usable; before, it selected that layer.
        """
        self.query_server(qtbot, self.url)
        url = list(self.window.multilayers.layers)[0]
        layer = self.window.multilayers.listLayers.topLevelItem(0).child(0).get_layer()
        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            self.window.row_is_selected(url, layer, "", "", "top")
        assert self.window.current_sel_layer.get_layer() == layer
        assert self.window.current_sel_layer.wms_name == url
        self.window.row_is_selected(url, layer[1:], "", "", "top")
        assert self.window.current_sel_layer is None
        assert self.window.multilayers.threads == 0

    def test_autoplot_row_selection_name_ending_in_synced(self, qtbot):
        """
        A layer whose name ends in " (synced)" is found by its full name, the name of the server's layer object
        """
        self.query_server(qtbot, self.url)
        url = list(self.window.multilayers.layers)[0]
        item = self.window.multilayers.listLayers.topLevelItem(0).child(0)
        title, name = item.text(0).rsplit(" | ", 1)
        synced_name = f"{name} (synced)"
        # as the server would name it: the item text, and its key among the layers of the server, end in it too
        layers = self.window.multilayers.layers
        layers[url] = {(f"{title} | {synced_name}" if key == item.text(0) else key): value
                       for key, value in layers[url].items()}
        item.setText(0, f"{title} | {synced_name}")
        with mock.patch.object(item.layerobj, "name", synced_name), mock.patch.object(self.window, "auto_update"):
            self.window.row_is_selected(url, synced_name, "", "", "top")
            assert self.window.current_sel_layer is item
        assert self.window.multilayers.threads == 0

    def test_select_layer_and_style_exact_layer(self, qtbot):
        """
        After loading the capabilities for an autoplot row, the layer of that server with exactly its name is
        selected; a name that only ends like the name of a layer selects nothing
        """
        self.query_server(qtbot, self.url)
        url = list(self.window.multilayers.layers)[0]
        item = self.window.multilayers.listLayers.topLevelItem(0).child(0)
        layer = item.layerobj.name
        with mock.patch.object(self.window, "auto_update"):
            self.window.select_layer_and_style(url, layer, "")
            assert self.window.current_sel_layer is item
            self.window.select_layer_and_style(url, layer[1:], "")
            assert self.window.current_sel_layer is None
            # only the layers of the given server count
            self.window.select_layer_and_style("http://other.invalid/", layer, "")
            assert self.window.current_sel_layer is None

    def test_server_getmap_cached(self, qtbot):
        """
        assert that a getmap call to a WMS server displays an image
        """
        self.query_server(qtbot, self.url)

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1
        self.view.reset_mock()

        QtTest.QTest.mouseClick(self.window.cbCacheEnabled, QtCore.Qt.LeftButton)
        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_server_service_cache(self, qtbot):
        """
        assert that changing between servers still allows image retrieval
        """
        self.query_server(qtbot, self.url)

        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as qm_critical:
            with qtbot.wait_signal(self.window.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
                QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, QtCore.Qt.Key_Backspace)
                QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, QtCore.Qt.Key_Backspace)
                QtTest.QTest.mouseClick(self.window.multilayers.btGetCapabilities, QtCore.Qt.LeftButton)
            qm_critical.assert_called_once()
        assert self.view.draw_image.call_count == 0
        assert self.view.draw_legend.call_count == 0
        assert self.view.draw_metadata.call_count == 0

        with qtbot.wait_signal(self.window.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, ord(str(self.port)[-1]))
            QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, QtCore.Qt.Key_Slash)
            QtTest.QTest.mouseClick(self.window.multilayers.btGetCapabilities, QtCore.Qt.LeftButton)

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_multilayer_handling(self, qtbot):
        """
        assert that multilayers get created, handled and drawn properly
        """
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]
        self.window.cbAutoUpdate.setCheckState(False)
        assert server is not None
        assert "header" in self.window.multilayers.layers[f"{self.url}/"]
        assert "wms" in self.window.multilayers.layers[f"{self.url}/"]
        self.window.multilayers.cbMultilayering.setChecked(True)

        for i in range(0, server.childCount()):
            layer_widget = server.child(i)
            assert layer_widget.checkState(0) == 0

        # Check activating and deactivating layers, and changing priorities works
        server.setExpanded(True)
        server.child(0).setCheckState(0, QtCore.Qt.Checked)
        server.child(2).setCheckState(0, QtCore.Qt.Checked)
        self.window.multilayers.listLayers.itemWidget(server.child(0), 2).setCurrentIndex(1)
        self.window.multilayers.multilayer_clicked(server.child(1))
        assert self.window.lLayerName.text() != server.child(1).text(0)
        assert self.window.multilayers.get_current_layer().text(0) in self.window.lLayerName.text()
        assert self.window.multilayers.listLayers.itemWidget(server.child(0), 2) is not None
        assert self.window.multilayers.listLayers.itemWidget(server.child(2), 2) is not None
        assert self.window.multilayers.listLayers.itemWidget(server.child(0), 2).currentText() == "2"
        assert self.window.multilayers.listLayers.itemWidget(server.child(1), 2) is None
        server.child(2).setCheckState(0, QtCore.Qt.Unchecked)
        assert self.window.multilayers.listLayers.itemWidget(server.child(2), 2) is None
        assert self.window.multilayers.listLayers.itemWidget(server.child(0), 2).currentText() == "1"

        # Check drawing not causing errors
        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_filter_handling(self, qtbot):
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]
        self.window.cbAutoUpdate.setCheckState(False)
        assert server is not None
        assert "header" in self.window.multilayers.layers[f"{self.url}/"]
        assert "wms" in self.window.multilayers.layers[f"{self.url}/"]

        starts_at = int(40 * self.window.multilayers.scale)
        icon_start_fav = starts_at + 3
        if self.window.multilayers.cbMultilayering.isChecked():
            checkbox_width = round(self.window.multilayers.height * 0.75)
            icon_start_fav += checkbox_width + 6

        starts_at = int(20 * self.window.multilayers.scale)
        icon_start_del = starts_at + 3

        # Check layer filter is working
        server.child(0).is_favourite = False
        self.window.multilayers.leMultiFilter.setText("No matches")
        assert server.isHidden()
        self.window.multilayers.remove_filter_triggered()
        assert not server.isHidden()
        self.window.multilayers.filter_favourite_toggled()
        assert server.isHidden()
        self.window.multilayers.filter_favourite_toggled()
        QtTest.QTest.mouseMove(self.window.multilayers.listLayers, QtCore.QPoint(icon_start_fav + 3, 0), -1)
        self.window.multilayers.check_icon_clicked(server.child(0))
        self.window.multilayers.filter_favourite_toggled()
        # ToDo The next assert fails in reverse test order
        assert not server.isHidden()
        server.child(0).favourite_triggered()
        self.window.multilayers.remove_filter_triggered()

        # Check deleting server is working
        QtTest.QTest.mouseMove(self.window.multilayers.listLayers, QtCore.QPoint(icon_start_del + 3, 0), -1)
        self.window.multilayers.check_icon_clicked(server)
        assert len(self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                                QtCore.Qt.MatchFixedString)) == 0

    def test_singlelayer_handling(self, qtbot):
        """
        assert that singlelayer mode behaves as expected
        """
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]
        self.window.cbAutoUpdate.setCheckState(False)
        assert server is not None
        assert "header" in self.window.multilayers.layers[f"{self.url}/"]
        assert "wms" in self.window.multilayers.layers[f"{self.url}/"]

        self.window.multilayers.cbMultilayering.setChecked(True)
        self.window.multilayers.cbMultilayering.setChecked(False)
        # Check using singlelayer mode contains no checkboxes
        for i in range(0, server.childCount()):
            layer = server.child(i)
            assert layer.data(0, QtCore.Qt.CheckStateRole) is None or not layer.data(0,
                                                                                     QtCore.Qt.CheckStateRole).isValid()

        # Check clicking on layers updates the UI
        self.window.multilayers.multilayer_clicked(server.child(0))
        assert self.window.lLayerName.text().endswith(server.child(0).text(0))
        self.window.multilayers.multilayer_clicked(server.child(1))
        assert self.window.lLayerName.text().endswith(server.child(1).text(0))

        # Check drawing not causing errors
        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_multilayer_syncing(self, qtbot):
        """
        assert that synced layers share their options
        """
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]
        self.window.cbAutoUpdate.setCheckState(False)
        server.setExpanded(True)
        self.window.multilayers.cbMultilayering.setChecked(True)
        layer_a = server.child(0)
        layer_b = server.child(1)

        # Check synced layers have the same options
        layer_a.setCheckState(0, 2)
        layer_b.setCheckState(0, 2)
        self.window.multilayers.multilayer_clicked(layer_a)
        assert layer_a.get_levels() == layer_b.get_levels()
        assert layer_a.get_itimes() == layer_b.get_itimes()
        assert layer_a.get_vtimes() == layer_b.get_vtimes()

        # Check synced layers are both set to the same option upon change
        self.window.cbLevel.setCurrentIndex(1)
        assert layer_a.get_level() == self.window.cbLevel.currentText()
        self.window.cbValidTime.setCurrentIndex(1)
        assert layer_a.get_vtime() == self.window.cbValidTime.currentText()
        assert layer_a.get_level() == layer_b.get_level()
        assert layer_a.get_vtime() == layer_b.get_vtime()
        assert layer_a.get_itime() == layer_a.get_itimes()[-1]

    @mock.patch("mslib.msui.wms_control.WMSMapFetcher.moveToThread")
    def test_server_no_thread(self, mockthread, qtbot):
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]
        self.window.cbAutoUpdate.setCheckState(False)
        server.setExpanded(True)
        self.window.multilayers.cbMultilayering.setChecked(True)
        server.child(0).setCheckState(0, 2)
        server.child(1).setCheckState(0, 2)

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        urlstr = f"{self.url}/mss/logo.png"
        md5_filname = os.path.join(self.window.wms_cache, hashlib.md5(urlstr.encode('utf-8')).hexdigest() + ".png")
        self.window.fetcher.fetch_legend(urlstr, use_cache=False, md5_filename=md5_filname)
        self.window.fetcher.fetch_legend(urlstr, use_cache=True, md5_filename=md5_filname)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def query_server_by_enter(self, qtbot, url):
        """Types url and presses Enter, which must not insert it into the combo box, before loading the capabilities."""
        self.window.multilayers.cbWMS_URL.setEditText("")
        QtTest.QTest.keyClicks(self.window.multilayers.cbWMS_URL, url)
        QtTest.QTest.keyClick(self.window.multilayers.cbWMS_URL, QtCore.Qt.Key_Return)
        with qtbot.wait_signal(self.window.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.multilayers.btGetCapabilities, QtCore.Qt.LeftButton)

    def test_typed_url_is_put_on_top(self, qtbot):
        # entered without the trailing slash, loaded from the URL with it
        self.query_server_by_enter(qtbot, self.url)
        urls = config_loader(dataset="default_WMS")
        assert urls[0] == f"{self.url}/"
        assert self.url not in urls
        assert combo_urls(self.window) == urls
        assert self.window.multilayers.cbWMS_URL.currentText() == f"{self.url}/"

    def test_url_entered_again_is_listed_once(self, qtbot):
        self.query_server_by_enter(qtbot, self.url)
        self.query_server_by_enter(qtbot, self.url)
        urls = combo_urls(self.window)
        assert urls.count(f"{self.url}/") == 1
        assert self.url not in urls
        assert self.window.multilayers.cbWMS_URL.currentText() == f"{self.url}/"

    def test_autoplot_url_is_listed(self, qtbot):
        with qtbot.wait_signal(self.window.cpdlg.canceled, timeout=WMS_REQUEST_TIMEOUT_MS):
            self.window.update_url_layer_styles(self.url, "header", "")
        assert f"{self.url}/" in self.window.multilayers.layers
        assert config_loader(dataset="default_WMS")[0] == f"{self.url}/"


class Test_VSecWMSControlWidget(WMSControlWidgetSetup):
    @pytest.fixture(autouse=True)
    def setup(self, qtbot, tmp_path):
        self._setup("vsec", tmp_path)
        yield
        self._teardown()

    def test_server_getmap(self, qtbot):
        """
        assert that a getmap call to a WMS server displays an image
        """
        self.query_server(qtbot, self.url)

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            QtTest.QTest.mouseClick(self.window.btGetMap, QtCore.Qt.LeftButton)

        assert self.view.draw_image.call_count == 1
        assert self.view.draw_legend.call_count == 1
        assert self.view.draw_metadata.call_count == 1

    def test_multilayer_drawing(self, qtbot):
        """
        assert that drawing a layer through code doesn't fail for vsec
        """
        self.query_server(qtbot, self.url)
        server = self.window.multilayers.listLayers.findItems(f"{self.url}/",
                                                              QtCore.Qt.MatchFixedString)[0]

        with qtbot.wait_signal(self.window.image_displayed, timeout=WMS_REQUEST_TIMEOUT_MS):
            server.child(0).draw()


class TestWMSControlWidgetSetupSimple:
    xml = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
        <!DOCTYPE WMT_MS_Capabilities SYSTEM "http://schemas.opengis.net/wms/1.1.1/capabilities_1_1_1.dtd">
        <WMT_MS_Capabilities version="1.1.1" updateSequence="0">
            <Service>
            <Name>OGC:WMS</Name>
            <Title>Mission Support System Web Map Service</Title>
            <OnlineResource xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="http://localhost:8081/"/>
            </Service>
            <Capability>
                <Request>
                    <GetCapabilities>
                    <Format>application/vnd.ogc.wms_xml</Format>
                    <DCPType> <HTTP> <Get>
                        <OnlineResource xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="http://localhost/?"/>
                    </Get> </HTTP> </DCPType>
                    </GetCapabilities>
                    <GetMap>
                    <Format>image/png</Format>
                    <DCPType> <HTTP> <Get>
                        <OnlineResource xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="http://localhost/?"/>
                    </Get> </HTTP> </DCPType>
                    </GetMap>
                </Request>
                <Exception>
                    <Format>application/vnd.ogc.se_xml</Format>
                </Exception>
                <Layer>
                    <Title>Mission Support WMS Server</Title>
                    <Abstract>Mission Support WMS Server</Abstract>
                    {}
                    <Layer>
                        <Name>ecmwf_EUR_LL015.PLTemp01</Name>
                        <Title> Temperature (degC) and Geopotential Height (m) </Title>
                        {}
                        <LatLonBoundingBox minx="-180" maxx="180" miny="-90" maxy="90"></LatLonBoundingBox>
                        {}
                    </Layer>
                </Layer>
            </Capability>
        </WMT_MS_Capabilities>
    """

    srs_base = "<SRS> CRS:84 </SRS> <SRS> EPSG:3031 </SRS> <SRS> MSS:stere </SRS>"

    dimext_time = """
        <Dimension name="TIME" units="ISO8610"> </Dimension>
        <Extent name="TIME"> 2012-10-17T12:00:00Z,2012-10-17T18:00:00Z,2012-10-18T00:00:00Z </Extent>"""

    dimext_inittime = """
        <Dimension name="INIT_TIME" units="ISO8610"> </Dimension>
        <Extent name="INIT_TIME"> 2012-10-16T12:00:00Z,2012-10-17T12:00:00Z </Extent>"""

    dimext_elevation = """
        <Dimension name="ELEVATION" units="hPa"> </Dimension>
        <Extent name="ELEVATION" default="900.0"> 500.0,600.0,700.0,900.0 </Extent>"""

    @pytest.fixture(autouse=True)
    def setup(self, tmp_path, qtbot):
        self.view = HSecViewMockup()
        self.tempdir = tmp_path
        self.window = wc.HSecWMSControlWidget(view=self.view, wms_cache=self.tempdir)
        self.window.show()

        # Remove all previous cached URLs
        for url in self.window.multilayers.layers.copy():
            server = self.window.multilayers.listLayers.findItems(url, QtCore.Qt.MatchFixedString)[0]
            self.window.multilayers.delete_server(server)

        yield
        self.window.hide()

    def test_wms_cache_tmp(self):
        assert self.window.wms_cache is not None
        # wms_cache has an ending path separator
        assert str(self.tempdir) == self.window.wms_cache[:-1]

    def test_xml(self):
        testxml = self.xml.format("", self.srs_base, self.dimext_time + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']
        assert self.window.cbLevel.isEnabled()
        assert self.window.cbValidTime.isEnabled()
        assert self.window.cbInitTime.isEnabled()

    def test_xml_currenttag(self):
        dimext_time = """
            <Dimension name="TIME" units="ISO8610"> </Dimension>
            <Extent name="TIME"> 2014-10-17T12:00:00Z/current/P1Y </Extent>"""
        testxml = self.xml.format("", self.srs_base, dimext_time + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())][:4] == \
            ['2014-10-17T12:00:00Z', '2015-10-17T12:00:00Z', '2016-10-17T12:00:00Z', '2017-10-17T12:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']
        assert self.window.cbLevel.isEnabled()
        assert self.window.cbValidTime.isEnabled()
        assert self.window.cbInitTime.isEnabled()

    def test_xml_emptyextent(self):
        dimext_time_empty = """<Dimension name="TIME" units="ISO8610"> </Dimension> <Extent name="TIME"> </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, dimext_time_empty + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == []
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == []
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == []
        assert not self.window.cbLevel.isEnabled()
        assert not self.window.cbValidTime.isEnabled()
        assert not self.window.cbInitTime.isEnabled()

    def test_xml_onlytimedim(self):
        dimext_time_noext = '<Dimension name="TIME" units="ISO8610"> </Dimension>'

        testxml = self.xml.format("", self.srs_base, dimext_time_noext + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == []
        assert not self.window.cbValidTime.isEnabled()
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_separatedim(self):
        dimext_time_dim = '<Dimension name="TIME" units="ISO8610"> </Dimension>'
        dimext_time_ext = \
            '<Extent name="TIME"> 2012-10-17T12:00:00Z,2012-10-17T18:00:00Z,2012-10-18T00:00:00Z </Extent>'
        testxml = self.xml.format(
            dimext_time_dim, self.srs_base, dimext_time_ext + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_separate_leafs(self):
        testxml = self.xml.format(
            self.dimext_inittime, self.srs_base, self.dimext_time + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']

    def test_xml_time_forecast(self):
        dimext_time_forecast = """
            <Dimension name="FORECAST" units="ISO8610"> </Dimension>
            <Extent name="FORECAST"> 2013-10-17T12:00:00Z,2013-10-17T18:00:00Z,2013-10-18T00:00:00Z </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, dimext_time_forecast + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2013-10-17T12:00:00Z', '2013-10-17T18:00:00Z', '2013-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_inittime_reference(self):
        dimext_inittime_reference = """
            <Dimension name="REFERENCE_TIME" units="ISO8610"> </Dimension>
            <Extent name="REFERENCE_TIME"> 2013-10-16T12:00:00Z,2013-10-17T12:00:00Z </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, self.dimext_time + dimext_inittime_reference + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2013-10-16T12:00:00Z', '2013-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_no_elevation(self):
        testxml = self.xml.format("", self.srs_base, self.dimext_time + self.dimext_inittime)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == []
        assert not self.window.cbLevel.isEnabled()

    def test_xml_no_validtime(self):
        testxml = self.xml.format("", self.srs_base, self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == []
        assert not self.window.cbValidTime.isEnabled()
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_no_inittime(self):
        testxml = self.xml.format(
            "", self.srs_base, self.dimext_time + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == []
        assert not self.window.cbInitTime.isEnabled()
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_time_period(self):
        dimext_time_period = """
            <Dimension name="TIME" units="ISO8610"> </Dimension>
            <Extent name="TIME"> 2012-10-17T12:00:00Z/2012-10-18T00:00:00Z/PT6H </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, dimext_time_period + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']

    def test_xml_time_multiperiod(self):
        dimext_time_period = '<Dimension name="TIME" units="ISO8610"> </Dimension> ' \
            '<Extent name="TIME"> 2010-10-17T12:00:00Z/2010-11-18T00:00:00Z/P1M, ' \
            '2012-10-01T12:00:00Z,2012-10-17T12:00:00Z/2012-10-18T00:00:00Z/PT12H </Extent>'
        dimext_inittime = """
                <Dimension name="INIT_TIME" units="ISO8610"> </Dimension>
                <Extent name="INIT_TIME"> 2010-10-17T12:00:00Z,2012-10-16T12:00:00Z,2012-10-17T12:00:00Z </Extent>"""

        testxml = self.xml.format(
            "", self.srs_base, dimext_time_period + dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        self.window.cbAutoUpdate.setCheckState(False)
        self.window.cbInitTime.setCurrentIndex(0)
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2010-10-17T12:00:00Z', '2010-11-17T12:00:00Z',
             '2012-10-01T12:00:00Z',
             '2012-10-17T12:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2010-10-17T12:00:00Z', '2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']

    def test_valid_before_init(self):
        dimext_time_period = '<Dimension name="TIME" units="ISO8610"> </Dimension> ' \
            '<Extent name="TIME"> 2010-10-17T12:00:00Z,2012-10-17T12:00:00Z </Extent>' \

        testxml = self.xml.format(
            "", self.srs_base, dimext_time_period + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']

    def test_xml_time_init_period(self):
        dimext_inittime_period = """
            <Dimension name="INIT_TIME" units="ISO8610"> </Dimension>
            <Extent name="INIT_TIME"> 2012-10-17T12:00:00Z/2012-10-24T12:00:00Z/P1W </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, self.dimext_time + dimext_inittime_period + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-17T18:00:00Z', '2012-10-18T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-17T12:00:00Z', '2012-10-24T12:00:00Z']
        assert [self.window.cbLevel.itemText(i) for i in range(self.window.cbLevel.count())] == \
            ['500.0 (hPa)', '600.0 (hPa)', '700.0 (hPa)', '900.0 (hPa)']

    def test_xml_othertimeformat(self):
        dimext_time_format = """
            <Dimension name="TIME" units="ISO8610"> </Dimension>
            <Extent name="TIME"> 2012-10-17,2012-10-18,2012-10-19 </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, dimext_time_format + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        self.window.cbAutoUpdate.setCheckState(False)
        self.window.cbInitTime.setCurrentIndex(0)
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == \
            ['2012-10-17T00:00:00Z', '2012-10-18T00:00:00Z', '2012-10-19T00:00:00Z']
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == \
            ['2012-10-16T12:00:00Z', '2012-10-17T12:00:00Z']

    def test_xml_time_error(self):
        dimext_time_error = """
            <Dimension name="TIME" units="ISO8610"> </Dimension>
            <Extent name="TIME"> a2012-10-17T12:00:00Z/2012-10-18T00:00:00Z/PT6H </Extent>"""
        testxml = self.xml.format(
            "", self.srs_base, dimext_time_error + self.dimext_inittime + self.dimext_elevation)
        self.window.activate_wms(wc.MSUIWebMapService(None, version='1.1.1', xml=testxml))
        assert [self.window.cbValidTime.itemText(i) for i in range(self.window.cbValidTime.count())] == []
        assert [self.window.cbInitTime.itemText(i) for i in range(self.window.cbInitTime.count())] == []

    def test_getmap_reorders_bbox_for_wms130_epsg4326(self):
        testxml = self.xml.format("", self.srs_base, self.dimext_time + self.dimext_inittime + self.dimext_elevation)
        wms = wc.MSUIWebMapService(None, version='1.1.1', xml=testxml)
        wms.version = "1.3.0"
        url = wms.getmap(
            layers=["ecmwf_EUR_LL015.PLTemp01"],
            styles=[""],
            srs="EPSG:4326",
            bbox=(-180, -90, 180, 90),
            format="image/png",
            size=(200, 100),
            return_only_url=True,
        )
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        assert query["bbox"][0] == "-90,-180,90,180"

    def test_getmap_preserves_bbox_for_wms111_epsg4326(self):
        testxml = self.xml.format("", self.srs_base, self.dimext_time + self.dimext_inittime + self.dimext_elevation)
        wms = wc.MSUIWebMapService(None, version='1.1.1', xml=testxml)
        url = wms.getmap(
            layers=["ecmwf_EUR_LL015.PLTemp01"],
            styles=[""],
            srs="EPSG:4326",
            bbox=(-180, -90, 180, 90),
            format="image/png",
            size=(200, 100),
            return_only_url=True,
        )
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        assert query["bbox"][0] == "-180,-90,180,90"

    def _wms(self, url, getmap_url, username=None, password=None):
        # a WMS whose capabilities, loaded from url, name getmap_url for the maps
        testxml = self.xml.format("", self.srs_base, self.dimext_time + self.dimext_inittime + self.dimext_elevation)
        head, tail = testxml.split("<GetMap>")
        tail = tail.replace('xlink:href="http://localhost/?"', f'xlink:href={quoteattr(getmap_url)}', 1)
        return wc.MSUIWebMapService(url, version='1.1.1', xml=f"{head}<GetMap>{tail}",
                                    username=username, password=password)

    @pytest.mark.parametrize("getmap_url, login_sent", [
        ("https://wms.example/wms?", True),
        ("https://WMS.example:443/maps?", True),
        ("http://wms.example/wms?", False),
        ("https://wms.example:8443/wms?", False),
        ("https://attacker.example/wms?", False),
        ("https://wms.example@attacker.example/wms?", False),
    ])
    def test_getmap_sends_login_only_to_the_server_of_the_capabilities(self, getmap_url, login_sent):
        wms = self._wms("https://wms.example/wms", getmap_url, username="user", password="secret")
        response = mock.Mock()
        response.info.return_value = {"Content-Type": "image/png"}
        with mock.patch("mslib.msui.wms_control.ogcwms.openURL", return_value=response) as open_url:
            assert wms.getmap(layers=["ecmwf_EUR_LL015.PLTemp01"], styles=[""], srs="EPSG:4326",
                              bbox=(-180, -90, 180, 90), format="image/png", size=(200, 100)) is response
        open_url.assert_called_once()
        # the request goes to the GetMap URL of the capabilities, the login only if it is the same server
        assert urllib.parse.urlsplit(open_url.call_args.args[0]).netloc == urllib.parse.urlsplit(getmap_url).netloc
        credentials = (open_url.call_args.kwargs["username"], open_url.call_args.kwargs["password"])
        assert credentials == (("user", "secret") if login_sent else (None, None))

    @pytest.mark.parametrize("url, getmap_url, login, warnings", [
        ("https://wms.example/wms", "https://wms.example/wms?", True, []),
        ("http://wms.example/wms", "http://wms.example/wms?", True, []),
        ("https://wms.example/wms", "https://other.example/wms?", False, []),
        ("http://wms.example/wms", "https://wms.example/wms?", False, []),
        ("https://wms.example/wms", "http://wms.example/wms?", False, ["without encryption"]),
        ("https://wms.example/wms", "http://wms.example/wms?", True, ["without encryption", "not sent"]),
        ("https://wms.example/wms", "https://other.example/wms?", True, ["not sent"]),
        ("http://wms.example/wms", "https://wms.example/wms?", True, ["not sent"]),
        (None, "http://wms.example/wms?", True, []),
        ("https://wms.example/wms", "http://[invalid/wms?", True, []),
    ])
    def test_getmap_url_warning(self, url, getmap_url, login, warnings):
        wms = self._wms(url, getmap_url, *(("user", "secret") if login else ()))
        text = wc.getmap_url_warning(wms)
        if not warnings:
            assert text is None
        else:
            # the URL the maps are really requested from
            assert f"\n{url}\n" in text and f"\n{wc.getmap_request_url(getmap_url)[0]}\n" in text
            for warning in ["without encryption", "not sent"]:
                assert (warning in text) == (warning in warnings)

    def test_getmap_url_warning_is_shown_once_as_text(self, monkeypatch):
        monkeypatch.setattr(wc, "_getmap_url_warnings_shown", set())
        getmap_url = 'http://wms.example/<img src="file://attacker.example/s/x.png">?'
        wms = self._wms("https://wms.example/wms", getmap_url, "user", "secret")
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning") as warning:
            self.window.warn_about_getmap_url(wms)
            self.window.warn_about_getmap_url(wms)
            # the same WMS, no warning needed
            self.window.warn_about_getmap_url(self._wms("https://wms.example/wms", "https://wms.example/wms?"))
        warning.assert_called_once()
        assert wc.getmap_request_url(getmap_url)[0] in shown_text(warning.call_args.args[2])

    def test_wms_strings_are_plain_text(self):
        # the title of a layer is shown in a label, its abstract as a tooltip
        markup = '<img src="file://attacker.example/share/x.png">'
        wms = self._wms("https://wms.example/wms", "https://wms.example/wms?")
        layerobj = wms.contents["ecmwf_EUR_LL015.PLTemp01"]
        layerobj.title = f"Title {markup}"
        layerobj.abstract = f"Abstract {markup}\nsecond line"
        self.window.activate_wms(wms)
        layer = self.window.multilayers.listLayers.topLevelItem(0).child(0)
        assert shown_text(layer.toolTip(0)) == f"Abstract {markup}\nsecond line"
        assert self.window.lLayerName.textFormat() == QtCore.Qt.PlainText
        assert self.window.lLayerName.text() == f"https://wms.example/wms: Title {markup} | ecmwf_EUR_LL015.PLTemp01"
        assert shown_text(self.window.lLayerName.toolTip()) == self.window.lLayerName.text()

    def test_wms_error_messages_are_plain_text(self):
        error = '<img src="file://attacker.example/share/x.png">Unauthorized'
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.window.display_exception(Exception(error))
        critical.assert_called_once()
        assert shown_text(critical.call_args.args[2]) == f"ERROR:\n{Exception}\n{error}"

    @pytest.mark.parametrize("final_url, answer, loaded", [
        # the same server, e.g. another path: no question
        ("https://wms.example/maps/wms?service=WMS&request=GetCapabilities", None, True),
        # another server, e.g. of a URL shortener or of someone who wants the login: the user decides
        ("https://other.example/wms?service=WMS&request=GetCapabilities", QtWidgets.QMessageBox.No, False),
        ("https://other.example/wms?service=WMS&request=GetCapabilities", QtWidgets.QMessageBox.Yes, True),
        ("http://wms.example/wms?service=WMS&request=GetCapabilities", QtWidgets.QMessageBox.No, False),
    ])
    def test_capabilities_redirect_to_another_server_is_confirmed(self, final_url, answer, loaded):
        self.window.multilayers.cbWMS_URL.setEditText("https://wms.example/wms")

        def create(function, on_success, on_failure):
            on_success(mock.Mock(url=final_url))

        with mock.patch("mslib.msui.wms_control.Worker.create", side_effect=create), \
                mock.patch.object(self.window, "initialise_wms") as initialise, \
                mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=answer) as question:
            self.window.get_capabilities()
        assert question.called == (answer is not None)
        if question.called:
            assert "https://wms.example/wms" in shown_text(question.call_args.args[2])
            assert strip_request_params(final_url) in shown_text(question.call_args.args[2])
        assert initialise.called == loaded
        if loaded:
            assert initialise.call_args.args[0] == strip_request_params(final_url)

    def test_password_dialog_names_the_server(self):
        url = 'https://other.example/wms<img src="file://attacker.example/s/x.png">'
        dialog = wc.MSS_WMS_AuthenticationDialog(url=url)
        assert dialog.lblMessage.textFormat() == QtCore.Qt.PlainText
        assert dialog.lblMessage.text() == f"Web Map Service\n{url}"

    def test_getmap_url_warning_uses_the_url_of_the_requests(self):
        # the GetMap URL of the capabilities is rewritten for some servers before the maps are requested
        wms = self._wms("https://ogcie.iblsoft.com/obs", "https://ogcie/obs?", "user", "secret")
        getmap_url = wc.getmap_request_url(wms.get_redirect_url())[0]
        assert getmap_url == "https://ogcie.iblsoft.com/obs"
        assert wms.getmap_credentials(getmap_url) == ("user", "secret")
        assert wc.getmap_url_warning(wms) is None

    def test_withheld_login_is_logged_once(self, monkeypatch, caplog):
        monkeypatch.setattr(wc, "_withheld_logins_logged", set())
        wms = self._wms("https://wms.example/wms", "https://other.example/wms?", "user", "secret")
        with caplog.at_level(logging.WARNING):
            for _ in range(3):
                assert wms.getmap_credentials("https://other.example/wms") == (None, None)
        assert [record.getMessage() for record in caplog.records].count(
            "The login for 'https://wms.example/wms' is not sent with GetMap requests to "
            "'https://other.example/wms', another scheme, host or port") == 1
