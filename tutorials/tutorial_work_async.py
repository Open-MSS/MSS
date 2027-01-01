# -*- coding: utf-8 -*-
"""

    tutorials.tutorial_work_async
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of the MSColab
    "Work Asynchronously" mode: create a user and an operation, switch the
    operation to asynchronous (local) editing, make a local change in a Top View,
    save it back to the server, and switch the operation back to working online.
    It is a short, focused companion to the longer tutorial_mscolab tutorial.

    This file is part of MSS.

    :copyright: Copyright 2026 by Reimar Bauer
    :copyright: Copyright 2026-2027 by the MSS team, see AUTHORS.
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
                             select_listelement, find_and_click_picture, type_and_key, paste_text,
                             locate_center_on_screen, picture,
                             click_picture_if_present)
from tutorials.utils.platform_keys import platform_keys

CTRL, ENTER, WIN, ALT = platform_keys()

USERNAME = 'John Doe'
FULLNAME = 'John Doe'
EMAIL = 'johndoe@gmail.com'
PASSWORD = 'johndoe'
OPERATION_NAME = 'operation_of_john_doe'
OPERATION_DESCRIPTION = "John Doe's operation for the Work Asynchronously tutorial."
MSCOLAB_URL = 'http://localhost:8083/'


def automate_work_async():
    """
    Automates connecting to MSColab, creating a user and an operation, and
    demonstrating the "Work Asynchronously" (local editing) mode: enable it, make
    a local change, save it to the server, and switch back online. Recorded to an
    mp4 like the other tutorials.
    """
    pag.sleep(5)
    msui_full_screen_and_open_first_view(view_cmd=None)
    create_tutorial_images()
    _connect_to_mscolab_url()
    create_tutorial_images()
    _create_user()
    create_tutorial_images()
    _create_operation()
    create_tutorial_images()
    _activate_operation()
    create_tutorial_images()
    _enable_work_asynchronously()
    _edit_local_waypoints()
    _save_to_server()
    _disable_work_asynchronously()
    _delete_operation()
    _logout()
    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # Close the application: Esc any open dialog, close the main window, and confirm
    # the "close application?" box (Yes/No, default No) by keyboard (Left -> Yes,
    # Enter) so it works even if the box renders empty (bug #3403). The main
    # window's close closes all open views too.
    pag.sleep(2)
    pag.press('esc')
    pag.sleep(1)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(3)


def _enable_work_asynchronously():
    # Check the "Work Asynchronously" box; this switches the operation to local
    # editing, updates the status text and reveals the "Server Options" combobox
    # (to its right) for fetching from / saving to the server.
    find_and_click_picture('msuimainwindow-work-asynchronously.png',
                           'Work Asynchronously checkbox not found.',
                           bounding_box=(0, 0, 149, 17), confidence=0.9)
    pag.sleep(3)
    # Capture now that the Server Options combobox is shown, so it can be located.
    create_tutorial_images()
    pag.sleep(2)


def _edit_local_waypoints():
    # Open a Top View (Views menu -> first entry) and add a few waypoints to the
    # now-local flight track.
    find_and_click_picture("msuimainwindow-menubar.png", 'Views menu not found',
                           bounding_box=(40, 0, 80, 20), confidence=0.9)
    select_listelement(1, sleep=1)
    create_tutorial_images()
    find_and_click_picture('topviewwindow-ins-wp.png', 'Topview insert waypoint button not found')
    pag.move(-50, 150, duration=1)
    pag.click(interval=2)
    pag.sleep(1)
    pag.move(65, 65, duration=1)
    pag.click(duration=2)
    pag.sleep(1)
    pag.move(-150, 30, duration=1)
    pag.click(duration=2)
    pag.sleep(2)
    # Close the Top View so the main window (with the Server Options combobox) is in
    # front again -- otherwise the view occludes the combobox at the bottom right.
    pag.hotkey(ALT, 'f4')
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)
    create_tutorial_images()


def _save_to_server():
    # With the main window in front, open the Server Options combobox and choose
    # "Save To Server" (the third entry: the combo opens on "Server Options", so two
    # Downs reach it). Saving a local change opens a merge dialog; keep the local
    # waypoints.
    find_and_click_picture('msuimainwindow-server-options.png',
                           'Server Options combobox not found.', confidence=0.8)
    select_listelement(2)
    create_tutorial_images()
    # Merge dialog: overwrite the server with the local waypoints, then confirm.
    find_and_click_picture('mergewaypointsdialog-overwrite-with-local-waypoints.png',
                           'Overwrite with local waypoints option not found.', confidence=0.8)
    pag.press(ENTER)
    pag.sleep(2)
    create_tutorial_images()


def _disable_work_asynchronously():
    # Uncheck the box to go back to working online with everyone.
    find_and_click_picture('msuimainwindow-work-asynchronously.png',
                           'Work Asynchronously checkbox not found.',
                           bounding_box=(0, 0, 149, 17), confidence=0.9)
    pag.sleep(3)
    create_tutorial_images()


def _dismiss_inaccessible_box(attempts=30, wait=2, idle_checks=4):
    """
    Dismiss the modal "Active operation ... is inaccessible!" info box (OK only).

    Deleting the active operation makes it inaccessible, so the client shows this
    box once the server round-trip completes, whose timing varies (seen up to ~18s
    on a slow Windows server), and successive operation-list reloads can raise it
    more than once. So poll for its OK button and keep dismissing until it stops
    reappearing. The live OK button is the modal's focused default and carries a
    blue focus ring the captured template lacks, so it matches only at a low
    confidence; once detected, Enter reliably accepts it. ``idle_checks`` consecutive
    misses after the first dismissal end the wait; misses before the first dismissal
    are ignored so a slow server does not end the wait prematurely.
    """
    ok_button = picture('messagebox-ok.png')
    misses = 0
    dismissed = False
    while attempts > 0:
        attempts -= 1
        try:
            locate_center_on_screen(ok_button, confidence=0.6, retries=1, retry_wait=0)
        except Exception:
            if dismissed:
                misses += 1
                if misses >= idle_checks:
                    break
            pag.sleep(wait)
            continue
        misses = 0
        pag.press(ENTER)
        dismissed = True
        pag.sleep(2)
    return dismissed


def _delete_operation():
    find_and_click_picture("msuimainwindow-menubar.png", 'Operation menu not found',
                           bounding_box=(89, 0, 150, 20), confidence=0.9)
    # Operation -> Maintenance (5th item) -> Delete Operation (4 Downs in the submenu:
    # Change Category, Change Description, Manage Users, Rename, Delete).
    select_listelement(5, key=None, sleep=1)
    pag.press('right')
    select_listelement(4, key=None, sleep=1)
    pag.press(ENTER)
    # The delete-confirmation dialog requires the exact operation name; paste it so
    # the underscores are not mistyped on a non-US keyboard.
    pag.sleep(3)
    paste_text(OPERATION_NAME)
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)
    # Deleting the active operation makes it inaccessible, raising a modal info box
    # once the round-trip completes; wait for it and dismiss it.
    _dismiss_inaccessible_box()


def _logout():
    # Open the logged-in user's menu (top right) and choose Logout. The menu is
    # Profile / <separator> / Logout / Log out everywhere, so two Down presses land
    # on Logout (the separator is skipped by Qt). Logout needs no confirmation.
    find_and_click_picture('msuimainwindow-john-doe.png',
                           'User menu (logout) button not found.', xoffset=40)
    select_listelement(2)
    pag.sleep(2)


def _activate_operation():
    op_x, op_y = find_and_click_picture('msuimainwindow-operation-of-john-doe-creator.png',
                                        'Operation entry not found in the operations list',
                                        confidence=0.9)
    pag.doubleClick(op_x, op_y, duration=2)
    pag.sleep(3)


def _create_operation():
    find_and_click_picture("msuimainwindow-menubar.png", 'File menu not found',
                           bounding_box=(0, 0, 38, 20), confidence=0.9)
    select_listelement(1, key=None, sleep=1)
    pag.press('right')
    select_listelement(1, sleep=1)
    pag.sleep(1)
    pag.press('tab')
    for value in [OPERATION_NAME, OPERATION_DESCRIPTION]:
        type_and_key(value, key='tab', interval=0.05)
    pag.sleep(1)
    create_tutorial_images()
    find_and_click_picture('addoperationdialog-ok.png',
                           'OK button when adding a new operation not found on the screen.')
    # Dismiss the "Creation successful" confirmation.
    pag.sleep(3)
    pag.press(ENTER)
    pag.sleep(2)


def _create_user():
    find_and_click_picture('mscolabconnectdialog-add-user.png', 'Add User Button not found')
    pag.sleep(4)
    create_tutorial_images()
    fields = [
        ('mscolabconnectdialog-html-head-body-p-align-right-username-p-body-html.png', USERNAME, False),
        ('mscolabconnectdialog-html-head-body-p-align-right-fullname-p-body-html.png', FULLNAME, False),
        ('mscolabconnectdialog-email.png', EMAIL, True),
        ('mscolabconnectdialog-password.png', PASSWORD, False),
        ('mscolabconnectdialog-confirm-password.png', PASSWORD, False),
    ]
    for label, value, paste in fields:
        find_and_click_picture(label, f'New-user field label not found: {label}', xoffset=120)
        pag.hotkey(CTRL, 'a')
        pag.sleep(1)
        if paste:
            paste_text(value)
        else:
            pag.typewrite(value, interval=0.05)
        pag.sleep(1)
    find_and_click_picture('mscolabconnectdialog-ok.png', 'OK button (new user) not found')
    pag.sleep(2)
    # Creating the user logs in automatically; adding this (new) server asks to add
    # it to the server list -- confirm with Yes.
    # The question only appears when the server is not yet in the saved list (a
    # reused config directory may have it already), so click Yes only if shown.
    click_picture_if_present('messagebox-yes.png', confidence=0.7)
    pag.sleep(2)


def _connect_to_mscolab_url():
    find_and_click_picture('msuimainwindow-connect.png',
                           "Connect to Mscolab button not found on the screen.")
    create_tutorial_images()
    find_and_click_picture('mscolabconnectdialog-http-localhost-8083.png', 'Url not found')
    # Paste the URL (':' and '/' are mistyped by pyautogui on non-US layouts).
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    paste_text(MSCOLAB_URL)
    pag.press(ENTER)
    # update server data
    pag.press('left')
    pag.press(ENTER)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=240,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_work_async, duration=args.duration, dry_run=args.dry_run, mscolab=True)
