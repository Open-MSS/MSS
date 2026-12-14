# -*- coding: utf-8 -*-
"""

    tests._test_utils.test_airdata
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to test mslib.msui.utils.airdata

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
import json

import keyring
import mock
import pytest
import requests
from pathlib import Path
from PyQt5 import QtWidgets
from mslib.msui.utils import airdata
from mslib.msui.utils.airdata import download_progress, get_airports, update_airspace, get_airspaces, \
    ask_openaip_api_key, get_openaip_api_key, OPENAIP_KEY_SERVICE, OPENAIP_KEY_USER
from tests.constants import MSUI_CONFIG_PATH


AIPDIR = Path(MSUI_CONFIG_PATH) / "downloads" / "aip"
AIPDIR.mkdir(parents=True, exist_ok=True)

# the answer of the old openAIP bucket since it needs a paying project (#3413)
REQUESTER_PAYS_TEXT = "Bucket is a requester pays bucket but no user project provided."

# an airspace as the openAIP Core API returns it (shortened); units: 0 meter, 1 feet, 6 flight level
SOFIA_TMA = {
    "_id": "631330d834a543d6cb4a83fe",
    "name": "TMA 1 SOFIA 123.700",
    "type": 7,
    "icaoClass": 2,
    "country": "BG",
    "upperLimit": {"value": 245, "unit": 6, "referenceDatum": 2},
    "lowerLimit": {"value": 8500, "unit": 1, "referenceDatum": 1},
    "geometry": {"type": "Polygon", "coordinates": [[[22.4899253237031, 43.56620830068364],
                                                     [22.79416666666667, 43.478611111111114],
                                                     [23.09111111111111, 43.39222222222222],
                                                     [22.4899253237031, 43.56620830068364]]]},
}
SOFIA_CTR = {
    "_id": "631330d834a543d6cb4a8400",
    "name": "CTR SOFIA",
    "country": "BG",
    "upperLimit": {"value": 1500, "unit": 0, "referenceDatum": 1},
    "lowerLimit": {"value": 0, "unit": 1, "referenceDatum": 0},
    "geometry": {"type": "Polygon", "coordinates": [[[23.2, 42.6], [23.5, 42.6], [23.5, 42.8], [23.2, 42.6]]]},
}


def _response(status_code, content):
    response = requests.Response()
    response.status_code = status_code
    response._content = content.encode() if isinstance(content, str) else json.dumps(content).encode()
    response.url = airdata.OPENAIP_AIRSPACES_URL
    return response


def _pages(*items_per_page):
    """ the answers of the API for a result over several pages """
    return [_response(200, {"page": page, "limit": 1000, "totalCount": 2, "totalPages": len(items_per_page),
                            "items": items, **({"nextPage": page + 1} if page < len(items_per_page) else {})})
            for page, items in enumerate(items_per_page, start=1)]


def _download_progress_airports(path, url):
    """ mock expensive download from external site"""
    assert path is not None
    assert url is not None
    text = '''"id","ident","type","name","latitude_deg","longitude_deg","elevation_ft","continent",\
"iso_country","iso_region","municipality","scheduled_service","gps_code","iata_code","local_code",\
"home_link","wikipedia_link","keywords"
6523,"00A","heliport","Total Rf Heliport",40.07080078125,-74.93360137939453,11,"NA","US",\
"US-PA","Bensalem","no","00A",,"00A",,,\
323361,"00AA","small_airport","Aero B Ranch Airport",38.704022,-101.473911,3435,"NA",\
"US","US-KS","Leoti","no","00AA",,"00AA",,,'''
    file_path = AIPDIR / "airports.csv"
    file_path.write_text(text)


def _cleanup_test_files():
    for file in [AIPDIR / "bg_asp.json", AIPDIR / "airports.csv"]:
        if file.exists():
            file.unlink()
    airdata._airspace_cache.clear()


@pytest.fixture(autouse=True)
def qapp_for_cursor(qtbot):
    """ the download sets the wait cursor, which needs a QApplication as in msui """
    yield


@pytest.fixture
def openaip_key():
    """ an API key in the (test) keyring """
    keyring.set_password(OPENAIP_KEY_SERVICE, OPENAIP_KEY_USER, "key-from-keyring")
    yield "key-from-keyring"


@pytest.fixture
def no_openaip_key():
    """ no API key in the keyring (the test keyring returns a default password for every entry) """
    with mock.patch("mslib.msui.utils.airdata.get_password_from_keyring", return_value=""):
        yield


def test_download_progress():
    file_path = AIPDIR / "download_progress_test.txt"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    download_progress(str(file_path), 'https://www.examplefile.com/file-download/19')
    assert file_path.exists()


@mock.patch("PyQt5.QtWidgets.QMessageBox.information")
def test_download_progress_http_error(infobox):
    """ an error page of the server is not stored as the data file (#3413) """
    file_path = AIPDIR / "airports.csv"
    with mock.patch("mslib.msui.utils.airdata.requests.get", return_value=_response(400, REQUESTER_PAYS_TEXT)):
        download_progress(str(file_path), "https://example.invalid/airports.csv")
    assert not file_path.exists()
    infobox.assert_called_once()
    assert "400" in infobox.call_args[0][2]


@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
def test_get_airports(mockbox):
    _cleanup_test_files()
    airports = get_airports()
    assert airports == []


@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_get_downloaded_airports(mockbox):
    with mock.patch("mslib.msui.utils.airdata.download_progress", _download_progress_airports):
        airports = get_airports(force_download=True)
        assert len(airports) > 0
        assert 'continent' in airports[0].keys()


@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace(mockbox, openaip_key):
    """ all pages are downloaded, with the key from the keyring in the header """
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=_pages([SOFIA_TMA], [SOFIA_CTR])) as get:
        update_airspace(force_download=True, countries=["bg"])
    assert [call.kwargs["params"] for call in get.call_args_list] == [
        {"country": "BG", "page": 1, "limit": 1000}, {"country": "BG", "page": 2, "limit": 1000}]
    assert all(call.kwargs["headers"] == {"x-openaip-api-key": "key-from-keyring"} for call in get.call_args_list)
    # the key never goes into the URL
    assert all(call.args == (airdata.OPENAIP_AIRSPACES_URL,) for call in get.call_args_list)
    stored = json.loads((AIPDIR / "bg_asp.json").read_text())
    assert [item["name"] for item in stored["items"]] == ["TMA 1 SOFIA 123.700", "CTR SOFIA"]
    assert "_id" not in stored["items"][0]


