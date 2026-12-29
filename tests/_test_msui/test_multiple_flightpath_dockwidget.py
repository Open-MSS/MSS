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
from mslib.msui import flighttrack as ft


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


def dock_keys(multiple_flightpath_widget):
    return multiple_flightpath_widget.flight_tracks.keys()


def check(multiple_flightpath_widget, row, state=QtCore.Qt.Checked):
    tracks = multiple_flightpath_widget.flight_tracks
    assert tracks.flags(tracks.index(row, 0)) & QtCore.Qt.ItemIsUserCheckable
    tracks.setData(tracks.index(row, 0), state, QtCore.Qt.CheckStateRole)


def check_state(multiple_flightpath_widget, row):
    tracks = multiple_flightpath_widget.flight_tracks
    return tracks.data(tracks.index(row, 0), QtCore.Qt.CheckStateRole)


def current_key(multiple_flightpath_widget):
    return multiple_flightpath_widget.current_track()[1]


def style_of(multiple_flightpath_widget, wp_model):
    return multiple_flightpath_widget.flight_tracks.style(wp_model)


@pytest.mark.parametrize("change, value, expected", [
    ("dsbx_linewidth", 3.0, {"linewidth": 3.0}),
    ("hsTransparencyControl", 50, {"alpha": 0.5}),
    ("cbLineStyle", "Dashed", {"linestyle": "--"}),
])
def test_style_options(main_window, change, value, expected):
    """The style options change the line of the current flight track, if it is checked and not the active one"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    # it was active, it stays checked
    check(multiple_flightpath_widget, 1, QtCore.Qt.Unchecked)
    control = getattr(multiple_flightpath_widget, change)
    assert not control.isEnabled()
    check(multiple_flightpath_widget, 1)
    assert control.isEnabled()
    wp_model = current_key(multiple_flightpath_widget)
    patch = multiple_flightpath_widget.flight_tracks.patches[wp_model]
    if change == "cbLineStyle":
        control.setCurrentText(value)
    else:
        control.setValue(value)
    style = style_of(multiple_flightpath_widget, wp_model)
    assert {name: getattr(style, name) for name in expected} == expected
    line = patch.line
    assert (line.get_linewidth(), line.get_alpha(), line.get_linestyle()) == (
        style.linewidth, style.alpha, style.linestyle)


def test_style_options_for_the_active_flight_track(main_window):
    """The active flight track takes the style of the options"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 0)
    assert current_key(multiple_flightpath_widget) is multiple_flightpath_widget.flight_tracks.active
    assert not multiple_flightpath_widget.dsbx_linewidth.isEnabled()
    assert not multiple_flightpath_widget.pushButton_color.isEnabled()


def test_setColour(main_window):
    """
    test for the filghttrack colour
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    check(multiple_flightpath_widget, 1)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    multiple_flightpath_widget.pushButton_color.click()
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    assert color_dialog is not None

    color = QtGui.QColor(color_dialog.colors[0])
    color_dialog.color_buttons[0].click()

    wp_model = current_key(multiple_flightpath_widget)
    assert QtGui.QColor.fromRgbF(*style_of(multiple_flightpath_widget, wp_model).color) == color
    assert item_colour(multiple_flightpath_widget, 1) == color


def test_selectAll(main_window):
    """
    Test the selectAll method by interacting with the UI directly.
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    active_index = main_window.listFlightTracks.currentRow()

    select_all_checkbox = multiple_flightpath_widget.cbSlectAll1
    select_all_checkbox.setCheckState(QtCore.Qt.Checked)
    assert all(check_state(multiple_flightpath_widget, i) == QtCore.Qt.Checked for i in range(2))

    select_all_checkbox.setCheckState(QtCore.Qt.Unchecked)
    # all but the active one
    assert [check_state(multiple_flightpath_widget, i) for i in range(2)] == [
        QtCore.Qt.Checked if i == active_index else QtCore.Qt.Unchecked for i in range(2)]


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


def legend(multiple_flightpath_widget):
    return multiple_flightpath_widget.flight_tracks.legend() + multiple_flightpath_widget.operations.legend()


