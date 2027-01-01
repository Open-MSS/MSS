"""
    tutorials.utils.video
    ~~~~~~~~~~~~~~~~~~~~~~~

    Shrink tutorial screen recordings with ffmpeg (H.264 / constant rate factor).

    Screen recordings are mostly static UI, so re-encoding them to H.264 at a
    moderate CRF shrinks them by roughly 95 % with no visible quality loss. ffmpeg
    comes with the ``tutorials`` pixi environment (via opencv), so nothing extra has
    to be installed.

    Two ways to use it:

    * automatically, right after a clean recording made through
      ``run_isolated.py`` (unless ``MSS_TUTORIAL_SHRINK`` is set to a false value);
    * manually, as the ``shrink-videos`` pixi task, to (re)compress files::

          pixi run -e tutorials shrink-videos                 # all <name>_<date>.mp4 in recordings/
          pixi run -e tutorials shrink-videos --crf 30        # smaller / slightly lower quality
          pixi run -e tutorials shrink-videos path/to/one.mp4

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
import os
import shutil
import subprocess  # nosec B404  # only runs the bundled ffmpeg on local files, no user input
import sys
import tempfile

DEFAULT_CRF = 28
DEFAULT_PRESET = "medium"


def shrink_enabled():
    """Auto-shrink is on unless MSS_TUTORIAL_SHRINK is a false value (0/false/no/off)."""
    return os.environ.get("MSS_TUTORIAL_SHRINK", "1").strip().lower() not in ("0", "false", "no", "off")


def shrink_video(path, crf=DEFAULT_CRF, preset=DEFAULT_PRESET):
    """
    Re-encode *path* in place to a smaller H.264 mp4.

    Encodes to a temporary file next to *path* and only replaces the original on
    success, so an interrupted or failed encode never destroys the recording.

    :param path: the .mp4 file to shrink.
    :param crf: H.264 quality; lower is bigger/better, higher is smaller (18-32).
    :param preset: x264 preset (ultrafast..veryslow); slower is a bit smaller.
    :return: ``(old_size, new_size)`` in bytes on success, or ``None`` if ffmpeg is
        missing or the encode failed (the original is then left untouched).
    """
    if shutil.which("ffmpeg") is None:
        print("ffmpeg not found; keeping the un-shrunk recording.")
        return None
    old_size = os.path.getsize(path)
    fd, tmp = tempfile.mkstemp(suffix=".mp4", dir=os.path.dirname(path) or ".")
    os.close(fd)
    cmd = [
        "ffmpeg", "-y", "-i", path,
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "128k",
        tmp,
    ]
    try:
        subprocess.run(cmd, check=True)  # nosec B603  # fixed argv (no shell), ffmpeg from the pixi env
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"Could not shrink {os.path.basename(path)}: {exc}")
        _remove(tmp)
        return None
    new_size = os.path.getsize(tmp)
    os.replace(tmp, path)
    return old_size, new_size


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _human(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shrink tutorial recordings with ffmpeg.")
    parser.add_argument("paths", nargs="*",
                        help="mp4 files to shrink (default: every <name>_<date>.mp4 in recordings/)")
    parser.add_argument("--crf", type=int, default=DEFAULT_CRF,
                        help=f"H.264 quality, lower is bigger/better (default {DEFAULT_CRF})")
    parser.add_argument("--preset", default=DEFAULT_PRESET,
                        help=f"x264 preset ultrafast..veryslow (default {DEFAULT_PRESET})")
    parser.add_argument("--all", action="store_true",
                        help="also include the raw REC_*.mp4 (failed/partial) recordings")
    args = parser.parse_args(argv)

    files = [os.path.abspath(p) for p in args.paths]
    if not files:
        rec_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recordings")
        if not os.path.isdir(rec_dir):
            sys.exit(f"no recordings directory: {rec_dir}")
        for name in sorted(os.listdir(rec_dir)):
            if not name.endswith(".mp4") or name == "last_recording.mp4":
                continue
            if name.startswith("REC_") and not args.all:
                continue
            files.append(os.path.join(rec_dir, name))
    if not files:
        sys.exit("no mp4 files to shrink.")

    total_old = total_new = 0
    for path in files:
        if not os.path.isfile(path):
            print(f"skip (not found): {path}")
            continue
        print(f"\n=== {os.path.basename(path)} (crf {args.crf}, preset {args.preset}) ===")
        result = shrink_video(path, crf=args.crf, preset=args.preset)
        if result is None:
            continue
        old, new = result
        total_old += old
        total_new += new
        print(f"  {_human(old)} -> {_human(new)}  ({100 * new / old:.0f}% of original)")
    if total_old:
        print(f"\nTOTAL: {_human(total_old)} -> {_human(total_new)} "
              f"({100 * total_new / total_old:.0f}% of original)")


if __name__ == "__main__":
    main()
