# -*- coding: utf-8 -*-
"""

    _tests._test_msui.test_multiple_flightpath_dockwidget
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Tesst for the MultipleFlightpathControlWidget

    This file is part of MSS.

    :copyright: Copyright 2023 Reimar Bauer
    :copyright: Copyright 2023-2026 by the MSS team, see AUTHORS.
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
import pytest
from PyQt5 import QtWidgets, QtCore, QtGui, QtTest
from unittest import mock

from mslib.msui import msui
import mslib.msui.topview as tv
import mslib.msui.multiple_flightpath_dockwidget as mf


@pytest.fixture
def main_window(qtbot):
    """
    Set-up for the docking widget
    """
    # Start a MSUI window
    window = msui.MSUIMainWindow()
    window.show()
    qtbot.wait_exposed(window)

    # Create two flight tracks
    window.actionNewFlightTrack.trigger()
    window.actionNewFlightTrack.trigger()

    # Open a Top View window
    window.actionTopView.trigger()
    topview_window = window.listViews.currentItem().window

    # Switch to the Multiple Flightpath Widget
    topview_window.cbTools.setCurrentIndex(6)

    # Get a reference to the created MultipleFlightpathControlWidget
    multiple_flightpath_widget = topview_window.docks[tv.MULTIPLEFLIGHTPATH].widget()

    yield window, multiple_flightpath_widget

    window.hide()


def test_initialization(main_window):
    """
    test for conforming docking widget has initialized
    """
    _, multiple_flightpath_widget = main_window

    # Ensure the MultipleFlightpathControlWidget is correctly initialized
    assert multiple_flightpath_widget is not None
    assert multiple_flightpath_widget.color == (0, 0, 1, 1)


def test_setColour(main_window):
    """
    test for the filghttrack colour
    """
    main_window, multiple_flightpath_widget = main_window
    color_button = multiple_flightpath_widget.pushButton_color

    # Activate the first flight track
    activate_flight_track_at_index(main_window, 0)

    # Click on the second flight track in the docking widget
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)

    # Simulate clicking the button to open the color dialog
    color_button.click()

    # Get a reference to the custom color dialog
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    assert color_dialog is not None

    # Select the first color
    color = QtGui.QColor(color_dialog.colors[0])
    color_dialog.color_buttons[0].click()

    # Verify that the flight track data structure was updated with the new color
    wp_model = multiple_flightpath_widget.list_flighttrack.currentItem().flighttrack_model
    applied_color_rgba = multiple_flightpath_widget.get_color(wp_model)

    # Convert the applied_color_rgba to a QColor object
    applied_color = QtGui.QColor.fromRgbF(*applied_color_rgba)

    assert applied_color == color


def test_set_linewidth(main_window):
    """
    test for the filghttrack line width
    """
    main_window, multiple_flightpath_widget = main_window

    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)

    # Ensure the current item is checked
    item = multiple_flightpath_widget.list_flighttrack.currentItem()
    item.setCheckState(QtCore.Qt.Checked)

    # mock update_flighttrack_patch method to check if it gets called
    with mock.patch.object(multiple_flightpath_widget, "update_flighttrack_patch") as mock_update_patch:
        # s.et the line width
        multiple_flightpath_widget.dsbx_linewidth.setValue(3.0)
        mock_update_patch.assert_called_once_with(item.flighttrack_model)

    # Verify the line width has been updated in dict_flighttrack
    wp_model = item.flighttrack_model
    assert multiple_flightpath_widget.dict_flighttrack[wp_model]["linewidth"] == 3.0
    assert multiple_flightpath_widget.change_linewidth is True


def test_set_transparency(main_window):
    """
    test for the filghttrack line transparency
    """
    main_window, multiple_flightpath_widget = main_window

    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)

    item = multiple_flightpath_widget.list_flighttrack.currentItem()
    item.setCheckState(QtCore.Qt.Checked)

    # Mock the update_flighttrack_patch method
    with mock.patch.object(multiple_flightpath_widget, "update_flighttrack_patch") as mock_update_patch:

        multiple_flightpath_widget.hsTransparencyControl.setValue(50)
        mock_update_patch.assert_called_once_with(item.flighttrack_model)

    # Verify the transparency has been updated in dict_flighttrack
    wp_model = item.flighttrack_model
    assert multiple_flightpath_widget.dict_flighttrack[wp_model]["line_transparency"] == (50 / 100)
    assert multiple_flightpath_widget.change_line_transparency is True


def test_set_linestyle(main_window):
    """
    test for the filghttrack line style
    """
    main_window, multiple_flightpath_widget = main_window

    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)

    item = multiple_flightpath_widget.list_flighttrack.currentItem()
    item.setCheckState(QtCore.Qt.Checked)

    # Mock the cbLineStyle setCurrentText and the update_flighttrack_patch method
    with mock.patch.object(multiple_flightpath_widget, "update_flighttrack_patch") as mock_update_patch:

        multiple_flightpath_widget.cbLineStyle.setCurrentText('Dashed')
        mock_update_patch.assert_called_once_with(item.flighttrack_model)

    # Verify the line style has been updated in dict_flighttrack
    wp_model = item.flighttrack_model
    expected_style = '--'
    assert multiple_flightpath_widget.dict_flighttrack[wp_model]["line_style"] == expected_style
    assert multiple_flightpath_widget.change_line_style is True
    mock_update_patch.assert_called_once_with(wp_model)


def test_selectAll(main_window):
    """
    Test the selectAll method by interacting with the UI directly.
    """
    main_window, multiple_flightpath_widget = main_window

    # Activate the first flight track
    activate_flight_track_at_index(main_window, 0)

    # Retrieve the index of the active flight track
    active_item = main_window.listFlightTracks.currentItem()
    active_index = main_window.listFlightTracks.row(active_item)

    # Check the "Select All" checkbox
    select_all_checkbox = multiple_flightpath_widget.cbSlectAll1
    select_all_checkbox.setCheckState(QtCore.Qt.Checked)

    # Verify that all items in the list are checked
    for i in range(multiple_flightpath_widget.list_flighttrack.count()):
        item = multiple_flightpath_widget.list_flighttrack.item(i)
        assert item.checkState() == QtCore.Qt.Checked

    # Uncheck the "Select All" checkbox
    select_all_checkbox.setCheckState(QtCore.Qt.Unchecked)

    # Verify that all items except the active one are unchecked
    for i in range(multiple_flightpath_widget.list_flighttrack.count()):
        item = multiple_flightpath_widget.list_flighttrack.item(i)
        if i == active_index:
            assert item.checkState() == QtCore.Qt.Checked  # Active item should remain checked
        else:
            assert item.checkState() == QtCore.Qt.Unchecked


def test_random_custom_color_selection(main_window):
    """
    Test that a random custom color is selected automatically each time
    and ensure that it is different from the previous selections.
    """
    _, multiple_flightpath_widget = main_window

    # Select random colors multiple times
    selected_colors = set()
    for _ in range(10):  # Test with 10 random selections
        color = multiple_flightpath_widget.get_random_color()
        normalized_color = tuple(int(c * 255) for c in color)
        assert normalized_color not in selected_colors, "Duplicate color selected!"
        selected_colors.add(normalized_color)

    # Check that all selected colors are from the custom_colors list
    for color in selected_colors:
        assert color in multiple_flightpath_widget.custom_colors


def test_update_flightpath_legend(main_window):
    """
    Test update_flightpath_legend to ensure only checked flight tracks
    are included in the legend with correct name, color, and style.
    """
    main_window, multiple_flightpath_widget = main_window

    # Activate the first flight track
    activate_flight_track_at_index(main_window, 0)

    # Set the first flight track as checked and the second as unchecked
    first_item = multiple_flightpath_widget.list_flighttrack.item(0)
    second_item = multiple_flightpath_widget.list_flighttrack.item(1)
    first_item.setCheckState(QtCore.Qt.Checked)
    second_item.setCheckState(QtCore.Qt.Unchecked)

    # Define color and style for the first flight track
    multiple_flightpath_widget.dict_flighttrack[first_item.flighttrack_model] = {
        "color": "#FF0000",
        "line_style": "--"
    }

    # Calling the method
    multiple_flightpath_widget.update_flightpath_legend()

    # Verify that only the checked flight track is included in the legend
    assert first_item.flighttrack_model.name in multiple_flightpath_widget.flightpath_dict
    assert second_item.flighttrack_model.name not in multiple_flightpath_widget.flightpath_dict

    # Verify that the color and style in the legend match the first flight track
    legend_color, legend_style = multiple_flightpath_widget.flightpath_dict[first_item.flighttrack_model.name]
    assert legend_color == "#FF0000"
    assert legend_style == "--"


def activate_flight_track_at_index(main_window, index):
    # The main window must be on top
    main_window.activateWindow()
    # get the item by its index
    item = main_window.listFlightTracks.item(index)
    point = main_window.listFlightTracks.visualItemRect(item).center()
    QtTest.QTest.mouseClick(main_window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)
    QtTest.QTest.mouseDClick(main_window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)


def click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, index):
    # Activating the dock_widget window
    multiple_flightpath_widget.activateWindow()
    # Get the item by its index
    item = multiple_flightpath_widget.list_flighttrack.item(index)
    multiple_flightpath_widget.list_flighttrack.setCurrentItem(item)
    # Simulate selection of the flight track by single clicking the item
    point = multiple_flightpath_widget.list_flighttrack.visualItemRect(item).center()
    QtTest.QTest.mouseClick(multiple_flightpath_widget.list_flighttrack.viewport(), QtCore.Qt.LeftButton, pos=point)


def count_flight_track_draws():
    draw = mf.MultipleFlightpathControlWidget.drawInactiveFlighttracks
    return mock.patch.object(mf.MultipleFlightpathControlWidget, "drawInactiveFlighttracks", autospec=True,
                             side_effect=draw)


def item_colour(item):
    return item.icon().pixmap(20, 10).toImage().pixelColor(5, 5)


def close_flight_track_at_index(main_window, index):
    main_window.listFlightTracks.setCurrentRow(index)
    main_window.listFlightTracks.currentItem().flighttrack_model.modified = True
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        main_window.actionCloseSelectedFlightTrack.trigger()


def test_a_new_flight_track_is_listed_by_the_gui_thread(main_window, qtbot):
    """
    A new flight track was listed and drawn by a worker thread: Qt widgets and matplotlib must only be used from
    the GUI thread, and the dock's signal blocking would race with the GUI thread's
    """
    main_window, multiple_flightpath_widget = main_window
    create = mf.MultipleFlightpathControlWidget.create_list_item
    threads = []

    def record(self, wp_model):
        threads.append(QtCore.QThread.currentThread())
        return create(self, wp_model)

    with mock.patch.object(mf.MultipleFlightpathControlWidget, "create_list_item", autospec=True,
                           side_effect=record):
        main_window.actionNewFlightTrack.trigger()
        qtbot.wait_until(lambda: multiple_flightpath_widget.list_flighttrack.count() == 3)
    assert threads == [QtWidgets.QApplication.instance().thread()]


def test_adding_a_flight_track_doesnt_swallow_the_next_check(main_window, qtbot):
    """
    The dock changes its flight track list with the signals blocked instead of flags: after a flight track was
    added and activated, each of the user's checks still draws, once
    """
    main_window, multiple_flightpath_widget = main_window
    main_window.actionNewFlightTrack.trigger()
    qtbot.wait_until(lambda: multiple_flightpath_widget.list_flighttrack.count() == 3)
    activate_flight_track_at_index(main_window, 0)
    with count_flight_track_draws() as drawn:
        for count, index in enumerate((1, 2), start=1):
            # a flight track that was active is checked already
            item = multiple_flightpath_widget.list_flighttrack.item(index)
            item.setCheckState(QtCore.Qt.Unchecked if item.checkState() == QtCore.Qt.Checked else QtCore.Qt.Checked)
            assert drawn.call_count == count


def test_select_all_draws_once(main_window, qtbot):
    """'Select all' drew the flight tracks once per item"""
    main_window, multiple_flightpath_widget = main_window
    main_window.actionNewFlightTrack.trigger()
    qtbot.wait_until(lambda: multiple_flightpath_widget.list_flighttrack.count() == 3)
    activate_flight_track_at_index(main_window, 0)
    with count_flight_track_draws() as drawn:
        multiple_flightpath_widget.cbSlectAll1.setCheckState(QtCore.Qt.Checked)
    assert drawn.call_count == 1
    assert all(multiple_flightpath_widget.list_flighttrack.item(i).checkState() == QtCore.Qt.Checked
               for i in range(multiple_flightpath_widget.list_flighttrack.count()))


@pytest.mark.parametrize("current", ["other", "none"])
def test_colour_goes_to_the_flight_track_it_was_chosen_for(main_window, current):
    """
    The colour dialog isn't modal: the colour went to the item current when it was chosen, or raised without one
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    flight_tracks = multiple_flightpath_widget.list_flighttrack
    chosen, other = flight_tracks.item(1), flight_tracks.item(0)
    chosen.setCheckState(QtCore.Qt.Checked)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    multiple_flightpath_widget.pushButton_color.click()
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    other_colour = item_colour(other)
    flight_tracks.setCurrentItem(other if current == "other" else None)
    color_dialog.color_buttons[0].click()
    colour = QtGui.QColor(color_dialog.colors[0])
    assert QtGui.QColor.fromRgbF(*multiple_flightpath_widget.get_color(chosen.flighttrack_model)) == colour
    assert item_colour(chosen) == colour
    assert item_colour(other) == other_colour


