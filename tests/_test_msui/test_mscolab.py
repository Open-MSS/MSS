# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_mscolab
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module is used to test mscolab related gui.

    This file is part of MSS.

    :copyright: Copyright 2019 Shivashis Padhi
    :copyright: Copyright 2019-2026 by the MSS team, see AUTHORS.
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
import os
import io
import hashlib
import sys
from pathlib import Path
import requests
import requests.exceptions
import socketio
import mock
import pytest

from PIL import Image

from tests.constants import ROOT_DIR, MSCOLAB_DATA_DIR
from tests import constants
import mslib.msui.utils.auth
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.message_type import MessageType
from mslib.msui.flighttrack import LON, TIME_UTC, Waypoint, WaypointsTableModel
from PyQt5 import QtCore, QtGui, QtTest, QtWidgets, sip
from mslib.msui.utils.config import MSUIDefaultConfig, read_config_file, config_loader, modify_config_file
from tests.utils import create_msui_settings_file, ExceptionMock
from mslib.msui import msui
from mslib.msui import mscolab
from mslib.msui import wms_control
from mslib.msui import multiple_flightpath_dockwidget as mf
from mslib.msui.mscolab_exceptions import MSColabSessionExpiredError


@pytest.mark.parametrize("name, directory", [
    ("europe", "europe"), ("normal-name_1", "normal-name_1"), ("Ann Smith", "Ann Smith"),
    ("team/a", "team_a"), ("a\\b", "a_b"), ("x:y", "x_y"), ('a*b?c"d<e>f|g', "a_b_c_d_e_f_g"), ("a\x00b", "a_b"),
    ("..", "__"), (".", "_"), ("", "_"), ("...", "___"), (".. ", "___"), ("name.", "name_"), ("name ", "name_"),
    ("con", "con_"), ("CON.txt", "CON.txt_"), ("lpt1", "lpt1_"), ("console", "console"),
])
def test_safe_dir_name(name, directory):
    # names of the MSColab server as a single directory name on Windows, macOS and Linux
    assert mscolab._safe_dir_name(name) == directory


