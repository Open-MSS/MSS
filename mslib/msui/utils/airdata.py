# -*- coding: utf-8 -*-
"""

    mslib.msui.utils.airdata
    ~~~~~~~~~~~~~~~~

    Functions for getting and downloading airspaces (openAIP) and airports (OurAirports).

    This file is part of MSS.

    :copyright: Copyright 2021 May Bär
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


import csv
import json
import os
import requests
from pathlib import Path
from PyQt5 import QtCore, QtWidgets
import logging
import time

import keyring

from mslib.msui.utils.auth import del_password_from_keyring, get_password_from_keyring, \
    save_password_to_keyring
from mslib.msui.utils.constants import MSUI_CONFIG_PATH
from mslib.msui.utils.qt import plain_text_as_html

AIPDIR = Path(MSUI_CONFIG_PATH) / "downloads" / "aip"
AIPDIR.mkdir(parents=True, exist_ok=True)


class Airspace:
    """
    This class provides the airports cache
    """
    airports = []

    airports_mtime = 0


# airspaces come from the openAIP Core API, see https://api.core.openaip.net/api/system/specs/v1/schema.json
OPENAIP_AIRSPACES_URL = "https://api.core.openaip.net/api/airspaces"
# the personal API key of the user is kept in the keyring under this service and user name
OPENAIP_KEY_SERVICE = "https://api.core.openaip.net"
OPENAIP_KEY_USER = "api-key"
OPENAIP_KEY_HELP = ("openAIP needs a personal API key for downloading airspaces.\n"
                    "Log in at https://www.openaip.net, open \"API Clients\" in your user profile\n"
                    "and request a new API client; copy its API key here.\n"
                    "The key is stored in the keyring of your system. Leave it empty to remove it.")
OPENAIP_KEY_REJECTED = "openAIP rejected the API key.\n\n"
# items per page, the maximum of the API
OPENAIP_PAGE_LIMIT = 1000
# the vertical limit units of openAIP in km per unit: 0 meter, 1 feet, 6 flight level
OPENAIP_UNIT_KM = {0: 1 / 1000, 1: 1 / 3281, 6: 100 / 3281}
# airspace files are updated after 30 days
AIRSPACE_OUTDATED = 60 * 60 * 24 * 30

# file name -> (mtime, airspaces) of the airspace files read
_airspace_cache = {}


class OpenAIPKeyError(Exception):
    """
    openAIP answered that the API key is missing or invalid
    """


def download_progress(file_path, url, progress_callback=lambda f: logging.info("%sKB Downloaded", int(f))):
    """
    Downloads the file at the given url to file_path and keeps track of the progress
    """
    try:
        with open(file_path, "wb+") as file:
            logging.info("Downloading to %s. This might take a while.", file_path)
            response = requests.get(url, stream=True, timeout=5)
            # an error page is no data file
            response.raise_for_status()
            length = response.headers.get("content-length")
            if length is None:  # no content length header
                file.write(response.content)
            else:
                dl = 0
                for data in response.iter_content(chunk_size=1024 * 1024):
                    dl += len(data)
                    file.write(data)
                    progress_callback(dl / 1024)
    except requests.exceptions.RequestException as ex:
        os.remove(file_path)
        logging.error("Download of %s failed: %s", url, ex)
        QtWidgets.QMessageBox.information(None, "Download failed",
                                          plain_text_as_html(f"{url} could not be downloaded, please try again later."
                                                             f"\n{ex}"))


def get_airports(force_download=False, url=None):
    """
    Gets or downloads the airports.csv in ~/.config/msui/downloads/aip and returns all airports within
    """
    _airports = Airspace().airports
    _airports_mtime = Airspace().airports_mtime

    if url is None:
        url = "https://davidmegginson.github.io/ourairports-data/airports.csv"

    file_exists = (Path(AIPDIR) / "airports.csv").exists()

    if _airports and file_exists and \
            os.path.getmtime(str(AIPDIR / "airports.csv")) == _airports_mtime:
        return _airports

    time_outdated = 60 * 60 * 24 * 30  # 30 days
    is_outdated = (file_exists and
                   (time.time() - os.path.getmtime(str(Path(AIPDIR / "airports.csv")))) > time_outdated)

    question = (f"You selected airports to be {'drawn' if not force_download else 'downloaded (~10 MB)'}." +
                ("" if force_download else "\nThe airports file first needs to be downloaded or updated (~10 MB).") +
                "\nIs now a good time?")
    if (force_download or is_outdated or not file_exists) \
            and QtWidgets.QMessageBox.question(None, "Allow download", plain_text_as_html(question),
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.Yes) \
            == QtWidgets.QMessageBox.Yes:
        download_progress(os.path.join(AIPDIR / "airports.csv"), url)

    if Path(AIPDIR / "airports.csv").exists():
        with (AIPDIR / "airports.csv").open("r", encoding="utf8") as file:
            _airports_mtime = (AIPDIR / "airports.csv").stat().st_mtime
            return list(csv.DictReader(file, delimiter=","))

    else:
        return []


def get_openaip_api_key():
    """
    Returns the openAIP API key from the keyring, or None
    """
    try:
        key = get_password_from_keyring(service_name=OPENAIP_KEY_SERVICE, username=OPENAIP_KEY_USER)
    except keyring.errors.NoKeyringError as ex:
        # no keyring: the user is asked, and the key is used for this download only
        logging.info("Can't use Keyring on your system: %s", ex)
        return None
    return key.strip() if key and key.strip() else None


def ask_openaip_api_key(parent=None, rejected=False):
    """
    Asks for the openAIP API key and stores it in the keyring; an empty key removes the stored one.
    The stored key is filled in (shown as ****), so OK keeps it; not after openAIP rejected it.
    Returns the new key, or None if the user cancelled or removed it
    """
    stored_key = None if rejected else get_openaip_api_key()
    key, ok = QtWidgets.QInputDialog.getText(
        parent, "openAIP API key", (OPENAIP_KEY_REJECTED if rejected else "") + OPENAIP_KEY_HELP,
        QtWidgets.QLineEdit.Password, stored_key or "")
    if not ok:
        return None
    key = key.strip()
    if key:
        save_password_to_keyring(service_name=OPENAIP_KEY_SERVICE, username=OPENAIP_KEY_USER, password=key)
        return key
    del_password_from_keyring(service_name=OPENAIP_KEY_SERVICE, username=OPENAIP_KEY_USER)
    return None


def airspace_file(country):
    return AIPDIR / f"{country.lower()}_asp.json"


def download_airspace(country, api_key):
    """
    Downloads all airspaces of the country (ISO 3166-1 alpha-2 code) from openAIP into its airspace file
    """
    items = []
    page = 1
    while page:
        # the key goes in the header, not in the URL, so it is in no log; redirects are not followed,
        # requests would send the header to another server too
        response = requests.get(OPENAIP_AIRSPACES_URL,
                                params={"country": country.upper(), "page": page, "limit": OPENAIP_PAGE_LIMIT},
                                headers={"x-openaip-api-key": api_key}, timeout=(5, 60), allow_redirects=False)
        if response.status_code in (401, 403):
            raise OpenAIPKeyError(response.status_code)
        if response.is_redirect:
            raise requests.exceptions.HTTPError(
                f"openAIP answered with a redirect (HTTP {response.status_code}), which is not followed",
                response=response)
        response.raise_for_status()
        data = response.json()
        items.extend({key: item.get(key) for key in ("name", "country", "geometry", "upperLimit", "lowerLimit")}
                     for item in data.get("items", []))
        page = data.get("nextPage")
    location = airspace_file(country)
    part = location.with_suffix(".part")
    # written to a second file and renamed, so an interrupted download keeps the old file
    part.write_text(json.dumps({"country": country.upper(), "items": items}), encoding="utf8")
    part.replace(location)
    logging.info("Downloaded %s airspaces of %s from openAIP", len(items), country)


def update_airspace(force_download=False, countries=None, parent=None):
    """
    Downloads the airspaces of the countries that are missing or over a month old, after asking the user
    """
    if countries is None:
        countries = ["de"]

    for country in countries:
        location = airspace_file(country)
        file_exists = location.exists()
        is_outdated = file_exists and (time.time() - location.stat().st_mtime) > AIRSPACE_OUTDATED
        if not (force_download or is_outdated or not file_exists) or \
                QtWidgets.QMessageBox.question(
                    parent, "Allow download",
                    plain_text_as_html(f"The {country} airspaces need to be downloaded from openAIP.\n"
                                       "Is now a good time?"),
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.Yes) != QtWidgets.QMessageBox.Yes:
            continue
        api_key = get_openaip_api_key() or ask_openaip_api_key(parent)
        while api_key:
            try:
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
                try:
                    download_airspace(country, api_key)
                finally:
                    QtWidgets.QApplication.restoreOverrideCursor()
            except OpenAIPKeyError:
                api_key = ask_openaip_api_key(parent, rejected=True)
                continue
            except (requests.exceptions.RequestException, ValueError) as ex:
                # ValueError: an answer that is no JSON
                logging.error("Download of the %s airspaces failed: %s", country, ex)
                QtWidgets.QMessageBox.information(
                    parent, "Download failed",
                    plain_text_as_html(f"The {country} airspaces could not be downloaded from openAIP, "
                                       f"please try again later.\n{ex}"))
            break


def _limit_km(limit):
    return round(limit["value"] * OPENAIP_UNIT_KM[limit["unit"]], 2)


def read_airspace_file(path):
    """
    Returns the airspaces of an airspace file, each with name, polygon (lon, lat), top and bottom in km and country
    """
    airspaces = []
    for item in json.loads(path.read_text(encoding="utf8"))["items"]:
        try:
            polygon = [(float(lon), float(lat)) for lon, lat in item["geometry"]["coordinates"][0]]
            if not polygon:
                raise ValueError("empty polygon")
            airspaces.append({
                "name": item["name"],
                "polygon": polygon,
                "top": _limit_km(item["upperLimit"]),
                "bottom": _limit_km(item["lowerLimit"]),
                "country": item["country"],
            })
        except (KeyError, IndexError, TypeError, ValueError) as ex:
            logging.warning("Skipped airspace %s of %s: %r",
                            item.get("name") if isinstance(item, dict) else item, path.name, ex)
    return airspaces


def get_airspaces(countries=None, parent=None):
    """
    Returns the airspaces of the countries, downloaded to ~/.config/msui/downloads/aip if needed
    """
    if countries is None:
        countries = []
    update_airspace(countries=countries, parent=parent)
    airspaces = []
    for country in countries:
        path = airspace_file(country)
        if not path.exists():
            continue
        mtime = path.stat().st_mtime
        cached = _airspace_cache.get(path.name)
        if cached is None or cached[0] != mtime:
            try:
                cached = (mtime, read_airspace_file(path))
            except (OSError, ValueError, KeyError, TypeError) as ex:
                # a broken file is removed, so it is downloaded again
                logging.error("Airspace file %s can't be read: %r", path, ex)
                path.unlink()
                QtWidgets.QMessageBox.information(parent, "No Airspaces data in file:",
                                                  plain_text_as_html(f"{path.name} can't be read and was removed"))
                continue
            _airspace_cache[path.name] = cached
            if not cached[1]:
                QtWidgets.QMessageBox.information(parent, "No Airspaces data in file:",
                                                  plain_text_as_html(path.name))
        airspaces.extend(cached[1])
    return airspaces