def test_colour_for_a_closed_flight_track_is_ignored(main_window):
    """The colour dialog stays open: a colour chosen after the flight track was closed went to another item"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    flight_tracks = multiple_flightpath_widget.list_flighttrack
    flight_tracks.item(1).setCheckState(QtCore.Qt.Checked)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    multiple_flightpath_widget.pushButton_color.click()
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    close_flight_track_at_index(main_window, 1)
    assert flight_tracks.count() == 1
    remaining_colour = item_colour(flight_tracks.item(0))
    flight_tracks.setCurrentRow(0)
    color_dialog.color_buttons[0].click()
    assert item_colour(flight_tracks.item(0)) == remaining_colour


def test_a_closed_flight_track_leaves_the_dock_and_the_legend(main_window):
    """A closed flight track that was drawn stayed in the dock's data and in the legend"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    closed = multiple_flightpath_widget.list_flighttrack.item(1).flighttrack_model
    multiple_flightpath_widget.list_flighttrack.item(1).setCheckState(QtCore.Qt.Checked)
    assert closed.name in multiple_flightpath_widget.flightpath_dict
    close_flight_track_at_index(main_window, 1)
    assert closed not in multiple_flightpath_widget.dict_flighttrack
    assert closed.name not in multiple_flightpath_widget.flightpath_dict


