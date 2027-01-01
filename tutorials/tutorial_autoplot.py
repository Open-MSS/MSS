"""
    msui.tutorials.tutorial_autoplot
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of the Autoplot docking
    widget of the topview: a WMS layer and the flight tracks of MSColab operations
    with their map sections are added to the autoplot configuration, the configuration
    is saved to a file, the rows are removed and the configuration is loaded again.
    Finally the plots of all rows are downloaded for a range of valid times.

    This file is part of MSS.

    :copyright: Copyright 2026 by the MSS team, see AUTHORS.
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
import glob
import os
import shutil
import sys
import pyautogui as pag
from tutorials.utils import (start, msui_full_screen_and_open_first_view, create_tutorial_images,
                             select_listelement, find_and_click_picture, paste_text, type_path,
                             move_window, move_and_setup_layerchooser, focus_msui_main_window, focus_window,
                             click_picture_if_present, locate_center_on_screen, window_exists)
from tutorials.utils.picture import picture
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings
from mslib.msui.utils.constants import MSUI_CONFIG_PATH

CTRL, ENTER, WIN, ALT = platform_keys()

MSCOLAB_URL = 'http://localhost:8083/'
# a user of the seeded MSColab demo database (mslib/mscolab/seed.py), member of the
# operations "one" (creator), "three" (collaborator) and "four" (admin)
EMAIL = 'a@notexisting.org'
PASSWORD = 'a'
CONFIG_FILE = os.path.join(MSUI_CONFIG_PATH, 'autoplot_tutorial.json')
# distance of the first row of the autoplot trees below the centre of "Select Configuration File"
FIRST_ROW_OFFSET = 51
# distance of a time combobox below the centre of its label
COMBO_BELOW_LABEL = 32
# the tabs "Web Map Service (Top View)" and "Autoplot (Top View)" below the docking
# widgets, relative to the centre of "Download Plots"
WMS_TAB_OFFSET = (-619, 31)
AUTOPLOT_TAB_OFFSET = (-479, 31)
# position of "6 hours" in the "Time Interval" combobox, below its empty first entry; the
# demo data of the MSWMS have a valid time every 6 hours (mslib/mswms/seed.py)
INTERVAL_6_HOURS = 9
# mssautoplot saves the plots in the current directory, the repository when the tutorial
# runs; they are moved to the tutorial's config directory after the download
PLOTS_DIR = os.path.join(MSUI_CONFIG_PATH, 'autoplot_tutorial_plots')


def automate_autoplot():
    """
    Main automation of the autoplot tutorial, recorded to a file with a date
    nomenclature and the .mp4 extension.
    """
    pag.sleep(5)
    msui_full_screen_and_open_first_view(view_cmd=None)
    create_tutorial_images()
    _connect_and_login()
    create_tutorial_images()
    _activate_operation('msuimainwindow-one-creator.png')

    # Top View of the operation "one", moved to the top left.
    pag.hotkey(CTRL, 'h')
    pag.sleep(3)
    create_tutorial_images()
    find_and_click_picture('topviewwindow-00-global-cyl.png', "Map change dropdown not found on the screen.")
    pag.press('esc')
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    tv = topview["os_screen_region"]
    if tv[2]:
        move_window(tv, 10 - tv[0], 30 - tv[1])
        pag.sleep(1)
        topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})

    # Open the Autoplot docking widget, the last entry of "(select to open control)". It
    # is opened before the WMS layer is loaded: its lists of the start and end time take
    # the valid times of the layer when the layer is loaded.
    create_tutorial_images()
    find_and_click_picture('topviewwindow-select-to-open-control.png',
                           "'select to open control' pull down not found on the screen.")
    select_listelement(7)
    create_tutorial_images()
    # Autoplot and the Web Map Service docking widget share the dock area as tabs.
    _click_dock_tab(WMS_TAB_OFFSET)
    _load_wms_layer(topview)
    _click_dock_tab(AUTOPLOT_TAB_OFFSET)

    # Right tree: the WMS layer to plot; it is needed before a flight row can be added.
    _add_layer_row()
    # Left tree: the operation "one" with the global map section ...
    _add_flight_row()
    # ... and with the Europe map section.
    _change_map_section(7)
    _add_flight_row()
    # The operation "three" with the Europe map section.
    focus_msui_main_window()
    _activate_operation('msuimainwindow-three-collaborator.png')
    focus_window('Top View', exact=False)
    pag.sleep(2)
    _add_flight_row()

    # Store the configuration in a file.
    _save_configuration()
    # Remove all rows, then load the configuration again.
    _remove_rows(3, 1)
    _load_configuration()

    # Plots of every flight row for the valid times 12 UTC and 18 UTC.
    _select_time_range(start=1, end=2, interval=INTERVAL_6_HOURS)
    _download_plots()

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    _close_msui()


def _connect_and_login():
    find_and_click_picture('msuimainwindow-connect.png',
                           "Connect to Mscolab button not found on the screen.")
    create_tutorial_images()
    find_and_click_picture('mscolabconnectdialog-http-localhost-8083.png', 'Url not found')
    # Paste the URL (':' and '/' are mistyped by pyautogui on non-US layouts).
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    paste_text(MSCOLAB_URL)
    pag.press(ENTER)
    pag.sleep(2)
    # "Update Server List" question, only for a server not in the settings yet.
    click_picture_if_present('messagebox-yes.png', confidence=0.7)
    pag.sleep(1)
    # Email and password fields are right above the (still disabled) Login button.
    create_tutorial_images()
    x, y = locate_center_on_screen(picture('mscolabconnectdialog-login.png'), confidence=0.8)
    pag.click(x, y - 54, duration=1)
    pag.hotkey(CTRL, 'a')
    paste_text(EMAIL)
    pag.sleep(1)
    # the dialog may have filled in the password from the keyring already
    pag.click(x, y - 27, duration=1)
    pag.hotkey(CTRL, 'a')
    pag.typewrite(PASSWORD, interval=0.1)
    pag.sleep(1)
    pag.click(x, y, duration=1)
    pag.sleep(3)
    # "Update Credentials" question: store the email in the settings, autoplot
    # downloads take the login of the operations from there.
    click_picture_if_present('messagebox-yes.png', confidence=0.7)
    pag.sleep(2)


def _activate_operation(item_image):
    create_tutorial_images()
    x, y = find_and_click_picture(item_image, f'{item_image} not found in the operations list', confidence=0.9)
    pag.doubleClick(x, y, duration=1)
    pag.sleep(3)


def _load_wms_layer(topview):
    # Open the layer chooser of the WMS docking widget, get the capabilities of the
    # local MSWMS and retrieve the first layer, then close the chooser.
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    tv = topview["os_screen_region"]
    move_and_setup_layerchooser(tv, -171, -390, 0, 0, drag_to=(tv[0] + tv[2] + 600, 45))
    pag.sleep(30)
    create_tutorial_images()
    find_and_click_picture('topviewwindow-retrieve.png', 'Retrieve button not found',
                           region=topview["os_screen_region"])
    pag.sleep(5)
    create_tutorial_images()
    focus_window('Layer List', exact=False)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)


def _change_map_section(steps):
    create_tutorial_images()
    find_and_click_picture('topviewwindow-00-global-cyl.png', "Map change dropdown not found on the screen.")
    select_listelement(steps)
    pag.sleep(2)


def _add_layer_row():
    # The "Add" of the right tree is the second "Add" button; both have the same
    # image, so the right one is searched in the right half of the topview.
    region = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})["os_screen_region"]
    left, top, width, height = (int(value) for value in region)
    find_and_click_picture('topviewwindow-add.png', "'Add' button of the layers not found.",
                           region=(left + width // 2, top, width - width // 2, height), confidence=0.8)
    pag.sleep(2)


def _add_flight_row():
    region = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})["os_screen_region"]
    left, top, width, height = (int(value) for value in region)
    find_and_click_picture('topviewwindow-add.png', "'Add' button of the flights not found.",
                           region=(left, top, width // 2, height), confidence=0.8)
    pag.sleep(3)


def _remove_rows(flights, layers):
    """
    Remove rows: "Remove" acts on the selected row, so the first row of a tree is
    clicked before each "Remove". The trees start right below the "Select
    Configuration File" button; their first row is FIRST_ROW_OFFSET below its centre.
    Selecting a flight row shows its operation and map section in the topview, so the
    flight rows are removed while the layer row is still there.
    """
    region = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})["os_screen_region"]
    left, top, width, height = (int(value) for value in region)
    left_half = (left, top, width // 2, height)
    right_half = (left + width // 2, top, width - width // 2, height)
    create_tutorial_images()
    sx, sy = locate_center_on_screen(picture('topviewwindow-select-configuration-file.png'), confidence=0.8)
    row_y = sy + FIRST_ROW_OFFSET
    for _ in range(flights):
        pag.click(sx, row_y, duration=1)
        pag.sleep(3)
        find_and_click_picture('topviewwindow-remove.png', "'Remove' button of the flights not found.",
                               region=left_half, confidence=0.8)
        pag.sleep(2)
    # the layer tree is above its own "Add" button
    ax, _ = locate_center_on_screen(picture('topviewwindow-add.png'), region=right_half, confidence=0.8)
    for _ in range(layers):
        pag.click(ax, row_y, duration=1)
        pag.sleep(3)
        find_and_click_picture('topviewwindow-remove.png', "'Remove' button of the layers not found.",
                               region=right_half, confidence=0.8)
        pag.sleep(2)


def _save_configuration():
    create_tutorial_images()
    find_and_click_picture('topviewwindow-update-create-configuration-file.png',
                           "'Update/Create Configuration File' button not found.")
    pag.sleep(3)
    type_path(CONFIG_FILE, clear=True)
    pag.sleep(3)
    # "Configuration successfully saved."
    pag.press(ENTER)
    pag.sleep(2)


def _load_configuration():
    create_tutorial_images()
    find_and_click_picture('topviewwindow-select-configuration-file.png',
                           "'Select Configuration File' button not found.")
    pag.sleep(3)
    type_path(CONFIG_FILE, clear=True)
    pag.sleep(4)


def _click_dock_tab(offset):
    # "Download Plots" is found while the Autoplot tab is in front; when the Web Map
    # Service tab is, the position found before is used again.
    global _download_plots_position
    if _download_plots_position is None:
        _download_plots_position = locate_center_on_screen(picture('topviewwindow-download-plots.png'),
                                                           confidence=0.8)
    x, y = _download_plots_position
    pag.click(x + offset[0], y + offset[1], duration=1)
    pag.sleep(2)


_download_plots_position = None


def _select_in_combo_below(label_image, steps, region, editable=False):
    find_and_click_picture(label_image, f"{label_image} not found.", yoffset=COMBO_BELOW_LABEL,
                           region=region, confidence=0.8)
    pag.sleep(1)
    if editable:
        # a click into an editable combobox only places the cursor; Alt+Down opens its list
        pag.hotkey('alt', 'down')
        pag.sleep(1)
    select_listelement(steps, sleep=2)


def _select_time_range(start, end, interval):
    """
    Choose the start and the end time of the plots and the time step between them. The
    lists of the start and end time are the valid times of the WMS layer; their first
    entry is empty. "Start Time" and "End Time" are also columns of the layer tree in the
    right half, so their labels are searched in the left half.
    """
    region = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})["os_screen_region"]
    left, top, width, height = (int(value) for value in region)
    left_half = (left, top, width // 2, height)
    right_half = (left + width // 2, top, width - width // 2, height)
    create_tutorial_images()
    _select_in_combo_below('topviewwindow-start-time.png', start, left_half, editable=True)
    _select_in_combo_below('topviewwindow-end-time.png', end, left_half, editable=True)
    _select_in_combo_below('topviewwindow-time-interval.png', interval, right_half)


def _download_plots():
    before = set(glob.glob('*.png'))
    create_tutorial_images()
    find_and_click_picture('topviewwindow-download-plots.png', "'Download Plots' button not found.")
    # The progress dialog closes when all plots are saved, then the message box "SUCCESS"
    # ("Plots downloaded successfully.") or "FAILURE" shows up.
    if sys.platform == 'win32':
        for _ in range(90):
            # the title is e.g. "SUCCESS - MSUI"
            if window_exists('SUCCESS'):
                break
            if window_exists('FAILURE'):
                print("\nmssautoplot could not download the plots.")
                break
            pag.sleep(2)
    else:
        pag.sleep(60)
    pag.sleep(3)
    pag.press(ENTER)
    pag.sleep(2)
    os.makedirs(PLOTS_DIR, exist_ok=True)
    for filename in sorted(set(glob.glob('*.png')) - before):
        shutil.move(filename, os.path.join(PLOTS_DIR, filename))


def _close_msui():
    # Raise the main window, Alt+F4, move focus to Yes (Left) and activate it with
    # Space (Enter would fire the default No); this closes the views too.
    focus_msui_main_window()
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press('space')
    pag.sleep(3)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=420,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    # A plot takes about 15 s to download, and the progress dialog does not change meanwhile,
    # so the recording must not stop after the default 60 s without a change on the screen.
    start(target=automate_autoplot, duration=args.duration, dry_run=args.dry_run, mscolab=True, mswms=True,
          freeze_timeout=180)
