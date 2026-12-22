# -*  coding: utf-8 -*-
"""

    tutorials.utils
    ~~~~~~~~~~~~~~~

    init of tutorials

    This file is part of MSS.

    :copyright: Copyright 2008-2014 Deutsches Zentrum fuer Luft  und Raumfahrt e.V.
    :copyright: Copyright 2011-2014 Marc Rautenhaus (mr)
    :copyright: Copyright 2016-2026 by the MSS team, see AUTHORS.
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
import subprocess
import platform
import sys
import time
import multiprocessing
import pyautogui as pag
from pyscreeze import ImageNotFoundException as _PyscreezeImageNotFound
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QTimer, QLocale

from mslib.msui import msui
from tutorials.utils import screenrecorder as sr
from tutorials.utils.picture import picture
from tutorials.utils.platform_keys import platform_keys
from mslib.msui.utils.constants import MSUI_CONFIG_PATH

CTRL, ENTER, WIN, ALT = platform_keys()

# pyautogui (0.9.54) re-raises a pyscreeze miss as its own pyautogui.ImageNotFoundException,
# which is not a subclass of pyscreeze's; catch both wherever a miss is expected.
ImageNotFoundException = (_PyscreezeImageNotFound, pag.ImageNotFoundException)


def screen_scale():
    """
    PyAutoGUI utilizes logical coordinates. When capturing screenshots on a Retina display,
    the resulting image is physically larger because each logical point consists of multiple physical pixels.
    Without adjusting for this scaling factor, image recognition will fail to locate the elements.
    """

    app = QApplication.instance()
    if app is not None:
        return app.primaryScreen().devicePixelRatio()
    # fallback: no QApplication running yet
    try:
        logical_width = pag.size()[0]
        screenshot_width = pag.screenshot().size[0]
        return screenshot_width / logical_width if logical_width else 1.0
    except (OSError, PermissionError, AttributeError, TypeError):
        return 1.0


def locate_center_on_screen(pic, region=None, confidence=None, retries=6, retry_wait=2):
    """
    Locate the center of an image on screen and return its coordinates in
    pyautogui's logical point space, corrected for the display scale.

    :param pic: The image file to locate on the screen.
    :param region: Optional region (in screenshot/physical pixels) to search in.
    :param confidence: 0-1 match threshold (needs OpenCV). Captured images rarely
      match the live screen exactly (antialiasing/ClearType, Retina/HiDPI, toggle
      highlight states), so a tolerant threshold is needed; defaults to 0.9.
    :param retries: how many times to re-attempt the match. A view or widget that
      has just opened (or a map still redrawing) may not be on screen yet on the
      first attempt; retrying with a short wait makes location robust against that
      rendering race instead of failing immediately.
    :param retry_wait: seconds to wait between attempts.
    :return: The (x, y) center in logical points.
    :raises ImageNotFoundException: if the image is not found after all retries.
    """
    if confidence is None:
        confidence = 0.9
    scale = screen_scale()
    # A region comes from a view's saved os_screen_region; when that has not been
    # stored yet it is (0, 0, 0, 0). A zero-size region matches nothing, so treat
    # it as "search the whole screen".
    if region and (region[2] <= 0 or region[3] <= 0):
        region = None
    for attempt in range(retries):
        try:
            location = pag.locateCenterOnScreen(pic, region=region, confidence=confidence)
            if location is not None:
                return (location[0] / scale, location[1] / scale)
        except ImageNotFoundException + (OSError,):
            pass
        if attempt + 1 < retries:
            pag.sleep(retry_wait)
    # Region search exhausted: fall back to a full-screen search in case the saved
    # region was stale or offset (the element is on screen, just outside it).
    if region is not None:
        try:
            location = pag.locateCenterOnScreen(pic, region=None, confidence=confidence)
            if location is not None:
                return (location[0] / scale, location[1] / scale)
        except ImageNotFoundException + (OSError,):
            pass
    # Final attempt: let pyautogui raise ImageNotFoundException so callers that
    # catch it (find_and_click_picture, zoom_in, ...) behave as before.
    location = pag.locateCenterOnScreen(pic, region=None, confidence=confidence)
    return (location[0] / scale, location[1] / scale)


def initial_ops():
    """
    Executes the initial operations such as closing all opened windows and showing the desktop.
    """
    pag.sleep(5)
    if sys.platform == "linux" or sys.platform == "linux2":
        pag.hotkey('winleft', 'd')
        print("\n INFO : Automation is running on Linux system..\n")
    elif sys.platform == "darwin":
        pag.hotkey('option', 'command', 'm')
        print("\n INFO : Automation is running on Mac OS..\n")
    elif sys.platform == "win32":
        pag.hotkey('win', 'd')
        print("\n INFO : Automation is running on Windows OS..\n")
    else:
        pag.alert(text="Sorry, no support on this platform!", title="platform Exception", button='OK')


def call_recorder(x_start=0, y_start=0, x_width=int(pag.size()[0]), y_width=int(pag.size()[1]), duration=120,
                  freeze_timeout=60, name=None, automation_ok=None):
    """
    Starts a call recording of the specified area on the screen.

    :param x_start: (optional) The x-coordinate of the starting point for the recording area. Defaults to 0.
    :param y_start: (optional) The y-coordinate of the starting point for the recording area. Defaults to 0.
    :param x_width: (optional) The width of the recording area. Defaults to the width of the screen.
    :param y_width: (optional) The height of the recording area. Defaults to the height of the screen.
    :param duration: (optional) The duration of the recording in seconds. Defaults to 120 seconds.
    :param freeze_timeout: (optional) Stop the recording if the screen does not change for this many
        seconds (the tutorial is stuck). 0 disables the watchdog. Defaults to 60 seconds.
    :param name: (optional) Tutorial name; a recording that finishes cleanly is renamed to <name>_<datetime>.
    :param automation_ok: (optional) multiprocessing.Event set when the automation completed without
        an error; without window detection (Linux/macOS) only then is a recording complete.
    """
    rec = sr.ScreenRecorder(x_start, y_start, x_width, y_width, name=name)
    rec.capture(duration=duration, freeze_timeout=freeze_timeout, automation_ok=automation_ok)
    rec.stop_capture()


def call_msui():
    """
    Calls the main MSS GUI window since operations are to be performed on it only.
    """
    # msui.main() runs argparse.parse_args() on sys.argv. This GUI runs in a
    # multiprocessing (spawn) child, where sys.argv still carries the tutorial's
    # own CLI flags (e.g. --no-dry-run, --duration); msui's parser rejects those
    # and calls sys.exit(2), killing the GUI before any window appears. Reset
    # argv to just the program name so msui parses no unexpected flags.
    sys.argv = sys.argv[:1]
    msui.main(tutorial_mode=True)
    # To use keyboard shortcuts, the relevant window must be active.
    QTimer.singleShot(0, lambda: (msui.mainwindow.raise_(),
                                  msui.mainwindow.activateWindow()))


def _private_tutorial_dir(name):
    """
    Return a private, user-owned directory for a demo server's generated settings and data.

    The servers import the Python settings module generated there, so the directory
    must not be one another user could create first. On Windows the temp directory
    is per user. On Linux/macOS /tmp is shared, so use ~/.cache/mss_tutorials and
    refuse a directory that is a symlink or owned by someone else.
    """
    import stat
    import tempfile
    if sys.platform == "win32":
        base = tempfile.gettempdir()
    else:
        base = os.path.join(os.path.expanduser("~"), ".cache", "mss_tutorials")
    path = os.path.join(base, name)
    os.makedirs(path, mode=0o700, exist_ok=True)
    if sys.platform != "win32":
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode) or st.st_uid != os.getuid():
            raise RuntimeError(f"{path} is not a directory of the current user; remove it and retry.")
        if st.st_mode & 0o077:
            os.chmod(path, 0o700)
    return path


def call_mscolab():
    # The MSColab server refuses to start without a SECRET_KEY of its own (no
    # default -- it signs the login tokens). Provide one via MSCOLAB_SECRET_KEY
    # (which wins over the settings) before the app is imported; a fixed demo key
    # is fine for the throwaway tutorial server. It must be >= 32 characters with
    # enough distinct characters and must not be a published sample value.
    os.environ.setdefault("MSCOLAB_SECRET_KEY",
                          "mss-tutorial-mscolab-demo-secret-key-0123456789-abcdef")
    # The demo server gets its own, tutorial-owned settings and data directory, so
    # the reset + seed below can never touch a developer's real MSColab data
    # (~/mss/colabdata) or database. All paths that DefaultSettings derives from
    # DATA_DIR at class-definition time (database URI, uploads, SSO, operations)
    # are set explicitly; changing DATA_DIR alone would not recompute them.
    import stat
    import shutil as _shutil
    mscdir = _private_tutorial_dir("mscolab_tutorials")
    colabdata = os.path.join(mscdir, "colabdata")

    # The DB seed resets the colabdata directory, which holds git repositories
    # whose packed objects are read-only; on Windows shutil.rmtree then fails with
    # PermissionError and the server never starts. Remove the previous run's data
    # first, clearing the read-only bit so the git objects can be deleted.
    def _rm_readonly(func, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except OSError:
            pass
    if os.path.isdir(colabdata):
        _shutil.rmtree(colabdata, onerror=_rm_readonly)
    # Recreate the (empty) data directory so the seed can create the sqlite
    # database and the per-operation git repositories inside it.
    os.makedirs(colabdata, exist_ok=True)
    settings = {
        "BASE_DIR": mscdir,
        "DATA_DIR": colabdata,
        "OPERATIONS_DATA": os.path.join(colabdata, "filedata"),
        "SSO_DIR": os.path.join(colabdata, "datasso"),
        "UPLOAD_FOLDER": os.path.join(colabdata, "uploads"),
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + os.path.join(colabdata, "mscolab.db"),
    }
    with open(os.path.join(mscdir, "mscolab_settings.py"), "w", encoding="utf-8") as sf:
        for key, value in settings.items():
            sf.write(f"{key} = {value!r}\n")
    # mslib.mscolab.conf imports "mscolab_settings" from sys.path; put ours first.
    # It must not be imported yet (it would keep the user's settings) -- guard it.
    sys.path.insert(0, mscdir)
    sys.modules.pop("mscolab_settings", None)
    if "mslib.mscolab.conf" in sys.modules:
        sys.modules["mslib.mscolab.conf"].mscolab_settings.__dict__.update(settings)
    from mslib.mscolab import mscolab
    from mslib.mscolab.app import create_app
    with create_app().app_context():
        # initialize our seeded example dbase
        mscolab.handle_db_seed()
    mscolab.handle_start()


def _wait_for_wms_server(url="http://127.0.0.1:8081/?service=WMS&request=GetCapabilities&version=1.1.1",
                         timeout=60):
    """Poll the local WMS server until it answers (or *timeout* seconds pass)."""
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                if resp.status == 200:
                    print("mswms demo server is up")
                    return True
        except Exception:
            pag.sleep(1)
    print("WARNING: mswms demo server did not come up within "
          f"{timeout}s; the WMS layer list may be empty.")
    return False


def _wait_for_mscolab_server(url="http://127.0.0.1:8083/status", timeout=120):
    """Poll the local MSColab server until it answers (or *timeout* seconds pass).

    The server resets the colabdata directory, runs DB migrations and seeds demo
    data before it binds, which is slow on Windows; wait for it so the GUI's
    connect step does not race a server that is not up yet.
    """
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                if resp.status == 200:
                    print("MSColab server is up")
                    return True
        except Exception:
            pag.sleep(1)
    print(f"WARNING: MSColab server did not come up within {timeout}s; connect may fail.")
    return False


def call_mswms():
    """
    Seeds the mswms demo data and starts a local WMS server on localhost:8081.

    The default WMS server of the tutorials is http://localhost:8081/ (see
    MSUIDefaultConfig.default_WMS), and the WMS tutorials reference layers by the
    fixed forecast valid/initialisation times of this bundled demo dataset (see
    mslib/mswms/seed.py). The live public server serves current data, so the
    tutorials must use this local demo server to match.
    """
    from pathlib import Path
    from mslib.mswms.seed import DataFiles
    # A private, tutorial-owned directory, so neither a user's own
    # ~/mss/mswms_settings.py (which create_server_config would keep, and which may
    # lack the demo layers) nor a settings file planted by someone else is used.
    mss_dir = Path(_private_tutorial_dir("mswms_tutorials"))
    test_data = mss_dir / "testdata"
    test_data.mkdir(parents=True, exist_ok=True)
    examples = DataFiles(mswms_data_dir=test_data, mswms_server_config_dir=mss_dir)
    examples.create_server_config(detailed_information=True)
    # Generating the demo netCDF is slow, so only do it once. The marker is written
    # after a complete generation, so an interrupted run is redone next time.
    complete = mss_dir / ".testdata_complete"
    if not complete.exists():
        examples.create_data()
        complete.touch()
    # The generated mswms_settings.py lives in mss_dir and must be importable first.
    sys.path.insert(0, str(mss_dir))
    sys.modules.pop("mswms_settings", None)
    from mslib.mswms.wms import APP
    APP.run("127.0.0.1", 8081)


def finish(close_widgets=3):
    """
    Closes all open windows and exits the application.

    This method is used to automate the process of closing all open windows and exiting the application.

    """
    # clean up and close all
    try:
        if sys.platform in ('linux', 'linux2'):
            for _ in range(close_widgets):
                pag.hotkey('altleft', 'f4')
                # pyautogui.ImageNotFoundException shows up when not enough views to close available
                find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
            pag.keyDown('altleft')
            pag.press('tab')
            pag.press('left')
            pag.keyUp('altleft')
            pag.press('q')
            find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
        if sys.platform == 'win32':
            for _ in range(close_widgets):
                pag.hotkey('alt', 'f4')
                # pyautogui.ImageNotFoundException shows up when not enough views to close available
                find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
            pag.hotkey('alt', 'tab')
            pag.press('q')
            find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
        elif sys.platform == 'darwin':
            for _ in range(close_widgets):
                pag.hotkey('command', 'w')
                # pyautogui.ImageNotFoundException shows up when not enough views to close available
                find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
            pag.hotkey('command', 'q')
            find_and_click_picture('messagebox-yes.png', "Yes Button not found", confidence=0.7)
    except Exception:
        print("Cannot automate : Enable Shortcuts for your system or try again")
        raise


def switch_window(presses=1, sleep=1):
    """
    Cycle to another window of the running application.

    This uses the platform's window-switching shortcut, since the key naming
    *and* the semantics differ per OS:

    - Linux/Windows: hold Alt and press Tab ``presses`` times.
    - macOS: press Command+Backtick presses ´ times. ⌘+´ cycles through
      the windows of the frontmost application (Alt+Tab would switch
      applications instead, not the MSUI view windows).

    :param presses: How many windows to advance by (default 1).
    :param sleep: Seconds to sleep afterwards (default 1, 0 to skip).
    """
    if sys.platform == 'darwin':
        for _ in range(presses):
            pag.hotkey('command', '`')
    else:
        pag.keyDown(ALT)
        for _ in range(presses):
            pag.press('tab')
        pag.keyUp(ALT)
    if sleep:
        pag.sleep(sleep)


def focus_window(title, exact=True, sleep=1):
    """
    Bring a top-level MSUI window to the foreground, selected by its title.

    The main window and the view windows (top/side/table/linear) are separate
    top-level windows that overlap, so a fixed click or Alt+Tab cycling lands on
    whichever window happens to be on top -- shortcuts then go to the wrong window
    (e.g. Ctrl+L does nothing in a table view, so the linear view never opens) and
    region-restricted image searches look at a covered window. On Windows, find the
    window by title and raise it via win32. An Alt tap first satisfies Windows'
    foreground-change restriction so SetForegroundWindow from this input-driving
    process is honored. Falls back to Alt+Tab cycling off-win32 or if not found.

    :param title: the window title to match. The main window's title is exactly
      "Mission Support System"; the view windows carry a "<N> <View> - Mission
      Support System - <track>" title, so match those with ``exact=False`` and a
      substring like "Linear View".
    :param exact: match the title exactly (True) or as a substring (False).
    :param sleep: seconds to wait after raising the window (default 1).
    :return: True if a matching window was found and raised, else False.
    """
    if sys.platform == 'win32':
        try:
            import win32gui
            import win32con

            hwnds = []

            def _collect(hwnd, _):
                if win32gui.IsWindowVisible(hwnd):
                    text = win32gui.GetWindowText(hwnd)
                    if (text == title) if exact else (title in text):
                        hwnds.append(hwnd)
                return True

            win32gui.EnumWindows(_collect, None)
            if hwnds:
                hwnd = hwnds[0]
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                pag.press('alt')
                win32gui.SetForegroundWindow(hwnd)
                if sleep:
                    pag.sleep(sleep)
                return True
        except Exception:
            pass
    switch_window(presses=1, sleep=sleep)
    return False


def focus_msui_main_window(sleep=1):
    """
    Bring the MSUI main window (title "Mission Support System") to the foreground so
    main-window shortcuts (Ctrl+L, Ctrl+T, Alt+F4 to quit, ...) and menu-bar clicks
    reach it rather than a view window covering it. See :func:`focus_window`.
    """
    return focus_window('Mission Support System', exact=True, sleep=sleep)


def window_exists(title, exact=False):
    """
    Return True if a visible top-level window whose title matches *title* exists.

    Unlike :func:`focus_window` this only checks for the window (via win32 on
    Windows); it neither raises the window nor falls back to Alt+Tab, so it is safe
    for polling, e.g. waiting for a modal file dialog to close. Off win32 it returns
    False (the callers using it are Windows-only paths).

    :param title: the window title to match.
    :param exact: match the title exactly (True) or as a substring (False).
    """
    if sys.platform != 'win32':
        return False
    try:
        import win32gui

        found = []

        def _collect(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                text = win32gui.GetWindowText(hwnd)
                if (text == title) if exact else (title in text):
                    found.append(hwnd)
            return True

        win32gui.EnumWindows(_collect, None)
        return bool(found)
    except Exception:
        return False


def close_window(confirm=True, sleep=1):
    """
    Close the active window using the platform's shortcut.

    - Linux/Windows: Alt+F4.
    - macOS: Command+W (Alt/Option+F4 does nothing on macOS).

    :param confirm: When True, confirm a follow-up dialog by selecting the
        default button (Left then Enter). Default True.
    :param sleep: Seconds to wait before confirming the dialog (default 1).
    """
    if sys.platform == 'darwin':
        pag.hotkey('command', 'w')
    else:
        pag.hotkey(ALT, 'f4')
    if confirm:
        pag.sleep(sleep)
        pag.press('left')
        pag.press(ENTER)


def _run_automation(target, automation_ok):
    """Run the tutorial automation and flag its successful completion."""
    target()
    automation_ok.set()


def start(target=None, duration=120, dry_run=False, mscolab=False, mswms=False, freeze_timeout=60):
    """
    Starts the automation process.

    :param target: A function representing the target task to be automated. Default is None.
    :param duration: An integer representing the duration of the recording in seconds. Default is 120.
    :param dry_run: A boolean indicating whether to run in dry-run mode or not. Default is False.
    :param mscolab: Start and seed a local MSColab server for the run. Default is False.
    :param mswms: Start and seed a local mswms demo server (localhost:8081) for the run, so the
        WMS tutorials have a reachable server with the expected demo layers. Default is False.
    :param freeze_timeout: Stop the recording if the screen does not change for this many seconds
        (the tutorial is stuck). 0 disables the watchdog. Default is 60.
    :return: None

    Note: Uncomment the line pag.press('q') if recording windows do not close in some cases.
    """
    if platform.system() in ('Linux', 'Darwin'):
        tutdir = "/tmp/msui_tutorials"
        if not os.path.isdir(tutdir):
            os.mkdir(tutdir)
        os.environ["MSUI_CONFIG_PATH"] = tutdir
        os.environ["XDG_CACHE_HOME"] = tutdir
        # makes sure the keyboard is set to US
        os.system("setxkbmap -layout us")
        # The MSColab demo server writes its own tutorial-owned settings and data
        # directory (see call_mscolab), on every platform.

    if target is None:
        return
    # Derive the tutorial name from the file that defines the target (e.g.
    # tutorials/tutorial_wms.py -> "wms"). target.__module__ is "__main__" when the
    # tutorial is run as a script, so use the source filename instead. On a clean
    # finish the recorder renames REC_<datetime> -> <name>_<datetime>.
    src = getattr(getattr(target, "__code__", None), "co_filename", "") or ""
    module_base = os.path.splitext(os.path.basename(src))[0]
    tutorial_name = module_base[len("tutorial_"):] if module_base.startswith("tutorial_") else module_base
    tutorial_name = tutorial_name or None
    p1 = multiprocessing.Process(target=call_msui)
    automation_ok = multiprocessing.Event()
    p2 = multiprocessing.Process(target=_run_automation, args=(target, automation_ok))
    if mscolab is True:
        print("Start and Seed MSColab server")
        p4 = multiprocessing.Process(target=call_mscolab, daemon=True)
        p4.start()
        # Wait until the server is up before the GUI connects (its colabdata reset,
        # DB migration and seeding take ~20 s on Windows).
        _wait_for_mscolab_server()
    if mswms is True:
        print("Start and seed mswms demo server")
        p5 = multiprocessing.Process(target=call_mswms, daemon=True)
        p5.start()
        # Wait until the WMS server answers before the GUI opens: the WMS control
        # fetches the capabilities when the view appears, and a server that is not
        # up yet leaves the layer chooser empty ("No server selected"). The first
        # run generates the demo data before the server starts, which takes a few
        # minutes; later runs reuse it and the server is up within seconds.
        _wait_for_wms_server(timeout=600)

    # Start the recorder only now that the servers are up: waiting for them must not
    # use up its startup deadline (it stops when the GUI does not appear in time).
    if not dry_run:
        p3 = multiprocessing.Process(target=call_recorder,
                                     kwargs={"duration": duration, "freeze_timeout": freeze_timeout,
                                             "name": tutorial_name, "automation_ok": automation_ok})
        p3.start()

    print("\nINFO : Starting Automation.....\n")

    pag.sleep(5)
    initial_ops()
    p1.start()
    p2.start()

    # recording process needs to become joined
    if not dry_run:
        p3.join()
    else:
        # Without a recorder, the run ends when the tutorial has done its work:
        # wait for the automation and then for the GUI it closes.
        p2.join()
        p1.join(30)

    print("\n\nINFO : Automation Completes Successfully!")

    # The recorder has finalized (it stops on GUI close or on the freeze watchdog).
    # Make sure the GUI and automation processes are gone so the run exits promptly
    # instead of hanging while joining a still-open GUI -- e.g. when the automation
    # crashed/stuck and the watchdog ended the recording. On a normal finish these
    # have already exited, so terminate() is a no-op there.
    for proc in (p2, p1):
        if proc.is_alive():
            proc.terminate()
            proc.join(5)

    # pag.press('q') # In some cases, recording windows does not closes. So it needs to ne there.
    sys.exit()


def create_tutorial_images():
    """

    This method `create_tutorial_images` is used to simulate the keyboard key
    combination 'Ctrl + F' and then puts the program to sleep for 1 second.

    """
    if sys.platform == "darwin":
        pag.hotkey(WIN, 'f')
    else:
        pag.hotkey(CTRL, 'f')
    pag.sleep(1)


def get_region(image, region=None):
    """
    Find the region of the given image on the screen.

    :param image: The image to locate on the screen.
    :return: The region of the image found on the screen.
    :rtype: tuple(int, int, int, int)
    """
    if region is not None:
        image_region = pag.locateOnScreen(picture(image), region=region)
    else:
        image_region = pag.locateOnScreen(picture(image))
    return image_region


def click_center_on_screen(pic, duration=2, xoffset=0, yoffset=0, region=None, click=True,
                           confidence=None):
    """
    Clicks the center of an image on the screen.

    :param pic: The image file or partial image file to locate on the screen.
    :param duration: The duration (in seconds) for the click action. Default is 2 seconds.
    :param xoffset: The horizontal offset from the center of the image. Default is 0.
    :param yoffset: The vertical offset from the center of the image. Default is 0.
    :param region: The region on the screen to search for the image. Default is None, which searches the entire screen.
    :param click: Indicates whether to perform the click action. Default is True.
    :param confidence: Optional 0-1 match threshold (needs OpenCV); see
      locate_center_on_screen. None means an exact match.

    :return: None
    """
    x, y = locate_center_on_screen(pic, region=region, confidence=confidence)
    if click:
        pag.click(x + xoffset, y + yoffset, duration=duration)


def select_listelement(steps, sleep=5, key=ENTER):
    """
    Selects an element from a list by moving the cursor downward and pressing a key.

    :param steps: Number of times to move the cursor downward.
    :param sleep: Time to sleep after pressing the key (default is 5 seconds).
    :param key: Key to press after moving the cursor (default is 'ENTER').
    :return: None
    """
    pag.press('down', presses=steps, interval=0.5)
    if key is not None:
        pag.press(key, interval=1)
    pag.sleep(sleep)


def find_and_click_picture(pic_name, exception_message=None, duration=2, xoffset=0, yoffset=0,
                           bounding_box=None, region=None, click=True, confidence=None):
    """

    Finds a specified picture and clicks on it.
    When the image can't be found, an exception is raised and a failure.png image is created

    :param pic_name: The name of the picture to find. This can be a file name or a string pattern.
    :param exception_message: Optional. Custom exception message to be displayed if the picture is not found.
     Defaults to None.
    :param duration: Optional. The duration of the click in seconds. Defaults to 2.
    :param xoffset: Optional. The x-axis offset for the click position. Defaults to 0.
    :param yoffset: Optional. The y-axis offset for the click position. Defaults to 0.
    :param bounding_box: Optional. The bounding box of the image. The image is cropped to. Defaults to None.
    :param region: Optional. The region in which to search for the picture. Defaults to None.
    :param click: Optional. Indicates whether to perform the click action. Defaults to True.
    :param confidence: Optional 0-1 match threshold (needs OpenCV); see
      locate_center_on_screen. Needed on Retina/HiDPI where captured images
      match the screen at ~0.98 rather than exactly. None means an exact match.

    :raises ImageNotFoundException: If the picture is not found.
    :raises OSError: If there is an error while processing the picture.
    :raises Exception: If any other exception occurs.

    :returns: A tuple containing the x and y coordinates of the clicked position.
    """
    pag.sleep(2)
    x, y = (0, 0)
    message = exception_message if exception_message is not None else f"{pic_name} not found"
    # A tuple/list of names gives alternatives for one widget whose image name
    # depends on the locale, e.g. "0,00 °N" -> tableviewwindow-000-degn.png but
    # "0.00 °N" -> tableviewwindow-0-00-degn.png. Each candidate generated in this
    # run is tried on screen in turn; only when all of them miss is it a failure.
    candidates = [pic_name] if isinstance(pic_name, str) else list(pic_name)
    existing = [name for name in candidates if os.path.exists(picture(name))]
    candidates = existing or candidates[:1]
    # locate_center_on_screen (called via click_center_on_screen) applies the
    # tolerant default confidence and retries the match against the rendering race.
    try:
        for index, name in enumerate(candidates):
            try:
                click_center_on_screen(picture(name, bounding_box=bounding_box),
                                       duration, xoffset=xoffset, yoffset=yoffset, region=region, click=click,
                                       confidence=confidence)
                break
            except Exception:
                if index + 1 == len(candidates):
                    raise
        x, y = pag.position()
        pag.sleep(1)
    except Exception:
        filename = os.path.join(MSUI_CONFIG_PATH, "failure.png")
        print(f"\nException: {message} see {filename} for details")
        im = pag.screenshot(region=region)
        im.save(filename)
        raise

    return (x, y)


def click_picture_if_present(pic_name, retries=3, confidence=None):
    """
    Click *pic_name* when it shows up within a few attempts; return whether it did.

    For optional dialogs, e.g. the question to add a server to the saved list,
    which only appears when the settings do not have that entry yet.
    """
    pag.sleep(2)
    try:
        x, y = locate_center_on_screen(picture(pic_name), confidence=confidence, retries=retries)
    except Exception:
        return False
    pag.click(x, y, duration=2)
    pag.sleep(1)
    return True


def load_kml_file(pic_name, file_path, exception_message):
    """
    Loads a KML file using the given picture name and file path.

    :param pic_name: The name of the picture to be found and clicked.
    :param file_path: The path to the KML file.
    :param exception_message: The exception message to be printed and raised if an error occurs.
    :raises ImageNotFoundException: If the specified picture cannot be found.
    :raises OSError: If an error occurs while typing the file path or pressing the ENTER key.
    :raises Exception: If an unknown error occurs.

    """
    try:
        find_and_click_picture(pic_name, exception_message)
        type_path(file_path, key=ENTER, clear=True)
    except Exception:
        print(exception_message)
        raise


def _macos_keystroke(text):
    """
    Type *text* on macOS via AppleScript ``keystroke``.

    Honours the active keyboard layout, unlike pag.typewrite which sends US key
    codes (so '_' / '-' and similar get mangled on non-US layouts). Requires
    Accessibility + Automation permission for the launching app.
    """
    escaped = text.replace('\\', '\\\\').replace('"', '\\"')
    subprocess.run(['osascript', '-e',
                    f'tell application "System Events" to keystroke "{escaped}"'], check=True)


def _linux_clipboard_copy(text):
    """
    Copy *text* to the Linux clipboard via the first available CLI tool.

    Tries ``wl-copy`` (Wayland), then ``xclip`` and ``xsel`` (X11). Returns True
    if a tool succeeded, False if none is installed -- letting the caller fall
    back to typewrite. Each tool reads the text from stdin and (xclip/wl-copy)
    forks to keep owning the selection, so the paste works afterwards.
    """
    candidates = []
    if os.environ.get('WAYLAND_DISPLAY'):
        candidates.append(['wl-copy'])
    candidates += [['xclip', '-selection', 'clipboard'], ['xsel', '--clipboard', '--input']]
    for cmd in candidates:
        try:
            subprocess.run(cmd, input=text, text=True, check=True)
            return True
        except (FileNotFoundError, OSError, subprocess.CalledProcessError):
            continue
    return False


def type_localized(text, key=ENTER, clear=False, interval=0.1):
    """
    Type *text* into the focused field independent of the keyboard layout.

    pag.write/typewrite sends US key codes, which mangle characters such as '_'
    or '-' on non-US layouts -- so a typed filename can come out wrong. macOS
    uses AppleScript keystroke (honours the active layout); Windows and Linux
    paste via the clipboard (Ctrl+V). On Linux this needs a clipboard CLI
    (``wl-copy``, ``xclip`` or ``xsel``); when none is installed it falls back to
    typewrite (fine for CI/Xvfb, which uses a US layout).

    :param text: the text to type.
    :param key: key to press afterwards (default ENTER); None to skip.
    :param clear: select existing content (Ctrl/Cmd+A) before typing.
    :param interval: per-character delay for the typewrite fallback.
    """
    if clear:
        pag.hotkey('command' if sys.platform == 'darwin' else CTRL, 'a')
        pag.sleep(0.5)
    if sys.platform == 'darwin':
        _macos_keystroke(text)
    elif sys.platform == 'win32':
        subprocess.run(['clip'], input=text, text=True, check=False)
        pag.sleep(0.5)
        pag.hotkey(CTRL, 'v')
    elif _linux_clipboard_copy(text):
        pag.sleep(0.5)
        pag.hotkey(CTRL, 'v')
    else:
        pag.typewrite(text, interval=interval)
    pag.sleep(1)
    if key is not None:
        pag.press(key)


def type_path(file_path, key=ENTER, clear=False):
    """
    Enter a filesystem path into the focused field or file dialog, independent
    of the keyboard layout.

    macOS uses the native "Go to Folder" sheet (see macos_enter_path_in_dialog);
    Windows and Linux type the path via type_localized. On Windows the path is
    first normalised to backslashes, which the native dialogs require (and which
    pyautogui cannot type on non-US layouts -- type_localized pastes it via the
    clipboard).

    :param file_path: the path to enter.
    :param key: key to press afterwards (default ENTER); None to skip.
    :param clear: select existing content before entering the path.
    """
    if sys.platform == 'darwin':
        macos_enter_path_in_dialog(file_path)
    else:
        path = os.path.normpath(file_path) if sys.platform == 'win32' else file_path
        type_localized(path, key=key, clear=clear)


def macos_enter_path_in_dialog(file_path):
    """
    Enter ``file_path`` into the macOS native file-open dialog.

    pag.typewrite() sends US key codes, so it mangles paths on non-US keyboards,
    and the Cmd+V paste shortcut is not reliably delivered to the panel's text
    field (it beeps instead of pasting). AppleScript ``keystroke`` honours the
    active keyboard layout and needs neither the clipboard nor Cmd+V.

    Requires Accessibility permission for the app that launches the tutorial
    (System Settings > Privacy & Security > Accessibility); without it macOS
    rejects the keystrokes with osascript.

    Requires Automation permission for the app that launches the tutorial
    (System Settings > Privacy & Security > Automation); without it macOS
    rejects the keystrokes with osascript.
    """
    def osa(applescript):
        subprocess.run(['osascript', '-e', applescript], check=True)

    # open the "Go to Folder" sheet, type the path, then confirm twice
    # (first Return accepts "Go to Folder", second accepts the open panel).
    osa('tell application "System Events" to keystroke "g" using {command down, shift down}')
    pag.sleep(2.5)  # wait for sheet to fully open
    _macos_keystroke(file_path)
    pag.sleep(0.8)
    osa('tell application "System Events" to keystroke return')
    pag.sleep(0.8)
    osa('tell application "System Events" to keystroke return')
    pag.sleep(1)


def change_color(pic_name, exception_message, actions, interval=2, sleep_time=2):
    """
    Changes the color of the specified picture and performs the given actions.
    """
    try:
        click_center_on_screen(picture(pic_name), interval)
        pag.sleep(sleep_time)
        actions()
    except Exception:
        print(f"\nException: {exception_message}")
        raise


def select_color(open_pic, color_name, exception_message=None, region=None, confidence=None):
    """
    Open the predefined-swatch color dialog (CustomColorDialog) and click the
    swatch named ``color_name`` by locating its captured image on screen.

    This relies on create_tutorial_images() having captured the swatches as
    ``colorselectdialog-<color_name>.png`` (see CustomColorDialog), so the cursor
    goes to e.g. "red" wherever the dialog happens to open.

    :param open_pic: Image of the dock button that opens the color dialog.
    :param color_name: Friendly swatch name, e.g. "red", "blue", "green".
    :param exception_message: Optional message if ``open_pic`` is not found.
    :param region: Optional region applied to BOTH the open-button click and the
        swatch click (e.g. the view window's screen region). Constraining the
        swatch search avoids matching a same-colored preview button elsewhere.
        ``create_tutorial_images()`` always captures globally; ``region`` only
        bounds the on-screen clicks.
    :param confidence: Optional 0-1 match threshold (needs OpenCV); see
      locate_center_on_screen. None means an exact match.
    """
    # open the color dialog
    find_and_click_picture(open_pic,
                           exception_message or f"{open_pic} not found", region=region, confidence=confidence)
    pag.sleep(1)
    # capture the swatch images now that the dialog is visible
    create_tutorial_images()
    pag.sleep(1)
    # click the named swatch
    find_and_click_picture(f"colorselectdialog-{color_name}.png",
                           f"Color '{color_name}' not found in color dialog", region=region)


def zoom_in(pic_name, exception_message, move=(379, 205), dragRel=(70, 75), region=None, confidence=None):
    """
    This method locates a given picture on the screen, clicks on it, moves the mouse cursor,
    performs a drag motion, waits for 5 seconds, and raises an exception if the picture is not found

    :param pic_name: The name of the picture to locate on the screen.
    :param exception_message: The message to be displayed in case the picture is not found.
    :param move: The amount to move the mouse cursor horizontally and vertically after clicking on the picture.
     Defaults to (379, 205).
    :param dragRel: The amount to drag the mouse cursor horizontally and vertically after moving.
     Defaults to (70, 75).
    :param region: The specific region of the screen to search for the picture.
    :param confidence: Optional 0-1 match threshold (needs OpenCV); see
      locate_center_on_screen. None means an exact match.
     Defaults to None, which means the entire screen will be searched.
    """
    try:
        x, y = locate_center_on_screen(picture(pic_name), region=region, confidence=confidence)
        pag.click(x, y, interval=2)
        pag.move(move[0], move[1], duration=1)
        pag.dragRel(dragRel[0], dragRel[1], duration=2)
        pag.sleep(5)
    except ImageNotFoundException:
        print(f"\nException: {exception_message}")
        raise


def panning(pic_name, exception_message, moveRel=(400, 400), dragRel=(-100, -50), region=None,
            confidence=None):
    """
    Executes panning action on the screen.

    :param pic_name: The name of the picture file to locate on the screen.
    :param exception_message: The message to display in case of exceptions.
    :param moveRel: The relative movements to be made after clicking on the picture. Defaults to (400, 400).
    :param dragRel: The relative movements to be made during the dragging action. Defaults to (-100, -50).
    :param region: The region of the screen to search for the picture. Defaults to None.
    :param confidence: Optional 0-1 match threshold (needs OpenCV); see
      locate_center_on_screen. None means an exact match.
    """
    try:
        x, y = locate_center_on_screen(picture(pic_name), region=region, confidence=confidence)
        pag.click(x, y, interval=2)
        pag.moveRel(moveRel[0], moveRel[1], duration=1)
        pag.dragRel(dragRel[0], dragRel[1], duration=2)
    except Exception:
        print(f"\nException: {exception_message}")
        raise


def type_and_key(value, interval=0.1, key=ENTER):
    """
    Replace the focused field's content with *value*, then press *key*.

    A canonical dot-decimal numeric string (e.g. '90.00') is reformatted to the
    current locale's decimal separator first (e.g. '90,00' under a German/French
    locale); non-numeric strings are passed through. The actual typing is
    delegated to type_localized, so it clears the field (Cmd+A on macOS, Ctrl+A
    elsewhere) and enters the text independent of the keyboard layout.

    :param value: the value to type (locale-formatted if numeric).
    :param interval: per-character delay for the Linux typewrite fallback.
    :param key: key to press afterwards (default ENTER).
    """
    try:
        # preserve the number of decimal places from the canonical string
        decimals = len(value.split('.')[1]) if '.' in value else 0
        value = QLocale().toString(float(value), 'f', decimals)
    except (ValueError, TypeError, AttributeError):
        pass
    type_localized(value, key=key, clear=True, interval=interval)


def move_window(os_screen_region, x_drag_rel, y_drag_rel, x_mouse_down_offset=100):
    """

    Move the window to a new position.

    :param os_screen_region: A tuple containing the screen region of the window to be moved.
      It should have the format (x, y, w, h), where x and y are the coordinates of the top-left
      corner of the window, and w and h are the width and height of the window, respectively.
    :param  x_drag_rel: The amount to drag the window horizontally relative to its current position.
      Positive values will move the window to the right, while negative values will move it
      to the left.
    :param y_drag_rel: The amount to drag the window vertically relative to its current position.
      Positive values will move the window down, while negative values will move it up.
    :param x_mouse_down_offset: The offset from the left corner of the window where the mouse button
      will be pressed.
      This is useful to avoid clicking on any buttons or icons within the window. The default value is 100.

    Example usage:
    os_screen_region = (100, 200, 800, 600)
    x_drag_rel = 100
    y_drag_rel = 50
    move_window(os_screen_region, x_drag_rel, y_drag_rel)

    This will move the window located at (100, 200) to a new position that is 100 pixels to the right and 50 pixels
    down from its current position.

    """
    x, y = os_screen_region[0:2]
    # x, y is left corner where the msui logo is
    pag.mouseDown(x + x_mouse_down_offset, y - 10, duration=10)
    pag.sleep(1)
    pag.dragRel(x_drag_rel, y_drag_rel, duration=2)
    pag.mouseUp()


def move_and_setup_layerchooser(os_screen_region, x_move, y_move, x_drag_rel, y_drag_rel, x_mouse_down_offset=220,
                                drag_to=None):
    """

    Move and set up the layer chooser in a given screen region.

    :param os_screen_region: The screen region where the actions will be performed.
    :param x_move: The horizontal distance to move the mouse cursor.
    :param y_move: The vertical distance to move the mouse cursor.
    :param x_drag_rel: The horizontal distance to drag the mouse cursor relative to its current position.
    :param y_drag_rel: The vertical distance to drag the mouse cursor relative to its current position.
    :param x_mouse_down_offset (optional):  The offset from the left corner of the window where the mouse button
      will be pressed. This is useful to avoid clicking on any buttons or icons within the window. Defaults to 220.
    :param drag_to (optional): An absolute (x, y) screen target. When given, the grabbed title bar is dragged to
      that absolute position (pag.dragTo) instead of by the relative (x_drag_rel, y_drag_rel). This lands the
      dialog deterministically regardless of where it opened -- the grab point is image-relative to the dialog,
      so its offset from the dialog edge is constant.


    Example Usage:
    move_and_setup_layerchooser((0, 0, 1920, 1080), 100, -50, 200, 100, x_mouse_down_offset=300)
    move_and_setup_layerchooser((0, 0, 1920, 1080), -50, 0, 100, 200)

    """
    # Search the whole screen: the layer chooser is its own window and may open
    # outside the topview's region, so restricting the search to os_screen_region
    # can miss it (or raise a size error when that region runs off-screen).
    # Keep the default local demo server (localhost:8081): its fixed 2012 demo
    # data matches the forecast valid/initialisation times the tutorials look
    # for. (Do not retype a public URL here -- that serves current data and the
    # date-specific layer templates would no longer match.)
    find_and_click_picture('multilayersdialog-http-localhost-8081.png',
                           'Url not found')
    try:
        find_and_click_picture('multilayersdialog-get-capabilities.png',
                               'Get capabilities not found')
    except Exception:
        # The get-capabilities button image match is flaky (it can render
        # slightly differently, ~0.91 confidence). The URL field is still
        # focused from the click above, so pressing Enter requests the
        # capabilities as a fallback. (Catch broadly: pyautogui raises its own
        # ImageNotFoundException class, distinct from pyscreeze's.)
        pag.press(ENTER)
    pag.move(x_move, y_move, duration=1)
    if drag_to is not None:
        pag.dragTo(drag_to[0], drag_to[1], duration=2, button='left')
    else:
        pag.dragRel(x_drag_rel, y_drag_rel, duration=2)
    # Give the capabilities request time to return and the layer list to populate
    # and settle, so a template grabbed right after this matches the live dialog.
    pag.sleep(4)


def show_other_widgets():
    """
    Displays other widgets in the application.

    This method shows the sideview, linearview, and topview of the application.
    It cycles through the application windows using the platform-aware
    :func:`switch_window` helper.

    Example usage:
    show_other_widgets()

    """
    # show sideview
    switch_window(presses=2)
    # show linearview also
    switch_window(presses=1, sleep=0)
    # show topview also
    switch_window(presses=3)


def bring_main_window_to_front():
    # activate the MSUI main window.
    if sys.platform == 'darwin':
        pag.hotkey(WIN, 'up')
    else:
        pag.hotkey(CTRL, 'up')
    pag.sleep(1)


def msui_full_screen_and_open_first_view(view_cmd='h'):
    """
    Open the first view and go full screen in MSUI.

    :param view_cmd: The command to open the view (default is 'h' for Home).
    :type view_cmd: str

    :return: None
    """
    pag.sleep(1)
    if view_cmd is not None:
        # The view shortcut is window-scoped
        bring_main_window_to_front()
        pag.hotkey(CTRL, view_cmd)
        pag.sleep(1)
    create_tutorial_images()
    pag.sleep(2)


def add_waypoints_to_topview(os_screen_region):
    # enable adding waypoints
    find_and_click_picture('topviewwindow-ins-wp.png',
                           'Clickable button/option not found.',
                           region=os_screen_region)
    # Adding waypoints for demonstrating remote sensing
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
    pag.sleep(2)


def find_and_click_picture_retry(pic_name, exception_message=None, retries=4, settle=3,
                                 regenerate=True, **kwargs):
    """
    Like find_and_click_picture, but retries when the match fails.

    WMS layer-chooser dialogs keep redrawing while their capabilities load
    asynchronously, so a freshly grabbed template can briefly mismatch the
    still-settling live dialog (the match drops below pyautogui's strict default
    confidence and the click fails). This regenerates the templates
    (create_tutorial_images) and waits *settle* seconds between attempts, so the
    click succeeds once the dialog stops changing.

    :param pic_name: template to find and click.
    :param exception_message: message/exception text on final failure.
    :param retries: number of attempts.
    :param settle: seconds to wait between attempts.
    :param regenerate: refresh the tutorial images before each attempt.
    :param kwargs: forwarded to find_and_click_picture (region, bounding_box, ...).
    :returns: the (x, y) clicked position.
    """
    last_exc = None
    for attempt in range(retries):
        if regenerate:
            create_tutorial_images()
        try:
            return find_and_click_picture(pic_name, exception_message, **kwargs)
        except Exception as exc:
            last_exc = exc
            pag.sleep(settle)
    raise last_exc if last_exc is not None else Exception(
        exception_message or f"{pic_name} not found")


def maximize_window():
    """
    Maximize the active window via its system menu (Alt+Space, then 'x').

    Uses the window system menu rather than the Win+Up shortcut, which is handled
    by the shell and does not work on the freshly created desktop used by
    run_isolated. macOS has no window system menu (Option+Space does nothing), so
    there the frontmost window is resized to the screen via System Events (needs
    the Accessibility permission the tutorials already require on macOS).
    """
    if sys.platform == 'darwin':
        width, height = pag.size()
        menubar = 25
        subprocess.run(['osascript', '-e',
                        'tell application "System Events" to tell (first process whose frontmost is true) '
                        f'to tell front window to set {{position, size}} to '
                        f'{{{{0, {menubar}}}, {{{width}, {height - menubar}}}}}'], check=False)
        pag.sleep(2)
        return
    pag.hotkey(ALT, 'space')
    pag.sleep(1)
    pag.press('x')
    pag.sleep(2)


def minimize_window():
    """
    Minimize the active window via its system menu (Alt+Space, then 'n').

    See maximize_window for why the system menu is used instead of Win+Down. On
    macOS the standard Command+M minimizes the active window.
    """
    if sys.platform == 'darwin':
        pag.hotkey('command', 'm')
        pag.sleep(2)
        return
    pag.hotkey(ALT, 'space')
    pag.sleep(1)
    pag.press('n')
    pag.sleep(2)


def waypoint_screen_positions(view_image, anchor_bbox, region=None):
    """
    Map the detected waypoint dots in *view_image* to on-screen coordinates.

    The waypoint dots sit on the plot's data area, whose background changes once
    a WMS layer finishes painting, so matching the salmon dots directly against
    the screen is racy (the saved image may be captured before the layer paints).
    Instead we locate a *background-independent* anchor -- a crop of the saved
    image containing black-on-white chrome such as the plot title or the pressure
    axis labels, which the WMS layer never covers -- to obtain a reliable
    image->screen translation, then apply that offset to the dot image-coords.

    The view images are 1:1 with the widget, so once the anchor pins down the
    plot's screen position the dot coordinates follow by a pure translation.

    :param view_image: e.g. 'sideviewwindow-vertical-flight-profile.png'.
    :param anchor_bbox: (x0, y0, x1, y1) crop of stable chrome within the image.
    :param region: optional screen region to search the anchor in.
    :return: list of (x, y) screen coordinates, one per detected dot (left to
      right); empty if no dots are found.
    :raises Exception: if the anchor cannot be located on screen.
    """
    dots = detect_waypoint_dots(view_image)
    if not dots:
        return []
    anchor = picture(view_image, bounding_box=anchor_bbox)
    loc = (pag.locateCenterOnScreen(anchor, region=region) if region is not None
           else pag.locateCenterOnScreen(anchor))
    if loc is None:
        raise Exception(f'anchor {anchor_bbox} not found for {view_image}')
    ax = (anchor_bbox[0] + anchor_bbox[2]) / 2
    ay = (anchor_bbox[1] + anchor_bbox[3]) / 2
    off_x, off_y = loc[0] - ax, loc[1] - ay
    # Image/screenshot pixels -> pyautogui's logical points (HiDPI/Retina scale).
    scale = screen_scale()
    return [(int((x + off_x) / scale), int((y + off_y) / scale)) for (x, y) in dots]


def zoom_out_map(zoom_button_image, view_image, anchor_bbox, region=None,
                 factor=1.5, exception_message='Zoom button not found'):
    """
    Zoom the top-view map OUT by *factor*, centered on the map.

    Used to reveal a waypoint just outside the current view -- e.g. Kiruna at
    67.8 N is north of the Europe map edge (65 N); the European waypoints are
    already visible, so zooming out around the map centre expands the view
    symmetrically (lat 35..65 -> ~27..73 at factor 1.5) and brings Kiruna in.

    The matplotlib zoom tool zooms out with the RIGHT button by rubber-banding a
    rectangle that the current view is compressed into; a *centered* box sized
    1/factor of the map's data area expands the view by *factor* equally in both
    axes (so the equal-aspect basemap does not skew it -- an off-centre waypoint
    box instead pushes the view away from the waypoints, missing the north).

    :param zoom_button_image: template of the zoom toolbar button.
    :param view_image: clean top-view image (used to find the map frame + anchor).
    :param anchor_bbox: (x0, y0, x1, y1) crop of stable chrome in view_image.
    :param region: screen region of the top-view window.
    :param factor: zoom-out factor (>1); the view extent grows by this factor.
    """
    x0, y0, x1, y1 = detect_map_frame(view_image)
    anchor = picture(view_image, bounding_box=anchor_bbox)
    loc = (pag.locateCenterOnScreen(anchor, region=region) if region is not None
           else pag.locateCenterOnScreen(anchor))
    if loc is None:
        raise Exception(f'anchor {anchor_bbox} not found for {view_image}')
    off_x = loc[0] - (anchor_bbox[0] + anchor_bbox[2]) / 2
    off_y = loc[1] - (anchor_bbox[1] + anchor_bbox[3]) / 2
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half_w, half_h = (x1 - x0) / (2 * factor), (y1 - y0) / (2 * factor)
    # Image/screenshot pixels -> pyautogui's logical points (HiDPI/Retina scale).
    scale = screen_scale()
    left, right = int((cx - half_w + off_x) / scale), int((cx + half_w + off_x) / scale)
    top, bottom = int((cy - half_h + off_y) / scale), int((cy + half_h + off_y) / scale)
    # Activate the zoom tool, then rubber-band the centered box with the RIGHT
    # button (zoom out).
    find_and_click_picture(zoom_button_image, exception_message, region=region)
    pag.moveTo(left, top, duration=1)
    pag.dragTo(right, bottom, duration=2, button='right')
    pag.sleep(5)


def add_waypoint_via_tableview(name=None, lat=None, lon=None, region=None):
    """
    Append a waypoint to the flight track via the Table View, by name or coords.

    The new waypoint becomes the LAST one (and shows in the top view, which
    shares the flight track). Pass either *name* -- a known location from the MSS
    'locations' config (e.g. "Kiruna"), resolved to its coordinates -- or an
    explicit *lat*/*lon*. Setting the coordinates makes MSS auto-fill the location
    name when they match a known location, so a named waypoint ends up labelled.

    The Table View must already be open, maximized and focused. The "insert"
    button is Add-Waypoint-To-Flight-Track: it inserts behind the current
    selection, so we first jump to the last row (Ctrl+End); the new row then
    becomes the last one and is auto-selected at its Location cell, from where we
    key across to the Lat/Lon cells (columns 1 and 2) and type the values.
    Because we edit the last row, committing with Enter cannot push the selection
    to a row below it.

    :param name: location name resolved via config_loader('locations').
    :param lat: latitude (used when name is None).
    :param lon: longitude (used when name is None).
    :param region: screen region of the table view window.
    """
    from mslib.msui.utils.config import config_loader
    from PyQt5.QtCore import QLocale
    if name is not None:
        locations = config_loader(dataset='locations')
        if name not in locations:
            raise Exception(f'unknown location {name!r}: not in the MSS locations config')
        lat, lon = locations[name]
    if lat is None or lon is None:
        raise Exception('add_waypoint_via_tableview needs a known name or both lat and lon')

    # The table view parses cell input with QLocale, so the decimal separator must
    # match the system locale (e.g. a comma on a German Windows) -- otherwise a
    # '.' is read as a thousands separator and the value is rejected.
    decimal_point = QLocale().decimalPoint()
    lat_str = f'{lat}'.replace('.', decimal_point)
    lon_str = f'{lon}'.replace('.', decimal_point)

    # Focus the table and select the last row so the new waypoint is appended.
    # A click ~50 px below the top hits a data row rather than the column header.
    pag.click(200, 120, duration=1)
    pag.sleep(1)
    pag.hotkey(CTRL, 'end')
    pag.sleep(1)
    find_and_click_picture('tableviewwindow-insert.png',
                           'Table view insert/add-waypoint button not found',
                           region=region)
    pag.sleep(1)
    # Key over to the Lat (column 1) then Lon (column 2) cell and type the values;
    # F2 opens the cell editor, type_and_key selects-all + types + commits (Enter).
    pag.press('right')
    pag.press('f2')
    type_and_key(lat_str)
    pag.sleep(1)
    pag.press('right')
    pag.press('f2')
    type_and_key(lon_str)
    pag.sleep(1)


def detect_waypoint_dots(view_image):
    """
    Locate the flight-track waypoint dots in a tutorial view image.

    MSS renders the waypoints as salmon (RGB 255, 127, 127) dots with a small
    black number, on top of the side-view profile or the top-view map. This
    returns their centre coordinates (x, y) within the image, sorted left to
    right -- which, for the side view, is the waypoint order.

    :param view_image: Name of a view image in the tutorial_images directory,
      e.g. 'sideviewwindow-vertical-flight-profile.png'.
    :return: A list of (x, y) integer centre coordinates, sorted by x.
    """
    import numpy as np
    from scipy import ndimage
    from PIL import Image
    arr = np.asarray(Image.open(picture(view_image)).convert('RGB')).astype(int)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    # The waypoint markers are salmon: ~(255, 127, 127) round dots in the side
    # view, and lighter ~(255, 152, 152) number boxes in the top view.
    mask = (r >= 250) & (g >= 118) & (g <= 162) & (b >= 118) & (b <= 162)
    labels, count = ndimage.label(mask)
    sizes = ndimage.sum(mask, labels, range(1, count + 1))
    centres = ndimage.center_of_mass(mask, labels, range(1, count + 1))
    dots = [(int(x), int(y)) for (y, x), size in zip(centres, sizes) if size >= 6]
    return sorted(dots)


def detect_map_frame(view_image):
    """
    Return the (x0, y0, x1, y1) image bbox of a top-view map's axes frame.

    The map is bounded by a dark rectangle (the matplotlib axes spines). This
    finds the outermost full-height/full-width dark lines, i.e. the plot box, so
    callers can work in map-data coordinates (e.g. to centre a zoom).
    """
    import numpy as np
    from PIL import Image
    arr = np.asarray(Image.open(picture(view_image)).convert('RGB'))
    h, w, _ = arr.shape
    dark = arr.mean(axis=2) < 80
    cols = [x for x in range(w) if dark[:, x].sum() > h * 0.5]
    rows = [y for y in range(h) if dark[y, :].sum() > w * 0.5]
    if not cols or not rows:
        raise Exception(f'map frame not found in {view_image}')
    return (min(cols), min(rows), max(cols), max(rows))


def paste_text(text):
    """
    Enter arbitrary text into the focused field, layout-independently.

    On Windows the text is pasted via the clipboard instead of typed, so
    characters pyautogui cannot produce on a non-US keyboard layout work too --
    e.g. '@' is AltGr+Q on a German layout and pag.typewrite would send Shift+2
    (a '"'), mangling an email address. On other platforms the text is typed.

    :param text: The text to enter (no trailing key press).
    """
    if sys.platform == 'win32':
        subprocess.run('clip', input=text, text=True, shell=True, check=False)
        pag.sleep(1)
        pag.hotkey(CTRL, 'v')
    else:
        pag.typewrite(text, interval=0.1)
    pag.sleep(1)
