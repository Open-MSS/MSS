# -*- coding: utf-8 -*-
"""

    tests._test_utils.test_config
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to test mslib.msui.utils.config

    This file is part of MSS.

    :copyright: Copyright 2016-2017 Reimar Bauer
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
import io
import json
import logging
import mslib.msui.utils.config as config

import pytest
from pathlib import Path

from mslib import utils
from mslib.msui.utils import constants
from mslib.msui.utils.config import MSUIDefaultConfig as mss_default
from mslib.msui.utils.config import config_loader, read_config_file, modify_config_file
from mslib.msui.utils.config import merge_dict, compare_data
from tests.constants import MSUI_CONFIG_PATH, MSUI_CONFIG_FILE_PATH
from tests.utils import create_msui_settings_file

LOGGER = logging.getLogger(__name__)


class TestSettingsSave:
    """
    tests save_settings_qsettings and load_settings_qsettings from ./utils.py
    # TODO make sure do a clean setup, not inside the 'msui' config file.
    """
    tag = "test_automated"

    def test_save_settings(self):
        settings = {'foo': 'bar'}
        config.save_settings_qsettings(self.tag, settings)

    def test_load_settings(self):
        settings = {'foo': 'bar'}
        config.save_settings_qsettings(self.tag, settings)
        settings = config.load_settings_qsettings(self.tag)
        assert isinstance(settings, dict)
        assert settings["foo"] == "bar"


class TestConfigLoader:
    """
    tests config file for client
    """

    def setup_method(self):
        self.sample_path = Path(__file__).parent.parent / 'data'

    def teardown_method(self):
        if MSUI_CONFIG_FILE_PATH.exists():
            MSUI_CONFIG_FILE_PATH.unlink()

        config_file = MSUI_CONFIG_PATH / 'empty_msui_settings.json'
        if config_file.exists() is False:
            config_file.write_text("{}")
        read_config_file(str(config_file))

    def test_option_types(self):
        # check if all config options are added to the appropriate type of options
        config_keys = set(config_loader(default=True).keys())
        option_types = set(mss_default.fixed_dict_options +
                           mss_default.key_value_options +
                           list(mss_default.dict_option_structure.keys()) +
                           list(mss_default.list_option_structure.keys()))
        assert config_keys == option_types

    def test_default_config(self):
        data = config_loader(default=True)
        assert isinstance(data, dict)
        assert data == config_loader(default=True)
        assert data["num_labels"] == 10
        assert data["num_interpolation_points"] == 201

    def test_default_config_dataset(self):
        default_data = config_loader(default=True)
        num_labels = config_loader(dataset="num_labels", default=True)
        assert num_labels == default_data["num_labels"]

    def test_default_config_wrong_file(self):
        # return default if no access to config file given
        with pytest.raises(FileNotFoundError):
            read_config_file(path="foo.json")

    def test_sample_config_file(self):
        config_file = self.sample_path / 'msui_settings.json'
        read_config_file(path=config_file)
        data = config_loader(dataset="new_flighttrack_flightlevel")
        assert data == 250
        with pytest.raises(KeyError):
            config_loader(dataset="UNDEFINED")
        with pytest.raises(KeyError):
            assert config_loader(dataset="UNDEFINED")

    def test_existing_empty_config_file(self):
        """
        on a user defined empty msui_settings_json this test should return the default value for num_labels
        """
        file_content = MSUI_CONFIG_FILE_PATH.read_text()
        assert ":" not in file_content
        default_data = config_loader(default=True)
        read_config_file(path=str(MSUI_CONFIG_FILE_PATH))
        data = config_loader()
        assert data["num_labels"] == default_data["num_labels"]
        num_labels = config_loader(dataset="num_labels")
        assert num_labels == default_data["num_labels"]
        with pytest.raises(KeyError):
            config_loader(dataset="UNDEFINED")
        with pytest.raises(KeyError):
            assert config_loader(dataset="UNDEFINED")

    def test_existing_config_file_different_parameters(self):
        """
        on a user defined msui_settings_json without a defined num_labels this test should return its default value
        """
        create_msui_settings_file('{"num_interpolation_points": 20 }')
        file_content = MSUI_CONFIG_FILE_PATH.read_text()
        assert "num_labels" not in file_content
        default_data = config_loader(default=True)
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        data = config_loader()
        assert data["num_labels"] == default_data["num_labels"]
        num_labels = config_loader(dataset="num_labels")
        assert num_labels == default_data["num_labels"]
        num_interpolation_points = config_loader(dataset="num_interpolation_points")
        assert num_interpolation_points == 20
        assert data["num_interpolation_points"] == 20
        with pytest.raises(KeyError):
            config_loader(dataset="UNDEFINED")
        with pytest.raises(KeyError):
            assert config_loader(dataset="UNDEFINED")

    def test_existing_config_file_defined_parameters(self):
        """
        on a user defined msui_settings_json without a defined num_labels this test should return its default value
        """
        create_msui_settings_file('{"num_interpolation_points": 201, "num_labels": 10 }')
        file_content = MSUI_CONFIG_FILE_PATH.read_text()
        assert "num_labels" in file_content
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        num_labels = config_loader(dataset="num_labels")
        assert num_labels == 10
        with pytest.raises(KeyError):
            config_loader(dataset="UNDEFINED")
        with pytest.raises(KeyError):
            assert config_loader(dataset="UNDEFINED")

    def test_existing_config_file_invalid_parameters(self):
        """
        on a user defined msui_settings_json with duplicate and empty keys should raise FatalUserError
        """
        create_msui_settings_file('{"num_interpolation_points": 201, "num_interpolation_points": 10 }')
        file_content = MSUI_CONFIG_FILE_PATH.read_text()
        assert "num_interpolation_points" in file_content
        config_file = MSUI_CONFIG_FILE_PATH
        with pytest.raises(utils.FatalUserError):
            read_config_file(path=config_file)

        create_msui_settings_file('{"": 201, "num_labels": 10 }')
        file_content = MSUI_CONFIG_FILE_PATH.read_text()
        assert "num_labels" in file_content
        with pytest.raises(utils.FatalUserError):
            read_config_file(path=config_file)

    def test_deprecated_mss_dir_key_is_migrated(self):
        """
        an old msui_settings.json using the removed 'mss_dir' key gets migrated to
        'mscolab_local_data_dir', with the original file kept as a .bak backup
        """
        create_msui_settings_file('{"mss_dir": "/tmp/legacy_dir"}')
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        assert config_loader(dataset="mscolab_local_data_dir") == "/tmp/legacy_dir"
        file_content = config_file.read_text()
        assert '"mss_dir"' not in file_content
        backup = config_file.with_suffix(".bak")
        assert backup.exists()
        assert '"mss_dir": "/tmp/legacy_dir"' in backup.read_text()
        backup.unlink()

    def test_deprecated_mss_dir_key_does_not_override_new_key(self):
        """
        if both the old and new key are present, the explicit new key wins
        """
        create_msui_settings_file(
            '{"mss_dir": "/tmp/legacy_dir", "mscolab_local_data_dir": "/tmp/new_dir"}')
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        assert config_loader(dataset="mscolab_local_data_dir") == "/tmp/new_dir"
        config_file.with_suffix(".bak").unlink()

    def test_modify_config_file_with_empty_parameters(self):
        """
        Test to check if modify_config_file properly stores a key-value pair in an empty config file
        """
        data_to_save_in_config_file = {
            "num_labels": 20
        }
        modify_config_file(data_to_save_in_config_file)
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        data = config_loader()
        assert data["num_labels"] == 20

    def test_modify_config_file_with_existing_parameters(self):
        """
        Test to check if modify_config_file properly modifies a key-value pair in the config file
        """
        create_msui_settings_file('{"num_labels": 14}')
        data_to_save_in_config_file = {
            "num_labels": 20
        }
        modify_config_file(data_to_save_in_config_file)
        config_file = MSUI_CONFIG_FILE_PATH
        read_config_file(path=config_file)
        data = config_loader()
        assert data["num_labels"] == 20

    def test_modify_config_file_with_invalid_parameters(self):
        """
        Test to check if modify_config_file raises a KeyError when a key is empty
        """
        data_to_save_in_config_file = {
            "": "sree",
            "num_labels": "20"
        }
        with pytest.raises(KeyError):
            modify_config_file(data_to_save_in_config_file)


class TestConfigFileEncoding:
    """
    msui_settings.json is UTF-8, whatever the encoding of the locale is, e.g. cp1252 on Windows
    """
    section = {"CRS": "EPSG:4326", "map": {"llcrnrlon": -15.0, "llcrnrlat": 35.0, "urcrnrlon": 30.0, "urcrnrlat": 65.0}}
    sections = {"Süd": section, "Ångström “Á”": section}

    @pytest.fixture(autouse=True)
    def cp1252_locale(self, monkeypatch):
        # Path.read_text and Path.write_text ask this for the encoding
        monkeypatch.setattr(io, "text_encoding", lambda encoding, stacklevel=2: encoding or "cp1252")

    def _write(self, path, data, encoding="utf-8"):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding=encoding)

    def test_read(self, tmp_path):
        config_file = tmp_path / "msui_settings.json"
        self._write(config_file, {"predefined_map_sections": self.sections})
        read_config_file(path=config_file)
        assert set(self.sections) <= set(config_loader(dataset="predefined_map_sections"))

    def test_read_file_in_encoding_of_locale(self, tmp_path):
        config_file = tmp_path / "msui_settings.json"
        self._write(config_file, {"predefined_map_sections": self.sections}, encoding="cp1252")
        read_config_file(path=config_file)
        assert set(self.sections) <= set(config_loader(dataset="predefined_map_sections"))

    def test_modify_keeps_other_values(self):
        create_msui_settings_file("{}")
        self._write(MSUI_CONFIG_FILE_PATH, {"predefined_map_sections": self.sections})
        modify_config_file({"num_labels": 20})
        saved = json.loads(MSUI_CONFIG_FILE_PATH.read_text(encoding="utf-8"))
        assert saved["num_labels"] == 20
        assert set(saved["predefined_map_sections"]) == set(self.sections)

    def test_backup_of_migrated_file_is_a_copy(self, tmp_path):
        config_file = tmp_path / "msui_settings.json"
        self._write(config_file, {"mss_dir": "/data/Flüge “Á”"})
        content = config_file.read_bytes()
        read_config_file(path=config_file)
        assert config_file.with_suffix(".bak").read_bytes() == content
        assert config_loader(dataset="mscolab_local_data_dir") == "/data/Flüge “Á”"

    def test_migrate_backup_file(self, tmp_path):
        config_file = tmp_path / "msui_settings.bak"
        self._write(config_file, {"mss_dir": "/data/Flüge"})
        read_config_file(path=config_file)
        assert config_loader(dataset="mscolab_local_data_dir") == "/data/Flüge"
        assert json.loads(config_file.read_text(encoding="utf-8")) == {"mscolab_local_data_dir": "/data/Flüge"}


class TestMergeDict:
    """
    merge_dict can only merge keys which are predefined in the mss_default. All other have to be skipped
    """
    def setup_method(self):
        self.default_dict = dict(mss_default.__dict__)

    def test_no_differences(self):
        users_options_dict = self.default_dict
        assert merge_dict(self.default_dict, users_options_dict) == self.default_dict
        users_options_dict = {}
        assert merge_dict(self.default_dict, users_options_dict) == self.default_dict

    def test_user_option_changed(self):
        users_options_dict = {
            "new_flighttrack_template": ["Kona", "Anchorage"],
            "new_flighttrack_flightlevel": 350,
        }
        assert self.default_dict["num_interpolation_points"] == 201
        assert self.default_dict["new_flighttrack_template"] == ['Nagpur', 'Delhi']
        assert self.default_dict["new_flighttrack_flightlevel"] == 0
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["num_interpolation_points"] == 201
        assert changed_dict["new_flighttrack_template"] == ["Kona", "Anchorage"]
        assert changed_dict["new_flighttrack_flightlevel"] == 350

    def test_user_unknown_option(self):
        users_options_dict = {"unknown_option": 1}
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict.get("num_interpolation_points") == 201
        assert changed_dict.get("unknown_option", None) is None

    def test_add_filepicker_default_to_plugins(self):
        users_options_dict = {"export_plugins": {"Text": ["txt", "mslib.plugins.io.text", "save_to_txt"]}}
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["export_plugins"]["Text"] == ["txt", "mslib.plugins.io.text", "save_to_txt", "default"]

    def test_user_option_with_path(self):
        """
        The entries of an option in free_string_list_options take any string, a path
        included. The flight track of an "automated_plotting_flights" entry is stored
        as path + file name, its default is "".
        """
        users_options_dict = {
            "automated_plotting_flights": [["flight1", "01 SADPAP (stereo)", "", "/home/mss/example.ftml", "", ""]],
        }
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["automated_plotting_flights"] == [
            ["flight1", "01 SADPAP (stereo)", "", "/home/mss/example.ftml", "", ""]]

    def test_string_option_outside_free_string_list_needs_its_type(self):
        """
        Only the options in free_string_list_options take any string. A plain string
        option elsewhere keeps its type check, a path is not taken over.
        """
        assert self.default_dict["filepicker_default"] == "default"
        users_options_dict = {"filepicker_default": "/tmp/x"}
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["filepicker_default"] == "default"

    def test_path_option_needs_a_path(self):
        """
        An option whose default is a path keeps requiring one, a relative directory
        is not taken over.
        """
        assert self.default_dict["data_dir"] == str(constants.MSUI_DOCUMENTS_PATH)
        users_options_dict = {"data_dir": "/home/mss/mssdata", "wms_cache": "wms_cache"}
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["data_dir"] == "/home/mss/mssdata"
        assert changed_dict["wms_cache"] == str(constants.MSUI_CACHE_PATH / "wms_cache")

    def test_url_option_needs_a_url(self):
        """
        An option whose default is a url keeps requiring one, a path is not taken over.
        A plain string stays accepted, e.g. a server which is named without a scheme.
        """
        users_options_dict = {"default_WMS": ["/home/mss/wms"], "default_VSEC_WMS": ["localhost:8081"]}
        changed_dict = merge_dict(self.default_dict, users_options_dict)
        assert changed_dict["default_WMS"] == self.default_dict["default_WMS"]
        assert changed_dict["default_VSEC_WMS"] == ["localhost:8081"]

    @pytest.mark.parametrize("users_options_dict, expected_warning", [
        ({"num_lables": 5}, "'num_lables' is not a known setting and was ignored, did you mean 'num_labels'?"),
        ({"num_labels": "12"}, "'num_labels': '12' has the wrong type (expected a value like 10) and was ignored"),
        ({"MSS_auth": "x"}, "'MSS_auth': 'x' is not a dictionary like"),
        ({"locations": ["EDMO"]}, "'locations': ['EDMO'] is not a dictionary like"),
        ({"locations": {"EDMO": "x"}}, "locations['EDMO']: 'x' does not have the structure of [0.0, 0.0]"),
        ({"default_WMS": "http://a.de"}, "'default_WMS': 'http://a.de' is not a list like"),
        ({"new_flighttrack_template": "EDMO"}, "'new_flighttrack_template': 'EDMO' is not a list like"),
        ({"default_WMS": ["http://a.de", 5]}, "default_WMS[1]: 5 does not have the structure of"),
        ({"topview": {"plot_title_size": 12}}, "'topview': {'plot_title_size': 12} does not have the structure of"),
        ({"topview": {"plot_title_size": 12, "axes_label_size": "x"}},
         "topview['axes_label_size']: 'x' has the wrong type (expected a value like 10) and was ignored"),
        ({"MSCOLAB_timeout": [1]}, "'MSCOLAB_timeout': [1] does not have the structure of"),
    ])
    def test_ignored_value_is_reported(self, caplog, users_options_dict, expected_warning):
        """
        every value merge_dict does not take over is named in a warning, nothing is lost silently
        """
        warnings = []
        with caplog.at_level(logging.WARNING):
            merge_dict(self.default_dict, users_options_dict, _warnings=warnings)
        assert len(warnings) == 1
        assert warnings[0].startswith(expected_warning)
        assert caplog.messages == warnings

    def test_ignored_entries_keep_the_valid_ones(self):
        """
        only the mismatching entry is ignored, valid entries next to it are taken over
        """
        users_options_dict = {
            "default_WMS": ["http://a.de", 5],
            "locations": {"EDMO": [48.08, 11.28], "Nowhere": "x"},
            "topview": {"plot_title_size": 12, "axes_label_size": "x"},
            "layout": {**self.default_dict["layout"], "topview": [1, "x"], "immutable": "no"},
        }
        warnings = []
        changed_dict = merge_dict(self.default_dict, users_options_dict, _warnings=warnings)
        assert changed_dict["default_WMS"] == ["http://a.de"]
        assert changed_dict["locations"] == {"EDMO": [48.08, 11.28]}
        assert changed_dict["topview"] == {"plot_title_size": 12, "axes_label_size": 10}
        assert changed_dict["layout"]["topview"] == [1, 702]
        assert changed_dict["layout"]["immutable"] is False
        assert [warning.split(":")[0] for warning in warnings] == [
            "layout['topview'][1]", "layout['immutable']", "topview['axes_label_size']",
            "locations['Nowhere']", "default_WMS[1]"]

    def test_valid_values_give_no_warning(self):
        users_options_dict = {
            "num_labels": 12,
            "locations": {"EDMO": [48.08, 11.28]},
            "default_WMS": ["http://a.de"],
            "MSCOLAB_timeout": [1, 2],
            "import_plugins": {"X": ["x", "mod", "func"]},
        }
        warnings = []
        merge_dict(self.default_dict, users_options_dict, _warnings=warnings)
        assert warnings == []

    def test_int_for_a_float_is_taken_over(self):
        assert compare_data(0.0, 5) == (5.0, True)
        assert compare_data([0.0, 0.0], [48, 11]) == ([48.0, 11.0], True)

    def test_read_config_file_returns_warnings(self, tmp_path):
        """
        read_config_file returns the warnings, so the GUI can show them to the user
        """
        config_file = tmp_path / "msui_settings.json"
        config_file.write_text('{"num_labels": "12", "num_lables": 12}')
        warnings = read_config_file(path=config_file)
        assert len(warnings) == 2
        assert config_loader(dataset="num_labels") == mss_default.num_labels
        config_file.write_text('{"num_labels": 12}')
        assert read_config_file(path=config_file) == []
