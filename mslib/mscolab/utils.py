# -*- coding: utf-8 -*-
"""

    mslib.mscolab._tests.utils
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Utility functions for mscolab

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
import logging
import os
import re
import secrets
import shutil
import stat
from pathlib import Path

# Operation names become directory names below OPERATIONS_DATA. The msui client
# applies the same rule before sending a new operation.
OPERATION_PATH_PATTERN = re.compile(r"[a-zA-Z0-9_-]+")

# URL namespace under which chat attachments are served by the chat blueprint.
# This is deliberately independent of the directory name configured as
# UPLOAD_FOLDER, which may be named arbitrarily.
ATTACHMENTS_URL_PREFIX = "uploads"


def get_recent_op_id(fm, user):
    operations = fm.list_operations(user)
    op_id = None
    if operations:
        op_id = operations[-1]["op_id"]
    return op_id


def get_session_id(sockets, u_id):
    s_id = None
    for ss in sockets:
        if ss["u_id"] == u_id:
            s_id = ss["s_id"]
    return s_id


def get_user_id(sockets, s_id):
    u_id = None
    for ss in sockets:
        if ss["s_id"] == s_id:
            u_id = ss["u_id"]
    return u_id


def get_message_dict(message):
    return {
        "id": message.id,
        "u_id": message.u_id,
        # None for a message of a deleted user
        "username": message.user.username if message.user is not None else None,
        "text": message.text,
        "message_type": message.message_type,
        "reply_id": message.reply_id,
        "replies": [],
        "time": message.created_at.isoformat()
    }


# Operation.path is a String(255), and file systems limit a directory name to 255 bytes
MAX_OPERATION_PATH_LENGTH = 255


def is_valid_operation_path(path):
    """True if path is usable as an operation name, i.e. as a single directory name"""
    return isinstance(path, str) and len(path) <= MAX_OPERATION_PATH_LENGTH \
        and OPERATION_PATH_PATTERN.fullmatch(path) is not None


def get_operation_dir(data_dir, path):
    """
    Return the directory of the operation named path below data_dir.

    Raises ValueError if that directory would not be a direct child of data_dir,
    e.g. for names like "", "." or ".." stored before names were validated.
    """
    # normalised lexically, so that symlinked operation directories keep working
    data_dir = Path(os.path.abspath(data_dir))
    operation_dir = Path(os.path.normpath(data_dir / path))
    if not path or operation_dir.parent != data_dir:
        raise ValueError(f"operation path {path!r} is outside of {data_dir}")
    return operation_dir


# git makes its object files read-only, which Windows refuses to delete
_READ_ONLY_BLOCKS_REMOVAL = os.name == "nt"


def _can_clear_read_only(path):
    """
    Whether a removal of path that failed may be retried after clearing its read-only flag

    git makes its object files read-only, which Windows refuses to delete; elsewhere the mode of a file doesn't
    matter for its removal. Never through a symlink: chmod would change the mode of its target.
    """
    return _READ_ONLY_BLOCKS_REMOVAL and not os.path.islink(path) and not os.access(path, os.W_OK)


def remove_file(path):
    """os.unlink, also for the read-only files of the git repositories of operations on Windows"""
    try:
        os.unlink(path)
    except PermissionError:
        if not _can_clear_read_only(path):
            raise
        os.chmod(path, stat.S_IWRITE)
        os.unlink(path)


def _clear_read_only(function, path, exc_info):
    """onerror of shutil.rmtree: git makes its object files read-only, which Windows refuses to delete"""
    if not _can_clear_read_only(path):
        raise exc_info[1]
    os.chmod(path, stat.S_IWRITE)
    function(path)


def remove_tree(directory):
    """shutil.rmtree, also for the read-only files of the git repositories of operations on Windows"""
    shutil.rmtree(directory, onerror=_clear_read_only)


def _remove_tree(directory, what, path):
    try:
        remove_tree(directory())
    except FileNotFoundError:
        pass
    except (ValueError, OSError) as ex:
        logging.error("can't remove the %s of the deleted operation %r: %s", what, path, ex)


def remove_operation_attachments(upload_folder, op_id, path):
    """Removes the chat attachments of the deleted operation op_id named path, below upload_folder"""
    _remove_tree(lambda: Path(upload_folder) / str(int(op_id)), "attachments", path)


def set_aside_operation_dir(data_dir, path):
    """
    Renames the directory of the operation named path, which is being deleted, to a name no operation can have;
    returns the new path, None if there is no directory

    Before the deletion is committed: a directory that can't be moved raises OSError and the deletion is to be
    rolled back, otherwise it would block the name for new operations. After the commit remove_operation_files
    removes it; restore_operation_dir puts it back if the commit fails.
    """
    operation_dir = get_operation_dir(data_dir, path)
    if not operation_dir.exists():
        return None
    aside = operation_dir.with_name(f".deleted-{path}-{secrets.token_hex(4)}")
    operation_dir.rename(aside)
    return aside


def restore_operation_dir(aside, data_dir, path):
    """Moves a directory of set_aside_operation_dir back, the deletion of its operation failed"""
    if aside is not None:
        aside.rename(get_operation_dir(data_dir, path))


def remove_operation_files(aside, upload_folder, op_id, path):
    """
    Removes the files of the deleted operation op_id named path: its directory, moved aside by
    set_aside_operation_dir, and its chat attachments below upload_folder
    """
    if aside is not None:
        _remove_tree(lambda: aside, "directory", path)
    remove_operation_attachments(upload_folder, op_id, path)
