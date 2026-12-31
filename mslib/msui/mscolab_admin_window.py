# -*- coding: utf-8 -*-
"""

    mslib.msui.mscolab_admin_window
    ~~~~~~~~~~~~~~~~~~~~~

    Mscolab operation window, to display chat, file change

    This file is part of MSS.

    :copyright: 2020 Tanish Grover
    :copyright: Copyright 2020-2026 by the MSS team, see AUTHORS.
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
import requests
from urllib.parse import urljoin

from PyQt5 import QtCore, QtWidgets
from mslib.msui.qt5 import ui_mscolab_admin_window as ui
from mslib.msui.utils.qt import show_popup
from mslib.msui.socket_control import mscolab_get
from mslib.msui.utils.config import config_loader
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.schemas import (
    BulkPermissionsRequest,
    BulkPermissionsResponse,
    DeleteBulkPermissionsRequest,
    DeleteBulkPermissionsResponse,
    GetCreatorOfOperationRequest,
    GetCreatorOfOperationResponse,
    GetOperationsRequest,
    GetOperationsResponse,
    GetOperationUsersRequest,
    GetOperationUsersResponse,
    ImportPermissionsRequest,
    ImportPermissionsResponse,
)


class MSColabAdminWindow(QtWidgets.QMainWindow, ui.Ui_MscolabAdminWindow):

    viewCloses = QtCore.pyqtSignal(name="viewCloses")

    def __init__(self, token, op_id, user, operation_name, operations, conn, parent=None,
                 mscolab_server_url=config_loader(dataset="default_MSCOLAB")):
        """
        token: access token
        op_id: operation id
        conn: connection to send/receive socket messages
        """
        super().__init__(parent)
        self.setupUi(self)

        self.mscolab_server_url = mscolab_server_url
        self.token = token
        self.op_id = op_id
        self.user = user
        self.operation_name = operation_name
        self.operations = operations
        self.initial_operations = self.operations
        self.conn = conn
        self.mscolab_category = config_loader(dataset="MSCOLAB_category")

        self.addUsers = []
        self.modifyUsers = []

        # Button click handlers
        self.addUsersBtn.clicked.connect(self.add_selected_users)
        self.modifyUsersBtn.clicked.connect(self.modify_selected_users)
        self.deleteUsersBtn.clicked.connect(self.delete_selected_users)
        self.importPermissionsBtn.clicked.connect(self.import_permissions)
        self.selectAllAddBtn.clicked.connect(lambda: self.select_all(self.addUsersTable))
        self.deselectAllAddBtn.clicked.connect(lambda: self.deselect_all(self.addUsersTable))
        self.selectAllModifyBtn.clicked.connect(lambda: self.select_all(self.modifyUsersTable))
        self.deselectAllModifyBtn.clicked.connect(lambda: self.deselect_all(self.modifyUsersTable))

        index = self.addUsersPermission.findText("collaborator", QtCore.Qt.MatchFixedString)
        if index >= 0:
            self.addUsersPermission.setCurrentIndex(index)
        # Search filter
        self.addUsersSearch.textChanged.connect(lambda text: self.search_user_filter(text, self.addUsersTable))
        self.modifyUsersSearch.textChanged.connect(lambda text: self.search_user_filter(text, self.modifyUsersTable))
        self.modifyUsersPermissionFilter.currentTextChanged.connect(self.apply_permission_filter)
        # Hide a user that doesn't match the filters when it is deselected
        for table in (self.addUsersTable, self.modifyUsersTable):
            table.itemSelectionChanged.connect(self.handle_selection_changed)
            table.viewport().installEventFilter(self)

        # Setting handlers for connection manager
        self.conn.signal_operation_permissions_updated.connect(self.handle_permissions_updated)
        # e.g. an operation was archived, which is no longer offered for import
        self.conn.signal_operation_list_updated.connect(self.load_import_operations)
        self.filterCategoryCb.currentIndexChanged.connect(self.operation_category_handler)
        self.set_label_text()
        self.load_import_operations()
        self.load_users_without_permission()
        self.load_users_with_permission()
        categories = {"ANY"}
        for operation in self.operations:
            categories.add(operation["category"])
        categories.remove("ANY")
        categories = sorted(list(categories))
        self.filterCategoryCb.addItems(categories)
        if self.mscolab_category in categories:
            self.filterCategoryCb.setCurrentIndex(categories.index(self.mscolab_category) + 1)

    def operation_category_handler(self):
        # only after_login
        self.operations = self.initial_operations
        if self.mscolab_server_url is not None:
            self.selected_category = self.filterCategoryCb.currentText()
            _operations = []
            if self.selected_category != "ANY":
                for operation in self.operations:
                    if operation["category"] == self.selected_category:
                        _operations.append(operation)
                self.operations = _operations
            self.populate_import_permission_cb()

    def populate_table(self, table, users):
        users.sort()
        table.setRowCount(0)
        for row_number, row_data in enumerate(users):
            table.insertRow(row_number)
            for col_number, item in enumerate(row_data):
                new_item = QtWidgets.QTableWidgetItem(item)
                table.setItem(row_number, col_number, new_item)

    def populate_import_permission_cb(self):
        self.importPermissionsCB.clear()
        for operation in self.operations:
            # like the list of operations, archived ones are left out, e.g. an archived Group operation
            # is not used for memberships
            if operation['op_id'] != self.op_id and operation['active']:
                self.importPermissionsCB.addItem(operation['path'], operation['op_id'])

    def get_selected_userids(self, table, users):
        u_ids = []
        selected_rows = table.selectionModel().selectedRows()
        for row in selected_rows:
            u_ids.append(users[row.row()][-1])

        return u_ids

    def select_all(self, table):
        table.setFocus()
        for row_num in range(table.rowCount()):
            # Check if row is hidden due to some filter to exclude it
            if table.item(row_num, 0).isSelected() is False and table.isRowHidden(row_num) is False:
                table.selectRow(row_num)

    def deselect_all(self, table):
        table.setFocus()
        for row_num in range(table.rowCount()):
            # Check if row is hidden due to some filter to exclude it
            if table.item(row_num, 0).isSelected() and table.isRowHidden(row_num) is False:
                table.selectRow(row_num)

    def apply_filters(self, table, text_filter, permission_filter=None):
        # Check if no permission or permission is all
        all_items = permission_filter is None or permission_filter == "all"

        # Show/Hide item based on permission and text_filter
        for row_num in range(table.rowCount()):
            permitted = True if all_items else permission_filter == table.item(row_num, 1).text()
            matches = permitted and text_filter in table.item(row_num, 0).text()
            # a selected user stays visible, because the buttons apply to all selected users
            if matches or table.item(row_num, 0).isSelected():
                table.showRow(row_num)
            else:
                table.hideRow(row_num)

    def search_user_filter(self, text_filter, table):
        permission_filter = None
        if table == self.modifyUsersTable:
            permission_filter = str(self.modifyUsersPermissionFilter.currentText())
        self.apply_filters(table, text_filter, permission_filter)

    def apply_permission_filter(self, permission_filter):
        self.modifyUsersTable.setFocus()
        text_filter = self.modifyUsersSearch.text()
        self.apply_filters(self.modifyUsersTable, text_filter, permission_filter)

    def handle_selection_changed(self):
        # Hiding a row while the mouse button is pressed moves the next user under the mouse, and the smallest
        # movement of the mouse would then change the selection of that user: wait for the release in eventFilter
        if QtWidgets.QApplication.mouseButtons() == QtCore.Qt.NoButton:
            self.refresh_filters()

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.MouseButtonRelease:
            self.refresh_filters()
        elif event.type() == QtCore.QEvent.MouseButtonDblClick:
            # The first click can hide the clicked user. The second one must not change the user that moved up.
            return True
        return super().eventFilter(obj, event)

    def refresh_filters(self):
        self.search_user_filter(self.addUsersSearch.text(), self.addUsersTable)
        self.search_user_filter(self.modifyUsersSearch.text(), self.modifyUsersTable)

    def set_label_text(self):
        req = GetCreatorOfOperationRequest(op_id=self.op_id)
        url = urljoin(self.mscolab_server_url, endpoints.GET_CREATOR_OF_OPERATION)
        r = mscolab_get(url, self.token, req.to_params())
        # chosen by users, must not be interpreted as markup
        for label in (self.operationNameLabel, self.creatorNameLabel, self.usernameLabel):
            label.setTextFormat(QtCore.Qt.PlainText)
        if r.text != "False":
            # None when the creator deleted the account and the operation had no admin
            creator_name = GetCreatorOfOperationResponse.from_text(r.text).username or "unknown"
            self.operationNameLabel.setText(f"Operation: {self.operation_name}")
            self.creatorNameLabel.setText(f"Creator: {creator_name}")
        self.usernameLabel.setText(f"Logged In: {self.user['username']}")

    def load_import_operations(self):
        req = GetOperationsRequest()
        url = urljoin(self.mscolab_server_url, endpoints.OPERATIONS)
        r = mscolab_get(url, self.token, req.to_params())
        parsed = GetOperationsResponse.from_text(r.text)
        if parsed is not None:
            # the category filter starts from these
            self.initial_operations = [op.to_dict() for op in parsed.operations]
            self.operation_category_handler()

    def load_users_without_permission(self):
        self.addUsers = []
        req = GetOperationUsersRequest(op_id=self.op_id)
        url = urljoin(self.mscolab_server_url, endpoints.USERS_WITHOUT_PERMISSION)
        res = mscolab_get(url, self.token, req.to_params())
        parsed = GetOperationUsersResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                self.addUsers = parsed.users
                self.populate_table(self.addUsersTable, self.addUsers)
                text_filter = self.addUsersSearch.text()
                self.apply_filters(self.addUsersTable, text_filter, None)
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    def load_users_with_permission(self):
        self.modifyUsers = []
        req = GetOperationUsersRequest(op_id=self.op_id)
        url = urljoin(self.mscolab_server_url, endpoints.USERS_WITH_PERMISSION)
        res = mscolab_get(url, self.token, req.to_params())
        parsed = GetOperationUsersResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                self.modifyUsers = parsed.users
                self.populate_table(self.modifyUsersTable, self.modifyUsers)
                text_filter = self.modifyUsersSearch.text()
                permission_filter = str(self.modifyUsersPermissionFilter.currentText())
                self.apply_filters(self.modifyUsersTable, text_filter, permission_filter)
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    def add_selected_users(self):
        selected_userids = self.get_selected_userids(self.addUsersTable, self.addUsers)
        if len(selected_userids) == 0:
            return

        selected_access_level = str(self.addUsersPermission.currentText())
        req = BulkPermissionsRequest(op_id=self.op_id, user_ids=selected_userids, access_level=selected_access_level)
        url = urljoin(self.mscolab_server_url, endpoints.ADD_BULK_PERMISSIONS)
        timeout = tuple(config_loader(dataset="MSCOLAB_timeout"))
        res = requests.post(
            url, data={**req.to_form_data(), "token": self.token},
            timeout=timeout)
        parsed = BulkPermissionsResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                # TODO: Do we need a success popup?
                self.load_import_operations()
                self.load_users_without_permission()
                self.load_users_with_permission()
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    def modify_selected_users(self):
        selected_userids = self.get_selected_userids(self.modifyUsersTable, self.modifyUsers)
        if len(selected_userids) == 0:
            return

        selected_access_level = str(self.modifyUsersPermission.currentText())
        req = BulkPermissionsRequest(op_id=self.op_id, user_ids=selected_userids, access_level=selected_access_level)
        url = urljoin(self.mscolab_server_url, endpoints.MODIFY_BULK_PERMISSIONS)
        timeout = tuple(config_loader(dataset="MSCOLAB_timeout"))
        res = requests.post(
            url, data={**req.to_form_data(), "token": self.token},
            timeout=timeout)
        parsed = BulkPermissionsResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                self.load_import_operations()
                self.load_users_without_permission()
                self.load_users_with_permission()
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    def delete_selected_users(self):
        selected_userids = self.get_selected_userids(self.modifyUsersTable, self.modifyUsers)
        if len(selected_userids) == 0:
            return

        req = DeleteBulkPermissionsRequest(op_id=self.op_id, user_ids=selected_userids)
        url = urljoin(self.mscolab_server_url, endpoints.DELETE_BULK_PERMISSIONS)
        timeout = tuple(config_loader(dataset="MSCOLAB_timeout"))
        res = requests.post(
            url, data={**req.to_form_data(), "token": self.token},
            timeout=timeout)
        parsed = DeleteBulkPermissionsResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                self.load_import_operations()
                self.load_users_without_permission()
                self.load_users_with_permission()
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    def import_permissions(self):
        import_op_id = self.importPermissionsCB.currentData(QtCore.Qt.UserRole)
        req = ImportPermissionsRequest(current_op_id=self.op_id, import_op_id=import_op_id)
        url = urljoin(self.mscolab_server_url, endpoints.IMPORT_PERMISSIONS)
        timeout = tuple(config_loader(dataset="MSCOLAB_timeout"))
        res = requests.post(
            url, data={**req.to_form_data(), "token": self.token},
            timeout=timeout)
        parsed = ImportPermissionsResponse.from_text(res.text)
        if parsed is not None:
            if parsed.success:
                self.load_import_operations()
                self.load_users_without_permission()
                self.load_users_with_permission()
            else:
                show_popup(self, "Error", parsed.message)
        else:
            # this triggers disconnect
            self.conn.signal_reload.emit(self.op_id)

    # Socket Events
    def handle_permissions_updated(self, u_id):
        if self.user["id"] == u_id:
            return

        show_popup(self, 'Alert',
                   'The permissions for this operation were updated! The window is going to refresh.', 1)
        self.load_import_operations()
        self.load_users_without_permission()
        self.load_users_with_permission()

    def closeEvent(self, event):
        self.viewCloses.emit()
        event.accept()
