# -*- coding: utf-8 -*-
"""

    mslib.multiple_flightpath_dockwidget
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Control Widget to configure multiple flightpath on topview.

    This file is part of MSS.

    :copyright: Copyright 2022 Jatin Jain
    :copyright: Copyright 2022-2026 by the MSS team, see AUTHORS.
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
import dataclasses
import logging
import random
import requests
from PyQt5 import QtWidgets, QtGui, QtCore
from mslib.msui.qt5 import ui_multiple_flightpath_dockwidget as ui
from mslib.msui import flighttrack as ft
from mslib.msui.socket_control import mscolab_get
from urllib.parse import urljoin
from mslib.msui.utils.colordialog import CustomColorDialog
from mslib.utils.verify_waypoint_data import verify_waypoint_data
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.schemas import (
    GetOperationByIdRequest,
    GetOperationByIdResponse,
)


class MultipleFlightpath:
    """
    Represent a Multiple FLightpath
    """

    def __init__(self, mapcanvas, wp, linewidth=2.0, color='blue', line_transparency=1.0, line_style="solid"):
        self.map = mapcanvas
        self.flightlevel = None
        self.comments = ''
        self.patches = []
        self.waypoints = wp
        self.linewidth = linewidth
        self.line_transparency = line_transparency
        self.line_style = line_style
        self.color = color
        self.draw()

    def draw_line(self, x, y):
        self.patches.append(self.map.plot(x, y, color=self.color, linewidth=self.linewidth,
                                          alpha=self.line_transparency, linestyle=self.line_style))

    def compute_xy(self, lon, lat):
        x, y = self.map.gcpoints_path(lon, lat)
        return x, y

    def get_lonlat(self):
        lon = []
        lat = []
        for i in range(len(self.waypoints)):
            lat.append(self.waypoints[i][0])
            lon.append(self.waypoints[i][1])
        return lat, lon

    def update(self, linewidth=None, color=None, line_transparency=None, line_style=None):
        if linewidth is not None:
            self.linewidth = linewidth
        if color is not None:
            self.color = color
        if line_transparency is not None:
            self.line_transparency = line_transparency
        if line_style is not None:
            self.line_style = line_style

        for patch in self.patches:  # allows dynamic updating of the flight path's appearance without needing to
            # remove and redraw the entire path
            for elem in patch:
                elem.set_linewidth(self.linewidth)
                elem.set_color(self.color)
                elem.set_alpha(self.line_transparency)
                elem.set_linestyle(self.line_style)
        self.map.ax.figure.canvas.draw()

    def draw(self):
        lat, lon = self.get_lonlat()
        x, y = self.compute_xy(lon, lat)
        self.draw_line(x, y)
        self.map.ax.figure.canvas.draw()

    def remove(self):
        for patch in self.patches:
            for elem in patch:
                elem.remove()
        self.patches = []
        self.map.ax.figure.canvas.draw()


def colour_pixmap(colour):
    pixmap = QtGui.QPixmap(20, 10)
    pixmap.fill(QtGui.QColor.fromRgbF(*colour[:3]))
    return pixmap


def lat_lon(wp_model):
    return [(wp.lat, wp.lon) for wp in wp_model.all_waypoint_data()]


@dataclasses.dataclass
class Style:
    colour: tuple
    linewidth: float = 2.0
    transparency: float = 1.0
    line_style: str = "-"


class TrackList(QtCore.QIdentityProxyModel):
    """
    One list of the dock: the main window's list of flight tracks or of operations as it is (its rows, their order and
    names), with the dock's check marks, colours and line styles. The dock keeps no copy of the main list, so there is
    nothing to keep in step with it.

    The dock's state is kept by the track's key, not by row, so it outlives rows that come and go. The active track
    is drawn by the top view, not by the dock: it is shown checked and bold, in the colour of the options.
    """
    # the attribute of the main list's items that names their track
    key_attribute: str

    # the dock drew the checked tracks, or restyled one
    drawn = QtCore.pyqtSignal()
    # (list, key, name): the dock couldn't get the waypoints of the track, it unchecked it
    not_loaded = QtCore.pyqtSignal(object, object, str)

    def __init__(self, source_list, view, new_colour, parent=None):
        super().__init__(parent)
        self.source_list = source_list
        self.view = view
        self.new_colour = new_colour
        self.active = None
        self.active_colour = (0, 0, 1, 1)
        self.checked = set()
        self.styles = {}
        self.patches = {}
        self.setSourceModel(source_list.model())
        # The main list inserts a row before its item knows its track (QListWidgetItem(text, parent) inserts itself
        # in its constructor), and a reload clears it and fills it row by row: the dock looks at the list once the
        # change is complete.
        self._refresh_timer = QtCore.QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(0)
        self._refresh_timer.timeout.connect(self.refresh)
        source = self.sourceModel()
        for signal in (source.rowsInserted, source.rowsRemoved, source.modelReset, source.layoutChanged,
                       source.dataChanged):
            signal.connect(self.schedule_refresh)

    def item(self, index):
        return self.source_list.item(self.mapToSource(index).row())

    def key(self, index):
        return getattr(self.item(index), self.key_attribute, None)

    def name(self, index):
        return super().data(index, QtCore.Qt.DisplayRole)

    def rows(self):
        """
        The index and the key of every row whose item knows its track
        """
        indexes = (self.index(row, 0) for row in range(self.rowCount()))
        return [(index, self.key(index)) for index in indexes if self.key(index) is not None]

    def keys(self):
        return [key for _, key in self.rows()]

    def is_checked(self, key):
        return key == self.active or key in self.checked

    def style(self, key):
        if key not in self.styles:
            self.styles[key] = Style(self.new_colour())
        return self.styles[key]

    def colour(self, key):
        return self.active_colour if key == self.active else self.style(key).colour

    def editable(self, key):
        """
        Whether the user can style the track: a checked one, not the active one, which takes the style of the options
        """
        return key is not None and key != self.active and key in self.checked

    def data(self, index, role=QtCore.Qt.DisplayRole):
        key = self.key(index)
        if key is None:
            return super().data(index, role)
        if role == QtCore.Qt.DisplayRole:
            return self.name(index)
        if role == QtCore.Qt.CheckStateRole:
            return QtCore.Qt.Checked if self.is_checked(key) else QtCore.Qt.Unchecked
        if role == QtCore.Qt.DecorationRole:
            return QtGui.QIcon(colour_pixmap(self.colour(key)))
        if role == QtCore.Qt.FontRole:
            font = QtGui.QFont()
            font.setBold(key == self.active)
            return font
        return super().data(index, role)

    def flags(self, index):
        if not index.isValid():
            return super().flags(index)
        # not the main list's flags: the dock neither renames nor moves the main list's items
        flags = QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled
        key = self.key(index)
        if key is not None and key != self.active:
            flags |= QtCore.Qt.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        key = self.key(index)
        if role != QtCore.Qt.CheckStateRole or key is None or key == self.active:
            return False
        self.set_checked([key], value == QtCore.Qt.Checked)
        return True

    def set_checked(self, keys, checked):
        for key in keys:
            if checked:
                self.checked.add(key)
            # the active one stays checked, it is drawn as an inactive one when another one is activated
            elif key != self.active:
                self.checked.discard(key)
        self.refresh_rows()
        self.draw()

    def activate(self, key):
        """
        Makes key the active track, None for none of this list
        """
        self.active = key
        if key is not None:
            self.checked.add(key)
        self.refresh_rows()
        self.draw()

    def set_active_colour(self, colour):
        self.active_colour = colour
        self.refresh_rows()

    def restyle(self, key, **changes):
        style = self.style(key)
        for name, value in changes.items():
            setattr(style, name, value)
        if key in self.patches:
            self.patches[key].update(color=style.colour, linewidth=style.linewidth,
                                     line_transparency=style.transparency, line_style=style.line_style)
        self.refresh_rows()
        self.drawn.emit()

    def waypoints(self, key):
        """
        (lat, lon) of the waypoints of the track key, None if the dock can't get them
        """
        raise NotImplementedError

    def draw(self):
        """
        Draws the tracks listed and checked but the active one, and only these. A track is drawn with the waypoints
        it has when it is drawn, as long as it is drawn; the active one is drawn by the top view, so the one that was
        active is drawn with its latest changes.
        """
        wanted = {key: index for index, key in self.rows() if key in self.checked and key != self.active}
        for key in [key for key in self.patches if key not in wanted]:
            self.patches.pop(key).remove()
        not_loaded = []
        for key, index in wanted.items():
            if key in self.patches:
                continue
            waypoints = self.waypoints(key)
            if waypoints is None:
                self.checked.discard(key)
                not_loaded.append((key, self.name(index)))
                continue
            style = self.style(key)
            self.patches[key] = MultipleFlightpath(self.view.map, waypoints, color=style.colour,
                                                   linewidth=style.linewidth, line_transparency=style.transparency,
                                                   line_style=style.line_style)
        if not_loaded:
            self.refresh_rows()
        self.drawn.emit()
        for key, name in not_loaded:
            self.not_loaded.emit(self, key, name)

    def reproject(self):
        """
        Draws the lines again on a changed map, with the waypoints they have
        """
        for patch in self.patches.values():
            patch.remove()
            patch.draw()

    def legend(self):
        """
        (name, colour, line style) of the tracks checked, the active one included
        """
        return [(self.name(index), self.colour(key), self.style(key).line_style)
                for index, key in self.rows() if self.is_checked(key)]

    @QtCore.pyqtSlot()
    def schedule_refresh(self):
        self._refresh_timer.start()

    def refresh_pending(self):
        """
        Whether the main list changed and the dock hasn't looked at it yet
        """
        return self._refresh_timer.isActive()

    def refresh(self):
        """
        Shows and draws the main list as it is now
        """
        self.forget_unlisted()
        self.refresh_rows()
        self.draw()

    def forget_unlisted(self):
        """
        Forgets the state of tracks the main list doesn't list
        """

    def refresh_rows(self):
        if self.rowCount() > 0:
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, 0))


class FlightTrackList(TrackList):
    """
    The local flight tracks of the main window
    """
    key_attribute = "flighttrack_model"

    def waypoints(self, key):
        return lat_lon(key)

    def forget_unlisted(self):
        # a flight track the main list doesn't list is closed
        listed = self.keys()
        self.checked = {key for key in self.checked if key in listed}
        self.styles = {key: style for key, style in self.styles.items() if key in listed}


class OperationList(TrackList):
    """
    The operations of the main window: those of the user, active, of the category selected there. The dock keeps the
    state of an operation the category filter hides, the user may select the category again. It loads the waypoints
    of an operation from the server to draw it: when the user checks it, the filter shows it again, or it was active.
    """
    key_attribute = "op_id"

    def __init__(self, source_list, view, new_colour, parent=None):
        super().__init__(source_list, view, new_colour, parent)
        self.mscolab_server_url = None
        self.token = None

    def name(self, index):
        return self.item(index).operation_path

    def log_in(self, mscolab_server_url, token):
        self.mscolab_server_url = mscolab_server_url
        self.token = token

    def log_out(self):
        # another login may be on another server, with other operations of the same ids
        self.mscolab_server_url = None
        self.token = None
        self.active = None
        self.checked.clear()
        self.styles.clear()
        self.draw()

    def waypoints(self, key):
        wp_model = self.load_wps_from_server(key)
        return None if wp_model is None else lat_lon(wp_model)

    def request_wps_from_server(self, op_id):
        if self.mscolab_server_url is None:
            return None
        req = GetOperationByIdRequest(op_id=op_id)
        url = urljoin(self.mscolab_server_url, endpoints.GET_OPERATION_BY_ID)
        try:
            r = mscolab_get(url, self.token, req.to_params())
            r.raise_for_status()
            parsed = GetOperationByIdResponse.from_text(r.text)
        except (requests.exceptions.RequestException, ValueError, KeyError) as ex:
            # an error page of the server or a proxy, or no content
            logging.warning("Could not load the waypoints of operation %s: %s", op_id, ex)
            return None
        if parsed is not None:
            return parsed.content

    def load_wps_from_server(self, op_id):
        xml_content = self.request_wps_from_server(op_id)
        if xml_content is None:
            return None
        # the server checks a flight track when it is saved, not one of an older server or edited by hand
        if not verify_waypoint_data(xml_content):
            logging.warning("The waypoints of operation %s are no flight track", op_id)
            return None
        return ft.WaypointsTableModel(xml_content=xml_content)


class MultipleFlightpathControlWidget(QtWidgets.QWidget, ui.Ui_MultipleViewWidget):
    """
    This class provides the interface for plotting Multiple Flighttracks
    on the TopView canvas.
    """

    custom_colors = [
        (128, 0, 0), (195, 31, 89), (245, 151, 87), (253, 228, 66), (0, 0, 255),
        (96, 195, 110), (101, 216, 242), (164, 70, 190), (241, 90, 234), (185, 186, 187),
        (230, 25, 75), (210, 207, 148), (53, 110, 51), (245, 130, 49), (44, 44, 44),
        (0, 0, 117), (154, 99, 36), (128, 128, 0), (0, 0, 0)
        # Add more colors as needed
    ]

    # Define the mapping from combo box text to line style codes
    line_styles = {
        "Solid": '-',
        "Dashed": '--',
        "Dotted": ':',
        "Dash-dot": '-.'
    }

    # Reverse dictionary
    line_styles_reverse = {v: k for k, v in line_styles.items()}

    def __init__(self, parent=None, view=None, listFlightTracks=None,
                 listOperationsMSC=None, activeFlightTrack=None, active_op_id=None,
                 mscolab_server_url=None, token=None):
        super().__init__(parent)
        # ToDO: Remove all patches, on closing dockwidget.
        self.ui = parent
        self.setupUi(self)
        self.view = view  # canvas
        self.used_colors = []  # Instance variable to track used colors
        self.color = self.ui.getView().get_settings()["colour_ft_vertices"]

        self.dsbx_linewidth.setValue(2.0)
        self.hsTransparencyControl.setValue(100)
        self.cbLineStyle.addItems(list(self.line_styles))
        self.cbLineStyle.setCurrentText("Solid")
        # names of operations come from the server
        self.labelStatus.setTextFormat(QtCore.Qt.PlainText)
        # (list, key) of the track the status line says the dock couldn't load
        self.not_loaded_track = None
        self.colorPixmap.setPixmap(colour_pixmap(self.color))

        self.flight_tracks = FlightTrackList(listFlightTracks, view, self.get_random_color, self)
        self.operations = OperationList(listOperationsMSC, view, self.get_random_color, self)
        for tracks, list_view in self.lists():
            tracks.active_colour = self.color
            list_view.setModel(tracks)
            list_view.selectionModel().currentChanged.connect(self.current_changed)
            tracks.drawn.connect(self.update_legend)
            tracks.drawn.connect(self.update_controls)
            tracks.not_loaded.connect(self.not_loaded)

        self.cbSlectAll1.stateChanged.connect(self.select_all_flight_tracks)
        self.cbSlectAll2.stateChanged.connect(self.select_all_operations)
        self.pushButton_color.clicked.connect(self.select_color)
        self.dsbx_linewidth.valueChanged.connect(self.set_linewidth)
        self.hsTransparencyControl.valueChanged.connect(self.set_transparency)
        self.cbLineStyle.currentTextChanged.connect(self.set_linestyle)

        self.ui.signal_activate_flighttrack1.connect(self.get_active)
        self.ui.signal_activate_operation.connect(self.update_op_id)
        self.ui.signal_ft_vertices_color_change.connect(self.ft_vertices_color)
        self.ui.signal_login_mscolab.connect(self.login)
        self.ui.signal_logout_mscolab.connect(self.logout)
        self.view.redrawn.connect(self.map_redrawn)

        if mscolab_server_url is not None:
            self.operations.log_in(mscolab_server_url, token)
        if active_op_id is not None:
            self.update_op_id(active_op_id)
        else:
            self.get_active(activeFlightTrack)

    def lists(self):
        return ((self.flight_tracks, self.list_flighttrack), (self.operations, self.list_operation_track))

    @QtCore.pyqtSlot(str, str)
    def login(self, url, token):
        self.operations.log_in(url, token)

    @QtCore.pyqtSlot()
    def logout(self):
        self.operations.log_out()
        # Uncheck the "Select all" checkbox, there is nothing to select
        with QtCore.QSignalBlocker(self.cbSlectAll2):
            self.cbSlectAll2.setChecked(False)

    @QtCore.pyqtSlot(ft.WaypointsTableModel)
    def get_active(self, active_flighttrack):
        # also activated by Enter or after the active operation went away, not only by a double-click
        self.operations.activate(None)
        self.flight_tracks.activate(active_flighttrack)

    @QtCore.pyqtSlot(int)
    def update_op_id(self, op_id):
        # also activated by Enter or a new or unarchived operation, not only by a double-click
        self.flight_tracks.activate(None)
        self.operations.activate(op_id)

    @QtCore.pyqtSlot(tuple)
    def ft_vertices_color(self, color):
        self.color = color
        self.colorPixmap.setPixmap(colour_pixmap(color))
        for tracks, _ in self.lists():
            tracks.set_active_colour(color)
        self.update_legend()

    def select_all_flight_tracks(self, state):
        self.flight_tracks.set_checked(self.flight_tracks.keys(), state == QtCore.Qt.Checked)

    def select_all_operations(self, state):
        self.operations.set_checked(self.operations.keys(), state == QtCore.Qt.Checked)

    def map_redrawn(self):
        for tracks, _ in self.lists():
            tracks.reproject()

    def update_legend(self):
        self.view.update_flightpath_legend(self.flight_tracks.legend() + self.operations.legend())

    def not_loaded(self, tracks, key, name):
        self.not_loaded_track = (tracks, key)
        self.labelStatus.setText(f"Status: Could not load the waypoints of {name}.")

    def shows_not_loaded(self):
        """
        Whether the status line keeps saying that the dock couldn't load a track: while that track is listed and not
        drawn, across the redraws of a switch or of a change of the main list; not once it is drawn, by the dock or as
        the active one by the top view, after a logout or when the user selects a track
        """
        if self.not_loaded_track is not None:
            tracks, key = self.not_loaded_track
            if key in tracks.keys() and key not in tracks.patches and key != tracks.active:
                return True
            self.not_loaded_track = None
        return False

    def current_changed(self, current):
        # the style options are for one track, of either list
        if current.isValid():
            for tracks, list_view in self.lists():
                if tracks is not current.model():
                    list_view.setCurrentIndex(QtCore.QModelIndex())
        self.not_loaded_track = None
        self.show_style()

    def current_track(self):
        """
        The list and the key of the track the style options are for, (None, None) for none
        """
        for tracks, list_view in self.lists():
            if list_view.currentIndex().isValid():
                return tracks, tracks.key(list_view.currentIndex())
        return None, None

    def show_style(self):
        """
        Shows the style of the current track in the style options. Only the style options change it afterwards, they
        keep what the user entered.
        """
        tracks, key = self.current_track()
        if key is not None:
            style = tracks.style(key)
            with QtCore.QSignalBlocker(self.dsbx_linewidth), QtCore.QSignalBlocker(self.hsTransparencyControl), \
                    QtCore.QSignalBlocker(self.cbLineStyle):
                self.dsbx_linewidth.setValue(style.linewidth)
                self.hsTransparencyControl.setValue(round(style.transparency * 100))
                self.cbLineStyle.setCurrentText(self.line_styles_reverse.get(style.line_style, "Solid"))
        self.update_controls()

    def update_controls(self):
        """
        Enables the style options for a track the user can style, and says why not
        """
        tracks, key = self.current_track()
        editable = tracks is not None and tracks.editable(key)
        for control in (self.pushButton_color, self.dsbx_linewidth, self.hsTransparencyControl, self.cbLineStyle):
            control.setEnabled(editable)
        if self.shows_not_loaded():
            return
        if key is None:
            hint = "Select a flighttrack/operation"
        elif editable:
            hint = "✔ flight track selected"
        elif key == tracks.active:
            hint = "You can change line attributes of the active flighttrack through options only."
        else:
            hint = "Check Mark the flighttrack to change its line attributes."
        self.labelStatus.setText(f"Status: {hint}")

    def restyle(self, **changes):
        tracks, key = self.current_track()
        if tracks is not None and tracks.editable(key):
            tracks.restyle(key, **changes)

    def set_linewidth(self, value):
        self.restyle(linewidth=value)

    def set_transparency(self, value):
        self.restyle(transparency=value / 100)

    def set_linestyle(self, text):
        self.restyle(line_style=self.line_styles[text])

    def select_color(self):
        """
        Sets the color of selected flighttrack when Change Color is clicked.
        """
        tracks, key = self.current_track()
        if tracks is None or not tracks.editable(key):
            return
        style = tracks.style(key)
        color_dialog = CustomColorDialog(self)
        color_dialog.color_selected.connect(lambda color: self.apply_color(tracks, key, style, color))
        color_dialog.show()

    def apply_color(self, tracks, key, style, color):
        # The dialog isn't modal. The colour is for the track the dialog was opened for, as long as the dock keeps it
        # (a closed flight track or a logout drops its style), and not for the active one, which shows the colour of
        # the options.
        if color.isValid() and tracks.styles.get(key) is style and key != tracks.active:
            tracks.restyle(key, colour=color.getRgbF())

    def get_random_color(self):
        """
        Get a random color from custom colors ensuring no repeats.
        """
        available_colors = [color for color in self.custom_colors if color not in self.used_colors]
        if not available_colors:
            # Reset the used colors if all colors have been used
            self.used_colors = []
            available_colors = self.custom_colors.copy()

        selected_color = random.choice(available_colors)  # nosec B311  # random line colour, not for security
        self.used_colors.append(selected_color)
        return tuple(channel / 255 for channel in selected_color)
