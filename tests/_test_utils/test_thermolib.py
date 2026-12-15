# -*- coding: utf-8 -*-
"""

    tests._test_utils.test_thermoblib
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Tests for the thermolib module.

    This file is part of MSS.

    :copyright: Copyright 2017 Marc Rautenhaus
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

import numpy as np
import pytest

from mslib.utils.units import units
from mslib.utils import thermolib


def test_flightlevel2pressure2flightlevel():
    fs = (np.arange(1, 99900, 100.) * units.m).to(units.hft)
    ps = thermolib.flightlevel2pressure(fs)
    fs_p = thermolib.pressure2flightlevel(ps).magnitude
    assert fs.magnitude == pytest.approx(fs_p)


def test_pressure2flightlevel2pressure():
    ps = np.arange(1, 105000, 1.)[::-1] * units.Pa
    fs = thermolib.pressure2flightlevel(ps)
    ps_p = thermolib.flightlevel2pressure(fs).magnitude
    assert ps.magnitude == pytest.approx(ps_p)
    ps = np.arange(0.024, 1, 0.001)[::-1] * units.Pa
    fs = thermolib.pressure2flightlevel(ps)
    ps_p = thermolib.flightlevel2pressure(fs).magnitude
    assert ps.magnitude == pytest.approx(ps_p)


def test_flightlevel2pressure():
    assert thermolib.flightlevel2pressure(182.8850 * units.hft).magnitude == pytest.approx(50000)
    assert thermolib.flightlevel2pressure(530.8279 * units.hft).magnitude == pytest.approx(10000)
    assert thermolib.flightlevel2pressure(782.4335 * units.hft).magnitude == pytest.approx(3000)
    assert thermolib.flightlevel2pressure(1151.9583 * units.hft).magnitude == pytest.approx(550)
    assert thermolib.flightlevel2pressure(1626.8966 * units.hft).magnitude == pytest.approx(80)
    assert thermolib.flightlevel2pressure(1804.2727 * units.hft).magnitude == pytest.approx(40)
    with pytest.raises(ValueError):
        thermolib.flightlevel2pressure(100000 * units.m)


def test_pressure2flightlevel():
    assert thermolib.pressure2flightlevel(100000 * units.Pa).magnitude == pytest.approx(3.6378724)
    assert thermolib.pressure2flightlevel(75000 * units.Pa).magnitude == pytest.approx(80.91139)
    assert thermolib.pressure2flightlevel(50000 * units.Pa).magnitude == pytest.approx(182.8850)
    assert thermolib.pressure2flightlevel(10000 * units.Pa).magnitude == pytest.approx(530.8279)
    assert thermolib.pressure2flightlevel(3000 * units.Pa).magnitude == pytest.approx(782.4335)
    assert thermolib.pressure2flightlevel(550 * units.Pa).magnitude == pytest.approx(1151.9583)
    assert thermolib.pressure2flightlevel(80 * units.Pa).magnitude == pytest.approx(1626.8966)
    assert thermolib.pressure2flightlevel(40 * units.Pa).magnitude == pytest.approx(1804.2727)
    with pytest.raises(ValueError):
        thermolib.pressure2flightlevel(0.02 * units.Pa)


def test_isa_temperature():
    assert thermolib.isa_temperature(100 * units.hft).magnitude == pytest.approx(268.338)
    assert thermolib.isa_temperature(200 * units.hft).magnitude == pytest.approx(248.526)
    assert thermolib.isa_temperature(300 * units.hft).magnitude == pytest.approx(228.714)
    assert thermolib.isa_temperature(400 * units.hft).magnitude == pytest.approx(216.650)
    assert thermolib.isa_temperature(500 * units.hft).magnitude == pytest.approx(216.650)
    assert thermolib.isa_temperature(600 * units.hft).magnitude == pytest.approx(216.650)
    assert thermolib.isa_temperature(700 * units.hft).magnitude == pytest.approx(217.986)
    assert thermolib.isa_temperature(800 * units.hft).magnitude == pytest.approx(221.034)
    assert thermolib.isa_temperature(1000 * units.hft).magnitude == pytest.approx(227.13)
    assert thermolib.isa_temperature(11000 * units.m).magnitude == pytest.approx(216.65)
    assert thermolib.isa_temperature(20000 * units.m).magnitude == pytest.approx(216.65)
    assert thermolib.isa_temperature(32000 * units.m).magnitude == pytest.approx(228.65)
    assert thermolib.isa_temperature(47000 * units.m).magnitude == pytest.approx(270.65)
    assert thermolib.isa_temperature(51000 * units.m).magnitude == pytest.approx(270.65)
    assert thermolib.isa_temperature(71000 * units.m).magnitude == pytest.approx(214.65)
    assert thermolib.isa_temperature(84852 * units.m).magnitude == pytest.approx(186.95)
    assert thermolib.isa_temperature(99999 * units.m).magnitude == pytest.approx(186.95)
    with pytest.raises(ValueError):
        thermolib.isa_temperature(100000 * units.m)


def test_eqpt_approx_without_water_vapour():
    # #3397: q = 0 gave log(0) and an overflow in metpy, with RuntimeWarnings
    import warnings
    import metpy.calc as mpcalc
    p, t, q = np.array([30000., 30000.]), np.array([230., 230.]), np.array([0., 1e-4])
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        eqpt = thermolib.eqpt_approx(p, t, q)
    assert np.isnan(eqpt[0])
    expected = mpcalc.equivalent_potential_temperature(
        units.Pa * p[1], units.K * t[1], mpcalc.dewpoint_from_specific_humidity(units.Pa * p[1], units.K * t[1], q[1]))
    assert eqpt[1] == pytest.approx(expected.to("K").m)


@pytest.mark.parametrize("p, t", [
    (30000., 230.),
    (30000., 250.16),
    (50000., 260.),
    (85000., 273.16),
    (85000., 280.),
    (101325., 290.),
    (101325., 305.),
])
def test_rel_hum_at_saturation(p, t):
    # #3416: saturated air (IFS Cy43r1 Part IV, eqs. 7.4 and 7.92-7.94) must give 100 %
    es_w = 611.21 * np.exp(17.502 * (t - 273.16) / (t - 32.19))
    es_i = 611.21 * np.exp(22.587 * (t - 273.16) / (t + 0.7))
    alpha = np.clip((t - 250.16) / (273.16 - 250.16), 0, 1) ** 2
    es = alpha * es_w + (1 - alpha) * es_i
    q = 0.621981 * es / (p - (1 - 0.621981) * es)
    assert thermolib.rel_hum(p, t, q) == pytest.approx(100)


class TestConverter:
    def test_convert_pressure_to_vertical_axis_measure(self):
        assert thermolib.convert_pressure_to_vertical_axis_measure('pressure', 10000) == 100
        assert thermolib.convert_pressure_to_vertical_axis_measure('flightlevel', 400) == 400
        assert thermolib.convert_pressure_to_vertical_axis_measure('pressure altitude', 75000) == pytest.approx(2.46618)