@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_get_airspaces(mockbox, openaip_key):
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=_pages([SOFIA_TMA, SOFIA_CTR])):
        airspaces = get_airspaces(countries=["bg"])
    assert airspaces == [
        {"name": "TMA 1 SOFIA 123.700",
         "polygon": [(22.4899253237031, 43.56620830068364), (22.79416666666667, 43.478611111111114),
                     (23.09111111111111, 43.39222222222222), (22.4899253237031, 43.56620830068364)],
         "top": 7.47,  # FL 245
         "bottom": 2.59,  # 8500 ft
         "country": "BG"},
        {"name": "CTR SOFIA",
         "polygon": [(23.2, 42.6), (23.5, 42.6), (23.5, 42.8), (23.2, 42.6)],
         "top": 1.5,  # 1500 m
         "bottom": 0.0,
         "country": "BG"},
    ]
    # read from the file, no new download within 30 days
    with mock.patch("mslib.msui.utils.airdata.requests.get") as get:
        assert get_airspaces(countries=["bg"]) == airspaces
    get.assert_not_called()


@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
def test_get_airspaces_no_data(mockbox):
    """ no download allowed, no data """
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get") as get:
        assert get_airspaces(countries=["bg"]) == []
    get.assert_not_called()


@mock.patch("PyQt5.QtWidgets.QMessageBox.information")
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_get_airspaces_missing_data(mockbox, infobox, openaip_key):
    """ a country without airspaces """
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=_pages([])):
        assert get_airspaces(countries=["bg"]) == []
    infobox.assert_called_once_with(None, 'No Airspaces data in file:', 'bg_asp.json')


@mock.patch("PyQt5.QtWidgets.QMessageBox.information")
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
def test_get_airspaces_broken_file(mockbox, infobox):
    """ a file that can't be read doesn't crash msui; it is removed, so it is downloaded again (#3413) """
    _cleanup_test_files()
    file_path = AIPDIR / "bg_asp.json"
    file_path.write_text(REQUESTER_PAYS_TEXT)
    assert get_airspaces(countries=["bg"]) == []
    assert not file_path.exists()
    infobox.assert_called_once()
    assert infobox.call_args[0][1] == "No Airspaces data in file:"


@mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("key-typed-in", True))
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_asks_for_key(mockbox, gettext, no_openaip_key):
    """ without a key msui asks for it and stores it in the keyring """
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=_pages([SOFIA_TMA])) as get:
        update_airspace(force_download=True, countries=["bg"])
    gettext.assert_called_once()
    assert gettext.call_args[0][3] == QtWidgets.QLineEdit.Password
    assert get.call_args.kwargs["headers"] == {"x-openaip-api-key": "key-typed-in"}
    assert keyring.get_password(OPENAIP_KEY_SERVICE, OPENAIP_KEY_USER) == "key-typed-in"
    assert (AIPDIR / "bg_asp.json").exists()


@mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("", False))
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_key_cancelled(mockbox, gettext, no_openaip_key):
    """ without a key nothing is downloaded """
    _cleanup_test_files()
    with mock.patch("mslib.msui.utils.airdata.requests.get") as get:
        update_airspace(force_download=True, countries=["bg"])
    get.assert_not_called()
    assert not (AIPDIR / "bg_asp.json").exists()


