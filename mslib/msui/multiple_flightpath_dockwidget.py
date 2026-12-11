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
import logging
import random
import requests
from PyQt5 import QtWidgets, QtGui, QtCore
from mslib.msui.qt5 import ui_multiple_flightpath_dockwidget as ui
from mslib.msui import flighttrack as ft
import mslib.msui.msui_mainwindow as msui_mainwindow
from mslib.msui.socket_control import mscolab_get
from urllib.parse import urljoin
from mslib.msui.utils.colordialog import CustomColorDialog
from mslib.utils.verify_waypoint_data import verify_waypoint_data
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.schemas import (
    GetOperationByIdRequest,
    GetOperationByIdResponse,
)


class QMscolabOperationsListWidgetItem(QtWidgets.QListWidgetItem):
    """
    """

    def __init__(self, flighttrack_model, op_id: int, parent=None, user_type=QtWidgets.QListWidgetItem.UserType):
        view_name = flighttrack_model.name
        super().__init__(
            view_name, parent, user_type
        )
        self.parent = parent
        self.flighttrack_model = flighttrack_model
        self.op_id = op_id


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


class MultipleFlightpathControlWidget(QtWidgets.QWidget, ui.Ui_MultipleViewWidget):
    """
    This class provides the interface for plotting Multiple Flighttracks
    on the TopView canvas.
    """

    # ToDO: Make a new parent class with all the functions in this class and inherit them
    #  in MultipleFlightpathControlWidget and MultipleFlightpathOperations classes.

    signal_parent_closes = QtCore.pyqtSignal()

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
        self.flight_path = None  # flightpath object
        self.dict_flighttrack = {}  # Dictionary of flighttrack data: patch,color,wp_model
        self.used_colors = []  # Instance variable to track used colors
        self.active_flight_track = activeFlightTrack
        self.active_op_id = active_op_id
        self.listOperationsMSC = listOperationsMSC
        self.listFlightTracks = listFlightTracks
        self.mscolab_server_url = mscolab_server_url
        self.token = token
        self.flightpath_dict = {}
        if self.ui is not None:
            ft_settings_dict = self.ui.getView().get_settings()
            self.color = ft_settings_dict["colour_ft_vertices"]
        else:
            self.color = self.get_random_color()

        self.operations = None
        self.operation_list = False
        self.flighttrack_list = True

        self.change_linewidth = False
        self.change_line_transparency = False
        self.change_line_style = False
        self.dsbx_linewidth.setValue(2.0)
        self.hsTransparencyControl.setValue(100)
        self.cbLineStyle.addItems(["Solid", "Dashed", "Dotted", "Dash-dot"])  # Item added in the list
        self.cbLineStyle.setCurrentText("Solid")

        # Disable the buttons initially
        self.pushButton_color.setEnabled(False)
        self.dsbx_linewidth.setEnabled(False)
        self.hsTransparencyControl.setEnabled(False)
        self.cbLineStyle.setEnabled(False)
        self.labelStatus.setText("Status: Select a flighttrack/operation")

        # Connect Signals and Slots
        # The dock lists the flight tracks and operations of the main window's lists. It compares once per change,
        # with the result: a reload clears a list, fills it row by row and filters it, and rowsInserted comes from
        # an item's constructor, before the item knows its flight track.
        self._reconcile_timer = QtCore.QTimer(self)
        self._reconcile_timer.setSingleShot(True)
        self._reconcile_timer.setInterval(0)
        self._reconcile_timer.timeout.connect(self.reconcile)
        for main_list in (self.listFlightTracks, self.listOperationsMSC):
            model = main_list.model()
            for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
                signal.connect(self.lists_changed)
        self.listOperationsMSC.model().modelReset.connect(self.operations_reloaded)
        self.ui.signal_activate_flighttrack1.connect(self.get_active)
        # The dock changes its items only with the lists' signals blocked, so itemChanged is always a check by the
        # user (#3334).
        self.list_flighttrack.itemChanged.connect(self.item_changed)
        # Connected once, they do nothing while logged out: connecting them at every login connected them again,
        # logout disconnected only some (#3339).
        self.ui.signal_activate_operation.connect(self.update_op_id)
        self.ui.signal_logout_mscolab.connect(self.logout)
        self.list_operation_track.itemClicked.connect(self.operation_clicked)
        self.list_operation_track.itemChanged.connect(self.operation_checked)
        self.cbSlectAll2.stateChanged.connect(self.select_all_operations)

        self.pushButton_color.clicked.connect(self.select_color)
        self.ui.signal_ft_vertices_color_change.connect(self.ft_vertices_color)
        self.dsbx_linewidth.valueChanged.connect(self.set_linewidth)
        self.hsTransparencyControl.valueChanged.connect(self.set_transparency)
        self.cbLineStyle.currentTextChanged.connect(self.set_linestyle)
        self.cbSlectAll1.stateChanged.connect(self.selectAll)
        self.ui.signal_login_mscolab.connect(self.login)

        self.colorPixmap.setPixmap(self.show_color_pixmap(self.color))

        self.list_flighttrack.itemClicked.connect(self.listFlighttrack_itemClicked)

        if self.mscolab_server_url is not None:
            self.connect_mscolab_server()

        if parent is not None:
            parent.viewCloses.connect(lambda: self.signal_parent_closes.emit())

        # Load flighttracks
        for index in range(self.listFlightTracks.count()):
            wp_model = self.listFlightTracks.item(index).flighttrack_model
            self.create_list_item(wp_model)

        self.activate_flighttrack()

    @QtCore.pyqtSlot()
    def logout(self):
        if self.operations is not None:
            self.operations.logout_mscolab()
            self.operations = None
            self.flighttrack_list = True
            self.operation_list = False
        # the main window activates a local flight track (#3373)
        self.active_op_id = None

    @QtCore.pyqtSlot(str, str)
    def login(self, url, token):
        self.mscolab_server_url = url
        self.token = token
        self.connect_mscolab_server()

    def connect_mscolab_server(self):
        if self.active_op_id is not None:
            self.deactivate_all_flighttracks()
        self.operations = MultipleFlightpathOperations(self, self.mscolab_server_url, self.token,
                                                       self.list_operation_track,
                                                       self.active_op_id,
                                                       self.listOperationsMSC, self.view)

    def operation_clicked(self):
        if self.operations is not None:
            self.operations.listOperations_itemClicked()

    def operation_checked(self):
        if self.operations is not None:
            self.operations.draw_inactive_operations()

    def select_all_operations(self, state):
        if self.operations is not None:
            self.operations.selectAll(state)

    def lists_changed(self):
        self._reconcile_timer.start()

    def operations_reloaded(self):
        if self.operations is not None:
            self.operations.unloadable.clear()

    def reconcile(self):
        """
        Lists the flight tracks and the operations of the main window's lists
        """
        self.reconcile_flight_tracks()
        if self.operations is not None:
            self.operations.reconcile()

    def update(self):
        for entry in self.dict_flighttrack.values():
            entry["patch"].update()

    def remove(self):
        for entry in self.dict_flighttrack.values():
            entry["patch"].remove()

    def item_changed(self):
        self.drawInactiveFlighttracks(self.list_flighttrack)

    def main_flight_tracks(self):
        return [self.listFlightTracks.item(row).flighttrack_model for row in range(self.listFlightTracks.count())]

    def reconcile_flight_tracks(self):
        main = self.main_flight_tracks()
        for row in reversed(range(self.list_flighttrack.count())):
            wp_model = self.list_flighttrack.item(row).flighttrack_model
            if wp_model in main:
                continue
            if self.dict_flighttrack[wp_model]["patch"] is not None:
                self.dict_flighttrack[wp_model]["patch"].remove()
            del self.dict_flighttrack[wp_model]
            self.flightpath_dict.pop(wp_model.name, None)
            # takeItem emits no itemChanged
            self.list_flighttrack.takeItem(row)
            self.update_flightpath_legend()
        added = [wp_model for wp_model in main if wp_model not in self.dict_flighttrack]
        for wp_model in added:
            self.create_list_item(wp_model)
        if added:
            # The operations aren't deactivated here: msui activates a new flight track, which reaches get_active,
            # or keeps the active operation.
            self.activate_flighttrack()

    @QtCore.pyqtSlot(tuple)
    def ft_vertices_color(self, color):
        self.color = color
        self.colorPixmap.setPixmap(self.show_color_pixmap(color))

        if self.flighttrack_list:
            self.dict_flighttrack[self.active_flight_track]["color"] = color
            item = self.flighttrack_item(self.active_flight_track)
            if item is not None:
                with QtCore.QSignalBlocker(self.list_flighttrack):
                    item.setIcon(self.show_color_icon(self.get_color(self.active_flight_track)))
            self.update_flightpath_legend()
        elif self.operation_list:
            self.operations.ft_color_update(color)

    @QtCore.pyqtSlot(int)
    def update_op_id(self, op_id):
        if self.operations is None:
            return
        # also activated by Enter or a new or unarchived operation, not only by a double-click
        self.deactivate_all_flighttracks()
        # the main list may have got it just now, before the dock compared
        self.operations.list_operation(op_id)
        self.operations.get_op_id(op_id)
        # the one that was active may be one the main list doesn't show
        self.lists_changed()

    @QtCore.pyqtSlot(ft.WaypointsTableModel)
    def get_active(self, active_flighttrack):
        self.update_last_flighttrack()
        self.active_flight_track = active_flighttrack
        # also activated by Enter or after the active operation went away, not only by a double-click
        if self.operations is not None:
            self.operations.deactivate_all_operations()
            # the one that was active may be one the main list doesn't show
            self.lists_changed()
        self.activate_flighttrack()

    def save_waypoint_model_data(self, wp_model, listWidget):
        wp_data = [(wp.lat, wp.lon, wp.flightlevel, wp.location, wp.comments) for wp in wp_model.all_waypoint_data()]
        if self.dict_flighttrack[wp_model] is None:
            self.create_list_item(wp_model)
        self.dict_flighttrack[wp_model]["wp_data"] = wp_data

    def normalize_rgb(self, rgb):
        return tuple(channel / 255 for channel in rgb)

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
        return self.normalize_rgb(selected_color)

    def create_list_item(self, wp_model):
        """
        PyQt5 method : Add items in list and add checkbox functionality
        """
        # Create new key in dict
        self.dict_flighttrack[wp_model] = {}
        self.dict_flighttrack[wp_model]["patch"] = None
        self.dict_flighttrack[wp_model]["color"] = self.get_random_color()
        self.dict_flighttrack[wp_model]["linewidth"] = 2.0
        self.dict_flighttrack[wp_model]["line_transparency"] = 1.0
        self.dict_flighttrack[wp_model]["line_style"] = "solid"
        self.dict_flighttrack[wp_model]["wp_data"] = []
        self.dict_flighttrack[wp_model]["checkState"] = False

        self.save_waypoint_model_data(wp_model, self.list_flighttrack)

        with QtCore.QSignalBlocker(self.list_flighttrack):
            listItem = msui_mainwindow.QFlightTrackListWidgetItem(wp_model, self.list_flighttrack)
            listItem.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            listItem.setCheckState(QtCore.Qt.Unchecked)
            # Show flighttrack color icon
            listItem.setIcon(self.show_color_icon(self.get_color(wp_model)))
        self.update_flightpath_legend()

        return listItem

    def selectAll(self, state):
        """
        Select/deselect local operations
        """
        with QtCore.QSignalBlocker(self.list_flighttrack):
            for i in range(self.list_flighttrack.count()):
                item = self.list_flighttrack.item(i)
                if self.active_flight_track is not None and item.flighttrack_model == self.active_flight_track:
                    item.setCheckState(QtCore.Qt.Checked)  # Ensure the active flight track remains checked
                else:
                    item.setCheckState(state)
        self.drawInactiveFlighttracks(self.list_flighttrack)

    def select_color(self):
        """
        Sets the color of selected flighttrack when Change Color is clicked.
        """
        # ToDO: Use color defined in options for initial color of active flight path.
        #  afterwards deactivate the color change button in options and it needs also
        #  the check mark for enabled, but can't be changed (disabled). At the moment
        #  the dockingwidget is closed the button and checkmark has to become activated again.

        if self.list_flighttrack.currentItem() is not None:
            if (hasattr(self.list_flighttrack.currentItem(), "checkState")) and (
                    self.list_flighttrack.currentItem().checkState() == QtCore.Qt.Checked):
                wp_model = self.list_flighttrack.currentItem().flighttrack_model
                if wp_model == self.active_flight_track:
                    self.error_dialog = QtWidgets.QErrorMessage()
                    self.error_dialog.showMessage('Use "options" to change color of an activated flighttrack.')
                else:
                    color_dialog = CustomColorDialog(self)
                    color_dialog.color_selected.connect(lambda color: self.apply_color(wp_model, color))
                    color_dialog.show()
            else:
                self.labelStatus.setText("Status: Check Mark the flighttrack to change its color.")
        elif self.list_operation_track.currentItem() is not None:
            self.operations.select_color()
        else:
            self.labelStatus.setText("Status: No flighttrack selected")

    def apply_color(self, wp_model, color):
        # The dialog isn't modal: the current item may have changed, or the flight track was closed or activated
        # meanwhile; the active one shows the colour of the options, as select_color says.
        if not color.isValid() or wp_model not in self.dict_flighttrack or wp_model is self.active_flight_track:
            return
        self.dict_flighttrack[wp_model]["color"] = color.getRgbF()
        with QtCore.QSignalBlocker(self.list_flighttrack):
            self.flighttrack_item(wp_model).setIcon(self.show_color_icon(self.get_color(wp_model)))
        if self.dict_flighttrack[wp_model]["patch"] is not None:
            self.dict_flighttrack[wp_model]["patch"].update(color=self.dict_flighttrack[wp_model]["color"])
        self.update_flightpath_legend()

    def flighttrack_item(self, wp_model):
        for index in range(self.list_flighttrack.count()):
            if self.list_flighttrack.item(index).flighttrack_model == wp_model:
                return self.list_flighttrack.item(index)
        return None

    def get_color(self, wp_model):
        """
        Returns color of respective flighttrack.
        """
        return self.dict_flighttrack[wp_model]["color"]

    def show_color_pixmap(self, clr):
        pixmap = QtGui.QPixmap(20, 10)
        pixmap.fill(QtGui.QColor(int(clr[0] * 255), int(clr[1] * 255), int(clr[2] * 255)))
        return pixmap

    def show_color_icon(self, clr):
        """
        Creating object of QPixmap for displaying icon inside the listWidget.
        """
        pixmap = self.show_color_pixmap(clr)
        return QtGui.QIcon(pixmap)

    def set_linewidth(self):
        """
        Change the line width of selected flighttrack.
        """
        if self.list_flighttrack.currentItem() is not None:
            if (hasattr(self.list_flighttrack.currentItem(), "checkState")) and (
                    self.list_flighttrack.currentItem().checkState() == QtCore.Qt.Checked):
                wp_model = self.list_flighttrack.currentItem().flighttrack_model
                if wp_model != self.active_flight_track:
                    if self.dict_flighttrack[wp_model]["linewidth"] != self.dsbx_linewidth.value():
                        self.dict_flighttrack[wp_model]["linewidth"] = self.dsbx_linewidth.value()
                        self.update_flighttrack_patch(wp_model)
                        self.change_linewidth = True
                        self.dsbx_linewidth.setValue(self.dict_flighttrack[wp_model]["linewidth"])
            else:
                item = self.list_flighttrack.currentItem()
                self.dsbx_linewidth.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
                self.labelStatus.setText("Status: Check Mark the flighttrack to change its line width.")
        elif self.list_operation_track.currentItem() is not None:
            self.operations.set_linewidth()
        else:
            self.labelStatus.setText("Status: No flighttrack selected")

    def set_transparency(self):
        """
        Change the line transparency of the selected flight track.
        """
        if self.list_flighttrack.currentItem() is not None:
            if (hasattr(self.list_flighttrack.currentItem(), "checkState")) and (
                    self.list_flighttrack.currentItem().checkState() == QtCore.Qt.Checked):
                wp_model = self.list_flighttrack.currentItem().flighttrack_model
                if wp_model != self.active_flight_track:
                    new_transparency = self.hsTransparencyControl.value() / 100.0
                    if self.dict_flighttrack[wp_model]["line_transparency"] != new_transparency:
                        self.dict_flighttrack[wp_model]["line_transparency"] = new_transparency
                        self.update_flighttrack_patch(wp_model)
                        self.change_line_transparency = True
                        self.hsTransparencyControl.setValue(
                            int(self.dict_flighttrack[wp_model]["line_transparency"] * 100))
            else:
                item = self.list_flighttrack.currentItem()
                self.hsTransparencyControl.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
                self.labelStatus.setText("Status: Check Mark the flighttrack to change its transparency.")
        elif self.list_operation_track.currentItem() is not None:
            self.operations.set_transparency()
        else:
            self.labelStatus.setText("Status: No flighttrack selected")

    def set_linestyle(self):
        """
        Change the line style of the selected flight track.
        """

        if self.list_flighttrack.currentItem() is not None:
            if (hasattr(self.list_flighttrack.currentItem(), "checkState")) and (
                    self.list_flighttrack.currentItem().checkState() == QtCore.Qt.Checked):
                wp_model = self.list_flighttrack.currentItem().flighttrack_model
                if wp_model != self.active_flight_track:
                    selected_style = self.cbLineStyle.currentText()
                    new_linestyle = self.line_styles.get(selected_style, '-')  # Default to 'solid'

                    if self.dict_flighttrack[wp_model]["line_style"] != new_linestyle:
                        self.dict_flighttrack[wp_model]["line_style"] = new_linestyle
                        self.update_flighttrack_patch(wp_model)
                        self.change_line_style = True
                        self.cbLineStyle.setCurrentText(self.dict_flighttrack[wp_model]["line_style"])
            else:
                item = self.list_flighttrack.currentItem()
                self.cbLineStyle.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
                self.labelStatus.setText("Status: Check Mark the flighttrack to change its line style.")
        elif self.list_operation_track.currentItem() is not None:
            self.operations.set_linestyle()
        else:
            self.labelStatus.setText("Status: No flighttrack selected")

    def update_flighttrack_patch(self, wp_model):
        """
        Update the flighttrack patch with the latest attributes.
        """
        if self.dict_flighttrack[wp_model]["patch"] is not None:
            self.dict_flighttrack[wp_model]["patch"].remove()
        self.dict_flighttrack[wp_model]["patch"] = MultipleFlightpath(
            self.view.map,
            self.dict_flighttrack[wp_model]["wp_data"],
            color=self.dict_flighttrack[wp_model]["color"],
            linewidth=self.dict_flighttrack[wp_model]["linewidth"],
            line_transparency=self.dict_flighttrack[wp_model]["line_transparency"],
            line_style=self.dict_flighttrack[wp_model]["line_style"]
        )
        self.update_flightpath_legend()

    def update_flightpath_legend(self):
        """
        Collects flight path data and updates the legend in the TopView.
        Only checked flight tracks will be included in the legend.
        Unchecked flight tracks will be removed from the flightpath_dict.
        """
        # Iterate over all items in the list_flighttrack
        for i in range(self.list_flighttrack.count()):
            listItem = self.list_flighttrack.item(i)
            wp_model = listItem.flighttrack_model

            # If the flight track is checked, add/update it in the dictionary
            if listItem.checkState() == QtCore.Qt.Checked:
                name = wp_model.name if hasattr(wp_model, 'name') else 'Unnamed flighttrack'
                color = self.dict_flighttrack[wp_model].get('color', '#000000')  # Default to black
                linestyle = self.dict_flighttrack[wp_model].get('line_style', '-')  # Default to solid line
                self.flightpath_dict[name] = (color, linestyle)
            # If the flight track is unchecked, ensure it is removed from the dictionary
            else:
                name = wp_model.name if hasattr(wp_model, 'name') else 'Unnamed flighttrack'
                if name in self.flightpath_dict:
                    del self.flightpath_dict[name]

        # Update the legend in the view with the filtered flightpath_dict
        self.view.update_flightpath_legend(self.flightpath_dict)

    def update_last_flighttrack(self):
        """
        Update waypoint model for most recently activated flighttrack in dict_flighttrack.
        """
        # not listed yet while the dock is being set up
        if self.active_flight_track in self.dict_flighttrack:
            self.save_waypoint_model_data(
                self.active_flight_track,
                self.list_flighttrack)  # Before activating new flighttrack, update waypoints of previous flighttrack

    def activate_flighttrack(self):
        """
        Activate the selected flighttrack and ensure its visual properties are correctly set.
        """
        font = QtGui.QFont()
        with QtCore.QSignalBlocker(self.list_flighttrack):
            for i in range(self.list_flighttrack.count()):
                listItem = self.list_flighttrack.item(i)
                wp_model = listItem.flighttrack_model

                if self.active_flight_track == wp_model:  # active flighttrack
                    listItem.setIcon(self.show_color_icon(self.color))
                    font.setBold(True)

                    # Ensure the patch is updated with the correct attributes
                    if self.dict_flighttrack[wp_model]["patch"] is not None:
                        self.dict_flighttrack[wp_model]["patch"].remove()

                    if listItem.checkState() == QtCore.Qt.Unchecked:
                        listItem.setCheckState(QtCore.Qt.Checked)
                    # make activated track uncheckable
                    listItem.setFlags(listItem.flags() & ~QtCore.Qt.ItemIsUserCheckable)
                else:
                    listItem.setIcon(self.show_color_icon(self.get_color(wp_model)))
                    font.setBold(False)
                    listItem.setFlags(listItem.flags() | QtCore.Qt.ItemIsUserCheckable)
                listItem.setFont(font)
        self.update_line_properties_state()
        self.drawInactiveFlighttracks(self.list_flighttrack)
        if self.operations is not None:
            self.operations.draw_inactive_operations()

    def update_line_properties_state(self):
        """
        Check if there is an active flight track selected. If there is an active flight track selected in the
        list widget, disable these UI elements else enable
        """
        if self.list_flighttrack.currentItem() is not None:
            wp_model = self.list_flighttrack.currentItem().flighttrack_model
            self.enable_disable_line_style_buttons(wp_model != self.active_flight_track)

    def enable_disable_line_style_buttons(self, enable):
        self.pushButton_color.setEnabled(enable)
        self.dsbx_linewidth.setEnabled(enable)
        self.hsTransparencyControl.setEnabled(enable)
        self.cbLineStyle.setEnabled(enable)
        if enable:
            self.labelStatus.setText("Status: ✔ flight track selected")
        else:
            self.labelStatus.setText(
                "Status: You can change line attributes of the active flighttrack through options only.")

    def drawInactiveFlighttracks(self, list_widget):
        """
        Draw inactive flighttracks
        """
        for entry in self.dict_flighttrack.values():
            if entry["patch"] is not None:
                entry["patch"].remove()

        for index in range(list_widget.count()):
            listItem = list_widget.item(index)
            if hasattr(list_widget.item(index), "checkState") and (
                    list_widget.item(index).checkState() == QtCore.Qt.Checked):
                if listItem.flighttrack_model != self.active_flight_track:
                    patch = MultipleFlightpath(self.view.map,
                                               self.dict_flighttrack[listItem.flighttrack_model][
                                                   "wp_data"],
                                               color=self.dict_flighttrack[listItem.flighttrack_model]["color"],
                                               linewidth=self.dict_flighttrack[listItem.flighttrack_model]["linewidth"],
                                               line_transparency=self.dict_flighttrack[listItem.flighttrack_model][
                                                   "line_transparency"],
                                               line_style=self.dict_flighttrack[listItem.flighttrack_model][
                                                   "line_style"])

                    self.dict_flighttrack[listItem.flighttrack_model]["patch"] = patch
                    self.dict_flighttrack[listItem.flighttrack_model]["checkState"] = True
            else:
                # pass
                self.dict_flighttrack[listItem.flighttrack_model]["checkState"] = False

        # Update the legend after drawing the flight tracks
        self.update_flightpath_legend()

    def deactivate_all_flighttracks(self):
        """
        Remove all flighttrack patches from topview canvas and make flighttracks userCheckable.
        """
        # it is drawn as an inactive flight track, with its latest changes
        self.update_last_flighttrack()
        self.set_listControl(True, False)
        with QtCore.QSignalBlocker(self.list_flighttrack):
            for index in range(self.list_flighttrack.count()):
                listItem = self.list_flighttrack.item(index)
                listItem.setFlags(listItem.flags() | QtCore.Qt.ItemIsUserCheckable)
                listItem.setIcon(self.show_color_icon(self.get_color(listItem.flighttrack_model)))

                if listItem.flighttrack_model == self.active_flight_track:
                    font = QtGui.QFont()
                    font.setBold(False)
                    listItem.setFont(font)

        self.active_flight_track = None

    def set_listControl(self, operation, flighttrack):
        self.operation_list = operation
        self.flighttrack_list = flighttrack

    def get_ft_vertices_color(self):
        return self.get_random_color()

    def listFlighttrack_itemClicked(self):
        """
        reflect the linewidth, transparency, line_style of the selected flight track
        and toggles the visibility of the groupBox.
        """
        if self.list_operation_track.currentItem() is not None:
            self.list_operation_track.setCurrentItem(None)

        if self.list_flighttrack.currentItem() is not None:
            wp_model = self.list_flighttrack.currentItem().flighttrack_model

            linewidth = self.dict_flighttrack[wp_model]["linewidth"]
            line_transparency = self.dict_flighttrack[wp_model]["line_transparency"]
            line_style = self.dict_flighttrack[wp_model]["line_style"]

            self.dsbx_linewidth.setValue(linewidth)
            self.hsTransparencyControl.setValue(int(line_transparency * 100))
            # Use the reverse dictionary to set the current text of the combo box
            if line_style in self.line_styles_reverse:
                self.cbLineStyle.setCurrentText(self.line_styles_reverse[line_style])
            else:
                self.cbLineStyle.setCurrentText("Solid")

            self.enable_disable_line_style_buttons(
                wp_model != self.active_flight_track and self.list_flighttrack.currentItem().
                checkState() == QtCore.Qt.Checked)
            # Update the legend
            self.update_flightpath_legend()


