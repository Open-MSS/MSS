# -*- coding: utf-8 -*-
"""

    tests._test_mscolab.test_file_manager
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    tests for file_manager functionalities

    This file is part of MSS.

    :copyright: Copyright 2020 Reimar Bauer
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
import datetime
import pytest
import os
import mock
from pathlib import Path, PurePosixPath, PureWindowsPath

from werkzeug.datastructures import FileStorage

from sqlalchemy.exc import IntegrityError

from mslib.mscolab.api.schemas import MAX_VERSION_NAME_LENGTH
from mslib.mscolab.models import db, Change, Operation, Permission, User
from mslib.mscolab.seed import add_user, get_user, add_operation
from mslib.mscolab.utils import ATTACHMENTS_URL_PREFIX, get_operation_dir
from mslib.mscolab.seed import XML_CONTENT_INIT
from mslib.mscolab.file_manager import stored_upload_path

from flask import current_app


def test_stored_upload_path_with_forward_slashes():
    """A server on Windows stored profile\\..., send_from_directory refused it there with 404 (#3403)"""
    upload_folder = PureWindowsPath("C:/mss/colabdata/uploads")
    assert stored_upload_path(upload_folder / "profile" / "1-x.png", upload_folder) == "profile/1-x.png"
    upload_folder = PurePosixPath("/srv/mss/colabdata/uploads")
    assert stored_upload_path(upload_folder / "profile" / "1-x.png", upload_folder) == "profile/1-x.png"


class Test_FileManager:
    @pytest.fixture(autouse=True)
    def setup(self, mscolab_app, mscolab_managers):
        self.app = mscolab_app
        _, _, self.fm = mscolab_managers
        self.userdata = 'UV10@uv10', 'UV10', 'uv10', 'User UV'
        self.anotheruserdata = 'UV20@uv20', 'UV20', 'uv20', 'User UVs'

        with self.app.app_context():
            assert add_user(self.userdata[0], self.userdata[1], self.userdata[2], self.userdata[3])
            self.user = get_user(self.userdata[0])
            assert self.user is not None
            assert add_user(self.anotheruserdata[0], self.anotheruserdata[1], self.anotheruserdata[2],
                            self.anotheruserdata[3])
            self.anotheruser = get_user(self.anotheruserdata[0])
            assert add_user('UV30@uv30', 'UV30', 'uv30', 'User 30')
            self.vieweruser = get_user('UV30@uv30')
            assert add_user('UV40@uv40', 'UV40', 'uv40', 'User 40')
            self.collaboratoruser = get_user('UV40@uv40')
            assert add_user('UV50@uv50', 'UV50', 'uv50', 'User 50')
            self.op2user = get_user('UV50@uv50')
            assert add_user('UV60@uv60', 'UV60', 'uv60', 'User 60')
            self.op2vieweruser = get_user('UV60@uv60')
            assert add_user('UV70@uv70', 'UV70', 'uv70', 'User 70')
            self.user1 = get_user('UV70@uv70')
            assert add_user('UV80@uv80', 'UV80', 'uv80', 'User 80')
            self.adminuser = get_user('UV80@uv80')
            self._example_data()
            yield

    def test_modify_user(self):
        with self.app.test_client():
            user = User("user@example.com", "user", "password")
            assert user.id is None
            assert User.query.filter_by(emailid=user.emailid).first() is None
            # create the user
            self.fm.modify_user(user, action="create")
            user_query = User.query.filter_by(emailid=user.emailid).first()
            assert user_query.id is not None
            assert user_query is not None
            assert user_query.confirmed is False
            # cannot create a user a second time
            assert self.fm.modify_user(user, action="create") is False
            # confirming the user
            confirm_time = datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(days=1)
            self.fm.modify_user(user_query, attribute="confirmed_on", value=confirm_time)
            self.fm.modify_user(user_query, attribute="confirmed", value=True)
            user_query = User.query.filter_by(id=user.id).first()
            assert user_query.confirmed is True
            assert user_query.confirmed_on == confirm_time
            assert user_query.confirmed_on > user_query.registered_on
            # deleting the user
            self.fm.modify_user(user_query, action="delete")
            user_query = User.query.filter_by(id=user_query.id).first()
            assert user_query is None

    def test_modify_user_special_cases(self):
        user1 = User("user1@example.com", "user1", "password")
        user2 = User("user2@example.com", "user2", "password")
        self.fm.modify_user(user1, action="create")
        self.fm.modify_user(user2, action="create")
        user_query1 = User.query.filter_by(emailid=user1.emailid).first()
        assert self.fm.modify_user(user_query1, "emailid", user2.emailid) is False

    def test_fetch_operation_creator(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="more_than_one")
            self.fm.add_bulk_permission(operation.id, self.user, [self.collaboratoruser.id], "collaborator")
            self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
            self.fm.add_bulk_permission(operation.id, self.user, [self.adminuser.id], "admin")

            assert operation.path == flight_path
            assert self.fm.fetch_operation_creator(operation.id, self.user.id) == self.user.username
            assert self.fm.fetch_operation_creator(operation.id, self.collaboratoruser.id) == self.user.username
            assert self.fm.fetch_operation_creator(operation.id, self.vieweruser.id) == self.user.username
            assert self.fm.fetch_operation_creator(operation.id, self.adminuser.id) == self.user.username

            # this user is not defined in that OP
            assert self.fm.fetch_operation_creator(operation.id, self.op2user.id) is False

    def test_create_operation(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="famous")
            assert operation.path == flight_path
            assert self.fm.create_operation(flight_path, "something to know", self.user,
                                            content=XML_CONTENT_INIT) is False
            flight_path, operation = self._create_operation(flight_path="example_flight_path", content=self.content1)
            assert operation.path == flight_path

    def test_get_operation_details(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='operation2')
            pd = self.fm.get_operation_details(operation.id, self.user)
            assert pd['description'] == operation.description
            assert pd['path'] == operation.path
            assert pd['id'] == operation.id

    def test_list_operations(self):
        with self.app.test_client():
            self.fm.create_operation("first", "info about first", self.user, content=XML_CONTENT_INIT)
            self.fm.create_operation("second", "info about second", self.user, content=XML_CONTENT_INIT)
            expected_result = [{'access_level': 'creator',
                                "active": True,
                                'category': 'default',
                                'description': 'info about first',
                                'op_id': 1,
                                'path': 'first'},
                               {'access_level': 'creator',
                                "active": True,
                                'category': 'default',
                                'description': 'info about second',
                                'op_id': 2,
                                'path': 'second'}]
            assert self.fm.list_operations(self.user) == expected_result

    def test_list_operations_skip_archived(self):
        with self.app.test_client():
            self.fm.create_operation("first", "info about first", self.user, content=XML_CONTENT_INIT, active=False)
            self.fm.create_operation("second", "info about second", self.user, content=XML_CONTENT_INIT)
            expected_result_all = [{'access_level': 'creator',
                                    'active': False,
                                    'category': 'default',
                                    'description': 'info about first',
                                    'op_id': 1,
                                    'path': 'first'},
                                   {'access_level': 'creator',
                                    'active': True,
                                    'category': 'default',
                                    'description': 'info about second',
                                    'op_id': 2,
                                    'path': 'second'}]
            expected_result_skipped_true = [{'access_level': 'creator',
                                             'active': True,
                                             'category': 'default',
                                             'description': 'info about second',
                                             'op_id': 2,
                                             'path': 'second'}]
            assert self.fm.list_operations(self.user, skip_archived=False) == expected_result_all
            assert self.fm.list_operations(self.user, skip_archived=True) == expected_result_skipped_true

    def test_is_creator(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='third')
            assert self.fm.is_creator(self.user.id, operation.id)

    def test_is_collaborator(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='fourth')
            assert self.anotheruser.id is not None
            self.fm.add_bulk_permission(operation.id, self.user, [self.anotheruser.id], "collaborator")
            assert self.fm.is_collaborator(self.anotheruser.id, operation.id)

    def test_is_non_admin_member(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='fifth')
            assert self.anotheruser.id is not None
            self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
            assert self.vieweruser.id is not None
            assert self.fm.is_admin(self.vieweruser.id, operation.id) is False

    def test_is_viewer(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="test_flight")
            assert operation.path == flight_path
            self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_admin(self.vieweruser.id, operation.id) is False
            assert self.fm.is_creator(self.vieweruser.id, operation.id) is False
            assert self.fm.is_collaborator(self.vieweruser.id, operation.id) is False
            assert self.fm.is_viewer(self.vieweruser.id, operation.id) is True
            assert self.fm.is_member(self.vieweruser.id, operation.id) is True

            # cross check with creator self.user
            assert self.fm.is_creator(self.user.id, operation.id) is True
            assert self.fm.is_collaborator(self.user.id, operation.id) is False
            assert self.fm.is_viewer(self.user.id, operation.id) is False

    def test_is_member(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="sunset")
            assert operation.path == flight_path
            assert self.fm.is_member(82322, operation.id) is False
            assert self.fm.is_member(self.user.id, operation.id) is True

    def test_auth_type(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="aa")
            assert self.fm.auth_type(self.user.id, operation.id) != "collaborator"
            assert self.fm.auth_type(self.user.id, operation.id) == "creator"

    def test_update_operation(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='operation3')
            rename_to = "operation03"
            self.fm.update_operation(operation.id, "path", rename_to, self.user)
            ren_operation = Operation.query.filter_by(path=rename_to).first()
            assert ren_operation.id == operation.id
            assert ren_operation.path == rename_to

    @pytest.mark.parametrize("attribute, value", [("id", "4711"), ("unknown", "x"), ("permissions", "x"),
                                                  ("last_used", "2020-01-01"), ("__class__", "x")])
    def test_update_operation_changes_only_the_allowed_attributes(self, attribute, value):
        # #3392: the attribute comes from the request of the route update_operation
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation3c")
            last_used = operation.last_used
            assert self.fm.update_operation(operation.id, attribute, value, self.user) is False
            operation = Operation.query.filter_by(id=operation.id).first()
            assert operation.path == flight_path
            assert operation.last_used == last_used

    def test_update_operation_sets_last_used_as_datetime(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation3d")
            last_used = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
            assert self.fm.update_operation(operation.id, "last_used", last_used, self.user) is True
            assert Operation.query.filter_by(id=operation.id).first().last_used == last_used

    def test_delete_operation(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='operation4')
            attachments = os.path.join(current_app.config['UPLOAD_FOLDER'], str(operation.id))
            os.makedirs(attachments)
            with open(os.path.join(attachments, "attachment.txt"), "w") as attachment:
                attachment.write("attached")
            assert self.fm.delete_operation(operation.id, self.user)
            assert Operation.query.filter_by(path=flight_path).first() is None
            # a new operation must not get the attachments
            assert not os.path.exists(attachments)
            assert not os.path.exists(os.path.join(self.fm.data_dir, flight_path))

    @pytest.mark.parametrize("bad_path", ["", ".", "..", "a/b", "a\\b", "a b", "a.b", "C:x", "abc\n"])
    def test_create_operation_rejects_invalid_path(self, bad_path):
        with self.app.test_client():
            data_dir = self.fm.data_dir
            assert self.fm.create_operation(bad_path, "desc", self.user, content=XML_CONTENT_INIT) is False
            assert Operation.query.filter_by(path=bad_path).first() is None
            for directory in (data_dir, os.path.dirname(data_dir)):
                assert not os.path.exists(os.path.join(directory, "main.ftml"))
                assert not os.path.exists(os.path.join(directory, ".git"))

    def test_create_operation_refuses_existing_directory(self):
        with self.app.test_client():
            # the test settings nest UPLOAD_FOLDER inside OPERATIONS_DATA
            assert os.path.isdir(os.path.join(self.fm.data_dir, "uploads"))
            assert self.fm.create_operation("uploads", "desc", self.user, content=XML_CONTENT_INIT) is False
            assert Operation.query.filter_by(path="uploads").first() is None

    @pytest.mark.parametrize("bad_path", ["", ".", "..", "a/b", "a b", "abc\n"])
    def test_update_operation_rejects_invalid_path(self, bad_path):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation3b")
            assert self.fm.update_operation(operation.id, "path", bad_path, self.user) is False
            assert Operation.query.filter_by(id=operation.id).first().path == flight_path
            assert os.path.exists(os.path.join(self.fm.data_dir, flight_path, "main.ftml"))

    def test_delete_operation_keeps_everything_if_its_directory_cant_be_moved(self):
        # it would block the name of the operation for good
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="locked")
            with mock.patch("pathlib.Path.rename", side_effect=PermissionError("locked")):
                assert self.fm.delete_operation(operation.id, self.user) is False
            assert Operation.query.filter_by(id=operation.id).first() is not None
            assert os.path.exists(os.path.join(self.fm.data_dir, flight_path, "main.ftml"))

    def test_delete_operation_puts_the_directory_back_if_the_commit_fails(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="kept")
            with mock.patch.object(db.session, "commit", side_effect=IntegrityError("", {}, None)):
                with pytest.raises(IntegrityError):
                    self.fm.delete_operation(operation.id, self.user)
            db.session.rollback()
            assert Operation.query.filter_by(id=operation.id).first() is not None
            assert os.path.exists(os.path.join(self.fm.data_dir, flight_path, "main.ftml"))
            assert not [name for name in os.listdir(self.fm.data_dir) if name.startswith(".deleted-")]

    def test_delete_operation_refuses_path_outside_data_dir(self):
        # an operation named ".." as it could have been stored before names were validated
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="legacy")
            operation.path = ".."
            db.session.commit()
            # ".." is the directory above the data directory, e.g. with the SQLite database
            canary = os.path.join(os.path.dirname(self.fm.data_dir), "canary.txt")
            with open(canary, "w") as canary_file:
                canary_file.write("must stay")
            assert self.fm.delete_operation(operation.id, self.user) is False
            assert os.path.exists(canary)
            assert Operation.query.filter_by(id=operation.id).first() is not None

    def test_get_authorized_users(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path='operation5')
            assert self.fm.get_authorized_users(operation.id) == [{'access_level': 'creator',
                                                                   'username': self.userdata[1], 'id': 1}]

    def test_save_file(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation6", content=self.content1)
            # nothing changed, nothing to save
            assert self.fm.save_file(operation.id, self.content1, self.user) is None
            assert self.fm.save_file(operation.id, self.content2, self.user)

    @pytest.mark.parametrize("content", [
        "<a/>",
        XML_CONTENT_INIT.replace('flightlevel="250"', 'flightlevel="nan"', 1),
    ], ids=["not-a-flight-track", "nan"])
    def test_invalid_content_is_refused(self, content):
        """
        The server refuses content that isn't a flight track or holds values that aren't finite, instead of
        raising or storing it (#3336)
        """
        assert content != XML_CONTENT_INIT
        with self.app.test_client():
            assert self.fm.create_operation("invalid_content", "info", self.user, content=content) is False
            assert Operation.query.filter_by(path="invalid_content").first() is None
            flight_path, operation = self._create_operation(flight_path="valid_content", content=self.content1)
            assert self.fm.save_file(operation.id, content, self.user) is False
            assert self.fm.get_file(operation.id, self.user) == self.content1

    def test_upload_chat_attachment(self):
        '''
        Tests the chat feature to upload files.
        i.e. it tests the upload_file method of file manager in case of it being used to upload a chat attachment
        '''
        operation_name = "europe"
        assert add_operation(operation_name, "test europe")
        operation = Operation.query.filter_by(path=operation_name).first()

        sample_path = os.path.join(os.path.dirname(__file__), "..", "data")
        filename = "example.csv"
        name, ext = filename.split('.')
        open_csv = os.path.join(sample_path, "example.csv")
        with open(open_csv, 'rb') as fp:
            file = FileStorage(fp, filename=filename, content_type="text/csv")
            static_path = self.fm.upload_file(file, subfolder=str(operation.id), identifier=None)
            assert name in static_path
            assert static_path.endswith(ext)

    def test_upload_chat_attachment_prefix_independent_of_upload_folder(self, tmp_path):
        '''
        The path returned for a chat attachment is used by the client to build the URL of
        the attachment. It has to use the fixed URL namespace of the chat blueprint and
        must not depend on the name of the configured UPLOAD_FOLDER.
        '''
        operation_name = "asia"
        assert add_operation(operation_name, "test asia")
        operation = Operation.query.filter_by(path=operation_name).first()

        upload_folder = tmp_path / "uploadshaha"
        sample_path = os.path.join(os.path.dirname(__file__), "..", "data")
        with mock.patch.dict(current_app.config, {'UPLOAD_FOLDER': str(upload_folder)}):
            with open(os.path.join(sample_path, "example.csv"), 'rb') as fp:
                file = FileStorage(fp, filename="example.csv", content_type="text/csv")
                static_path = self.fm.upload_file(file, subfolder=str(operation.id), include_prefix=True)

        assert static_path.startswith(f"{ATTACHMENTS_URL_PREFIX}/{operation.id}/")
        # the file itself is stored in the configured UPLOAD_FOLDER
        assert (upload_folder / str(operation.id) / os.path.basename(static_path)).is_file()

    def test_upload_file(self):
        sample_file_path = os.path.join(os.path.dirname(__file__), "..", "data")
        filename = "example.txt"
        _, ext = filename.split('.')

        open_txt = os.path.join(sample_file_path, "example.txt")
        with open(open_txt, 'rb') as fp:
            file_content = fp.read()
            fp.seek(0)                  # reset file pointer
            file = FileStorage(fp, filename=filename, content_type="text/plain")
            subfolder = 'test_subfolder'
            identifier = 'unique_identifier'
            relative_path = self.fm.upload_file(file, subfolder=subfolder, identifier=identifier)
            full_path = os.path.join(current_app.config['UPLOAD_FOLDER'], relative_path)

            assert os.path.isfile(full_path)
            assert identifier in relative_path
            assert subfolder in relative_path
            assert relative_path.endswith(ext)
            # comparing content of uploaded file with sample file
            with open(full_path, 'rb') as uploaded_file:
                uploaded_file_content = uploaded_file.read()
                assert uploaded_file_content == file_content

    def test_upload_file_without_extension(self, tmp_path):
        (tmp_path / "README").write_bytes(b"content")
        with open(tmp_path / "README", "rb") as fp:
            file = FileStorage(fp, filename="README", content_type="text/plain")
            relative_path = self.fm.upload_file(file, subfolder="no_extension")
        assert os.path.basename(relative_path).startswith("README-")
        assert relative_path.endswith(".unknown")
        assert os.path.isfile(os.path.join(current_app.config['UPLOAD_FOLDER'], relative_path))

    def test_get_file(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation7")
            assert self.fm.get_file(operation.id, self.user).startswith('<?xml version="1.0" encoding="utf-8"?>')

    def test_file_is_stored_as_sent(self):
        # UTF-8 and the line ends of the client on every platform: on Windows, text mode wrote CRLF
        # into main.ftml and the history, and get_file read it in the encoding of the locale
        content = self.content1.replace("Takeoff", "Start in Jülich, Köln-Bonn")
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation_as_sent")
            assert self.fm.save_file(operation.id, content, self.user)
            assert self.fm.get_file(operation.id, self.user) == content
            change = self.fm.get_all_changes(operation.id, self.user)[0]
            assert self.fm.get_change_content(change["id"], self.user) == content
            main_ftml = Path(self.fm.data_dir) / operation.path / "main.ftml"
            assert main_ftml.read_bytes() == content.encode("utf-8")

    def test_get_all_changes(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation8")
            assert self.fm.get_all_changes(operation.id, self.user) == []
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            changes = self.fm.get_all_changes(operation.id, self.user)
            assert len(changes) == 2

    def test_get_change_content(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation8")
            assert self.fm.get_all_changes(operation.id, self.user) == []
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            all_changes = self.fm.get_all_changes(operation.id, self.user)
            assert self.fm.get_change_content(all_changes[1]["id"], self.user) == self.content1

    def test_set_version_name(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation8")
            assert self.fm.get_all_changes(operation.id, self.user) == []
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            all_changes = self.fm.get_all_changes(operation.id, self.user)
            # creator
            assert self.fm.set_version_name(all_changes[1]["id"], operation.id, self.user.id, "THIS")
            # check collaborator
            self.fm.add_bulk_permission(operation.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation.id)
            assert self.fm.set_version_name(all_changes[1]["id"], operation.id, self.collaboratoruser.id, "THIS")
            # check viewer
            self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_viewer(self.vieweruser.id, operation.id)
            assert self.fm.set_version_name(all_changes[1]["id"], operation.id, self.vieweruser.id, "THIS") is False

    def test_undo(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation8")
            assert self.fm.get_all_changes(operation.id, self.user) == []
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            all_changes = self.fm.get_all_changes(operation.id, self.user)
            # crestor
            assert self.fm.undo_changes(all_changes[1]["id"], self.user) == (True, operation.id)
            # check collaborator
            self.fm.add_bulk_permission(operation.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation.id)
            assert self.fm.undo_changes(all_changes[1]["id"], self.collaboratoruser) == (True, operation.id)
            # check viewer
            self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_viewer(self.vieweruser.id, operation.id)
            assert self.fm.undo_changes(all_changes[1]["id"], self.vieweruser) == (False, operation.id)

    def test_set_version_name_of_other_operation_rejected(self):
        # the attacker is creator of an operation of their own and names it in the request
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="victim")
            assert self.fm.save_file(operation.id, self.content1, self.user)
            ch_id = self.fm.get_all_changes(operation.id, self.user)[0]["id"]
            _, attacker_operation = self._create_operation(flight_path="attacker", user=self.anotheruser)
            assert self.fm.set_version_name(ch_id, attacker_operation.id, self.anotheruser.id, "renamed") is False
            assert db.session.get(Change, ch_id).version_name is None

    def test_set_version_name_of_unknown_change(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation8")
            assert self.fm.set_version_name(987654, operation.id, self.user.id, "THIS") is False

    def test_set_version_name_length(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation8")
            assert self.fm.save_file(operation.id, self.content1, self.user)
            ch_id = self.fm.get_all_changes(operation.id, self.user)[0]["id"]
            assert self.fm.set_version_name(ch_id, operation.id, self.user.id, "x" * 256) is False
            assert db.session.get(Change, ch_id).version_name is None
            assert self.fm.set_version_name(ch_id, operation.id, self.user.id, "x" * 255)
            assert db.session.get(Change, ch_id).version_name == "x" * 255
            # None removes the name
            assert self.fm.set_version_name(ch_id, operation.id, self.user.id, None)
            assert db.session.get(Change, ch_id).version_name is None

    def test_get_change(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation8")
            assert self.fm.save_file(operation.id, self.content1, self.user)
            ch_id = self.fm.get_all_changes(operation.id, self.user)[0]["id"]
            assert self.fm.get_change(ch_id, self.user).op_id == operation.id
            # a user who is not a member of the operation of the change, and an unknown change
            assert self.fm.get_change(ch_id, self.anotheruser) is None
            assert self.fm.get_change(987654, self.user) is None

    def test_unknown_or_foreign_change_is_rejected(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation8")
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            ch_id = self.fm.get_all_changes(operation.id, self.user)[1]["id"]
            for change_id, user in ((987654, self.user), (ch_id, self.anotheruser)):
                assert self.fm.get_change_content(change_id, user) is False
                # op_id None: no such change, or not one of the user's operations
                assert self.fm.undo_changes(change_id, user) == (False, None)
            assert self.fm.get_file(operation.id, self.user) == self.content2

    def test_is_archived(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation8")
            assert self.fm.is_archived(operation.id) is False
            assert self.fm.update_operation(operation.id, "active", False, self.user)
            assert self.fm.is_archived(operation.id) is True
            # nothing can be written to an operation that doesn't exist
            assert self.fm.is_archived(987654) is True

    def test_may_write(self):
        with self.app.test_client():
            _, operation = self._create_operation_with_users(flight_path="operation9")
            self.fm.add_bulk_permission(operation.id, self.user, [self.adminuser.id], "admin")
            for user in (self.user, self.adminuser, self.collaboratoruser):
                assert self.fm.may_write(user.id, operation.id) is True
            assert self.fm.may_write(self.vieweruser.id, operation.id) is False
            assert self.fm.may_write(self.anotheruser.id, operation.id) is False
            assert self.fm.may_write(self.user.id, 987654) is False
            assert self.fm.update_operation(operation.id, "active", False, self.user)
            for user in (self.user, self.adminuser, self.collaboratoruser):
                assert self.fm.may_write(user.id, operation.id) is False

    def test_save_file_refuses_too_long_version_name(self):
        # checked before anything is written, the Change would fail after the git commit
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="operation10")
            limit = Change.version_name.type.length
            assert limit == MAX_VERSION_NAME_LENGTH
            assert self.fm.save_file(operation.id, self.content1, self.user, version_name="x" * (limit + 1)) is False
            assert self.fm.get_file(operation.id, self.user) == XML_CONTENT_INIT
            assert self.fm.get_all_changes(operation.id, self.user) == []
            assert self.fm.save_file(operation.id, self.content1, self.user, version_name="x" * limit)
            assert self.fm.get_all_changes(operation.id, self.user)[0]["version_name"] == "x" * limit

    def test_archived_operation_is_read_only(self):
        with self.app.test_client():
            _, operation = self._create_operation_with_users(flight_path="operation8")
            assert self.fm.save_file(operation.id, self.content1, self.user)
            assert self.fm.save_file(operation.id, self.content2, self.user)
            ch_id = self.fm.get_all_changes(operation.id, self.user)[1]["id"]
            assert self.fm.update_operation(operation.id, "active", False, self.user)
            for user in (self.user, self.collaboratoruser):
                assert self.fm.save_file(operation.id, self.content1, user) is False
                assert self.fm.set_version_name(ch_id, operation.id, user.id, "THIS") is False
                assert self.fm.undo_changes(ch_id, user)[0] is False
            assert self.fm.get_file(operation.id, self.user) == self.content2
            assert len(self.fm.get_all_changes(operation.id, self.user)) == 2
            assert db.session.get(Change, ch_id).version_name is None
            # it can still be read
            assert self.fm.get_change_content(ch_id, self.collaboratoruser) == self.content1
            # once unarchived, it can be changed again
            assert self.fm.update_operation(operation.id, "active", True, self.user)
            assert self.fm.set_version_name(ch_id, operation.id, self.collaboratoruser.id, "THIS")
            assert self.fm.undo_changes(ch_id, self.collaboratoruser)[0] is True
            assert self.fm.get_file(operation.id, self.user) == self.content1

    def test_get_user_profile_image(self):
        with self.app.test_client():
            _, operation = self._create_operation_with_users(flight_path="operation8")
            _, other_operation = self._create_operation(flight_path="other", user=self.anotheruser)
            for user in (self.user, self.vieweruser, self.anotheruser):
                user.profile_image_path = f"profile/{user.id}.png"
            db.session.commit()
            image = f"profile/{self.vieweruser.id}.png"
            # their own image
            assert self.fm.get_user_profile_image(self.vieweruser.id, None, self.vieweruser.id) == (True, image)
            assert self.fm.get_user_profile_image(
                str(self.vieweruser.id), str(other_operation.id), str(self.vieweruser.id)) == (True, image)
            # the image of another member of an operation both are members of
            assert self.fm.get_user_profile_image(self.vieweruser.id, operation.id, self.user.id) == (True, image)
            assert self.fm.get_user_profile_image(
                str(self.vieweruser.id), str(operation.id), str(self.user.id)) == (True, image)
            # without the operation
            assert self.fm.get_user_profile_image(self.vieweruser.id, None, self.user.id)[0] is False
            # requested by a user who is not a member of the operation the image's user is a member of
            assert self.fm.get_user_profile_image(self.vieweruser.id, operation.id, self.anotheruser.id)[0] is False
            # of a user who is not a member of the operation the requesting user is a member of
            assert self.fm.get_user_profile_image(self.anotheruser.id, operation.id, self.user.id)[0] is False
            assert self.fm.get_user_profile_image(self.anotheruser.id, other_operation.id, self.user.id)[0] is False
            # invalid ids
            for user_id, op_id, requesting_user_id in (("abc", None, self.user.id), (self.user.id, "abc", 1),
                                                       (self.vieweruser.id, None, None)):
                assert self.fm.get_user_profile_image(user_id, op_id, requesting_user_id)[0] is False

    def test_fetch_users_without_permission(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation9")
            assert len(self.fm.fetch_users_without_permission(operation.id, self.user.id)) == 7

    def test_fetch_users_with_permission(self):
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="operation9")
            assert self.fm.fetch_users_with_permission(operation.id, self.user.id) == []

    def test_delete_bulk_permission_for_creators(self):
        with self.app.test_client():
            flight_path, operation1 = self._create_operation(flight_path="testflight", user=self.user)
            assert self.fm.is_creator(self.user.id, operation1.id)
            assert self.user.id is not None
            self.fm.add_bulk_permission(operation1.id, self.user, [self.anotheruser.id], "collaborator")
            assert self.fm.is_collaborator(self.anotheruser.id, operation1.id)
            self.fm.add_bulk_permission(operation1.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation1.id)
            flight_path1, operation2 = self._create_operation(flight_path="testflight1", user=self.op2user)
            assert self.fm.is_creator(self.op2user.id, operation2.id)
            assert self.op2user.id is not None
            # user (creator of operation1) has no right leave operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.user, [self.user.id]) is False
            # user (creator of operation1) has the right to remove anotheruser from the operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.user, [self.anotheruser.id]) == {
                operation1.id: [self.anotheruser.id]}
            # op2user (creator of operation2) has no right to remove collaboratoruser of operation1 from operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.op2user, [self.collaboratoruser.id]) is False
            # op2user (creator of operation2) has no right to remove anotheruser of operation1 from operation2
            assert self.fm.delete_bulk_permission(operation2.id, self.op2user, [self.anotheruser.id]) is False

    def test_delete_bulk_permission_for_members(self):
        with self.app.test_client():
            flight_path, operation1 = self._create_operation(flight_path="testflight", user=self.user)
            assert self.fm.is_creator(self.user.id, operation1.id)
            assert self.user.id is not None
            self.fm.add_bulk_permission(operation1.id, self.user, [self.anotheruser.id], "collaborator")
            assert self.fm.is_collaborator(self.anotheruser.id, operation1.id)
            self.fm.add_bulk_permission(operation1.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation1.id)
            self.fm.add_bulk_permission(operation1.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_viewer(self.vieweruser.id, operation1.id)
            flight_path1, operation2 = self._create_operation(flight_path="testflight1", user=self.op2user)
            assert self.fm.is_creator(self.op2user.id, operation2.id)
            assert self.op2user.id is not None
            self.fm.add_bulk_permission(operation2.id, self.op2user, [self.op2vieweruser.id], "collaborator")
            # collaboratoruser of operation1 has no right to remove vieweruser from the operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.collaboratoruser, [self.vieweruser.id]) is False
            # The below assertion fails in stable 6.1
            # The change is so that vieweruser (any user other than creator) can leave the operation
            # vieweruser of operation1 has the right to leave operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.vieweruser, [self.vieweruser.id]) == {
                operation1.id: [self.vieweruser.id]}
            # collaboratoruser of operation1 has no right to remove op2vieweruser of operation2 from operation2
            assert self.fm.delete_bulk_permission(
                operation2.id, self.collaboratoruser, [self.op2vieweruser.id]
            ) is False
            # op2vieweruser of operation2 has no right to remove collaboratoruser of operation1 from operation2
            assert self.fm.delete_bulk_permission(
                operation2.id, self.op2vieweruser, [self.collaboratoruser.id]
            ) is False

    def test_delete_bulk_permission_for_non_members(self):
        with self.app.test_client():
            flight_path, operation1 = self._create_operation(flight_path="testflight", user=self.user)
            assert self.fm.is_creator(self.user.id, operation1.id)
            assert self.user.id is not None
            self.fm.add_bulk_permission(operation1.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation1.id)
            # user1 (not a member of operation1) has no right to remove collaboratoruser of operation1 from operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.user1, [self.collaboratoruser.id]) is False
            # collaboratoruser of operation1 has no right to remove user1 (not a member of operation1) from operation1
            assert self.fm.delete_bulk_permission(operation1.id, self.collaboratoruser, [self.user1.id]) is False

    def test_delete_bulk_permission_for_admin_members(self):
        # creator is the one who creates the operation
        # admin is a role to add users.
        # the creator has also this role. But there could be more admins
        # admins have the right to remove themselves
        with self.app.test_client():
            flight_path, operation = self._create_operation(flight_path="saturn")
            assert operation.path == flight_path
            self.fm.add_bulk_permission(operation.id, self.user, [self.adminuser.id], "admin")
            assert self.fm.is_admin(self.adminuser.id, operation.id) is True
            assert self.fm.delete_bulk_permission(operation.id, self.user, [self.user.id]) is False
            assert self.fm.delete_bulk_permission(operation.id, self.adminuser, [self.adminuser.id]) == {
                operation.id: [self.adminuser.id]}

    def test_group_permissions(self):
        with self.app.test_client():
            flight_path_oslo, operation_oslo = self._create_operation(flight_path="flightoslo", category="oslo")

            flight_path_no1, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            assert self.fm.is_member(self.collaboratoruser.id, operation_no_1.id) is False
            flight_path_group, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            self.fm.add_bulk_permission(operation_group.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_member(self.collaboratoruser.id, operation_no_1.id) is True
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation_no_1.id)
            # check that not other categories get changed
            assert self.fm.is_member(self.collaboratoruser.id, operation_oslo.id) is False
            self.fm.modify_bulk_permission(operation_group.id, self.user, [self.collaboratoruser.id], "viewer")
            assert self.fm.is_viewer(self.collaboratoruser.id, operation_no_1.id)
            # now create a new OP with the category bergen and see if our collaborator user has viewer role
            flight_path_no2, operation_no_2 = self._create_operation(flight_path="flightno2", category="bergen")
            assert self.fm.is_viewer(self.collaboratoruser.id, operation_no_2.id)
            # give the user admin role
            self.fm.modify_bulk_permission(operation_group.id, self.user, [self.collaboratoruser.id], "admin")
            assert self.fm.is_admin(self.collaboratoruser.id, operation_no_2.id)
            assert self.fm.is_admin(self.collaboratoruser.id, operation_no_1.id)
            # remove the user
            self.fm.delete_bulk_permission(operation_group.id, self.user, [self.collaboratoruser.id])
            assert self.fm.is_member(self.collaboratoruser.id, operation_group.id) is False

    def test_group_permissions_only_fan_out_to_administered_operations(self):
        with self.app.test_client():
            # anotheruser is the victim, self.user the attacker who creates a Group operation for that category
            _, operation_victim = self._create_operation(flight_path="victimop", user=self.anotheruser,
                                                         category="bergen")
            _, operation_own = self._create_operation(flight_path="ownop", category="bergen")
            _, operation_admin = self._create_operation(flight_path="adminop", user=self.op2user, category="bergen")
            self.fm.add_bulk_permission(operation_admin.id, self.op2user, [self.user.id], "admin")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")

            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_viewer(self.vieweruser.id, operation_own.id)
            assert self.fm.is_viewer(self.vieweruser.id, operation_admin.id)
            assert self.fm.is_member(self.vieweruser.id, operation_victim.id) is False
            # the attacker can't add themselves to an operation of the category through the Group operation
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.user.id], "admin")
            assert self.fm.is_member(self.user.id, operation_victim.id) is False

            # the victim joins the Group operation, the attacker must not strip or downgrade the victim elsewhere
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.anotheruser.id], "collaborator")
            assert self.fm.modify_bulk_permission(operation_group.id, self.user, [self.anotheruser.id], "viewer")
            assert self.fm.is_creator(self.anotheruser.id, operation_victim.id)
            assert self.fm.delete_bulk_permission(operation_group.id, self.user, [self.anotheruser.id])
            assert self.fm.is_creator(self.anotheruser.id, operation_victim.id)

            # the creator of an administered operation keeps the creator role
            self.fm.add_bulk_permission(operation_group.id, self.user, [self.op2user.id], "collaborator")
            assert self.fm.modify_bulk_permission(operation_group.id, self.user, [self.op2user.id], "viewer")
            assert self.fm.is_creator(self.op2user.id, operation_admin.id)
            assert self.fm.delete_bulk_permission(operation_group.id, self.user, [self.op2user.id])
            assert self.fm.is_creator(self.op2user.id, operation_admin.id)

    def test_group_permissions_fan_out_all_users(self):
        with self.app.test_client():
            _, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            self.fm.add_bulk_permission(operation_no_1.id, self.user, [self.vieweruser.id], "viewer")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            u_ids = [self.vieweruser.id, self.collaboratoruser.id, self.adminuser.id]
            assert self.fm.add_bulk_permission(operation_group.id, self.user, u_ids, "collaborator")
            # every user gets added, not only the last one of the list
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation_no_1.id)
            assert self.fm.is_collaborator(self.adminuser.id, operation_no_1.id)
            # an existing permission is kept and not duplicated
            assert self.fm.is_viewer(self.vieweruser.id, operation_no_1.id)
            assert Permission.query.filter_by(u_id=self.vieweruser.id, op_id=operation_no_1.id).count() == 1

    @pytest.mark.parametrize("access_level", ["creator", "owner", "", None])
    def test_bulk_permission_rejects_invalid_access_level(self, access_level):
        with self.app.test_client():
            _, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.vieweruser.id],
                                               access_level) is False
            assert self.fm.is_member(self.vieweruser.id, operation_no_1.id) is False
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.modify_bulk_permission(operation_group.id, self.user, [self.vieweruser.id],
                                                  access_level) is False
            assert self.fm.is_viewer(self.vieweruser.id, operation_no_1.id)
            assert self.fm.is_viewer(self.vieweruser.id, operation_group.id)

    def test_permission_is_unique_per_user_and_operation(self):
        with self.app.test_client():
            _, operation = self._create_operation(flight_path="flightno1")
            db.session.add(Permission(self.user.id, operation.id, "viewer"))
            with pytest.raises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_group_permissions_only_imported_for_group_creator(self):
        with self.app.test_client():
            # self.user is the attacker, creates defaultGroup and adds the victims as viewer and as admin
            _, operation_group = self._create_operation(flight_path="defaultGroup")
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.anotheruser.id], "viewer")
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.adminuser.id], "admin")
            for victim in (self.anotheruser, self.adminuser):
                _, operation_victim = self._create_operation(flight_path=f"victimop{victim.id}", user=victim)
                assert self.fm.is_creator(victim.id, operation_victim.id)
                assert self.fm.is_member(self.user.id, operation_victim.id) is False
                assert self.fm.is_member(self.vieweruser.id, operation_victim.id) is False

            # the creator of the Group operation gets its members on a new operation
            _, operation_own = self._create_operation(flight_path="ownop")
            assert self.fm.is_viewer(self.anotheruser.id, operation_own.id)
            assert self.fm.is_admin(self.adminuser.id, operation_own.id)

            # a member can still import the Group operation explicitly
            _, operation_admin = self._create_operation(flight_path="adminop", user=self.adminuser)
            success, _, _ = self.fm.import_permissions(operation_group.id, operation_admin.id, self.adminuser.id)
            assert success
            assert self.fm.is_admin(self.user.id, operation_admin.id)
            assert self.fm.is_creator(self.adminuser.id, operation_admin.id)

    def test_archived_group_operation_is_not_used_for_memberships(self):
        with self.app.test_client():
            _, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            assert self.fm.add_bulk_permission(operation_no_1.id, self.user, [self.vieweruser.id], "viewer")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            assert self.fm.update_operation(operation_group.id, "active", "False", self.user)

            # its members are changed, those of the operations of its category not
            assert self.fm.add_bulk_permission(operation_group.id, self.user,
                                               [self.collaboratoruser.id, self.vieweruser.id], "collaborator") == {
                operation_group.id: [self.collaboratoruser.id, self.vieweruser.id]}
            assert self.fm.is_member(self.collaboratoruser.id, operation_no_1.id) is False
            assert self.fm.modify_bulk_permission(operation_group.id, self.user, [self.vieweruser.id], "admin") == {
                operation_group.id: [self.vieweruser.id]}
            assert self.fm.is_viewer(self.vieweruser.id, operation_no_1.id)
            assert self.fm.delete_bulk_permission(operation_group.id, self.user, [self.vieweruser.id]) == {
                operation_group.id: [self.vieweruser.id]}
            assert self.fm.is_viewer(self.vieweruser.id, operation_no_1.id)

            # a new operation of the category doesn't get its members, they can't be cloned from it
            _, operation_no_2 = self._create_operation(flight_path="flightno2", category="bergen")
            assert self.fm.is_member(self.collaboratoruser.id, operation_no_2.id) is False
            success, users, message = self.fm.import_permissions(operation_group.id, operation_no_2.id, self.user.id)
            assert (success, users) == (False, None)
            assert "archived" in message
            assert self.fm.is_member(self.collaboratoruser.id, operation_no_2.id) is False

    def test_unarchived_group_operation_updates_the_operations_of_its_creator(self):
        with self.app.test_client():
            _, operation_own = self._create_operation(flight_path="ownop", category="bergen")
            _, operation_other = self._create_operation(flight_path="otherop", user=self.op2user, category="bergen")
            assert self.fm.add_bulk_permission(operation_other.id, self.op2user, [self.user.id], "admin")
            _, operation_oslo = self._create_operation(flight_path="osloop", category="oslo")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            assert self.fm.update_operation(operation_group.id, "active", "False", self.user)
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.adminuser.id], "admin")
            assert self.fm.is_member(self.vieweruser.id, operation_own.id) is False

            # also when an admin of the Group operation unarchives it, the operations of its creator get updated
            assert self.fm.update_operation(operation_group.id, "active", "True", self.adminuser)
            assert self.fm.is_viewer(self.vieweruser.id, operation_own.id)
            assert self.fm.is_admin(self.adminuser.id, operation_own.id)
            assert self.fm.is_creator(self.user.id, operation_own.id)
            # not those of other creators or of other categories
            assert self.fm.is_member(self.vieweruser.id, operation_other.id) is False
            assert self.fm.is_member(self.vieweruser.id, operation_oslo.id) is False

            # and it is used again for the memberships of the category
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.collaboratoruser.id], "viewer")
            assert self.fm.is_viewer(self.collaboratoruser.id, operation_own.id)

    def test_creator_permission_can_not_be_changed_by_admin(self):
        with self.app.test_client():
            for flight_path in ("flightno1", "bergenGroup"):
                _, operation = self._create_operation(flight_path=flight_path, category="bergen")
                assert self.fm.add_bulk_permission(operation.id, self.user, [self.adminuser.id], "admin")
                assert self.fm.modify_bulk_permission(operation.id, self.adminuser, [self.user.id],
                                                      "viewer") is False
                assert self.fm.modify_bulk_permission(operation.id, self.user, [self.user.id], "admin") is False
                assert self.fm.delete_bulk_permission(operation.id, self.adminuser,
                                                      [self.user.id, self.vieweruser.id]) is False
                assert self.fm.delete_bulk_permission(operation.id, self.adminuser, [self.user.id]) is False
                assert self.fm.is_creator(self.user.id, operation.id)
                assert self.fm.fetch_operation_creator(operation.id, self.user.id) == self.user.username

    def test_leaving_group_leaves_all_operations_of_category(self):
        with self.app.test_client():
            _, operation_managed = self._create_operation(flight_path="managedop", user=self.op2user,
                                                          category="bergen")
            _, operation_viewed = self._create_operation(flight_path="viewedop", user=self.op2user,
                                                         category="bergen")
            _, operation_own = self._create_operation(flight_path="ownop", user=self.vieweruser, category="bergen")
            assert self.fm.add_bulk_permission(operation_managed.id, self.op2user, [self.vieweruser.id], "admin")
            assert self.fm.add_bulk_permission(operation_viewed.id, self.op2user, [self.vieweruser.id], "viewer")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            assert self.fm.add_bulk_permission(operation_group.id, self.user, [self.vieweruser.id], "viewer")

            assert self.fm.delete_bulk_permission(operation_group.id, self.vieweruser, [self.vieweruser.id])
            assert self.fm.is_member(self.vieweruser.id, operation_group.id) is False
            assert self.fm.is_member(self.vieweruser.id, operation_managed.id) is False
            assert self.fm.is_member(self.vieweruser.id, operation_viewed.id) is False
            # the creator role is kept
            assert self.fm.is_creator(self.vieweruser.id, operation_own.id)

    def test_add_bulk_permission_with_repeated_user_ids(self):
        with self.app.test_client():
            _, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            assert self.fm.add_bulk_permission(operation_group.id, self.user,
                                               [self.vieweruser.id, self.adminuser.id, self.vieweruser.id], "viewer")
            for operation in (operation_group, operation_no_1):
                assert Permission.query.filter_by(u_id=self.vieweruser.id, op_id=operation.id).count() == 1
                assert self.fm.is_viewer(self.adminuser.id, operation.id)

    def test_bulk_permission_returns_changed_users_per_operation(self):
        with self.app.test_client():
            _, operation_no_1 = self._create_operation(flight_path="flightno1", category="bergen")
            _, operation_other = self._create_operation(flight_path="otherop", user=self.op2user, category="bergen")
            _, operation_group = self._create_operation(flight_path="bergenGroup", category="bergen")
            self.fm.add_bulk_permission(operation_no_1.id, self.user, [self.vieweruser.id], "viewer")
            u_ids = [self.vieweruser.id, self.adminuser.id]
            # the operation not managed by self.user and the existing permission are not reported
            assert self.fm.add_bulk_permission(operation_group.id, self.user, u_ids, "viewer") == {
                operation_group.id: u_ids, operation_no_1.id: [self.adminuser.id]}
            assert self.fm.add_bulk_permission(operation_group.id, self.user, u_ids, "viewer") == {
                operation_group.id: []}
            modified = self.fm.modify_bulk_permission(operation_group.id, self.user, u_ids, "collaborator")
            assert {op_id: sorted(ids) for op_id, ids in modified.items()} == {
                operation_group.id: sorted(u_ids), operation_no_1.id: sorted(u_ids)}
            deleted = self.fm.delete_bulk_permission(operation_group.id, self.user, u_ids)
            assert {op_id: sorted(ids) for op_id, ids in deleted.items()} == {
                operation_group.id: sorted(u_ids), operation_no_1.id: sorted(u_ids)}
            assert self.fm.is_member(self.adminuser.id, operation_other.id) is False

    def test_existing_operation_renaming_to_a_group(self):
        with self.app.test_client():
            _, operation_b1 = self._create_operation(flight_path="flightb1", category="morning")
            self.fm.add_bulk_permission(operation_b1.id, self.user, [self.collaboratoruser.id], "collaborator")
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation_b1.id)

            # an operation where nothing can be changed on a rename
            _, operation_b2 = self._create_operation(flight_path="flightb2", category="morning", user=self.vieweruser)

            _, operation_b3 = self._create_operation(flight_path="flightb3", category="morning")
            self.fm.add_bulk_permission(operation_b3.id, self.user, [self.collaboratoruser.id], "collaborator")
            self.fm.add_bulk_permission(operation_b3.id, self.user, [self.vieweruser.id], "viewer")
            assert self.fm.is_viewer(self.vieweruser.id, operation_b3.id)
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation_b3.id)
            self.fm.update_operation(operation_b3.id, 'path', 'morningGroup', self.user)

            assert self.fm.is_member(self.vieweruser.id, operation_b1.id)
            assert self.fm.is_viewer(self.vieweruser.id, operation_b1.id)

            # the current user has no role (admin or collobarator role) in the operation_b2 to change users
            assert self.fm.is_member(self.collaboratoruser.id, operation_b2.id) is False
            assert self.fm.is_collaborator(self.collaboratoruser.id, operation_b2.id) is False

    def test_renaming_to_a_group_fans_out_like_bulk_permissions(self):
        with self.app.test_client():
            # the category is the path with the postfix stripped from the end, "aGroupbGroup" -> "aGroupb"
            _, operation_a = self._create_operation(flight_path="flighta", category="a")
            _, operation_ab = self._create_operation(flight_path="flightab", category="aGroupb")
            # another Group operation of the same category is not a member operation
            _, operation_other_group = self._create_operation(flight_path="otherGroup", category="aGroupb")
            _, operation_not_managed = self._create_operation(flight_path="flightop2", user=self.op2user,
                                                              category="aGroupb")
            _, operation = self._create_operation(flight_path="flightgroup", category="aGroupb")
            assert self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")

            assert self.fm.update_operation(operation.id, 'path', 'aGroupbGroup', self.user)
            assert self.fm.is_viewer(self.vieweruser.id, operation_ab.id)
            assert self.fm.is_member(self.vieweruser.id, operation_a.id) is False
            assert self.fm.is_member(self.vieweruser.id, operation_other_group.id) is False
            assert self.fm.is_member(self.vieweruser.id, operation_not_managed.id) is False

    def test_renaming_to_a_group_keeps_path_when_import_fails(self):
        with self.app.test_client():
            _, operation_b1 = self._create_operation(flight_path="flightb1", category="morning")
            _, operation = self._create_operation(flight_path="flightb2", category="morning")

            def failing_import(*args):
                db.session.rollback()
                return False, None, "Some error occurred! Could not import permissions. Please try again."

            with mock.patch.object(self.fm, "import_permissions", side_effect=failing_import) as import_permissions:
                assert self.fm.update_operation(operation.id, 'path', 'morningGroup', self.user)
            import_permissions.assert_called_once_with(operation.id, operation_b1.id, self.user.id)
            db.session.expire_all()
            assert db.session.get(Operation, operation.id).path == "morningGroup"
            assert get_operation_dir(self.fm.data_dir, "morningGroup").exists()

    def test_import_permissions_into_an_operation_without_creator(self):
        # its creator deleted the account and it had no admin then; an admin was added later, e.g. by the CLI
        with self.app.test_client():
            _, source = self._create_operation_with_users(flight_path="source")
            _, target = self._create_operation(flight_path="target", user=self.anotheruser)
            self.fm.add_bulk_permission(target.id, self.anotheruser, [self.user.id], "admin")
            Permission.query.filter_by(op_id=target.id, access_level="creator").delete()
            db.session.commit()
            success, _, _ = self.fm.import_permissions(source.id, target.id, self.user.id)
            assert success is True
            levels = {permission.u_id: permission.access_level
                      for permission in Permission.query.filter_by(op_id=target.id)}
            assert levels == {self.user.id: "admin", self.vieweruser.id: "viewer",
                              self.collaboratoruser.id: "collaborator"}

    def test_import_permission(self):
        with self.app.test_client():
            flight_path10, operation10 = self._create_operation(flight_path="operation10")
            flight_path11, operation11 = self._create_operation(flight_path="operation11")
            flight_path12, operation12 = self._create_operation(flight_path="operation12", user=self.anotheruser)
            flight_path13, operation13 = self._create_operation_with_users(flight_path="operation13")
            flight_path14, operation14 = self._create_operation_with_users(flight_path="operation14")
            flight_path15, operation15 = self._create_operation_with_opposite_permissions(flight_path="operation15")
            # equal permissions, nothing to do
            result = (False, None, 'Permissions are already given')
            assert self.fm.import_permissions(operation10.id, operation11.id, self.user.id) == result
            # no admin or creator rights
            result = (False, None, 'Not the creator or admin of this operation')
            assert self.fm.import_permissions(operation10.id, operation12.id, self.user.id) == result
            # not a member
            result = (False, None, 'Not a member of this operation')
            assert self.fm.import_permissions(operation12.id, operation10.id, self.user.id) == result
            # we add to op8 all users of op11
            result = (True, {'add_users': [self.vieweruser.id, self.collaboratoruser.id],
                             'delete_users': [],
                             'modify_users': []}, 'success')
            assert self.fm.import_permissions(operation13.id, operation10.id, self.user.id) == result
            # we remove all users from op8 which are not in op9
            result = (True, {'add_users': [],
                             'delete_users': [self.vieweruser.id, self.collaboratoruser.id],
                             'modify_users': []}, 'success')
            assert self.fm.import_permissions(operation11.id, operation10.id, self.user.id) == result
            # we modify access level
            result = (True, {'add_users': [],
                             'delete_users': [],
                             'modify_users': [self.vieweruser.id, self.collaboratoruser.id]}, 'success')
            assert self.fm.import_permissions(operation15.id, operation14.id, self.user.id) == result

    def _example_data(self):
        self.content1 = """\
<?xml version="1.0" encoding="utf-8"?>
  <FlightTrack>
    <Name>new flight track (1)</Name>
    <ListOfWaypoints>
      <Waypoint flightlevel="0.0" lat="55.15" location="B" lon="-23.74">
        <Comments>Takeoff</Comments>
      </Waypoint>
      <Waypoint flightlevel="350" lat="42.99" location="A" lon="-12.1">
        <Comments></Comments>
      </Waypoint>
      <Waypoint flightlevel="380.0" lat="52.785" location="Shannon" lon="-8.925">
        <Comments>Dive</Comments>
      </Waypoint>
      <Waypoint flightlevel="400.0" lat="48.08" location="EDMO" lon="11.28">
        <Comments></Comments>
      </Waypoint>
      <Waypoint flightlevel="0.0" lat="63.74" location="C" lon="1.73">
        <Comments>Landing</Comments>
      </Waypoint>
    </ListOfWaypoints>
  </FlightTrack>"""
        self.content2 = """\
<?xml version="1.0" encoding="utf-8"?>
  <FlightTrack>
    <Name>new flight track (1)</Name>
    <ListOfWaypoints>
      <Waypoint flightlevel="0.0" lat="55.15" location="B" lon="-23.74">
        <Comments>Takeoff</Comments>
      </Waypoint>
      <Waypoint flightlevel="350" lat="42.99" location="A" lon="-12.1">
        <Comments></Comments>
      </Waypoint>
      </ListOfWaypoints>
  </FlightTrack>"""

    def _create_operation(self, flight_path="firstflight", user=None, content=XML_CONTENT_INIT, category="default"):
        if user is None:
            user = self.user
        self.fm.create_operation(flight_path, f"info about {flight_path}", user, content=content, category=category)
        operation = Operation.query.filter_by(path=flight_path).first()
        return flight_path, operation

    def _create_operation_with_users(self, flight_path="firstflight", user=None, content=XML_CONTENT_INIT):
        if user is None:
            user = self.user
        self.fm.create_operation(flight_path, f"info about {flight_path}", user, content=content)
        operation = Operation.query.filter_by(path=flight_path).first()
        self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "viewer")
        self.fm.add_bulk_permission(operation.id, self.user, [self.collaboratoruser.id], "collaborator")
        return flight_path, operation

    def _create_operation_with_opposite_permissions(self, flight_path="firstflight",
                                                    user=None, content=XML_CONTENT_INIT):
        if user is None:
            user = self.user
        self.fm.create_operation(flight_path, f"info about {flight_path}", user, content=content)
        operation = Operation.query.filter_by(path=flight_path).first()
        self.fm.add_bulk_permission(operation.id, self.user, [self.vieweruser.id], "collaborator")
        self.fm.add_bulk_permission(operation.id, self.user, [self.collaboratoruser.id], "viewer")
        return flight_path, operation
