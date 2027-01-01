# -*- coding: utf-8 -*-
"""

    tutorials.tutorial_useraccount
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of the MSColab user
    account lifecycle: connect to a server, create a user, open the profile,
    change the avatar to the MSS logo and finally delete the account.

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
import os
import argparse
import pyautogui as pag

from tutorials.utils import (start, msui_full_screen_and_open_first_view, create_tutorial_images,
                             select_listelement, find_and_click_picture, type_path, paste_text,
                             click_picture_if_present)
from tutorials.utils.platform_keys import platform_keys

CTRL, ENTER, WIN, ALT = platform_keys()

USERNAME = 'John Doe'
FULLNAME = 'John Doe'
EMAIL = 'johndoe@gmail.com'
PASSWORD = 'johndoe'
# Repo root = parent of the tutorials package; resolved from __file__ so the path
# works regardless of the current working directory (e.g. via run_isolated.py).
PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXMPLE_IMAGE_PATH = os.path.join(PATH, 'docs', 'mss-logo.png')
MSCOLAB_URL = 'http://localhost:8083/'


def automate_useraccount():
    """
    Automates connecting to MSColab, creating a user, changing the profile avatar
    to the MSS logo and deleting the account. Recorded to an mp4 like the other
    tutorials.
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)
    msui_full_screen_and_open_first_view(view_cmd=None)
    create_tutorial_images()
    _connect_to_mscolab_url()
    create_tutorial_images()
    _create_user()
    create_tutorial_images()
    _set_avatar_and_delete_account()
    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # Close the application. Dismiss a still-open profile dialog (Esc), then close
    # the main window; its "Do you want to close the Mission Support System
    # application?" box (Yes/No, default No) is confirmed by keyboard (Left -> Yes,
    # Enter) so it works even when the box renders empty.
    pag.sleep(2)
    pag.press('esc')
    pag.sleep(1)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(3)


def _connect_to_mscolab_url():
    # Open the connect dialog.
    find_and_click_picture('msuimainwindow-connect.png',
                           "Connect to Mscolab button not found on the screen.")
    create_tutorial_images()
    find_and_click_picture('mscolabconnectdialog-http-localhost-8083.png', 'Url not found')
    # Paste the URL instead of typing it: ':' and '/' are mistyped by pyautogui on a
    # German keyboard layout, mangling the URL so the connection fails. Clear the
    # field first, then paste the correct URL.
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    paste_text(MSCOLAB_URL)
    pag.press(ENTER)
    # update server data
    pag.press('left')
    pag.press(ENTER)


def _create_user():
    find_and_click_picture('mscolabconnectdialog-add-user.png', 'Add User Button not found')
    pag.sleep(4)
    # Capture the now-visible "New User Details" page so the field labels can be located.
    create_tutorial_images()
    # The dialog's tab order skips the Username and Fullname fields, so click each
    # field by its (right-aligned) label and type into it. The email is pasted
    # because '@' cannot be typed on a German keyboard.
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
    # Submit the new user.
    find_and_click_picture('mscolabconnectdialog-ok.png', 'OK button (new user) not found')
    pag.sleep(2)
    # Creating the user logs in automatically; connecting to this (new) server then
    # asks whether to add it to the settings' server list -- confirm with Yes.
    # The question only appears when the server is not yet in the saved list (a
    # reused config directory may have it already), so click Yes only if shown.
    click_picture_if_present('messagebox-yes.png', confidence=0.7)
    pag.sleep(2)


def _set_avatar_and_delete_account():
    # Open the user menu (the logged-in user's button, top right) and choose
    # Profile (the first menu entry).
    find_and_click_picture('msuimainwindow-john-doe.png',
                           'User menu (profile) button not found.', xoffset=40)
    select_listelement(1)
    pag.sleep(2)
    create_tutorial_images()
    # Change the avatar: the "Change Avatar" button opens a native file dialog;
    # paste the MSS logo path into it (slashes are not reliably typable on non-US
    # layouts). Remember the button position to locate the avatar above it.
    find_and_click_picture('profilewindow-change-avatar.png', 'Change Avatar button not found')
    pag.sleep(2)
    type_path(EXMPLE_IMAGE_PATH)
    # The upload confirms with a single "Image uploaded successfully" box; dismiss it
    # with Enter (its default OK). Since MSS 12.0.0 ("Change Avatar without Gravatar")
    # the uploaded image is shown directly from the upload, so there is no Gravatar
    # fetch/404 to handle any more and Change Avatar also works on Windows servers.
    pag.sleep(3)
    pag.press(ENTER)
    pag.sleep(2)
    # The uploaded MSS-logo avatar is now shown in the profile; capture the state.
    create_tutorial_images()
    pag.sleep(2)
    # Delete the account.
    find_and_click_picture('profilewindow-delete-account.png', 'Delete Account button not found.')
    pag.sleep(2)
    # Confirm with the "Continue?" Yes/No box. It is driven by keyboard rather than
    # by matching its buttons: it is a small Yes/No box (default No, Yes to its
    # left), and it can render empty (bug #3403), so move the selection to Yes with
    # Left and accept with Enter -- which also dismisses it if deletion is blocked.
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=240,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_useraccount, duration=args.duration, dry_run=args.dry_run, mscolab=True)
