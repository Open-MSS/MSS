"""
    msui.tutorials.tutorial_wms
    ~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to use the web map service section of Mission
    Support System and plan flighttracks accordingly.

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
from tutorials.utils import (start, msui_full_screen_and_open_first_view, create_tutorial_images,
                             find_and_click_picture, move_and_setup_layerchooser, get_region,
                             select_listelement, move_window, focus_msui_main_window)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()


def automate_wms():
    """
    This is the main automating script of the MSS web map service tutorial which will be recorded and saved
    to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)
    msui_full_screen_and_open_first_view()

    pag.sleep(1)
    # Changing map to "07 Europe (cyl)" (7 entries down from the default global).
    # Search full screen: right after opening with a fresh config the topview
    # geometry is not saved yet, so its region would be (0, 0, 0, 0).
    find_and_click_picture('topviewwindow-00-global-cyl.png',
                           'Map change dropdown could not be located on the screen')
    select_listelement(7)

    # The topview geometry is saved by now; read it for the region-scoped steps.
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    # Move the topview into the top-left corner so the layer chooser can sit to its
    # right with both fully visible. Re-read the region after the move (the view
    # re-saves its os_screen_region on moveEvent in tutorial_mode).
    tv = topview["os_screen_region"]
    if tv[2]:
        move_window(tv, 10 - tv[0], 30 - tv[1])
        pag.sleep(1)
        topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)
    # Locating Server Layer
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    # Drag the layer chooser to an absolute spot just right of the top-left topview
    # (its right edge is ~10 + width). drag_to lands the dialog deterministically.
    tv = topview["os_screen_region"]
    move_and_setup_layerchooser(tv, -171, -390, 0, 0, drag_to=(tv[0] + tv[2] + 600, 45))
    # The layer chooser now sits to the RIGHT of the topview, so widen the search
    # region out to the right screen edge (instead of extending it downward).
    screen_w = pag.size()[0]
    tvll_region = list(topview["os_screen_region"])
    tvll_region[2] = screen_w - tvll_region[0]

    # Selecting some layers in topview layerlist
    # lookup layer entry from the multilayering checkbox
    x, y = find_and_click_picture('multilayersdialog-multilayering.png',
                                  'Multilayering selection not found',
                                  region=tuple(tvll_region))
    pag.click()
    # Divergence and Geopotential
    pag.click(x, y + 70, interval=2)
    pag.sleep(1)
    # Relative Huminidity
    pag.click(x, y + 110, interval=2)
    pag.sleep(1)

    # let's create our helper images
    create_tutorial_images()

    # Filter layer
    find_and_click_picture('multilayersdialog-layer-filter.png',
                           'multilayers layer filter not found',
                           region=tuple(tvll_region), xoffset=150)
    pag.write('temperature', interval=0.25)
    pag.click(interval=2)
    pag.sleep(1)

    # let's create our helper images
    create_tutorial_images()
    # Clear the filter by clicking the red clear button (a white X in a red filled
    # circle) at the right end of the filter field. The circle is ~x660-673 in the
    # 708 px wide filter-row template; crop to it so the click lands on the circle,
    # on the filter line -- the previous crop (627-657) was the empty field to its
    # left, which matched ambiguously and clicked upward, closing the chooser.
    find_and_click_picture('multilayersdialog-temperature.png',
                           'multilayersdialog temperature not found',
                           bounding_box=(658, 2, 674, 18), region=tuple(tvll_region))

    # let's create our helper images
    create_tutorial_images()
    # star two layers
    xm, ym = find_and_click_picture('multilayersdialog-multilayering.png',
                                    'Multilayering selection not found',
                                    region=tuple(tvll_region))

    pag.click()

    # unstar Relative Huminidity
    pag.click(xm, ym + 110, interval=2)
    pag.sleep(1)

    # Filtering starred layers: click the star toggle at the far right of the filter
    # row (~x674-706 in the template), to the right of the red clear circle.
    x, y = find_and_click_picture('multilayersdialog-temperature.png',
                                  'multilayersdialog temperature not found',
                                  bounding_box=(675, 2, 707, 18), region=tuple(tvll_region))
    pag.sleep(2)
    # removing starred selection showing full list
    pag.click(x, y, interval=2)
    pag.sleep(1)

    # Load some data
    pag.click(xm + 200, ym + 70, interval=2)
    create_tutorial_images()
    pag.sleep(2)

    # Setting different levels and valid time
    region = get_region('topviewwindow-30-0-hpa.png', region=topview["os_screen_region"])
    find_and_click_picture('topviewwindow-30-0-hpa.png',
                           '30 hPa not found',
                           region=topview["os_screen_region"])
    for _ in range(5):
        select_listelement(1)
        pag.click()

    # changing level using the > and < right side
    a = region.left + region.width + 45
    b = region.top + region.height / 2

    for _ in range(3):
        pag.click(a, b)

    a = region.left + region.width + 20
    b = region.top + region.height / 2

    for _ in range(5):
        pag.click(a, b)

    region = get_region('topviewwindow-2012-10-17t12-00-00z.png',
                        region=topview["os_screen_region"])

    find_and_click_picture('topviewwindow-2012-10-17t12-00-00z.png',
                           '2012-10-17t12-00-00z not found',
                           region=topview["os_screen_region"], yoffset=30)

    for _ in range(2):
        select_listelement(1)
        pag.click()

    # changing valid time using the > and < right side
    a = region.left + region.width + 45
    b = region.top + region.height / 2

    for _ in range(3):
        pag.click(a, b)

    a = region.left + region.width + 20
    b = region.top + region.height / 2

    for _ in range(5):
        pag.click(a, b)

    # Auto-update feature of wms
    x, y = find_and_click_picture('topviewwindow-auto-update.png',
                                  'autoupdate not found',
                                  region=topview["os_screen_region"]
                                  )

    retx, rety = find_and_click_picture('topviewwindow-retrieve.png',
                                        'retrieve not found',
                                        region=topview["os_screen_region"])
    pag.click(retx, rety, interval=2)
    pag.sleep(3)
    pag.click(x, y, interval=2)
    pag.sleep(2)

    # Using and not using Cache
    find_and_click_picture('topviewwindow-use-cache.png',
                           'use cache not found',
                           region=topview["os_screen_region"])

    # select a layer
    pag.click(xm + 200, ym + 140, interval=2)
    pag.sleep(1)
    pag.click()

    # Clearing cache. The layers load slower
    find_and_click_picture('topviewwindow-clear-cache.png',
                           'Clear cache not found',
                           region=topview["os_screen_region"])
    pag.press(ENTER)
    # select a layer
    pag.click(xm + 200, ym + 110, interval=2)
    pag.sleep(1)
    pag.click()

    # transparent layer
    x, y = find_and_click_picture('topviewwindow-transparent.png',
                                  'Transparent not found',
                                  region=topview["os_screen_region"],
                                  )
    pag.click(retx, rety, interval=2)
    pag.sleep(1)
    pag.click(x, y, interval=2)
    pag.click(retx, rety, interval=2)
    pag.sleep(1)

    # Removing a Layer from the map
    x, y = find_and_click_picture('topviewwindow-remove.png',
                                  'remove not found',
                                  region=topview["os_screen_region"])

    pag.sleep(1)
    pag.click(x, y, interval=2)

    # Deleting All layers
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Server layer not found',
                           region=topview["os_screen_region"])

    find_and_click_picture('multilayersdialog-multilayering.png',
                           'multilayering not found',
                           xoffset=-16, yoffset=50)

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")

    # Close the application. The last "delete all layers" step leaves the layer
    # chooser open and focused, so close it first (Alt+F4) -- otherwise the app-close
    # Alt+F4 lands on the chooser instead of the main window.
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    # finish() clicks the Yes button by image match, which the close-confirmation box
    # can defeat when it renders empty (bug #3403). Instead raise the main window (a
    # view can cover its menu bar) and close it with Alt+F4: its "Do you want to close
    # the Mission Support System application?" box (Yes/No, default No) closes all open
    # views on Yes. Drive it by keyboard (Left -> Yes, Enter) with pauses so the
    # confirmation is visible in the recording.
    focus_msui_main_window()
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    # Move focus to Yes (default is No) and activate it with Space. Space fires the
    # focused button; Enter would fire the default (No) regardless of arrow focus.
    pag.press('left')
    pag.sleep(1)
    pag.press('space')
    pag.sleep(3)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=280,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_wms, duration=args.duration, dry_run=args.dry_run, mswms=True)
