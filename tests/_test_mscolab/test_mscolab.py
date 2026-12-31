# -*- coding: utf-8 -*-
"""

    tests._test_mscolab.test_mscolab
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    tests for mscolab functionalities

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
import os
import runpy
import stat
import subprocess
import sys
import types
import pytest
import mock
import argparse
from pathlib import Path

import flask
from flask import current_app
from mslib.mscolab.app import InsecureSecretError, MIN_ADMIN_TOKEN_LENGTH, MIN_SECRET_KEY_LENGTH, check_secret
from mslib.mscolab.models import Operation, User, Permission
from mslib.mscolab.mscolab import handle_db_reset, handle_db_seed, confirm_action, main, _is_database_file, \
    handle_settings_init, pythonpath_command, create_sqlite_database_dir, writable_by_others
from mslib.mscolab.seed import add_operation


def test_confirm_action():
    with mock.patch("mslib.mscolab.mscolab.input", return_value="n"):
        assert confirm_action("") is False
    with mock.patch("mslib.mscolab.mscolab.input", return_value=""):
        assert confirm_action("") is False
    with mock.patch("mslib.mscolab.mscolab.input", return_value="y"):
        assert confirm_action("") is True


def test_main():
    with pytest.raises(SystemExit) as pytest_wrapped_e:
        with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args",
                        return_value=argparse.Namespace(version=True)):
            main()
        assert pytest_wrapped_e.typename == "SystemExit"

    with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args",
                    return_value=argparse.Namespace(version=False, update=False, action="db",
                                                    reset=False, seed=False, repair_references=False,
                                                    users_by_file=None, default_operation=False,
                                                    add_all_to_all_operation=False, delete_users_by_file=False)):
        main()
        # currently only checking precedence of all args


def test_handle_settings_init(tmp_path, capsys):
    """
    The new mscolab_settings.py has random keys the server accepts, says to replace them and is kept afterwards
    """
    settings_dir = tmp_path / "mss"
    settings_file = handle_settings_init(settings_dir)
    assert settings_file == settings_dir / "mscolab_settings.py"
    assert pythonpath_command(settings_dir) in capsys.readouterr().out
    content = settings_file.read_text(encoding="utf-8")
    assert "Replace them with keys of your own" in content
    settings = runpy.run_path(str(settings_file))
    check_secret("SECRET_KEY", settings["SECRET_KEY"], MIN_SECRET_KEY_LENGTH, "test")
    check_secret("ADMIN_TOKEN", settings["ADMIN_TOKEN"], MIN_ADMIN_TOKEN_LENGTH, "test")
    assert settings["SECRET_KEY"] != settings["ADMIN_TOKEN"]
    if os.name == "posix":
        # it holds the secret key
        assert stat.S_IMODE(settings_file.stat().st_mode) == 0o600

    # an existing file is kept
    assert handle_settings_init(settings_dir) is None
    err = capsys.readouterr().err
    assert "exists already" in err
    # and how to use it, e.g. for a file created in another shell, without PYTHONPATH
    assert pythonpath_command(settings_dir) in err
    assert settings_file.read_text(encoding="utf-8") == content

    # every file gets keys of its own
    other_settings = runpy.run_path(str(handle_settings_init(tmp_path / "other")))
    assert other_settings["SECRET_KEY"] != settings["SECRET_KEY"]


posix_only = pytest.mark.skipif(os.name != "posix", reason="owner and mode of files are checked on POSIX only")


@posix_only
def test_handle_settings_init_creates_a_private_directory(tmp_path, capsys):
    old_umask = os.umask(0o002)
    try:
        settings_file = handle_settings_init(tmp_path / "mss")
    finally:
        os.umask(old_umask)
    assert settings_file is not None
    assert stat.S_IMODE((tmp_path / "mss").stat().st_mode) == 0o700


@posix_only
@pytest.mark.parametrize("not_owned, mode, reason", [
    (False, 0o777, "can be written by others"), (False, 0o720, "can be written by others"),
    (True, 0o700, "is not owned by you"),
])
def test_handle_settings_init_refuses_a_directory_of_others(tmp_path, capsys, not_owned, mode, reason):
    """
    Others could put modules into a directory they own or can write to, the python path would run them
    """
    settings_dir = tmp_path / "shared"
    settings_dir.mkdir()
    settings_dir.chmod(mode)
    uid = os.geteuid() + 1 if not_owned else os.geteuid()
    # a group that others are members of
    team = types.SimpleNamespace(gr_name="team", gr_mem=["other"])
    with mock.patch("mslib.mscolab.mscolab.os.geteuid", return_value=uid), \
            mock.patch("grp.getgrgid", return_value=team):
        assert handle_settings_init(settings_dir) is None
    err = capsys.readouterr().err
    assert reason in err
    assert "PYTHONPATH" not in err
    assert not (settings_dir / "mscolab_settings.py").exists()


@posix_only
def test_handle_settings_init_refuses_a_directory_others_can_replace(tmp_path, capsys):
    """
    In a directory above that others can write to, they could rename the settings directory and put their own in
    its place; the sticky bit (/tmp) prevents that
    """
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o777)
    assert handle_settings_init(shared / "mss") is None
    assert f'is in "{shared}", where others can replace it' in capsys.readouterr().err
    assert not (shared / "mss" / "mscolab_settings.py").exists()

    shared.chmod(0o1777)
    assert handle_settings_init(shared / "mss") == shared / "mss" / "mscolab_settings.py"


@posix_only
@pytest.mark.parametrize("mode, gid, group, members, writable", [
    (0o755, 1000, "alice", [], False),
    (0o757, 1000, "alice", [], True),
    # the private group of alice, umask 002
    (0o775, 1000, "alice", [], False),
    (0o775, 1000, "alice", ["alice"], False),
    (0o775, 1000, "alice", ["bob"], True),
    (0o775, 1000, "alice", ["alice", "bob"], True),
    (0o775, 1000, "team", [], True),
    (0o775, 2000, "alice", [], True),
])
def test_writable_by_others(mode, gid, group, members, writable):
    user = types.SimpleNamespace(pw_name="alice", pw_gid=1000)
    with mock.patch("pwd.getpwuid", return_value=user), \
            mock.patch("grp.getgrgid", return_value=types.SimpleNamespace(gr_name=group, gr_mem=members)):
        assert writable_by_others(types.SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_gid=gid)) is writable


@posix_only
def test_handle_settings_init_private_group(tmp_path, capsys):
    """
    With umask 002 directories are writable by the private group of the user, which has no other members
    """
    settings_dir = tmp_path / "mss"
    settings_dir.mkdir()
    settings_dir.chmod(0o775)
    with mock.patch("mslib.mscolab.mscolab.writable_by_others",
                    side_effect=lambda status: bool(status.st_mode & stat.S_IWOTH)):
        assert handle_settings_init(settings_dir) == settings_dir / "mscolab_settings.py"


@posix_only
def test_handle_settings_init_checks_the_target_of_a_link(tmp_path, capsys):
    """
    The directories above the target of a link count, not those above the link
    """
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "mss").mkdir(mode=0o700)
    shared.chmod(0o777)
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    (home / "mss").symlink_to(shared / "mss")
    assert handle_settings_init(home / "mss") is None
    assert f'is in "{shared}", where others can replace it' in capsys.readouterr().err
    assert not (shared / "mss" / "mscolab_settings.py").exists()

    # the same for an existing settings file that links into it
    (home / "own").mkdir(mode=0o700)
    (shared / "mscolab_settings.py").write_text("import os\n", encoding="utf-8")
    (shared / "mscolab_settings.py").chmod(0o600)
    (home / "own" / "mscolab_settings.py").symlink_to(shared / "mscolab_settings.py")
    assert handle_settings_init(home / "own") is None
    err = capsys.readouterr().err
    assert f'exists already and is in "{shared}", where others can replace it' in err
    assert "PYTHONPATH" not in err


@posix_only
def test_handle_settings_init_uses_the_target_of_a_link(tmp_path, capsys):
    """
    A link in a directory others can write to may be replaced later: the file is created in the private target,
    which is also the directory to put in the python path
    """
    safe = tmp_path / "safe"
    safe.mkdir(mode=0o700)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "config").symlink_to(safe)
    shared.chmod(0o777)
    assert handle_settings_init(shared / "config") == safe / "mscolab_settings.py"
    out = capsys.readouterr().out
    assert pythonpath_command(safe) in out
    assert str(shared) not in out

    # also for the file that exists now
    assert handle_settings_init(shared / "config") is None
    err = capsys.readouterr().err
    assert pythonpath_command(safe) in err
    assert str(shared) not in err


@posix_only
def test_handle_settings_init_loop_of_links(tmp_path, capsys):
    settings_dir = tmp_path / "mss"
    settings_dir.mkdir(mode=0o700)
    (settings_dir / "mscolab_settings.py").symlink_to(settings_dir / "mscolab_settings.py")
    assert handle_settings_init(settings_dir) is None
    err = capsys.readouterr().err
    assert "exists already and can't be checked" in err
    assert "PYTHONPATH" not in err

    (tmp_path / "loop").symlink_to(tmp_path / "loop")
    assert handle_settings_init(tmp_path / "loop") is None
    assert "can't be used as directory" in capsys.readouterr().err


@posix_only
def test_handle_settings_init_refuses_a_link_to_the_path_separator(tmp_path, capsys):
    target = tmp_path / f"a{os.pathsep}b"
    target.mkdir(mode=0o700)
    (tmp_path / "mss").symlink_to(target)
    assert handle_settings_init(tmp_path / "mss") is None
    assert "which separates the directories of the python path" in capsys.readouterr().err
    assert not (target / "mscolab_settings.py").exists()


@posix_only
def test_handle_settings_init_existing_broken_link(tmp_path, capsys):
    """
    A link to a missing file is reported and kept, not offered for the python path
    """
    settings_dir = tmp_path / "mss"
    settings_dir.mkdir(mode=0o700)
    settings_file = settings_dir / "mscolab_settings.py"
    settings_file.symlink_to(tmp_path / "missing.py")
    assert handle_settings_init(settings_dir) is None
    err = capsys.readouterr().err
    assert "exists already and can't be checked" in err
    assert "PYTHONPATH" not in err
    assert settings_file.is_symlink() and not (tmp_path / "missing.py").exists()


@posix_only
def test_handle_settings_init_existing_file_of_others(tmp_path, capsys):
    """
    An existing file that others can write to isn't offered for the python path
    """
    settings_dir = tmp_path / "mss"
    settings_dir.mkdir(mode=0o700)
    settings_file = settings_dir / "mscolab_settings.py"
    settings_file.write_text("import os\n", encoding="utf-8")
    settings_file.chmod(0o666)
    assert handle_settings_init(settings_dir) is None
    err = capsys.readouterr().err
    assert "exists already and can be written by others" in err
    assert "PYTHONPATH" not in err
    assert settings_file.read_text(encoding="utf-8") == "import os\n"


def test_handle_settings_init_relative_dir(tmp_path, monkeypatch, capsys):
    """
    The python path of a relative --dir is absolute, so it works from every working directory
    """
    monkeypatch.chdir(tmp_path)
    settings_file = handle_settings_init("colab")
    assert settings_file == tmp_path / "colab" / "mscolab_settings.py"
    assert settings_file.is_absolute()
    assert pythonpath_command(tmp_path / "colab") in capsys.readouterr().out


def test_handle_settings_init_refuses_the_path_separator(tmp_path, capsys):
    """
    A directory with the separator of the python path in its name can't be added to PYTHONPATH
    """
    settings_dir = tmp_path / f"with{os.pathsep}separator"
    assert handle_settings_init(settings_dir) is None
    assert "Choose a directory without it" in capsys.readouterr().err
    assert not settings_dir.exists()


def test_handle_settings_init_removes_the_file_when_writing_fails(tmp_path):
    """
    A failed write leaves no empty or partly written file, which would block the next try
    """
    real_fdopen = os.fdopen

    def failing_fdopen(fd, *args, **kwargs):
        fobj = real_fdopen(fd, *args, **kwargs)
        broken = mock.MagicMock()
        broken.__enter__.return_value.write.side_effect = OSError("No space left on device")
        broken.__exit__.side_effect = lambda *exc_info: fobj.close()
        return broken

    with mock.patch("mslib.mscolab.mscolab.os.fdopen", failing_fdopen):
        with pytest.raises(OSError, match="No space left"):
            handle_settings_init(tmp_path)
    assert not (tmp_path / "mscolab_settings.py").exists()
    assert handle_settings_init(tmp_path) == tmp_path / "mscolab_settings.py"


def test_pythonpath_command(tmp_path):
    settings_dir = tmp_path / "with space"
    assert pythonpath_command(settings_dir, windows=True) == f"set PYTHONPATH={settings_dir};%PYTHONPATH%"
    command = pythonpath_command(settings_dir, windows=False)
    assert command.startswith("export PYTHONPATH=")
    if os.name == "posix":
        def pythonpath_after(command, pythonpath):
            env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
            if pythonpath is not None:
                env["PYTHONPATH"] = pythonpath
            return subprocess.run(["sh", "-c", f'{command}; printf %s "$PYTHONPATH"'], env=env,
                                  capture_output=True, text=True, check=True).stdout

        # the shell gets the whole directory, also with a space in it, and keeps the directories set before
        assert pythonpath_after(command, None) == str(settings_dir)
        assert pythonpath_after(command, "/opt/site") == f"{settings_dir}:/opt/site"


def test_main_settings_init(tmp_path):
    args = argparse.Namespace(version=False, action="settings", init=True, dir=str(tmp_path))
    with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args", return_value=args):
        main()
        assert (tmp_path / "mscolab_settings.py").exists()
        # an existing file is an error for scripts
        with pytest.raises(SystemExit) as exit_info:
            main()
        assert exit_info.value.code == 1


def _app_in(data_dir, database_dir):
    """
    An app with its data directories in data_dir and its SQLite database in database_dir
    """
    from mslib.mscolab.app import create_app
    from mslib.mscolab.conf import mscolab_settings
    config = types.SimpleNamespace(**{key: getattr(mscolab_settings, key)
                                      for key in dir(mscolab_settings) if key.isupper()})
    config.DATA_DIR = str(data_dir)
    config.OPERATIONS_DATA = str(data_dir / "filedata")
    config.UPLOAD_FOLDER = str(data_dir / "uploads")
    config.SSO_DIR = str(data_dir / "datasso")
    config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{database_dir / 'mscolab.db'}"
    return create_app(config)


def _db_args(**actions):
    args = dict(version=False, action="db", reset=False, seed=False, repair_references=False, users_by_file=None,
                default_operation=False, add_all_to_all_operation=False, delete_users_by_file=False, yes=True)
    args.update(actions)
    return argparse.Namespace(**args)


def test_main_seed_creates_the_data_directory(tmp_path):
    """
    The first db --seed of an installation creates the directory of the SQLite database
    """
    data_dir = tmp_path / "colabdata"
    args = _db_args(seed=True)
    app = _app_in(data_dir, data_dir)
    with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args", return_value=args), \
            mock.patch("mslib.mscolab.mscolab.create_app", return_value=app):
        main()
    assert (data_dir / "mscolab.db").exists()
    with app.app_context():
        assert User.query.filter_by(username="a").count() == 1


def test_main_db_action_creates_only_the_database_directory(tmp_path):
    """
    A database action that uses no data files, e.g. --users_by_file, doesn't create the data directories, the
    server may not be able to create them (e.g. on PostgreSQL); it creates only the directory of a SQLite database
    """
    data_dir = tmp_path / "colabdata"
    database_dir = tmp_path / "database"
    app = _app_in(data_dir, database_dir)
    with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args", return_value=_db_args()), \
            mock.patch("mslib.mscolab.mscolab.create_app", return_value=app):
        main()
    assert database_dir.is_dir()
    assert not data_dir.exists()


@pytest.mark.parametrize("uri", [
    "postgresql://user@localhost/mscolab", "sqlite://", "sqlite:///:memory:",
    # SQLite URIs are left to the administrator
    "sqlite:///file:nested/mscolab.db?uri=true", "sqlite:///file:nested/memdb?mode=memory&cache=shared&uri=true",
])
def test_create_sqlite_database_dir_without_a_database_file(tmp_path, monkeypatch, uri):
    monkeypatch.chdir(tmp_path)
    app = flask.Flask(__name__, instance_path=str(tmp_path / "instance"))
    app.config["SQLALCHEMY_DATABASE_URI"] = uri
    with app.app_context():
        create_sqlite_database_dir()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("uri, created", [
    ("sqlite:///nested/mscolab.db", "instance/nested"),
    ("sqlite:///{tmp_path}/absolute/mscolab.db", "absolute"),
])
def test_create_sqlite_database_dir(tmp_path, monkeypatch, uri, created):
    """
    The directory is created where Flask-SQLAlchemy opens the database, a relative path in the instance path
    """
    working_dir = tmp_path / "working_dir"
    working_dir.mkdir()
    monkeypatch.chdir(working_dir)
    app = flask.Flask(__name__, instance_path=str(tmp_path / "instance"))
    app.config["SQLALCHEMY_DATABASE_URI"] = uri.format(tmp_path=tmp_path)
    with app.app_context():
        create_sqlite_database_dir()
    assert (tmp_path / created).is_dir()
    assert list(working_dir.iterdir()) == []


@pytest.mark.parametrize("settings_found, environment_key, hint", [
    (False, None, True), (True, None, False),
    # MSCOLAB_SECRET_KEY wins over the settings, new settings wouldn't help
    (False, "short", False),
])
def test_main_missing_secret_key_names_settings_init(capsys, monkeypatch, settings_found, environment_key, hint):
    """
    Without mscolab_settings and MSCOLAB_SECRET_KEY the error about the SECRET_KEY tells how to create the file
    """
    if environment_key is None:
        monkeypatch.delenv("MSCOLAB_SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("MSCOLAB_SECRET_KEY", environment_key)
    with mock.patch("mslib.mscolab.mscolab._main",
                    side_effect=InsecureSecretError("SECRET_KEY is not set.")), \
            mock.patch.dict(sys.modules):
        if settings_found:
            sys.modules["mscolab_settings"] = types.ModuleType("mscolab_settings")
        else:
            sys.modules.pop("mscolab_settings", None)
        with pytest.raises(SystemExit) as exit_info:
            main()
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "SECRET_KEY is not set." in err
    assert ("mscolab settings --init" in err) is hint


@pytest.mark.parametrize("name, kept", [
    ("mscolab.db", True), ("mscolab.db-journal", True), ("mscolab.db-wal", True), ("mscolab.db-shm", True),
    ("mscolab.dbx", False), ("other.db", False), ("main.ftml", False),
])
def test_is_database_file(tmp_path, name, kept):
    # the reset removes every file of DATA_DIR but the database and its journal files
    db_path = tmp_path / "mscolab.db"
    assert _is_database_file(tmp_path / name, db_path) is kept
    assert _is_database_file(tmp_path / "filedata" / "mscolab.db-journal", db_path) is False


class Test_Mscolab:
    @pytest.fixture(autouse=True)
    def setup(self, mscolab_app):
        with mscolab_app.app_context():
            yield

    def test_initial_state(self):
        assert Operation.query.all() == []
        assert User.query.all() == []
        assert Permission.query.all() == []

    def test_handle_db_reset(self):
        assert Path(current_app.config['UPLOAD_FOLDER']).exists()
        assert Path(current_app.config['OPERATIONS_DATA']).exists()
        all_operations = Operation.query.all()
        assert all_operations == []
        operation_name = "Example"
        assert add_operation(operation_name, "Test_Example")
        assert (Path(current_app.config['OPERATIONS_DATA']) / operation_name).exists()
        operation = Operation.query.filter_by(path=operation_name).first()
        assert operation.description == "Test_Example"
        all_operations = Operation.query.all()
        assert len(all_operations) == 1
        handle_db_reset()
        # check operation dir name removed
        assert (Path(current_app.config['OPERATIONS_DATA']) / operation_name).exists() is False
        assert Path(current_app.config['OPERATIONS_DATA']).exists()
        assert Path(current_app.config['UPLOAD_FOLDER']).exists()
        # query db for operation_name
        operation = Operation.query.filter_by(path=operation_name).first()
        assert operation is None
        all_operations = Operation.query.all()
        assert all_operations == []

    def test_handle_db_reset_keeps_files_when_migration_fails(self):
        # the migrations run before the files are removed, so the database still matches its files
        handle_db_seed()
        main_ftml = Path(current_app.config['OPERATIONS_DATA']) / "one" / "main.ftml"
        assert main_ftml.is_file()
        with mock.patch("mslib.mscolab.mscolab.flask_migrate.downgrade", side_effect=RuntimeError("migration")):
            with pytest.raises(RuntimeError, match="migration"):
                handle_db_reset(verbose=False)
        assert main_ftml.is_file()
        assert Operation.query.filter_by(path="one").first() is not None

    def test_handle_db_seed(self):
        all_operations = Operation.query.all()
        assert all_operations == []
        handle_db_seed()
        all_operations = Operation.query.all()
        assert len(all_operations) == 6
        assert all_operations[0].path == "one"
        all_users = User.query.all()
        assert len(all_users) == 10
        all_permissions = Permission.query.all()
        assert len(all_permissions) == 17


def test_main_repairs_references_after_confirmation():
    args = argparse.Namespace(version=False, update=False, action="db", reset=False, seed=False,
                              repair_references=True, users_by_file=None, default_operation=False,
                              add_all_to_all_operation=False, delete_users_by_file=False, yes=False)
    with mock.patch("mslib.mscolab.mscolab.argparse.ArgumentParser.parse_args", return_value=args), \
            mock.patch("mslib.mscolab.mscolab.handle_db_repair_references") as repair:
        with mock.patch("mslib.mscolab.mscolab.confirm_action", return_value=False):
            main()
        repair.assert_not_called()
        with mock.patch("mslib.mscolab.mscolab.confirm_action", return_value=True):
            main()
        repair.assert_called_once_with()
