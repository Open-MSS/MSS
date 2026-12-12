"""
    msui.tutorials.tutorial_mscolab
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script generates an automatic demonstration of how to use Mission Support System Collaboration for users
    to collaborate in flight planning and thereby explain how to use it's various functionalities.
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
import os
import argparse
import pyautogui as pag

from tutorials.utils import (start, msui_full_screen_and_open_first_view, create_tutorial_images,
                             select_listelement, find_and_click_picture, type_and_key, type_path, paste_text,
                             locate_center_on_screen,
                             click_picture_if_present)

from tutorials.utils.platform_keys import platform_keys
from tutorials.utils.picture import picture

CTRL, ENTER, WIN, ALT = platform_keys()


def _wait_for(picture_name, tries=10, wait=2):
    """Poll for an image on screen, tolerating the slow Windows MSColab server.

    The admin/chat/version windows load their content from the server, which can
    take several seconds on Windows; return True as soon as the image appears,
    False after all tries (so the caller can re-open the menu only on a real miss
    instead of re-opening while the window is merely still loading).
    """
    for _ in range(tries):
        try:
            pag.locateOnScreen(picture(picture_name), confidence=0.9)
            return True
        except Exception:
            pag.sleep(wait)
    return False


USERNAME = 'John Doe'
FULLNAME = 'John Doe'
EMAIL = 'johndoe@gmail.com'
PASSWORD = 'johndoe'
OPERATION_NAME = 'operation_of_john_doe'
OPERATION_DESCRIPTION = """This is John Doe's operation. He wants his colleagues and friends \
to collaborate on this operation with him in the network. Mscolab, here, \
will be very helpful for Joe with various features to use!"""
# Repo root = parent of the tutorials package; resolved from __file__ so paths
# work regardless of the current working directory (e.g. via run_isolated.py).
PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXMPLE_IMAGE_PATH = os.path.join(os.path.join(PATH, 'docs', 'mss-logo.png'))
MSCOLAB_URL = 'http://localhost:8083/'


def automate_mscolab():
    """
    This is the main automating script of the Mission Support System Collaboration or Mscolab tutorial which will be
    recorded and saved to a file having dateframe nomenclature with a .mp4 extension(codec).
    """
    # Giving time for loading of the MSS GUI.
    pag.sleep(5)
    msui_full_screen_and_open_first_view(view_cmd=None)
    # create initial images, needs to become updated when elements on the widget change
    create_tutorial_images()
    _connect_to_mscolab_url()
    create_tutorial_images()
    _create_user()
    _login_user_after_creation()
    create_tutorial_images()
    _create_operation()
    create_tutorial_images()
    _activate_operation()
    _adminwindow()
    _chatting()
    _topview_wp()
    _versionhistory()
    # The asynchronous ("Work Asynchronously") editing mode and switching between a
    # local flight track and the operation are demonstrated in their own, shorter
    # tutorial (tutorial_work_async), not here.
    _delete_operation()
    create_tutorial_images()
    # pyatogui click or mousedown does not show on the profile button (in this sequence) the menu, manually it does
    # also _create_user(), _login_user_after_creation(), _delete_account() succeeds
    # ToDo find a solution for the sequence used here to delete at the end the account
    # _delete_account()
    print("\nAutomation is over for this tutorial. Watch next tutorial for other functions.")
    # Close the application. Dismiss any stray dialog (Esc), then close the main
    # window; its "Do you want to close the Mission Support System application?" box
    # (Yes/No, default No) closes all open views on Yes. Drive it by keyboard
    # (Left -> Yes, Enter) rather than matching the Yes button, so it works even when
    # the box renders empty (bug #3403).
    pag.sleep(2)
    pag.press('esc')
    pag.sleep(1)
    pag.hotkey('alt', 'f4')
    pag.sleep(2)
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(3)


def _delete_account():
    find_and_click_picture('msuimainwindow-john-doe.png',
                           'John Doe (in mscolab window) Profile/Logo button not found.',
                           xoffset=40)
    select_listelement(1)
    create_tutorial_images()
    find_and_click_picture('profilewindow-delete-account.png',
                           'Delete account not found.')
    pag.press(ENTER)


