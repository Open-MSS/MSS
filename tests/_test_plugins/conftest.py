# -*- coding: utf-8 -*-
"""

    tests._test_plugins.conftest
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    The plugins ship with the desktop client: their tests use its fixtures (test keyring, reset of the msui
    configuration, Qt helpers).

    This file is part of MSS.

    :copyright: Copyright 2026 Reimar Bauer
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
import builtins
import io

import pytest

from tests.msui_fixtures import *  # noqa: F401,F403


@pytest.fixture
def latin1_locale(monkeypatch):
    """
    Text files that are opened without an encoding use Latin-1, as on a system with that locale
    (Windows with cp1252 is similar), whatever the locale of the system the tests run on is.
    """
    original_open = io.open

    def _open(file, mode="r", buffering=-1, encoding=None, *args, **kwargs):
        if "b" not in mode and encoding is None:
            encoding = "latin-1"
        return original_open(file, mode, buffering, encoding, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _open)
    monkeypatch.setattr(io, "open", _open)
    # Path.open asks this first, it answers "utf-8" in Python's UTF-8 mode
    monkeypatch.setattr(io, "text_encoding", lambda encoding, stacklevel=2: encoding or "latin-1")