@pytest.mark.parametrize("status_code", [401, 403])
@mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("new-key", True))
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_key_rejected(mockbox, gettext, status_code, openaip_key):
    """ a rejected key is asked for again and replaced """
    _cleanup_test_files()
    answers = [_response(status_code, {"message": "No authenticated user found.", "status": status_code})] + \
        _pages([SOFIA_TMA])
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=answers) as get:
        update_airspace(force_download=True, countries=["bg"])
    assert [call.kwargs["headers"]["x-openaip-api-key"] for call in get.call_args_list] == [
        "key-from-keyring", "new-key"]
    assert gettext.call_args[0][2].startswith(airdata.OPENAIP_KEY_REJECTED)
    # the rejected key is not filled in again
    assert gettext.call_args[0][4] == ""
    assert keyring.get_password(OPENAIP_KEY_SERVICE, OPENAIP_KEY_USER) == "new-key"
    assert (AIPDIR / "bg_asp.json").exists()


@pytest.mark.parametrize("answer", [_response(500, "Internal Server Error"), _response(200, REQUESTER_PAYS_TEXT),
                                    requests.exceptions.ConnectionError("unreachable")])
@mock.patch("PyQt5.QtWidgets.QMessageBox.information")
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_download_failed(mockbox, infobox, answer, openaip_key):
    """ a failed download keeps the file there is and says so """
    _cleanup_test_files()
    file_path = AIPDIR / "bg_asp.json"
    file_path.write_text(json.dumps({"country": "BG", "items": [SOFIA_CTR]}))
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=[answer]):
        update_airspace(force_download=True, countries=["bg"])
    infobox.assert_called_once()
    assert infobox.call_args[0][1] == "Download failed"
    assert json.loads(file_path.read_text())["items"] == [SOFIA_CTR]
    assert not file_path.with_suffix(".part").exists()


@pytest.mark.parametrize("typed, stored", [("  another-key ", "another-key"), ("", None)])
def test_ask_openaip_api_key(typed, stored, openaip_key):
    """ the key typed in replaces the stored one, an empty one removes it """
    with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=(typed, True)):
        assert ask_openaip_api_key() == stored
    assert keyring.get_keyring().passwords.get(OPENAIP_KEY_SERVICE + OPENAIP_KEY_USER) == stored
    with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("ignored", False)):
        assert ask_openaip_api_key() is None
    assert keyring.get_keyring().passwords.get(OPENAIP_KEY_SERVICE + OPENAIP_KEY_USER) == stored


def test_ask_openaip_api_key_shows_stored_key(openaip_key):
    """ the stored key is filled in as **** (password echo), so OK keeps it """
    with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("key-from-keyring", True)) as gettext:
        assert ask_openaip_api_key() == "key-from-keyring"
    assert gettext.call_args[0][3:] == (QtWidgets.QLineEdit.Password, "key-from-keyring")
    assert keyring.get_password(OPENAIP_KEY_SERVICE, OPENAIP_KEY_USER) == "key-from-keyring"


def test_ask_openaip_api_key_without_stored_key(no_openaip_key):
    with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("", False)) as gettext:
        assert ask_openaip_api_key() is None
    assert gettext.call_args[0][3:] == (QtWidgets.QLineEdit.Password, "")


def test_get_openaip_api_key(openaip_key):
    assert get_openaip_api_key() == "key-from-keyring"
    for missing in ["", "  ", None]:
        with mock.patch("mslib.msui.utils.airdata.get_password_from_keyring", return_value=missing):
            assert get_openaip_api_key() is None


@mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("key-typed-in", True))
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_without_keyring(mockbox, gettext):
    """ without a usable keyring the key typed in is used for the download """
    _cleanup_test_files()
    no_keyring = keyring.errors.NoKeyringError("no keyring")
    with mock.patch("keyring.get_credential", side_effect=no_keyring), \
            mock.patch("keyring.set_password", side_effect=no_keyring), \
            mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=_pages([SOFIA_TMA])) as get:
        assert get_openaip_api_key() is None
        update_airspace(force_download=True, countries=["bg"])
    assert get.call_args.kwargs["headers"] == {"x-openaip-api-key": "key-typed-in"}
    assert (AIPDIR / "bg_asp.json").exists()


@mock.patch("PyQt5.QtWidgets.QMessageBox.information")
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
def test_update_airspace_redirect_not_followed(mockbox, infobox, openaip_key):
    """ a redirect could send the key to another server; it is not followed """
    _cleanup_test_files()
    redirect = _response(302, "")
    redirect.headers["Location"] = "https://elsewhere.invalid/airspaces"
    with mock.patch("mslib.msui.utils.airdata.requests.get", side_effect=[redirect]) as get:
        update_airspace(force_download=True, countries=["bg"])
    assert get.call_count == 1
    assert get.call_args.kwargs["allow_redirects"] is False
    infobox.assert_called_once()
    assert "redirect" in infobox.call_args[0][2]
    assert not (AIPDIR / "bg_asp.json").exists()


@pytest.mark.parametrize("broken", [
    None,
    {**SOFIA_CTR, "geometry": {"type": "Polygon", "coordinates": [[]]}},
])
@mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
def test_get_airspaces_skips_broken_records(mockbox, broken):
    """ a broken record (no mapping, empty polygon) is skipped, the others are drawn """
    _cleanup_test_files()
    (AIPDIR / "bg_asp.json").write_text(json.dumps({"country": "BG", "items": [broken, SOFIA_TMA]}))
    assert [airspace["name"] for airspace in get_airspaces(countries=["bg"])] == ["TMA 1 SOFIA 123.700"]
