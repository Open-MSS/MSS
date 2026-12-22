"""
    msui.tutorials.tutorial_satellitetrack
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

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
import os.path
import argparse
import pyautogui as pag
from tutorials.utils import (start, msui_full_screen_and_open_first_view,
                             create_tutorial_images, select_listelement, find_and_click_picture, type_path, zoom_in,
                             move_window, move_and_setup_layerchooser, focus_msui_main_window, focus_window)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings


CTRL, ENTER, WIN, ALT = platform_keys()
PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SATELLITE_PATH = os.path.join(PATH, 'docs/samples/satellite_tracks/satellite_predictor.txt')


def automate_st():
    """
    This is the main automating script of the MSS satellitetrack tutorial which will be recorded and saved
    to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)
    # Satellite Predictor file path
    msui_full_screen_and_open_first_view()
    pag.sleep(2)

    # Changing map to "07 Europe (cyl)" (7 entries down from the default global).
    # Clicking the map dropdown focuses the topview and saves its geometry, so the
    # WMS layer load below has a valid os_screen_region.
    find_and_click_picture('topviewwindow-00-global-cyl.png',
                           "Map change dropdown could not be located on the screen")
    select_listelement(7)
    pag.sleep(1)
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    # Move the topview to the top-left so the layer chooser can sit to its right.
    tv = topview["os_screen_region"]
    if tv[2]:
        move_window(tv, 10 - tv[0], 30 - tv[1])
        pag.sleep(1)
        topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})

    # Load a WMS layer as a backdrop for the satellite-track demo (needs the local
    # mswms demo server, started via start(mswms=True)).
    _load_wms_layer(topview)

    # update images
    create_tutorial_images()
    # Open the Satellite Tracks dockwidget.
    find_and_click_picture('topviewwindow-select-to-open-control.png',
                           'topview window selection of docking widgets not found')
    select_listelement(2)
    pag.press(ENTER)
    pag.sleep(2)

    # update images
    create_tutorial_images()

    # Todo find and use QLineEdit leFile instead of Load button
    # Loading the file
    find_and_click_picture('topviewwindow-load.png', 'Load button not found', xoffset=-150)
    type_path(SATELLITE_PATH, clear=True)
    find_and_click_picture('topviewwindow-load.png', 'Load button not found')

    # Switching between different date and time of satellite overpass.
    find_and_click_picture('topviewwindow-predicted-satellite-overpasses.png',
                           'Predicted satellite button not found', xoffset=200)
    x, y = pag.position()

    pag.click(x + 200, y, duration=1)
    for _ in range(10):
        pag.click(x + 200, y, duration=1)
        pag.sleep(1)
        pag.press('down')
        pag.sleep(1)
        pag.press(ENTER)
        pag.sleep(1)
    pag.click(x + 200, y, duration=1)
    pag.press('up', presses=3, interval=1)
    pag.press(ENTER)
    pag.sleep(1)

    # update images
    create_tutorial_images()

    # enable adding waypoints
    find_and_click_picture('topviewwindow-ins-wp.png',
                           'Clickable button/option not found.')

    # set waypoints
    pag.move(111, 153, duration=2)
    pag.click(interval=2)
    pag.sleep(1)
    pag.move(36, 82, duration=2)
    pag.click(interval=2)
    pag.sleep(1)

    # update images
    create_tutorial_images()
    pag.sleep(1)

    # Zooming into the map
    zoom_in('topviewwindow-zoom.png', 'Zoom button could not be located.',
            move=(260, 130), dragRel=(184, 135))

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # Close the application (keyboard-driven, robust to the empty-render bug #3403):
    # raise the main window, Alt+F4, move focus to Yes (Left) and activate with Space
    # (Enter would fire the default No).
    focus_msui_main_window()
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press('space')
    pag.sleep(3)


def _load_wms_layer(topview):
    # Open the WMS layer chooser via the topview's Server/Layer button, get
    # capabilities, and retrieve the default-active layer so it is displayed on the
    # map (selecting/highlighting a layer alone does not load it). Then close the
    # chooser. Mirrors the remotesensing tutorial's layer setup.
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    tv = topview["os_screen_region"]
    # Drag the chooser to just right of the top-left topview so both stay visible.
    move_and_setup_layerchooser(tv, -171, -390, 0, 0, drag_to=(tv[0] + tv[2] + 600, 45))
    # Get capabilities is slow (~20 s, shown by a modal "retrieving wms
    # capabilities" dialog); wait for it to finish before retrieving.
    pag.sleep(30)
    create_tutorial_images()
    find_and_click_picture('topviewwindow-retrieve.png', 'Retrieve button not found',
                           region=topview["os_screen_region"])
    pag.sleep(5)
    create_tutorial_images()
    # Close the layer chooser (raise it first, the retrieve click moved focus).
    focus_window('Layer List', exact=False)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=170,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_st, duration=args.duration, dry_run=args.dry_run, mswms=True)