class Test_Mscolab_connect_window:
    @pytest.fixture(autouse=True)
    def setup(self, qtbot, mscolab_server_app, mscolab_server):
        from mslib.mscolab.seed import add_operation, add_user, add_user_to_operation, get_user
        self.app = mscolab_server_app
        self.url = mscolab_server
        self.userdata = 'UV10@uv10', 'UV10', 'uv10', 'User UV'
        self.operation_name = "europe"
        with self.app.app_context():
            assert add_user(self.userdata[0], self.userdata[1], self.userdata[2], self.userdata[3])
            assert add_operation(self.operation_name, "test europe")
            assert add_user_to_operation(path=self.operation_name, emailid=self.userdata[0])
            self.user = get_user(self.userdata[0])

        self.main_window = msui.MSUIMainWindow(local_operations_data=ROOT_DIR)
        self.main_window.create_new_flight_track()
        self.main_window.show()
        self.window = mscolab.MSColab_ConnectDialog(parent=self.main_window, mscolab=self.main_window.mscolab)
        self.window.urlCb.setEditText(self.url)
        self.main_window.mscolab.connect_window = self.window
        self.window.show()
        for email in ["something@something.org", "anand@something.org",
                      "berta@something.org", "anton@something.org",
                      "other@something.org"]:
            mslib.msui.utils.auth.del_password_from_keyring(service_name="MSCOLAB", username=email)
        yield
        self.main_window.mscolab.logout()
        self.window.hide()
        self.main_window.hide()

    def test_url_combo(self):
        assert self.window.urlCb.count() >= 1

    @pytest.mark.parametrize(
        "exc",
        [requests.exceptions.ConnectionError, requests.exceptions.InvalidSchema,
         requests.exceptions.InvalidURL, requests.exceptions.SSLError,
         Exception])
    @mock.patch("PyQt5.QtWidgets.QWidget.setStyleSheet")
    def test_connect_except(self, mockset, exc):
        with mock.patch("requests.Session.get", new=ExceptionMock(exc).raise_exc):
            self.window.connect_handler()
        assert mockset.call_args_list == [mock.call("color: red;")]

    @mock.patch("PyQt5.QtWidgets.QWidget.setStyleSheet")
    def test_connect_denied(self, mockset):
        with mock.patch("requests.Session.get", return_value=mock.Mock(status_code=401)):
            self.window.connect_handler()
        assert mockset.call_args_list == [mock.call("color: red;")]

    @mock.patch("PyQt5.QtWidgets.QWidget.setStyleSheet")
    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
    def test_connect_success(self, mockbox, mockset, qtbot):
        assert mslib.msui.utils.auth.get_password_from_keyring("MSCOLAB_AUTH_" + self.url, "mscolab") != "fnord"
        self._connect_to_mscolab(qtbot, password="fnord")

        assert mslib.msui.utils.auth.get_password_from_keyring("MSCOLAB_AUTH_" + self.url, "mscolab") == "fnord"
        assert mockset.call_args_list == [mock.call("color: green;")]

    def test_disconnect(self, qtbot):
        self._connect_to_mscolab(qtbot)
        assert self.window.mscolab_server_url is not None
        QtTest.QTest.mouseClick(self.window.disconnectBtn, QtCore.Qt.LeftButton)
        assert self.window.mscolab_server_url is None
        # set ui_name_winodw default
        assert self.main_window.usernameLabel.text() == 'User'

    def test_login(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, self.userdata[0], self.userdata[2])

        def assert_():
            # show logged in widgets
            assert self.main_window.usernameLabel.text() == self.userdata[1]
            assert self.main_window.connectBtn.isVisible() is False
            assert self.main_window.mscolab.connect_window is None
            assert self.main_window.local_active is True
            # test operation listing visibility
            assert self.main_window.listOperationsMSC.model().rowCount() == 1
        qtbot.wait_until(assert_)

    def test_login_to_server_before_11(self, qtbot):
        # servers before 11.0.0 send no fullname with the user (#3282)
        real_post = requests.Session.post

        def post_without_fullname(session, url, *args, **kwargs):
            response = real_post(session, url, *args, **kwargs)
            if url.endswith(endpoints.TOKEN):
                data = json.loads(response.text)
                del data["user"]["fullname"]
                response._content = json.dumps(data).encode()
            return response

        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        with mock.patch.object(requests.Session, "post", autospec=True, side_effect=post_without_fullname):
            self._login(qtbot, self.userdata[0], self.userdata[2])
        assert self.main_window.usernameLabel.text() == self.userdata[1]
        assert self.main_window.mscolab.user["fullname"] == ""

    @pytest.mark.parametrize("text", ["<html>not json</html>", '{"token": "abc"}', "[]"])
    def test_login_with_unreadable_response(self, qtbot, text):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self.window.loginEmailLe.setText(self.userdata[0])
        self.window.loginPasswordLe.setText(self.userdata[2])
        with mock.patch("requests.Session.post", return_value=mock.Mock(text=text)):
            QtTest.QTest.mouseClick(self.window.loginBtn, QtCore.Qt.LeftButton)
        # the connect dialog stays open and tells why
        assert self.main_window.mscolab.connect_window is self.window
        assert "Can't read the login response" in self.window.statusLabel.text()
        assert self.window.loginBtn.isEnabled()
        assert self.main_window.mscolab.token is None
        assert self.main_window.connectBtn.isVisible()

    def test_login_with_failing_socket_connection(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self.window.loginEmailLe.setText(self.userdata[0])
        self.window.loginPasswordLe.setText(self.userdata[2])
        with mock.patch("mslib.msui.socket_control.ConnectionManager",
                        side_effect=socketio.exceptions.ConnectionError("One or more namespaces failed to connect: ")):
            QtTest.QTest.mouseClick(self.window.loginBtn, QtCore.Qt.LeftButton)
        # the connect dialog stays open and tells why, instead of a fatal error
        assert self.main_window.mscolab.connect_window is self.window
        assert "Couldn't create a socket connection" in self.window.statusLabel.text()
        assert self.window.loginBtn.isEnabled()
        assert self.main_window.mscolab.token is None
        assert self.main_window.connectBtn.isVisible()
        # and the next attempt logs in
        self._login(qtbot, self.userdata[0], self.userdata[2])
        assert self.main_window.usernameLabel.text() == self.userdata[1]

    @pytest.mark.parametrize("mail_enabled", [False, True, None])
    def test_wrong_password_message_follows_mail_setting(self, qtbot, mail_enabled):
        self._connect_to_mscolab(qtbot)
        # the test server sends no emails and says so in its status
        assert self.main_window.mscolab.server_status.mail_enabled is False
        # True: a server with email, None: an older server that doesn't tell
        self.main_window.mscolab.server_status.mail_enabled = mail_enabled
        self.window.loginEmailLe.setText(self.userdata[0])
        self.window.loginPasswordLe.setText("wrong password")
        QtTest.QTest.mouseClick(self.window.loginBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert "Invalid credentials" in self.window.statusLabel.text()
        qtbot.wait_until(assert_)
        text = self.window.statusLabel.text()
        if mail_enabled is False:
            assert "reset_request" not in text
            assert "ask its administrator to reset your password" in text
        else:
            assert f'<a href="{self.url}/reset_request">recover your password</a>' in text
        if mail_enabled is True:
            # an account that isn't confirmed gets the same answer as a wrong password
            assert f'<a href="{self.url}/resend_confirmation">get a new confirmation email</a>' in text
        else:
            assert "resend_confirmation" not in text

    def _idp_post(self, login_auth_response, link_response=None):
        """A stand-in for requests.post of the dialog: the test server has no SAML, so its answers for the IdP routes"""
        posts = []

        def post(url, **kwargs):
            posts.append((url, kwargs))
            if url.endswith("/idp_login_auth"):
                return login_auth_response
            assert url.endswith("/idp_link")
            return link_response
        return posts, post

    def _submit_idp_code(self, code, post):
        with mock.patch("mslib.msui.mscolab_connect_dialog.webbrowser.open") as browser:
            QtTest.QTest.mouseClick(self.window.loginWithIDPBtn, QtCore.Qt.LeftButton)
        assert browser.call_args.args[0] == f"{self.url}/available_idps"
        assert self.window.stackedWidget.currentWidget() == self.window.idpAuthPage
        self.window.idpAuthPasswordLe.setText(f" {code} ")
        with mock.patch("mslib.msui.mscolab_connect_dialog.requests.post", side_effect=post):
            QtTest.QTest.mouseClick(self.window.idpAuthTokenSubmitBtn, QtCore.Qt.LeftButton)

    def test_idp_login_with_code(self, qtbot):
        from mslib.mscolab.seed import get_user
        self._connect_to_mscolab(qtbot)
        with self.app.app_context():
            user = get_user(self.userdata[0])
            text = json.dumps({"success": True, "token": user.generate_auth_token(), "login_token": True, "user": {
                "username": user.username, "id": user.id, "emailid": user.emailid, "fullname": user.fullname}})
        posts, post = self._idp_post(mock.Mock(status_code=200, text=text))
        # the HTTP basic authentication of a server that has one
        self.window.auth = ("user", "testvaluepassword")
        self._submit_idp_code("the-code", post)

        def assert_():
            assert self.main_window.usernameLabel.text() == self.userdata[1]
            assert self.main_window.mscolab.connect_window is None
        qtbot.wait_until(assert_)
        assert posts[0][1]["json"] == {"token": "the-code"}
        assert posts[0][1]["auth"] == ("user", "testvaluepassword")

    def test_idp_login_refused_with_a_reason(self, qtbot):
        self._connect_to_mscolab(qtbot)
        refused = mock.Mock(status_code=403, text=json.dumps({"success": False, "message": "Confirm your email"}))
        _, post = self._idp_post(refused)
        self._submit_idp_code("the-code", post)
        assert self.window.statusLabel.text().endswith("Confirm your email")
        # the code stays valid, the user can enter it again
        assert self.window.stackedWidget.currentWidget() == self.window.idpAuthPage

    def test_idp_refusal_of_the_server_is_plain_text(self, qtbot):
        self._connect_to_mscolab(qtbot)
        message = '<a href="https://example.org">click</a><img src="file://host/share/x.png">'
        _, post = self._idp_post(mock.Mock(status_code=403, text=json.dumps({"success": False, "message": message})))
        self._submit_idp_code("the-code", post)
        assert self.window.statusLabel.textFormat() == QtCore.Qt.PlainText
        assert self.window.statusLabel.text().endswith(message)

    @pytest.mark.parametrize("status_code", [200, 403, 409])
    def test_idp_reply_that_is_no_json(self, qtbot, status_code):
        # e.g. the error page of a proxy
        self._connect_to_mscolab(qtbot)
        _, post = self._idp_post(mock.Mock(status_code=status_code, text="<html>proxy error</html>"))
        self._submit_idp_code("the-code", post)
        assert "Can't read the response" in self.window.statusLabel.text()

    def test_idp_login_at_a_server_before_12(self, qtbot):
        # it answers with a one-time password and a user without fullname; msui logs in with it at /token
        self._connect_to_mscolab(qtbot)
        old_reply = json.dumps({"success": True, "token": self.userdata[2], "user": {
            "username": self.userdata[1], "id": 1, "emailid": self.userdata[0]}})
        posts, post = self._idp_post(mock.Mock(status_code=200, text=old_reply))
        self._submit_idp_code("the-code", post)

        def assert_():
            assert self.main_window.usernameLabel.text() == self.userdata[1]
            assert self.main_window.mscolab.connect_window is None
        qtbot.wait_until(assert_)
        assert len(posts) == 1

    def test_idp_login_with_invalid_code(self, qtbot):
        self._connect_to_mscolab(qtbot)
        _, post = self._idp_post(mock.Mock(status_code=401, text='{"success": false}'))
        self._submit_idp_code("the-code", post)
        assert "Invalid or expired code" in self.window.statusLabel.text()
        assert self.window.stackedWidget.currentWidget() == self.window.loginPage
        assert self.window.idp_link_code is None

    @pytest.mark.parametrize("linked", [True, False])
    def test_idp_login_links_the_account_of_its_email(self, qtbot, linked):
        self._connect_to_mscolab(qtbot)
        link_required = mock.Mock(status_code=409, text=json.dumps(
            {"success": False, "link_required": True, "emailid": self.userdata[0]}))
        link = mock.Mock(status_code=200, text=json.dumps({"success": linked}))
        posts, post = self._idp_post(link_required, link)
        self._submit_idp_code("the-code", post)
        # the owner of the account logs in with its password
        assert self.window.stackedWidget.currentWidget() == self.window.loginPage
        assert self.window.loginEmailLe.text() == self.userdata[0]
        assert "Log in with its password once" in self.window.statusLabel.text()
        assert self.main_window.mscolab.connect_window is self.window
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self.window.loginPasswordLe.setText(self.userdata[2])
        with mock.patch("mslib.msui.mscolab_connect_dialog.requests.post", side_effect=post), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.information") as information, \
                mock.patch("PyQt5.QtWidgets.QMessageBox.warning") as warning:
            QtTest.QTest.mouseClick(self.window.loginBtn, QtCore.Qt.LeftButton)

            def assert_():
                assert self.main_window.usernameLabel.text() == self.userdata[1]
            qtbot.wait_until(assert_)
        url, kwargs = posts[1]
        assert url == f"{self.url}/idp_link"
        assert kwargs["data"]["code"] == "the-code"
        assert kwargs["data"]["token"] == self.main_window.mscolab.token
        assert [kwargs["auth"] for _, kwargs in posts] == [self.window.auth] * 2
        assert information.called is linked and warning.called is not linked
        assert len(posts) == 2

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    def test_login_with_different_account_shows_update_credentials_popup(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        connect_window = self.main_window.mscolab.connect_window
        self._login(qtbot, self.userdata[0], self.userdata[2])
        mockbox.assert_called_once_with(
            connect_window,
            "Update Credentials",
            "You are using new credentials. Should your settings file be updated with the new credentials?",
            mock.ANY,
            mock.ANY,
        )
        # show logged in widgets
        assert self.main_window.usernameLabel.text() == self.userdata[1]
        assert self.main_window.connectBtn.isVisible() is False
        assert self.main_window.mscolab.connect_window is None
        assert self.main_window.local_active is True
        # test operation listing visibility
        assert self.main_window.listOperationsMSC.model().rowCount() == 1

    def test_logout_action_trigger(self, qtbot):
        # Login
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, self.userdata[0], self.userdata[2])
        assert self.main_window.usernameLabel.text() == self.userdata[1]
        # Logout
        self.main_window.mscolab.logout_action.trigger()
        assert self.main_window.listOperationsMSC.model().rowCount() == 0
        assert self.main_window.mscolab.conn is None
        assert self.main_window.local_active is True
        assert self.main_window.usernameLabel.text() == "User"

    def test_logout(self, qtbot):
        # Login
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, self.userdata[0], self.userdata[2])
        assert self.main_window.usernameLabel.text() == self.userdata[1]
        # Logout
        self.main_window.mscolab.logout()
        assert self.main_window.usernameLabel.text() == "User"
        assert self.main_window.connectBtn.isVisible() is True
        assert self.main_window.listOperationsMSC.model().rowCount() == 0
        assert self.main_window.mscolab.conn is None
        assert self.main_window.local_active is True

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    def test_add_user(self, mockmessage, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user("something", "something@something.org", "something", "Something")
        assert config_loader(dataset="MSS_auth").get(self.url) == "something@something.org"
        assert mslib.msui.utils.auth.get_password_from_keyring("MSCOLAB",
                                                               "something@something.org") == "password from TestKeyring"
        # assert self.window.stackedWidget.currentWidget() == self.window.newuserPage
        assert self.main_window.usernameLabel.text() == 'something'
        assert self.main_window.mscolab.connect_window is None

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.No)
    def test_add_users_without_updating_credentials_in_config_file(self, mockmessage, qtbot):
        create_msui_settings_file('{"MSS_auth": {"' + self.url + '": "something@something.org"}}')
        read_config_file()
        # check current settings
        assert config_loader(dataset="MSS_auth").get(self.url) == "something@something.org"
        self._connect_to_mscolab(qtbot)
        assert self.window.mscolab_server_url is not None
        self._create_user("anand", "anand@something.org", "anand_pass", "Anand User")
        # check changed settings
        assert mslib.msui.utils.auth.get_password_from_keyring(service_name=self.url,
                                                               username="anand@something.org") == "anand_pass"
        assert config_loader(dataset="MSS_auth").get(self.url) == "something@something.org"
        # check user is logged in
        assert self.main_window.usernameLabel.text() == "anand"

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    def test_add_users_with_updating_credentials_in_config_file(self, mockmessage, qtbot):
        create_msui_settings_file('{"MSS_auth": {"' + self.url + '": "something@something.org"}}')
        mslib.msui.utils.auth.save_password_to_keyring(service_name=self.url,
                                                       username="something@something.org", password="something")
        read_config_file()
        # check current settings
        assert config_loader(dataset="MSS_auth").get(self.url) == "something@something.org"
        self._connect_to_mscolab(qtbot)
        assert self.window.mscolab_server_url is not None
        self._create_user("anand", "anand@something.org", "anand_pass", "Anand User")
        # check changed settings
        assert config_loader(dataset="MSS_auth").get(self.url) == "anand@something.org"
        assert mslib.msui.utils.auth.get_password_from_keyring(service_name=self.url,
                                                               username="anand@something.org") == "anand_pass"
        # check user is logged in
        assert self.main_window.usernameLabel.text() == "anand"

    def _connect_to_mscolab(self, qtbot, password=""):
        self.window.urlCb.setEditText(self.url)
        self.window.httpPasswordLe.setText(password)
        QtTest.QTest.mouseClick(self.window.connectBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert not self.window.connectBtn.isVisible()
            assert self.window.disconnectBtn.isVisible()
        qtbot.wait_until(assert_)

    def _login(self, qtbot, emailid="a", password="a"):
        self.window.loginEmailLe.setText(emailid)
        self.window.loginPasswordLe.setText(password)
        QtTest.QTest.mouseClick(self.window.loginBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert self.main_window.mscolab.connect_window is None
        qtbot.wait_until(assert_)

    def _create_user(self, username, email, password, fullname):
        QtTest.QTest.mouseClick(self.window.addUserBtn, QtCore.Qt.LeftButton)
        self.window.newUsernameLe.setText(str(username))
        self.window.newEmailLe.setText(str(email))
        self.window.newPasswordLe.setText(str(password))
        self.window.newConfirmPasswordLe.setText(str(password))
        self.window.newFullnameLe.setText(str(fullname))
        okWidget = self.window.newUserBb.button(self.window.newUserBb.Ok)
        QtTest.QTest.mouseClick(okWidget, QtCore.Qt.LeftButton)


class Test_Mscolab:
    sample_path = os.path.join(os.path.dirname(__file__), "..", "data")
    # import/export plugins
    import_plugins = {
        "TXT": ["txt", "mslib.plugins.io.text", "load_from_txt"],
        "FliteStar": ["txt", "mslib.plugins.io.flitestar", "load_from_flitestar"],
    }
    export_plugins = {
        "Text": ["txt", "mslib.plugins.io.text", "save_to_txt"],
    }

    @pytest.fixture(autouse=True)
    def setup(self, qtbot, mscolab_server_app, mscolab_server):
        from mslib.mscolab.seed import add_operation, add_user, add_user_to_operation, get_user
        self.app = mscolab_server_app
        self.url = mscolab_server
        self.userdata = 'UV10@uv10', 'UV10', 'uv10', 'UserUV10'
        self.operation_name = "europe"
        self.userdata2 = 'sree@sree.org', 'sree', 'sree', 'Sree'
        self.operation_name3 = "kerala"
        self.userdata3 = 'anand@anand.org', 'anand', 'anand', 'Anand Kumar'
        with self.app.app_context():
            assert add_user(self.userdata[0], self.userdata[1], self.userdata[2], self.userdata[3])
            assert add_operation(self.operation_name, "test europe")
            assert add_user_to_operation(path=self.operation_name, emailid=self.userdata[0])
            self.user = get_user(self.userdata[0])

            assert add_user(self.userdata2[0], self.userdata2[1], self.userdata2[2], self.userdata2[3])
            assert add_operation(self.operation_name3, "test kerala")
            assert add_user_to_operation(path=self.operation_name3, emailid=self.userdata2[0])

            assert add_user(self.userdata3[0], self.userdata3[1], self.userdata3[2], self.userdata3[3])
            assert add_user_to_operation(path=self.operation_name3, access_level="collaborator",
                                         emailid=self.userdata3[0])

        self.window = msui.MSUIMainWindow(local_operations_data=ROOT_DIR)
        self.window.create_new_flight_track()
        self.window.show()

        self.total_created_operations = 0
        yield
        self.window.mscolab.logout()
        if self.window.mscolab.version_window:
            self.window.mscolab.version_window.close()
        if self.window.mscolab.conn:
            self.window.mscolab.conn.disconnect()
        # force close all open views
        while self.window.listViews.count() > 0:
            self.window.listViews.item(0).window.handle_force_close()
        # close all hanging operation option windows
        self.window.mscolab.close_external_windows()

    @pytest.mark.parametrize("input_list, expected_list", [([5, 12], [5, 12]),
                                                           ([5.1, 12.1], MSUIDefaultConfig.MSCOLAB_timeout),
                                                           ([1, 2, 3, 4], MSUIDefaultConfig.MSCOLAB_timeout),
                                                           ([4], MSUIDefaultConfig.MSCOLAB_timeout)
                                                           ])
    def test_modify_fixed_list_options(self, input_list, expected_list, qtbot):
        data = {"MSCOLAB_timeout": input_list}
        modify_config_file(data)
        self.window.open_config_editor()
        assert self.window.config_editor.last_saved["MSCOLAB_timeout"] == expected_list

    @pytest.mark.parametrize("input_dict, expected_dict", [({"validtime_fwd": 0, "validtime_bck": 1,
                                                             "level_up": 2, "level_down": 3},
                                                            {"validtime_fwd": 0, "validtime_bck": 1,
                                                             "level_up": 2, "level_down": 3}),
                                                           ({"validtime_fwd": 0.0, "validtime_bck": 1.0,
                                                            "level_up": 2.0, "level_down": 3.0},
                                                           MSUIDefaultConfig.wms_prefetch),
                                                           ({"validtime_fwd": 0, "validtime_bck": 1},
                                                            MSUIDefaultConfig.wms_prefetch)
                                                           ])
    def test_modify_fixed_dict_options(self, input_dict, expected_dict, qtbot):
        data = {"wms_prefetch": input_dict}
        modify_config_file(data)
        self.window.open_config_editor()
        assert self.window.config_editor.last_saved["wms_prefetch"] == expected_dict

    @pytest.mark.parametrize("input_value, expected_value", [(20, 20),
                                                             ((1, 2), MSUIDefaultConfig.num_labels),
                                                             (1.3435, MSUIDefaultConfig.num_labels)
                                                             ])
    def test_modify_value(self, input_value, expected_value, qtbot):
        data = {"num_labels": input_value}
        modify_config_file(data)
        self.window.open_config_editor()
        assert self.window.config_editor.last_saved["num_labels"] == expected_value

    def test_activate_operation(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        # activate a operation
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        assert self.window.mscolab.active_operation_name == self.operation_name

    @pytest.mark.parametrize("how", ["revoked", "deleted"])
    def test_losing_the_active_operation_activates_a_local_flight_track(self, qtbot, how):
        """
        When the permission for the active operation is revoked, or the operation is deleted, the views show
        the first local flight track, which becomes the active one. They showed a nameless flight track that
        belonged to no list (#3370).
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata3[0]}})
        self._login(qtbot, emailid=self.userdata3[0], password=self.userdata3[2])
        self._activate_operation_at_index(0)
        mscolab_ = self.window.mscolab
        op_id = mscolab_.active_op_id
        self.window.actionTableView.trigger()
        tableview = self.window.get_active_views()[0]
        local = self.window.listFlightTracks.item(0).flighttrack_model
        assert tableview.waypoints_model is not local
        with mock.patch("mslib.msui.mscolab.show_popup"):
            if how == "revoked":
                mscolab_.handle_revoke_permission(op_id, mscolab_.user["id"])
            else:
                mscolab_.handle_operation_deleted(op_id)
        assert mscolab_.active_op_id is None
        assert tableview.waypoints_model is local
        assert self.window.local_active

    def test_view_open(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        # test after activating operation
        self._activate_operation_at_index(0)
        self.window.actionTableView.trigger()
        assert len(self.window.get_active_views()) == 1
        self.window.actionTopView.trigger()
        assert len(self.window.get_active_views()) == 2
        self.window.actionSideView.trigger()
        assert len(self.window.get_active_views()) == 3
        self.window.actionLinearView.trigger()
        assert len(self.window.get_active_views()) == 4

        operation = self.window.mscolab.active_op_id
        uid = self.window.mscolab.user["id"]
        active_windows = self.window.get_active_views()
        topview = active_windows[1]
        tableview = active_windows[0]
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
            self.window.mscolab.handle_update_permission(operation, uid, "viewer")
            m.assert_called_once()
        assert not tableview.btAddWayPointToFlightTrack.isEnabled()
        assert any(action.text() == "Ins WP" and not action.isEnabled() for action in topview.mpl.navbar.actions())
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
            self.window.mscolab.handle_update_permission(operation, uid, "creator")
            m.assert_called_once()
        assert tableview.btAddWayPointToFlightTrack.isEnabled()
        assert any(action.text() == "Ins WP" and action.isEnabled() for action in topview.mpl.navbar.actions())

    def test_multiple_views_and_multiple_flightpath(self, qtbot):
        """
        checks that we can have multiple topviews with the multiple flightpath dockingwidget
        and we are able to cycle a login/logout
        """
        # more operations for the user
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        for op_name in ["second", "third"]:
            with self.app.app_context():
                assert add_operation(op_name, "description")
                assert add_user_to_operation(path=op_name, emailid=self.userdata[0])

        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])

        # test after activating operation
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()

        def assert_active_views():
            # check 1 view opened
            assert len(self.window.get_active_views()) == 1
        qtbot.wait_until(assert_active_views)
        topview_0 = self.window.listViews.item(0)

        # next topview
        self.window.actionTopView.trigger()
        topview_1 = self.window.listViews.item(1)

        def assert_active_views():
            # check 2 view opened
            assert len(self.window.get_active_views()) == 2
        qtbot.wait_until(assert_active_views)

        # open multiple flightpath first window
        topview_0.window.cbTools.currentIndexChanged.emit(6)

        def assert_dock_loaded():
            assert topview_0.window.docks[5] is not None
        qtbot.wait_until(assert_dock_loaded)

        # activate all operation, this enables them in the docking widget too
        self._activate_operation_at_index(1)
        self._activate_operation_at_index(2)
        self._activate_operation_at_index(0)
        # ToDo refactor to be able to activate/deactivate by the docking widget and that it can be checked

        # open multiple flightpath second window
        topview_1.window.cbTools.currentIndexChanged.emit(6)

        def assert_dock_loaded():
            assert topview_1.window.docks[5] is not None
        qtbot.wait_until(assert_dock_loaded)

        # activate all operation, this enables them in the docking widget too
        self._activate_operation_at_index(1)
        self._activate_operation_at_index(2)
        self._activate_operation_at_index(0)
        # ToDo refactor to be able to activate/deactivate by the docking widget and that it can be checked

        def assert_label_text():
            # verify logged in
            assert self.window.usernameLabel.text() == self.userdata[1]
        qtbot.wait_until(assert_label_text)

        self.window.mscolab.logout()

        def assert_logout_text():
            assert self.window.usernameLabel.text() == "User"
        qtbot.wait_until(assert_logout_text)

        self._connect_to_mscolab(qtbot)
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        # verify logged in again
        qtbot.wait_until(assert_label_text)
        # ToDo verify all operations disabled again without a visual check

    def _login_with_multiple_flightpath_topview(self, qtbot):
        """
        Logs in, activates an operation and opens a top view with the multiple flightpath dock
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        assert topview.docks[5] is not None
        return topview

    def _login_with_closed_multiple_flightpath_topview(self, qtbot):
        """
        As _login_with_multiple_flightpath_topview, and closes the top view again
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        topview.handle_force_close()
        qtbot.wait_until(lambda: sip.isdeleted(topview))

    def test_multiple_flightpath_dock_follows_the_main_list(self, qtbot):
        """
        The multiple flightpath dock of an open top view lists the operations of the main list: an operation the
        main list gets (a new permission) or loses (a revoked permission, a deletion) is added or removed
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        operations = topview.docks[5].widget().list_operation_track
        assert operations.count() == 1
        self._add_operation_for_user("second")
        op_id = self.window.mscolab.get_op_id("second")
        self._add_to_main_list(qtbot, op_id)
        assert operations.count() == 2
        self._remove_from_main_list(qtbot, op_id)
        assert operations.count() == 1
        with qtbot.wait_signal(topview.signal_logout_mscolab):
            self.window.mscolab.logout()

    def test_main_list_changes_after_closing_a_topview_with_multiple_flightpath(self, qtbot):
        """
        The multiple flightpath dock follows the main list of operations. After the top view is closed, its
        changes must not reach the dock (RuntimeError: wrapped C/C++ object has been deleted, #3329)
        """
        self._login_with_closed_multiple_flightpath_topview(qtbot)
        self.window.mscolab.reload_operations()
        self._process_queued(qtbot)
        assert self.window.get_active_views() == []

    def test_logout_after_closing_a_topview_with_multiple_flightpath(self, qtbot):
        """
        A logout after a top view with the multiple flightpath dock was closed crashed msui with a segmentation
        fault: the main window emitted into the deleted top view (#3329). Without the fix this kills the test run.
        """
        self._login_with_closed_multiple_flightpath_topview(qtbot)
        self.window.mscolab.logout()
        assert self.window.mscolab.conn is None

    def _wms_requests_of_side_and_linear_view(self, qtbot, action):
        """
        Logs in, activates an operation, opens a side and a linear view with automatically updated WMS controls,
        and returns the map requests of the views during action(). get_all_maps is replaced by a counter, as no
        server is loaded.
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionSideView.trigger()
        self.window.actionLinearView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 2)
        controls = []
        for view in self.window.get_active_views():
            view.cbTools.currentIndexChanged.emit(1)
            controls.append(view.docks[0].widget())
        requests = []
        with mock.patch.object(wms_control.VSecWMSControlWidget, "get_all_maps",
                               lambda wms: requests.append("vsec")), \
                mock.patch.object(wms_control.LSecWMSControlWidget, "get_all_maps",
                                  lambda wms: requests.append("lsec")):
            for wms in controls:
                wms.btGetMap.setEnabled(True)
                wms.cbAutoUpdate.setChecked(True)
            action()
            for wms in controls:
                wms.btGetMap.setEnabled(False)
        return sorted(requests)

    def test_reload_requests_each_wms_image_once(self, qtbot):
        """
        A reload of the operation, e.g. after a collaborator's change, gives the views the new flight track,
        which redraws them. A second redraw requested every vertical and linear section twice (#3335).
        """
        assert self._wms_requests_of_side_and_linear_view(
            qtbot, lambda: self.window.mscolab.reload_wps_from_server()) == ["lsec", "vsec"]

    @pytest.mark.parametrize("asynchronously", [True, False])
    def test_work_asynchronously_requests_each_wms_image_once(self, qtbot, asynchronously):
        """
        Switching "Work Asynchronously" gives the views the local copy or the server's flight track once (#3335)
        """
        def toggle():
            # switching off starts from switched on: one request per view and switch
            if not asynchronously:
                self.window.workLocallyCheckbox.setChecked(True)
            self.window.workLocallyCheckbox.setChecked(asynchronously)
        requests = self._wms_requests_of_side_and_linear_view(qtbot, toggle)
        assert requests == (["lsec", "vsec"] if asynchronously else ["lsec", "lsec", "vsec", "vsec"])

    def test_reload_keeps_the_controls_of_a_viewer_disabled(self, qtbot):
        """
        A viewer can't change the operation. After a reload the roundtrip buttons were enabled again, and a
        click changed the flight track until the server refused it (#3335).
        """
        from mslib.mscolab.seed import add_user, add_user_to_operation
        viewer = ("viewer@viewer.org", "viewer", "viewer", "Viewer")
        with self.app.app_context():
            assert add_user(*viewer)
            assert add_user_to_operation(path=self.operation_name, access_level="viewer", emailid=viewer[0])
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: viewer[0]}})
        self._login(qtbot, emailid=viewer[0], password=viewer[2])
        self._activate_operation_at_index(0)
        assert self.window.mscolab.access_level == "viewer"
        self.window.actionTopView.trigger()
        self.window.actionTableView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 2)
        views = {view.name: view for view in self.window.get_active_views()}
        topview, tableview = views["Top View"], views["Table View"]
        for _ in range(2):
            self.window.mscolab.reload_wps_from_server()
            assert topview.waypoints_model is self.window.mscolab.waypoints_model
            assert not topview.btRoundtrip.isEnabled()
            assert not tableview.btRoundtrip.isEnabled()
            assert not tableview.tableWayPoints.isEnabled()
            assert not any(action.isEnabled() for action in topview.mpl.navbar.actions()
                           if action.text() in ("Ins WP", "Del WP", "Mv WP"))

    def _login_again(self, qtbot):
        self.window.mscolab.logout()
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == "User")
        self._connect_to_mscolab(qtbot)
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == self.userdata[1])

    def test_multiple_flightpath_dock_connects_once_per_login(self, qtbot):
        """
        Every login connected the multiple flightpath dock to its top view and to the operation lists again,
        logout disconnected only some of these: after N logins an operation activation reached the dock N times
        (#3339)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()

        def receivers():
            signals = [getattr(topview, name) for name in (
                "signal_activate_operation", "signal_logout_mscolab")]
            return ([topview.receivers(signal) for signal in signals] +
                    [dock.cbSlectAll2.receivers(dock.cbSlectAll2.stateChanged),
                     dock.list_operation_track.receivers(dock.list_operation_track.itemClicked),
                     dock.list_operation_track.receivers(dock.list_operation_track.itemChanged),
                     self.window.listOperationsMSC.receivers(self.window.listOperationsMSC.itemDoubleClicked)])
        after_first_login = receivers()
        for _ in range(2):
            self._login_again(qtbot)
            assert receivers() == after_first_login
        with mock.patch.object(mf.MultipleFlightpathOperations, "get_op_id") as get_op_id:
            self._activate_operation_at_index(0)
        assert get_op_id.call_count == 1

    def test_multiple_flightpath_dock_follows_added_and_removed_operations(self, qtbot):
        """
        An operation created or removed while the multiple flightpath dock is open shows up in it, or
        disappears from it, once; the dock never heard of it (#3339)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        self._login_again(qtbot)
        operations = topview.docks[5].widget().list_operation_track

        def names():
            return [operations.item(i).text() for i in range(operations.count())]
        assert names() == [self.operation_name]
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
            self._create_operation_unchecked("added_while_open", "description", category="default")
        qtbot.wait_until(lambda: "added_while_open" in names())
        assert sorted(names()) == sorted([self.operation_name, "added_while_open"])
        op_id = next(operations.item(i).op_id for i in range(operations.count())
                     if operations.item(i).text() == "added_while_open")
        self._remove_from_main_list(qtbot, op_id)
        assert names() == [self.operation_name]

    @pytest.mark.parametrize("action", ["delete", "archive"])
    def test_multiple_flightpath_dock_drops_own_deleted_or_archived_operation(self, qtbot, action):
        """
        Deleting or archiving the active operation reloaded the operation list before telling the views which
        operation went away, by then the active operation was None (#3339)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        operations = topview.docks[5].widget().list_operation_track

        def names():
            return [operations.item(i).text() for i in range(operations.count())]
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
            self._create_operation_unchecked("own_operation", "description", category="default")
        qtbot.wait_until(lambda: "own_operation" in names())
        msc_list = self.window.listOperationsMSC
        qtbot.wait_until(lambda: any(msc_list.item(i).operation_path == "own_operation"
                                     for i in range(msc_list.count())))
        self._activate_operation_at_index(
            next(i for i in range(msc_list.count()) if msc_list.item(i).operation_path == "own_operation"))
        assert self.window.mscolab.active_operation_name == "own_operation"
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes), \
                mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("own_operation", True)):
            actions = {"delete": self.window.actionDeleteOperation, "archive": self.window.actionArchiveOperation}
            actions[action].trigger()
            qtbot.wait_until(lambda: "own_operation" not in names())
        assert names() == [self.operation_name]

    def test_multiple_flightpath_dock_opened_while_logged_out(self, qtbot):
        """
        The top view kept the server's address and token after a logout: a multiple flightpath dock opened then
        connected with them, and the next login connected it a second time (#3339)
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        self.window.mscolab.logout()
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == "User")
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        assert dock.operations is None
        self._connect_to_mscolab(qtbot)
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == self.userdata[1])
        assert dock.operations is not None
        assert topview.receivers(topview.signal_activate_operation) == 1
        self.window.mscolab.logout()
        assert dock.operations is None
        assert topview.receivers(topview.signal_activate_operation) == 0

    def test_multiple_flightpath_dock_opened_on_a_local_flight_track_follows_a_new_permission(self, qtbot):
        """
        The scenario of #2269 end to end, with the server's new-permission event: the multiple flightpath dock
        opened on a local flight track before the login lists an operation someone else adds the user to, and
        follows its activation. A guard; the defects of #2269 have their own tests (an operation created while the
        dock is open, activating an operation the dock doesn't list)
        """
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == self.userdata[1])
        operations = dock.list_operation_track

        def names():
            return [operations.item(i).text() for i in range(operations.count())]
        assert names() == [self.operation_name]
        # seed tells the running server, which tells the logged in client through its socket; the test server
        # runs on a random port, not the SERVER_URL default
        with mock.patch.dict(self.app.config, {"SERVER_URL": self.url}):
            self._add_operation_for_user("added_by_someone")
        qtbot.wait_until(lambda: "added_by_someone" in names())
        assert sorted(names()) == sorted([self.operation_name, "added_by_someone"])
        msc_list = self.window.listOperationsMSC
        qtbot.wait_until(lambda: any(msc_list.item(i).operation_path == "added_by_someone"
                                     for i in range(msc_list.count())))
        added = self.window.mscolab.get_op_id("added_by_someone")
        self._activate_operation_at_index(
            next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == added))
        assert dock.operations.active_op_id == added
        self._activate_flight_track_at_index(0)
        assert dock.operations.active_op_id is None

    def _process_queued(self, qtbot):
        # queued slots, e.g. the dock's reconcile with the main list, run before a timer of 0 ms
        with qtbot.waitCallback() as callback:
            QtCore.QTimer.singleShot(0, callback)

    def _add_to_main_list(self, qtbot, op_id):
        # as a new permission does
        self.window.mscolab._add_operation_to_list(op_id)
        self._process_queued(qtbot)

    def _remove_from_main_list(self, qtbot, op_id):
        # deleted by someone else, a revoked permission does the same; msui activates a local flight track if it
        # was the active operation
        with mock.patch("mslib.msui.mscolab.show_popup"):
            self.window.mscolab.handle_operation_deleted(op_id)
        self._process_queued(qtbot)

    def _add_operation_for_user(self, path):
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        with self.app.app_context():
            assert add_operation(path, "description")
            assert add_user_to_operation(path=path, emailid=self.userdata[0])

    def _dock_operations(self, topview):
        operations = topview.docks[5].widget().list_operation_track
        return {operations.item(i).op_id: operations.item(i) for i in range(operations.count())}

    def test_multiple_flightpath_dock_drops_operation_deleted_by_another_user(self, qtbot):
        """The server's report that another user deleted an operation reaches the dock as well (#3340)"""
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        op_id = self.window.mscolab.get_op_id("second")
        assert op_id in self._dock_operations(topview)
        with mock.patch("mslib.msui.mscolab.show_popup"):
            self.window.mscolab.conn.signal_operation_deleted.emit(op_id)
            self._process_queued(qtbot)
            assert op_id not in self._dock_operations(topview)
            # a second report for it changes nothing
            self.window.mscolab.conn.signal_operation_deleted.emit(op_id)
            self._process_queued(qtbot)
        assert list(self._dock_operations(topview)) == [self.window.mscolab.active_op_id]

    def test_multiple_flightpath_dock_with_fewer_operations_than_the_main_list(self, qtbot):
        """
        Activating a local flight track went through the main window's operation list but indexed the dock's,
        and raised once the main list had more operations (#3369)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        self._add_operation_for_user("third")
        self.window.mscolab.reload_operations()
        assert self.window.listOperationsMSC.count() > len(self._dock_operations(topview))
        self._activate_flight_track_at_index(0)
        for item in self._dock_operations(topview).values():
            assert item.flags() & QtCore.Qt.ItemIsUserCheckable
            assert not item.font().bold()

    def test_multiple_flightpath_dock_keeps_the_active_operation_when_another_is_removed(self, qtbot):
        """Removing an operation that isn't the active one cleared the dock's active operation (#3369)"""
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        operations = topview.docks[5].widget().operations
        active_op_id = self.window.mscolab.active_op_id
        assert operations.active_op_id == active_op_id
        op_id = self.window.mscolab.get_op_id("second")
        self._remove_from_main_list(qtbot, op_id)
        assert operations.active_op_id == active_op_id
        assert op_id not in operations.dict_operations

    def test_multiple_flightpath_dock_ignores_an_operation_it_can_not_load(self, qtbot):
        """An operation the server doesn't return raised in the dock (#3369)"""
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        listed = list(self._dock_operations(topview))
        item = QtWidgets.QListWidgetItem("unknown")
        item.op_id, item.operation_path = 99999, "unknown"
        self.window.listOperationsMSC.addItem(item)
        self._process_queued(qtbot)
        assert list(self._dock_operations(topview)) == listed

    def test_multiple_flightpath_dock_keeps_the_local_flight_track_after_relogin(self, qtbot):
        """
        After a logout the top view and the dock kept the operation that was active; on the next login the
        dock deactivated the local flight track the main window had activated (#3373)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        self._login_again(qtbot)
        assert topview.active_op_id is None
        assert dock.active_op_id is None
        assert dock.active_flight_track is self.window.active_flight_track
        active = [dock.list_flighttrack.item(i) for i in range(dock.list_flighttrack.count())
                  if dock.list_flighttrack.item(i).flighttrack_model is self.window.active_flight_track]
        assert len(active) == 1 and active[0].font().bold()

    @pytest.mark.parametrize("revoked", ["listed", "not listed"])
    def test_removed_operation_doesnt_swallow_the_next_check(self, qtbot, revoked):
        """
        After an operation was removed from the multiple flightpath dock, also one it didn't list, the next
        check of another operation didn't draw it (#3334)
        """
        from mslib.mscolab.models import Operation
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        op_ids = {}
        with self.app.app_context():
            for name in ("second", "third"):
                assert add_operation(name, "description")
                assert add_user_to_operation(path=name, emailid=self.userdata[0])
                op_ids[name] = Operation.query.filter_by(path=name).first().id
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        operations = dock.list_operation_track
        active_op_id = dock.operations.active_op_id
        assert active_op_id is not None

        self._remove_from_main_list(qtbot, op_ids["third"] if revoked == "listed" else max(op_ids.values()) + 1)
        names = [operations.item(i).text() for i in range(operations.count())]
        assert ("third" in names) is (revoked != "listed")

        second = next(operations.item(i) for i in range(operations.count()) if operations.item(i).text() == "second")
        draw = mf.MultipleFlightpathOperations.draw_inactive_operations
        with mock.patch.object(mf.MultipleFlightpathOperations, "draw_inactive_operations", autospec=True,
                               side_effect=draw) as drawn:
            second.setCheckState(QtCore.Qt.Checked)
        assert drawn.call_count == 1
        # its flight track is shown
        assert dock.operations.dict_operations[second.op_id]["patch"] is not None
        # the active operation stays active, its flight track isn't drawn a second time (#3351 review)
        assert dock.operations.active_op_id == active_op_id
        assert dock.operations.dict_operations[active_op_id]["patch"] is None

    def test_dock_opened_before_login_doesnt_swallow_the_first_check(self, qtbot):
        """
        With the multiple flightpath dock open before the login, the first check of an operation didn't draw it:
        the flag set while the operations were listed was never cleared (#3351 review)
        """
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        with self.app.app_context():
            assert add_operation("second", "description")
            assert add_user_to_operation(path="second", emailid=self.userdata[0])
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        operations = dock.list_operation_track
        qtbot.wait_until(lambda: any(operations.item(i).text() == "second" for i in range(operations.count())))

        second = next(operations.item(i) for i in range(operations.count()) if operations.item(i).text() == "second")
        draw = mf.MultipleFlightpathOperations.draw_inactive_operations
        with mock.patch.object(mf.MultipleFlightpathOperations, "draw_inactive_operations", autospec=True,
                               side_effect=draw) as drawn:
            second.setCheckState(QtCore.Qt.Checked)
        assert drawn.call_count == 1
        assert dock.operations.dict_operations[second.op_id]["patch"] is not None

    @staticmethod
    def _count_operation_draws():
        draw = mf.MultipleFlightpathOperations.draw_inactive_operations
        return mock.patch.object(mf.MultipleFlightpathOperations, "draw_inactive_operations", autospec=True,
                                 side_effect=draw)

    def test_multiple_flightpath_dock_adding_an_operation_doesnt_redraw(self, qtbot):
        """
        Programmatic changes of the dock's operation list went through itemChanged like a user's check, and
        flags told them apart (#3334); adding an operation redrew the dock, only a user's check redraws, once
        """
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        self._add_operation_for_user("third")
        third = self.window.mscolab.get_op_id("third")
        with self._count_operation_draws() as drawn:
            self._add_to_main_list(qtbot, third)
            assert third in self._dock_operations(topview)
            assert drawn.call_count == 0
            self._dock_operations(topview)[self.window.mscolab.get_op_id("second")].setCheckState(QtCore.Qt.Checked)
            assert drawn.call_count == 1

    def _activate(self, list_widget, index, activation):
        if activation == "enter":
            self.window.activateWindow()
            list_widget.setCurrentRow(index)
            QtTest.QTest.keyClick(list_widget, QtCore.Qt.Key_Return)
        elif list_widget is self.window.listOperationsMSC:
            self._activate_operation_at_index(index)
        else:
            self._activate_flight_track_at_index(index)

    @pytest.mark.parametrize("activation", ["double-click", "enter"])
    def test_multiple_flightpath_dock_follows_an_activated_local_flight_track(self, qtbot, activation):
        """
        Activating a local flight track with Enter, not by double-click, left the operation active in the multiple
        flightpath dock and in the top view (#3351 review)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        old_op_id = dock.operations.active_op_id
        assert old_op_id is not None
        self._activate(self.window.listFlightTracks, 0, activation)
        assert self.window.local_active
        assert topview.active_op_id is None
        assert dock.operations.active_op_id is None
        item = self._dock_operations(topview)[old_op_id]
        assert not item.font().bold()
        assert item.flags() & QtCore.Qt.ItemIsUserCheckable
        assert dock.active_flight_track is self.window.active_flight_track

    @pytest.mark.parametrize("activation", ["double-click", "enter"])
    def test_multiple_flightpath_dock_follows_an_activated_operation(self, qtbot, activation):
        """
        Activating an operation with Enter, not by double-click, left the local flight track active in the multiple
        flightpath dock (#3351 review)
        """
        self.window.create_new_flight_track()
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        local = dock.active_flight_track
        assert local is not None
        self._activate(self.window.listOperationsMSC, 0, activation)
        assert dock.operations.active_op_id == self.window.mscolab.active_op_id
        assert dock.active_flight_track is None
        items = [dock.list_flighttrack.item(i) for i in range(dock.list_flighttrack.count())]
        item = next(item for item in items if item.flighttrack_model is local)
        assert not item.font().bold()
        assert item.flags() & QtCore.Qt.ItemIsUserCheckable
        # the next check of a local flight track draws it
        other = next(item for item in items if item.flighttrack_model is not local)
        draw = mf.MultipleFlightpathControlWidget.drawInactiveFlighttracks
        with mock.patch.object(mf.MultipleFlightpathControlWidget, "drawInactiveFlighttracks", autospec=True,
                               side_effect=draw) as drawn:
            other.setCheckState(QtCore.Qt.Checked)
        assert drawn.call_count == 1

    def test_multiple_flightpath_dock_opened_after_switching_to_a_local_flight_track(self, qtbot):
        """
        The top view kept the operation that was active before a local flight track: a multiple flightpath dock
        opened afterwards deactivated the local flight track (#3356 review)
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        self._activate_flight_track_at_index(0)
        assert self.window.local_active
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        assert dock.operations.active_op_id is None
        assert dock.active_flight_track is self.window.active_flight_track
        bold = [dock.list_flighttrack.item(i).flighttrack_model for i in range(dock.list_flighttrack.count())
                if dock.list_flighttrack.item(i).font().bold()]
        assert bold == [self.window.active_flight_track]

    def test_multiple_flightpath_dock_removed_operation_leaves_the_legend(self, qtbot):
        """A removed operation stayed in the top view's legend (#3356 review)"""
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        op_id = self.window.mscolab.get_op_id("second")
        self._dock_operations(topview)[op_id].setCheckState(QtCore.Qt.Checked)
        assert "second" in dock.flightpath_dict
        self._remove_from_main_list(qtbot, op_id)
        assert "second" not in dock.flightpath_dict

    def test_multiple_flightpath_dock_with_an_active_operation_it_doesnt_list(self, qtbot):
        """
        After msui activated an operation the dock doesn't list, e.g. one the main list got later or an unarchived
        one, the next activation raised KeyError in the dock (#3356 review)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        self._add_operation_for_user("third")
        self.window.mscolab.reload_operations()
        third = self.window.mscolab.get_op_id("third")
        assert third not in self._dock_operations(topview)
        msc_list = self.window.listOperationsMSC

        def index(op_id):
            return next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == op_id)
        europe = self.window.mscolab.get_op_id(self.operation_name)
        self._activate_operation_at_index(index(third))
        assert dock.operations.active_op_id == third
        # a KeyError in a slot, which pytest-qt reports as a failure
        self._activate_operation_at_index(index(europe))
        assert dock.operations.active_op_id == europe

    def test_multiple_flightpath_dock_follows_the_category(self, qtbot):
        """
        The dock's operations were those of the category at the login; another user's deletion of an operation
        of another category didn't reach the dock (#3356 review)
        """
        self._second_in_other_category()
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        op_id = self.window.mscolab.get_op_id("second")
        assert op_id in self._dock_operations(topview)
        self.window.filterCategoryCb.setCurrentText("default")
        msc_list = self.window.listOperationsMSC
        qtbot.wait_until(lambda: op_id not in self._dock_operations(topview))
        self.window.filterCategoryCb.setCurrentText("*ANY*")
        qtbot.wait_until(lambda: op_id in self._dock_operations(topview))
        assert sorted(self._dock_operations(topview)) == sorted(msc_list.item(i).op_id for i in range(msc_list.count()))

    def _second_in_other_category(self):
        from mslib.mscolab.models import Operation, db
        self._add_operation_for_user("second")
        with self.app.app_context():
            Operation.query.filter_by(path="second").first().category = "other"
            db.session.commit()
        modify_config_file({"MSCOLAB_category": "*ANY*"})

    def test_multiple_flightpath_dock_activation_loads_only_the_activated_operation(self, qtbot):
        """
        A new operation is activated during the reload, before the category filter is applied: the dock loaded
        the operations of every category for it, one request each
        """
        self._second_in_other_category()
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        second = self.window.mscolab.get_op_id("second")
        self.window.filterCategoryCb.setCurrentText("default")
        qtbot.wait_until(lambda: second not in self._dock_operations(topview))
        names = []
        request = mf.MultipleFlightpathOperations.request_wps_from_server

        def recorded(operations, op_id):
            names.append(op_id)
            return request(operations, op_id)
        with mock.patch.object(mf.MultipleFlightpathOperations, "request_wps_from_server", autospec=True,
                               side_effect=recorded), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
            self._create_operation_unchecked("new", "description", category="default")
            new = self.window.mscolab.get_op_id("new")
            qtbot.wait_until(lambda: new in self._dock_operations(topview))
            self._process_queued(qtbot)
        assert second not in names
        assert second not in self._dock_operations(topview)

    def test_multiple_flightpath_dock_compares_once_per_change_of_the_main_list(self, qtbot):
        """
        A reload clears the main list and adds its operations one by one: the dock compared its operations
        once per row, and tried again each time to load an operation it couldn't
        """
        self._add_operation_for_user("second")
        self._add_operation_for_user("third")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        with mock.patch.object(mf.MultipleFlightpathOperations, "reconcile", autospec=True) as reconcile:
            self.window.mscolab.reload_operations()
            self._process_queued(qtbot)
        assert reconcile.call_count == 1
        assert len(self._dock_operations(topview)) == 3

    def test_multiple_flightpath_dock_keeps_the_active_operation_the_filter_hides(self, qtbot):
        """
        The dock dropped the active operation when the category filter hid it, msui kept it active; it goes once
        another one is active
        """
        self._second_in_other_category()
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        europe = self.window.mscolab.active_op_id
        self.window.filterCategoryCb.setCurrentText("other")
        msc_list = self.window.listOperationsMSC
        qtbot.wait_until(lambda: all(msc_list.item(i).op_id != europe for i in range(msc_list.count())))
        self._process_queued(qtbot)
        assert self.window.mscolab.active_op_id == europe
        assert dock.operations.active_op_id == europe
        assert self._dock_operations(topview)[europe].font().bold()
        self._activate_flight_track_at_index(0)
        qtbot.wait_until(lambda: europe not in self._dock_operations(topview))

    def test_multiple_flightpath_dock_follows_a_rename(self, qtbot):
        """A renamed operation kept its old name in the dock and in the legend"""
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        europe = self.window.mscolab.active_op_id
        second = self.window.mscolab.get_op_id("second")
        self._dock_operations(topview)[second].setCheckState(QtCore.Qt.Checked)
        assert "second" in dock.flightpath_dict
        msc_list = self.window.listOperationsMSC
        self._activate_operation_at_index(next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == second))
        with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("renamed", True)), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
            self.window.actionRenameOperation.trigger()
        self._process_queued(qtbot)
        operations = self._dock_operations(topview)
        assert sorted(operations) == sorted([europe, second])
        assert operations[second].text() == "renamed"
        assert "second" not in dock.flightpath_dict

    def test_multiple_flightpath_dock_ignores_an_error_reply_of_the_server(self, qtbot):
        """
        An error page of the server or a proxy instead of the operation's waypoints raised in the dock's slot,
        and the operations after it weren't listed
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        self._add_operation_for_user("second")
        second = self.window.mscolab.get_op_id("second")
        reply = mock.Mock(ok=False, status_code=502, text="<html>Bad Gateway</html>")
        with mock.patch.object(mf, "mscolab_get", return_value=reply):
            self.window.mscolab.reload_operations()
            self._process_queued(qtbot)
        assert second not in self._dock_operations(topview)
        # listed with the next change of the main list
        self.window.mscolab.reload_operations()
        self._process_queued(qtbot)
        assert second in self._dock_operations(topview)

    def test_multiple_flightpath_dock_ignores_a_colour_chosen_before_a_relogin(self, qtbot):
        """
        The colour dialog stays open: a colour chosen after a logout and a new login went to the operations of
        the earlier login, which raised KeyError
        """
        from mslib.msui.utils.colordialog import CustomColorDialog
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        second = self.window.mscolab.get_op_id("second")
        item = self._dock_operations(topview)[second]
        item.setCheckState(QtCore.Qt.Checked)
        dock.list_operation_track.setCurrentItem(item)
        dock.operations.select_color()
        dialog = dock.findChild(CustomColorDialog)
        self._login_again(qtbot)
        colour = dock.operations.get_color(second)
        # a KeyError in a slot, which pytest-qt reports as a failure
        dialog.color_selected.emit(QtGui.QColor("red"))
        dialog.close()
        assert dock.operations.get_color(second) == colour

    def test_multiple_flightpath_dock_ignores_a_colour_for_a_removed_operation(self, qtbot):
        """The colour dialog stays open: a colour chosen after the operation was removed raised KeyError"""
        from mslib.msui.utils.colordialog import CustomColorDialog
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        op_id = self.window.mscolab.get_op_id("second")
        item = self._dock_operations(topview)[op_id]
        item.setCheckState(QtCore.Qt.Checked)
        dock.list_operation_track.setCurrentItem(item)
        dock.operations.select_color()
        dialog = dock.findChild(CustomColorDialog)
        self._remove_from_main_list(qtbot, op_id)
        # a KeyError in a slot, which pytest-qt reports as a failure
        dialog.color_selected.emit(QtGui.QColor("red"))
        dialog.close()

    def test_multiple_flightpath_dock_ignores_a_colour_for_an_operation_activated_meanwhile(self, qtbot):
        """
        The colour dialog stays open: a colour chosen after its operation was activated went to the active item,
        which shows the colour of the options; the dock refuses to open the dialog for the active operation
        """
        from mslib.msui.utils.colordialog import CustomColorDialog
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        op_id = self.window.mscolab.get_op_id("second")
        item = self._dock_operations(topview)[op_id]
        item.setCheckState(QtCore.Qt.Checked)
        dock.list_operation_track.setCurrentItem(item)
        dock.operations.select_color()
        dialog = dock.findChild(CustomColorDialog)
        msc_list = self.window.listOperationsMSC
        self._activate_operation_at_index(next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == op_id))
        assert dock.operations.active_op_id == op_id
        colour = dock.operations.get_color(op_id)
        icon_colour = item.icon().pixmap(20, 10).toImage().pixelColor(5, 5)
        assert icon_colour != QtGui.QColor("red")
        dialog.color_selected.emit(QtGui.QColor("red"))
        dialog.close()
        assert dock.operations.get_color(op_id) == colour
        assert item.icon().pixmap(20, 10).toImage().pixelColor(5, 5) == icon_colour

    @pytest.mark.parametrize("switch_to", ["local flight track", "operation"])
    def test_multiple_flightpath_dock_switches_without_the_server(self, qtbot, switch_to):
        """
        Before a switch the dock fetches the active operation's waypoints from the server, to draw it as an
        inactive operation; a connection error raised in the slot and left the dock half switched
        """
        self._add_operation_for_user("second")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        europe = self.window.mscolab.get_op_id(self.operation_name)
        assert dock.operations.active_op_id == europe
        msc_list = self.window.listOperationsMSC
        second_index = next(i for i in range(msc_list.count()) if msc_list.item(i).operation_path == "second")
        with mock.patch.object(mf, "mscolab_get", side_effect=requests.exceptions.ConnectionError("down")):
            if switch_to == "operation":
                second = msc_list.item(second_index).op_id
                # the main window loads the operation itself, only the dock's fetch fails
                self._activate_operation_at_index(second_index)
                assert dock.operations.active_op_id == second
            else:
                self._activate_flight_track_at_index(0)
                assert dock.operations.active_op_id is None
                assert dock.active_flight_track is self.window.active_flight_track

    def test_multiple_flightpath_dock_lists_an_unarchived_operation(self, qtbot):
        """Archiving removed the operation from the dock, unarchiving didn't list it again"""
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        operations = dock.list_operation_track

        def names():
            return [operations.item(i).text() for i in range(operations.count())]
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
            self._create_operation_unchecked("archived", "description", category="default")
        qtbot.wait_until(lambda: "archived" in names())
        msc_list = self.window.listOperationsMSC
        qtbot.wait_until(lambda: any(msc_list.item(i).operation_path == "archived" for i in range(msc_list.count())))
        self._activate_operation_at_index(
            next(i for i in range(msc_list.count()) if msc_list.item(i).operation_path == "archived"))
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
            self.window.actionArchiveOperation.trigger()
            qtbot.wait_until(lambda: "archived" not in names())
        browser = self.window.mscolab.operation_archive_browser
        archived = browser.listArchivedOperations
        item = next(archived.item(i) for i in range(archived.count()) if archived.item(i).operation_path == "archived")
        browser.select_archived_operation(item)
        browser.unarchive_operation()
        self._process_queued(qtbot)
        assert sorted(names()) == sorted([self.operation_name, "archived"])
        op_id = self.window.mscolab.get_op_id("archived")
        self._activate_operation_at_index(
            next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == op_id))
        assert dock.operations.active_op_id == op_id
        assert self._dock_operations(topview)[op_id].font().bold()

    @pytest.mark.parametrize("current", ["other", "none"])
    def test_multiple_flightpath_dock_colour_goes_to_the_operation_it_was_chosen_for(self, qtbot, current):
        """
        The colour dialog isn't modal: the colour went to the item current when it was chosen, or raised without one
        """
        from mslib.msui.utils.colordialog import CustomColorDialog
        self._add_operation_for_user("second")
        self._add_operation_for_user("third")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        operations = self._dock_operations(topview)
        chosen = operations[self.window.mscolab.get_op_id("second")]
        other = operations[self.window.mscolab.get_op_id("third")]
        chosen.setCheckState(QtCore.Qt.Checked)
        dock.list_operation_track.setCurrentItem(chosen)
        dock.operations.select_color()
        dialog = dock.findChild(CustomColorDialog)
        other_icon = other.icon().pixmap(20, 10).toImage().pixelColor(5, 5)
        dock.list_operation_track.setCurrentItem(other if current == "other" else None)
        dialog.color_selected.emit(QtGui.QColor("red"))
        dialog.close()
        assert dock.operations.get_color(chosen.op_id) == QtGui.QColor("red").getRgbF()
        assert chosen.icon().pixmap(20, 10).toImage().pixelColor(5, 5) == QtGui.QColor("red")
        assert other.icon().pixmap(20, 10).toImage().pixelColor(5, 5) == other_icon

    def test_multiple_flightpath_dock_select_all_operations_draws_once(self, qtbot):
        """'Select all' drew the operations once per item"""
        self._add_operation_for_user("second")
        self._add_operation_for_user("third")
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        with self._count_operation_draws() as drawn:
            dock.cbSlectAll2.setCheckState(QtCore.Qt.Checked)
        assert drawn.call_count == 1
        assert all(item.checkState() == QtCore.Qt.Checked for item in self._dock_operations(topview).values())

    @pytest.mark.parametrize("activation", ["double-click", "enter"])
    def test_multiple_flightpath_dock_draws_the_last_local_flight_track_as_it_was(self, qtbot, activation):
        """
        After switching from a local flight track to an operation, the dock drew the flight track without the
        changes made while it was active (#3356 review)
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self.window.actionTopView.trigger()
        qtbot.wait_until(lambda: len(self.window.get_active_views()) == 1)
        topview = self.window.listViews.item(0).window
        topview.cbTools.currentIndexChanged.emit(6)
        dock = topview.docks[5].widget()
        local = self.window.active_flight_track
        local.insertRows(0, rows=1, waypoints=[Waypoint(10, 10, 0)])
        self._activate(self.window.listOperationsMSC, 0, activation)
        assert len(dock.dict_flighttrack[local]["wp_data"]) == len(local.all_waypoint_data())

    @pytest.mark.parametrize("activation", ["double-click", "enter"])
    def test_multiple_flightpath_dock_draws_the_last_operation_as_it_is(self, qtbot, activation):
        """
        After switching from an operation to a local flight track, the dock drew the operation with the waypoints
        it had loaded at login (#3356 review)
        """
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        op_id = dock.operations.active_op_id
        current = WaypointsTableModel(waypoints=[Waypoint(0, 0, 0), Waypoint(10, 10, 0), Waypoint(20, 20, 0)])
        with mock.patch.object(mf.MultipleFlightpathOperations, "load_wps_from_server", return_value=current):
            self._activate(self.window.listFlightTracks, 0, activation)
        assert len(dock.operations.dict_operations[op_id]["wp_data"]) == 3

    def test_multiple_flightpath_dock_colour_of_an_active_operation_it_doesnt_list(self, qtbot):
        """The colour of an active operation the dock doesn't list raised KeyError (#3356 review)"""
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        self._add_operation_for_user("third")
        self.window.mscolab.reload_operations()
        third = self.window.mscolab.get_op_id("third")
        msc_list = self.window.listOperationsMSC
        self._activate_operation_at_index(next(i for i in range(msc_list.count()) if msc_list.item(i).op_id == third))
        assert dock.operations.active_op_id == third
        dock.ft_vertices_color((1.0, 0.0, 0.0, 1.0))

    def test_multiple_flightpath_dock_legend_follows_the_colour_of_the_active_operation(self, qtbot):
        """The colour of the active operation, set in the top view's options, reaches the legend"""
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        dock.operations.ft_color_update((1.0, 0.0, 0.0, 1.0))
        assert dock.flightpath_dict[self.operation_name][0] == (1.0, 0.0, 0.0, 1.0)

    def test_multiple_flightpath_dock_adding_a_flight_track_after_logout(self, qtbot):
        """Adding a local flight track after a logout raised in the dock (#3356 review)"""
        topview = self._login_with_multiple_flightpath_topview(qtbot)
        dock = topview.docks[5].widget()
        self.window.mscolab.logout()
        qtbot.wait_until(lambda: self.window.usernameLabel.text() == "User")
        listed = dock.list_flighttrack.count()
        self.window.create_new_flight_track()
        qtbot.wait_until(lambda: dock.list_flighttrack.count() == listed + 1)

    def test_marked_bold_only_in_multiple_flight_path_operations_for_active_operation(self, qtbot):
        """
        checks that when we use operations only the operations is bold marked not the flighttrack too
        """
        # more operations for the user
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        for op_name in ["second", "third"]:
            with self.app.app_context():
                assert add_operation(op_name, "description")
                assert add_user_to_operation(path=op_name, emailid=self.userdata[0])

        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])

        # test after activating operation
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()

        def assert_active_views():
            # check 1 view opened
            assert len(self.window.get_active_views()) == 1
        qtbot.wait_until(assert_active_views)

        topview_0 = self.window.listViews.item(0)
        assert topview_0.window.tv_window_exists is True
        # open multiple flightpath first window
        topview_0.window.cbTools.currentIndexChanged.emit(6)

        def assert_dock_loaded():
            assert topview_0.window.docks[5] is not None
        qtbot.wait_until(assert_dock_loaded)
        assert topview_0.window.active_op_id is not None

        list_flighttrack = topview_0.window.docks[5].widget().list_flighttrack
        list_operation_track = topview_0.window.docks[5].widget().list_operation_track

        for i in range(list_operation_track.count()):
            listItem = list_operation_track.item(i)
            if self.window.mscolab.active_op_id == listItem.op_id:
                assert listItem.font().bold() is True
        for i in range(list_flighttrack.count()):
            listItem = list_flighttrack.item(i)
            assert listItem.font().bold() is False

    def test_correct_active_op_id_in_topview(self, qtbot):
        """
        checks that active_op_id is set
        """
        # more operations for the user
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        for op_name in ["second", "third"]:
            with self.app.app_context():
                assert add_operation(op_name, "description")
                assert add_user_to_operation(path=op_name, emailid=self.userdata[0])

        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])

        assert self.window.mscolab.active_op_id is None
        # test after activating operation
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        selected_op_id = self.window.mscolab.active_op_id
        self.window.actionTopView.trigger()

        def assert_active_views():
            # check 1 view opened
            assert len(self.window.get_active_views()) == 1
        qtbot.wait_until(assert_active_views)
        topview_0 = self.window.listViews.item(0)
        assert topview_0.window.active_op_id is not None
        assert topview_0.window.active_op_id == selected_op_id

    def test_multiple_flightpath_switching_to_flighttrack_and_logout(self, qtbot):
        """
        checks that we can switch in topviews with the multiple flightpath dockingwidget
        between local flight track and operations, and we are able to cycle a login/logout
        """
        # more operations for the user
        from mslib.mscolab.seed import add_operation, add_user_to_operation
        for op_name in ["second", "third"]:
            with self.app.app_context():
                assert add_operation(op_name, "description")
                assert add_user_to_operation(path=op_name, emailid=self.userdata[0])

        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])

        # test after activating operation
        self._activate_operation_at_index(0)
        self.window.actionTopView.trigger()

        def assert_active_views():
            # check 1 view opened
            assert len(self.window.get_active_views()) == 1
        qtbot.wait_until(assert_active_views)
        topview_0 = self.window.listViews.item(0)
        assert topview_0.window.tv_window_exists is True
        topview_0.window.setAttribute(QtCore.Qt.WA_DeleteOnClose)

        def assert_attribute():
            assert topview_0.window.testAttribute(QtCore.Qt.WA_DeleteOnClose)
        qtbot.wait_until(assert_attribute)

        # open multiple flightpath first window
        topview_0.window.cbTools.currentIndexChanged.emit(6)

        def assert_dock_loaded():
            assert topview_0.window.docks[5] is not None
        qtbot.wait_until(assert_dock_loaded)

        # activate all operation, this enables them in the docking widget too
        self._activate_operation_at_index(1)
        self._activate_operation_at_index(2)
        self._activate_operation_at_index(0)
        # ToDo refactor to be able to activate/deactivate by the docking widget and that it can be checked

        self._activate_flight_track_at_index(0)
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
            topview_0.window.close()

        def assert_window_closed():
            assert topview_0.window.tv_window_exists is False
        qtbot.wait_until(assert_window_closed)

        def assert_label_text():
            # verify logged in
            assert self.window.usernameLabel.text() == self.userdata[1]
        qtbot.wait_until(assert_label_text)

        self.window.mscolab.logout()

        def assert_logout_text():
            assert self.window.usernameLabel.text() == "User"
        qtbot.wait_until(assert_logout_text)

        self._connect_to_mscolab(qtbot)
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        # verify logged in again
        qtbot.wait_until(assert_label_text)
        # ToDo verify all operations disabled again without a visual check

    @mock.patch("PyQt5.QtWidgets.QFileDialog.getSaveFileName",
                return_value=(os.path.join(constants.MSCOLAB_DATA_DIR, 'test_export.ftml'),
                              "Flight track (*.ftml)"))
    def test_handle_export(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.actionExportFlightTrackFTML.trigger()
        export_file_path = str(Path(self.window.mscolab.data_dir) / 'mscolab' / 'filedata' / 'test_export.ftml')
        exported_waypoints = WaypointsTableModel(filename=export_file_path)
        wp_count = len(self.window.mscolab.waypoints_model.waypoints)
        assert wp_count == 2
        for i in range(wp_count):
            assert exported_waypoints.waypoint_data(i).lat == self.window.mscolab.waypoints_model.waypoint_data(i).lat

    @pytest.mark.skipif(
        sys.platform == "darwin",
        reason="This test is flaky on macOS because of some cleanup error in temporary files.",
    )
    @pytest.mark.parametrize("name", [("example.ftml", "actionImportFlightTrackFTML", 5),
                                      ("example.csv", "actionImportFlightTrackCSV", 5),
                                      ("example.txt", "actionImportFlightTrackTXT", 5),
                                      ("flitestar.txt", "actionImportFlightTrackFliteStar", 10)])
    def test_import_file(self, name, qtbot):
        self.window.remove_plugins()
        with mock.patch("mslib.msui.msui_mainwindow.config_loader", return_value=self.import_plugins):
            self.window.add_import_plugins("qt")
        file_path = str(Path(self.sample_path) / name[0])
        with mock.patch("mslib.msui.msui_mainwindow.get_open_filenames", return_value=[file_path]) as mockopen:
            self._connect_to_mscolab(qtbot)
            modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
            self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
            self._activate_operation_at_index(0)
            wp = self.window.mscolab.waypoints_model
            assert len(wp.waypoints) == 2
            for action in self.window.menuImportFlightTrack.actions():
                if action.objectName() == name[1]:
                    with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
                        action.trigger()
                        m.assert_called_once()
                    break
            assert mockopen.call_count == 1
            imported_wp = self.window.mscolab.waypoints_model
            assert len(imported_wp.waypoints) == name[2]

    def test_none_import_file(self, qtbot):
        with mock.patch("mslib.msui.msui_mainwindow.get_open_filenames", return_value=None) as mockopen:
            self._connect_to_mscolab(qtbot)
            modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
            self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
            self._activate_operation_at_index(0)
            wp = self.window.mscolab.waypoints_model
            assert len(wp.waypoints) == 2
            for action in self.window.menuImportFlightTrack.actions():
                if action.objectName() == "actionImportFlightTrackFTML":
                    action.trigger()
                    break
            assert mockopen.call_count == 1
            imported_wp = self.window.mscolab.waypoints_model
            assert len(imported_wp.waypoints) == 2

    def test_work_locally_toggle(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        self.window.workLocallyCheckbox.setChecked(True)
        self.window.mscolab.waypoints_model.invert_direction()
        wpdata_local = self.window.mscolab.waypoints_model.waypoint_data(0)
        self.window.workLocallyCheckbox.setChecked(False)
        wpdata_server = self.window.mscolab.waypoints_model.waypoint_data(0)
        assert wpdata_local.lat != wpdata_server.lat

    def test_work_locally_shows_the_operation_name(self, qtbot):
        # the local copy is named after the operation, the views show its name, not the file's (#2508)
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        operation_name = self.window.mscolab.active_operation_name
        self.window.actionTopView.trigger()
        topview = self.window.get_active_views()[0]
        self.window.workLocallyCheckbox.setChecked(True)
        assert self.window.mscolab.waypoints_model.name == operation_name
        assert operation_name in topview.windowTitle()
        # a change is saved to the local copy
        self.window.mscolab.waypoints_model.invert_direction()
        assert self.window.mscolab.waypoints_model.name == operation_name
        self.window.mscolab.reload_view_windows()
        assert operation_name in topview.windowTitle()
        assert "mscolab_operation" not in topview.windowTitle()

    def test_work_locally_renames_the_local_copy_of_older_msui(self, qtbot):
        # msui before 12.0.0 stored every local copy as mscolab_operation.ftml
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        operation_name = self.window.mscolab.active_operation_name
        local_dir = self.window.mscolab.local_operation_dir()
        local_dir.mkdir(parents=True, exist_ok=True)
        old_copy = WaypointsTableModel(xml_content=self.window.mscolab.waypoints_model.get_xml_content())
        old_copy.invert_direction()
        old_copy.save_to_ftml(str(local_dir / "mscolab_operation.ftml"))
        self.window.workLocallyCheckbox.setChecked(True)
        assert Path(self.window.mscolab.local_ftml_file) == local_dir / f"{operation_name}.ftml"
        assert not (local_dir / "mscolab_operation.ftml").exists()
        # the local changes are kept
        assert self.window.mscolab.waypoints_model.waypoint_data(0).lat == old_copy.waypoint_data(0).lat

    @pytest.mark.parametrize("operation_name, directory", [
        ("..", "__"), ("../../outside", ".._.._outside"), ("absolute", None), ("a\\b:c", "a_b_c"), ("con", "con_")])
    def test_work_locally_stays_in_data_dir(self, qtbot, operation_name, directory):
        # the operation name comes from the server, a malicious one must not choose where msui writes
        if operation_name == "absolute":
            # not in the parameters, pytest-xdist needs the same test ids in every worker
            operation_name = str(Path(ROOT_DIR) / "outside")
            directory = operation_name.replace("/", "_").replace("\\", "_").replace(":", "_")
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        local_data_dir = Path(self.window.mscolab.data_dir) / "local_colabdata"
        files_before = {path for path in Path(ROOT_DIR).rglob("*.ftml")
                        if not path.is_relative_to(local_data_dir)}
        self.window.mscolab.active_operation_name = operation_name
        self.window.workLocallyCheckbox.setChecked(True)
        # unsafe characters are replaced, the local copy stays in the data directory
        assert self.window.workLocallyCheckbox.isChecked()
        assert Path(self.window.mscolab.local_ftml_file) == (
            local_data_dir / self.userdata[1] / directory / f"{directory}.ftml")
        assert Path(self.window.mscolab.local_ftml_file).is_file()
        assert {path for path in Path(ROOT_DIR).rglob("*.ftml")
                if not path.is_relative_to(local_data_dir)} == files_before

    @pytest.mark.skipif(sys.platform.startswith("win"), reason="symbolic links need privileges on Windows")
    def test_work_locally_refuses_dir_outside_data_dir(self, qtbot, tmp_path):
        # e.g. a symbolic link in the data directory, the containment check catches it
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        user_dir = Path(self.window.mscolab.data_dir) / "local_colabdata" / self.userdata[1]
        user_dir.mkdir(parents=True, exist_ok=True)
        (user_dir / self.window.mscolab.active_operation_name).symlink_to(tmp_path, target_is_directory=True)
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critical:
            self.window.workLocallyCheckbox.setChecked(True)
        critical.assert_called_once()
        assert not self.window.workLocallyCheckbox.isChecked()
        assert self.window.mscolab.local_ftml_file is None
        assert list(tmp_path.iterdir()) == []

    @mock.patch("mslib.msui.mscolab.get_open_filename", return_value=os.path.join(sample_path, u"example.ftml"))
    def test_browse_add_operation(self, mockopen, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        assert self.window.listOperationsMSC.model().rowCount() == 0
        self.window.actionAddOperation.trigger()
        self.window.mscolab.add_proj_dialog.path.setText(str("example"))
        self.window.mscolab.add_proj_dialog.description.setText(str("example"))
        self.window.mscolab.add_proj_dialog.category.setText(str("example"))
        QtTest.QTest.mouseClick(self.window.mscolab.add_proj_dialog.browse, QtCore.Qt.LeftButton)
        okWidget = self.window.mscolab.add_proj_dialog.buttonBox.button(
            self.window.mscolab.add_proj_dialog.buttonBox.Ok)
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
            QtTest.QTest.mouseClick(okWidget, QtCore.Qt.LeftButton)

            def assert_():
                m.assert_called_once()
            qtbot.wait_until(assert_)

        def assert_():
            assert self.window.listOperationsMSC.model().rowCount() == 1
            item = self.window.listOperationsMSC.item(0)
            assert item.operation_path == "example"
            assert item.access_level == "creator"
        qtbot.wait_until(assert_)

    def test_add_operation(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "Alpha", "Description Alpha")
        with (mock.patch("PyQt5.QtWidgets.QLineEdit.text", return_value=None),
              mock.patch("PyQt5.QtWidgets.QErrorMessage.showMessage") as m):
            self._create_operation_unchecked("Alpha2", "Description Alpha")
            m.assert_called_once_with("Path can't be empty")
        with (mock.patch("PyQt5.QtWidgets.QTextEdit.toPlainText", return_value=None),
              mock.patch("PyQt5.QtWidgets.QErrorMessage.showMessage") as m):
            self._create_operation_unchecked("Alpha3", "Description Alpha")
            m.assert_called_once_with("Description can't be empty")
        with mock.patch("PyQt5.QtWidgets.QErrorMessage.showMessage") as m:
            self._create_operation_unchecked("/", "Description Alpha")
            m.assert_called_once_with("Path can't contain spaces or special characters")
        self._create_operation(qtbot, "reproduce-test", "Description Test")
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_operation_name == "Alpha"
        self._activate_operation_at_index(1)
        assert self.window.mscolab.active_operation_name == "reproduce-test"

    def test_handle_delete_operation(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "berta@something.org"}})
        self._create_user(qtbot, "berta", "berta@something.org", "something", "Test User")
        assert self.window.usernameLabel.text() == 'berta'
        assert self.window.connectBtn.isVisible() is False
        assert self.window.listOperationsMSC.model().rowCount() == 0
        operation_name = "flight7"
        self._create_operation(qtbot, operation_name, "Description flight7")
        # check for operation dir is created on server
        assert os.path.isdir(os.path.join(MSCOLAB_DATA_DIR, operation_name))

        self._activate_operation_at_index(0)
        op_id = self.window.mscolab.get_op_id(operation_name)
        assert op_id is not None
        assert self.window.listOperationsMSC.model().rowCount() == 1
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m, \
                mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("flight7", True)):
            self.window.actionDeleteOperation.trigger()
            qtbot.wait_until(
                lambda: m.assert_called_once_with(
                    self.window, "Information", 'Active operation "flight7" is inaccessible!')
            )
        assert self.window.mscolab.active_op_id is None
        op_id = self.window.mscolab.get_op_id(operation_name)
        assert op_id is None
        # check operation dir name removed
        assert os.path.isdir(os.path.join(MSCOLAB_DATA_DIR, operation_name)) is False

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    def test_handle_leave_operation(self, mockmessage, qtbot):
        self._connect_to_mscolab(qtbot)

        modify_config_file({"MSS_auth": {self.url: self.userdata3[0]}})
        self._login(qtbot, self.userdata3[0], self.userdata3[2])
        assert self.window.usernameLabel.text() == self.userdata3[1]
        assert self.window.connectBtn.isVisible() is False

        assert self.window.listOperationsMSC.model().rowCount() == 1
        assert self.window.mscolab.active_op_id is None
        self._activate_operation_at_index(0)
        op_id = self.window.mscolab.active_op_id
        assert op_id is not None

        self.window.actionTopView.trigger()
        assert len(self.window.get_active_views()) == 1
        self.window.actionSideView.trigger()
        assert len(self.window.get_active_views()) == 2

        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self.window.actionLeaveOperation.trigger()
            qtbot.wait_until(
                lambda: m.assert_called_once_with(
                    self.window, "Information", 'Active operation "kerala" is inaccessible!')
            )

        def assert_leave_operation_done():
            assert self.window.mscolab.active_op_id is None
            assert self.window.listViews.count() == 0
            assert self.window.listOperationsMSC.model().rowCount() == 0
        qtbot.wait_until(assert_leave_operation_done)

    @mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("new_name", True))
    def test_handle_rename_operation(self, mocktext, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        assert self.window.listOperationsMSC.model().rowCount() == 1
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self.window.actionRenameOperation.trigger()
            m.assert_called_once_with(self.window, "Rename successful", "Operation is renamed successfully.")
        assert self.window.mscolab.active_op_id is not None
        assert self.window.mscolab.active_operation_name == "new_name"

    def test_rename_operation_keeps_one_operation_list_reload(self, qtbot):
        """
        Every rename connected the operation list update to reload_operation_list once more, so each update
        reloaded the list once per rename so far (#3333). The server tells all clients after a rename.
        """
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        conn = self.window.mscolab.conn
        updates = []
        conn.signal_operation_list_updated.connect(lambda: updates.append(1))
        receivers = conn.receivers(conn.signal_operation_list_updated)
        operations = self.window.listOperationsMSC
        activation_receivers = operations.receivers(operations.itemActivated)
        for name in ("renamed_once", "renamed_twice"):
            with mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=(name, True)), \
                    mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok):
                self.window.actionRenameOperation.trigger()
            assert self.window.mscolab.active_operation_name == name
        # the update the server sends to all clients after a rename reaches this one too (a lower bound, the
        # server may send other updates as well)
        qtbot.wait_until(lambda: len(updates) >= 2)
        # a rename and the reloads of the operation list add no connection
        assert conn.receivers(conn.signal_operation_list_updated) == receivers
        assert operations.receivers(operations.itemActivated) == activation_receivers

    @mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("new_description", True))
    def test_update_description(self, mocktext, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        assert self.window.listOperationsMSC.model().rowCount() == 1
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self.window.actionChangeDescription.trigger()
            m.assert_called_once_with(self.window, "Update successful", "Description is updated successfully.")
        assert self.window.mscolab.active_op_id is not None
        assert self.window.mscolab.active_operation_description == "new_description"

    def test_create_operation_too_large(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        answer = mock.Mock(status_code=413, text="", json=lambda: {
            "success": False, "message": "Request too large. The limit is 16.0 MiB."})
        with mock.patch.object(self.window.mscolab.conn, "request_post", return_value=answer), \
                mock.patch("PyQt5.QtWidgets.QErrorMessage.showMessage") as show_message:
            self._create_operation_unchecked("large", "large flight track")
        show_message.assert_called_once_with(
            "The flight track is too large for the MSColab server. Request too large. The limit is 16.0 MiB.")

    def test_archive_operation(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        assert self.window.listOperationsMSC.model().rowCount() == 1
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes), \
            mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self.window.actionArchiveOperation.trigger()
            qtbot.wait_until(
                lambda: m.assert_called_once_with(
                    self.window, "Information", 'Active operation "flight1234" is inaccessible!')
            )
        assert self.window.mscolab.active_op_id is None

    @mock.patch("PyQt5.QtWidgets.QInputDialog.getText", return_value=("new_category", True))
    def test_update_category(self, mocktext, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        assert self.window.listOperationsMSC.model().rowCount() == 1
        assert self.window.mscolab.active_operation_category == "example"
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self.window.actionChangeCategory.trigger()
            m.assert_called_once_with(self.window, "Update successful", "Category is updated successfully.")
        assert self.window.mscolab.active_op_id is not None
        assert self.window.mscolab.active_operation_category == "new_category"

    def test_any_special_category(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._create_operation(qtbot, "flight5678", "Description flight5678", category="furtherexample")
        # all operations of two defined categories are found
        assert self.window.mscolab.selected_category == "*ANY*"
        operation_pathes = [self.window.mscolab.ui.listOperationsMSC.item(i).operation_path for i in
                            range(self.window.mscolab.ui.listOperationsMSC.count())]
        assert ["flight1234", "flight5678"] == operation_pathes
        self.window.mscolab.ui.filterCategoryCb.setCurrentIndex(2)
        # only operation of furtherexample are found
        assert self.window.mscolab.selected_category == "furtherexample"
        operation_pathes = [self.window.mscolab.ui.listOperationsMSC.item(i).operation_path for i in
                            range(self.window.mscolab.ui.listOperationsMSC.count())]
        assert ["flight5678"] == operation_pathes

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_get_op_id(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "anton@something.org"}})
        self._create_user(qtbot, "anton", "anton@something.org", "something", "Test User")
        assert self.window.usernameLabel.text() == 'anton'
        assert self.window.connectBtn.isVisible() is False
        assert self.window.listOperationsMSC.model().rowCount() == 0
        for path in ("flight2", "flight3", "flight4"):
            self._create_operation(qtbot, path, f"Description {path}")
        listed = {self.window.listOperationsMSC.item(row).operation_path: self.window.listOperationsMSC.item(row).op_id
                  for row in range(self.window.listOperationsMSC.count())}
        assert {path: self.window.mscolab.get_op_id(path) for path in listed} == listed
        assert len(set(listed.values())) == 3
        assert self.window.mscolab.get_op_id("flight5") is None

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_get_operation(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "berta@something.org"}})
        self._create_user(qtbot, "berta", "berta@something.org", "something", "Test User")
        assert self.window.usernameLabel.text() == 'berta'
        assert self.window.connectBtn.isVisible() is False
        assert self.window.listOperationsMSC.model().rowCount() == 0
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        operation = self.window.mscolab.get_operation(self.window.mscolab.active_op_id)
        assert operation.path == "flight1234"
        assert operation.access_level == "creator"
        assert self.window.mscolab.get_operation(self.window.mscolab.active_op_id + 1000) is None

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_open_chat_window(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        assert self.window.listOperationsMSC.model().rowCount() == 1
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        self.window.actionChat.trigger()
        assert self.window.mscolab.chat_window is not None

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_close_chat_window(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        self.window.actionChat.trigger()
        self.window.mscolab.close_chat_window()
        assert self.window.mscolab.chat_window is None

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_paste_image_into_chat(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "pasteuser@something.org"}})
        self._create_user(qtbot, "pasteuser", "pasteuser@something.org", "something", "Test User")
        self._create_operation(qtbot, "flightpaste", "Description flightpaste")
        self._activate_operation_at_index(0)
        self.window.actionChat.trigger()
        chat_window = self.window.mscolab.chat_window

        image = QtGui.QImage(4, 4, QtGui.QImage.Format_RGB32)
        image.fill(QtCore.Qt.red)
        mime_data = QtCore.QMimeData()
        mime_data.setImageData(image)
        chat_window.messageText.insertFromMimeData(mime_data)

        assert chat_window.attachment_type == MessageType.IMAGE
        pasted_path = chat_window.attachment
        assert os.path.exists(pasted_path)
        assert chat_window.messageText.isReadOnly()

        # cancelling (or sending) cleans up the temporary file
        chat_window.send_message_state()
        assert chat_window.attachment is None
        assert not os.path.exists(pasted_path)

    @mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok)
    def test_delete_operation_from_list(self, mockbox, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "other@something.org"}})
        self._create_user(qtbot, "other", "other@something.org", "something", "Test User")
        assert self.window.usernameLabel.text() == 'other'
        assert self.window.connectBtn.isVisible() is False
        assert self.window.listOperationsMSC.model().rowCount() == 0
        self._create_operation(qtbot, "flight3", "Description flight3")
        self._activate_operation_at_index(0)
        op_id = self.window.mscolab.get_op_id("flight3")
        self.window.mscolab.delete_operation_from_list(op_id)
        assert self.window.mscolab.active_op_id is None

    @pytest.mark.parametrize("answer", [QtWidgets.QMessageBox.Yes, QtWidgets.QMessageBox.No])
    def test_logout_everywhere(self, qtbot, answer):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        token = self.window.mscolab.token
        with mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=answer) as question:
            self.window.mscolab.logout_everywhere_action.trigger()
        question.assert_called_once()
        authorized = requests.get(f"{self.url}/test_authorized", params={"token": token}, timeout=10).text
        if answer == QtWidgets.QMessageBox.Yes:
            # the server revoked every token of the user, this msui is logged out too
            assert authorized == "False"
            assert self.window.usernameLabel.isVisible() is False
            assert self.window.connectBtn.isVisible() is True
            # this machine needs the password again too
            assert self.url + "something@something.org" not in mslib.msui.utils.auth.keyring.get_keyring().passwords
        else:
            assert authorized == "True"
            assert self.window.usernameLabel.isVisible() is True

    def test_profile_reset_password_opens_the_reset_page(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        # as for a server that sends emails; the test server doesn't
        self.window.mscolab.server_status.mail_enabled = True
        self.window.mscolab.open_profile_window()
        assert self.window.mscolab.profile_dialog.resetPasswordBtn.isEnabled()
        with mock.patch("PyQt5.QtGui.QDesktopServices.openUrl") as open_url:
            QtTest.QTest.mouseClick(self.window.mscolab.profile_dialog.resetPasswordBtn, QtCore.Qt.LeftButton)
        open_url.assert_called_once()
        assert open_url.call_args.args[0].toString() == f"{self.url}/reset_request"

    def test_profile_reset_password_disabled_without_mail(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        # the test server sends no emails and says so in its status
        assert self.window.mscolab.server_status.mail_enabled is False
        self.window.mscolab.open_profile_window()
        button = self.window.mscolab.profile_dialog.resetPasswordBtn
        assert not button.isEnabled()
        assert "sends no emails" in button.toolTip()

    @mock.patch("PyQt5.QtWidgets.QMessageBox.question", return_value=QtWidgets.QMessageBox.Yes)
    def test_user_delete(self, mockmessage, qtbot):
        from mslib.mscolab.models import Permission, User
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        u_id = self.window.mscolab.user['id']
        self.window.mscolab.open_profile_window()
        # Uses 'TestKeyring' from conftest.py for verification.
        passwords = mslib.msui.utils.auth.keyring.get_keyring().passwords
        assert self.url + "something@something.org" in passwords
        assert "MSCOLAB_AUTH_" + self.url, "something@something.org" in passwords
        QtTest.QTest.mouseClick(self.window.mscolab.profile_dialog.deleteAccountBtn, QtCore.Qt.LeftButton)
        assert self.window.listOperationsMSC.model().rowCount() == 0
        assert self.window.usernameLabel.isVisible() is False
        assert self.window.connectBtn.isVisible() is True
        assert (
            self.url + "something@something.org"
            not in mslib.msui.utils.auth.keyring.get_keyring().passwords
        )
        assert "MSCOLAB_AUTH_" + self.url, "something@something.org" not in (
            mslib.msui.utils.auth.keyring.get_keyring().passwords
        )
        with self.app.app_context():
            assert User.query.filter_by(emailid='something').count() == 0
            assert Permission.query.filter_by(u_id=u_id).count() == 0

    def test_open_help_dialog(self):
        self.window.actionMSColabHelp.trigger()
        assert self.window.mscolab.help_dialog is not None

    def test_close_help_dialog(self, qtbot):
        self.window.actionMSColabHelp.trigger()
        assert self.window.mscolab.help_dialog is not None
        QtTest.QTest.mouseClick(
            self.window.mscolab.help_dialog.okayBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert self.window.mscolab.help_dialog is None
        qtbot.wait_until(assert_)

    def test_file_save_refused_shows_why_and_reloads(self, qtbot):
        # e.g. the operation was archived while the user was editing it
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        op_id = self.window.mscolab.active_op_id
        with mock.patch("mslib.msui.mscolab.show_popup") as popup, \
                mock.patch.object(self.window.mscolab, "reload_wps_from_server") as reload:
            self.window.mscolab.conn.handle_file_save_refused(
                json.dumps({"op_id": op_id, "message": "The operation was archived."}))
            popup.assert_called_once()
            assert "The operation was archived." in popup.call_args.args[2]
            reload.assert_called_once()
            # a refusal for another operation than the active one is ignored
            self.window.mscolab.conn.handle_file_save_refused(json.dumps({"op_id": op_id + 1000, "message": "x"}))
            popup.assert_called_once()

    def test_new_permission_lists_the_operation_of_the_permission(self, qtbot):
        # the operations of a user come in no particular order, "four" was created after "europe"
        from mslib.mscolab.seed import add_user_to_operation
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "four", "Description four")
        with self.app.app_context():
            assert add_user_to_operation(path=self.operation_name, access_level="collaborator",
                                         emailid="something@something.org")
        mscolab_ = self.window.mscolab
        op_id = mscolab_.get_op_id(self.operation_name)
        mscolab_.render_new_permission(op_id, mscolab_.user["id"])
        # the event can come again, e.g. for a second socket of the user
        mscolab_.render_new_permission(op_id, mscolab_.user["id"])
        operations = self.window.listOperationsMSC
        listed = [operations.item(row).text() for row in range(operations.count())]
        assert listed == ["europe - collaborator", "four - creator"]
        assert self.window.listOperationsMSC.item(0).op_id == op_id

    def test_waypoint_change_is_sent_once(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        mscolab_ = self.window.mscolab
        model = mscolab_.waypoints_model
        with mock.patch.object(mscolab_.conn, "save_file") as save_file, \
                mock.patch("mslib.msui.flighttrack.save_settings_qsettings"):
            # times and fuel are not part of the flight plan
            model.setData(model.index(0, TIME_UTC), "2030-01-01 12:00:00")
            model.set_performance_settings(dict(model.performance_settings, fuel=1000))
            save_file.assert_not_called()
            model.setData(model.index(0, LON), QtCore.QVariant(model.waypoint_data(0).lon + 1))
            save_file.assert_called_once()
            assert save_file.call_args.args[:2] == (mscolab_.active_op_id, model.get_xml_content())
            for change in (lambda: model.insertRows(1, waypoints=[Waypoint(50., 10., 200.)]),
                           lambda: model.removeRows(1),
                           model.invert_direction):
                save_file.reset_mock()
                change()
                save_file.assert_called_once()
                assert save_file.call_args.args[1] == model.get_xml_content()
            save_file.reset_mock()
            # a reloaded flight track, e.g. after the server refused the change, is sent again when it changes
            mscolab_.waypoints_model = WaypointsTableModel(xml_content=model.get_xml_content())
            mscolab_.handle_waypoints_changed()
            assert save_file.call_count == 1
            # a version name is always sent
            mscolab_.handle_waypoints_changed(version_name="imported")
            assert save_file.call_count == 2

    def test_user_chosen_text_is_not_markup(self, qtbot):
        markup = '<b>bold</b><img src="file://attacker.example/s/x.png">'
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "markup@something.org"}})
        self._create_user(qtbot, markup, "markup@something.org", "something", markup)
        assert self.window.usernameLabel.textFormat() == QtCore.Qt.PlainText

        self.window.mscolab.profile_action.trigger()
        dialog = self.window.mscolab.profile_dialog
        assert dialog.usernameLabel_2.text() == markup
        assert dialog.fullNameLabel_2.text() == markup
        for label in (dialog.usernameLabel_2, dialog.fullNameLabel_2, dialog.emailLabel_2):
            assert label.textFormat() == QtCore.Qt.PlainText

        self._create_operation(qtbot, "flight1234", "flight1234")
        self._activate_operation_at_index(0)
        # as received from the server, the description editor of msui would turn the markup into formatting
        self.window.mscolab.set_operation_desc_label(markup)
        assert self.window.activeOperationDesc.textFormat() == QtCore.Qt.PlainText
        assert markup in self.window.activeOperationDesc.text()
        # msui allows no markup in categories, but the server does not check them
        self.window.mscolab.active_operation_category = markup
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information") as m:
            self.window.mscolab.view_description()
        text = m.call_args.args[2]
        assert "<b>bold</b>" not in text
        assert "<img" not in text
        assert text.count("&lt;b&gt;bold&lt;/b&gt;") == 3

    def test_request_get_raises_on_rejected_token(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        conn = self.window.mscolab.conn
        conn.request_post(endpoints.LOGOUT_EVERYWHERE)
        with pytest.raises(MSColabSessionExpiredError):
            conn.request_get(endpoints.OPERATIONS)

    def test_view_description_with_revoked_token(self, qtbot):
        # issue #3220, e.g. "Log out everywhere" on another device
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        self.window.mscolab.conn.request_post(endpoints.LOGOUT_EVERYWHERE)
        with mock.patch("mslib.msui.mscolab.show_popup") as popup, \
                mock.patch("PyQt5.QtWidgets.QMessageBox.information") as information:
            self.window.mscolab.view_description()
        popup.assert_called_once()
        assert "Session expired" in popup.call_args.args[2]
        information.assert_not_called()
        assert self.window.mscolab.conn is None
        assert self.window.connectBtn.isVisible() is True

    def test_view_description_with_unreachable_server(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self._create_operation(qtbot, "flight1234", "Description flight1234")
        self._activate_operation_at_index(0)
        with mock.patch.object(self.window.mscolab.conn, "request_get",
                               side_effect=requests.exceptions.ConnectionError), \
                mock.patch("PyQt5.QtWidgets.QMessageBox.information") as information:
            self.window.mscolab.view_description()
        assert "Creator: <b>unknown</b>" in information.call_args.args[2]
        # still logged in
        assert self.window.mscolab.conn is not None

    def test_render_new_permission_after_logout(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, self.userdata[0], self.userdata[2])
        mscolab = self.window.mscolab
        user_id = mscolab.user["id"]
        op_id = mscolab.get_op_id(self.operation_name)
        mscolab.logout()

        # Simulate delivery of a permission event queued before logout.
        mscolab.render_new_permission(op_id, user_id)
        assert self.window.listOperationsMSC.count() == 0

    def test_render_new_permission_with_revoked_token(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self.window.mscolab.conn.request_post(endpoints.LOGOUT_EVERYWHERE)
        with mock.patch("mslib.msui.mscolab.show_popup") as popup:
            self.window.mscolab.render_new_permission(1, self.window.mscolab.user["id"])
        popup.assert_called_once()
        assert "Session expired" in popup.call_args.args[2]
        assert self.window.mscolab.conn is None

    def test_profile_dialog(self, qtbot):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        self.window.mscolab.profile_action.trigger()
        # case: default gravatar is set and no messagebox is called
        assert self.window.mscolab.prof_diag is not None
        # case: trying to fetch non-existing gravatar
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critbox:
            self.window.mscolab.fetch_profile_image(refresh=True)
            critbox.assert_called_once()
        assert not self.window.mscolab.profile_dialog.gravatarLabel.pixmap().isNull()

    @pytest.mark.parametrize("outcome, message", [
        ("ok", "Please add your email"), ("not found", "Gravatar not found"), ("timeout", "Could not fetch Gravatar"),
        ("no image", "Could not fetch Gravatar"), ("too large", "Could not fetch Gravatar"),
        ("cmyk", "Please add your email"), ("tiff", "Could not fetch Gravatar"),
        ("save fails", "Could not fetch Gravatar"), ("chunk too large", "Could not fetch Gravatar"),
        ("broken png", "Could not fetch Gravatar")])
    def test_fetch_gravatar_with_a_timeout(self, qtbot, monkeypatch, tmp_path, outcome, message):
        """The Gravatar was downloaded with urlretrieve, without a timeout: a server not answering blocked msui"""
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: "something@something.org"}})
        self._create_user(qtbot, "something", "something@something.org", "something", "Test User")
        from mslib.msui.utils import constants as msui_constants
        # a directory of its own, nothing is left for later tests
        monkeypatch.setattr(msui_constants, "GRAVATAR_DIR_PATH", tmp_path / "gravatars")
        self.window.mscolab.profile_action.trigger()
        email_hash = hashlib.md5(self.window.mscolab.email.encode("utf-8").lower(), usedforsecurity=False).hexdigest()
        cached = msui_constants.GRAVATAR_DIR_PATH / f"{email_hash}.png"
        cached.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (4, 4), color="red").save(cached)
        before = cached.read_bytes()
        png = io.BytesIO()
        Image.new("RGB", (8, 8), color="cyan").save(png, format="PNG")
        response = mock.Mock(content=png.getvalue())
        get = mock.Mock(return_value=response)
        if outcome == "not found":
            response.raise_for_status.side_effect = requests.exceptions.HTTPError("404 Not Found")
        elif outcome == "timeout":
            get.side_effect = requests.exceptions.ConnectTimeout()
        elif outcome == "no image":
            response.content = b"<html>proxy page</html>"
        elif outcome == "cmyk":
            # PNG can't store CMYK; saving it as the Gravatar raised OSError
            jpeg = io.BytesIO()
            Image.new("CMYK", (8, 8)).save(jpeg, format="JPEG")
            response.content = jpeg.getvalue()
        elif outcome == "tiff":
            # a format a Gravatar doesn't come in, not opened
            tiff = io.BytesIO()
            Image.new("RGB", (8, 8)).save(tiff, format="TIFF")
            response.content = tiff.getvalue()
        # "too large": PIL refuses an image with more than twice MAX_IMAGE_PIXELS (DecompressionBombError)
        max_pixels = 10 if outcome == "too large" else Image.MAX_IMAGE_PIXELS
        # "save fails": e.g. a full disk while the Gravatar is written
        save = Image.Image.save
        if outcome == "save fails":
            save = mock.Mock(side_effect=OSError("No space left on device"))
        # "chunk too large": e.g. a text chunk decompressing beyond MAX_TEXT_CHUNK raises ValueError in Pillow
        image_open = Image.open
        if outcome == "chunk too large":
            image_open = mock.Mock(side_effect=ValueError("Decompressed data too large"))
        elif outcome == "broken png":
            # an IDAT chunk shorter than its data: Pillow then reads image data as the next chunk header
            broken = bytearray(png.getvalue())
            idat = broken.index(b"IDAT") - 4
            broken[idat:idat + 4] = (1).to_bytes(4, "big")
            response.content = bytes(broken)
            with pytest.raises(SyntaxError):
                Image.open(io.BytesIO(response.content)).load()
        with mock.patch.object(mscolab.requests, "get", get), mock.patch("mslib.msui.mscolab.show_popup") as popup, \
                mock.patch.object(Image, "MAX_IMAGE_PIXELS", max_pixels), \
                mock.patch.object(Image.Image, "save", save), mock.patch.object(Image, "open", image_open):
            self.window.mscolab.fetch_gravatar(refresh=True)
        get.assert_called_once()
        assert get.call_args.kwargs["timeout"] == tuple(config_loader(dataset="MSCOLAB_timeout"))
        popup.assert_called_once()
        assert popup.call_args.args[2].startswith(message)
        if outcome in ("ok", "cmyk"):
            assert Image.open(cached).size == (8, 8)
        else:
            # a failed refresh keeps the cached Gravatar, also for an answer that isn't an image or a failed write
            assert cached.read_bytes() == before
        # no temporary file is left
        assert [path.name for path in cached.parent.iterdir()] == [cached.name]

    def test_upload_and_fetch_profile_image(self, qtbot, tmp_path):
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, self.userdata[0], self.userdata[2])
        self.window.mscolab.profile_action.trigger()
        initial_pixmap = self.window.mscolab.profile_dialog.gravatarLabel.pixmap().toImage()

        # Creating a new image and storing it at a temporary path
        new_image = Image.new('RGB', (64, 64), color='cyan')
        img_byte_arr = io.BytesIO()
        new_image.save(img_byte_arr, format='JPEG')
        img_byte_arr.seek(0)
        temp_image_path = tmp_path / 'new_profile_image.jpg'
        with open(temp_image_path, 'wb') as f:
            f.write(img_byte_arr.getvalue())

        # Mocking the QFileDialog to select the image
        with mock.patch('PyQt5.QtWidgets.QFileDialog.getOpenFileName',
                        return_value=(str(temp_image_path), 'Image (*.jpg)')):
            with mock.patch.object(QtWidgets.QMessageBox, 'information'):
                self.window.mscolab.upload_image()

        def pixmap_updated():
            updated_pixmap = self.window.mscolab.profile_dialog.gravatarLabel.pixmap().toImage()
            assert initial_pixmap != updated_pixmap
        qtbot.wait_until(pixmap_updated)
        uploaded_pixmap = self.window.mscolab.profile_dialog.gravatarLabel.pixmap().toImage()

        self.window.mscolab.fetch_profile_image(refresh=True)
        qtbot.wait_until(pixmap_updated)
        fetched_pixmap = self.window.mscolab.profile_dialog.gravatarLabel.pixmap().toImage()

        assert initial_pixmap != fetched_pixmap
        assert uploaded_pixmap == fetched_pixmap

    def test_activate_operation_updates_active_users(self, qtbot):
        """
        Test that selecting an operation updates the active users label correctly.
        """
        # Login and activate an operation
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(qtbot, emailid=self.userdata[0], password=self.userdata[2])
        self._activate_operation_at_index(0)
        assert self.window.mscolab.active_op_id is not None
        assert self.window.mscolab.active_operation_name == self.operation_name

        # Testing that the label is updated after an operation is selected
        def assert_active_users_label_updated():
            assert self.window.mscolab.ui.userCountLabel.text() == "Active Users: 1"
        qtbot.wait_until(assert_active_users_label_updated)

        # Testing that the label is indeed hidden after we select a flight track and vice versa
        self._activate_flight_track_at_index(0)
        assert not self.window.mscolab.ui.userCountLabel.isVisible()
        self._activate_operation_at_index(0)
        assert self.window.mscolab.ui.userCountLabel.isVisible()

    def _connect_to_mscolab(self, qtbot):
        self.connect_window = mscolab.MSColab_ConnectDialog(parent=self.window, mscolab=self.window.mscolab)
        self.window.mscolab.connect_window = self.connect_window
        self.connect_window.urlCb.setEditText(self.url)
        self.connect_window.show()
        QtTest.QTest.mouseClick(self.connect_window.connectBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert not self.connect_window.connectBtn.isVisible()
            assert self.connect_window.disconnectBtn.isVisible()
        qtbot.wait_until(assert_)

    def _login(self, qtbot, emailid, password):
        self.connect_window.loginEmailLe.setText(emailid)
        self.connect_window.loginPasswordLe.setText(password)
        QtTest.QTest.mouseClick(self.connect_window.loginBtn, QtCore.Qt.LeftButton)

        def assert_():
            assert self.window.mscolab.connect_window is None
        qtbot.wait_until(assert_)

    def _create_user(self, qtbot, username, email, password, fullname):
        QtTest.QTest.mouseClick(self.connect_window.addUserBtn, QtCore.Qt.LeftButton)
        self.connect_window.newUsernameLe.setText(str(username))
        self.connect_window.newEmailLe.setText(str(email))
        self.connect_window.newPasswordLe.setText(str(password))
        self.connect_window.newConfirmPasswordLe.setText(str(password))
        self.connect_window.newFullnameLe.setText(str(fullname))
        okWidget = self.connect_window.newUserBb.button(self.connect_window.newUserBb.Ok)
        QtTest.QTest.mouseClick(okWidget, QtCore.Qt.LeftButton)

        def assert_user_created():
            assert self.window.usernameLabel.text() == username
            assert self.window.connectBtn.isVisible() is False
        qtbot.wait_until(assert_user_created)

    def _create_operation_unchecked(self, path, description, category="example"):
        self.window.actionAddOperation.trigger()
        self.window.mscolab.add_proj_dialog.path.setText(str(path))
        self.window.mscolab.add_proj_dialog.description.setText(str(description))
        self.window.mscolab.add_proj_dialog.category.setText(category)
        okWidget = self.window.mscolab.add_proj_dialog.buttonBox.button(
            self.window.mscolab.add_proj_dialog.buttonBox.Ok)
        QtTest.QTest.mouseClick(okWidget, QtCore.Qt.LeftButton)

    def _create_operation(self, qtbot, path, description, category="example"):
        self.total_created_operations = self.total_created_operations + 1
        with mock.patch("PyQt5.QtWidgets.QMessageBox.information", return_value=QtWidgets.QMessageBox.Ok) as m:
            self._create_operation_unchecked(path, description, category)
            m.assert_called_once_with(
                self.window,
                "Creation successful",
                "Your operation was created successfully.",
            )

        def assert_operation_is_listed():
            assert self.window.listOperationsMSC.model().rowCount() == self.total_created_operations
        qtbot.wait_until(assert_operation_is_listed)

    def _activate_operation_at_index(self, index):
        # The main window must be on top
        self.window.activateWindow()
        # get the item by its index
        item = self.window.listOperationsMSC.item(index)
        point = self.window.listOperationsMSC.visualItemRect(item).center()
        QtTest.QTest.mouseClick(self.window.listOperationsMSC.viewport(), QtCore.Qt.LeftButton, pos=point)
        QtTest.QTest.mouseDClick(self.window.listOperationsMSC.viewport(), QtCore.Qt.LeftButton, pos=point)

    def _activate_flight_track_at_index(self, index):
        # The main window must be on top
        self.window.activateWindow()
        # get the item by its index
        item = self.window.listFlightTracks.item(index)
        point = self.window.listFlightTracks.visualItemRect(item).center()
        QtTest.QTest.mouseClick(self.window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)
        QtTest.QTest.mouseDClick(self.window.listFlightTracks.viewport(), QtCore.Qt.LeftButton, pos=point)
