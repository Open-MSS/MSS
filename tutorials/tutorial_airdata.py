"""
    msui.tutorials.tutorial_airdata
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of the Airports/Airspaces
    docking widget of the topview: airport types are selected from the pull down, the
    airports file is downloaded with Update/Download and the selection is drawn on the
    global map with Apply.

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
import pyautogui as pag
from PIL import Image
from tutorials.utils import (start, finish, msui_full_screen_and_open_first_view, create_tutorial_images,
                             select_listelement, find_and_click_picture, locate_center_on_screen,
                             click_picture_if_present, screen_scale)
from tutorials.utils.picture import picture
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()

# Entries of the airport type pull down, in the order of AirdataDockwidget.
AIRPORT_TYPES = ["small_airport", "medium_airport", "large_airport", "heliport", "balloonport",
                 "seaplane_base", "closed"]
# Rows of the CheckableComboBox popup are 20 px high (its Delegate.sizeHint).
POPUP_ROW_HEIGHT = 20

AIRPORTS_COMBO = 'topviewwindow-click-here-to-select-airports.png'
APPLY = 'topviewwindow-apply.png'
DOWNLOAD = 'topviewwindow-update-download.png'
DRAW_AIRPORTS = 'topviewwindow-draw-airports.png'
_COMBO_BOX = None


def automate_airdata():
    """
    Main automation of the airports/airspaces tutorial, recorded to a file with a
    date nomenclature and the .mp4 extension.
    """
    pag.sleep(5)
    msui_full_screen_and_open_first_view()
    pag.sleep(2)
    create_tutorial_images()

    # Open the Airports/Airspaces docking widget, the entry below "KML Overlay".
    find_and_click_picture('topviewwindow-select-to-open-control.png',
                           "'select to open control' pull down not found on the screen.")
    select_listelement(5)
    create_tutorial_images()

    # Large airports: select, download the airports file and draw them on the global map.
    _select_airport_types(["large_airport"])
    create_tutorial_images()
    _download_airports()
    _apply()
    _hover_airports(3)

    # Add the medium sized airports to the selection.
    _select_airport_types(["medium_airport"])
    _apply()
    _hover_airports(3)

    # Show only the heliports: unselect large and medium airports.
    _select_airport_types(["medium_airport", "large_airport", "heliport"])
    _apply()
    _hover_airports(2)

    # Seaplane bases instead of heliports.
    _select_airport_types(["heliport", "seaplane_base"])
    _apply()
    _hover_airports(2)

    # Hide the airports with "draw airports", then show them again.
    create_tutorial_images()
    find_and_click_picture(DRAW_AIRPORTS, "'draw airports' checkbox not found on the screen.")
    _apply()
    pag.sleep(2)
    # the checkbox image shows its check state, refresh it before the next click
    create_tutorial_images()
    find_and_click_picture(DRAW_AIRPORTS, "'draw airports' checkbox not found on the screen.")
    _apply()
    _hover_airports(2)

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # The topview and the main window.
    finish(close_widgets=2)


def _combo_box():
    """
    Screen box (left, top, width, height) of the airport type pull down.

    Its tutorial image shows the text of the empty selection, so it is located once,
    before the first selection; the docking widget does not move afterwards.
    """
    global _COMBO_BOX
    if _COMBO_BOX is None:
        x, y = locate_center_on_screen(picture(AIRPORTS_COMBO))
        with Image.open(picture(AIRPORTS_COMBO)) as img:
            width, height = img.size
        scale = screen_scale()
        width, height = width / scale, height / scale
        _COMBO_BOX = (x - width / 2, y - height / 2, width, height)
    return _COMBO_BOX


def _select_airport_types(types):
    """
    Toggle the given entries of the airport type pull down.

    The CheckableComboBox keeps its popup open while entries are clicked, a click on
    an entry toggles its check mark; Escape closes the popup.
    """
    left, top, width, height = _combo_box()
    pag.click(left + width / 2, top + height / 2, duration=1)
    pag.sleep(2)
    row = POPUP_ROW_HEIGHT  # logical pixels, as pyautogui
    for name in types:
        index = AIRPORT_TYPES.index(name)
        # The popup of an editable combo box opens right below it.
        pag.click(left + min(width / 2, 80), top + height + row * (index + 0.5) + 1, duration=1)
        pag.sleep(1)
    pag.sleep(1)
    pag.press('esc')
    pag.sleep(2)


def _download_airports():
    """
    Click Update/Download of the airports row and allow the download.

    Both rows have an "Update/Download" button with the same tutorial image name; the
    one of the airports sits directly right of the airport type pull down.
    """
    left, top, width, height = _combo_box()
    with Image.open(picture(DOWNLOAD)) as img:
        download_width = img.size[0] / screen_scale()
    pag.click(left + width + 6 + download_width / 2, top + height / 2, duration=2)
    pag.sleep(2)
    # "Allow download" question: move onto Yes and click it, Enter (the default
    # button) only if the image is not found.
    if not click_picture_if_present('messagebox-yes.png', retries=6, confidence=0.7):
        pag.press(ENTER)
    # ~13 MB from ourairports.com
    pag.sleep(15)


def _apply():
    # the image may show Apply with or without keyboard focus (blue frame)
    find_and_click_picture(APPLY, "'Apply' button not found on the screen.", confidence=0.8)
    pag.sleep(4)


def _hover_airports(count):
    """
    Move the mouse over some airports on the map, so their names show up.

    Airports are drawn as red dots; they are searched in a screenshot of the map
    area of the topview, spread over the map from west to east.
    """
    import numpy as np
    from scipy import ndimage
    region = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})["os_screen_region"]
    if not region[2] or not region[3]:
        return
    left, top, width, height = (int(value) for value in region)
    # Keep clear of the toolbar on top and the docking widget at the bottom.
    shot = pag.screenshot(region=(left, top + height // 8, width, height // 2))
    arr = np.asarray(shot.convert('RGB')).astype(int)
    mask = (arr[..., 0] >= 230) & (arr[..., 1] <= 40) & (arr[..., 2] <= 40)
    labels, found = ndimage.label(mask)
    if found == 0:
        return
    centres = ndimage.center_of_mass(mask, labels, range(1, found + 1))
    sizes = ndimage.sum(mask, labels, range(1, found + 1))
    dots = sorted((int(cx), int(cy)) for (cy, cx), size in zip(centres, sizes) if size >= 4)
    if not dots:
        return
    picks = [dots[int(i * (len(dots) - 1) / max(count - 1, 1))] for i in range(count)]
    scale = screen_scale()
    for cx, cy in picks:
        pag.moveTo(left + cx / scale, top + height // 8 + cy / scale, duration=2)
        pag.sleep(3)
    pag.move(0, -40, duration=1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=240,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_airdata, duration=args.duration, dry_run=args.dry_run)
