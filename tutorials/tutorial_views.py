"""
    msui.tutorials.tutorial_views
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to use the top view, side view, table view andq
    linear view section of Mission Support System in creating a operation and planning the flightrack.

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
                             select_listelement, find_and_click_picture, find_and_click_picture_retry,
                             type_and_key, move_window,
                             move_and_setup_layerchooser, show_other_widgets, add_waypoints_to_topview,
                             maximize_window, minimize_window, waypoint_screen_positions,
                             zoom_out_map, add_waypoint_via_tableview, focus_msui_main_window,
                             focus_window)
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.config import load_settings_qsettings

CTRL, ENTER, WIN, ALT = platform_keys()


def automate_views():
    """
    This is the main automating script of the MSS views tutorial which will cover all the views(topview, sideview,
    tableview, linear view) in demonstrating how to create an operation. This will be recorded and savedto a file having
    dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)

    msui_full_screen_and_open_first_view()

    # Use the "07 Europe (cyl)" map section for the whole demonstration
    # (7 entries down from the default global).
    find_and_click_picture('topviewwindow-00-global-cyl.png',
                           'Map change dropdown could not be located on the screen')
    select_listelement(7)

    pag.sleep(1)
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    # Move the topview to the right side of the screen, keeping it fully visible.
    # The window position persists across runs, so drag to an absolute target
    # computed from the current position rather than a fixed offset -- a fixed
    # offset accumulates run after run and eventually pushes it off the screen.
    tv = topview["os_screen_region"]
    screen_w = pag.size()[0]
    target_x = (screen_w - tv[2] - 10) if tv[2] else 960
    x_drag_rel = target_x - tv[0]
    y_drag_rel = -10
    move_window(tv, x_drag_rel, y_drag_rel)
    create_tutorial_images()
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    add_waypoints_to_topview(topview['os_screen_region'])
    # memorize last added point
    x1, y1 = pag.position()

    # Remove the two default waypoints (Nagpur and Delhi, in India). They lie
    # outside the European demo-data region, so they would leave the side view
    # cross-section half empty. They are not on the visible Europe map, so use a
    # full-screen table view to delete them by row, then minimize it again.
    # Open the table view via the main window's Views menu (entries: Top, Side,
    # Table, Linear -> Table View is the 3rd). The menu bar sits at the very top
    # of the screen, above the other windows; clicking it focuses the main window
    # and opens the menu (no keyboard-focus dependency, no template needed).
    pag.click(58, 11, duration=2)
    pag.sleep(1)
    select_listelement(3)
    pag.sleep(2)
    maximize_window()
    create_tutorial_images()
    _tab_remove_last_rows(2)
    # In the same table session, append a named waypoint (Kiruna): it is resolved
    # to its coordinates and added as the last row/waypoint of the flight track.
    # Kiruna at 67.8 deg N lies north of the Europe map, so it is added via the
    # table rather than a map click.
    add_waypoint_via_tableview(name='Kiruna')
    minimize_window()
    pag.sleep(1)

    # click on msui main again (the table view took the focus)
    pag.moveTo(x1, y1, duration=1)
    pag.move(150, -150, duration=1)
    pag.click(interval=2)
    pag.sleep(1)

    hotkey = CTRL, 'up'
    pag.hotkey(*hotkey)

    # open sideview
    pag.hotkey(CTRL, 'v')
    pag.sleep(1)
    create_tutorial_images()
    sideview = load_settings_qsettings('sideview', {"os_screen_region": (0, 0, 0, 0)})

    # Move the sideview to the left side of the screen so it is fully visible and
    # not covered by the topview (which sits on the right). Drag to an absolute
    # target computed from the current position so it does not drift over runs.
    sv = sideview["os_screen_region"]
    x_drag_rel = 10 - sv[0]
    y_drag_rel = 150 - sv[1]
    move_window(sv, x_drag_rel, y_drag_rel)

    pag.keyDown('altleft')
    # this selects the next window in the window manager on budgie and kde
    pag.press('tab')
    pag.keyUp('tab')
    pag.press('tab')
    pag.keyUp('tab')
    pag.keyUp('altleft')
    pag.sleep(1)
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)

    # Locating Server Layer
    find_and_click_picture('topviewwindow-server-layer.png',
                           'Topview Server Layer not found',
                           region=topview["os_screen_region"])
    create_tutorial_images()
    # Drag the layer chooser down only far enough to clear the topview while keeping
    # the whole layer list on screen. A larger drag (was 675) pushed the list off
    # the bottom so only the first entry showed and the layer clicks below the
    # Multilayering checkbox (y+70 / y+110) landed off-screen.
    move_and_setup_layerchooser(topview["os_screen_region"], -171, -390, 10, 300)

    tvll_region = list(topview["os_screen_region"])
    tvll_region[3] = tvll_region[3] + 675

    # Selecting some layers in topview layerlist
    # lookup layer entry from the multilayering checkbox
    find_and_click_picture('multilayersdialog-multilayering.png',
                           'Multilayering selection not found',
                           region=tuple(tvll_region))

    x, y = pag.position()
    # disable multilayer
    pag.click(x, y)
    # Divergence and Geopotential
    pag.click(x + 50, y + 70, interval=2)
    pag.sleep(1)
    # Relative Huminidity
    pag.click(x + 50, y + 110, interval=2)
    pag.sleep(1)

    create_tutorial_images()
    ll_tov_x, ll_tov_y = pag.position()
    topview = load_settings_qsettings('topview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)

    # Moving waypoints in Topview
    _tv_move_waypoints(topview["os_screen_region"], x1, y1)
    pag.sleep(1)

    # Map stays on "07 Europe (cyl)". The flight track ends at Kiruna (67.8 N),
    # which is north of the Europe map edge (65 N). The European waypoints are
    # already in view, so to reveal Kiruna we ZOOM OUT (right mouse button),
    # centered on the map so the view expands symmetrically northward (lat ~35..65
    # -> ~27..73) and brings Kiruna into the map.
    zoom_out_map('topviewwindow-zoom.png', 'topviewwindow-top-view.png',
                 (690, 2, 905, 24), region=topview["os_screen_region"], factor=1.5)
    pag.sleep(2)
    create_tutorial_images()
    sideview = load_settings_qsettings('sideview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)

    # SideView Operations
    # Locating Server Layer
    find_and_click_picture('sideviewwindow-server-layer.png',
                           'Sideview server layer not found',
                           region=sideview["os_screen_region"])

    create_tutorial_images()
    move_and_setup_layerchooser(sideview["os_screen_region"], -171, -390, 10, 600)

    ll_sv_x, ll_sv_y = pag.position()

    _sv_layers(sideview["os_screen_region"], tvll_region)

    # The cloud-cover layer loads at its default valid time (the first one,
    # 2012-10-17T12:00:00Z); _sv_adjust_altitude uses that rendering as a visual
    # anchor, so we keep the default rather than stepping the WMS time control.
    create_tutorial_images()
    sideview = load_settings_qsettings('sideview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)

    pag.sleep(2)
    _sv_adjust_altitude(sideview["os_screen_region"])

    create_tutorial_images()
    _sv_add_waypoints(sideview["os_screen_region"])

    # Closing list layer of sideview and topview to make screen a little less congested.
    pag.click(ll_sv_x, ll_sv_y, duration=2)
    pag.hotkey('altleft', 'f4')
    pag.sleep(1)
    pag.press('left')
    pag.press(ENTER)

    pag.click(ll_tov_x, ll_tov_y, duration=2)
    pag.hotkey('altleft', 'f4')
    pag.sleep(1)
    pag.press('left')
    pag.press(ENTER)

    # Table View
    # Opening Table View
    pag.move(-80, 120, duration=1)
    pag.click(duration=1)

    pag.sleep(1)
    pag.hotkey('ctrl', 't')
    pag.sleep(2)

    create_tutorial_images()
    tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    # Move the table view down/right but keep it fully on screen -- do not push
    # it past the lower boundary (a fixed +687 drag ran it off the bottom, so its
    # controls became unreachable).
    tv = tableview["os_screen_region"]
    screen_w, screen_h = pag.size()
    if tv[2] and tv[3]:
        x_drag_rel = min(250, screen_w - 10 - tv[2] - tv[0])
        y_drag_rel = min(687, screen_h - 50 - tv[3] - tv[1])
    else:
        x_drag_rel, y_drag_rel = 250, 0
    move_window(tv, x_drag_rel, y_drag_rel)

    show_other_widgets()

    # pag.dragRel(None, -450, duration=2)
    # Deferred: re-open the table view here (fullscreen, then minimize) to walk
    # through clone/insert/delete/reverse before the linear view. Disabled for now.
    # tv_x, tv_y = pag.position()
    # pag.click(tv_x, tv_y)
    # pag.sleep(1)
    # tableview = load_settings_qsettings('tableview', {"os_screen_region": (0, 0, 0, 0)})
    # pag.sleep(1)
    # create_tutorial_images()
    # Locating the selecttoopencontrol for tableview to perform operations
    # find_and_click_picture('tableviewwindow-select-to-open-control.png',
    #                        'Tableview select to open control not found',
    #                        region=tableview["os_screen_region"])
    # explaining the tableview
    # x, xoffset, y = _tab_add_data()
    # _tab_clone(tableview["os_screen_region"], x, y, xoffset)
    # _tab_insert(tableview["os_screen_region"], x, y, xoffset)
    # _tab_delete(tableview["os_screen_region"], x, y)
    # _tab_reverse(tableview["os_screen_region"])

    # Closing Table View to make space on screen
    # pag.click(tv_x, tv_y, duration=1)
    # pag.hotkey('altleft', 'f4')
    # pag.sleep(1)
    # pag.press('left')
    # pag.sleep(1)
    # pag.press('enter')

    # Opening Linear View. Raise the main window first so Ctrl+L reaches it: the
    # table view can sit on top and cover the menu bar, and a blind focus click (or
    # a fixed menu-bar click) then lands on that view, so Ctrl+L goes nowhere and the
    # Linear View never opens -- its os_screen_region then stays (0,0,0,0) and the
    # server-layer find below has no window to search.
    pag.sleep(1)
    focus_msui_main_window()
    pag.hotkey(CTRL, 'l')
    pag.sleep(2)

    create_tutorial_images()
    linearview = load_settings_qsettings('linearview', {"os_screen_region": (0, 0, 0, 0)})

    # Move the linear view down but keep it fully on screen (do not push it past
    # the lower boundary).
    lv = linearview["os_screen_region"]
    screen_w, screen_h = pag.size()
    if lv[3]:
        y_drag_rel = min(630, screen_h - 50 - lv[3] - lv[1])
    else:
        y_drag_rel = 0
    x_drag_rel = 0

    move_window(lv, x_drag_rel, y_drag_rel)

    show_other_widgets()

    # show_other_widgets cycles the window stack and can leave another view on top of
    # the linear view, so its server layer button is neither captured nor found.
    # Raise the linear view to the front before capturing and searching it.
    focus_window('Linear View', exact=False)
    lv_x, lv_y = pag.position()
    create_tutorial_images()
    linearview = load_settings_qsettings('linearview', {"os_screen_region": (0, 0, 0, 0)})
    pag.sleep(1)

    # Locating Server Layer
    find_and_click_picture('linearwindow-server-layer.png',
                           "Server layer button not found",
                           region=linearview["os_screen_region"])

    create_tutorial_images()
    move_and_setup_layerchooser(linearview["os_screen_region"], -171, -390, 900, 100)

    # Selecting Some Layers in Linear wms section
    gap = 32
    # Locate the Multilayering checkbox (full-screen: the layer-list dialog is its
    # own window, moved right of the linear view). Its checked/focus state varies
    # between the grabbed template and the live dialog, so an exact match drops to
    # ~0.81; match at a lower confidence (the distinctive "Multilayering" label
    # keeps the real checkbox the top hit) and retry while the asynchronously
    # loaded capabilities settle. regenerate=False avoids a Ctrl+F right before the
    # find (which would re-render the dialog mid-match).
    find_and_click_picture_retry('multilayersdialog-multilayering.png', 'Multilayer not found',
                                 regenerate=False, confidence=0.7)
    x, y = pag.position()
    # unselect multilayer
    pag.click(x, y)
    pag.sleep(1)

    # Cloudcover
    pag.click(x + 50, y + 70, interval=2)
    pag.sleep(1)
    pag.move(0, gap, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    pag.move(0, gap * 2, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    pag.move(0, gap, duration=1)
    pag.click(interval=1)
    pag.sleep(3)

    # CLosing Linear View Layer List
    pag.click(x, y, duration=2)
    pag.sleep(1)
    pag.hotkey('altleft', 'f4')

    # Clicking on Linear View  Window Head
    pag.click(lv_x, lv_y, duration=1)

    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")

    # Close the application. finish() clicks the Yes button by image match, which
    # the close-confirmation box can defeat when it renders empty (bug #3403), so
    # the app can stay open or the click is unreliable / not captured. Instead raise
    # the main window (the views can cover its menu bar) and close it with Alt+F4:
    # its "Do you want to close the Mission Support System application?" box (Yes/No,
    # default No) closes all open views on Yes. Drive it by keyboard (Left -> Yes,
    # Enter), with pauses so the confirmation is visible in the recording.
    focus_msui_main_window()
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(3)


def _sv_layers(os_screen_region, tvll_region):
    """

    Selects in the sideview layer chooser some layers

    :param os_screen_region: a list representing the region of the screen where the actions will be performed.
    :param tvll_region: a list representing the region of the screen that will be used for calculations.

    Return type:
    None

    Example usage:
    os_screen_region = [0, 0, 1920, 1080]
    tvll_region = [100, 100, 500, 500]
    _sv_layers(os_screen_region, tvll_region)

    """
    gap = 16
    svll_region = list(os_screen_region)
    svll_region[3] = tvll_region[3] + 600
    find_and_click_picture('multilayersdialog-multilayering.png',
                           'Multilayering not found',
                           region=tuple(svll_region))
    x, y = pag.position()
    # Cloudcover
    pag.click(x + 50, y + 70, interval=2)
    pag.sleep(1)
    temp1, temp2 = x, y
    pag.click(x, y, interval=2)
    pag.sleep(3)
    pag.move(0, gap, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    pag.move(0, gap * 2, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    pag.move(0, gap, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    # Multilayering on again
    pag.move(0, -gap * 4, duration=1)
    pag.click(interval=1)
    pag.sleep(3)
    # Check Cloud Cover, else multilayering has no layer: the next change of the
    # path (inserting a waypoint) clears the side view (#3408). A click on its
    # checkbox depends on the platform's style (on Windows it hit the edge of the
    # box and missed it), so select the row by its text and check it with space.
    pag.click(temp1 + 50, temp2 + 70, interval=2)
    pag.sleep(1)
    pag.press('space')
    pag.sleep(3)


def _tab_reverse(os_screen_region):
    """
    Reverses the order of a table view displayed on the screen.

    :param os_screen_region (tuple): The region of the screen where the table view is located.

    Returns:
        None
    """
    find_and_click_picture('tableviewwindow-reverse.png', 'Reverse Button not found',
                           region=os_screen_region)
    x1, y1 = pag.position()
    for _ in range(3):
        pag.click(x1, y1, duration=1)
        pag.sleep(1.5)


def _tab_remove_last_rows(count):
    """
    Delete the last *count* waypoint rows in the maximized table view.

    Used to remove the default Nagpur/Delhi waypoints (Location column), which
    are the last two rows and lie outside the European demo-data region. The
    bottom row is selected and deleted *count* times (the next deletion targets
    the new bottom row).
    """
    for _ in range(count):
        # A click at the very top hits the column header, so click ~50 px lower
        # to land on a data row (selecting it), then press Down repeatedly to move
        # the selection to the last row (it clamps at the bottom). Slow, with
        # pauses, so a viewer can follow what is being selected/deleted.
        pag.moveTo(200, 120, duration=2)
        pag.click(duration=1)
        pag.sleep(1)
        pag.press('down', presses=10, interval=0.3)
        pag.sleep(2)
        # Move to the delete button and remove the selected (last) row.
        find_and_click_picture('tableviewwindow-delete-selected.png',
                               'Delete selected button not found', duration=2)
        pag.sleep(2)
        # confirm the deletion
        pag.press(ENTER)
        pag.sleep(2)


def _tab_delete(os_screen_region, x, y):
    """
    Delete a selected tab in a table view.

    :param os_screen_region (tuple): The region of the screen where the table view is located.
    :param x (int): The x-coordinate of the tab to delete relative to the table view.
    :param y (int): The y-coordinate of the tab to delete relative to the table view.

    Returns:
        None
    """
    find_and_click_picture('tableviewwindow-delete-selected.png', 'Delete button not',
                           region=os_screen_region)
    x1, y1 = pag.position()
    pag.click(x + 150, y - 201, duration=1)
    pag.sleep(2)
    pag.click(x1, y1, duration=1)
    pag.press(ENTER)
    pag.sleep(2)


def _tab_insert(os_screen_region, x, y, xoffset):
    """
    Inserts multiple new row of waypoints into the table view.

    :param os_screen_region (tuple): The region of the screen where the table view is located.
    :param x (int): The x-coordinate of the starting position.
    :param y (int): The y-coordinate of the starting position.
    :param xoffset (int): The x-offset for clicking on the table view.

    Returns:
        None
    """
    # Inserting a new row of waypoints
    find_and_click_picture('tableviewwindow-insert.png', 'Insert button not found',
                           region=os_screen_region)
    x1, y1 = pag.position()
    pag.click(x + 117, y - 294, duration=1)
    pag.sleep(2)
    pag.click(x1, y1, duration=1)
    pag.sleep(2)
    pag.click(x + xoffset + 85, y - 263, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    type_and_key('58')
    pag.sleep(1)
    pag.click(x + xoffset + 170, y - 232, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    type_and_key('360')


def _tab_clone(os_screen_region, x, y, xoffset):
    """
    Clone a table line in the specified screen region.

    :param os_screen_region: The region of the screen where the table view window is located.
    :param x: The x-coordinate of a line in the table view window.
    :param y: The y-coordinate of a line in the table view window.
    :param xoffset: The offset to be added to the x-coordinate when performing clicks.

    :return: None

    :raises: Exception - If the clone button is not found.

    Example usage:
    _tab_clone(os_screen_region, x, xoffset, y)
    """
    find_and_click_picture('tableviewwindow-clone.png', 'Clone button not found',
                           region=os_screen_region)
    x1, y1 = pag.position()
    pag.click(x + xoffset, y - 263, duration=1)
    pag.sleep(1)
    pag.click(x1, y1, duration=1)
    pag.sleep(2)
    pag.click(x + xoffset, y - 232, duration=1)
    pag.sleep(1)
    pag.click(x + xoffset + 85, y - 232, duration=1)
    pag.sleep(1)
    type_and_key('65.26')
    pag.click(x + xoffset + 550, y - 232, duration=1)
    pag.doubleClick(duration=1)
    type_and_key('Comment1')


def _tab_add_data():
    x, y = pag.position()
    xoffset = -100
    # Changing names of certain waypoints to predefined names
    pag.click(x + xoffset, y - 360, duration=1)
    pag.sleep(1)
    pag.doubleClick(duration=1)
    pag.sleep(2)
    pag.move(78, 0, duration=1)
    pag.sleep(1)
    pag.click(duration=1)
    pag.press('down', presses=5, interval=0.2)
    pag.sleep(1)
    pag.press('enter')
    pag.sleep(1)
    # Giving user defined names to waypoints
    pag.click(x + xoffset, y - 294, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    # marks word
    pag.doubleClick()
    type_and_key('Location')
    # another waypoint name
    pag.click(x + xoffset, y - 263, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    # no blank in values
    type_and_key('StopPoint', interval=0.1)
    # Changing hPa level of waypoints
    pag.click(x + xoffset + 170, y - 232, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    type_and_key('250')
    # xoffset
    # Changing longitude of 'Location A' waypoint
    pag.click(x + xoffset + 125, y - 294, duration=1)
    pag.sleep(1)
    pag.doubleClick()
    pag.sleep(1)
    type_and_key('12.36')
    return x, xoffset, y


def _tv_move_waypoints(os_screen_region, x, y):
    find_and_click_picture('topviewwindow-mv-wp.png',
                           'Move waypoints not found',
                           region=os_screen_region)
    pag.click(x, y, interval=2)
    pag.moveTo(x, y, duration=1)
    pag.dragTo(x + 46, y - 67, duration=1, button='left')
    pag.click(interval=2)


def _sv_add_waypoints(os_screen_region):
    # Adding waypoints in SideView
    find_and_click_picture('sideviewwindow-ins-wp.png',
                           'sideview ins waypoint not found',
                           region=os_screen_region)
    x, y = pag.position()
    pag.click(x + 239, y + 186, duration=1)
    pag.sleep(3)
    pag.click(x + 383, y + 93, duration=1)
    pag.sleep(3)
    pag.click(x + 450, y + 140, duration=1)
    pag.sleep(4)
    pag.click(x, y, duration=1)
    pag.sleep(1)


def _sv_adjust_altitude(os_screen_region):
    """
    Raise waypoints 1, 2 and 3 into the upper region (higher altitude / lower
    pressure) of the side view, leaving the first and last waypoints (the
    departure and arrival airports) on the ground for a realistic flight profile.

    Parameters:
    - os_screen_region: The screen region where sideview is located

    Returns: None
    """
    # Detect the dots on the default (layer-free) profile image: its plot canvas
    # is saved under the axes title, so once the cloud-cover layer loads the live
    # plot is written under the *layer* name and this file is left untouched --
    # keeping the three waypoints as clean salmon dots (the WMS colormap contains
    # salmon-ish pixels that would otherwise swamp the detection). The waypoints
    # do not move between its capture and here, so the image coordinates are still
    # valid.
    view = 'sideviewwindow-vertical-flight-profile.png'
    create_tutorial_images()
    pag.sleep(1)
    # The dots sit on the data area at ~1000 hPa, so their background flips once
    # the WMS layer paints -- matching the salmon dots on screen directly is racy.
    # Anchor instead on the x-axis (lon/lat) labels, which sit *below* the data
    # area and are never covered by the layer (and unchanged whether or not it
    # loaded), to map the detected dot image-coords onto the screen by a reliable
    # translation.
    points = waypoint_screen_positions(view, (40, 338, 360, 378), region=os_screen_region)
    # Move waypoints 1, 2, 3 (cruise) up, leaving the first and last waypoints
    # (departure/arrival airports) on the ground. The detected dots run left to
    # right in waypoint order. The last waypoint is reliably the rightmost dot, so
    # always drop it; the first waypoint (0) sits at the left edge and is sometimes
    # not detected as a dot, so drop the first dot only when all five were found.
    if len(points) >= 5:
        points = points[1:-1]
    else:
        points = points[:-1]
    points = points[:3]
    # Activate the move-waypoint tool and drag each waypoint up into the upper
    # region (lower pressure / higher altitude).
    find_and_click_picture('sideviewwindow-mv-wp.png', 'Sideview move wp not found',
                           region=os_screen_region)
    for (x, y), up in zip(points, [150, 190, 230]):
        pag.moveTo(x, y, duration=1)
        pag.dragTo(x, y - up, duration=2, button='left')
        pag.sleep(1)


def _tv_add_waypoints(os_screen_region):

    find_and_click_picture('topviewwindow-ins-wp.png',
                           'Topview Window not found',
                           region=os_screen_region)
    # Adding waypoints
    pag.sleep(1)
    pag.move(-50, 150, duration=1)
    pag.click(interval=2)
    pag.sleep(1)
    pag.move(65, 65, duration=1)
    pag.click(interval=2)
    pag.sleep(1)
    pag.move(-150, 30, duration=1)
    pag.click(interval=2)
    pag.sleep(1)
    pag.move(200, 150, duration=1)
    pag.click(interval=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=567,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_views, duration=args.duration, dry_run=args.dry_run, mswms=True)
