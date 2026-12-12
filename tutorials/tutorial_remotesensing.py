"""
    msui.tutorials.tutorial_remotesensing
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to work with remote sensing tool in topview.
    This file is part of MSS.

    :copyright: Copyright 2021 Hrithik Kumar Verma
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
import argparse
import sys
import pyautogui as pag

from tutorials.utils import (close_window, start, msui_full_screen_and_open_first_view,
                             create_tutorial_images, select_listelement, find_and_click_picture, zoom_in,
                             add_waypoints_to_topview, move_and_setup_layerchooser, move_window,
                             focus_msui_main_window, focus_window)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()


def automate_rs():
    """
    This is the main automating script of the MSS remote sensing tutorial which will be recorded and saved
    to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)

    msui_full_screen_and_open_first_view()

    # Switch to the "07 Europe (cyl)" map. Clicking the map dropdown focuses the
    # topview and saves its geometry, so os_screen_region below is valid -- read
    # straight after opening (with a fresh config) it would still be (0, 0, 0, 0),
    # which breaks every region-scoped find.
    find_and_click_picture('topviewwindow-00-global-cyl.png',
                           'Map change dropdown could not be located on the screen')
    select_listelement(7)
    pag.sleep(1)
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    # Move the topview to the top-left so the layer chooser can sit to its right.
    tv = topview["os_screen_region"]
    if tv[2]:
        move_window(tv, 10 - tv[0], 30 - tv[1])
        pag.sleep(1)
        topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    os_screen_region = topview["os_screen_region"]

    # Load a WMS layer as a backdrop for the remote sensing demo (needs the local
    # mswms demo server, started via start(mswms=True)).
    _load_wms_layer(topview)

    _open_remote_sensing_widget(os_screen_region)
    add_waypoints_to_topview(os_screen_region)
    _show_solar_angle(os_screen_region)

    azimuth_x, azimuth_y = _change_azimuth_angle(os_screen_region)
    _change_elevation_angle(os_screen_region)

    x, y = _draw_tangents_to_the_waypoints(os_screen_region)

    _change_tangent_distance(x, y)
    _rotate_the_tangent_by_different_angels(azimuth_x, azimuth_y, y, os_screen_region)

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")

    # Close the application (keyboard-driven, robust to the empty-render bug #3403):
    # raise the main window, Alt+F4, move focus to Yes (Left) and activate with Space
    # (Enter would fire the default No).
    focus_msui_main_window()
    # Alt+F4 does nothing on macOS; quit the application with Command+Q there.
    if sys.platform == 'darwin':
        pag.hotkey('command', 'q')
    else:
        pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press('space')
    pag.sleep(3)


def _load_wms_layer(topview):
    # Open the WMS layer chooser via the topview's Server/Layer button and select one
    # layer as a backdrop, then close the chooser so it does not cover the remote
    # sensing controls. Mirrors the wms tutorial's layer setup.
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    tv = topview["os_screen_region"]
    # Drag the chooser to just right of the top-left topview so both stay visible.
    move_and_setup_layerchooser(tv, -171, -390, 0, 0, drag_to=(tv[0] + tv[2] + 600, 45))
    # Get capabilities is slow (~20 s, shown by a modal "retrieving wms
    # capabilities" dialog); wait for it to finish and the layer list to populate
    # before selecting a layer, otherwise the click lands on the still-empty list.
    pag.sleep(30)
    create_tutorial_images()
    # The first layer (Divergence and Geopotential Height) is the active layer in the
    # WMS dock by default; retrieve it to actually display it on the map (GetMap).
    # Selecting/highlighting a layer alone does not load it.
    find_and_click_picture('topviewwindow-retrieve.png', 'Retrieve button not found',
                           region=topview["os_screen_region"])
    pag.sleep(5)
    create_tutorial_images()
    # Close the layer chooser (the "Layer List" window) so it does not cover the
    # remote sensing controls. Raise it first (the retrieve click moved focus to the
    # dock) so Alt+F4 lands on it.
    focus_window('Layer List', exact=False)
    close_window(confirm=False)
    pag.sleep(2)


def _open_remote_sensing_widget(os_screen_region):
    # Opening Remote Sensing dockwidget
    find_and_click_picture('topviewwindow-select-to-open-control.png',
                           'topview window selection of docking widgets not found',
                           region=os_screen_region)
    select_listelement(3)
    pag.press(ENTER)
    create_tutorial_images()


