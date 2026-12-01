# -*- coding: utf-8 -*-
"""

    mslib.mscolab.file_manager.py
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    Code to handle file I/O in mscolab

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
import shutil
import sys
import secrets
import time
import datetime
import difflib
import logging
import git
import threading
import mimetypes
from pathlib import Path, PurePosixPath, PureWindowsPath
from flask import current_app
from werkzeug.utils import secure_filename
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from mslib.utils.verify_waypoint_data import verify_waypoint_data
from mslib.mscolab.models import db, Operation, Permission, User, Change, fits_column
from mslib.mscolab.utils import ATTACHMENTS_URL_PREFIX, is_valid_operation_path, get_operation_dir, \
    remove_operation_files, restore_operation_dir, set_aside_operation_dir
from mslib.mscolab.api.attachments import file_extension, normalized_extensions

# "creator" is assigned only by create_operation
ASSIGNABLE_ACCESS_LEVELS = ("admin", "collaborator", "viewer")
# may change the flight track and its versions
WRITE_ACCESS_LEVELS = ("creator", "admin", "collaborator")
# the attributes of an operation update_operation changes; last_used only as a datetime, set by the server itself
UPDATABLE_OPERATION_ATTRIBUTES = ("path", "description", "category", "active", "last_used")


def stored_upload_path(file_path, upload_folder):
    """
    The path of an uploaded file relative to UPLOAD_FOLDER, as stored in the database: with forward slashes also on
    Windows, where send_from_directory refuses a backslash
    """
    return file_path.relative_to(upload_folder).as_posix()


def profile_image_url_path(profile_image_path):
    """
    The stored path of a profile image below UPLOAD_FOLDER with forward slashes

    Servers on Windows stored it with backslashes (e.g. profile\\1-....png) before 12.0.0; send_from_directory
    refuses those there, so the profile image was never shown. The file name is a secure_filename, a backslash
    can only be a separator.
    """
    return profile_image_path.replace("\\", "/")


class FileManager:
    """Class with handler functions for file related functionalities"""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.operation_dict_lock = threading.Lock()
        self.operation_locks = {}

    def _get_operation_lock(self, op_id):
        with self.operation_dict_lock:
            try:
                return self.operation_locks[op_id]
            except KeyError:
                self.operation_locks[op_id] = threading.Lock()
                return self.operation_locks[op_id]

    def create_operation(self, path, description, user, last_used=None, content=None, category="default", active=True):
        """
        Creates a new operation in the mscolab system.

        :param path: The path of the operation.
        :param description: The description of the operation.
        :param user: The user object creating the operation.
        :param last_used: The last used datetime of the operation. Default is None.
        :param content: The content of the operation. Default is None.
        :param category: The category of the operation. Default is 'default'.
        :param active: The activity status of the operation. Default is True.
        :return: True if the operation is created successfully, False otherwise.
        """
        if content is None:
            return False
        if content is not None and not verify_waypoint_data(content):
            return False
        # set codes on these later
        if not is_valid_operation_path(path):
            logging.debug("malicious request: %s", user)
            return False
        if not all(fits_column(column, value) for column, value in (
                (Operation.path, path), (Operation.description, description), (Operation.category, category))):
            return False
        proj_available = Operation.query.filter_by(path=path).first()
        if proj_available is not None:
            return False
        operation_dir = get_operation_dir(self.data_dir, path)
        if operation_dir.exists():
            # never take over a directory which does not belong to an operation, e.g. a nested UPLOAD_FOLDER
            logging.error("refusing to create operation %s, %s already exists", path, operation_dir)
            return False
        if last_used is None:
            last_used = datetime.datetime.now(tz=datetime.timezone.utc)
        operation = Operation(path, description, last_used, category, active=active)
        db.session.add(operation)
        db.session.flush()
        operation_id = operation.id

        op_lock = self._get_operation_lock(operation_id)
        with op_lock:
            # this is the only insertion with "creator" access_level
            perm = Permission(user.id, operation_id, "creator")
            db.session.add(perm)
            db.session.commit()
            # here we can import the permissions from Group file
            if not path.endswith(current_app.config['GROUP_POSTFIX']):
                import_op = Operation.query.filter_by(path=f"{category}{current_app.config['GROUP_POSTFIX']}").first()
                # only for the creator of the Group operation, admin can be granted by others without consent;
                # an archived Group operation is not used
                if import_op is not None and import_op.active and self.is_creator(user.id, import_op.id):
                    self.import_permissions(import_op.id, operation_id, user.id)
            operation_dir.mkdir(parents=True, exist_ok=True)

            operation_file_path = operation_dir / 'main.ftml'
            operation_file_path.write_text(content, encoding='utf-8')

            # Initialize git repository
            with git.Repo.init(operation_dir) as gr:
                gr.git.clear_cache()
                gr.index.add(['main.ftml'])
                gr.index.commit("initial commit")
            return True

    def get_operation_details(self, op_id, user):
        """
        op_id: operation id
        user: authenticated user
        """
        if self.is_member(user.id, op_id):
            operation = Operation.query.filter_by(id=op_id).first()
            op = {
                "id": operation.id,
                "path": operation.path,
                "description": operation.description
            }
            return op
        return False

    def list_operations(self, user, skip_archived=False):
        """
        user: logged in user
        skip_archived: filter by active operations
        """
        operations = []
        permissions = Permission.query.filter_by(u_id=user.id).all()
        for permission in permissions:
            operation = Operation.query.filter_by(id=permission.op_id).first()
            if operation is not None and (operation.active or not skip_archived):
                operations.append({
                    "op_id": permission.op_id,
                    "access_level": permission.access_level,
                    "path": operation.path,
                    "description": operation.description,
                    "category": operation.category,
                    "active": operation.active
                })
        return operations

    def is_member(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        # return true only if the user is a member
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        return True

    def is_admin(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        # return true only if the user is admin
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        elif perm.access_level != "admin":
            return False
        return True

    def is_creator(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        # return true only if the user is creator
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        elif perm.access_level != "creator":
            return False
        return True

    def is_collaborator(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        # return true only if the user is collaborator
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        elif perm.access_level != "collaborator":
            return False
        return True

    def is_viewer(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        # return true only if the user is viewer
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        elif perm.access_level != "viewer":
            return False
        return True

    def auth_type(self, u_id, op_id):
        """
        op_id: operation id
        u_id: user-id
        """
        perm = Permission.query.filter_by(u_id=u_id, op_id=op_id).first()
        if perm is None:
            return False
        return perm.access_level

    def is_archived(self, op_id):
        """
        op_id: operation id

        An archived operation is read-only: its flight track, its versions and its chat can't be changed
        until an admin or the creator unarchives it. An operation that doesn't exist counts as archived,
        so nothing can be written to it either.
        """
        operation = Operation.query.filter_by(id=op_id).first()
        return operation is None or not operation.active

    def may_write(self, u_id, op_id):
        """
        u_id: user id
        op_id: operation id

        Whether the user may change the flight track, the versions and the chat of the operation: the creator,
        admins and collaborators may, while the operation is not archived. Every write path checks this.
        """
        return self.auth_type(u_id, op_id) in WRITE_ACCESS_LEVELS and not self.is_archived(op_id)

    def delete_user(self, user):
        """
        Deletes user; its operations go to an admin or are deleted without other members, its messages and changes
        stay, see User.prepare_deletion

        Returns the hand-overs of User.prepare_deletion and the ids of the deleted operations, for the socket events.
        The files go only after the commit: if it fails, the user keeps them.
        """
        profile_image_path = user.profile_image_path
        handovers, deleted_operations = user.prepare_deletion()
        db.session.delete(user)
        set_aside = []
        try:
            for op_id, path in deleted_operations:
                set_aside.append((op_id, path, set_aside_operation_dir(self.data_dir, path)))
            db.session.commit()
        except Exception:
            # e.g. a directory that can't be moved: it would block the name of the operation
            db.session.rollback()
            for _, path, aside in set_aside:
                restore_operation_dir(aside, self.data_dir, path)
            raise
        if profile_image_path:
            self.delete_user_profile_image(profile_image_path)
        for op_id, path, aside in set_aside:
            remove_operation_files(aside, current_app.config['UPLOAD_FOLDER'], op_id, path)
        return handovers, [op_id for op_id, _ in deleted_operations]

    def modify_user(self, user, attribute=None, value=None, action=None):
        if action == "create":
            user_query = User.query.filter_by(emailid=str(user.emailid)).first()
            if user_query is None:
                db.session.add(user)
                db.session.commit()
            else:
                return False
        elif action == "delete":
            user_query = User.query.filter_by(id=user.id).first()
            if user_query is not None:
                self.delete_user(user)
            user_query = User.query.filter_by(id=user.id).first()
            # on delete we return successful deleted
            if user_query is None:
                return True
        # This is the default, when we not have a special action
        user_query = User.query.filter_by(id=user.id).first()
        if user_query is None:
            return False
        if None not in (attribute, value):
            if attribute == "emailid":
                user_query = User.query.filter_by(emailid=str(value)).first()
                if user_query is not None:
                    return False
            setattr(user, attribute, value)
            db.session.commit()
        return True

    def delete_user_profile_image(self, image_to_be_deleted):
        """
        This function is called when deleting account or updating the profile picture
        """
        relative_path = profile_image_url_path(image_to_be_deleted)
        parts = PurePosixPath(relative_path).parts
        # the path comes from the database: checked by its parts, not resolved, so a directory below UPLOAD_FOLDER may
        # be a symlink (e.g. to another volume), and an image that is a symlink is removed itself, not its target.
        # An image is a file in a directory below UPLOAD_FOLDER (e.g. profile/<name>), never a directory of it:
        # "profile" or "profile/." would remove the link of a symlinked profile directory
        if (PurePosixPath(relative_path).is_absolute() or PureWindowsPath(relative_path).anchor
                or ".." in parts or len(parts) < 2):
            logging.error(f"Not deleting the profile image {image_to_be_deleted}, it is no file below UPLOAD_FOLDER")
            return
        full_image_path = Path(current_app.config['UPLOAD_FOLDER'], *parts)

        # Check if the file exists and delete it; a link to a directory is kept
        if full_image_path.is_file() or (full_image_path.is_symlink() and not full_image_path.is_dir()):
            try:
                full_image_path.unlink()  # Delete the file
                logging.debug(f"Successfully deleted image: {image_to_be_deleted}")
            except OSError as e:
                logging.error(f"Failed to delete image {image_to_be_deleted}: {e}")
        else:
            logging.debug(f"Image file not found or is not a file: {image_to_be_deleted}")

    def upload_file(self, file, subfolder=None, identifier=None, include_prefix=False):
        """
        Generic function to save files securely in any specified directory with unique filename
        and return the relative file path.
        """
        upload_folder = current_app.config['UPLOAD_FOLDER']
        if sys.platform.startswith('win'):
            upload_folder = upload_folder.replace('\\', '/')

        subfolder_path = Path(upload_folder) / (str(subfolder) if subfolder else "")
        subfolder_path.mkdir(parents=True, exist_ok=True)

        # Creating unique and secure filename
        # a name without an extension is allowed, it gets the extension .unknown
        file_name = file.filename.rsplit('.', 1)[0]
        extension = file_extension(file.filename)
        if extension in normalized_extensions(current_app.config['MSCOLAB_ATTACHMENT_EXTENSIONS']):
            # e.g. .ftml or .gpx, which mimetypes doesn't know, and independent of the MIME types of the host
            file_ext = f".{extension}"
        else:
            mime_type, _ = mimetypes.guess_type(file.filename)
            file_ext = mimetypes.guess_extension(mime_type) if mime_type else '.unknown'
        token = secrets.token_urlsafe()
        timestamp = time.strftime("%Y%m%dT%H%M%S")

        if identifier:
            file_name = f'{identifier}-{timestamp}-{token}{file_ext}'
        else:
            file_name = f'{file_name}-{timestamp}-{token}{file_ext}'
        file_name = secure_filename(file_name)

        # Saving the file
        file_path = subfolder_path / file_name
        with file_path.open(mode="wb") as f:
            file.save(f)

        # Relative File path
        if include_prefix:
            # URL path (not a filesystem path) below which the chat blueprint serves
            # attachments. It must not depend on the name of the UPLOAD_FOLDER
            # directory, which is configurable, and always uses forward slashes.
            static_file_path = str(PurePosixPath(ATTACHMENTS_URL_PREFIX, str(subfolder), file_name))
        else:
            static_file_path = stored_upload_path(file_path, Path(upload_folder))

        logging.debug(f'Relative Path: {static_file_path}')
        return static_file_path

    def save_user_profile_image(self, user_id, image_file):
        """
        Save the user's profile image path to the database.
        """
        relative_file_path = self.upload_file(image_file, subfolder='profile', identifier=user_id)

        user = db.session.get(User, user_id)
        if user:
            if user.profile_image_path:
                # Delete the previous image
                self.delete_user_profile_image(user.profile_image_path)
            user.profile_image_path = relative_file_path
            db.session.commit()
            return True, "Image uploaded successfully"
        else:
            return False, "User not found"

    def get_user_profile_image(self, user_id, op_id, requesting_user_id):
        """
        Fetches and verifies the profile image of a user based on specific conditions.

        Users may see their own profile image, and the profile images of the other members of
        an operation op_id they are a member of.
        """
        try:
            user_id, requesting_user_id = int(user_id), int(requesting_user_id)
            op_id = None if op_id is None else int(op_id)
        except (TypeError, ValueError):
            return False, "Profile image not shown"
        if user_id != requesting_user_id and (
                op_id is None or not self.is_member(requesting_user_id, op_id) or not self.is_member(user_id, op_id)):
            return False, "Profile image not shown"
        user = db.session.get(User, user_id)
        if user:
            if user.profile_image_path:
                return True, profile_image_url_path(user.profile_image_path)
            return False, "Profile image not found"
        else:
            return False, "User not found"

    def update_operation(self, op_id, attribute, value, user):
        """
        op_id: operation id
        attribute: attribute to be changed, one of UPDATABLE_OPERATION_ATTRIBUTES
        user: logged in user
        """
        if attribute not in UPDATABLE_OPERATION_ATTRIBUTES or \
                (attribute == "last_used" and not isinstance(value, datetime.datetime)):
            # e.g. id or a relationship, sent to the route update_operation
            logging.warning("refusing to change %r of operation %s", attribute, op_id)
            return False
        if not self.is_admin(user.id, op_id) and not self.is_creator(user.id, op_id):
            return False
        operation = Operation.query.filter_by(id=op_id).first()
        if attribute in ("path", "description", "category") and not fits_column(getattr(Operation, attribute), value):
            return False
        if attribute == "path":
            if not is_valid_operation_path(value):
                logging.debug("malicious request: %s", user)
                return False
            try:
                new_path = get_operation_dir(self.data_dir, value)
                old_path = get_operation_dir(self.data_dir, operation.path)
            except ValueError as ex:
                logging.error("refusing to rename operation %s: %s", op_id, ex)
                return False

            if new_path.exists():
                return False

            new_path.mkdir(parents=True, exist_ok=True)

            try:
                old_path.rename(new_path)
            except OSError:
                shutil.move(str(old_path), str(new_path))
        elif attribute == "active":
            if isinstance(value, str):
                value = value.upper() == "TRUE"
        unarchived = attribute == "active" and value and not operation.active
        setattr(operation, attribute, value)
        db.session.commit()
        if attribute == "path":
            # renamed to a Group operation, its members get added to the operations of that category
            # the user manages
            for ops in self._group_member_operations(operation, user):
                self.import_permissions(op_id, ops.id, user.id)
        elif unarchived:
            self._import_unarchived_group_operation(operation)
        return True

    def _import_unarchived_group_operation(self, operation):
        """
        An archived Group operation is not used for the members of its category. Once unarchived, its members
        are imported into the operations of its category its creator created, as for a new operation.
        """
        if not self._is_group_operation(operation):
            return
        creator = Permission.query.filter_by(op_id=operation.id, access_level="creator").first()
        if creator is None:
            return
        category_operations = Operation.query \
            .join(Permission, Permission.op_id == Operation.id) \
            .filter(Operation.category == self._group_category(operation), Operation.id != operation.id,
                    Permission.u_id == creator.u_id, Permission.access_level == "creator").all()
        for ops in category_operations:
            if not self._is_group_operation(ops):
                self.import_permissions(operation.id, ops.id, creator.u_id)

    def delete_operation(self, op_id, user):
        """
        op_id: operation id
        user: logged in user
        """
        if not self.is_creator(user.id, op_id):
            return False
        operation = Operation.query.filter_by(id=op_id).first()
        try:
            aside = set_aside_operation_dir(self.data_dir, operation.path)
        except (ValueError, OSError) as ex:
            logging.error("refusing to delete operation %s: %s", op_id, ex)
            return False
        path = Operation.delete_with_dependent_rows(op_id)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            restore_operation_dir(aside, self.data_dir, path)
            raise
        remove_operation_files(aside, current_app.config['UPLOAD_FOLDER'], op_id, path)
        return True

    def get_authorized_users(self, op_id):
        """
        op_id: operation-id
        """
        permissions = Permission.query.filter_by(op_id=op_id).all()
        users = []
        for permission in permissions:
            user = User.query.filter_by(id=permission.u_id).first()
            users.append({"username": user.username, "access_level": permission.access_level,
                          "id": permission.u_id})
        return users

    def save_file(self, op_id, content, user, version_name=None, comment=""):
        """
        op_id: operation-id,
        content: content of the file to be saved
        # ToDo save change in schema

        Returns True if the flight track was saved, None if content is the stored flight track already, and False
        if it was refused, e.g. for invalid waypoints or version name.
        """
        if not verify_waypoint_data(content):
            return False
        # checked before anything is written, a too long name would make the Change fail after the commit
        if version_name is not None and len(str(version_name)) > Change.version_name.type.length:
            return False
        # ToDo use comment
        operation = Operation.query.filter_by(id=op_id).first()
        if not operation or not operation.active:
            return False

        op_lock = self._get_operation_lock(operation.id)
        with op_lock:
            data_dir = Path(self.data_dir)
            operation_file_path = data_dir / operation.path / 'main.ftml'
            operation_file_path.parent.mkdir(parents=True, exist_ok=True)

            """
            old file is read, the diff between old and new is calculated and stored
            as 'Change' in changes table. comment for each change is optional
            """
            try:
                old_data = operation_file_path.read_text(encoding='utf-8')
            except FileNotFoundError:
                old_data = ""

            old_data_lines = old_data.splitlines()
            content_lines = content.splitlines()
            diff = difflib.unified_diff(old_data_lines, content_lines, lineterm='')
            diff_content = '\n'.join(list(diff))
            operation_file_path.write_text(content, encoding='utf-8')

            # commit changes if comment is not None
            if diff_content != "":
                # commit to git repository
                operation_path = Path(self.data_dir) / operation.path
                with git.Repo(operation_path) as gr:
                    gr.git.clear_cache()
                    gr.index.add(['main.ftml'])
                    cm = gr.index.commit("committing changes")
                # change db table
                change = Change(op_id, user.id, cm.hexsha, version_name=version_name)
                db.session.add(change)
                db.session.commit()
                return True
            # msui sends some changes twice, nothing to save is no error
            return None

    def get_file(self, op_id, user):
        """
        op_id: operation-id
        user: user of this request
        """
        perm = Permission.query.filter_by(u_id=user.id, op_id=op_id).first()
        if perm is None:
            return False
        operation = Operation.query.filter_by(id=op_id).first()
        if operation is None:
            return False
        op_lock = self._get_operation_lock(op_id)
        with op_lock:
            operation_path = Path(self.data_dir) / operation.path / 'main.ftml'
            with operation_path.open() as data:
                operation_data = data.read()
            return operation_data

    def get_all_changes(self, op_id, user, named_version=False):
        """
        op_id: operation-id
        user: user of this request

        Get all changes, mostly to be used in the chat window, in the side panel
        to render the recent changes.
        """
        perm = Permission.query.filter_by(u_id=user.id, op_id=op_id).first()
        if perm is None:
            return False
        # Get only named versions
        if named_version:
            changes = Change.query\
                .filter(Change.op_id == op_id)\
                .filter(~Change.version_name.is_(None))\
                .order_by(Change.created_at.desc())\
                .all()
        # Get all changes
        else:
            changes = Change.query\
                .filter_by(op_id=op_id)\
                .order_by(Change.created_at.desc())\
                .all()

        return list(map(lambda change: {
            'id': change.id,
            'comment': change.comment,
            'version_name': change.version_name,
            # None for a change of a deleted user
            'username': change.user.username if change.user is not None else None,
            'created_at': change.created_at.isoformat()
        }, changes))

    def get_change(self, ch_id, user):
        """
        ch_id: change id
        user: user of this request

        Returns the change ch_id, or None when there is no such change or user is not a member of its operation
        """
        change = Change.query.filter_by(id=ch_id).first()
        if change is None or not self.is_member(user.id, change.op_id):
            return None
        return change

    def get_change_content(self, ch_id, user):
        """
        ch_id: change id
        user: user of this request

        Get change related to id
        """
        change = self.get_change(ch_id, user)
        if change is None:
            return False
        operation = Operation.query.filter_by(id=change.op_id).first()
        operation_path = Path(self.data_dir) / operation.path
        with git.Repo(operation_path) as gr:
            change_content = gr.git.show(f'{change.commit_hash}:main.ftml')
        return change_content

    def set_version_name(self, ch_id, op_id, u_id, version_name):
        """
        Names the change ch_id of operation op_id, a version_name of None removes the name
        """
        if not self.may_write(u_id, op_id):
            return False
        if version_name is not None and len(version_name) > Change.version_name.type.length:
            return False
        # the change has to belong to op_id, the operation the permission was checked on
        updated = Change.query\
            .filter(Change.id == ch_id, Change.op_id == op_id)\
            .update({Change.version_name: version_name}, synchronize_session=False)
        db.session.commit()
        return updated == 1

    def undo_changes(self, ch_id, user):
        """
        ch_id: change-id
        user: user of this request

        Undo a change. Returns (success, op_id), op_id is None when there is no such change or the user is
        not a member of its operation.
        # ToDo add a revert option, which removes only that commit's change
        """
        ch = self.get_change(ch_id, user)
        if ch is None:
            return False, None
        if not self.may_write(user.id, ch.op_id):
            return False, ch.op_id
        operation = Operation.query.filter_by(id=ch.op_id).first()

        op_lock = self._get_operation_lock(operation.id)
        with op_lock:
            operation_path = Path(self.data_dir) / operation.path
            with git.Repo(str(operation_path)) as gr:
                gr.git.clear_cache()
                try:
                    file_content = gr.git.show(f'{ch.commit_hash}:main.ftml')
                    main_ftml_path = operation_path / 'main.ftml'
                    main_ftml_path.write_text(file_content, encoding='utf-8')
                    gr.index.add(['main.ftml'])
                    cm = gr.index.commit(f"checkout to {ch.commit_hash}")
                    change = Change(ch.op_id, user.id, cm.hexsha)
                    db.session.add(change)
                    db.session.commit()
                    return True, ch.op_id
                except Exception as ex:
                    logging.debug(ex)
                    return False, ch.op_id

    def fetch_users_without_permission(self, op_id, u_id):
        if not self.is_admin(u_id, op_id) and not self.is_creator(u_id, op_id):
            return False

        user_list = User.query\
            .join(Permission, (User.id == Permission.u_id) & (Permission.op_id == op_id), isouter=True) \
            .add_columns(User.id, User.username) \
            .filter(Permission.u_id.is_(None))

        users = [[user.username, user.id] for user in user_list]
        return users

    def fetch_users_with_permission(self, op_id, u_id):
        if not self.is_admin(u_id, op_id) and not self.is_creator(u_id, op_id):
            return False

        user_list = User.query\
            .join(Permission, User.id == Permission.u_id)\
            .add_columns(User.id, User.username, Permission.access_level) \
            .filter(Permission.op_id == op_id) \
            .filter((User.id != u_id) & (Permission.access_level != 'creator'))

        users = [[user.username, user.access_level, user.id] for user in user_list]
        return users

    def fetch_operation_creator(self, op_id, u_id):
        if not self.is_member(u_id, op_id):
            # any participant of the OP is allowed to see who is the creator
            return False
        current_operation_creator = Permission.query.filter_by(op_id=op_id, access_level="creator").first()
        # None when the creator deleted the account, its permissions are deleted with it
        if current_operation_creator is None:
            return None
        return current_operation_creator.user.username

    def _group_member_operations(self, operation, user, managed_only=True):
        """
        For a {category}{GROUP_POSTFIX} operation, returns the other operations of that category on which user
        is allowed to manage permissions (admin or creator). Returns an empty list for any other operation.

        Changes to the members of the Group operation fan out only to these operations, so managing a Group
        operation never grants rights beyond those the user already has on the operations of that category.
        With managed_only=False all other operations of that category are returned, e.g. for a user leaving.
        An archived Group operation is not used for the members of its category, nothing is returned for it.
        """
        if operation is None or not operation.active or not self._is_group_operation(operation):
            return []
        query = Operation.query.filter(Operation.category == self._group_category(operation),
                                       Operation.id != operation.id)
        if managed_only:
            query = query.join(Permission, Permission.op_id == Operation.id) \
                .filter(Permission.u_id == user.id, Permission.access_level.in_(("admin", "creator")))
        return [ops for ops in query if not self._is_group_operation(ops)]

    @staticmethod
    def _is_group_operation(operation):
        postfix = current_app.config['GROUP_POSTFIX']
        return bool(postfix) and operation.path.endswith(postfix)

    @staticmethod
    def _group_category(operation):
        return operation.path[:-len(current_app.config['GROUP_POSTFIX'])]

    def add_bulk_permission(self, op_id, user, new_u_ids, access_level):
        """
        Returns {op_id: [u_id, ...]} with the users added per operation, or False
        """
        if access_level not in ASSIGNABLE_ACCESS_LEVELS:
            return False
        if not self.is_admin(user.id, op_id) and not self.is_creator(user.id, op_id):
            return False

        # a repeated user id would violate the unique (u_id, op_id) constraint
        new_u_ids = list(dict.fromkeys(new_u_ids))
        operation = Operation.query.filter_by(id=op_id).first()
        # the members of a Group operation get added to all others of the same category
        target_op_ids = [op_id] + [ops.id for ops in self._group_member_operations(operation, user)]
        existing = set(Permission.query
                       .with_entities(Permission.u_id, Permission.op_id)
                       .filter(Permission.op_id.in_(target_op_ids), Permission.u_id.in_(new_u_ids)))
        added = {op_id: []}
        new_permissions = []
        for target_op_id in target_op_ids:
            for u_id in new_u_ids:
                if (u_id, target_op_id) not in existing:
                    new_permissions.append({"u_id": u_id, "op_id": target_op_id, "access_level": access_level})
                    added.setdefault(target_op_id, []).append(u_id)
        try:
            if new_permissions:
                db.session.execute(insert(Permission), new_permissions)
            db.session.commit()
            return added
        except IntegrityError:
            db.session.rollback()
            return False

    def _changeable_permissions(self, op_ids, u_ids):
        # the creator of an operation keeps the creator role
        return Permission.query \
            .filter(Permission.op_id.in_(op_ids)) \
            .filter(Permission.u_id.in_(u_ids)) \
            .filter(Permission.access_level != "creator") \
            .all()

    def modify_bulk_permission(self, op_id, user, u_ids, new_access_level):
        """
        Returns {op_id: [u_id, ...]} with the users modified per operation, or False
        """
        if new_access_level not in ASSIGNABLE_ACCESS_LEVELS:
            return False
        if not self.is_admin(user.id, op_id) and not self.is_creator(user.id, op_id):
            return False
        # the creator keeps the creator role
        creator = Permission.query.filter_by(op_id=op_id, access_level="creator").first()
        if creator is not None and creator.u_id in u_ids:
            return False

        operation = Operation.query.filter_by(id=op_id).first()
        target_op_ids = [op_id] + [ops.id for ops in self._group_member_operations(operation, user)]
        modified = {op_id: []}
        for perm in self._changeable_permissions(target_op_ids, u_ids):
            perm.access_level = new_access_level
            modified.setdefault(perm.op_id, []).append(perm.u_id)
        try:
            db.session.commit()
            return modified
        except IntegrityError:
            db.session.rollback()
            return False

    def delete_bulk_permission(self, op_id, user, u_ids):
        """
        Returns {op_id: [u_id, ...]} with the users removed per operation, or False
        """
        # if the user is not a member of the operation, return false
        if not self.is_member(user.id, op_id):
            return False
        elif not self.is_admin(user.id, op_id) and not self.is_creator(user.id, op_id):
            # if the user is a member but non-admin and non-creator, and is trying to remove any other user
            if len(u_ids) != 1 or user.id not in u_ids:
                return False
        else:
            members = {perm.u_id: perm.access_level for perm in Permission.query.filter(
                Permission.op_id == op_id, Permission.u_id.in_(u_ids))}
            # if the user is admin or creator and is trying to remove a user not in this operation
            if any(u_id not in members for u_id in u_ids):
                return False
            # the creator can't leave the operation or be removed from it
            if "creator" in members.values():
                return False

        operation = Operation.query.filter_by(id=op_id).first()
        # a user leaving the Group operation leaves all operations of that category,
        # removing others is limited to the operations the user manages
        leaving = list(u_ids) == [user.id]
        target_op_ids = [op_id] + [ops.id for ops in
                                   self._group_member_operations(operation, user, managed_only=not leaving)]
        deleted = {op_id: []}
        for perm in self._changeable_permissions(target_op_ids, u_ids):
            db.session.delete(perm)
            deleted.setdefault(perm.op_id, []).append(perm.u_id)
        db.session.commit()
        return deleted

    def import_permissions(self, import_op_id, current_op_id, u_id):
        if not self.is_creator(u_id, current_op_id) and not self.is_admin(u_id, current_op_id):
            return False, None, "Not the creator or admin of this operation"

        perm = Permission.query.filter_by(u_id=u_id, op_id=import_op_id).first()
        if perm is None:
            return False, None, "Not a member of this operation"
        # e.g. an archived Group operation is not used for the members of its category
        if not db.session.get(Operation, import_op_id).active:
            return False, None, "The operation is archived, its permissions can't be imported"

        existing_perms = Permission.query \
            .filter(Permission.op_id == current_op_id) \
            .filter((Permission.u_id != u_id) & (Permission.access_level != 'creator')) \
            .all()
        existing_users = set([perm.u_id for perm in existing_perms])

        current_operation_creator = Permission.query.filter_by(op_id=current_op_id, access_level="creator").first()
        import_perms = Permission.query \
            .filter(Permission.op_id == import_op_id) \
            .filter(Permission.u_id != u_id)
        # None when the creator deleted the account and the operation had no admin then
        if current_operation_creator is not None:
            import_perms = import_perms.filter(Permission.u_id != current_operation_creator.u_id)
        import_perms = import_perms.all()
        import_users = set([perm.u_id for perm in import_perms])

        is_perm = []
        for perm in existing_perms:
            is_perm.append((perm.u_id, perm.access_level))
        new_perm = []
        for perm in import_perms:
            access_level = perm.access_level
            # we keep creator to the one created the operation, and substitute the imported to admin
            if perm.access_level == "creator":
                access_level = "admin"
            new_perm.append((perm.u_id, access_level))

        if sorted(new_perm) == sorted(is_perm):
            return False, None, "Permissions are already given"

        # We Delete all permissions of existing users which not in new permission
        delete_users = []
        for perm in existing_perms:
            if (perm.u_id, perm.access_level) not in new_perm:
                db.session.delete(perm)
                delete_users.append(perm.u_id)

        db.session.flush()

        # Then add the permissions of the imported operation based on new_perm
        new_users = []
        for u_id, access_level in new_perm:
            if not (u_id, access_level) in is_perm:
                new_users.append(u_id)
                if Permission.query.filter_by(u_id=u_id, op_id=current_op_id).first() is None:
                    db.session.add(Permission(u_id, current_op_id, access_level))

        # prepare events based on action done
        delete_users = list(existing_users.difference(import_users))
        add_users = list(import_users.difference(existing_users))
        modify_users = []
        _intersect_users = import_users.intersection(existing_users)
        _new_perm = dict(new_perm)
        _is_perm = dict(is_perm)
        for m_uid in _intersect_users:
            if _new_perm[m_uid] != _is_perm[m_uid]:
                modify_users.append(m_uid)

        try:
            db.session.commit()
            return True, {"add_users": add_users, "modify_users": modify_users, "delete_users": delete_users}, "success"

        except IntegrityError:
            db.session.rollback()
            return False, None, "Some error occurred! Could not import permissions. Please try again."
