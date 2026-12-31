# -*- coding: utf-8 -*-
"""

    mslib.mscolab.server
    ~~~~~~~~~~~~~~~~~~~~

    Server for mscolab module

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

import argparse
import logging
import platform
import os
import shutil
import sys
import secrets
import shlex
import stat
import subprocess  # nosec B404  # runs fixed admin commands, see below
import git
import flask_migrate
from pathlib import Path

from flask import current_app
from sqlalchemy.engine import make_url

from mslib import __version__
from mslib.mscolab import migrations
from mslib.utils.basic_auth import BasicAuthSettingError
from mslib.mscolab.app import InsecureSecretError, create_app, create_files, repair_schema

from mslib.mscolab.seed import seed_data, add_user, add_all_users_default_operation, \
    add_all_users_to_all_operations, delete_user
from mslib.utils import setup_logging


def handle_start(args=None):
    from mslib.mscolab.server import create_server_app, start_server
    if args is not None:
        setup_logging(args)
    logging.info("MSS Version: %s", __version__)
    logging.info("Python Version: %s", sys.version)
    logging.info("Platform: %s (%s)", platform.platform(), platform.architecture())
    logging.info("Launching MSColab Server")
    app = create_server_app()
    start_server(app, app.extensions['sockio'], app.extensions['cm'], app.extensions['fm'])


def confirm_action(confirmation_prompt, assume_yes=False):
    if assume_yes:
        return True

    while True:
        confirmation = input(confirmation_prompt).lower()
        if confirmation == "n" or confirmation == "":
            return False
        elif confirmation == "y":
            return True
        else:
            print("Invalid input! Please select an option between y or n")


def _is_database_file(path, db_path):
    """True for the SQLite database db_path and its journal files, e.g. mscolab.db-journal or mscolab.db-wal"""
    return path == db_path or (path.parent == db_path.parent and path.name.startswith(f"{db_path.name}-"))


def handle_db_repair_references():
    """
    Repairs the rows of a development database that refer to a deleted user or operation, see
    migrations.schema_repair.DANGLING_REFERENCES; returns how many rows were changed

    The 12.0.0 migration does this for every older database. The server start only warns: it deletes rows.
    """
    from mslib.mscolab.migrations.schema_repair import (hand_over_operations_without_creator,
                                                        remove_dangling_references)
    from mslib.mscolab.models import db
    db.session.remove()
    with db.engine.begin() as conn:
        changed = remove_dangling_references(conn)
        # as the migration: e.g. creators deleted with their permissions by an earlier development state
        hand_over_operations_without_creator(conn)
    print(f"Repaired {changed} rows that referred to a deleted user or operation.")
    return changed


def handle_db_reset(verbose=True):
    import sqlalchemy as _sa
    from mslib.mscolab.models import db
    # Close all pooled connections before DDL migrations so SQLite can acquire
    # the exclusive lock required for batch table operations (critical on Windows).
    db.session.remove()
    db.engine.dispose()
    # Drop any orphaned Alembic batch-mode temp tables (e.g. _alembic_tmp_users)
    # left behind by an interrupted migration; they prevent the next upgrade() run.
    with db.engine.connect() as _conn:
        for _tname in _sa.inspect(db.engine).get_table_names():
            if _tname.startswith("_alembic_tmp_"):
                _conn.execute(_sa.text(f'DROP TABLE IF EXISTS "{_tname}"'))
        _conn.commit()
    alembic_loggers = (logging.getLogger("alembic"), logging.getLogger("alembic.runtime.migration"))
    previous_levels = None
    if not verbose:
        previous_levels = [logger.level for logger in alembic_loggers]
        for logger in alembic_loggers:
            logger.setLevel(logging.WARNING)
    # the database directory has to exist for the migrations
    create_files()
    # The migrations first, the data files afterwards: if a migration fails, the database still matches its files
    try:
        flask_migrate.downgrade(directory=migrations.__path__[0], revision="base")
        flask_migrate.upgrade(directory=migrations.__path__[0])
    finally:
        if previous_levels is not None:
            for logger, level in zip(alembic_loggers, previous_levels):
                logger.setLevel(level)
    # close the connections of the migrations before files next to the database are removed
    db.session.remove()
    db.engine.dispose()
    if current_app.config['SQLALCHEMY_DATABASE_URI'].startswith("sqlite:///") and (
        db_path := Path(current_app.config['SQLALCHEMY_DATABASE_URI'].removeprefix("sqlite:///"))
    ).is_relative_to(current_app.config['DATA_DIR']):
        # Don't remove the database file
        # This would be easier if the database wasn't stored in DATA_DIR...
        p = Path(current_app.config['DATA_DIR'])
        for root, dirs, files in os.walk(p, topdown=False):
            for name in files:
                full_file_path = Path(root) / name
                if not _is_database_file(full_file_path, db_path):
                    full_file_path.unlink()
            for name in dirs:
                dir_path = Path(root) / name
                try:

                    dir_path.rmdir()
                except (OSError, FileNotFoundError):

                    # Directory might not be empty or already removed
                    pass
    elif Path(current_app.config['DATA_DIR']).exists():
        shutil.rmtree(current_app.config['DATA_DIR'])
    create_files()
    # Release the connections opened during migration, mirroring the dispose() at the
    # start of this function. This frees the SQLite write lock so another process
    # sharing the same database file (e.g. a subprocess server) can acquire it.
    db.engine.dispose()
    # In-memory socket bookkeeping references database rows (user ids, operation ids)
    # that no longer exist after the reset, so drop it as part of the reset. When the
    # app is not a served one (e.g. a CLI `db --reset`, which only creates the app via
    # create_app) there is no manager to clear.
    sockio = current_app.extensions.get('sockio')
    sm = getattr(sockio, "sm", None)
    if sm is not None:
        sm.clear_state()
    if verbose is True:
        print("Database has been reset successfully!")


def create_sqlite_database_dir():
    """
    Creates the directory of a SQLite database file, without it no new database can be created

    Must be called in an application context. Other databases need nothing here, and the data directories of the
    server are created by the actions that use them (handle_db_reset), not for every database action. A relative
    path is resolved against the instance path of the app, as Flask-SQLAlchemy opens it. A SQLite URI
    (sqlite:///file:...?uri=true) is left to the administrator who wrote it: its path can be escaped, a drive path
    on Windows or a database in memory (mode=memory).
    """
    url = make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:") or url.query.get("uri"):
        return
    database = url.database
    if not os.path.isabs(database):
        database = os.path.join(current_app.instance_path, database)
    Path(database).parent.mkdir(parents=True, exist_ok=True)


def handle_db_seed():
    handle_db_reset(verbose=False)
    seed_data()
    print("Database seeded successfully!")


SETTINGS_FILE_TEMPLATE = '''# -*- coding: utf-8 -*-
"""
    mscolab_settings
    ~~~~~~~~~~~~~~~~

    Settings of the MSColab server, created by "mscolab settings --init".

    All settings with their defaults are in mslib/mscolab/conf.py, a commented example is in
    https://mss.readthedocs.io/en/stable/mscolab.html#configuring-your-mscolab-server
"""

# Random keys, created for this file to try out a local server.
# Replace them with keys of your own before others can reach the server, e.g. from
#     python -c "import secrets; print(secrets.token_urlsafe(32))"
# Keep this file secret: anyone who knows SECRET_KEY can log in as any user.
# The environment variable MSCOLAB_SECRET_KEY wins over SECRET_KEY of this file.
SECRET_KEY = "{secret_key}"

# lets the mscolab command notify a running server, e.g. after mscolab db --delete_users_by_file
ADMIN_TOKEN = "{admin_token}"
'''


def pythonpath_command(settings_dir, windows=None):
    """
    The shell command that puts settings_dir in front of the python path and keeps its other directories, for
    cmd.exe on Windows, else for a POSIX shell
    """
    if windows is None:
        windows = os.name == "nt"
    if windows:
        return f"set PYTHONPATH={settings_dir};%PYTHONPATH%"
    return f"export PYTHONPATH={shlex.quote(str(settings_dir))}${{PYTHONPATH:+:$PYTHONPATH}}"


def writable_by_others(status):
    """
    If others can write to the file or directory of status. Write access for the group counts only if the group is
    not the private group of the user (umask 002 on e.g. Debian, Ubuntu or Fedora): the primary group of the user,
    with the name of the user and no other members (/etc/group may list the user itself).
    """
    if status.st_mode & stat.S_IWOTH:
        return True
    if not status.st_mode & stat.S_IWGRP:
        return False
    import grp
    import pwd
    try:
        user = pwd.getpwuid(os.geteuid())
        group = grp.getgrgid(status.st_gid)
    except KeyError:
        return True
    return not (status.st_gid == user.pw_gid and group.gr_name == user.pw_name
                and set(group.gr_mem) <= {user.pw_name})


def not_private_reason(path, parents=False):
    """
    Why others could change path, or None: if they own it or can write to it, they can also put a module into a
    directory of the python path, which then runs as the code of the user. With parents, the same for a directory
    above it, where others could replace path, unless it has the sticky bit (/tmp) or belongs to root. Links are
    resolved first, the directories above the target count. Checked on POSIX systems only.
    """
    if os.name != "posix":
        return None
    try:
        real_path = path.resolve(strict=True)
        status = real_path.stat()
        above = [(parent, parent.stat()) for parent in real_path.parents] if parents else []
    except (OSError, RuntimeError) as error:
        # e.g. a link to a missing file, or a loop of links (RuntimeError up to Python 3.12)
        return f"can't be checked ({error.strerror if isinstance(error, OSError) else error})"
    if status.st_uid != os.geteuid():
        return "is not owned by you"
    if writable_by_others(status):
        return "can be written by others"
    for parent, parent_status in above:
        if parent_status.st_uid not in (0, os.geteuid()) or (
                writable_by_others(parent_status) and not parent_status.st_mode & stat.S_ISVTX):
            return f'is in "{parent}", where others can replace it'
    return None


def handle_settings_init(settings_dir):
    """
    Creates mscolab_settings.py with random keys in settings_dir

    On POSIX systems the file is readable only by its owner (mode 600). On Windows it gets the permissions of
    settings_dir, which has to be a directory only its owner can read, e.g. the default ~/mss in the user profile.
    An existing file is never overwritten. A new settings_dir gets mode 700. On POSIX systems a settings_dir or an
    existing file that others own or can write to is refused, its directory would be in the python path. Returns the
    path of the new file, or None if it exists already or settings_dir can't be in the python path.

    Links in settings_dir are resolved: the real directory is checked, gets the file and is the one to put in the
    python path, so replacing a link afterwards changes nothing.
    """
    def contains_pathsep(path):
        if os.pathsep in str(path):
            print(f'mscolab: "{path}" contains "{os.pathsep}", which separates the directories of the python '
                  f'path. Choose a directory without it.', file=sys.stderr)
            return True
        return False

    settings_dir = Path(settings_dir).expanduser().absolute()
    if contains_pathsep(settings_dir):
        return None
    try:
        settings_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        settings_dir = settings_dir.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        # e.g. a file or a broken link in its place
        print(f'mscolab: "{settings_dir}" can\'t be used as directory: {error}', file=sys.stderr)
        return None
    if contains_pathsep(settings_dir):
        return None
    settings_file = settings_dir / "mscolab_settings.py"
    use_it = (f"To use it, add its directory to your python path, e.g.\n"
              f"    {pythonpath_command(settings_dir)}")
    reason = not_private_reason(settings_dir, parents=True)
    if reason is not None:
        print(f'mscolab: "{settings_dir}" {reason}, but every module in a directory of the python path can run as '
              f'your code. Choose a directory that you own and only you can write to (chmod go-w).', file=sys.stderr)
        return None
    content = SETTINGS_FILE_TEMPLATE.format(secret_key=secrets.token_urlsafe(32),
                                            admin_token=secrets.token_urlsafe(32))
    try:
        fd = os.open(settings_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        reason = not_private_reason(settings_file, parents=True)
        if reason is not None:
            print(f'mscolab: "{settings_file}" exists already and {reason}: don\'t use it.', file=sys.stderr)
        else:
            print(f'mscolab: "{settings_file}" exists already, it is not overwritten.\n{use_it}', file=sys.stderr)
        return None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fobj:
            fobj.write(content)
    except BaseException:
        # an empty or partly written file would block the next try, or fail at import
        settings_file.unlink(missing_ok=True)
        raise
    print(f'Created "{settings_file}" with random keys. Replace them with keys of your own before others can '
          f'reach the server.\n{use_it}')
    if os.name == "nt":
        print("The file has the permissions of its directory: keep it in a directory only you can read.")
    return settings_file


def handle_mscolab_certificate_init():
    print('generating CRTs for the mscolab server......')

    try:
        cmd = ["openssl", "req", "-newkey", "rsa:4096", "-keyout",
               os.path.join(current_app.config['SSO_DIR'], "key_mscolab.key"),
               "-nodes", "-x509", "-days", "365", "-batch", "-subj",
               "/CN=localhost", "-out", os.path.join(current_app.config['SSO_DIR'],
                                                     "crt_mscolab.crt")]
        subprocess.run(cmd, check=True)  # nosec B603  # fixed admin command, list without shell
        logging.info("generated CRTs for the mscolab server.")
        return True
    except subprocess.CalledProcessError as error:
        print(f"Error while generating CRTs for the mscolab server: {error}")
        return False


def handle_local_idp_certificate_init():
    print('generating CRTs for the local identity provider......')

    try:
        cmd = ["openssl", "req", "-newkey", "rsa:4096", "-keyout",
               os.path.join(current_app.config['SSO_DIR'], "key_local_idp.key"),
               "-nodes", "-x509", "-days", "365", "-batch", "-subj",
               "/CN=localhost", "-out", os.path.join(current_app.config['SSO_DIR'], "crt_local_idp.crt")]
        subprocess.run(cmd, check=True)  # nosec B603  # fixed admin command, list without shell
        logging.info("generated CRTs for the local identity provider")
        return True
    except subprocess.CalledProcessError as error:
        print(f"Error while generated CRTs for the local identity provider: {error}")
        return False


def handle_mscolab_backend_yaml_init():
    saml_2_backend_yaml_content = """name: Saml2
config:
  entityid_endpoint: true
  mirror_force_authn: no
  memorize_idp: no
  use_memorized_idp_when_force_authn: no
  send_requester_id: no
  enable_metadata_reload: no

  # SP Configuration for localhost_test_idp
  localhost_test_idp:
    name: "MSS Colab Server - Testing IDP(localhost)"
    description: "MSS Collaboration Server with Testing IDP(localhost)"
    key_file: path/to/key_sp.key # Will be set from the mscolab server
    cert_file: path/to/crt_sp.crt # Will be set from the mscolab server
    verify_ssl_cert: true # Specifies if the SSL certificates should be verified.
    organization: {display_name: Open-MSS, name: Mission Support System, url: 'https://open-mss.github.io/about/'}
    contact_person:
    - {contact_type: technical, email_address: technical@example.com, given_name: Technical}
    - {contact_type: support, email_address: support@example.com, given_name: Support}

    metadata:
      local: [path/to/idp.xml] # Will be set from the mscolab server

    entityid: http://localhost:5000/proxy_saml2_backend.xml
    accepted_time_diff: 60
    service:
      sp:
        ui_info:
          display_name:
            - lang: en
              text: "Open MSS"
          description:
            - lang: en
              text: "Mission Support System"
          information_url:
            - lang: en
              text: "https://open-mss.github.io/about/"
          privacy_statement_url:
            - lang: en
              text: "https://open-mss.github.io/about/"
          keywords:
            - lang: en
              text: ["MSS"]
            - lang: en
              text: ["OpenMSS"]
          logo:
            text: "https://open-mss.github.io/assets/logo.png"
            width: "100"
            height: "100"
        authn_requests_signed: true
        want_response_signed: true
        want_assertions_signed: true
        allow_unknown_attributes: true
        # only responses to a login request of this server, see mslib.mscolab.auth.OutstandingSamlRequests
        allow_unsolicited: false
        endpoints:
          assertion_consumer_service:
            - [http://localhost:8083/localhost_test_idp/acs/post, 'urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST']
            - [http://localhost:8083/localhost_test_idp/acs/redirect,
            'urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect']
          discovery_response:
          - [<base_url>/<name>/disco, 'urn:oasis:names:tc:SAML:profiles:SSO:idp-discovery-protocol']
        name_id_format: 'urn:oasis:names:tc:SAML:2.0:nameid-format:transient'
        name_id_format_allow_create: true


  # # SP Configuration for IDP 2
  # sp_config_idp_2:
  #   name: "MSS Colab Server - Testing IDP(localhost)"
  #   description: "MSS Collaboration Server with Testing IDP(localhost)"
  #   key_file: mslib/mscolab/app/key_sp.key
  #   cert_file: mslib/mscolab/app/crt_sp.crt
  #   organization: {display_name: Open-MSS, name: Mission Support System, url: 'https://open-mss.github.io/about/'}
  #   contact_person:
  #   - {contact_type: technical, email_address: technical@example.com, given_name: Technical}
  #   - {contact_type: support, email_address: support@example.com, given_name: Support}

  #   metadata:
  #     local: [mslib/mscolab/app/idp.xml]

  #   entityid: http://localhost:5000/proxy_saml2_backend.xml
  #   accepted_time_diff: 60
  #   service:
  #     sp:
  #       ui_info:
  #         display_name:
  #           - lang: en
  #             text: "Open MSS"
  #         description:
  #           - lang: en
  #             text: "Mission Support System"
  #         information_url:
  #           - lang: en
  #             text: "https://open-mss.github.io/about/"
  #         privacy_statement_url:
  #           - lang: en
  #             text: "https://open-mss.github.io/about/"
  #         keywords:
  #           - lang: en
  #             text: ["MSS"]
  #           - lang: en
  #             text: ["OpenMSS"]
  #         logo:
  #           text: "https://open-mss.github.io/assets/logo.png"
  #           width: "100"
  #           height: "100"
  #       authn_requests_signed: true
  #       want_response_signed: true
  #       want_assertions_signed: true
  #       allow_unknown_attributes: true
  #       allow_unsolicited: false
  #       endpoints:
  #         assertion_consumer_service:
  #           - [http://localhost:8083/idp2/acs/post, 'urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST']
  #           - [http://localhost:8083/idp2/acs/redirect, 'urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect']
  #         discovery_response:
  #         - [<base_url>/<name>/disco, 'urn:oasis:names:tc:SAML:profiles:SSO:idp-discovery-protocol']
  #       name_id_format: 'urn:oasis:names:tc:SAML:2.0:nameid-format:transient'
  #       name_id_format_allow_create: true
"""
    try:
        file_path = os.path.join(current_app.config['SSO_DIR'], "mss_saml2_backend.yaml")
        with open(file_path, "w", encoding="utf-8") as file:
            file.write(saml_2_backend_yaml_content)
        return True
    except (FileNotFoundError, PermissionError) as error:
        print(f"Error while generated backend .yaml for the local mscolabserver: {error}")
        return False


def handle_mscolab_metadata_init(repo_exists):
    """
        This will generate necessary metada data file for sso in mscolab through localhost idp

        Before running this function:
        - Ensure that USE_SAML2 is set to True.
        - Generate the necessary keys and certificates and configure them in the .yaml
        file for the local IDP.
    """
    print('generating metadata file for the mscolab server')

    try:
        command = ["python", os.path.join("mslib", "mscolab", "mscolab.py"),
                   "start"] if repo_exists else ["mscolab", "start"]
        process = subprocess.Popen(command)  # nosec B603  # list without shell; PATH python, relative path: follow-up
        cmd_curl = ["curl", "--retry", "5", "--retry-connrefused", "--retry-delay", "3",
                    "http://localhost:8083/metadata/localhost_test_idp",
                    "-o", os.path.join(current_app.config['SSO_DIR'], "metadata_sp.xml")]
        subprocess.run(cmd_curl, check=True)  # nosec B603  # fixed admin command, list without shell
        process.terminate()
        logging.info('mscolab metadata file generated succesfully')
        return True

    except subprocess.CalledProcessError as error:
        print(f"Error while generating metadata file for the mscolab server: {error}")
        return False


def handle_local_idp_metadata_init(repo_exists):
    print('generating metadata for localhost identity provider')

    try:
        if os.path.exists(os.path.join(current_app.config['SSO_DIR'], "idp.xml")):
            os.remove(os.path.join(current_app.config['SSO_DIR'], "idp.xml"))

        idp_conf_path = os.path.join("mslib", "msidp", "idp_conf.py")

        if not repo_exists:
            import site
            site_packages_path = site.getsitepackages()[0]
            idp_conf_path = os.path.join(site_packages_path, "mslib", "msidp", "idp_conf.py")

        cmd = ["make_metadata", idp_conf_path]

        with open(os.path.join(current_app.config['SSO_DIR'], "idp.xml"),
                  "w", encoding="utf-8") as output_file:
            subprocess.run(cmd, stdout=output_file, check=True)  # nosec B603  # fixed admin command, list without shell
        logging.info("idp metadata file generated successfully")
        return True
    except subprocess.CalledProcessError as error:
        # Delete the idp.xml file when the subprocess fails
        if os.path.exists(os.path.join(current_app.config['SSO_DIR'], "idp.xml")):
            os.remove(os.path.join(current_app.config['SSO_DIR'], "idp.xml"))
        print(f"Error while generating metadata for localhost identity provider: {error}")
        return False


def handle_sso_crts_init():
    """
        This will generate necessary CRTs files for sso in mscolab through localhost idp
    """
    print("\n\nmscolab sso conf initiating......")
    if os.path.exists(current_app.config['SSO_DIR']):
        shutil.rmtree(current_app.config['SSO_DIR'])
    create_files()
    if not handle_mscolab_certificate_init():
        print('Error while handling mscolab certificate.')
        return

    if not handle_local_idp_certificate_init():
        print('Error while handling local idp certificate.')
        return

    if not handle_mscolab_backend_yaml_init():
        print('Error while handling mscolab backend YAML.')
        return

    print('\n\nAll CRTs and mscolab backend saml files generated successfully !')


def handle_sso_metadata_init(repo_exists):
    print('\n\ngenerating metadata files.......')
    if not handle_mscolab_metadata_init(repo_exists):
        print('Error while handling mscolab metadata.')
        return

    if not handle_local_idp_metadata_init(repo_exists):
        print('Error while handling idp metadata.')
        return

    print("\n\nALl necessary metadata files generated successfully")


def main():
    try:
        _main()
    except (InsecureSecretError, BasicAuthSettingError) as ex:
        # a configuration error, no traceback
        print(f"mscolab: {ex}", file=sys.stderr)
        # MSCOLAB_SECRET_KEY wins over the settings, a new settings file wouldn't change a rejected one
        if (isinstance(ex, InsecureSecretError) and "mscolab_settings" not in sys.modules
                and not os.environ.get("MSCOLAB_SECRET_KEY", "").strip()):
            print('mscolab: no mscolab_settings found in your python path, "mscolab settings --init" creates one '
                  'with random keys', file=sys.stderr)
        sys.exit(1)


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-v", "--version", help="show version", action="store_true", default=False)

    subparsers = parser.add_subparsers(help='Available actions', dest='action')

    server_parser = subparsers.add_parser("start", help="Start the mscolab server")
    server_parser.add_argument("--debug", help="show debugging log messages on console", action="store_true",
                               default=False)
    server_parser.add_argument("--logfile", help="If set to a name log output goes to that file", dest="logfile",
                               default=None)

    settings_parser = subparsers.add_parser("settings", help="Create the settings of the mscolab server")
    settings_actions = settings_parser.add_mutually_exclusive_group(required=True)
    settings_actions.add_argument("--init", action="store_true",
                                  help="creates mscolab_settings.py with random keys, an existing one is kept")
    settings_parser.add_argument("--dir", default=os.path.join("~", "mss"),
                                 help="directory of the new mscolab_settings.py (default: %(default)s)")

    database_parser = subparsers.add_parser("db", help="Manage mscolab database")

    db_actions = database_parser.add_mutually_exclusive_group(required=True)
    db_actions.add_argument("--reset", help="Reset database", action="store_true")
    db_actions.add_argument("--seed", help="Seed database", action="store_true")
    db_actions.add_argument("--repair_references", action="store_true",
                            help="Repair rows that refer to a deleted user or operation; deletes rows of deleted "
                                 "operations, back up the database first")
    db_actions.add_argument("--users_by_file", type=argparse.FileType("r"),
                            help="adds users into database, fileformat: suggested_username  name   <email>")
    db_actions.add_argument("--delete_users_by_file", type=argparse.FileType("r"),
                            help="removes users from the database, fileformat: email")
    db_actions.add_argument("--default_operation",
                            help="adds all users into a default TEMPLATE operation",
                            action="store_true")
    db_actions.add_argument("--add_all_to_all_operation",
                            help="adds all users into all other operations",
                            action="store_true")

    database_parser.add_argument(
        "-y", "--yes",
        action="store_true",
        help="Skip confirmation prompt"
    )

    sso_conf_parser = subparsers.add_parser("sso_conf", help="single sign on process configurations")
    sso_conf_parser = sso_conf_parser.add_mutually_exclusive_group(required=True)
    sso_conf_parser.add_argument("--init_sso_crts",
                                 help="Generate all the essential CRTs required for the Single Sign-On process "
                                 "using the local Identity Provider",
                                 action="store_true")
    sso_conf_parser.add_argument("--init_sso_metadata", help="Generate all the essential metadata files required "
                                 "for the Single Sign-On process using the local Identity Provider",
                                 action="store_true")

    args = parser.parse_args()

    if args.version:
        print("***********************************************************************")
        print("\n            Mission Support System (MSS)\n")
        print("***********************************************************************")
        print("Documentation: http://mss.rtfd.io")
        print("Version:", __version__)
        sys.exit()

    try:
        _ = git.Repo(os.path.dirname(os.path.realpath(__file__)), search_parent_directories=True)
        repo_exists = True

    except git.exc.InvalidGitRepositoryError:
        repo_exists = False

    if args.action == "start":
        handle_start(args)

    elif args.action == "settings":
        if args.init and handle_settings_init(args.dir) is None:
            sys.exit(1)

    elif args.action == "db":
        with create_app().app_context():
            # e.g. for the first db --seed of an installation
            create_sqlite_database_dir()
            # a development database that ran an earlier state of the migration of the next release
            repair_schema()
            if args.reset:
                confirmation = confirm_action(
                    "Are you sure you want to reset the database? This would delete "
                    "all your data! (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    handle_db_reset()
            elif args.repair_references:
                confirmation = confirm_action(
                    "Are you sure you want to repair the database? This deletes the rows of deleted operations, "
                    "back up the database first (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    handle_db_repair_references()
            elif args.seed:
                confirmation = confirm_action(
                    "Are you sure you want to seed the database? Seeding will delete all your "
                    "existing data and replace it with seed data (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    handle_db_seed()
            elif args.users_by_file is not None:
                # fileformat: suggested_username  name   <email>
                confirmation = confirm_action(
                    "Are you sure you want to add users to the database? (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    for line in args.users_by_file.readlines():
                        info = line.split()
                        username = info[0]
                        fullname = info[1]
                        emailid = info[-1][1:-1]
                        password = secrets.token_hex(8)
                        add_user(emailid, username, password, fullname)
            elif args.default_operation:
                confirmation = confirm_action(
                    "Are you sure you want to add users to the default TEMPLATE operation? (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    # adds all users as collaborator on the operation TEMPLATE if not added, command can be repeated
                    add_all_users_default_operation(access_level='admin')
            elif args.add_all_to_all_operation:
                confirmation = confirm_action(
                    "Are you sure you want to add users to the ALL operations? (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    # adds all users to all Operations
                    add_all_users_to_all_operations()
            elif args.delete_users_by_file:
                confirmation = confirm_action(
                    "Are you sure you want to delete a user? (y/[n]):",
                    assume_yes=args.yes)
                if confirmation is True:
                    # deletes users from the db
                    for email in args.delete_users_by_file.readlines():
                        delete_user(email.strip())

    elif args.action == "sso_conf":
        with create_app().app_context():
            if args.init_sso_crts:
                confirmation = confirm_action(
                    "This will reset and initiation all CRTs and SAML yaml file as default. "
                    "Are you sure to continue? (y/[n]):")
                if confirmation is True:
                    handle_sso_crts_init()
            if args.init_sso_metadata:
                confirmation = confirm_action(
                    "Are you sure you executed --init_sso_crts before running this? (y/[n]):")
                if confirmation is True:
                    confirmation = confirm_action(
                        """
                        This will generate necessary metada data file for sso in mscolab through localhost idp

                        Before running this function:
                        - Ensure that USE_SAML2 is set to True.
                        - Generate the necessary keys and certificates and configure them in the .yaml
                        file for the local IDP.

                        Are you sure you set all correctly as per the documentation? (y/[n]):
                        """
                    )
                    if confirmation is True:
                        handle_sso_metadata_init(repo_exists)


if __name__ == '__main__':
    main()
