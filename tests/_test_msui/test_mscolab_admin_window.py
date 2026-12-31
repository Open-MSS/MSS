# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_mscolab_admin_window
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module is used to test mscolab-operation related gui.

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

import mock
import pytest

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets
from tests import constants
from mslib.msui import mscolab
from mslib.msui import msui
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.schemas import UpdateOperationRequest
from mslib.msui.utils.config import modify_config_file


class Test_MscolabAdminWindow:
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
            assert add_user_to_operation(path=self.operation_name, emailid=self.userdata[0], access_level="creator")
            self.user = get_user(self.userdata[0])
            assert add_user("collaborator@example.de", "example", "example", "Example")
            assert add_user_to_operation(path=self.operation_name,
                                         emailid="collaborator@example.de", access_level="collaborator")
            assert add_user("viewer@example.de", "viewer", "viewer", "Viewer")
            assert add_user_to_operation(path=self.operation_name, emailid="viewer@example.de", access_level="viewer")
            assert add_user("name1@example.de", "name1", "name1", "Name1")
            assert add_user("name2@example.de", "name2", "name2", "Name2")
            assert add_operation("paris", "test paris")
            assert add_user_to_operation(path="paris", emailid=self.userdata[0], access_level="creator")
            assert add_user_to_operation(path="paris", emailid="name1@example.de")
            assert add_operation("tokyo", "test tokyo")
            assert add_user_to_operation(path="tokyo", emailid=self.userdata[0], access_level="creator")

        self.window = msui.MSUIMainWindow(local_operations_data=constants.MSCOLAB_DATA_DIR)
        self.window.create_new_flight_track()
        self.window.show()
        # connect and login to mscolab
        self._connect_to_mscolab(qtbot)
        modify_config_file({"MSS_auth": {self.url: self.userdata[0]}})
        self._login(emailid=self.userdata[0], password=self.userdata[2])
        # activate operation and open chat window
        self._activate_operation_at_index(0)
        self.window.actionManageUsers.trigger()
        self.admin_window = self.window.mscolab.admin_window
        QtTest.QTest.qWaitForWindowExposed(self.window)
        yield
        self.window.mscolab.logout()
        if self.window.mscolab.admin_window:
            self.window.mscolab.admin_window.close()
        if self.window.mscolab.conn:
            self.window.mscolab.conn.disconnect()
        with mock.patch("PyQt5.QtWidgets.QMessageBox.warning", return_value=QtWidgets.QMessageBox.Yes):
            self.window.close()

    def test_permission_filter(self):
        len_added_users = self.admin_window.modifyUsersTable.rowCount()
        # Change filter to viewer
        self.admin_window.modifyUsersPermissionFilter.currentTextChanged.emit("viewer")
        # Check how many users are visible
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == 1
        # Change it back to all
        self.admin_window.modifyUsersPermissionFilter.currentTextChanged.emit("all")
        # Check how many rows are visible
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == len_added_users

    def test_text_search_filter(self):
        len_unadded_users = self.admin_window.addUsersTable.rowCount()
        len_added_users = self.admin_window.modifyUsersTable.rowCount()
        # Text Search in add users Table
        QtTest.QTest.keyClicks(self.admin_window.addUsersSearch, "name1")
        visible_row_count = self._get_visible_row_count(self.admin_window.addUsersTable)
        assert visible_row_count == 1
        self.admin_window.addUsersSearch.setText("")
        QtTest.QTest.keyClicks(self.admin_window.addUsersSearch, "")
        visible_row_count = self._get_visible_row_count(self.admin_window.addUsersTable)
        assert visible_row_count == len_unadded_users
        # Text Search in modify users Table
        QtTest.QTest.keyClicks(self.admin_window.modifyUsersSearch, "example")
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == 1
        self.admin_window.modifyUsersSearch.setText("")
        QtTest.QTest.keyClicks(self.admin_window.modifyUsersSearch, "")
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == len_added_users

    def test_permission_and_text_together(self):
        QtTest.QTest.keyClicks(self.admin_window.modifyUsersSearch, "viewer")
        self.admin_window.modifyUsersPermissionFilter.currentTextChanged.emit("viewer")
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == 1
        self.admin_window.modifyUsersPermissionFilter.currentTextChanged.emit("admin")
        visible_row_count = self._get_visible_row_count(self.admin_window.modifyUsersTable)
        assert visible_row_count == 0

    @pytest.mark.parametrize("name, users", [("addUsers", ["name1", "name2"]), ("modifyUsers", ["example", "viewer"])])
    def test_selected_user_stays_visible(self, name, users):
        """
        Searching for another user doesn't hide a selected one: the buttons, e.g. "Delete", apply to both
        """
        table = getattr(self.admin_window, f"{name}Table")
        search = getattr(self.admin_window, f"{name}Search")
        for user in users:
            search.setText(user)
            QtTest.QTest.mouseClick(table.viewport(), QtCore.Qt.LeftButton, pos=self._get_position(table, user))
        assert self._get_visible_users(table) == users
        assert self._get_selected_users(table) == users

    @pytest.mark.parametrize("name, button, users", [("addUsers", "deselectAllAddBtn", ["name1", "name2"]),
                                                     ("modifyUsers", "deselectAllModifyBtn", ["example", "viewer"])])
    def test_deselected_user_is_hidden(self, name, button, users):
        """
        A user that doesn't match the search disappears when it is deselected
        """
        table = getattr(self.admin_window, f"{name}Table")
        self._select_users(table, users)
        getattr(self.admin_window, f"{name}Search").setText("other")
        assert self._get_visible_users(table) == users
        # the mouse moves a little during the click: this must not deselect the next user, which moves up
        pos = self._get_position(table, users[0])
        QtTest.QTest.mousePress(table.viewport(), QtCore.Qt.LeftButton, pos=pos)
        pos += QtCore.QPoint(1, 0)
        QtWidgets.QApplication.sendEvent(table.viewport(), QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove, pos, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        QtTest.QTest.mouseRelease(table.viewport(), QtCore.Qt.LeftButton, pos=pos)
        assert self._get_visible_users(table) == users[1:]
        assert self._get_selected_users(table) == users[1:]
        QtTest.QTest.mouseClick(getattr(self.admin_window, button), QtCore.Qt.LeftButton)
        assert self._get_visible_users(table) == []

    @pytest.mark.parametrize("next_is_selected", [True, False])
    @pytest.mark.parametrize("name, users", [("addUsers", ["name1", "name2"]), ("modifyUsers", ["example", "viewer"])])
    def test_double_click_changes_only_one_user(self, name, users, next_is_selected):
        """
        The first click of a double-click hides the user, so the second one is on the next user, which moves up
        """
        table = getattr(self.admin_window, f"{name}Table")
        search = getattr(self.admin_window, f"{name}Search")
        if next_is_selected:
            self._select_users(table, users)
            search.setText("other")
        else:
            QtTest.QTest.mouseClick(table.viewport(), QtCore.Qt.LeftButton, pos=self._get_position(table, users[0]))
            search.setText(users[1])
        assert self._get_visible_users(table) == users
        # the order of the events of a real double-click: QTest.mouseDClick sends a different one
        pos = self._get_position(table, users[0])
        QtTest.QTest.mousePress(table.viewport(), QtCore.Qt.LeftButton, pos=pos)
        QtTest.QTest.mouseRelease(table.viewport(), QtCore.Qt.LeftButton, pos=pos)
        QtWidgets.QApplication.sendEvent(table.viewport(), QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonDblClick, pos, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        QtTest.QTest.mouseRelease(table.viewport(), QtCore.Qt.LeftButton, pos=pos)
        assert self._get_visible_users(table) == users[1:]
        assert self._get_selected_users(table) == (users[1:] if next_is_selected else [])

    def test_permission_filter_and_selected_users(self):
        table = self.admin_window.modifyUsersTable
        self._select_users(table, ["example", "viewer"])
        self.admin_window.modifyUsersPermissionFilter.setCurrentText("viewer")
        assert self._get_visible_users(table) == ["example", "viewer"]
        QtTest.QTest.mouseClick(table.viewport(), QtCore.Qt.LeftButton, pos=self._get_position(table, "example"))
        assert self._get_visible_users(table) == ["viewer"]

    def test_add_permissions(self):
        len_unadded_users = self.admin_window.addUsersTable.rowCount()
        len_added_users = self.admin_window.modifyUsersTable.rowCount()
        users = ["name1", "name2"]
        # Select users in the add users table
        self._select_users(self.admin_window.addUsersTable, users)
        index = self.admin_window.addUsersPermission.findText("admin", QtCore.Qt.MatchFixedString)
        if index >= 0:
            self.admin_window.addUsersPermission.setCurrentIndex(index)
        QtTest.QTest.mouseClick(self.admin_window.addUsersBtn, QtCore.Qt.LeftButton)
        # Check if they have been added in the modify users table
        self._check_users_present(self.admin_window.modifyUsersTable, users, "admin")
        assert len_unadded_users - 2 == self.admin_window.addUsersTable.rowCount()
        assert len_added_users + 2 == self.admin_window.modifyUsersTable.rowCount()

    def test_modify_permissions(self):
        users = ["name1", "name2"]
        # Select users in the add users table
        self._select_users(self.admin_window.addUsersTable, users)
        QtTest.QTest.mouseClick(self.admin_window.addUsersBtn, QtCore.Qt.LeftButton)
        # Select users in the modify users table
        self._select_users(self.admin_window.modifyUsersTable, users)
        # Update their permission to viewer
        index = self.admin_window.modifyUsersPermission.findText("viewer", QtCore.Qt.MatchFixedString)
        self.admin_window.modifyUsersPermission.setCurrentIndex(index)
        QtTest.QTest.mouseClick(self.admin_window.modifyUsersBtn, QtCore.Qt.LeftButton)
        # Check if the permission has been updated
        self._check_users_present(self.admin_window.modifyUsersTable, users, "viewer")

    def test_delete_permissions(self):
        # Select users in the add users table
        users = ["name1", "name2"]
        self._select_users(self.admin_window.addUsersTable, users)
        QtTest.QTest.mouseClick(self.admin_window.addUsersBtn, QtCore.Qt.LeftButton)
        len_unadded_users = self.admin_window.addUsersTable.rowCount()
        len_added_users = self.admin_window.modifyUsersTable.rowCount()

        # Select users in the modify users table
        self._select_users(self.admin_window.modifyUsersTable, users)
        # Click on delete permissions
        QtTest.QTest.mouseClick(self.admin_window.deleteUsersBtn, QtCore.Qt.LeftButton)
        # Check if the deleted users can be found in the add users table
        self._check_users_present(self.admin_window.addUsersTable, users)
        assert len_unadded_users + 2 == self.admin_window.addUsersTable.rowCount()
        assert len_added_users - 2 == self.admin_window.modifyUsersTable.rowCount()

    @pytest.mark.parametrize("button", ["modifyUsersBtn", "deleteUsersBtn"])
    def test_permission_change_failure_shows_server_message(self, button):
        users = ["name1", "name2"]
        self._select_users(self.admin_window.addUsersTable, users)
        QtTest.QTest.mouseClick(self.admin_window.addUsersBtn, QtCore.Qt.LeftButton)
        self._select_users(self.admin_window.modifyUsersTable, users)
        failure = mock.Mock(text=json.dumps({"success": False, "message": "Some error occurred."}))
        with mock.patch("mslib.msui.mscolab_admin_window.requests.post", return_value=failure), \
                mock.patch("mslib.msui.mscolab_admin_window.show_popup") as popup:
            QtTest.QTest.mouseClick(getattr(self.admin_window, button), QtCore.Qt.LeftButton)
        popup.assert_called_once_with(self.admin_window, "Error", "Some error occurred.")

    def test_import_permissions(self):
        index = self.admin_window.importPermissionsCB.findText("paris", QtCore.Qt.MatchFixedString)
        self.admin_window.importPermissionsCB.setCurrentIndex(index)
        QtTest.QTest.mouseClick(self.admin_window.importPermissionsBtn, QtCore.Qt.LeftButton)
        assert self.admin_window.modifyUsersTable.rowCount() == 1

    def test_operation_archived_while_open_is_no_longer_offered_for_import(self, qtbot):
        # e.g. an archived Group operation is not used for memberships
        from mslib.mscolab.models import Operation

        def offered():
            return [self.admin_window.importPermissionsCB.itemText(row)
                    for row in range(self.admin_window.importPermissionsCB.count())]
        assert offered() == ["paris", "tokyo"]
        with self.app.app_context():
            op_id = Operation.query.filter_by(path="tokyo").first().id
        req = UpdateOperationRequest(op_id=op_id, attribute="active", value="False")
        assert self.window.mscolab.conn.request_post(endpoints.UPDATE_OPERATION, req.to_form_data()).text == "True"

        def assert_():
            assert offered() == ["paris"]
        qtbot.wait_until(assert_)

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

    def _login(self, emailid, password):
        self.connect_window.loginEmailLe.setText(emailid)
        self.connect_window.loginPasswordLe.setText(password)
        QtTest.QTest.mouseClick(self.connect_window.loginBtn, QtCore.Qt.LeftButton)

    def _activate_operation_at_index(self, index):
        item = self.window.listOperationsMSC.item(index)
        point = self.window.listOperationsMSC.visualItemRect(item).center()
        QtTest.QTest.mouseClick(self.window.listOperationsMSC.viewport(), QtCore.Qt.LeftButton, pos=point)
        QtTest.QTest.mouseDClick(self.window.listOperationsMSC.viewport(), QtCore.Qt.LeftButton, pos=point)

    def _select_users(self, table, users):
        for row_num in range(table.rowCount()):
            item = table.item(row_num, 0)
            username = item.text()
            if username in users:
                point = table.visualItemRect(item).center()
                QtTest.QTest.mouseClick(table.viewport(), QtCore.Qt.LeftButton, pos=point)
        assert len(table.selectionModel().selectedRows()) == 2

    def _get_position(self, table, user):
        # the first column has the names, "viewer" is an access level too
        item = next(i for i in table.findItems(user, QtCore.Qt.MatchExactly) if i.column() == 0)
        return table.visualItemRect(item).center()

    def _get_visible_users(self, table):
        return [table.item(row, 0).text() for row in range(table.rowCount()) if not table.isRowHidden(row)]

    def _get_selected_users(self, table):
        return [table.item(row, 0).text() for row in range(table.rowCount()) if table.item(row, 0).isSelected()]

    def _get_visible_row_count(self, table):
        visible_row_count = 0
        for row_num in range(table.rowCount()):
            if table.isRowHidden(row_num) is False:
                visible_row_count += 1
        return visible_row_count

    def _check_users_present(self, table, users, access_level=None):
        found = 0
        for row_num in range(table.rowCount()):
            item = table.item(row_num, 0)
            username = item.text()
            if username in users:
                found += 1
                if access_level is not None:
                    assert table.item(row_num, 1).text() == access_level
        assert found == 2

    def test_operation_without_creator_shows_unknown(self):
        # /creator_of_operation answers no username when the creator deleted the account and there was no admin
        with mock.patch("mslib.msui.mscolab_admin_window.mscolab_get",
                        return_value=mock.Mock(text=json.dumps({"success": True, "username": None}))):
            self.admin_window.set_label_text()
        assert self.admin_window.creatorNameLabel.text() == "Creator: unknown"
