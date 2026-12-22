"""
    msui.tutorials.screenrecorder
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This python script is meant for recording the screens while automated  tutorials are running.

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
import numpy as np
import cv2
import datetime
import os
import sys
import time
import mss
import pyautogui
import shutil
from PyQt5 import QtWidgets
from tutorials.utils.cursor import Xcursor
from sys import platform
from PIL import Image


def _count_mss_windows():
    """
    Count visible MSS GUI top-level windows on the current desktop (Windows only).

    Lets the recorder stop as soon as the tutorial closes the GUI, instead of
    running for the full fixed duration and then being killed mid-write when the
    isolated-desktop launcher tears the session down. Returns None on non-Windows
    platforms, where the caller falls back to the duration limit.
    """
    if platform != 'win32':
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    titles = []

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if "Mission Support System" in buf.value or "MSUI" in buf.value:
                    titles.append(buf.value)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return len(titles)


def gui_available():
    """
    Probe whether the installed OpenCV build has highgui (GUI) support.

    Some builds (notably several conda-forge OpenCV packages on Windows) ship
    without highgui, so cv2.imshow/namedWindow/waitKey raise
    "The function is not implemented". Recording to file via cv2.VideoWriter
    does not need highgui, so we detect this once and skip the live preview
    window when it is unavailable.
    """
    try:
        probe = "__mss_gui_probe__"
        cv2.namedWindow(probe, cv2.WINDOW_NORMAL)
        cv2.destroyWindow(probe)
        return True
    except cv2.error:
        return False


class ScreenRecorder:
    """
    This is the screen recording class which helps to record the screen.
    """
    def __init__(self, x_start=None, y_start=None, sc_width=None, sc_height=None, name=None):
        """
        The constructor sets the FPS, codecs, VideoWriter object, filename, and directory
        for the recording of the screen.

        :param name: tutorial name; when the tutorial finishes cleanly (closes its GUI)
            the recording is renamed from REC_<datetime> to <name>_<datetime>.
        """
        self.record = True
        # Tutorial name and a flag set when the GUI closes cleanly, used to rename a
        # successful recording from REC_<datetime> to <name>_<datetime>.
        self.tutorial_name = name
        self.finished_cleanly = False
        # No live-preview window: the tutorials drive the GUI automatically, and a
        # preview window would be captured in the recording, become an alt+tab
        # target, and -- worst -- catch the 'q' that finish() presses to close a
        # view, stopping the recorder early (and without the clean-finish rename).
        # Recording goes straight to file; the loop paces itself with time.sleep.
        self.gui = False
        self.app = QtWidgets.QApplication(sys.argv)
        screen = self.app.primaryScreen()
        if x_start is None and y_start is None:
            self.x_start = 0
            self.y_start = 0
        else:
            self.x_start = x_start
            self.y_start = y_start
        if sc_width is None and sc_height is None:
            self.width = screen.size().width()
            self.height = screen.size().height()
        else:
            self.width = sc_width
            self.height = sc_height
        self.fps = self.get_fps()
        self.codec = cv2.VideoWriter_fourcc(*"mp4v")
        current_time = datetime.datetime.now().strftime('%d-%m-%Y_%H-%M-%S')
        self.file_name = f'REC_{current_time}.mp4'
        # Write into tutorials/recordings (module-relative, independent of the
        # current working directory) so output always lands in the gitignored
        # location regardless of where the tutorial is launched from.
        self.recordings_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "recordings")
        final_path = os.path.join(self.recordings_dir, self.file_name)
        try:
            os.makedirs(self.recordings_dir, exist_ok=True)
        except OSError:
            print(f"Directory {self.recordings_dir!r} cannot be created")
        self.recorded_video = cv2.VideoWriter(final_path, self.codec, self.fps, ((self.width - self.x_start),
                                                                                 (self.height - self.y_start)))
        self.window_name = "Screen Recorder : MSS"
        if self.gui:
            cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(self.window_name, 480, 480)
            cv2.moveWindow(self.window_name, self.width - 480, 0)
        else:
            print("INFO : OpenCV highgui is unavailable; recording to file without a live preview window.")

    def get_fps(self):
        """
        This method helps to get the Frames in one second according to the loop time and your
        screen refresh rate of your monitor (if considerable in the program) and sets the FPS.
        """
        with mss.mss() as sct:
            bbox = {"top": self.y_start, "left": self.x_start, "width": self.width - self.x_start,
                    "height": self.height - self.y_start}
            fps = 0
            last_time = time.time()
            while time.time() - last_time < 1:
                img = sct.grab(bbox)
                fps += 1
                img_np = np.asarray(img)
                if self.gui:
                    cv2.imshow("Frame Test Window", img_np)
        if self.gui:
            cv2.destroyWindow("Frame Test Window")

        return fps

    def capture(self, duration=120, freeze_timeout=60, automation_ok=None):
        """
        Captures the frames of the screen at the rate of fps frames/second and writes into the
        video writer object with the defined fourcc, codec and colour format.

        :param duration: maximum recording length in seconds (fallback cap).
        :param freeze_timeout: if > 0, stop and finalize the recording once the
            screen has not changed for this many seconds after the GUI appeared
            (a watchdog for a stuck/crashed tutorial). Default 60; it must clear
            the longest legitimate idle/WMS-load stretch (views has ~15 s idle
            periods), while a real hang stays frozen indefinitely. Set 0 to off.
        :param automation_ok: optional multiprocessing.Event, set when the automation
            completed without an error. Without window detection (Linux/macOS) a
            recording that reaches *duration* is complete only when it is set.
        """
        ini_time_for_now = datetime.datetime.now()
        future_date_after_120seconds = ini_time_for_now + datetime.timedelta(seconds=duration)
        if platform == 'linux' or platform == 'linux2':
            cursor = Xcursor()
            cursor_imgarray = cursor.getCursorImageArray()
            cursor.saveImage(cursor_imgarray, 'cursor_image.png')
            mouse_pointer = Image.open('cursor_image.png')
            width, height = mouse_pointer.size
        elif platform == 'win32' or platform == 'darwin':
            # Resolve the bundled cursor image relative to this module, not the
            # current working directory (the recorder runs in a separate process
            # whose cwd is the MSS root, where '../pictures' does not exist).
            cursor_path = os.path.join(os.path.dirname(__file__), os.pardir, 'pictures', 'cursor_image.png')
            try:
                mouse_pointer = Image.open(cursor_path)
                width, height = mouse_pointer.size
            except OSError:
                print(f'Cursor image not found at {cursor_path}; recording without a cursor overlay.')
                mouse_pointer = None
                width, height = None, None
        else:
            print('Not supported in this platform')
            mouse_pointer = None
            width, height = None, None
        with mss.mss() as sct:
            bbox = {"top": self.y_start, "left": self.x_start, "width": self.width - self.x_start,
                    "height": self.height - self.y_start}
            self.start_rec_time = time.time()
            frame_time_ms = 1000 / self.fps
            frames = 0
            # Stop the recording as soon as the MSS GUI windows close (Windows):
            # main_seen flips true once the GUI has appeared, after which a count
            # of zero means the tutorial finished (or the user closed it).
            main_seen = False
            # On Windows we can tell when the GUI window appears and closes; on other
            # platforms we cannot, so there we record from the start as before.
            win_detect = platform == 'win32'
            last_win_check = 0.0
            # Freeze watchdog: a downsampled copy of the last sampled frame and
            # the time the screen first stopped changing.
            last_frame_small = None
            frozen_since = None
            print(f"Starting to record with FPS value {self.fps} ...")
            while self.record:
                if platform == 'win32' or platform == 'darwin':
                    x, y = pyautogui.position()
                elif platform == 'linux':
                    x, y = pyautogui.size()[0] - 1, pyautogui.size()[1] - 1
                    # Fixed mouse pointer in linux at this coordinate. Throwing error of some kind.
                    # Hence, the mouse pointer is not visible in the recordings but is at a fixed place.
                    # Alternatively if you just record anything running screenrecorder.py directly this
                    # pyautogui.position() works perfectly in any operating system.(ofcourse you need to change the
                    # code by removing this platform thing). But when tutorials are called, it
                    # is throwing some untraceable error in Linux.
                img = Image.frombytes("RGBA", sct.grab(bbox).size, sct.grab(bbox).bgra, "raw", "RGBA")
                if mouse_pointer is not None:
                    img.paste(mouse_pointer, (x, y, x + width, y + height), mask=mouse_pointer)
                img_np = np.array(img)
                img_final = cv2.cvtColor(img_np, cv2.COLOR_RGBA2RGB)
                # MSS window bookkeeping (Windows only): note when the GUI appears and
                # when it closes. Poll faster before it appears so the black
                # application-launch screen at the start is trimmed promptly.
                now = time.time()
                if now - last_win_check >= (1.0 if main_seen else 0.3):
                    last_win_check = now
                    n_mss = _count_mss_windows()
                    if n_mss:
                        if not main_seen:
                            main_seen = True
                            # Begin recording here: reset the timing baseline so the FPS
                            # pacing and the duration cap count from the moment the GUI
                            # appeared, dropping the black application-launch intro.
                            self.start_rec_time = time.time()
                            frames = 0
                            future_date_after_120seconds = (
                                datetime.datetime.now() + datetime.timedelta(seconds=duration))
                    elif n_mss == 0 and main_seen:
                        # The GUI closed by itself -> the tutorial reached its end.
                        # Finalize now (so the file is written out instead of killed
                        # mid-write at teardown) and mark this as a clean finish.
                        print("MSS windows closed; finishing recording.")
                        self.finished_cleanly = True
                        break
                    # Watchdog: once the GUI is up, a screen that stops changing for
                    # freeze_timeout seconds means the tutorial is stuck (e.g. the
                    # automation crashed leaving the GUI frozen). Compare a downsampled
                    # frame to the one a second ago; on a sustained freeze, stop and
                    # finalize so the recording is saved and the stall is flagged.
                    if main_seen and freeze_timeout:
                        small = cv2.resize(img_final, (160, 90))
                        # Threshold well below 1.0: some tutorials only change the
                        # screen subtly for long stretches (e.g. typing single digits
                        # into the performance-settings fields gives a ~0.01-0.05 mean
                        # diff on this downsample). A truly stuck GUI produces an
                        # essentially identical frame (~0.0), so 0.05 still catches a
                        # real freeze while not flagging slow-but-live automation.
                        if last_frame_small is not None and \
                                np.abs(small.astype(np.int16) - last_frame_small).mean() < 0.05:
                            if frozen_since is None:
                                frozen_since = now
                            elif now - frozen_since >= freeze_timeout:
                                print(f"WARNING: the screen has not changed for {freeze_timeout}s; "
                                      "the tutorial appears stuck. Stopping the recording.")
                                break
                        else:
                            frozen_since = None
                        last_frame_small = small

                # On Windows, skip writing while the GUI is still launching so the
                # recording does not start with ~10 s of black empty desktop. Stop if
                # the GUI never appears within the duration (a safety backstop).
                if win_detect and not main_seen:
                    if datetime.datetime.now() >= future_date_after_120seconds:
                        print("MSS GUI did not appear; stopping recorder.")
                        break
                    time.sleep(0.05)
                    continue

                if self.gui:
                    cv2.imshow(self.window_name, img_final)
                self.recorded_video.write(img_final)
                frames += 1
                expected_frames = ((time.time() - self.start_rec_time) * 1000) / frame_time_ms
                surplus = frames - expected_frames
                # Duplicate previous frame to meet FPS quota. Consider lowering the FPS instead!
                if int(surplus) <= -1:
                    frames -= int(surplus)
                    for i in range(int(-surplus)):
                        self.recorded_video.write(img_final)
                # Pace the loop to the target FPS. With highgui, waitKey both paces
                # and lets the user press 'q' to stop; without it, sleep.
                wait_ms = max(int(surplus * frame_time_ms), 1)
                if self.gui:
                    # Exits the screen capturing when user press 'q'
                    if cv2.waitKey(wait_ms) & 0xFF == ord('q'):
                        break
                else:
                    time.sleep(wait_ms / 1000)
                # exit after duration of seconds anyway
                if datetime.datetime.now() >= future_date_after_120seconds:
                    # Without window detection (Linux/macOS) reaching the duration is the
                    # normal end of a recording; it is complete (and gets the tutorial
                    # name) only when the automation also finished without an error. On
                    # Windows the GUI closing marks the clean finish; a run that hits the
                    # cap there is incomplete and keeps REC_ (as does a run stopped by the
                    # freeze watchdog on any platform).
                    if not win_detect and automation_ok is not None and automation_ok.is_set():
                        self.finished_cleanly = True
                    break

    def stop_capture(self):
        """
        When the screen is not being captured, this method is called to release the video writer
        objects and destroy all windows showing additional useful information to the user.
        """
        self.record = False
        self.end_rec_time = time.time()
        print(f".\n.\n.\n.\nFinished Recording in {self.end_rec_time - self.start_rec_time} seconds!")
        self.recorded_video.release()
        # On a clean finish (Windows: the tutorial closed its GUI itself; Linux/macOS:
        # the duration was reached), rename the recording from REC_<datetime> to
        # <tutorial>_<datetime>, keeping the timestamp. A stuck/crashed run, and on
        # Windows a duration-capped one, keeps the REC_ name.
        if self.finished_cleanly and self.tutorial_name:
            new_name = f"{self.tutorial_name}_{self.file_name[len('REC_'):]}"
            try:
                os.rename(os.path.join(self.recordings_dir, self.file_name),
                          os.path.join(self.recordings_dir, new_name))
                self.file_name = new_name
            except OSError as exc:
                print(f"Could not rename recording to {new_name!r}: {exc}")
        print(f"\n\nYour file \'{self.file_name}\' has been successfully saved in "
              f"\'{self.recordings_dir}\' folder.")
        shutil.copyfile(os.path.join(self.recordings_dir, self.file_name),
                        os.path.join(self.recordings_dir, 'last_recording.mp4'))
        if self.gui:
            cv2.destroyAllWindows()
        self.app.exit()


def main():
    """
    Main function calling the above functions.
    """
    rec = ScreenRecorder()
    rec.capture()
    rec.stop_capture()


if __name__ == '__main__':
    main()