def test_legend_follows_the_colour_of_the_active_flight_track(main_window):
    """The active flight track's colour reached the legend only as a side effect of an unblocked itemChanged"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    active = multiple_flightpath_widget.list_flighttrack.item(0).flighttrack_model
    multiple_flightpath_widget.ui.signal_ft_vertices_color_change.emit((1.0, 0.0, 0.0, 1.0))
    assert multiple_flightpath_widget.flightpath_dict[active.name][0] == (1.0, 0.0, 0.0, 1.0)


def dock_and_main_flight_tracks(main_window, multiple_flightpath_widget):
    main = [main_window.listFlightTracks.item(i).flighttrack_model for i in range(main_window.listFlightTracks.count())]
    flight_tracks = multiple_flightpath_widget.list_flighttrack
    dock = [flight_tracks.item(i).flighttrack_model for i in range(flight_tracks.count())]
    return dock, main


@pytest.mark.parametrize("closed", ["new", "earlier"])
def test_a_flight_track_closed_before_the_dock_listed_it(main_window, qtbot, closed):
    """
    The dock lists a new flight track in a queued slot, it took the row from rowsInserted: when a flight track was
    closed before the slot ran, the dock raised, or listed another flight track
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    main_window.create_new_flight_track(activate=False)
    close_flight_track_at_index(main_window, main_window.listFlightTracks.count() - 1 if closed == "new" else 1)
    # the queued slots run in order: once a later flight track is listed, the dock has handled the earlier ones
    main_window.create_new_flight_track(activate=False)
    last = main_window.listFlightTracks.item(main_window.listFlightTracks.count() - 1).flighttrack_model
    qtbot.wait_until(lambda: last in multiple_flightpath_widget.dict_flighttrack)
    dock, main = dock_and_main_flight_tracks(main_window, multiple_flightpath_widget)
    assert dock == main
    assert set(multiple_flightpath_widget.dict_flighttrack) == set(main)


def test_colour_for_a_flight_track_activated_meanwhile_is_ignored(main_window):
    """
    The colour dialog stays open: a colour chosen after its flight track was activated went to the active item,
    which shows the colour of the options; the dock refuses to open the dialog for the active flight track
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    flight_tracks = multiple_flightpath_widget.list_flighttrack
    chosen = flight_tracks.item(1).flighttrack_model
    flight_tracks.item(1).setCheckState(QtCore.Qt.Checked)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    multiple_flightpath_widget.pushButton_color.click()
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    activate_flight_track_at_index(main_window, 1)
    assert multiple_flightpath_widget.active_flight_track is chosen
    item = multiple_flightpath_widget.flighttrack_item(chosen)
    colour, icon_colour = multiple_flightpath_widget.get_color(chosen), item_colour(item)
    assert icon_colour != QtGui.QColor(color_dialog.colors[0])
    color_dialog.color_buttons[0].click()
    assert multiple_flightpath_widget.get_color(chosen) == colour
    assert item_colour(item) == icon_colour