class MultipleFlightpathOperations:
    """
    This class provides the functions for plotting Multiple Flighttracks from mscolab server
    on the TopView canvas.
    """

    def __init__(self, parent, mscolab_server_url, token, list_operation_track, active_op_id, listOperationsMSC, view):
        # Variables related to Mscolab Operations
        self.parent = parent
        self.active_op_id = active_op_id
        self.mscolab_server_url = mscolab_server_url
        self.token = token
        self.view = view
        self.dict_operations = {}
        # operations the dock couldn't load: a request may block for MSCOLAB_timeout, the dock tries again with a
        # reload of the main list or an activation, not with every comparison
        self.unloadable = set()
        # how the user drew an operation the dock no longer lists, e.g. one the category filter hides, by op_id
        self.styling = {}
        self.list_operation_track = list_operation_track
        self.listOperationsMSC = listOperationsMSC

        self.reconcile()

    def reconcile(self):
        """
        Lists the operations of the main list: the user's active operations of the selected category. Every
        change of it (a reload, a new or revoked permission, a deletion, archiving, a category) reaches the dock
        this way, there is no signal per event.
        """
        listed = self.main_operations()
        active_listed = self.active_op_id in self.dict_operations
        for op_id in [self.list_operation_track.item(row).op_id for row in range(self.list_operation_track.count())]:
            # msui keeps an operation active that the category filter hides
            if op_id not in listed and op_id != self.active_op_id:
                self.remove_operation(op_id)
        for op_id, path in listed.items():
            if op_id in self.dict_operations:
                self.rename_operation(op_id, path)
            elif op_id not in self.unloadable:
                self.add_operation(op_id, path)
        # the active operation, if the dock couldn't load it when it was activated
        if not active_listed and self.active_op_id in self.dict_operations:
            self.activate_operation()

    def main_operations(self):
        main = self.listOperationsMSC
        return {main.item(row).op_id: main.item(row).operation_path for row in range(main.count())}

    def list_operation(self, op_id):
        """
        Lists the operation op_id of the main list, if the dock doesn't yet
        """
        path = self.main_operations().get(op_id)
        if op_id not in self.dict_operations and path is not None:
            self.add_operation(op_id, path)

    def rename_operation(self, op_id, path):
        item = self.operation_item(op_id)
        if item is not None and item.flighttrack_model.name != path:
            self.parent.flightpath_dict.pop(item.flighttrack_model.name, None)
            item.flighttrack_model.name = path
            with QtCore.QSignalBlocker(self.list_operation_track):
                item.setText(path)
            self.update_operation_legend()

    def request_wps_from_server(self, op_id):
        req = GetOperationByIdRequest(op_id=op_id)
        url = urljoin(self.mscolab_server_url, endpoints.GET_OPERATION_BY_ID)
        # called from slots: the dock keeps the waypoints it has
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

    def save_operation_data(self, op_id, wp_model):
        wp_data = [(wp.lat, wp.lon, wp.flightlevel, wp.location, wp.comments) for wp in wp_model.all_waypoint_data()]
        if self.dict_operations[op_id] is None:
            self.create_operation(op_id, wp_model)
        self.dict_operations[op_id]["wp_data"] = wp_data

    def create_operation(self, op_id, wp_model):
        """
        """
        self.dict_operations[op_id] = {}
        self.dict_operations[op_id]["patch"] = None
        self.dict_operations[op_id]["wp_data"] = None
        self.dict_operations[op_id]["linewidth"] = 2.0
        self.dict_operations[op_id]["line_transparency"] = 1.0
        self.dict_operations[op_id]["line_style"] = 'solid'
        self.dict_operations[op_id]["color"] = self.parent.get_ft_vertices_color()
        styling = self.styling.pop(op_id, {})
        checked = styling.pop("checked", False)
        self.dict_operations[op_id].update(styling)

        self.save_operation_data(op_id, wp_model)

        with QtCore.QSignalBlocker(self.list_operation_track):
            listItem = QMscolabOperationsListWidgetItem(wp_model, op_id, self.list_operation_track)
            listItem.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            listItem.setCheckState(QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
            # Show operations color icon
            listItem.setIcon(self.show_color_icon(self.get_color(op_id)))
        if checked:
            self.draw_inactive_operations()
        else:
            self.update_operation_legend()

        return listItem

    def activate_operation(self):
        """
        Activate Mscolab Operation
        """
        font = QtGui.QFont()
        with QtCore.QSignalBlocker(self.list_operation_track):
            for i in range(self.list_operation_track.count()):
                listItem = self.list_operation_track.item(i)
                if self.active_op_id == listItem.op_id:  # active operation
                    listItem.setIcon(self.show_color_icon(self.parent.color))
                    font.setBold(True)
                    if self.dict_operations[listItem.op_id]["patch"] is not None:
                        self.dict_operations[listItem.op_id]["patch"].remove()
                    if listItem.checkState() == QtCore.Qt.Unchecked:
                        listItem.setCheckState(QtCore.Qt.Checked)
                    # make activated track uncheckable
                    listItem.setFlags(listItem.flags() & ~QtCore.Qt.ItemIsUserCheckable)
                else:
                    listItem.setIcon(self.show_color_icon(self.get_color(listItem.op_id)))
                    font.setBold(False)
                    listItem.setFlags(listItem.flags() | QtCore.Qt.ItemIsUserCheckable)
                listItem.setFont(font)
        self.update_line_properties_state()
        self.draw_inactive_operations()
        # the local flight track that was active is drawn as an inactive one
        self.parent.drawInactiveFlighttracks(self.parent.list_flighttrack)

    def update_line_properties_state(self):
        """
        Check if there is an active flight track selected. If there is an active flight track selected in the
        list widget, disable these UI elements else enable
        """
        if self.list_operation_track.currentItem() is not None:
            op_id = self.list_operation_track.currentItem().op_id
            self.enable_disable_line_style_buttons(op_id != self.active_op_id)

    def enable_disable_line_style_buttons(self, enable):
        self.parent.pushButton_color.setEnabled(enable)
        self.parent.dsbx_linewidth.setEnabled(enable)
        self.parent.hsTransparencyControl.setEnabled(enable)
        self.parent.cbLineStyle.setEnabled(enable)
        if enable:
            self.parent.labelStatus.setText("Status: ✔ flight track selected")
        else:
            self.parent.labelStatus.setText(
                "Status: You can change line attributes of the active flighttrack through options only.")

    def save_last_used_operation(self, op_id):
        # None, or an operation whose waypoints the dock couldn't load
        if op_id in self.dict_operations:
            wp_model = self.load_wps_from_server(op_id)
            if wp_model is not None:
                self.save_operation_data(op_id, wp_model)

    def draw_inactive_operations(self):
        """
        Draw flighttracks of inactive operations.
        """
        for entry in self.dict_operations.values():
            if entry is not None:
                if entry["patch"] is not None:
                    entry["patch"].remove()

        for index in range(self.list_operation_track.count()):
            listItem = self.list_operation_track.item(index)
            if hasattr(listItem, "checkState") and (
                    listItem.checkState() == QtCore.Qt.Checked):
                if listItem.op_id != self.active_op_id:
                    patch = MultipleFlightpath(self.view.map,
                                               self.dict_operations[listItem.op_id][
                                                   "wp_data"],
                                               color=self.dict_operations[listItem.op_id]["color"],
                                               linewidth=self.dict_operations[listItem.op_id]["linewidth"],
                                               line_transparency=self.dict_operations[listItem.op_id][
                                                   "line_transparency"],
                                               line_style=self.dict_operations[listItem.op_id][
                                                   "line_style"])

                    self.dict_operations[listItem.op_id]["patch"] = patch
        self.update_operation_legend()

    def get_op_id(self, op_id):
        if self.active_op_id is not None:
            tmp = self.active_op_id
            self.save_last_used_operation(tmp)
        self.active_op_id = op_id
        self.activate_operation()

    def add_operation(self, op_id, path):
        wp_model = self.load_wps_from_server(op_id)
        if wp_model is None:
            self.unloadable.add(op_id)
            return
        self.unloadable.discard(op_id)
        wp_model.name = path
        self.create_operation(op_id, wp_model)

    def remove_operation(self, op_id):
        item = self.operation_item(op_id)
        if item is None:
            return
        if self.dict_operations[op_id]["patch"] is not None:
            self.dict_operations[op_id]["patch"].remove()
        styling = {key: self.dict_operations[op_id][key]
                   for key in ("color", "linewidth", "line_transparency", "line_style")}
        self.styling[op_id] = dict(styling, checked=item.checkState() == QtCore.Qt.Checked)
        del self.dict_operations[op_id]
        self.parent.flightpath_dict.pop(item.flighttrack_model.name, None)
        # takeItem emits no itemChanged
        self.list_operation_track.takeItem(self.list_operation_track.row(item))
        if op_id == self.active_op_id:
            self.active_op_id = None
        self.update_operation_legend()

    def deactivate_all_operations(self):
        """
        Removes all operations patches from topview canvas and make flighttracks userCheckable
        """
        # it is drawn as an inactive operation, with its latest changes
        self.save_last_used_operation(self.active_op_id)
        self.parent.set_listControl(False, True)
        with QtCore.QSignalBlocker(self.list_operation_track):
            for index in range(self.list_operation_track.count()):
                listItem = self.list_operation_track.item(index)
                listItem.setFlags(listItem.flags() | QtCore.Qt.ItemIsUserCheckable)
                listItem.setIcon(self.show_color_icon(self.get_color(listItem.op_id)))
                font = QtGui.QFont()
                font.setBold(False)
                listItem.setFont(font)
        self.active_op_id = None

    def selectAll(self, state):
        """
        select/deselect mscolab operations
        """
        with QtCore.QSignalBlocker(self.list_operation_track):
            for i in range(self.list_operation_track.count()):
                item = self.list_operation_track.item(i)
                if self.active_op_id is not None and item.op_id == self.active_op_id:
                    item.setCheckState(QtCore.Qt.Checked)  # Ensure the active flight track remains checked
                else:
                    item.setCheckState(state)
        self.draw_inactive_operations()

    def select_color(self):
        """
        Sets the color of selected operation when change Color is clicked.
        """
        if self.list_operation_track.currentItem() is not None:
            if (hasattr(self.list_operation_track.currentItem(), "checkState")) and (
                    self.list_operation_track.currentItem().checkState() == QtCore.Qt.Checked):
                op_id = self.list_operation_track.currentItem().op_id
                if self.list_operation_track.currentItem().op_id == self.active_op_id:
                    self.error_dialog = QtWidgets.QErrorMessage()
                    self.error_dialog.showMessage('Use "options" to change color of an activated operation.')
                else:
                    color_dialog = CustomColorDialog(self.parent)
                    color_dialog.color_selected.connect(lambda color: self.apply_color(op_id, color))
                    color_dialog.show()
            else:
                self.parent.labelStatus.setText("Status: Check Mark the flighttrack to change its color.")

    def apply_color(self, op_id, color):
        # The dialog isn't modal: the current item may have changed, the operation was removed or activated
        # meanwhile (the active one shows the colour of the options, as select_color says), or a logout emptied
        # these operations; the next login lists its own in the same list.
        if not color.isValid() or op_id not in self.dict_operations or op_id == self.active_op_id:
            return
        self.dict_operations[op_id]["color"] = color.getRgbF()
        with QtCore.QSignalBlocker(self.list_operation_track):
            self.operation_item(op_id).setIcon(self.show_color_icon(self.get_color(op_id)))
        if self.dict_operations[op_id]["patch"] is not None:
            self.dict_operations[op_id]["patch"].update(
                color=self.dict_operations[op_id]["color"],
                linewidth=self.dict_operations[op_id]["linewidth"])
        self.update_operation_legend()

    def operation_item(self, op_id):
        for index in range(self.list_operation_track.count()):
            if self.list_operation_track.item(index).op_id == op_id:
                return self.list_operation_track.item(index)
        return None

    def get_color(self, op_id):
        """
        Returns color of respective operation.
        """
        return self.dict_operations[op_id]["color"]

    def show_color_icon(self, clr):
        """
        """
        pixmap = self.parent.show_color_pixmap(clr)
        return QtGui.QIcon(pixmap)

    def ft_color_update(self, color):
        self.color = color
        # an operation whose waypoints the dock couldn't load
        if self.active_op_id not in self.dict_operations:
            return
        self.dict_operations[self.active_op_id]["color"] = color
        with QtCore.QSignalBlocker(self.list_operation_track):
            self.operation_item(self.active_op_id).setIcon(self.show_color_icon(self.get_color(self.active_op_id)))
        self.update_operation_legend()

    def logout_mscolab(self):
        for entry in self.dict_operations.values():
            if entry["patch"] is not None:
                entry["patch"].remove()
        # clear emits no itemChanged
        self.list_operation_track.clear()

        # Clears the flight tracks' legend entries too; the logout activates a local flight track, which rebuilds them
        self.parent.flightpath_dict.clear()

        # Uncheck the "Select All" checkbox, there is nothing to select
        with QtCore.QSignalBlocker(self.parent.cbSlectAll2):
            self.parent.cbSlectAll2.setChecked(False)
        self.parent.labelStatus.setText("Status: Select a flighttrack/operation")

        self.mscolab_server_url = None
        self.token = None
        self.dict_operations = {}

    def set_linewidth(self):
        """
        Change the line width of the selected operation track.
        """
        item = self.list_operation_track.currentItem()
        if hasattr(item, "checkState") and item.checkState() == QtCore.Qt.Checked:
            op_id = item.op_id
            if op_id != self.active_op_id:
                self.parent.groupBox.show()
                if self.dict_operations[op_id]["linewidth"] != self.parent.dsbx_linewidth.value():
                    self.dict_operations[op_id]["linewidth"] = self.parent.dsbx_linewidth.value()
                    self.update_flighttrack_patch(op_id)
                    self.parent.change_linewidth = True
                    self.parent.dsbx_linewidth.setValue(self.dict_operations[op_id]["linewidth"])
        else:
            self.parent.dsbx_linewidth.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
            self.parent.labelStatus.setText("Status: Check Mark the flighttrack to change its line width.")

    def set_transparency(self):
        """
        Change the line transparency of the selected operation track.
        """
        item = self.list_operation_track.currentItem()
        if hasattr(item, "checkState") and item.checkState() == QtCore.Qt.Checked:
            op_id = item.op_id
            if op_id != self.active_op_id:
                self.parent.groupBox.show()
                new_transparency = self.parent.hsTransparencyControl.value() / 100.0
                if self.dict_operations[op_id]["line_transparency"] != new_transparency:
                    self.dict_operations[op_id]["line_transparency"] = new_transparency
                    self.update_flighttrack_patch(op_id)
                    self.parent.change_line_transparency = True
                    self.parent.hsTransparencyControl.setValue(
                        int(self.dict_operations[op_id]["line_transparency"] * 100))
        else:
            self.parent.hsTransparencyControl.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
            self.parent.labelStatus.setText("Status: Check Mark the flighttrack to change its transparency.")

    def set_linestyle(self):
        """
        Change the line style of the selected operation track.
        """
        item = self.list_operation_track.currentItem()
        if hasattr(item, "checkState") and item.checkState() == QtCore.Qt.Checked:
            op_id = item.op_id
            if op_id != self.active_op_id:
                self.parent.groupBox.show()
            selected_style = self.parent.cbLineStyle.currentText()
            new_linestyle = self.parent.line_styles.get(selected_style, '-')  # Default to 'solid'

            if self.dict_operations[op_id]["line_style"] != new_linestyle:
                self.dict_operations[op_id]["line_style"] = new_linestyle
                self.update_flighttrack_patch(op_id)
                self.parent.change_line_style = True
                self.parent.cbLineStyle.setCurrentText(self.dict_operations[op_id]["line_style"])
        else:
            self.parent.cbLineStyle.setEnabled(item is not None and item.checkState() == QtCore.Qt.Checked)
            self.parent.labelStatus.setText("Status: Check Mark the flighttrack to change its line style.")

    def update_flighttrack_patch(self, op_id):
        """
        Update the flighttrack patch with the latest attributes.
        """
        if self.dict_operations[op_id]["patch"] is not None:
            self.dict_operations[op_id]["patch"].remove()
        self.dict_operations[op_id]["patch"] = MultipleFlightpath(
            self.view.map,
            self.dict_operations[op_id]["wp_data"],
            color=self.dict_operations[op_id]["color"],
            linewidth=self.dict_operations[op_id]["linewidth"],
            line_transparency=self.dict_operations[op_id]["line_transparency"],
            line_style=self.dict_operations[op_id]["line_style"]
        )
        self.update_operation_legend()

    def update_operation_legend(self):
        """
        Collects operation data and updates the legend in the TopView.
        Only checked operations will be included in the legend.
        Unchecked operations will be removed from the flightpath_dict.
        """
        # Iterate over all items in the list_operation_track
        for i in range(self.list_operation_track.count()):
            listItem = self.list_operation_track.item(i)

            # If the operation is checked, add/update it in the dictionary
            if listItem.checkState() == QtCore.Qt.Checked:
                wp_model = listItem.flighttrack_model
                name = wp_model.name if hasattr(wp_model, 'name') else 'Unnamed operation'
                op_id = listItem.op_id
                color = self.dict_operations[op_id].get('color', '#000000')  # Default to black
                linestyle = self.dict_operations[op_id].get('line_style', '-')  # Default to solid line
                self.parent.flightpath_dict[name] = (color, linestyle)
            # If the flight track is unchecked, ensure it is removed from the dictionary
            else:
                wp_model = listItem.flighttrack_model
                name = wp_model.name if hasattr(wp_model, 'name') else 'Unnamed flighttrack'
                if name in self.parent.flightpath_dict:
                    del self.parent.flightpath_dict[name]

        # Update the legend in the view with the filtered flightpath_dict
        self.view.update_flightpath_legend(self.parent.flightpath_dict)

    def listOperations_itemClicked(self):
        """
        reflect the linewidth, transparency, line_style of the selected flight track
        and toggles the visibility of the groupBox.
        """
        if self.parent.list_flighttrack.currentItem() is not None:
            self.parent.list_flighttrack.setCurrentItem(None)

        if self.list_operation_track.currentItem() is not None:
            op_id = self.list_operation_track.currentItem().op_id

            linewidth = self.dict_operations[op_id]["linewidth"]
            line_transparency = self.dict_operations[op_id]["line_transparency"]
            line_style = self.dict_operations[op_id]["line_style"]

            self.parent.dsbx_linewidth.setValue(linewidth)
            self.parent.hsTransparencyControl.setValue(int(line_transparency * 100))
            # Use the reverse dictionary to set the current text of the combo box
            if line_style in self.parent.line_styles_reverse:
                self.parent.cbLineStyle.setCurrentText(self.parent.line_styles_reverse[line_style])
            else:
                self.parent.cbLineStyle.setCurrentText("Solid")

            self.enable_disable_line_style_buttons(op_id != self.active_op_id and self.list_operation_track.
                                                   currentItem().checkState() == QtCore.Qt.Checked)
            self.update_operation_legend()