def _dismiss_inaccessible_box(attempts=30, wait=2, idle_checks=4):
    """
    Dismiss the modal "Active operation ... is inaccessible!" info box (OK only).

    Deleting the active operation makes it inaccessible, so the client shows this
    box once the server round-trip completes, whose timing varies (seen up to ~18s
    on a slow Windows server), and successive operation-list reloads can raise it
    more than once. So poll for its OK button and keep dismissing until it stops
    reappearing, otherwise it blocks finish() and the recording never closes.

    The live OK button is the modal's focused default and carries a blue focus
    ring the captured template lacks, so it matches only at a low confidence; once
    detected, Enter reliably accepts it (it has focus). ``idle_checks`` consecutive
    misses after the first dismissal end the wait; misses before the first
    dismissal are ignored so a slow server does not end the wait prematurely.
    Returns True if at least one box was dismissed.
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
    find_and_click_picture("msuimainwindow-menubar.png",
                           'Operation menu not found',
                           bounding_box=(89, 0, 150, 20), confidence=0.9)
    # Properties is the 5th item of the Operation menu; its submenu's Delete
    # Operation is reached with four downs (Change Category, Change Description,
    # Manage Users, Rename, Delete -> the submenu opens on its first item).
    select_listelement(5, key=None, sleep=1)
    pag.press('right')
    select_listelement(4, key=None, sleep=1)
    pag.press(ENTER)
    # The delete-confirmation dialog requires typing the operation name exactly.
    # Paste it via the clipboard so the underscores in 'operation_of_john_doe' are
    # not mistyped on a non-US keyboard (which leaves the typed name different and
    # the deletion rejected). Give the slow server a moment to open the dialog.
    pag.sleep(3)
    paste_text(OPERATION_NAME)
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)
    # Deleting the active operation makes it inaccessible, raising a modal info box
    # once the round-trip completes; wait for it and dismiss it so it does not block
    # the closing finish().
    _dismiss_inaccessible_box()


def _adminwindow():
    # Open the Manage Users admin window via Operation -> Properties -> Manage Users.
    # Operation menu: Chat, Version History, View Description, (sep), Leave Operation,
    # Properties -> Properties is the 5th navigable item. Its submenu is Change
    # Category, Change Description, Manage Users, ... -> Manage Users is reached with
    # two downs (the submenu opens with its first item highlighted). The keyboard
    # navigation is timing-sensitive on a slow machine (the menu may not be ready
    # when the keys arrive), so retry until the admin window actually appears.
    admin_label = "mscolabadminwindow-all-users-without-permission.png"
    for _ in range(4):
        find_and_click_picture("msuimainwindow-menubar.png",
                               'Operation menu not found',
                               bounding_box=(89, 0, 150, 20), confidence=0.9, duration=1)
        pag.sleep(2)
        select_listelement(5, key=None, sleep=1)
        pag.press('right')
        select_listelement(2, sleep=1)
        pag.sleep(2)
        # Capture the just-opened admin window (Ctrl+F) so its template exists on
        # disk before _wait_for looks for it. _wait_for can only confirm success by
        # locating that template on screen, and on a fresh run nothing creates it
        # earlier -- so without this capture pag.locateOnScreen cannot even read the
        # file ("can't open/read file"), _wait_for reports failure for a window that
        # is actually open, and the loop needlessly re-opens Manage Users (pressing
        # Esc, which closes it) every iteration.
        create_tutorial_images()
        if _wait_for(admin_label):
            break
        # A miss here (after _wait_for polled the slow server) is a real
        # navigation miss -- close any stray menu and retry.
        pag.press('esc', presses=3, interval=0.3)
        pag.sleep(1)
    # The admin window loads its two panels (users without / with permission) from
    # the server separately; on the slow Windows server the "with permission" panel
    # arrives a few seconds after the window opens, so a single capture here grabs
    # the window before that panel exists and the locate below hits a not-yet-written
    # template. Re-capture until the right-panel header has rendered and been grabbed
    # (it loads last, so once it is present the left panel is too).
    right_label = "mscolabadminwindow-all-users-with-permission.png"
    for _ in range(10):
        create_tutorial_images()
        if _wait_for(right_label, tries=1, wait=0):
            break
        pag.sleep(2)
    # positions of buttons in the view mscolab admin window
    pic = picture(admin_label)
    pos = pag.locateOnScreen(pic, confidence=0.9)
    left_side = (pos.left, pos.top, 500, 800)
    pic = picture(right_label)
    pos = pag.locateOnScreen(pic, confidence=0.9)
    right_side = (pos.left, pos.top, 500, 1000)
    selectall_left_x, selectall_left_y = find_and_click_picture('mscolabadminwindow-select-all.png',
                                                                'Select All leftside button not found',
                                                                region=left_side)
    pag.moveTo(selectall_left_x, selectall_left_y, duration=2)
    pag.click(selectall_left_x, selectall_left_y, duration=1)
    pag.sleep(2)
    pag.moveTo(selectall_left_x + 90, selectall_left_y, duration=2)
    pag.click(selectall_left_x + 90, selectall_left_y, duration=1)
    pag.sleep(2)
    pag.click(selectall_left_x - 61, selectall_left_y, duration=1)
    pag.typewrite('test', interval=1)
    pag.moveTo(selectall_left_x, selectall_left_y, duration=2)
    pag.click(duration=2)
    pag.sleep(1)
    pag.moveTo(selectall_left_x + 90, selectall_left_y, duration=2)
    pag.click(duration=2)
    pag.sleep(2)
    # Deleting search item from the search box
    pag.click(selectall_left_x - 61, selectall_left_y, duration=2)
    pag.sleep(1)
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    pag.press('backspace')
    pag.sleep(2)
    # Selecting and adding users for collaborating in the operation.
    if selectall_left_x is not None and selectall_left_y is not None:
        for count in range(4):
            pag.moveTo(selectall_left_x, selectall_left_y + 57 * count, duration=1)
            pag.click(selectall_left_x, selectall_left_y + 57 * count, duration=1)
        x, y = find_and_click_picture('mscolabadminwindow-add.png',
                                      'Add (all the users) button not found on the screen.',
                                      region=left_side)

        pag.moveTo(x, y, duration=2)
        pag.click(x, y, duration=2)
        pag.sleep(1)
    else:
        print('Not able to select users for adding')
    # Searching and changing user permissions and deleting users
    selectall_right_x, selectall_right_y = find_and_click_picture('mscolabadminwindow-select-all.png',
                                                                  'Select All (modifying permissions) '
                                                                  'button not found on the screen.',
                                                                  region=right_side)
    find_and_click_picture('mscolabadminwindow-deselect-all.png',
                           'Select All (modifying permissions) '
                           'button not found on the screen.',
                           region=right_side)
    pag.moveTo(selectall_right_x - 170, selectall_right_y, duration=2)
    pag.click(selectall_right_x - 170, selectall_right_y, duration=2)
    pag.typewrite('t', interval=0.3)
    pag.sleep(1)
    pag.hotkey(CTRL, 'a')
    pag.press('backspace')
    pag.sleep(1)
    # Selecting and modifying user roles
    if selectall_right_x is not None and selectall_right_y is not None:
        for i in range(3):
            pag.moveTo(selectall_right_x, selectall_right_y + 56, duration=1)
            # pag.move(selectall_right_x, row_gap * (i + 1), duration=1)
            pag.click(duration=1)
            pag.sleep(2)
            modify_x, modify_y = find_and_click_picture('mscolabadminwindow-modify.png',
                                                        'Modify (access permissions) '
                                                        'button not found on the screen.)',
                                                        region=right_side)
            pag.click(modify_x - 141, modify_y, duration=2)
            if i == 0:
                pag.press('up', presses=2)
            else:
                pag.press('down')
                pag.sleep(1)
            pag.press(ENTER)
            pag.sleep(1)
            pag.click(modify_x, modify_y, duration=2)
            pag.sleep(1)

        # Deleting the first user in the list
        pag.moveTo(selectall_right_x, selectall_right_y + 56, duration=1)
        pag.click(selectall_right_x, selectall_right_y + 56, duration=1)
        if modify_x is not None and modify_y is not None:
            pag.moveTo(modify_x + 160, modify_y, duration=2)
            pag.click(modify_x + 160, modify_y, duration=2)
            pag.sleep(2)
        else:
            print('Image Not Found: Modify button has previously not found on the screen')

        # Filtering through access roles
        pag.click(selectall_right_x - 82, selectall_right_y, duration=2)
        pag.press('up', presses=3, interval=0.5)
        pag.sleep(1)
        for _ in range(3):
            pag.click(selectall_right_x - 82, selectall_right_y, duration=2)
            pag.press('down')
            pag.sleep(1)
            pag.press(ENTER)
        pag.sleep(1)
    else:
        print('Image Not Found: Select All button has previously not found on the screen')
    # Closing user permission window
    pag.hotkey(ALT, 'f4')
    pag.sleep(2)


def _versionhistory():
    # Open the version history window (Operation -> Version History). The window was
    # redesigned: there is no longer a "Refresh Window" button (it auto-refreshes);
    # it has a "Viewing:" filter, the change list, and Name Version / Checkout
    # buttons. Retry the timing-sensitive menu navigation until it appears.
    name_btn = 'mscolabversionhistory-name-version.png'
    combo = 'mscolabversionhistory-all-changes.png'
    for _ in range(4):
        find_and_click_picture("msuimainwindow-menubar.png",
                               'Operation menu not found',
                               bounding_box=(89, 0, 150, 20), confidence=0.9)
        pag.sleep(2)
        select_listelement(2, sleep=2)
        pag.sleep(2)
        # Capture the just-opened window (Ctrl+F) so its template exists before
        # _wait_for looks for it -- on a fresh run nothing creates it earlier, so
        # otherwise _wait_for cannot read the file and reports failure for a window
        # that is actually open (see _adminwindow for the full rationale).
        create_tutorial_images()
        if _wait_for(name_btn):
            break
        # A miss here (after _wait_for polled the slow server) is a real
        # navigation miss -- close any stray menu and retry.
        pag.press('esc', presses=3, interval=0.3)
        pag.sleep(1)
    # The version-history window loads its change list from the server and
    # auto-refreshes; on the slow Windows server it reloads several times. Wait for
    # it to settle so the clicks below land on the loaded list, not a reloading one.
    pag.sleep(6)
    create_tutorial_images()
    # The change list sits just below the "Viewing:" combobox; the first entry is
    # ~67 px below it. Select it.
    cx, cy = pag.locateCenterOnScreen(picture(combo), confidence=0.9)
    pag.moveTo(cx, cy + 67, duration=1)
    pag.click(cx, cy + 67, duration=1)
    pag.sleep(2)
    # Give the selected change a version name (a small input dialog opens, focused).
    find_and_click_picture(name_btn, 'Name Version button not found.', confidence=0.9)
    pag.sleep(2)
    paste_text('Initial waypoint')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)
    # Re-select the change and check that version out (a confirmation dialog opens).
    cx, cy = pag.locateCenterOnScreen(picture(combo), confidence=0.9)
    pag.moveTo(cx, cy + 67, duration=1)
    pag.click(cx, cy + 67, duration=1)
    pag.sleep(1)
    find_and_click_picture('mscolabversionhistory-checkout.png', 'Checkout button not found.', confidence=0.9)
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(2)
    # Filter the list with the "Viewing:" dropdown (switch the change filter).
    find_and_click_picture(combo, 'Viewing dropdown not found.', confidence=0.9)
    pag.sleep(1)
    pag.press('down')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(3)
    # Closing the Version History Window
    pag.hotkey(ALT, 'f4')
    pag.sleep(4)


def _topview_wp():
    # Opening Topview
    find_and_click_picture("msuimainwindow-menubar.png",
                           'Operation menu not found',
                           bounding_box=(40, 0, 80, 20), confidence=0.9)
    select_listelement(1, sleep=1)
    create_tutorial_images()
    # Adding some waypoints to topview
    find_and_click_picture('topviewwindow-ins-wp.png',
                           'Topview insert wp button not found')
    pag.move(-50, 150, duration=1)
    pag.click(interval=2)
    wp1_x, wp1_y = pag.position()
    pag.sleep(1)
    pag.move(65, 65, duration=1)
    pag.click(duration=2)
    # wp2_x, wp2_y = pag.position()
    pag.sleep(1)
    pag.move(-150, 30, duration=1)
    pag.click(duration=2)
    pag.sleep(1)
    pag.move(180, 100, duration=1)
    pag.click(duration=2)
    pag.sleep(3)
    # Closing the topview
    pag.hotkey(ALT, 'f4')
    pag.press('left')
    pag.sleep(1)
    pag.press(ENTER)
    pag.sleep(1)
    return wp1_x, wp1_y


def _chatting():
    # Demonstrating the Chat feature of mscolab. Open it via Operation -> Chat,
    # retrying the timing-sensitive menu navigation until the Send button appears.
    for _ in range(4):
        find_and_click_picture("msuimainwindow-menubar.png",
                               'Operation menu not found',
                               bounding_box=(89, 0, 150, 20), confidence=0.9)
        pag.sleep(2)
        select_listelement(1, sleep=2)
        pag.sleep(2)
        # Capture the just-opened chat window (Ctrl+F) so its template exists before
        # _wait_for looks for it -- on a fresh run nothing creates it earlier, so
        # otherwise _wait_for cannot read the file and reports failure for a window
        # that is actually open (see _adminwindow for the full rationale).
        create_tutorial_images()
        if _wait_for('mscolaboperation-send.png'):
            break
        # A miss here (after _wait_for polled the slow server) is a real
        # navigation miss -- close any stray menu and retry.
        pag.press('esc', presses=3, interval=0.3)
        pag.sleep(1)
    create_tutorial_images()
    chat_message1 = "Hi buddy! What's the next plan? I have marked the points in topview for the dummy operation."
    chat_message2 = 'Hey there user! This is the chat feature of MSCOLAB. You can have a conversation with your '
    # Sending messages. Click the message field (left of the Send button) to focus
    # it, then paste -- the messages contain "'" and "?", which pyautogui mistypes
    # on a German keyboard, and the field is not necessarily focused on open.
    x, y = find_and_click_picture('mscolaboperation-send.png',
                                  'Send (while in chat window) button not found on the screen.',
                                  confidence=0.9)
    pag.click(x - 230, y, duration=1)
    paste_text(chat_message1)
    pag.sleep(1)
    x, y = find_and_click_picture('mscolaboperation-send.png',
                                  'Send button not found on the screen.', confidence=0.9)
    pag.click(x - 230, y, duration=1)
    paste_text(chat_message2)
    pag.press(ENTER)
    pag.sleep(2)
    # Uploading an example image of msui logo.
    pag.moveTo(x, y + 40, duration=2)
    pag.click(x, y + 40, duration=2)
    pag.sleep(1)
    # Native file-open dialog: paste the path (forward slashes are rejected and
    # a backslash cannot be typed on non-US keyboard layouts).
    type_path(EXMPLE_IMAGE_PATH)
    pag.sleep(1)
    pag.moveTo(x, y, duration=2)
    pag.click(x, y, duration=2)
    pag.sleep(2)
    # Searching messages in the chatbox using the search bar
    previous_x, previous_y = find_and_click_picture('mscolaboperation-previous.png',
                                                    'Previous (while in chat window searching'
                                                    ' operation) button not found.', confidence=0.9)
    pag.moveTo(previous_x - 70, previous_y, duration=2)
    pag.click(previous_x - 70, previous_y, duration=2)
    pag.sleep(1)
    search_message = 'chat feature of MSCOLAB'
    paste_text(search_message)
    pag.sleep(1)
    pag.moveTo(previous_x + 82, previous_y, duration=2)
    pag.click(previous_x + 82, previous_y, duration=2)
    pag.sleep(2)
    pag.moveTo(previous_x, previous_y, duration=2)
    pag.click(previous_x, previous_y, duration=2)
    pag.sleep(2)
    # Closing the Chat Window
    pag.hotkey(ALT, 'f4')
    pag.sleep(2)


def _activate_operation():
    # Activate the operation by double-clicking its own entry in the Operations
    # list. The previous approach matched the "Operations" header label and clicked
    # at a fixed offset below it, but that header template is only 13 px tall (the
    # 17 px crop padded it and matched the wrong spot, so the click missed the row).
    op_x, op_y = find_and_click_picture('msuimainwindow-operation-of-john-doe-creator.png',
                                        'Operation entry not found in the operations list',
                                        confidence=0.9)
    pag.doubleClick(op_x, op_y, duration=2)
    pag.sleep(3)
    # Callers offset by "+ 20" from this anchor to hit the row again, so return a
    # point 20 px above the row.
    return op_x, op_y - 20


def _create_operation():
    find_and_click_picture("msuimainwindow-menubar.png",
                           'File menu not found',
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
    # A modal "Creation successful" confirmation pops up after the server creates the
    # operation; wait for it to appear, then dismiss it (otherwise it blocks the
    # following steps).
    pag.sleep(3)
    pag.press(ENTER)
    pag.sleep(2)


def _login_user_after_creation():
    # Login new user
    pag.press('tab', presses=2)
    type_and_key(ENTER, key='tab')
    type_and_key(PASSWORD, key='tab')
    pag.press(ENTER)
    # store userdata
    pag.press('left')
    pag.press(ENTER)


def _create_user():
    find_and_click_picture('mscolabconnectdialog-add-user.png', 'Add User Button not found')
    pag.sleep(4)
    # Capture the now-visible "New User Details" page so the field labels can be located.
    create_tutorial_images()
    # The dialog's tab order chains addUserBtn -> Email -> Password -> Confirm and
    # SKIPS the Username and Fullname fields, so tabbing through the values lands
    # them in the wrong fields and leaves Username/Fullname empty (user creation
    # then fails). Instead, click each field by its (right-aligned) label and type
    # into it. The email is pasted because '@' cannot be typed on a German keyboard.
    fields = [
        ('mscolabconnectdialog-html-head-body-p-align-right-username-p-body-html.png', USERNAME, False),
        ('mscolabconnectdialog-html-head-body-p-align-right-fullname-p-body-html.png', FULLNAME, False),
        ('mscolabconnectdialog-email.png', EMAIL, True),
        ('mscolabconnectdialog-password.png', PASSWORD, False),
        ('mscolabconnectdialog-confirm-password.png', PASSWORD, False),
    ]
    for label, value, paste in fields:
        # Click to the right of the right-aligned label, landing inside its field.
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


def _connect_to_mscolab_url():
    # connect
    find_and_click_picture('msuimainwindow-connect.png',
                           "Connect to Mscolab button not found on the screen.")
    create_tutorial_images()
    # create user on server
    find_and_click_picture('mscolabconnectdialog-http-localhost-8083.png', 'Url not found')
    # Paste the URL instead of typing it: ':' and '/' are mistyped by pyautogui on a
    # German keyboard layout, mangling the URL (e.g. "HTTP.7LOCALHOST.(=") so the
    # connection fails. Clear the field first, then paste the correct URL.
    pag.hotkey(CTRL, 'a')
    pag.sleep(1)
    paste_text(MSCOLAB_URL)
    pag.press(ENTER)
    # update server data
    pag.press('left')
    pag.press(ENTER)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=960,
                        help="estimated time for the tutorial in seconds")
    parser.add_argument("--no-dry-run", action="store_false", dest="dry_run",
                        help="default: no recording")
    args = parser.parse_args()
    start(target=automate_mscolab, duration=args.duration, dry_run=args.dry_run, mscolab=True)
