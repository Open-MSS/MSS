"""
    msui.tutorials.tutorial_performancesettings
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to change the performance of flight track in table
    view such as managing fuel capacity, etc.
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
import os.path
import pyautogui as pag
import shutil
import sys
import tempfile

from tutorials.utils import (start, msui_full_screen_and_open_first_view,
                             create_tutorial_images, select_listelement, find_and_click_picture,
                             type_path, type_and_key, move_window, move_and_setup_layerchooser,
                             focus_msui_main_window, focus_window, window_exists)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()


def automate_performance():
    """
    This is the main automating script of the performance settings of table view tutorial which will be recorded and
    saved to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)

    # Performance file path
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ps_file_path = os.path.join(repo_root, 'docs', 'samples', 'config', 'msui',
                                'performance_simple.json.sample')
    dirpath = tempfile.mkdtemp()
    sample_path = os.path.join(dirpath, 'example.json')
    shutil.copy(ps_file_path, sample_path)

    # Open the Top View and load a WMS layer as a backdrop.
    msui_full_screen_and_open_first_view(view_cmd='h')

    # Switch the Top View to the "07 Europe (cyl)" map (this focuses it and saves its
    # geometry so the WMS layer load has a valid region) and move it to the top-left.
    find_and_click_picture('topviewwindow-00-global-cyl.png',
                           "Map change dropdown could not be located on the screen")
    select_listelement(7)
    pag.sleep(1)
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    tv = topview["os_screen_region"]
    if tv[2]:
        move_window(tv, 10 - tv[0], 30 - tv[1])
        pag.sleep(1)
        topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})

    # Load a WMS layer as a backdrop (needs the local mswms demo server, started via
    # start(mswms=True)).
    _load_wms_layer(topview)

    # Open the Table View below the topview (so both stay visible) BEFORE importing the
    # flight track. Do it here, right after the WMS layer (whose "Layer List" chooser was
    # just closed, so the foreground is free): focus_msui_main_window + Ctrl+T reliably
    # opens the table view in this simple state. Once the FTML import has raised the Top
    # View, Ctrl+T no longer reaches the main window on the isolated desktop (its z-order
    # is restored but not its keyboard focus), so the table view could not be opened then.
    focus_msui_main_window()
    pag.hotkey(CTRL, 't')
    pag.sleep(2)
    create_tutorial_images()
    tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    tvv = tableview["os_screen_region"]
    if tvv[2] and tvv[3]:
        move_window(tvv, 10 - tvv[0], 470 - tvv[1])
        pag.sleep(1)
    # Raise the topview back above the (maximized) main window so the WMS-layer map stays
    # visible above the table view (the table view's controls sit below it and come
    # forward again when clicked).
    focus_window('Top View', exact=False)
    pag.sleep(1)

    # Import a sample flight track via File -> Import Flight Track -> FTML. The open table
    # view and the topview map over the WMS layer both follow the active track, so both
    # update to the imported track. Raise the main window so its menu bar is in front,
    # open the File menu (leftmost, ~16,11), move to "Import Flight Track" (2nd File
    # entry) and open its submenu, pick "FTML" (2nd submenu entry, after "Import From
    # Selected"), then enter the file path in the native open dialog.
    ftml_path = os.path.join(repo_root, 'docs', 'samples', 'ftml', 'performance_sample.ftml')
    focus_msui_main_window()
    pag.sleep(1)
    pag.click(16, 11, duration=1)
    pag.sleep(1)
    select_listelement(2, key=None, sleep=1)
    pag.press('right')
    pag.sleep(1)
    select_listelement(1, sleep=2)
    pag.sleep(2)
    # Paste the path (no Enter yet). type_path sets the clipboard via clip.exe, which
    # briefly steals the foreground, so the dialog is not focused when an Enter fires
    # straight after -- the Enter then misses and the modal dialog stays open. Re-focus
    # the dialog and press Enter (activates the default "Open" button) until it closes.
    # window_exists only works on Windows (it is always False elsewhere), so on the
    # other platforms submit the path with the usual Enter right away.
    type_path(ftml_path, clear=True, key=None if sys.platform == 'win32' else ENTER)
    pag.sleep(2)
    for _ in range(8 if sys.platform == 'win32' else 0):
        if not window_exists('Import Flight Track'):
            break
        focus_window('Import Flight Track', exact=False, sleep=1)
        pag.press(ENTER)
        pag.sleep(2)
    pag.sleep(2)
    # The import raised the main window (for the File menu) above the table view. Bring
    # the table view back above the main window first, then raise the Top View on top:
    # the stack is then Top View -> table view -> main window, so the table view's
    # controls sit visible just below the Top View (and come forward when clicked). If
    # the table view stayed behind the main window its controls would be hidden and the
    # performance demo below could not find them.
    focus_window('Table View', exact=False)
    pag.sleep(1)
    focus_window('Top View', exact=False)
    pag.sleep(1)

    # Opening Performance Settings dockwidget
    find_and_click_picture('tableviewwindow-select-to-open-control.png',
                           'Select to open control not found')
    select_listelement(2)
    pag.press(ENTER)

    # updating tutorial images
    create_tutorial_images()

    # Exploring through the file system and loading the performance settings json file for a dummy aircraft.
    find_and_click_picture('tableviewwindow-select.png', 'Select button not found')
    type_path(sample_path, clear=True)

    # Changing the aircraft weight of the dummy aircraft
    find_and_click_picture('tableviewwindow-aircraft-weight-no-fuel-lb.png',
                           'Aircraft weight no fuel not found')
    x, y = pag.position()
    pag.click(x + 300, y, duration=2)
    type_and_key('48000')

    # update tutorial images
    create_tutorial_images()

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # Close the application. The topview was raised in front for the layout, so Alt+F4
    # would close it instead of the main window -- close the topview first. Closing a
    # Top View prompts "Do you want to close this Top View?" (Yes/No, default No), so
    # confirm it by keyboard (Left -> Yes, Space activates the focused Yes; Enter would
    # fire the default No). Then raise the main window and close it the same way (which
    # also closes the remaining table view).
    focus_window('Top View', exact=False)
    pag.sleep(1)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press('space')
    pag.sleep(2)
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
    # map (selecting a layer alone does not load it). Then close the chooser.
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    tv = topview["os_screen_region"]
    move_and_setup_layerchooser(tv, -171, -390, 0, 0, drag_to=(tv[0] + tv[2] + 600, 45))
    # Get capabilities is slow (~20 s, modal "retrieving wms capabilities" dialog);
    # wait for it to finish before retrieving.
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
    parser.add_argument("--duration", type=int, default=240,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_performance, duration=args.duration, dry_run=args.dry_run, mswms=True)
