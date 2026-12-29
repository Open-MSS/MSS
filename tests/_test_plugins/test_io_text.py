# -*- coding: utf-8 -*-
"""

    tests._test_plugins.test_io_text
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to test mslib.plugins.io.text

    This file is part of MSS.

    :copyright: Copyright 2022-2022 Reimar Bauer
    :copyright: Copyright 2022-2026 by the MSS team, see AUTHORS.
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

import mslib.msui.flighttrack as ft
from tests.constants import ROOT_DIR
from mslib.plugins.io import text


def test_save_to_text():
    try:
        filename = os.path.join(ROOT_DIR, "testdata.txt")
        wp = _example_waypoints()
        name = "testdata"
        text.save_to_txt(filename, name, wp)
        with open(filename) as f:
            data = f.readlines()
        assert data == ['# Do not modify if you plan to import this file again!\n',
                        'Track name: testdata\n',
                        'Index  Location   Lat (+-90)  Lon (+-180)  Flightlevel  Pressure (hPa)  Leg '
                        'dist. (km)  Cum. dist. (km)  Comments\n',
                        '    0  Anchorage      61.168     -149.960      350.000         '
                        '238.416             0.0              0.0  start   \n',
                        '    1  Adak           51.878     -176.646      350.000         '
                        '238.416             0.0              0.0  last    \n'
                        ]
    finally:
        if os.path.exists(filename):
            os.remove(filename)


def test_load_from_csv():
    data = ['# Do not modify if you plan to import this file again!\n',
            'Track name: testdata\n',
            'Index  Location   Lat (+-90)  Lon (+-180)  Flightlevel  Pressure (hPa)  Leg '
            'dist. (km)  Cum. dist. (km)  Comments\n',
            '    0  Anchorage      61.168     -149.960      350.000         '
            '238.416             0.0              0.0  start   \n',
            '    1  Adak           51.878     -176.646      350.000         '
            '238.416             0.0              0.0  last    \n'
            ]

    filename = os.path.join(ROOT_DIR, "testreaddata.txt")
    with open(filename, 'w') as f:
        f.writelines(data)
    name, wp = text.load_from_txt(filename)
    assert name == "testreaddata"
    assert wp[0].location == "Anchorage"
    assert wp[0].comments == "start"
    assert wp[1].location == "Adak"
    assert wp[1].comments == "last"


def test_text_round_trip_in_latin1_locale(latin1_locale, tmp_path):
    """
    The columns are found by their position: a location that is decoded to more characters than it has shifts them,
    and the numbers can't be read
    """
    filename = str(tmp_path / "testdata.txt")
    location = "Königsbrück Süd-Öst"
    text.save_to_txt(filename, "testdata", [
        ft.Waypoint(lat=61.168, lon=-149.960, flightlevel=350, location=location, comments="Höhe 25°"),
        ft.Waypoint(lat=51.878, lon=-176.646, flightlevel=350, location="東京", comments="nach → Ziel")])
    _, wps = text.load_from_txt(filename)
    assert [(wp.location, wp.lat, wp.lon, wp.flightlevel, wp.comments) for wp in wps] == [
        (location, 61.168, -149.960, 350, "Höhe 25°"),
        ("東京", 51.878, -176.646, 350, "nach → Ziel")]


def _example_waypoints():
    return [ft.Waypoint(lat=61.168, lon=-149.960, flightlevel=350, location="Anchorage", comments="start"),
            ft.Waypoint(lat=51.878, lon=-176.646, flightlevel=350, location="Adak", comments="last")]
