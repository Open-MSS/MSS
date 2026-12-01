# -*- coding: utf-8 -*-
"""

    mslib.msui.mscolab
    ~~~~~~~~~~~~~~~~~~~~~~~~~

    Window to display authentication and operation details for mscolab


    To better understand of the code, look at the 'ships' example from
    chapter 14/16 of 'Rapid GUI Programming with Python and Qt: The
    Definitive Guide to PyQt Programming' (Mark Summerfield).

    This file is part of MSS.

    :copyright: Copyright 2019- Shivashis Padhi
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
import html
import os
import tempfile
import io
import hashlib
import logging
import types
import requests
import re
import urllib.parse
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from mslib.msui import flighttrack as ft
from mslib.msui import mscolab_chat as mc
from mslib.msui import mscolab_admin_window as maw
from mslib.msui import mscolab_version_history as mvh
from mslib.msui import socket_control as sc
from mslib.msui.mscolab_exceptions import MSColabConnectionError, MSColabSessionExpiredError
from mslib.msui.mscolab_archive_browser import MSColab_OperationArchiveBrowser
from mslib.msui.mscolab_connect_dialog import MSColab_ConnectDialog
from mslib.mscolab.api import endpoints
from mslib.mscolab.api.attachments import IMAGE_EXTENSIONS, IMAGE_FORMATS
from mslib.mscolab.api.schemas import (
    AUTH_FAILED_TEXT,
    MAX_VERSION_NAME_LENGTH,
    CreateOperationRequest,
    CreateOperationResponse,
    DeleteOperationRequest,
    GetOperationByIdRequest,
    GetOperationByIdResponse,
    DeleteBulkPermissionsRequest,
    DeleteBulkPermissionsResponse,
    DeleteOwnAccountResponse,
    LogoutEverywhereResponse,
    FetchProfileImageRequest,
    GetCreatorOfOperationRequest,
    GetCreatorOfOperationResponse,
    GetOperationsRequest,
    GetOperationsResponse,
    GetUserResponse,
    LoginResponse,
    UpdateOperationRequest,
    UpdateOperationResponse,
)

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtWidgets import QDialog, QFileDialog, QMessageBox
from PyQt5.QtGui import QPixmap

from mslib.msui.utils.auth import del_password_from_keyring
from mslib.utils.verify_waypoint_data import verify_waypoint_data
from mslib.msui.utils.qt import (get_open_filename, get_save_filename, dropEvent, dragEnterEvent, show_popup,
                                 plain_text_as_html)
from mslib.msui.qt5 import ui_mscolab_help_dialog as msc_help_dialog
from mslib.msui.qt5 import ui_mscolab_add_operation_dialog as msc_add_operation_ui
from mslib.msui.qt5 import ui_mscolab_merge_waypoints_dialog as merge_wp_ui
from mslib.msui.qt5 import ui_mscolab_profile_dialog as ui_profile
from mslib.msui.utils import constants
from mslib.msui.utils.config import config_loader


# characters that can't be in a file or directory name on Windows, macOS or Linux, and control characters
_UNSAFE_NAME_CHARACTERS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
# names Windows reserves for devices, also with an extension, e.g. "con.txt"
_WINDOWS_DEVICE_NAMES = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)


def _safe_dir_name(name):
    """
    name as the name of a single directory, on Windows, macOS and Linux

    Unsafe characters are replaced by "_", e.g. "team/a" -> "team_a", "a\\b" -> "a_b", "x:y" -> "x_y". So are
    trailing dots and spaces, which Windows drops, and a name of only dots ("." and ".."). A Windows device name
    gets a "_" appended. Other names, e.g. every name msui and the MSColab server allow for operations, stay as they
    are, so existing local copies keep their directory.
    """
    name = _UNSAFE_NAME_CHARACTERS.sub("_", str(name))
    stripped = name.rstrip(". ")
    name = stripped + "_" * (len(name) - len(stripped))
    if name == "":
        return "_"
    if _WINDOWS_DEVICE_NAMES.fullmatch(name):
        return name + "_"
    return name


class MSUIMscolab(QtCore.QObject):
    """
    Class for implementing MSColab functionalities
    """
    name = "Mscolab"

    signal_unarchive_operation = QtCore.pyqtSignal(int, name="signal_unarchive_operation")
    signal_operation_added = QtCore.pyqtSignal(int, str, name="signal_operation_added")
    signal_operation_removed = QtCore.pyqtSignal(int, name="signal_operation_removed")
    signal_login_mscolab = QtCore.pyqtSignal(str, str, name="signal_login_mscolab")
    signal_logout_mscolab = QtCore.pyqtSignal(name="signal_logout_mscolab")
    signal_listFlighttrack_doubleClicked = QtCore.pyqtSignal()
    signal_permission_revoked = QtCore.pyqtSignal(int)
    signal_render_new_permission = QtCore.pyqtSignal(int, str)

    def __init__(self, parent=None, local_operations_data=None):
        super().__init__(parent)
        self.ui = parent

        self.operation_archive_browser = MSColab_OperationArchiveBrowser(self.ui, self)
        self.operation_archive_browser.hide()
        self.ui.listInactiveOperationsMSC = self.operation_archive_browser.listArchivedOperations

        # connect mscolab help action from help menu
        self.ui.actionMSColabHelp.triggered.connect(self.open_help_dialog)
        self.ui.pbOpenOperationArchive.clicked.connect(self.open_operation_archive)

        # hide mscolab related widgets
        self.ui.usernameLabel.hide()
        self.ui.userOptionsTb.hide()
        self.ui.actionAddOperation.setEnabled(False)
        self.ui.actionCopyIntoNewMSColabOperation.setEnabled(False)
        self.ui.activeOperationDesc.setHidden(True)
        self.hide_operation_options()

        # reset operation description label for flight tracks and open views
        self.ui.listFlightTracks.itemDoubleClicked.connect(self.listFlighttrack_itemDoubleClicked)
        self.ui.listViews.itemDoubleClicked.connect(
            lambda: self.ui.activeOperationDesc.setText("Select Operation to View Description."))

        # connect operation options menu actions
        self.ui.actionAddOperation.triggered.connect(self.add_operation_handler)
        self.ui.actionChat.triggered.connect(self.operation_options_handler)
        self.ui.actionVersionHistory.triggered.connect(self.operation_options_handler)
        self.ui.actionManageUsers.triggered.connect(self.operation_options_handler)
        self.ui.actionDeleteOperation.triggered.connect(self.operation_options_handler)
        self.ui.actionLeaveOperation.triggered.connect(self.operation_options_handler)
        self.ui.actionChangeCategory.triggered.connect(self.change_category_handler)
        self.ui.actionChangeDescription.triggered.connect(self.change_description_handler)
        self.ui.actionRenameOperation.triggered.connect(self.rename_operation_handler)
        self.ui.actionArchiveOperation.triggered.connect(self.archive_operation)
        self.ui.actionViewDescription.triggered.connect(self.view_description)

        self.ui.filterCategoryCb.currentIndexChanged.connect(self.operation_category_handler)
        # connected here once, not in add_operations_to_ui, which runs on every reload
        self.ui.listOperationsMSC.itemActivated.connect(self.set_active_op_id)
        # connect slot for handling operation options combobox
        self.ui.workLocallyCheckbox.stateChanged.connect(self.handle_work_locally_toggle)
        self.ui.serverOptionsCb.currentIndexChanged.connect(self.server_options_handler)

        # set up user menu and add to toolbutton
        self.user_menu = QtWidgets.QMenu()
        self.profile_action = self.user_menu.addAction("Profile", self.open_profile_window)
        self.user_menu.addSeparator()
        self.logout_action = self.user_menu.addAction("Logout", self.logout)
        self.logout_everywhere_action = self.user_menu.addAction("Log out everywhere", self.logout_everywhere)
        self.ui.userOptionsTb.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.ui.userOptionsTb.setMenu(self.user_menu)
        # self.ui.userOptionsTb.setAutoRaise(True)
        # self.ui.userOptionsTb.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)

        # if token is None, not authorized, else authorized
        self.token = None
        # int to store new pid
        self.new_op_id = None
        # int to store active pid
        self.active_op_id = None
        # storing access_level to save network call
        self.access_level = None
        # storing operation_name to save network call
        self.active_operation_name = None
        # storing operation category to save network call
        self.active_operation_category = None
        # Storing operation list to pass to admin window
        self.operations = None
        # store active_flight_path here as object
        self.waypoints_model = None
        # model, operation and content of the last flight track sent to the server
        self.last_sent_flight_track = None
        # Store active operation's file path
        self.local_ftml_file = None
        # Store active_operation_description
        self.active_operation_description = None
        # connection object to interact with sockets
        self.conn = None
        # operation window
        self.chat_window = None
        # Admin Window
        self.admin_window = None
        # Version History Window
        self.version_window = None
        # Merge waypoints dialog
        self.merge_dialog = None
        # Mscolab help dialog
        self.help_dialog = None
        # Profile dialog
        self.prof_diag = None
        # Mscolab Server URL
        self.mscolab_server_url = None
        # StatusResponse of the server, set by the connect dialog
        self.server_status = None
        # User email
        self.email = None
        # Display all categories by default
        self.selected_category = "*ANY*"
        # Gravatar image path
        self.gravatar = None

        # Service message text for flight-track changes (waypoints inserted, moved or deleted)
        self.lastChangeMessage = ""

        # set data dir, uri
        if local_operations_data is None:
            self.data_dir = Path(config_loader(dataset="mscolab_local_data_dir"))
        else:
            self.data_dir = Path(local_operations_data)
        self.create_dir()

    def _handle_font_bolding(self, item=None):
        font = QtGui.QFont()
        for i in range(self.ui.listOperationsMSC.count()):
            self.ui.listOperationsMSC.item(i).setFont(font)
        if item is not None:
            font.setBold(True)
            item.setFont(font)

    def _activate_first_local_flighttrack(self):
        self.ui.listFlightTracks.setCurrentRow(0)
        self.ui.activate_selected_flight_track()
        self.active_op_id = None

    def view_description(self, _=None):
        req = GetCreatorOfOperationRequest(op_id=self.active_op_id)
        try:
            response = self.conn.request_get(endpoints.GET_CREATOR_OF_OPERATION, req.to_params())
        except MSColabSessionExpiredError as ex:
            show_popup(self.ui, "Error", str(ex))
            self.logout()
            return
        except (MSColabConnectionError, requests.exceptions.RequestException):
            creator_name = "unknown"
        else:
            parsed = GetCreatorOfOperationResponse.from_text(response.text)
            # no username when the creator deleted the account
            creator_name = parsed.username if parsed is not None and parsed.username is not None else "unknown"
        QMessageBox.information(
            self.ui, "Operation Description",
            # chosen by users, must not be interpreted as markup
            f"<html>Creator: <b>{html.escape(str(creator_name))}</b><p>"
            f"Category: <b>{html.escape(str(self.active_operation_category))}</b><p>"
            "<p>"
            f"{html.escape(str(self.active_operation_description))}</html>")

    def open_operation_archive(self):
        self.operation_archive_browser.show()

    def create_dir(self):
        if not Path(self.data_dir).exists():
            Path(self.data_dir).mkdir(parents=True)

    def close_help_dialog(self):
        self.help_dialog = None

    def open_help_dialog(self):
        if self.help_dialog is not None:
            self.help_dialog.raise_()
            self.help_dialog.activateWindow()
        else:
            self.help_dialog = MscolabHelpDialog(self.ui)
            self.help_dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose)
            self.help_dialog.destroyed.connect(self.close_help_dialog)
            self.help_dialog.show()

    def open_connect_window(self):
        self.connect_window = MSColab_ConnectDialog(parent=self.ui, mscolab=self)
        self.connect_window.setModal(True)
        self.connect_window.exec_()

    def after_login(self, emailid, url, response):
        """Finish the login with the response of POST endpoints.TOKEN.

        Returns False and keeps the connect dialog open when the response
        can't be read or the socket connection fails. Returns False as well when
        the session expired while fetching the profile image: then msui has already
        logged out and the connect dialog is closed. True otherwise.
        """
        logging.debug("after login %s %s", emailid, url)
        # after_login is only ever called once the caller has already checked
        # response.text != "False" (login succeeded), so parsed is never None.
        try:
            parsed = LoginResponse.from_text(response.text)
        except (KeyError, TypeError, ValueError) as ex:
            # a server that doesn't answer like the MSColab server this client is made for
            logging.error("can't read the login response of %s: %s %s", url, type(ex), ex)
            self._login_failed("Can't read the login response of the MSColab server. "
                               "It may be incompatible with this version of MSUI.")
            return False
        user = parsed.user.to_dict()
        try:
            conn = sc.ConnectionManager(parsed.token, user=user, mscolab_server_url=url)
        except Exception as ex:
            # the text of ex may come from the server, so it goes only to the log
            logging.error("can't create a socket connection to %s: %s %s", url, type(ex), ex)
            self._login_failed("Couldn't create a socket connection to the MSColab server. "
                               "Try again in a moment. If it keeps failing, the server may be "
                               "incompatible with this version of MSUI.")
            return False
        # emailid by direct call
        self.email = emailid
        self.connect_window.done(QDialog.Accepted)
        self.connect_window = None
        self.token = parsed.token
        self.user = user
        self.mscolab_server_url = url
        self.conn = conn

        if config_loader(dataset="MSCOLAB_skip_archived_operations"):
            self.ui.pbOpenOperationArchive.setEnabled(False)
            self.ui.pbOpenOperationArchive.setToolTip(
                "This button is disabled to the config option 'MSCOLAB_skip_archived_operations'")
        else:
            self.ui.pbOpenOperationArchive.setEnabled(True)
            self.ui.pbOpenOperationArchive.setToolTip("")

        self.conn.signal_operation_list_updated.connect(self.reload_operation_list)
        self.conn.signal_reload.connect(self.reload_window)
        self.conn.signal_file_save_refused.connect(self.handle_file_save_refused)
        self.conn.signal_new_permission.connect(self.render_new_permission)
        self.conn.signal_update_permission.connect(self.handle_update_permission)
        self.conn.signal_revoke_permission.connect(self.handle_revoke_permission)
        self.conn.signal_operation_deleted.connect(self.handle_operation_deleted)
        self.conn.signal_active_user_update.connect(self.update_active_user_label)

        self.ui.connectBtn.hide()
        self.ui.openOperationsGb.show()
        # display connection status
        transport_layer = self.conn.sio.transport()
        self.ui.mscStatusLabel.setText(self.ui.tr(
            f"Status: connected to '{self.mscolab_server_url}' by transport layer '{transport_layer}'"))
        # display username beside useroptions toolbutton
        # chosen by the user, must not be interpreted as markup
        self.ui.usernameLabel.setTextFormat(QtCore.Qt.PlainText)
        self.ui.usernameLabel.setText(f"{self.user['username']}")
        self.ui.usernameLabel.show()
        self.ui.userOptionsTb.show()
        if not self.fetch_profile_image():
            return False
        # enable add operation menu action
        self.ui.actionAddOperation.setEnabled(True)
        self.ui.actionCopyIntoNewMSColabOperation.setEnabled(True)

        # Populate open operations list
        ops = self.add_operations_to_ui()
        # Show category list
        self.show_categories_to_ui(ops)

        self.ui.activeOperationDesc.setHidden(False)
        self.ui.actionChangeCategory.setEnabled(False)
        self.ui.actionChangeDescription.setEnabled(False)
        self.ui.actionDeleteOperation.setEnabled(False)
        self.ui.filterCategoryCb.setEnabled(True)
        self.ui.actionViewDescription.setEnabled(False)

        self.signal_login_mscolab.emit(self.mscolab_server_url, self.token)
        return True

    def _login_failed(self, msg):
        """Keep the connect dialog open with msg and let the user try again."""
        self.connect_window.set_status("Error", msg)
        self.connect_window.loginBtn.setEnabled(True)

    def set_profile_pixmap(self, img_data):
        pixmap = QPixmap()
        pixmap.loadFromData(img_data)
        resized_pixmap = pixmap.scaled(64, 64)

        # ToDo : verify by a test if the condition can be simplified
        if (hasattr(self, 'profile_dialog') and self.profile_dialog is not None and
                hasattr(self.profile_dialog, 'gravatarLabel') and self.profile_dialog.gravatarLabel is not None):
            self.profile_dialog.gravatarLabel.setPixmap(resized_pixmap)

        icon = QtGui.QIcon()
        icon.addPixmap(resized_pixmap, QtGui.QIcon.Normal, QtGui.QIcon.Off)
        self.ui.userOptionsTb.setIcon(icon)

    def fetch_profile_image(self, refresh=False):
        """Shows the profile image of the server, else the Gravatar; False if the session expired (logged out)"""
        req = FetchProfileImageRequest(user_id=str(self.user["id"]))
        try:
            response = self.conn.request_get(endpoints.FETCH_PROFILE_IMAGE, req.to_params())
        except MSColabSessionExpiredError as ex:
            # a subclass of MSColabConnectionError, it fell back to the Gravatar
            show_popup(self.ui, "Error", str(ex))
            # closes the profile dialog too
            self.logout()
            return False
        except (MSColabConnectionError, requests.exceptions.RequestException):
            # no profile image on the server, or the server can't be reached
            self.fetch_gravatar(refresh)
        else:
            self.show_server_profile_image(response.content)
        return True

    def show_server_profile_image(self, img_data):
        """Shows the profile image of the server, which is no Gravatar"""
        self.set_profile_pixmap(img_data)
        # "Remove Gravatar" replaced it with the default avatar, e.g. after "Fetch Gravatar" before
        self.remove_temporary_gravatar()
        self.gravatar = None

    def fetch_gravatar(self, refresh):
        # Display default gravatar if custom profile image is not set
        email_hash = hashlib.md5(bytes(self.email.encode('utf-8')).lower(), usedforsecurity=False).hexdigest()
        email_in_config = self.email in config_loader(dataset="gravatar_ids")
        constants.GRAVATAR_DIR_PATH.mkdir(parents=True, exist_ok=True)
        gravatar_img_path = constants.GRAVATAR_DIR_PATH / f"{email_hash}.png"

        # refresh is used to fetch new gravatar associated with the email
        if refresh or email_in_config:
            # use cached image if refresh not requested
            if not refresh and email_in_config and gravatar_img_path.exists():
                self.set_gravatar(str(gravatar_img_path))
                return

            # fetch gravatar image
            gravatar_url = f"https://www.gravatar.com/avatar/{email_hash}.png?s=80&d=404"
            try:
                # urlretrieve had no timeout, an unresponsive server blocked msui
                timeout = tuple(config_loader(dataset="MSCOLAB_timeout"))
                response = requests.get(gravatar_url, timeout=timeout)
                response.raise_for_status()
            except requests.exceptions.HTTPError:
                if refresh:
                    show_popup(self.prof_diag, "Error", "Gravatar not found")
                return
            except requests.exceptions.RequestException:
                if refresh:
                    show_popup(self.prof_diag, "Error", "Could not fetch Gravatar")
                return
            tmp_name = None
            try:
                # only formats a Gravatar comes in; e.g. EPS would run Ghostscript
                img = Image.open(io.BytesIO(response.content), formats=["PNG", "JPEG", "GIF", "WEBP"])
                img.load()
                if img.mode not in ("1", "L", "LA", "I", "I;16", "P", "RGB", "RGBA"):
                    # e.g. a CMYK JPEG; PNG can't store these modes
                    img = img.convert("RGBA" if img.has_transparency_data else "RGB")
                # written next to the cached Gravatar, with a name of its own, and moved over it only when complete
                fd, tmp_name = tempfile.mkstemp(dir=gravatar_img_path.parent, prefix=".gravatar-", suffix=".png")
                os.close(fd)
                img.save(tmp_name, format="PNG")
                os.replace(tmp_name, gravatar_img_path)
            except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError, EOFError):
                # e.g. the page of a proxy, a huge or broken image (Pillow raises SyntaxError for a broken PNG chunk),
                # or a full disk; a cached Gravatar stays as it is
                if refresh:
                    show_popup(self.prof_diag, "Error", "Could not fetch Gravatar")
                return
            finally:
                # never left behind; after os.replace it is gone already
                if tmp_name is not None and os.path.exists(tmp_name):
                    os.remove(tmp_name)

        if refresh and not email_in_config:
            show_popup(
                self.prof_diag,
                "Information",
                "Please add your email to the gravatar_ids section in your "
                "msui_settings.json to automatically fetch your gravatar",
                icon=1, )

        self.set_gravatar(str(gravatar_img_path))

    def set_gravatar(self, gravatar=None):
        self.gravatar = gravatar
        pixmap = QtGui.QPixmap(self.gravatar)
        # check if pixmap has correct image
        if not os.path.exists(self.gravatar) or pixmap.isNull():
            user_name = self.user["username"]
            try:
                # find the first alphabet in the user name to set appropriate gravatar
                first_alphabet = user_name[user_name.find(next(filter(str.isalpha, user_name)))].lower()
            except StopIteration:
                # fallback to default gravatar logo if no alphabets found in the user name
                first_alphabet = "default"
            pixmap = QtGui.QPixmap(f":/gravatars/default-gravatars/{first_alphabet}.png")
            self.gravatar = None
        icon = QtGui.QIcon()
        icon.addPixmap(pixmap, QtGui.QIcon.Normal, QtGui.QIcon.Off)

        # set icon for user options toolbutton
        self.ui.userOptionsTb.setIcon(icon)

        # set icon for profile window
        if self.prof_diag is not None:
            self.profile_dialog.gravatarLabel.setPixmap(pixmap)

    def remove_temporary_gravatar(self):
        """Removes the shown Gravatar from the cache, unless the address is in gravatar_ids"""
        config_path = Path(constants.MSUI_CONFIG_PATH)
        gravatar_path = Path(constants.GRAVATAR_DIR_PATH)
        # ToDo simplify
        if (config_path / "gravatars").exists() and self.gravatar is not None:
            if self.email not in config_loader(dataset="gravatar_ids"):
                try:
                    (gravatar_path / Path(self.gravatar).name).unlink(missing_ok=True)
                except OSError as ex:
                    # e.g. held open by another program on Windows; it is only a cache, the upload or logout goes on
                    logging.warning("can't remove the cached Gravatar %s: %s", self.gravatar, ex)

    def remove_gravatar(self):
        if self.gravatar is None:
            return
        email_hash = hashlib.md5(bytes(self.email.encode('utf-8')).lower(), usedforsecurity=False).hexdigest()
        gravatar_img_path = constants.GRAVATAR_DIR_PATH / f"{email_hash}.png"

        # remove cached gravatar image if not found in config
        if gravatar_img_path.exists():
            try:
                gravatar_img_path.unlink()
            except OSError as ex:
                # e.g. held open by another program on Windows; it stays shown, as it would be shown again
                show_popup(self.prof_diag, "Error", f"Can't remove the cached Gravatar: {ex}")
                return
            if self.email in config_loader(dataset="gravatar_ids"):
                show_popup(
                    self.prof_diag,
                    "Information",
                    "Please remove your email from gravatar_ids section in your "
                    "msui_settings.json to not fetch gravatar automatically",
                    icon=1, )
        self.set_gravatar()

    def open_profile_window(self):
        def on_context_menu(point):
            self.gravatar_menu.exec_(self.profile_dialog.gravatarLabel.mapToGlobal(point))

        self.prof_diag = QDialog()
        self.profile_dialog = ui_profile.Ui_ProfileWindow()
        self.profile_dialog.setupUi(self.prof_diag)
        self.profile_dialog.buttonBox.accepted.connect(lambda: self.prof_diag.close())
        # chosen by users, must not be interpreted as markup
        for label in (self.profile_dialog.usernameLabel_2, self.profile_dialog.fullNameLabel_2,
                      self.profile_dialog.mscolabURLLabel_2, self.profile_dialog.emailLabel_2):
            label.setTextFormat(QtCore.Qt.PlainText)
        self.profile_dialog.usernameLabel_2.setText(self.user['username'])
        self.profile_dialog.fullNameLabel_2.setText(self.user['fullname'])
        self.profile_dialog.mscolabURLLabel_2.setText(self.mscolab_server_url)
        self.profile_dialog.emailLabel_2.setText(self.email)
        self.profile_dialog.deleteAccountBtn.clicked.connect(self.delete_own_account)
        self.profile_dialog.resetPasswordBtn.clicked.connect(self.open_password_reset)
        if getattr(self.server_status, "mail_enabled", None) is False:
            # the reset sends an email, this server can't
            self.profile_dialog.resetPasswordBtn.setEnabled(False)
            self.profile_dialog.resetPasswordBtn.setToolTip(
                "This MSColab server sends no emails, ask its administrator to reset your password")
        self.profile_dialog.uploadImageBtn.clicked.connect(self.upload_image)

        # add context menu for right click on image
        self.gravatar_menu = QtWidgets.QMenu()
        # the Gravatar also when the server has an uploaded image
        self.gravatar_menu.addAction('Fetch Gravatar', lambda: self.fetch_gravatar(refresh=True))
        self.gravatar_menu.addAction('Remove Gravatar', lambda: self.remove_gravatar())
        self.profile_dialog.gravatarLabel.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.profile_dialog.gravatarLabel.customContextMenuRequested.connect(on_context_menu)

        self.prof_diag.show()
        self.fetch_profile_image()

    def upload_image(self, _=None):
        # also in upper case, e.g. IMG_1234.JPG of a phone: the dialog of GTK matches the patterns case-sensitively
        patterns = ' '.join(f'*.{ext}' for ext in (*IMAGE_EXTENSIONS, *(ext.upper() for ext in IMAGE_EXTENSIONS)))
        file_name, _ = QFileDialog.getOpenFileName(self.prof_diag, "Open Image", "", f"Image ({patterns})")
        if not file_name:
            return
        formats = ", ".join(ext.upper() for ext in dict.fromkeys(IMAGE_FORMATS.values()))
        try:
            # only the formats the server accepts, e.g. EPS would run Ghostscript. The format is the one of the content,
            # not a MIME type guessed from the file name: on Windows that comes from the registry, e.g. image/x-png,
            # which Pillow can't save, and a name without an extension has none.
            # MPO has no opener of its own (KeyError), the JPEG plugin opens such files as MPO
            with Image.open(file_name, formats=[name for name in IMAGE_FORMATS if name != "MPO"]) as image:
                # the photo of a phone (MPO) as its first picture
                file_format = "JPEG" if image.format == "MPO" else image.format
                # upright as it was taken, and cut to a square instead of squeezed
                avatar = ImageOps.fit(ImageOps.exif_transpose(image), (64, 64), Image.LANCZOS)
        except UnidentifiedImageError:
            QMessageBox.critical(self.prof_diag, "Error", plain_text_as_html(
                f"{os.path.basename(file_name)} is no image of a format the server accepts: {formats}."))
            return
        except (Image.DecompressionBombError, OSError, ValueError, SyntaxError, EOFError) as e:
            QMessageBox.critical(self.prof_diag, "Error", plain_text_as_html(
                f"Cannot read the image {os.path.basename(file_name)}: {e}"))
            return
        img_byte_arr = io.BytesIO()
        try:
            avatar.save(img_byte_arr, format=file_format)
        except (OSError, ValueError, KeyError) as e:
            # e.g. a Pillow without WEBP support
            QMessageBox.critical(self.prof_diag, "Error", plain_text_as_html(
                f"Cannot convert the image to {file_format}: {e}"))
            return
        try:
            # the image is stored for the user of the token. The name fits the content: servers before 12.0.0 store
            # the image with the extension of that name, e.g. .unknown for a file name without one
            response = self.conn.request_post(
                endpoints.UPLOAD_PROFILE_IMAGE,
                files={'image': (f"profile.{IMAGE_FORMATS[file_format]}", io.BytesIO(img_byte_arr.getvalue()),
                                 Image.MIME.get(file_format, "application/octet-stream"))})
        except requests.exceptions.RequestException as e:
            QMessageBox.critical(self.prof_diag, "Error", plain_text_as_html(f"Error occurred: {e}"))
            return
        if response.content == AUTH_FAILED_TEXT.encode():
            # the server answers a rejected token with HTTP 200 and "False", nothing was stored
            show_popup(self.prof_diag, "Error", "Session expired, new login required")
            # closes the profile dialog too
            self.logout()
        elif response.status_code == 200:
            # shown only once the server has it, and without fetching it back: when that failed, e.g.
            # from a server on Windows before 12.0.0, msui fell back to the Gravatar
            self.show_server_profile_image(img_byte_arr.getvalue())
            QMessageBox.information(self.prof_diag, "Success", "Image uploaded successfully")
        else:
            # the answer comes from the MSColab server
            QMessageBox.critical(self.prof_diag, "Error", plain_text_as_html(
                f"Failed to upload image: {sc.response_message(response, response.text)}"))

    def delete_own_account(self, _=None):
        reply = QMessageBox.question(
            self.ui,
            self.tr('Continue?'),
            self.tr("You're about to delete your account. You cannot undo this operation!"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No)
        if reply == QMessageBox.No:
            return
        try:
            auth_name = config_loader(dataset="MSCOLAB_auth_user_name")
            del_password_from_keyring(self.mscolab_server_url, self.email)
            del_password_from_keyring(f"MSCOLAB_AUTH_{self.mscolab_server_url}", auth_name)
            response = self.conn.request_post(endpoints.DELETE_OWN_ACCOUNT)
        except requests.exceptions.RequestException as ex:
            raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
        else:
            if response.status_code != 200:
                return
            parsed = DeleteOwnAccountResponse.from_text(response.text)
            if parsed is not None and parsed.success is True:
                self.logout()

    def open_password_reset(self, _=None):
        """
        Opens the page of the MSColab server where the user requests an email to reset the password, like the link
        of the login dialog; e.g. after a device with the stored password got lost
        """
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(urllib.parse.urljoin(self.mscolab_server_url, "reset_request")))

    def logout_everywhere(self, _=None):
        """
        Revokes all login tokens of the user on the server, every msui of the user has to log in again
        """
        reply = QMessageBox.question(
            self.ui,
            self.tr('Continue?'),
            self.tr("You're about to log out from this MSColab server on all your devices, "
                    "also here. You have to log in again everywhere."),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No)
        if reply == QMessageBox.No:
            return
        try:
            response = self.conn.request_post(endpoints.LOGOUT_EVERYWHERE)
        except requests.exceptions.RequestException as ex:
            raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
        parsed = LogoutEverywhereResponse.from_text(response.text) if response.status_code == 200 else None
        if parsed is None or parsed.success is not True:
            show_popup(self.ui, "Error", "Logging out everywhere failed, your session may have expired.")
            return
        # this machine has to log in with the password again too
        del_password_from_keyring(self.mscolab_server_url, self.email)
        self.logout()

    def add_operation_handler(self, _=None):
        self.add_operation_dialog()

    def add_operation_dialog(self, name=None, description=None, xml=None):
        def check_and_enable_operation_accept():
            if (self.add_proj_dialog.path.text() != "" and
                    self.add_proj_dialog.description.toPlainText() != "" and
                    self.add_proj_dialog.category.text() != ""):
                self.add_proj_dialog.buttonBox.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(True)
            else:
                self.add_proj_dialog.buttonBox.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(False)

        def browse():
            import_type = self.add_proj_dialog.cb_ImportType.currentText()
            file_type = ["Flight track (*.ftml)"]
            if import_type != 'FTML':
                file_type = [f"Flight track (*.{self.ui.import_plugins[import_type][1]})"]

            file_path = get_open_filename(
                self.ui, "Open Flighttrack file", "", ';;'.join(file_type))
            if file_path is not None:
                file_name = Path(file_path).name
                if file_path.endswith('ftml'):
                    with open(Path(file_path).parent / file_name, 'r') as f:
                        file_content = f.read()
                else:
                    function = self.ui.import_plugins[import_type][0]
                    ft_name, waypoints = function(file_path)
                    model = ft.WaypointsTableModel(waypoints=waypoints)
                    xml_doc = model.get_xml_doc()
                    file_content = xml_doc.toprettyxml(indent="  ", newl="\n")
                self.add_proj_dialog.f_content = file_content
                self.add_proj_dialog.selectedFile.setText(file_name)

        self.proj_diag = QDialog()
        self.add_proj_dialog = msc_add_operation_ui.Ui_addOperationDialog()
        self.add_proj_dialog.setupUi(self.proj_diag)
        self.add_proj_dialog.f_content = None
        self.add_proj_dialog.buttonBox.accepted.connect(self.add_operation_from_new_dialog)
        self.add_proj_dialog.buttonBox.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(False)
        self.add_proj_dialog.path.textChanged.connect(check_and_enable_operation_accept)
        self.add_proj_dialog.description.textChanged.connect(check_and_enable_operation_accept)
        self.add_proj_dialog.category.textChanged.connect(check_and_enable_operation_accept)
        self.add_proj_dialog.browse.clicked.connect(browse)
        self.add_proj_dialog.category.setText(config_loader(dataset="MSCOLAB_category"))
        if name is not None:
            self.add_proj_dialog.path.setText(name)
        if description is not None:
            self.add_proj_dialog.description.setText(name)
        if xml is not None:
            self.add_proj_dialog.f_content = xml
            self.add_proj_dialog.optFileBox.setHidden(True)

        # sets types from defined import menu
        import_menu = self.ui.menuImportFlightTrack
        for im_action in import_menu.actions():
            if im_action.text() != "From Selected":
                self.add_proj_dialog.cb_ImportType.addItem(im_action.text())
        self.proj_diag.show()

    def add_operation_from_new_dialog(self):
        logging.debug("add_operation_from_dialog")
        self.add_operation(
            self.add_proj_dialog.path.text(),
            self.add_proj_dialog.description.toPlainText(),
            self.add_proj_dialog.category.text(),
            self.add_proj_dialog.f_content)

    def add_operation(self, path, description, category, f_content):
        logging.debug("add_operation")
        if not path:
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage('Path can\'t be empty')
            return
        elif not description:
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage('Description can\'t be empty')
            return
        # same regex as for path validation
        elif not re.match("^[a-zA-Z0-9_-]*$", category):
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage('Category can\'t contain spaces or special characters')
            return
        # regex checks if the whole path from beginning to end only contains alphanumerical characters or _ and -
        elif not re.match("^[a-zA-Z0-9_-]*$", path):
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage('Path can\'t contain spaces or special characters')
            return
        waypoints = config_loader(dataset="new_flighttrack_template", default=False)
        waypoints_model = ft.WaypointsTableModel(waypoints=[
            ft.Waypoint(location=loc, lat=0.0, lon=0.0)
            for loc in waypoints
        ])
        default_content = waypoints_model.get_xml_content()
        content = default_content
        if self.add_proj_dialog.f_content is not None:
            content = self.add_proj_dialog.f_content
        if f_content is not None:
            content = f_content
        req = CreateOperationRequest(path=path, description=description, category=category, content=content)
        try:
            response = self.conn.request_post(endpoints.CREATE_OPERATION, req.to_form_data())
        except requests.exceptions.RequestException as ex:
            raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
        if response.status_code == 413:
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage(
                "The flight track is too large for the MSColab server. "
                + sc.response_message(response, ""))
            return
        if CreateOperationResponse.from_text(response.text).success:
            QMessageBox.information(
                self.ui, "Creation successful",
                "Your operation was created successfully.",
            )
            op_id = self.get_op_id(path)
            self.new_op_id = op_id
            self.conn.handle_new_operation(op_id)
            self.signal_operation_added.emit(op_id, path)
        else:
            self.error_dialog = QtWidgets.QErrorMessage()
            self.error_dialog.showMessage(
                "The server refused to create the operation, e.g. its name exists already or its flight track "
                "is invalid.")

    def _operations(self):
        """
        Returns the operations of the user, in no particular order
        """
        response = self.conn.request_get(endpoints.OPERATIONS)
        parsed = GetOperationsResponse.from_text(response.text)
        if parsed is None:
            raise MSColabConnectionError("Session expired, new login required")
        return parsed.operations

    def get_op_id(self, path):
        """
        Returns the op_id of the operation path of the user, None if the user has none of this path
        """
        return next((operation.op_id for operation in self._operations() if operation.path == path), None)

    def get_operation(self, op_id):
        """
        Returns the operation op_id of the user, None if the user is no member of it
        """
        return next((operation for operation in self._operations() if operation.op_id == op_id), None)

    def operation_options_handler(self):
        if self.sender() == self.ui.actionChat:
            self.open_chat_window()
        elif self.sender() == self.ui.actionVersionHistory:
            self.open_version_history_window()
        elif self.sender() == self.ui.actionManageUsers:
            self.open_admin_window()
        elif self.sender() == self.ui.actionDeleteOperation:
            self.handle_delete_operation()
        elif self.sender() == self.ui.actionLeaveOperation:
            self.handle_leave_operation()

    def open_chat_window(self):
        if self.active_op_id is None:
            return

        if self.chat_window is not None:
            self.chat_window.activateWindow()
            return

        self.chat_window = mc.MSColabChatWindow(
            self.token,
            self.active_op_id,
            self.user,
            self.active_operation_name,
            self.access_level,
            self.conn,
            mscolab_server_url=self.mscolab_server_url,
            # the chat attachments the server accepts
            attachment_extensions=getattr(self.server_status, "attachment_extensions", None),
            max_upload_size=getattr(self.server_status, "max_upload_size", None),
        )
        self.chat_window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.chat_window.viewCloses.connect(self.close_chat_window)
        self.chat_window.reloadWindows.connect(self.reload_windows_slot)
        self.chat_window.show()

    def close_chat_window(self):
        self.chat_window.close()
        self.chat_window = None

    def open_admin_window(self):
        if self.active_op_id is None:
            return

        if self.admin_window is not None:
            self.admin_window.activateWindow()
            return

        operations = [operation for operation in self.operations if operation["active"] is True]

        self.admin_window = maw.MSColabAdminWindow(
            self.token,
            self.active_op_id,
            self.user,
            self.active_operation_name,
            operations,
            self.conn,
            mscolab_server_url=self.mscolab_server_url,
        )
        self.admin_window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.admin_window.viewCloses.connect(self.close_admin_window)
        self.admin_window.show()

    def close_admin_window(self):
        self.admin_window.close()
        self.admin_window = None

    def open_version_history_window(self):
        if self.active_op_id is None:
            return

        if self.version_window is not None:
            self.version_window.activateWindow()
            return

        self.version_window = mvh.MSColabVersionHistory(self.token, self.active_op_id, self.user,
                                                        self.active_operation_name, self.conn,
                                                        mscolab_server_url=self.mscolab_server_url)
        self.version_window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.version_window.viewCloses.connect(self.close_version_history_window)
        self.version_window.reloadWindows.connect(self.reload_windows_slot)
        self.version_window.show()

    def close_version_history_window(self):
        self.version_window.close()
        self.version_window = None

    def update_views(self):
        """
        used on permission revoke to update waypoint model to defaults
        """
        locations = config_loader(dataset="new_flighttrack_template")
        initial_waypoints = [ft.Waypoint(location=locations[0]), ft.Waypoint(location=locations[1])]
        waypoints_model = ft.WaypointsTableModel(name="", waypoints=initial_waypoints)
        self.waypoints_model = waypoints_model
        self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
        self.reload_view_windows()

    def close_external_windows(self):
        if self.prof_diag is not None:
            self.prof_diag.close()
            self.prof_diag = None
        if self.chat_window is not None:
            self.chat_window.close()
            self.chat_window = None
        if self.admin_window is not None:
            self.admin_window.close()
            self.admin_window = None
        if self.version_window is not None:
            self.version_window.close()
            self.version_window = None

    def handle_delete_operation(self):
        logging.debug("handle_delete_operation")
        entered_operation_name, ok = QtWidgets.QInputDialog.getText(
            self.ui,
            self.ui.tr("Delete Operation"),
            self.ui.tr(
                f"You're about to delete the operation - '{self.active_operation_name}'. "
                f"Enter the operation name to confirm: "
            ),
        )
        if ok:
            if entered_operation_name == self.active_operation_name:
                req = DeleteOperationRequest(op_id=self.active_op_id)
                try:
                    response = self.conn.request_post(endpoints.DELETE_OPERATION, req.to_form_data())
                except requests.exceptions.RequestException as ex:
                    raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
                else:
                    response.raise_for_status()
                    self.reload_operations()
                    self.signal_operation_removed.emit(self.active_op_id)
            else:
                show_popup(self.ui, "Error", "Entered operation name did not match!")

    def handle_leave_operation(self):
        logging.debug("handle_leave_operation")
        reply = QMessageBox.question(
            self.ui, self.tr('Mission Support System'),
            self.tr("Do you want to leave this operation?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            req = DeleteBulkPermissionsRequest(op_id=self.active_op_id, user_ids=[self.user["id"]])
            try:
                response = self.conn.request_post(endpoints.DELETE_BULK_PERMISSIONS, req.to_form_data())
            except requests.exceptions.RequestException as ex:
                raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
            parsed = DeleteBulkPermissionsResponse.from_text(response.text)
            if parsed is None:
                raise MSColabConnectionError("Your Connection is expired. New Login required!")
            if parsed.success:
                for window in self.ui.get_active_views():
                    window.handle_force_close()
                self.reload_operations()
            else:
                show_popup(self.ui, "Error", "Some error occurred! Could not leave operation.")

    def set_operation_desc_label(self, op_desc):
        self.active_operation_description = op_desc
        desc_count = len(str(self.active_operation_description))
        # chosen by the creator of the operation, must not be interpreted as markup
        self.ui.activeOperationDesc.setTextFormat(QtCore.Qt.PlainText)
        if desc_count < 95:
            self.ui.activeOperationDesc.setText(
                self.ui.tr(f"{self.active_operation_name}: {self.active_operation_description}"))
        else:
            self.ui.activeOperationDesc.setText(
                "Description is too long to show here, for long descriptions go "
                "to operations menu.")

    def change_category_handler(self, _=None):
        logging.debug('change_category_handler')
        # only after login
        entered_operation_category, ok = QtWidgets.QInputDialog.getText(
            self.ui,
            self.ui.tr(f"{self.active_operation_name} - Change Category"),
            self.ui.tr(
                "You're about to change the operation category\n"
                "Enter new operation category: "
            ),
            text=self.active_operation_category
        )
        if ok:
            req = UpdateOperationRequest(
                op_id=self.active_op_id, attribute='category', value=entered_operation_category)
            try:
                response = self.conn.request_post(endpoints.UPDATE_OPERATION, req.to_form_data())
            except requests.exceptions.RequestException as ex:
                raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
            if not UpdateOperationResponse.from_text(response.text).success:
                raise MSColabConnectionError("Your Connection is expired. New Login required!")
            self.active_operation_category = entered_operation_category
            self.reload_operation_list()
            QMessageBox.information(
                self.ui,
                "Update successful",
                "Category is updated successfully.",
            )

    def change_description_handler(self, _=None):
        logging.debug('change_description_handler')
        # only after login
        entered_operation_desc, ok = QtWidgets.QInputDialog.getText(
            self.ui,
            self.ui.tr(f"{self.active_operation_name} - Change Description"),
            self.ui.tr(
                "You're about to change the operation description\n"
                "Enter new operation description: "
            ),
            text=self.active_operation_description
        )
        if ok:
            req = UpdateOperationRequest(
                op_id=self.active_op_id, attribute='description', value=entered_operation_desc)
            try:
                response = self.conn.request_post(endpoints.UPDATE_OPERATION, req.to_form_data())
            except requests.exceptions.RequestException as ex:
                raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
            if not UpdateOperationResponse.from_text(response.text).success:
                raise MSColabConnectionError("Your Connection is expired. New Login required!")
            # Update active operation description label
            self.set_operation_desc_label(entered_operation_desc)

            self.reload_operation_list()
            QMessageBox.information(
                self.ui,
                "Update successful",
                "Description is updated successfully.",
            )

    def rename_operation_handler(self, _=None):
        logging.debug('rename_operation_handler')
        # only after login
        entered_operation_name, ok = QtWidgets.QInputDialog.getText(
            self.ui,
            self.ui.tr("Rename Operation"),
            self.ui.tr(
                f"You're about to rename the operation - '{self.active_operation_name}' "
                f"Enter new operation name: "
            ),
            text=f"{self.active_operation_name}",
        )
        if ok:
            req = UpdateOperationRequest(op_id=self.active_op_id, attribute='path', value=entered_operation_name)
            try:
                response = self.conn.request_post(endpoints.UPDATE_OPERATION, req.to_form_data())
            except requests.exceptions.RequestException as ex:
                raise MSColabConnectionError(f"Some error occurred ({ex})! Please reconnect.")
            if not UpdateOperationResponse.from_text(response.text).success:
                raise MSColabConnectionError("Your Connection is expired. New Login required!")
            # Update active operation name
            self.active_operation_name = entered_operation_name

            # Update active operation description
            self.set_operation_desc_label(self.active_operation_description)
            self.reload_operation_list()
            self.reload_windows_slot()

            QMessageBox.information(
                self.ui,
                "Rename successful",
                "Operation is renamed successfully.",
            )

    def local_operation_dir(self):
        """
        Directory of the local copy of the active operation, None if it would not be in the data directory

        The username and the operation name come from the MSColab server. A server could otherwise make msui write
        the local copy anywhere, e.g. with the operation name ".." or an absolute path, so unsafe characters are
        replaced, see _safe_dir_name. The containment check catches what is left, e.g. a symbolic link.
        """
        local_data_dir = Path(self.data_dir) / "local_colabdata"
        local_dir = local_data_dir / _safe_dir_name(self.user["username"]) / _safe_dir_name(self.active_operation_name)
        if not local_dir.resolve().is_relative_to(local_data_dir.resolve()):
            return None
        return local_dir

    def handle_work_locally_toggle(self, _=None):
        if self.ui.workLocallyCheckbox.isChecked():
            local_dir = self.local_operation_dir()
            if local_dir is None:
                logging.error("no local copy for user %r and operation %r, not a directory in %s",
                              self.user["username"], self.active_operation_name, self.data_dir)
                QMessageBox.critical(
                    self.ui, "Work Asynchronously",
                    plain_text_as_html(
                        "The operation can't be stored locally, its directory would not be in the data directory:"
                        f"\n\nOperation: {self.active_operation_name}\nUsername: {self.user['username']}"))
                self.ui.workLocallyCheckbox.blockSignals(True)
                self.ui.workLocallyCheckbox.setChecked(False)
                self.ui.workLocallyCheckbox.blockSignals(False)
                return
            if self.version_window is not None:
                self.version_window.close()
            self.local_ftml_file = str(self.create_local_operation_file(local_dir))
            self.ui.workingStatusLabel.setText(
                self.ui.tr(
                    "Working Asynchronously.\nYour changes are only available to you. "
                    "Use the 'Server Options' drop-down menu below to Save to or Fetch from the server.")
            )
            self.ui.serverOptionsCb.show()
            self.reload_local_wp()
        else:
            self.local_ftml_file = None
            self.ui.workingStatusLabel.setText(
                self.ui.tr(
                    "Working Online.\nAll your changes will be shared with everyone. "
                    "You can work on the operation asynchronously by checking the 'Work Asynchronously' box.")
            )
            self.ui.serverOptionsCb.hide()
            self.waypoints_model = None
            self.load_wps_from_server()
            # reload_local_wp gives the views the local copy, a second reload requested every map again
            self.reload_view_windows()
        self.show_operation_options()

    def create_local_operation_file(self, local_dir):
        """
        The local copy of the active operation in <local_dir>, created from the server's flight track if missing

        The file is named after the operation, like its directory, so the flight track gets the operation's name
        when it is loaded or saved. Local copies of msui before 12.0.0 are named mscolab_operation.ftml, they are
        renamed.
        """
        ftml_file = local_dir / f"{local_dir.name}.ftml"
        if ftml_file.exists():
            return ftml_file
        old_ftml_file = local_dir / "mscolab_operation.ftml"
        if old_ftml_file.exists():
            old_ftml_file.rename(ftml_file)
            return ftml_file

        local_dir.mkdir(parents=True, exist_ok=True)
        server_data = self.waypoints_model.get_xml_content()

        with open(ftml_file, "w") as f:
            f.write(server_data)
        return ftml_file

    def reload_local_wp(self):
        self.waypoints_model = ft.WaypointsTableModel(filename=self.local_ftml_file, data_dir=self.data_dir)
        self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
        self.connect_waypoints_model()
        self.reload_view_windows()

    def operation_category_handler(self, update_operations=True):
        logging.debug('operation_category_handler')
        # only after_login
        if self.mscolab_server_url is not None:
            self.selected_category = self.ui.filterCategoryCb.currentText()
            if update_operations:
                self.add_operations_to_ui()
            if self.selected_category != "*ANY*":
                items = [self.ui.listOperationsMSC.item(i) for i in range(self.ui.listOperationsMSC.count())]
                row = 0
                for item in items:
                    if item.operation_category != self.selected_category:
                        self.ui.listOperationsMSC.takeItem(row)
                    else:
                        row += 1
            else:
                self.add_operations_to_ui()

    def server_options_handler(self, index):
        selected_option = self.ui.serverOptionsCb.currentText()
        self.ui.serverOptionsCb.blockSignals(True)
        self.ui.serverOptionsCb.setCurrentIndex(0)
        self.ui.serverOptionsCb.blockSignals(False)

        if selected_option == "Fetch From Server":
            self.fetch_wp_mscolab()
        elif selected_option == "Save To Server":
            self.save_wp_mscolab()

    def fetch_wp_mscolab(self):
        server_xml = self.request_wps_from_server()
        server_waypoints_model = ft.WaypointsTableModel(xml_content=server_xml)
        self.merge_dialog = MscolabMergeWaypointsDialog(self.waypoints_model, server_waypoints_model, True, self.ui)
        self.merge_dialog.saveBtn.setDisabled(True)
        if self.merge_dialog.exec_():
            xml_content = self.merge_dialog.get_values()
            if xml_content is not None:
                self.waypoints_model = ft.WaypointsTableModel(xml_content=xml_content)
                self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
                self.waypoints_model.save_to_ftml(self.local_ftml_file)
                self.connect_waypoints_model()
                self.reload_view_windows()
                show_popup(self.ui, "Success", "New Waypoints Fetched To Local File!", icon=1)
        self.merge_dialog.close()
        self.merge_dialog = None

    def save_wp_mscolab(self, comment=None):
        server_xml = self.request_wps_from_server()
        server_waypoints_model = ft.WaypointsTableModel(xml_content=server_xml)
        self.merge_dialog = MscolabMergeWaypointsDialog(self.waypoints_model,
                                                        server_waypoints_model, parent=self.ui)
        self.merge_dialog.saveBtn.setDisabled(True)
        if self.merge_dialog.exec_():
            xml_content = self.merge_dialog.get_values()
            if xml_content is not None:
                self.conn.save_file(self.active_op_id, xml_content, comment=comment)
                self.waypoints_model = ft.WaypointsTableModel(xml_content=xml_content)
                self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
                self.waypoints_model.save_to_ftml(self.local_ftml_file)
                self.connect_waypoints_model()
                self.reload_view_windows()
                show_popup(self.ui, "Success", "New Waypoints Saved To Server!", icon=1)
        self.merge_dialog.close()
        self.merge_dialog = None

    @QtCore.pyqtSlot()
    def reload_operation_list(self):
        if self.mscolab_server_url is not None:
            self.reload_operations()

    @QtCore.pyqtSlot(int)
    def reload_window(self, value):
        if self.active_op_id != value or self.ui.workLocallyCheckbox.isChecked():
            return
        self.reload_wps_from_server()

    @QtCore.pyqtSlot(int, str)
    def handle_file_save_refused(self, op_id, message):
        """
        The server didn't save the changes of this client, shows why and the flight track of the server
        """
        if op_id != self.active_op_id:
            return
        show_popup(self.ui, "Changes not saved", f"Your changes to the operation were not saved. {message}")
        self.reload_window(op_id)

    @QtCore.pyqtSlot()
    def reload_windows_slot(self):
        self.reload_window(self.active_op_id)

    @QtCore.pyqtSlot(int, int)
    def render_new_permission(self, op_id, u_id):
        """
        op_id: operation id
        u_id: user id

        to render new permission if added
        """
        logging.debug('render_new_permission')
        # A queued permission signal can arrive after logout disconnects the socket.
        if self.conn is None:
            return
        try:
            response = self.conn.request_get(endpoints.USER)
        except MSColabSessionExpiredError as ex:
            show_popup(self.ui, "Error", str(ex))
            self.logout()
            return
        parsed = GetUserResponse.from_text(response.text)
        if parsed is not None:
            if parsed.user.id == u_id:
                self._add_operation_to_list(op_id)
            if self.chat_window is not None:
                self.chat_window.load_users()
        else:
            show_popup(self.ui, "Error", "Session expired, new login required")
            self.logout()

    def _add_operation_to_list(self, op_id):
        """
        Adds the operation op_id the user got a permission for to the list of operations, sorted by path like
        add_operations_to_ui does
        """
        operation = self.get_operation(op_id)
        if operation is None or (not operation.active and config_loader(dataset="MSCOLAB_skip_archived_operations")):
            return
        operations_list = self.ui.listOperationsMSC if operation.active else \
            self.operation_archive_browser.listArchivedOperations
        items = [operations_list.item(row) for row in range(operations_list.count())]
        if any(item.op_id == op_id for item in items):
            return
        widgetItem = QtWidgets.QListWidgetItem(f'{operation.path} - {operation.access_level}')
        widgetItem.op_id = operation.op_id
        widgetItem.operation_category = operation.category
        widgetItem.operation_path = operation.path
        widgetItem.access_level = operation.access_level
        widgetItem.active_operation_description = operation.description
        widgetItem.active = operation.active
        row = next((row for row, item in enumerate(items) if item.operation_path.lower() > operation.path.lower()),
                   len(items))
        operations_list.insertItem(row, widgetItem)
        if operation.active:
            self.signal_render_new_permission.emit(operation.op_id, operation.path)

    @QtCore.pyqtSlot(int, int, str)
    def handle_update_permission(self, op_id, u_id, access_level):
        """
        op_id: operation id
        u_id: user id
        access_level: updated access level

        function updates existing permissions and related control availability
        """
        logging.debug('handle_update_permission')
        if u_id == self.user["id"]:
            # update table of operations
            operation_name = None
            for i in range(self.ui.listOperationsMSC.count()):
                item = self.ui.listOperationsMSC.item(i)
                if item.op_id == op_id:
                    operation_name = item.operation_path
                    item.access_level = access_level
                    item.setText(f'{operation_name} - {item.access_level}')
                    break
            if operation_name is not None:
                show_popup(self.ui, "Permission Updated",
                           f"Your access level to operation - {operation_name} was updated to {access_level}!", 1)
            if op_id != self.active_op_id:
                return

            self.access_level = access_level
            # Close mscolab windows based on new access_level and update their buttons
            self.show_operation_options()

            # update view window nav elements if open
            for window in self.ui.get_active_views():
                self._apply_access_level(window)

        # update chat window if open
        if self.chat_window is not None:
            self.chat_window.load_users()

    def delete_operation_from_list(self, op_id):
        logging.debug('delete operation op_id: %s and active_id is: %s' % (op_id, self.active_op_id))
        if self.active_op_id == op_id:
            logging.debug('delete_operation_from_list doing: %s' % op_id)
            self.update_views()
            self.active_op_id = None
            self.access_level = None
            self.active_operation_name = None
            # self.ui.workingStatusLabel.setEnabled(False)
            self.close_external_windows()
            self.hide_operation_options()
            # reset operation_description label text
            self.ui.activeOperationDesc.setText("Select Operation to View Description.")

        # Update operation list
        remove_item = None
        for i in range(self.ui.listOperationsMSC.count()):
            item = self.ui.listOperationsMSC.item(i)
            if item.op_id == op_id:
                remove_item = item
                break
        if remove_item is not None:
            logging.debug("remove_item: %s", remove_item)
            self.ui.listOperationsMSC.takeItem(self.ui.listOperationsMSC.row(remove_item))
            return remove_item.operation_path

    @QtCore.pyqtSlot(int, int)
    def handle_revoke_permission(self, op_id, u_id):
        logging.debug('handle_revoke_permission')
        if u_id == self.user["id"]:
            revoked_operation_currently_active = True if self.active_op_id == op_id else False
            operation_name = self.delete_operation_from_list(op_id)
            if operation_name is not None:
                if revoked_operation_currently_active:
                    self.ui.userCountLabel.hide()
                show_popup(self.ui, "Permission Revoked",
                           f'Your access to operation - "{operation_name}" was revoked!', icon=1)
                # on import permissions revoked name can not taken from the operation list,
                # because we update the list first by reloading it.
                show_popup(self.ui, "Permission Revoked", "Access to an operation was revoked")
                self.signal_permission_revoked.emit(op_id)

            # delete_operation_from_list has already reset active_op_id (#3370)
            if revoked_operation_currently_active:
                self._activate_first_local_flighttrack()

    @QtCore.pyqtSlot(int)
    def handle_operation_deleted(self, op_id):
        logging.debug('handle_operation_deleted %s %s', op_id, self.active_op_id)
        old_operation_name = self.active_operation_name
        old_active_id = self.active_op_id
        operation_name = self.delete_operation_from_list(op_id)
        if op_id == old_active_id:
            if operation_name is None:
                operation_name = old_operation_name
            show_popup(self.ui, "Information", f'Active operation "{operation_name}" is inaccessible!', icon=1)
            self._activate_first_local_flighttrack()

    @QtCore.pyqtSlot(int, int)
    def update_active_user_label(self, op_id, count):
        # Update UI component which displays the number of active users
        if self.active_op_id == op_id:
            self.ui.userCountLabel.setText(f"Active Users: {count}")

    @QtCore.pyqtSlot(str)
    def handle_change_message(self, message):
        self.lastChangeMessage = message

    def show_categories_to_ui(self, ops=None):
        """
        adds the list of operation categories to the UI

        :param ops: an already-parsed GetOperationsResponse (e.g. from
            add_operations_to_ui()), to avoid fetching "operations" twice.
        """
        logging.debug('show_categories_to_ui')
        parsed = ops
        if parsed is None:
            try:
                response = self.conn.request_get(endpoints.OPERATIONS)
            except requests.exceptions.MissingSchema:
                raise MSColabConnectionError("Session expired, new login required")
            parsed = GetOperationsResponse.from_text(response.text)
        if parsed is not None:
            self.ui.filterCategoryCb.currentIndexChanged.disconnect(self.operation_category_handler)
            self.ui.filterCategoryCb.clear()
            categories = {"*ANY*"}
            for operation in parsed.operations:
                categories.add(operation.category)
            categories.remove("*ANY*")
            categories = ["*ANY*"] + sorted(categories)
            category = config_loader(dataset="MSCOLAB_category")
            self.ui.filterCategoryCb.addItems(categories)
            if category in categories:
                index = categories.index(category)
                self.ui.filterCategoryCb.setCurrentIndex(index)
            self.operation_category_handler(update_operations=False)
            self.ui.filterCategoryCb.currentIndexChanged.connect(self.operation_category_handler)

    def add_operations_to_ui(self):
        logging.debug('add_operations_to_ui')
        skip_archived = config_loader(dataset="MSCOLAB_skip_archived_operations")
        req = GetOperationsRequest(skip_archived=skip_archived)
        response = self.conn.request_get(endpoints.OPERATIONS, req.to_params())
        parsed = GetOperationsResponse.from_text(response.text)
        if parsed is None:
            raise MSColabConnectionError("Session expired, new login required")

        # self.operations is consumed elsewhere (e.g. open_admin_window ->
        # MSColabAdminWindow) as plain dicts -- keep that contract, the typed
        # GetOperationsResponse stays local to this method and its caller.
        self.operations = [op.to_dict() for op in parsed.operations]
        operations = sorted(self.operations, key=lambda k: k["path"].lower())
        self.ui.listOperationsMSC.clear()
        self.operation_archive_browser.listArchivedOperations.clear()
        new_operation = None
        active_operation = None
        for operation in operations:
            operation_desc = f'{operation["path"]} - {operation["access_level"]}'
            widgetItem = QtWidgets.QListWidgetItem(operation_desc)
            widgetItem.op_id = operation["op_id"]
            widgetItem.operation_category = operation["category"]
            widgetItem.operation_path = operation["path"]
            widgetItem.access_level = operation["access_level"]
            widgetItem.active_operation_description = operation["description"]
            widgetItem.active = operation["active"]
            if widgetItem.active:
                self.ui.listOperationsMSC.addItem(widgetItem)
                if widgetItem.op_id == self.active_op_id:
                    active_operation = widgetItem
                if widgetItem.op_id == self.new_op_id:
                    new_operation = widgetItem
            else:
                self.operation_archive_browser.listArchivedOperations.addItem(widgetItem)
        if new_operation is not None:
            logging.debug("%s %s %s", new_operation, self.new_op_id, self.active_op_id)
            self.ui.listOperationsMSC.itemActivated.emit(new_operation)
        elif active_operation is not None:
            logging.debug("%s %s %s", new_operation, self.new_op_id, self.active_op_id)
            self.ui.listOperationsMSC.itemActivated.emit(active_operation)
        elif self.active_op_id is not None:
            logging.debug("%s %s %s", new_operation, self.new_op_id, self.active_op_id)
            show_popup(self.ui, "Information",
                       f'Active operation "{self.active_operation_name}" is inaccessible!', icon=1)
            self._activate_first_local_flighttrack()

        self.new_op_id = None
        return parsed

    def show_operation_options_in_inactivated_state(self, access_level):
        logging.debug('show_operation_options_in_inactivated_state')
        self.ui.actionUnarchiveOperation.setEnabled(False)
        if access_level in ["creator", "admin"]:
            self.ui.actionUnarchiveOperation.setEnabled(True)

    def archive_operation(self, _):
        logging.debug("handle_archive_operation")
        ret = QMessageBox.warning(
            self.ui, self.tr("Mission Support System"),
            plain_text_as_html(self.tr(f"Do you want to archive this operation '{self.active_operation_name}'?")),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret == QMessageBox.Yes:
            req = UpdateOperationRequest(op_id=self.active_op_id, attribute="active", value="False")
            try:
                response = self.conn.request_post(endpoints.UPDATE_OPERATION, req.to_form_data())
            except requests.exceptions.RequestException as ex:
                raise MSColabConnectionError(f"Some error occurred ({ex})! Could not archive operation.")
            response.raise_for_status()
            self.reload_operations()
            self.signal_operation_removed.emit(self.active_op_id)
            logging.debug("activate local")
            self._activate_first_local_flighttrack()

    def set_active_op_id(self, item):
        logging.debug('set_active_op_id %s %s %s', item, item.op_id, self.active_op_id)
        if not self.ui.local_active and item.op_id == self.active_op_id:
            return

        # close all hanging window
        self.close_external_windows()
        self.hide_operation_options()

        # Turn off work locally toggle
        self.ui.workLocallyCheckbox.blockSignals(True)
        self.ui.workLocallyCheckbox.setChecked(False)
        self.ui.workLocallyCheckbox.blockSignals(False)

        # set active_op_id here
        self.active_op_id = item.op_id
        self.access_level = item.access_level
        self.active_operation_name = item.operation_path
        self.active_operation_description = item.active_operation_description
        self.active_operation_category = item.operation_category
        self.waypoints_model = None

        self.signal_unarchive_operation.emit(self.active_op_id)

        # Set active operation description
        self.set_operation_desc_label(self.active_operation_description)
        # set active flightpath here
        self.load_wps_from_server()
        # display working status
        self.ui.workingStatusLabel.setText(
            self.ui.tr(
                "Working Online.\nAll your changes will be shared with everyone. "
                "You can work on the operation asynchronously by checking the 'Work Asynchronously' box.")
        )
        # self.ui.workingStatusLabel.show()
        # enable access level specific widgets
        self.show_operation_options()

        # change font style for selected
        self._handle_font_bolding(item)

        # set new waypoints model to open views
        for window in self.ui.get_active_views():
            window.setFlightTrackModel(self.waypoints_model)
            self._apply_access_level(window)

        self.ui.switch_to_mscolab()

        # Enable the active user count label
        self.ui.userCountLabel.show()

        # call select operation method from connection manager to emit signal
        self.conn.select_operation(item.op_id)

    def switch_to_local(self):
        logging.debug('switch_to_local')
        self.ui.local_active = True
        if self.active_op_id is not None:
            self._handle_font_bolding()

            # close all hanging operation option windows
            self.close_external_windows()
            self.hide_operation_options()
            self.ui.menu_handler()
        self.active_op_id = None

    def show_operation_options(self):
        self.ui.actionChat.setEnabled(False)
        self.ui.actionVersionHistory.setEnabled(False)
        self.ui.actionManageUsers.setEnabled(False)
        self.ui.actionRenameOperation.setEnabled(False)
        self.ui.actionLeaveOperation.setEnabled(True)
        self.ui.actionDeleteOperation.setEnabled(False)
        self.ui.actionChangeCategory.setEnabled(False)
        self.ui.actionChangeDescription.setEnabled(False)
        self.ui.actionArchiveOperation.setEnabled(False)
        self.ui.actionViewDescription.setEnabled(True)
        self.ui.menuProperties.setEnabled(True)

        if self.access_level == "viewer":
            self.ui.menuImportFlightTrack.setEnabled(False)
            return

        if self.access_level in ["creator", "admin", "collaborator"]:
            if self.ui.workLocallyCheckbox.isChecked():
                self.ui.actionChat.setEnabled(True)
            else:
                self.ui.actionChat.setEnabled(True)
                self.ui.actionVersionHistory.setEnabled(True)
            self.ui.workLocallyCheckbox.setEnabled(True)
        else:
            if self.version_window is not None:
                self.version_window.close()
            if self.chat_window is not None:
                self.chat_window.close()
            self.ui.workLocallyCheckbox.setEnabled(False)
            self.ui.serverOptionsCb.hide()

        if self.access_level in ["creator", "admin"]:
            self.ui.actionManageUsers.setEnabled(True)
            self.ui.actionChangeCategory.setEnabled(True)
            self.ui.actionChangeDescription.setEnabled(True)
            self.ui.filterCategoryCb.setEnabled(True)
            self.ui.actionRenameOperation.setEnabled(True)
            self.ui.actionArchiveOperation.setEnabled(True)
        else:
            if self.admin_window is not None:
                self.admin_window.close()

        if self.access_level in ["creator"]:
            self.ui.actionDeleteOperation.setEnabled(True)
            self.ui.actionLeaveOperation.setEnabled(False)

        self.ui.menuImportFlightTrack.setEnabled(True)

    def hide_operation_options(self):
        self.ui.actionChat.setEnabled(False)
        self.ui.actionVersionHistory.setEnabled(False)
        self.ui.actionManageUsers.setEnabled(False)
        self.ui.actionViewDescription.setEnabled(False)
        self.ui.actionLeaveOperation.setEnabled(False)
        self.ui.actionRenameOperation.setEnabled(False)
        self.ui.actionArchiveOperation.setEnabled(False)
        self.ui.actionChangeCategory.setEnabled(False)
        self.ui.actionChangeDescription.setEnabled(False)
        self.ui.actionDeleteOperation.setEnabled(False)
        self.ui.workLocallyCheckbox.setEnabled(False)
        self.ui.menuProperties.setEnabled(False)
        self.ui.serverOptionsCb.hide()
        # change working status label
        self.ui.workingStatusLabel.setText(self.ui.tr("\n\nNo Operation Selected"))

    def request_wps_from_server(self, op_id=None):
        if op_id is None:
            op_id = self.active_op_id
        req = GetOperationByIdRequest(op_id=op_id)
        response = self.conn.request_get(endpoints.GET_OPERATION_BY_ID, req.to_params())
        parsed = GetOperationByIdResponse.from_text(response.text)
        if parsed is not None:
            return parsed.content
        else:
            raise MSColabConnectionError("Session expired, new login required")

    def load_wps_from_server(self):
        if self.ui.workLocallyCheckbox.isChecked():
            return
        xml_content = self.request_wps_from_server()
        if xml_content is not None:
            self.waypoints_model = ft.WaypointsTableModel(xml_content=xml_content)
            self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
            self.waypoints_model.name = self.active_operation_name
            self.connect_waypoints_model()

    def reload_operations(self):
        logging.debug('reload_operations')
        ops = self.add_operations_to_ui()
        selected_category = self.ui.filterCategoryCb.currentText()
        self.show_categories_to_ui(ops)
        index = self.ui.filterCategoryCb.findText(selected_category, QtCore.Qt.MatchFixedString)
        if index >= 0:
            self.ui.filterCategoryCb.setCurrentIndex(index)

    def reload_wps_from_server(self):
        if self.active_op_id is None:
            return
        self.load_wps_from_server()
        self.reload_view_windows()

    def _flight_plan_signals(self):
        """
        The signals of a change of the flight plan of the active operation, which is sent to the server or written
        to the local file. Only the flight plan is stored, not the times and fuel (performanceDataChanged).
        """
        model = self.waypoints_model
        return model.dataChanged, model.rowsInserted, model.rowsRemoved, model.modelReset

    def connect_waypoints_model(self):
        for signal in self._flight_plan_signals():
            signal.connect(self.handle_waypoints_changed)

    def disconnect_waypoints_model(self):
        for signal in self._flight_plan_signals():
            signal.disconnect(self.handle_waypoints_changed)

    def handle_waypoints_changed(self, _1=None, _2=None, _3=None, version_name=None):
        logging.debug("handle_waypoints_changed")
        if self.ui.workLocallyCheckbox.isChecked():
            self.waypoints_model.save_to_ftml(self.local_ftml_file)
        else:
            xml_content = self.waypoints_model.get_xml_content()
            # skip content that was sent already, e.g. a cell committed with its old value; a reloaded flight
            # track is a new model, so after it the same content is sent again
            sent = (self.waypoints_model, self.active_op_id, xml_content)
            if version_name is None and self.last_sent_flight_track is not None and \
                    self.last_sent_flight_track[0] is sent[0] and self.last_sent_flight_track[1:] == sent[1:]:
                return
            self.last_sent_flight_track = sent
            self.conn.save_file(self.active_op_id, xml_content, comment=None, version_name=version_name)
            # Reset the last change message to make sure that it is used only once
            self.lastChangeMessage = ""

    def reload_view_windows(self):
        logging.debug("reload_view_windows")
        if self.ui.local_active:
            return

        # Setting the model redraws a view; a viewer's controls stay disabled (#3335).
        for window in self.ui.get_active_views():
            window.setFlightTrackModel(self.waypoints_model)
            self._apply_access_level(window)

    def _apply_access_level(self, window):
        """
        Enables the controls of a view that change the flight track, or disables them for a viewer
        """
        if self.access_level == "viewer":
            window.disable_navbar_action_buttons()
        else:
            window.enable_navbar_action_buttons()

    def handle_import_msc(self, file_path, extension, function, pickertype):
        logging.debug("handle_import_msc")
        if self.active_op_id is None:
            return
        if file_path is None:
            return
        dir_path = Path(file_path).parent
        file_name = Path(file_path).name
        if function is None:
            try:
                xml_content = dir_path.joinpath(file_name).read_text()
                if not verify_waypoint_data(xml_content):
                    show_popup(self.ui, "Import Failed", f"The file - {file_name}, does not contain valid XML")
                    return
                model = ft.WaypointsTableModel(xml_content=xml_content)
            except (SyntaxError, FileNotFoundError):
                show_popup(self.ui, "Import Failed", f"The file - {file_name}, does not contain valid XML")
                return
        else:
            # _function = self.ui.import_plugins[file_ext[1:]]
            _, new_waypoints = function(file_path)
            model = ft.WaypointsTableModel(waypoints=new_waypoints)
            xml_doc = self.waypoints_model.get_xml_doc()
            xml_content = xml_doc.toprettyxml(indent="  ", newl="\n")
        if not verify_waypoint_data(xml_content):
            show_popup(self.ui, "Import Failed", f"The file - {file_name}, was not imported!", 0)
            return
        self.disconnect_waypoints_model()
        self.waypoints_model = model
        self.waypoints_model.changeMessageSignal.connect(self.handle_change_message)
        # the server refuses longer version names
        self.handle_waypoints_changed(version_name=file_name[:MAX_VERSION_NAME_LENGTH])
        self.connect_waypoints_model()
        self.reload_view_windows()
        show_popup(self.ui, "Import Success", f"The file - {file_name}, was imported successfully!", 1)

    def handle_export_msc(self, extension, function, pickertype):
        logging.debug("handle_export_msc")
        if self.active_op_id is None:
            return

        # Setting default filename path for filedialog
        default_filename = f'{self.active_operation_name}.{extension}'
        file_name = get_save_filename(
            self.ui, "Export From Server",
            default_filename, f"Flight track (*.{extension})",
            pickertype=pickertype)
        if file_name is None:
            return
        if function is None:
            xml_doc = self.waypoints_model.get_xml_doc()
            dir_path = Path(file_name).parent
            file_name = Path(file_name).name
            xml_doc.writexml(open(dir_path / file_name, 'w'), indent="  ", addindent="  ", newl="\n", encoding="utf-8")
        else:
            name = Path(file_name).name
            function(file_name, name, self.waypoints_model.waypoints)
            show_popup(self.ui, "Export Success", f"The file - {file_name}, was exported successfully!", 1)

    def listFlighttrack_itemDoubleClicked(self):
        logging.debug("listFlighttrack_itemDoubleClicked")
        self.ui.activeOperationDesc.setText("Select Operation to View Description.")
        self.signal_listFlighttrack_doubleClicked.emit()

    def logout(self):
        logging.debug('logout')
        if self.mscolab_server_url is None:
            return
        self.ui.local_active = True
        self.ui.menu_handler()

        # disconnect socket
        if self.conn is not None:
            self.conn.disconnect()
            self.conn = None

        # close all hanging window
        self.close_external_windows()
        self.hide_operation_options()
        # delete token and show login widget-items
        self.token = None
        # delete active-operation-id
        self.active_op_id = None
        # delete active access_level
        self.access_level = None
        # delete active operation_name
        self.active_operation_name = None
        # delete local file name
        self.local_ftml_file = None
        # clear operation listing
        self.ui.listOperationsMSC.clear()
        # clear inactive operation listing
        self.operation_archive_browser.listArchivedOperations.clear()
        # clear mscolab url
        self.mscolab_server_url = None
        self.server_status = None
        # clear operations list here
        self.ui.mscStatusLabel.setText(self.ui.tr("status: disconnected"))
        self.ui.usernameLabel.hide()
        self.ui.userOptionsTb.hide()
        self.ui.connectBtn.show()
        self.ui.connectBtn.setFocus()
        self.ui.openOperationsGb.hide()
        self.ui.actionAddOperation.setEnabled(False)
        self.ui.actionCopyIntoNewMSColabOperation.setEnabled(False)
        # hide operation description
        self.ui.activeOperationDesc.setHidden(True)
        # reset description label text
        self.ui.activeOperationDesc.setText(self.ui.tr("Select Operation to View Description."))
        # set usernameLabel back to default
        self.ui.usernameLabel.setText("User")
        # Turn off work locally toggle
        self.ui.workLocallyCheckbox.blockSignals(True)
        self.ui.workLocallyCheckbox.setChecked(False)
        self.ui.workLocallyCheckbox.blockSignals(False)

        self.remove_temporary_gravatar()
        # clear gravatar image path
        self.gravatar = None
        # clear user email
        self.email = None

        # disable category change selector
        self.ui.filterCategoryCb.setEnabled(False)
        self.signal_logout_mscolab.emit()

        self.operation_archive_browser.hide()

        # reset profile image pixmap
        if hasattr(self, 'profile_dialog'):
            del self.profile_dialog
            self.profile_dialog = None

        # reset the user count label to 0
        self.ui.userCountLabel.setText("Active Users: 0")

        # activate first local flighttrack after logging out
        self._activate_first_local_flighttrack()


class MscolabMergeWaypointsDialog(QDialog, merge_wp_ui.Ui_MergeWaypointsDialog):
    def __init__(self, local_waypoints_model, server_waypoints_model, fetch=False, parent=None):
        super().__init__(parent)
        self.setupUi(self)

        self.local_waypoints_model = local_waypoints_model
        self.server_waypoints_model = server_waypoints_model
        self.merge_waypoints_model = ft.WaypointsTableModel()
        self.localWaypointsTable.setModel(self.local_waypoints_model)
        self.serverWaypointsTable.setModel(self.server_waypoints_model)
        self.mergedWaypointsTable.setModel(self.merge_waypoints_model)
        self.mergedWaypointsTable.dropEvent = types.MethodType(dropEvent, self.mergedWaypointsTable)
        self.mergedWaypointsTable.dragEnterEvent = types.MethodType(dragEnterEvent, self.mergedWaypointsTable)

        self.xml_content = None
        self.local_waypoints_dict = {}
        self.server_waypoints_dict = {}
        self.merge_waypoints_list = []

        # Event Listeners
        self.overwriteBtn.clicked.connect(lambda: self.save_waypoints(self.local_waypoints_model))
        self.keepServerBtn.clicked.connect(lambda: self.save_waypoints(self.server_waypoints_model))
        self.saveBtn.clicked.connect(lambda: self.save_waypoints(self.merge_waypoints_model))
        self.localWaypointsTable.selectionModel().selectionChanged.connect(
            lambda selected, deselected:
            self.handle_selection(selected, deselected, self.local_waypoints_model, self.local_waypoints_dict)
        )
        self.serverWaypointsTable.selectionModel().selectionChanged.connect(
            lambda selected, deselected:
            self.handle_selection(selected, deselected, self.server_waypoints_model, self.server_waypoints_dict)
        )

        if fetch is True:
            self.setWindowTitle(self.tr("Fetch Waypoints From Server"))
            btn_size_policy = self.overwriteBtn.sizePolicy()
            btn_size_policy.setRetainSizeWhenHidden(True)
            self.overwriteBtn.setSizePolicy(btn_size_policy)
            self.overwriteBtn.setVisible(False)
            self.saveBtn.setText(self.tr("Save Waypoints To Local File"))

    def handle_selection(self, selected, deselected, wp_model, wp_dict):
        len_selected = len(selected.indexes())
        len_deselected = len(deselected.indexes())
        columns = self.localWaypointsTable.model().columnCount()

        for index in range(0, len_selected, columns):
            row = selected.indexes()[index].row()
            waypoint = wp_model.waypoint_data(row)
            wp_dict[row] = waypoint
            self.merge_waypoints_list.append(waypoint)

        for index in range(0, len_deselected, columns):
            row = deselected.indexes()[index].row()
            delete_waypoint = wp_dict[row]
            self.merge_waypoints_list.remove(delete_waypoint)
        if len(self.merge_waypoints_list) > 1:
            self.saveBtn.setDisabled(False)
        else:
            self.saveBtn.setDisabled(True)
        self.merge_waypoints_model = ft.WaypointsTableModel(waypoints=self.merge_waypoints_list)
        self.mergedWaypointsTable.setModel(self.merge_waypoints_model)

    def save_waypoints(self, waypoints_model):
        if waypoints_model.rowCount() == 0:
            return
        self.xml_content = waypoints_model.get_xml_content()
        self.accept()

    def get_values(self):
        return self.xml_content


class MscolabHelpDialog(QDialog, msc_help_dialog.Ui_mscolabHelpDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setupUi(self)
        self.okayBtn.clicked.connect(lambda: self.close())