def test_legend_lists_the_checked_flight_tracks(main_window):
    """
    The legend lists the checked flight tracks, with their colour and style, and the active one in the colour of the
    options. Flight tracks of the same name have an entry each.
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    active, other = dock_keys(multiple_flightpath_widget)
    other.name = active.name
    main_window.listFlightTracks.item(1).setText(active.name)
    # it was active, it stays checked
    check(multiple_flightpath_widget, 1, QtCore.Qt.Unchecked)
    assert legend(multiple_flightpath_widget) == [(active.name, multiple_flightpath_widget.color, "-")]
    check(multiple_flightpath_widget, 1)
    multiple_flightpath_widget.flight_tracks.restyle(other, linestyle="--")
    style = style_of(multiple_flightpath_widget, other)
    assert legend(multiple_flightpath_widget) == [(active.name, multiple_flightpath_widget.color, "-"),
                                                  (active.name, style.color, "--")]
    shown = multiple_flightpath_widget.view.plotter.ax.get_legend()
    assert [text.get_text() for text in shown.get_texts()] == [active.name, active.name]


def activate_flight_track_at_index(main_window, index):
    # The main window must be on top
    main_window.activateWindow()
    # get the item by its index
    item = main_window.listFlightTracks.item(index)
    point = main_window.listFlightTracks.visualItemRect(item).center()
    QtTest.QTest.mouseClick(main_window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)
    QtTest.QTest.mouseDClick(main_window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)


def click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, index):
    list_view = multiple_flightpath_widget.list_flighttrack
    list_view.setCurrentIndex(list_view.model().index(index, 0))


def count_flight_track_draws():
    return mock.patch.object(mf, "MultipleFlightpath", wraps=mf.MultipleFlightpath)


def item_colour(multiple_flightpath_widget, row):
    tracks = multiple_flightpath_widget.flight_tracks
    icon = tracks.data(tracks.index(row, 0), QtCore.Qt.DecorationRole)
    return icon.pixmap(20, 10).toImage().pixelColor(5, 5)


def close_flight_track_at_index(main_window, index):
    main_window.listFlightTracks.setCurrentRow(index)
    main_window.listFlightTracks.currentItem().flighttrack_model.modified = True
    with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
        main_window.actionCloseSelectedFlightTrack.trigger()


def test_draws_once_per_check_of_the_user(main_window, qtbot):
    """
    The dock's own changes of its flight track list went through itemChanged like a check of the user, flags told
    them apart (#3334): after a flight track was added and activated, a check was swallowed; 'select all' drew once
    per item. A check of the user draws its flight track, once.
    """
    main_window, multiple_flightpath_widget = main_window
    main_window.actionNewFlightTrack.trigger()
    qtbot.wait_until(lambda: len(dock_keys(multiple_flightpath_widget)) == 3)
    activate_flight_track_at_index(main_window, 0)
    # the one that was active stays checked
    for row in (1, 2):
        check(multiple_flightpath_widget, row, QtCore.Qt.Unchecked)
    with count_flight_track_draws() as drawn:
        check(multiple_flightpath_widget, 1)
        assert drawn.call_count == 1
        check(multiple_flightpath_widget, 1, QtCore.Qt.Unchecked)
        assert drawn.call_count == 1
        multiple_flightpath_widget.cbSlectAll1.setCheckState(QtCore.Qt.Checked)
        assert drawn.call_count == 3
    assert all(check_state(multiple_flightpath_widget, i) == QtCore.Qt.Checked for i in range(3))
    assert set(multiple_flightpath_widget.flight_tracks.patches) == set(dock_keys(multiple_flightpath_widget)[1:])


def test_draws_the_flight_track_that_was_active_as_it_is(main_window):
    """The flight track that was active is drawn with the changes made while it was active"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    first = dock_keys(multiple_flightpath_widget)[0]
    first.insertRows(1, rows=1, waypoints=[ft.Waypoint(lat=10, lon=20, flightlevel=200)])
    activate_flight_track_at_index(main_window, 1)
    patch = multiple_flightpath_widget.flight_tracks.patches[first]
    assert patch.waypoints == [(wp.lat, wp.lon) for wp in first.all_waypoint_data()]
    assert (10, 20) in patch.waypoints


@pytest.mark.parametrize("meanwhile", ["another item is current", "closed", "activated"])
def test_colour_dialog_open_meanwhile(main_window, qtbot, meanwhile):
    """
    The colour dialog isn't modal. The colour went to the item current when it was chosen, raised without one, went
    to another item after the flight track was closed, and to a flight track activated meanwhile, which shows the
    colour of the options
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    flight_tracks = multiple_flightpath_widget.list_flighttrack
    check(multiple_flightpath_widget, 1)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    chosen = current_key(multiple_flightpath_widget)
    multiple_flightpath_widget.pushButton_color.click()
    color_dialog = multiple_flightpath_widget.findChild(QtWidgets.QDialog)
    if meanwhile == "another item is current":
        flight_tracks.setCurrentIndex(flight_tracks.model().index(0, 0))
    elif meanwhile == "closed":
        close_flight_track_at_index(main_window, 1)
        qtbot.wait_until(lambda: dock_keys(multiple_flightpath_widget) == [
            main_window.listFlightTracks.item(0).flighttrack_model])
        flight_tracks.setCurrentIndex(flight_tracks.model().index(0, 0))
    else:
        activate_flight_track_at_index(main_window, 1)
        assert multiple_flightpath_widget.flight_tracks.active is chosen

    def colours():
        tracks = multiple_flightpath_widget.flight_tracks
        return {key: (QtGui.QColor.fromRgbF(*tracks.colour(key)), item_colour(multiple_flightpath_widget, index.row()))
                for index, key in tracks.rows()}
    expected = colours()
    colour = QtGui.QColor(color_dialog.colors[0])
    if meanwhile == "another item is current":
        expected[chosen] = (colour, colour)
    color_dialog.color_buttons[0].click()
    assert colours() == expected


def test_legend_follows_the_colour_of_the_active_flight_track(main_window):
    """The active flight track's colour reached the legend only as a side effect of an unblocked itemChanged"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    active = dock_keys(multiple_flightpath_widget)[0]
    multiple_flightpath_widget.ui.signal_ft_vertices_color_change.emit((1.0, 0.0, 0.0, 1.0))
    assert legend(multiple_flightpath_widget)[0] == (active.name, (1.0, 0.0, 0.0, 1.0), "-")
    assert item_colour(multiple_flightpath_widget, 0) == QtGui.QColor.fromRgbF(1.0, 0.0, 0.0)


def main_flight_tracks(main_window):
    return [main_window.listFlightTracks.item(i).flighttrack_model for i in range(main_window.listFlightTracks.count())]


@pytest.mark.parametrize("closed", ["new", "earlier"])
def test_a_flight_track_closed_before_the_dock_listed_it(main_window, qtbot, closed):
    """
    The dock listed a new flight track in a queued slot, it took the row from rowsInserted: when a flight track was
    closed before the slot ran, the dock raised, or listed another flight track. A closed flight track that was
    drawn stayed in the dock's data and in the legend.
    """
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    # drawn, so it is in the legend
    check(multiple_flightpath_widget, 1)
    assert len(legend(multiple_flightpath_widget)) == 2
    main_window.create_new_flight_track(activate=False)
    close_flight_track_at_index(main_window, main_window.listFlightTracks.count() - 1 if closed == "new" else 1)
    main_window.create_new_flight_track(activate=False)
    tracks = multiple_flightpath_widget.flight_tracks
    qtbot.wait_until(lambda: dock_keys(multiple_flightpath_widget) == main_flight_tracks(main_window))
    # the dock looks at the main list once it changed, with a timer of 0 ms
    qtbot.wait_until(lambda: not tracks.refresh_pending())
    main = main_flight_tracks(main_window)
    assert set(tracks.styles) <= set(main)
    assert set(tracks.checked) <= set(main)
    assert set(tracks.patches) <= set(main)
    assert {name for name, _, _ in legend(multiple_flightpath_widget)} <= {wp_model.name for wp_model in main}


def test_a_renamed_flight_track(main_window, qtbot):
    """The dock shows the name of the main list, also in the legend"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    check(multiple_flightpath_widget, 1)
    renamed = dock_keys(multiple_flightpath_widget)[1]
    renamed.name = "renamed"
    main_window.listFlightTracks.item(1).setText("renamed")
    tracks = multiple_flightpath_widget.flight_tracks
    assert tracks.data(tracks.index(1, 0)) == "renamed"
    qtbot.wait_until(lambda: "renamed" in [name for name, _, _ in legend(multiple_flightpath_widget)])


def test_the_dock_does_not_change_the_main_list(main_window):
    """The dock shows the main list's items: it neither checks nor renames them"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    tracks = multiple_flightpath_widget.flight_tracks
    check(multiple_flightpath_widget, 1)
    assert not tracks.setData(tracks.index(1, 0), "renamed", QtCore.Qt.EditRole)
    item = main_window.listFlightTracks.item(1)
    assert item.text() == item.flighttrack_model.name != "renamed"
    assert item.data(QtCore.Qt.CheckStateRole) is None
    assert not tracks.flags(tracks.index(1, 0)) & QtCore.Qt.ItemIsEditable


def test_lines_follow_a_change_of_the_map(main_window, qtbot):
    """The dock drew its lines once, they stayed where they were on the old map after a change of the map section"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    drawn = dock_keys(multiple_flightpath_widget)[1]
    assert drawn in multiple_flightpath_widget.flight_tracks.patches
    view = multiple_flightpath_widget.view
    sections = multiple_flightpath_widget.ui.cbChangeMapSection
    with qtbot.waitSignal(view.redrawn, timeout=20000):
        sections.setCurrentIndex(1)
        sections.activated.emit(1)
    line = multiple_flightpath_widget.flight_tracks.patches[drawn].line
    lat, lon = zip(*mf.lat_lon(drawn))
    x, y = view.map.gcpoints_path(lon, lat)
    assert list(line.get_xdata()) == pytest.approx(list(x))
    assert list(line.get_ydata()) == pytest.approx(list(y))


def test_draws_the_canvas_once_for_all_lines(main_window, qtbot):
    """The dock drew the canvas for each line it drew or removed, twice per line after each change of the map"""
    main_window, multiple_flightpath_widget = main_window
    for _ in range(3):
        main_window.create_new_flight_track(activate=False)
    qtbot.wait_until(lambda: not multiple_flightpath_widget.flight_tracks.refresh_pending())
    select_all = multiple_flightpath_widget.cbSlectAll1
    for change in (lambda: select_all.setChecked(True), multiple_flightpath_widget.map_redrawn,
                   lambda: select_all.setChecked(False)):
        with mock.patch.object(multiple_flightpath_widget.view, "draw") as draw:
            change()
            qtbot.wait_until(lambda: draw.called)
        assert draw.call_count == 1


def test_typing_a_line_width(main_window):
    """The dock put the style back into its options after each change: '3.5' typed into the line width became 3.00"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    linewidth = multiple_flightpath_widget.dsbx_linewidth
    linewidth.lineEdit().selectAll()
    QtTest.QTest.keyClicks(linewidth, f"3{linewidth.locale().decimalPoint()}5")
    assert linewidth.value() == 3.5
    assert style_of(multiple_flightpath_widget, current_key(multiple_flightpath_widget)).linewidth == 3.5


def test_moving_the_transparency_slider(main_window):
    """The dock put int(0.29 * 100) == 28 back on the slider: it got stuck at 28 and 56"""
    main_window, multiple_flightpath_widget = main_window
    activate_flight_track_at_index(main_window, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    slider = multiple_flightpath_widget.hsTransparencyControl
    slider.setValue(28)
    QtTest.QTest.keyClick(slider, QtCore.Qt.Key_Right)
    assert slider.value() == 29
    assert style_of(multiple_flightpath_widget, current_key(multiple_flightpath_widget)).alpha == 0.29
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 0)
    click_on_flight_track_in_docking_widget_at_index(multiple_flightpath_widget, 1)
    assert slider.value() == 29
