"""
    msui.tutorials.tutorial_hexagoncontrol.py
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to create a hexagon flightrack with the waypoints.
    Placing a centre waypoint, how we can draw a perfect hexagon flight path around it with variable radius of
    hexagon and variable angle of first waypoint of the hexagon.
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
import pyautogui as pag

from tutorials.utils import (start, finish, msui_full_screen_and_open_first_view, create_tutorial_images, move_window,
                             select_listelement, find_and_click_picture, zoom_in, type_and_key, switch_window)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()


def automate_hexagoncontrol():
    """
    This is the main automating script of the MSS hexagon control of table view which will be recorded and saved
    to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    pag.sleep(5)
    msui_full_screen_and_open_first_view()

    # Keep the default "00 global (cyl)" map section: the hexagon control demo is
    # shown on the global map (do not switch to Europe).
    # Zooming into the map
    zoom_in('topviewwindow-zoom.png', 'Zoom button could not be located on the screen',
            move=(379, 205), dragRel=(70, 75))

    # Opening TableView
    pag.move(500, 0, duration=1)
    pag.click(duration=1)
    pag.sleep(1)
    pag.hotkey(CTRL, 't')
    pag.sleep(3)
    # update images, because tableview was opened
    create_tutorial_images()

    # show both open windows arranged on screen and open hexagon control widget
    _arrange_open_app_windows()
    tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    create_tutorial_images()

    # Entering Centre Latitude and Centre Longitude of Delhi around which hexagon will be drawn.
    # The numeric field images are named after the displayed value, which depends on the
    # locale's decimal separator (comma: 000-degn, dot: 0-00-degn); both names are tried.
    find_and_click_picture(('tableviewwindow-000-degn.png', 'tableviewwindow-0-00-degn.png'),
                           '0.00 degN not found',
                           region=tableview["os_screen_region"])
    type_and_key('28.57')
    find_and_click_picture(('tableviewwindow-000-dege.png', 'tableviewwindow-0-00-dege.png'),
                           '0.00 degE not found',
                           region=tableview["os_screen_region"])
    type_and_key('77.10')
    find_and_click_picture('tableviewwindow-add-hexagon.png',
                           "'Add Hexagon' button not found on the screen.",
                           region=tableview["os_screen_region"])

    # Changing the Radius of the hexagon
    find_and_click_picture(('tableviewwindow-20000-km.png', 'tableviewwindow-200-00-km.png'), '200 km not found',
                           region=tableview["os_screen_region"])
    type_and_key('500.00')
    create_tutorial_images()
    find_and_click_picture('tableviewwindow-remove-hexagon.png',
                           "'Remove Hexagon' button not found on the screen.",
                           region=tableview["os_screen_region"])
    pag.press(ENTER)
    find_and_click_picture('tableviewwindow-add-hexagon.png',
                           "'Add Hexagon' button not found on the screen.",
                           region=tableview["os_screen_region"])

    # Changing the angle of first point of the hexagon
    find_and_click_picture(('tableviewwindow-000-deg.png', 'tableviewwindow-0-00-deg.png'), '0.00 deg not found',
                           region=tableview["os_screen_region"])
    type_and_key('90.00')

    _remove_hexagon()
    _add_hexagon()

    create_tutorial_images()
    # Changing to a different angle of first point
    find_and_click_picture(('tableviewwindow-9000-deg.png', 'tableviewwindow-90-00-deg.png'), '90.00 deg not found',
                           region=tableview["os_screen_region"])
    type_and_key('120.00')

    _remove_hexagon()
    create_tutorial_images()
    _add_hexagon()

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    finish()


def _add_hexagon():
    # Clicking on the add hexagon button
    find_and_click_picture('tableviewwindow-add-hexagon.png',
                           "'Add Hexagon' button not found on the screen.")


def _remove_hexagon():
    # Clicking on the Remove Hexagon Button
    find_and_click_picture('tableviewwindow-remove-hexagon.png',
                           "'Remove Hexagon' button not found on the screen.")
    pag.press(ENTER)


def _arrange_open_app_windows():
    # Relocating Tableview by performing operations on table view. Move it down to
    # expose the main window above it, but keep it fully on screen -- bottom-align
    # it with a margin so its control dropdown and the Hexagon Control dock stay
    # visible. A fixed large drop pushed the bottom off a 1080-high screen, so the
    # dock (and the "select to open control" dropdown) could no longer be located.
    tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    tv = tableview["os_screen_region"]
    if tv[2] and tv[3]:
        screen_h = pag.size()[1]
        target_y = max(40, screen_h - tv[3] - 50)
        move_window(tv, 250, target_y - tv[1])
    tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    find_and_click_picture('tableviewwindow-select-to-open-control.png',
                           'select to open control not found',
                           region=tableview["os_screen_region"])
    select_listelement(1)

    pag.sleep(1)
    create_tutorial_images()

    switch_window(presses=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=170,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_hexagoncontrol, duration=args.duration, dry_run=args.dry_run)
