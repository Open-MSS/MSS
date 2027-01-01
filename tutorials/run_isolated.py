# -*- coding: utf-8 -*-
"""

    tutorials.run_isolated
    ~~~~~~~~~~~~~~~~~~~~~~~

    Run a tutorial on a dedicated, isolated Windows desktop.

    The automated tutorials drive the real GUI with pyautogui and capture the
    screen with mss, so they normally take over the interactive desktop. This
    launcher creates a separate desktop, makes it the input (visible) desktop
    only for the duration of the run, executes the tutorial there, and switches
    back to the original desktop afterwards -- so the user's normal desktop is
    restored once the recording is finished. The recording still shows the real,
    fully rendered GUI (the user's point of view).

    Windows only (uses the Win32 desktop/process APIs via pywin32). On
    non-Windows platforms use start_tutorial.sh with xvfb-run.

    Usage::

        pixi run -e tutorials python -m tutorials.run_isolated
        pixi run -e tutorials python -m tutorials.run_isolated tutorial_waypoints
        # optional second argument: timeout in seconds (default 300), needed for
        # the long tutorials, e.g. views (~567s) and mscolab (~640s)
        pixi run -e tutorials python -m tutorials.run_isolated tutorial_views 700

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
import sys
import os
import shutil
import subprocess
import tempfile
import time

if sys.platform == "win32":
    import pywintypes
    import win32api
    import win32con
    import win32event
    import win32gui
    import win32job
    import win32process
    import win32service


def _count_app_windows(hdesk):
    """Count visible MSS windows on the given desktop (by window title)."""
    titles = []

    def _cb(hwnd, _extra):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if "Mission Support System" in title or "MSUI" in title:
                titles.append(title)
        return True

    try:
        win32gui.EnumDesktopWindows(hdesk, _cb, None)
    except pywintypes.error:
        # The desktop's window set can change under us while the tutorial tears down
        # its windows, and EnumDesktopWindows then fails with ERROR_INVALID_HANDLE
        # (1400). Report "unknown" so the caller keeps waiting for the process to exit
        # instead of crashing (and losing the post-run shrink).
        return None
    return len(titles)


def _terminate(hprocess, exit_code):
    """Terminate the process and wait for it, tolerating an already-exited one."""
    try:
        win32process.TerminateProcess(hprocess, exit_code)
    except pywintypes.error:
        pass  # the process exited on its own between the wait and here
    win32event.WaitForSingleObject(hprocess, 10000)


def _create_kill_on_close_job():
    """
    Create a Job Object whose processes all end when it is terminated or closed.

    The tutorial coordinator starts the GUI, automation, recorder and demo servers
    as child processes; Windows does not end those with their parent. Running the
    coordinator in this job lets the launcher stop the whole tree at once.
    """
    job = win32job.CreateJobObject(None, "")
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    return job


def _maybe_shrink_latest(since):
    """
    Shrink the recording a clean run just produced (H.264, ~95 % smaller).

    Runs after the process has exited and the original desktop is restored, so it
    is outside the timed wait loop and cannot be truncated by the finalize grace.
    Picks the newest cleanly-named ``<name>_<date>.mp4`` in recordings/ touched
    during this run (not the raw ``REC_*`` nor ``last_recording.mp4``) and shrinks
    it in place via ``python tutorials/utils/video.py``. Skipped when
    MSS_TUTORIAL_SHRINK is a false value.
    """
    if os.environ.get("MSS_TUTORIAL_SHRINK", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    recordings_dir = os.path.join(repo_root, "tutorials", "recordings")
    latest, latest_mtime = None, 0
    try:
        names = os.listdir(recordings_dir)
    except OSError:
        return
    for name in names:
        if not name.endswith(".mp4") or name.startswith("REC_") or name == "last_recording.mp4":
            continue
        path = os.path.join(recordings_dir, name)
        mtime = os.path.getmtime(path)
        if mtime >= since - 1 and mtime > latest_mtime:
            latest, latest_mtime = path, mtime
    if latest is None:
        return
    print(f"Shrinking {os.path.basename(latest)} ...")
    # Run video.py as a script: "-m tutorials.utils.video" would first import the GUI
    # helpers in tutorials.utils (pyautogui, Qt), which the encode does not need.
    video_py = os.path.join(repo_root, "tutorials", "utils", "video.py")
    subprocess.run([sys.executable, video_py, latest], cwd=repo_root, check=False)


def run_isolated(module="tutorials.tutorial_waypoints", desktop_name="MSSTutorial",
                 timeout_s=300):
    """Run *module* (``python -m <module>``) on an isolated, switched desktop."""
    if sys.platform != "win32":
        raise SystemExit("run_isolated is Windows-only; use start_tutorial.sh "
                         "with xvfb-run on Linux.")

    # Remember the desktop that currently receives input, so we can return to it.
    original = win32service.OpenInputDesktop(0, False, win32con.DESKTOP_SWITCHDESKTOP)
    hdesk = win32service.CreateDesktop(desktop_name, 0, win32con.GENERIC_ALL, None)

    switched = False
    hprocess = None
    job = None
    try:
        hdesk.SwitchDesktop()
        switched = True
        # Park the cursor in the centre so pyautogui's (0,0)-corner fail-safe
        # does not trip on the first action on the fresh desktop. Best-effort:
        # SetCursorPos can report failure right after a desktop switch (pywin32
        # then raises), but the parking is not critical, so ignore that.
        cx = win32api.GetSystemMetrics(win32con.SM_CXSCREEN) // 2
        cy = win32api.GetSystemMetrics(win32con.SM_CYSCREEN) // 2
        try:
            win32api.SetCursorPos((cx, cy))
        except pywintypes.error:
            pass

        # Start every run from a fresh config directory (the Windows analog of
        # start_tutorial.sh's mktemp). MSS persists the topview map section and
        # window positions, so reusing the user's config makes runs
        # non-deterministic -- a prior run's drifted state breaks the next. A
        # clean MSUI_CONFIG_PATH guarantees the default map section and window
        # layout each run. The child process inherits this environment.
        cfg_dir = os.path.join(tempfile.gettempdir(), "mss_tutorial_config")
        shutil.rmtree(cfg_dir, ignore_errors=True)
        os.makedirs(cfg_dir, exist_ok=True)
        os.environ["MSUI_CONFIG_PATH"] = cfg_dir
        print(f"Using fresh MSUI_CONFIG_PATH={cfg_dir}")

        # Launch the tutorial on the new desktop (STARTUPINFO.lpDesktop). Run from
        # the repo root so "python -m tutorials.<module>" resolves; the child
        # inherits the current environment (including MSUI_CONFIG_PATH above).
        # Tutorials default to dry-run (no recording); pass --no-dry-run so the
        # screen recorder actually runs -- recording is the whole point here.
        # --duration is the recorder's hard cap; the recorder normally stops
        # earlier when the tutorial closes its GUI, so pass a generous value tied
        # to our own timeout (a tutorial's small default would otherwise cap the
        # recording mid-run). Keep a margin so the recorder finalizes before this
        # launcher's timeout would terminate the process.
        rec_duration = max(60, timeout_s - 20)
        si = win32process.STARTUPINFO()
        si.lpDesktop = desktop_name
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = f'"{sys.executable}" -m {module} --no-dry-run --duration {rec_duration}'
        # Start it suspended and put it into a kill-on-close job before it runs, so
        # every process it spawns (GUI, automation, recorder, servers) is in the job
        # too and can be stopped together below -- also when the run is aborted.
        job = _create_kill_on_close_job()
        hprocess, hthread, pid, _tid = win32process.CreateProcess(
            None, cmd, None, None, False, win32process.CREATE_SUSPENDED, None, repo_root, si)
        try:
            win32job.AssignProcessToJobObject(job, hprocess)
        except pywintypes.error:
            # Not in the job, so terminating the job below would miss it: stop the
            # (still suspended) process here before the error propagates.
            _terminate(hprocess, 1)
            raise
        win32process.ResumeThread(hthread)
        print(f"Running {module} on isolated desktop {desktop_name!r} "
              f"(pid {pid}); original desktop will be restored after.")

        # Wait for the tutorial to finish. Once the MSS windows close (the user
        # closes the main window, or the automation calls finish()), the process
        # exits on its own shortly after -- the recorder also stops on window
        # close and needs a few seconds to finalize the .mp4 (write the moov atom
        # + copy last_recording.mp4). So when the windows go away we do NOT kill
        # the process immediately (that truncates the recording); we give it a
        # grace period to exit cleanly and only terminate if it overstays.
        FINALIZE_GRACE_S = 60
        deadline = time.time() + timeout_s
        launch_time = time.time()
        clean_exit = False
        main_seen = False
        close_deadline = None
        while True:
            rc = win32event.WaitForSingleObject(hprocess, 1000)
            if rc != win32event.WAIT_TIMEOUT:
                clean_exit = True  # the tutorial process exited on its own (clean finish)
                break
            n_windows = _count_app_windows(hdesk)
            if n_windows is None:
                pass  # could not enumerate this tick; keep waiting for the process
            elif n_windows:
                main_seen = True
            elif main_seen:
                if close_deadline is None:
                    print("MSS windows closed; letting the recorder finalize...")
                    close_deadline = time.time() + FINALIZE_GRACE_S
                elif time.time() > close_deadline:
                    print("Recorder did not finalize in time; terminating.")
                    _terminate(hprocess, 0)
                    break
            if time.time() > deadline:
                print(f"Tutorial did not finish within {timeout_s}s; terminating.")
                _terminate(hprocess, 1)
                break
    finally:
        # Stop whatever is left of the tutorial's process tree (on a timeout abort the
        # GUI and the demo servers; after a clean finish usually nothing), so no
        # process keeps running on the hidden desktop or holds the server ports.
        if job is not None:
            try:
                win32job.TerminateJobObject(job, 0)
            except pywintypes.error:
                pass
        # Always return the user to their original desktop. The desktop/process
        # handles are pywin32 PyHANDLEs and close themselves when garbage
        # collected, so no explicit CloseHandle/CloseDesktop is needed.
        if switched:
            original.SwitchDesktop()
    print("Done; original desktop restored.")
    # Shrink the finished recording now that we are back on the normal desktop and
    # the process has exited (so it is not cut off by the finalize grace above).
    if clean_exit:
        _maybe_shrink_latest(launch_time)


if __name__ == "__main__":
    mod = sys.argv[1] if len(sys.argv) > 1 else "tutorial_waypoints"
    if not mod.startswith("tutorials."):
        mod = f"tutorials.{mod}"
    # Optional second argument: the timeout in seconds before the run is aborted
    # and the desktop restored. The long tutorials need more than the default,
    # e.g. views (~567s) and mscolab (~640s).
    timeout_s = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    run_isolated(module=mod, timeout_s=timeout_s)