def _rotate_the_tangent_by_different_angels(azimuth_x, azimuth_y, y, os_screen_region):
    zoom_in('topviewwindow-zoom.png', "Zoom Button not found",
            move=(0, 150), dragRel=(230, 150), region=os_screen_region)
    # Rotating the tangent through various angles
    pag.click(azimuth_x, azimuth_y, duration=1)
    pag.sleep(1)
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    pag.typewrite('120', interval=0.5)
    pag.sleep(2)
    for _ in range(10):
        pag.press('down')
        pag.sleep(2)
    pag.sleep(1)
    pag.click(azimuth_x + 500, y, duration=1)
    pag.sleep(1)


def _change_tangent_distance(x, y):
    # Changing Kilometers of the tangent distance
    pag.click(x + 250, y, duration=1)
    pag.sleep(1)
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    pag.typewrite('20', interval=1)
    pag.press(ENTER)
    pag.sleep(1)


def _draw_tangents_to_the_waypoints(os_screen_region):
    # Drawing tangents to the waypoints and path
    find_and_click_picture('topviewwindow-draw-tangent-points.png',
                           'Draw tangent points not found',
                           region=os_screen_region)
    x, y = pag.position()
    # Open the tangent colour dialog (the colour button sits to the right of the checkbox)
    pag.click(x + 160, y, duration=1)
    pag.sleep(1)
    # Capture the CustomColorDialog swatches, then click the red swatch by image
    create_tutorial_images()
    pag.sleep(1)
    find_and_click_picture('colorselectdialog-red.png',
                           "Color 'red' not found in color dialog",
                           region=os_screen_region)
    pag.sleep(1)
    return x, y


def _change_elevation_angle(os_screen_region):
    # Changing elevation angles
    find_and_click_picture('topviewwindow-elevation.png',
                           'elevation not found',
                           region=os_screen_region)
    x, y = pag.position()
    pag.click(x + 70, y, duration=1)
    pag.sleep(2)
    pag.hotkey(CTRL, 'a')
    pag.sleep(2)
    pag.typewrite('-1', interval=1)
    pag.press(ENTER)
    pag.sleep(1)
    pag.click(duration=1)
    pag.hotkey(CTRL, 'a')
    pag.typewrite('-3', interval=1)
    pag.press(ENTER)
    pag.sleep(1)


def _change_azimuth_angle(os_screen_region):
    # Changing azimuth angles
    find_and_click_picture('topviewwindow-viewing-direction-azimuth.png',
                           'Viewing direction azimuth not found',
                           region=os_screen_region)
    x, y = pag.position()
    pag.click(x + 90, y, duration=1)
    pag.move(100, 100)
    azimuth_x, azimuth_y = pag.position()
    pag.sleep(2)
    pag.hotkey(CTRL, 'a')
    pag.sleep(2)
    pag.typewrite('45', interval=1)
    pag.press(ENTER)
    pag.sleep(1)
    pag.click(duration=1)
    pag.hotkey(CTRL, 'a')
    pag.typewrite('90', interval=1)
    pag.press(ENTER)
    pag.sleep(1)
    return azimuth_x, azimuth_y


def _show_solar_angle(os_screen_region):
    # Showing Solar Angle Colors
    x, y = find_and_click_picture('topviewwindow-show-angle-degree.png',
                                  'Show angle in degrees not found',
                                  region=os_screen_region)
    # moon, then venus (mercury is between them)
    for presses in (1, 2):
        pag.click(x + 150, y, duration=1)
        pag.press('down', presses=presses, interval=1)
        pag.sleep(1)
        pag.press(ENTER, interval=1)
        pag.sleep(2)
    for _ in range(3):
        pag.click(x + 300, y, duration=1)
        pag.press('down', interval=1)
        pag.sleep(1)
        pag.press(ENTER, interval=1)
        pag.sleep(2)
    pag.click(x + 300, y, duration=1)
    pag.press('up', presses=3, interval=1)
    pag.sleep(1)
    pag.press(ENTER, interval=1)
    pag.sleep(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=198,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_rs, duration=args.duration, dry_run=args.dry_run, mswms=True)
