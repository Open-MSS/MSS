# -*- coding: utf-8 -*-
"""

    tests._test_mscolab.test_utils
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    tests for mscolab/utils

    This file is part of MSS.

    :copyright: Copyright 2019 Shivashis Padhi
    :copyright: Copyright 2019-2026 by the MSS team, see AUTHORS.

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
import os
import stat
import pytest
import json

from mslib.mscolab.app import create_files
from mslib.mscolab.models import Operation, Message, MessageType, User
from mslib.mscolab.seed import add_user, get_user
from mslib.mscolab import utils
from mslib.mscolab.utils import (get_recent_op_id, get_session_id,
                                 get_message_dict,
                                 get_user_id, is_valid_operation_path,
                                 get_operation_dir, remove_file, remove_tree)
from mslib.mscolab.seed import XML_CONTENT_INIT

from flask import current_app


class Test_Utils:
    @pytest.fixture(autouse=True)
    def setup(self, mscolab_app, mscolab_managers):
        self.app = mscolab_app
        _, _, self.fm = mscolab_managers
        self.userdata = 'UV10@uv10', 'UV10', 'uv10', 'User UV'
        self.anotheruserdata = 'UV20@uv20', 'UV20', 'uv20', 'User UVs'
        with self.app.app_context():
            yield

    def test_get_recent_oid(self):
        assert add_user(self.userdata[0], self.userdata[1], self.userdata[2], self.userdata[3])
        assert add_user(self.anotheruserdata[0], self.anotheruserdata[1], self.anotheruserdata[2],
                        self.anotheruserdata[3])
        with self.app.test_client() as test_client:
            user = get_user(self.userdata[0])
            anotheruser = get_user(self.anotheruserdata[0])
            operation, token = self._create_operation(test_client, self.userdata)
            op_id = get_recent_op_id(self.fm, user)
            assert op_id == operation.id
            op_id = get_recent_op_id(self.fm, anotheruser)
            assert op_id is None

    def test_get_session_id(self):
        sockets = [{"u_id": 5, "s_id": 100}]
        assert get_session_id(sockets, 5) == 100

    def test_get_user_id(self):
        sockets = [{"u_id": 9, "s_id": 101}]
        assert get_user_id(sockets, 101) == 9

    def test_get_message_dict(self):
        message = Message(0, 0, "Moin")
        message.user = User(*self.userdata)
        message.created_at = datetime.datetime.now(tz=datetime.timezone.utc)
        result = get_message_dict(message)
        assert result["message_type"] == MessageType.TEXT

    def test_create_file(self):
        create_files()
        assert os.path.exists(current_app.config['OPERATIONS_DATA'])
        assert os.path.exists(current_app.config['UPLOAD_FOLDER'])

    def _create_operation(self, test_client, userdata=None, path="firstflight",
                          description="simple test", content=XML_CONTENT_INIT):
        if userdata is None:
            userdata = self.userdata
        response = test_client.post('/token', data={"email": userdata[0], "password": userdata[2]})
        data = json.loads(response.data.decode('utf-8'))
        token = data["token"]
        response = test_client.post('/create_operation', data={"token": token,
                                                               "path": path,
                                                               "description": description,
                                                               "content": content})
        assert response.status_code == 200
        assert response.data.decode('utf-8') == "True"
        operation = Operation.query.filter_by(path=path).first()
        return operation, token


@pytest.mark.parametrize("path", ["op", "Admin_Test", "flight-2024", "defaultGroup", "0"])
def test_is_valid_operation_path_accepts(path):
    assert is_valid_operation_path(path)


@pytest.mark.parametrize("path", ["", ".", "..", "a/b", "a\\b", "a b", "a.b", "C:x", "abc\n", "\u00e4", None, 1])
def test_is_valid_operation_path_rejects(path):
    assert not is_valid_operation_path(path)


def test_get_operation_dir(tmp_path):
    assert get_operation_dir(tmp_path, "op") == tmp_path / "op"
    assert get_operation_dir(str(tmp_path), "op") == tmp_path / "op"
    for path in ["", ".", "..", "../x", "a/b", "a/..", str(tmp_path.parent)]:
        with pytest.raises(ValueError):
            get_operation_dir(tmp_path, path)


def _symlink(link, target):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as ex:
        pytest.skip(f"can't create a symlink: {ex}")


def _read_only_file(path):
    path.write_text("x")
    path.chmod(stat.S_IREAD)
    return path


def _mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def windows_removal(monkeypatch):
    """os.unlink refuses read-only files, as on Windows"""
    monkeypatch.setattr(utils, "_READ_ONLY_BLOCKS_REMOVAL", True)
    if os.name == "nt":
        # the real os.unlink refuses them, and os.access can't leave links unfollowed there
        return
    real_unlink = os.unlink

    def unlink(path, *, dir_fd=None):
        if not os.access(path, os.W_OK, dir_fd=dir_fd, follow_symlinks=False):
            raise PermissionError(13, "read-only", path)
        real_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", unlink)


def test_remove_file_read_only_on_windows(tmp_path, windows_removal):
    path = _read_only_file(tmp_path / "object")
    remove_file(path)
    assert not path.exists()


def test_remove_file_dangling_link(tmp_path):
    link = tmp_path / "link"
    _symlink(link, tmp_path / "gone")
    remove_file(link)
    assert not os.path.lexists(link)


def test_read_only_never_cleared_through_a_link(tmp_path, monkeypatch):
    monkeypatch.setattr(utils, "_READ_ONLY_BLOCKS_REMOVAL", True)
    target = _read_only_file(tmp_path / "target")
    link = tmp_path / "link"
    _symlink(link, target)
    assert utils._can_clear_read_only(target)
    assert not utils._can_clear_read_only(link)


def test_read_only_not_cleared_elsewhere(tmp_path, monkeypatch):
    """on POSIX the mode of a file doesn't matter for its removal, a PermissionError has another cause"""
    monkeypatch.setattr(utils, "_READ_ONLY_BLOCKS_REMOVAL", False)
    path = _read_only_file(tmp_path / "object")
    mode = _mode(path)

    def unlink(path, *, dir_fd=None):
        raise PermissionError(1, "not permitted", path)

    monkeypatch.setattr(os, "unlink", unlink)
    with pytest.raises(PermissionError):
        remove_file(path)
    assert _mode(path) == mode


def test_remove_tree_with_read_only_files_and_links(tmp_path, windows_removal):
    outside = _read_only_file(tmp_path / "outside")
    mode = _mode(outside)
    tree = tmp_path / "tree"
    (tree / "objects").mkdir(parents=True)
    _read_only_file(tree / "objects" / "ab")
    _symlink(tree / "link", outside)
    _symlink(tree / "dangling", tmp_path / "gone")
    remove_tree(tree)
    assert not tree.exists()
    assert _mode(outside) == mode  # 0o400 on POSIX, 0o444 on Windows
