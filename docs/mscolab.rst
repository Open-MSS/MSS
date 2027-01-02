MSColab - A Flight Path Collaboration Platform
==============================================

Mscolab has been developed to make MSS workable in a collaborative environment, with additional features such as
chat-messages, keeping track of the made changes, permissions of the collaborators.

.. _mscolab:

Configuring Your MSColab Server
-------------------------------
The mscolab server comes with a default configuration, built on top of :code:`sqlite3`. One can override these settings by making a copy
of the following file in a location in :code:`$PYTHONPATH`.

Description of the variables can be found in comments.

**mscolab_settings.py**

 .. literalinclude:: samples/config/mscolab/mscolab_settings.py.sample

:code:`SECRET_KEY` signs the login tokens, so anyone who knows it can log in as any user. Use a random key of
your own with at least 32 characters, e.g. from :code:`python -c "import secrets; print(secrets.token_urlsafe(32))"`,
and pass it in the environment variable :code:`MSCOLAB_SECRET_KEY`, which wins over :code:`SECRET_KEY` in
mscolab_settings.py. There is no default: the server and the :code:`mscolab` command refuse to start without a key,
with a shorter key, with fewer than 10 different characters or with :code:`'MySecretKey'` from earlier versions of
this sample. All processes of the server, e.g. gunicorn workers, have to use the same key. :code:`ADMIN_TOKEN`, if
you set it, needs at least 16 characters.

To try out a server, :code:`mscolab settings --init` creates a mscolab_settings.py with a random :code:`SECRET_KEY`
and :code:`ADMIN_TOKEN` in :code:`~/mss` (another directory with :code:`--dir`). On Linux and macOS only you can
read it; on Windows it gets the permissions of its directory, so keep it in a directory only you can read, like the
default in your profile. It never overwrites an existing file. On Linux and macOS it refuses a directory or an
existing file that someone else owns or can write to, and a directory inside one where others could replace it,
also behind a link: everything in a directory of the python path can run as your code. Add its directory to your
python path, e.g. :code:`export PYTHONPATH=~/mss`. Replace the keys with keys of your own before others can reach the server.

.. _configuration-mscolab:

Protecting Login
................
The login to the MSColab server can be protected by an additional auth method.

 .. literalinclude:: samples/config/mscolab/mscolab_auth.py.sample

Make a copy of the above file, rename it to mscolab_auth.py, make the necessary changes in the file and add it to your $PYTHONPATH.
It is used with :code:`ENABLE_BASIC_HTTP_AUTHENTICATION = True` in mscolab_settings.py. The passwords are stored as
argon2 hashes; :code:`python -m mslib.utils.basic_auth` asks for a password and prints its hash. MD5 digests of the
password, as recommended by earlier versions, still work, but the server logs a warning, because they can be cracked
quickly. Replace them by argon2 hashes.

Steps to Run MSColab Server
---------------------------
  - The MSColab server comes included in the MSS python package.
  - The server needs a :code:`SECRET_KEY`, see above; :code:`mscolab settings --init` creates settings with a
    random key for trying it out.
  - When you run the MSColab server for the first time after installing MSS, the database is initialized.
  - To start the server run :code:`mscolab start`.
  - If you ever want to reset or add dummy data to your database you can use the commands :code:`mscolab db --reset` and :code:`mscolab db --seed` respectively.
    The seed data creates example users (e.g. :code:`a`, :code:`test1`, :code:`mscolab_user`) whose passwords are known
    (their user name or :code:`password`, see :code:`mslib/mscolab/seed.py`): use it only on a server for trying things
    out, never on one others can reach.

    Both commands support a :code:`--yes` (or :code:`-y`) flag to skip the interactive
    confirmation prompt. This is useful for non-interactive usage such as CI pipelines
    or tutorial scripts.

    Examples::

      mscolab db --reset --yes
      mscolab db --seed --yes



Notes for server administrators
-------------------------------

If you're configuring mscolab server, there is a manage users GUI to add or manage users to a operation.
There is a command line tool available with the installation of mss, :code:`mscolab`. It can import users to the database
and can handle joins to operations.

Make a text file with the following format to import many users to the mscolab database

 .. code-block:: text

  suggested_username name <email>
  suggested_username2 name2 <email2>

 .. code-block:: text

  $ mscolab db --users_by_file /path/to/file

After executed you get information to exchange with users.

 .. code-block:: text

  Are you sure you want to add users to the database? (y/[n]):
  y
  Userdata: email suggested_username 30736d0350c9b886

  Userdata: email2 suggested_username2 342434de34904303


Further options can be listed by `mscolab db -h`

User Groups for Operations
..........................
When you want to use same set of users for different operations using same category
you can do this by setting up users in a special operation.

On a given category for an operation ending with GROUP_POSTFIX
e.g. on a category = Tex it will look for TexGroup.
All users in that TexGroup operation are set to all operations of that category
having same roles as in the TexGroup.

The default ::

    GROUP_POSTFIX = "Group"


User verification by email
..........................

With setting of `MAIL_ENABLED = True` you have to set further options in the mscolab_settings.py. These are
parameters of `flask-mail` ::

        # enable verification by Mail
        MAIL_ENABLED = True

        # the address users reach the server under; links in emails are built from it
        PUBLIC_URL = 'https://mscolab.example.org'

        # mail settings
        MAIL_SERVER = 'localhost'
        MAIL_PORT = 465
        MAIL_USE_TLS = False
        MAIL_USE_SSL = True

        # mail authentication
        MAIL_USERNAME = os.environ.get('APP_MAIL_USERNAME')
        MAIL_PASSWORD = os.environ.get('APP_MAIL_PASSWORD')

        # the address the emails are sent from
        MAIL_DEFAULT_SENDER = 'MSS@localhost'

A new user gets an email with an url including a token to become verified on the mscolab server. After the verification
she can login.
If an existing user does not remember the password, she can reset the password by sending an email to the user's email
address and using the token that the system sent along with the email.

The links in these emails are built from :code:`PUBLIC_URL`, not from the address of the request, so they always point
to your server. The server doesn't start with :code:`MAIL_ENABLED = True` and without a :code:`PUBLIC_URL` with scheme
and host, or without :code:`MAIL_DEFAULT_SENDER`. If an email can't be sent, e.g. because the mail server can't be
reached, the error is logged: a new registration is undone and the user is asked to try again later, a password reset
request says that the email could not be sent.

An account whose email address is not confirmed can't log in while :code:`MAIL_ENABLED` is set, e.g. because the
confirmation link expired (it is valid for one hour) or because the account was created while the server sent no
emails. On the page :code:`/resend_confirmation` its user gets a new confirmation email, msui links this page after a
failed login. A password reset confirms the email address as well. So when you switch :code:`MAIL_ENABLED` on for a
server with existing accounts, every user has to confirm the email address once. If a reverse proxy serves MSColab below a path and removes that path before passing the request on, e.g.
:code:`https://example.org/mscolab`, use the address with the path as :code:`PUBLIC_URL`. If MSColab itself runs below
the path (:code:`SCRIPT_NAME`), use only scheme and host. A password reset link can be used once and is valid for one
day.

Login tokens
............

msui gets a login token from the server when the user logs in. It is valid for 10 days, :code:`EXPIRATION` in
mscolab_settings.py sets another lifetime in seconds. "Log out everywhere" in the user menu of msui makes all earlier
tokens of the user invalid: every msui of the user has to log in again. A password reset does the same.

msui sends the token of GET requests in the header :code:`X-MSColab-Token`, so it doesn't end up in access logs; a
reverse proxy in front of the server has to pass this header on, which nginx does by default.

After a device got lost, reset the password: msui stores the password in the keyring of the device, so "Log out
everywhere" alone doesn't keep the device out, it can log in again. The profile dialog of msui has a "Reset Password"
button, and the login dialog shows a link after a wrong password; both open the page of the server where you request
the reset email. This needs :code:`MAIL_ENABLED`: the server tells msui whether it sends emails, and without them msui
disables the button and the login dialog asks to contact the administrator of the server instead.

The socket.io loggers (:code:`SOCKETIO_LOGGER`, :code:`ENGINEIO_LOGGER`) log every received message with its content,
including the login token. Only enable them for debugging and treat such logs as secret.

Instructions to use mscolab wsgi
................................

Create a file called :code:`server.py` having these lines::

  from mslib.mscolab.server import create_server_app

  app = create_server_app()

Then install gunicorn by pixi into the environment of MSS, gunicorn has to import mslib. For a global installed MSS::

  $ pixi global add --environment mss gunicorn --expose gunicorn=gunicorn

for MSS installed in a project, then use gunicorn in its :code:`pixi shell`::

  $ cd MSS
  $ pixi add gunicorn


and start the server with your secret key (see :code:`SECRET_KEY` above) by::

  $ export MSCOLAB_SECRET_KEY='<your key>'
  $ gunicorn -b 127.0.0.1:8087 -w 1 --threads 100 server:app

The socket.io server of MSColab runs in threads, so use one worker process with many threads. Bind it to 127.0.0.1
when a proxy on the same host serves it to the network.

For further options read `<https://flask.palletsprojects.com/en/stable/deploying/gunicorn/>`_ and
`<https://flask-socketio.readthedocs.io/en/latest/deployment.html#gunicorn-web-server>`_

If you want to use nginx to proxy this gunicorn server have a look on the example
:download:`mss_proxy.conf <samples/nginx/sites-available/mss_proxy.conf>`.

The :code:`mscolab` command notifies the running server about changes through the endpoint
:code:`/internal_notify`, e.g. when it deletes users. The server accepts it only from localhost and with the
:code:`ADMIN_TOKEN` of mscolab_settings.py. Behind a proxy on the same host every request comes from localhost,
so there only the :code:`ADMIN_TOKEN` protects this endpoint: set a long random :code:`ADMIN_TOKEN` of your own and
keep it secret. You can also keep the endpoint off the network: let :code:`SERVER_URL` in mscolab_settings.py point
directly to the server, e.g. :code:`http://127.0.0.1:8087`, and refuse the endpoint in the proxy, for nginx::

  location = /internal_notify {
    return 404;
  }

Backup Data Base
................

MSColab stores permissions in the database, but keeps flight tracks and uploads on disk.
Restoring only the database can give an old operation's members access to a newer track
if the operation path has been reused.

These steps cover the database, operation repositories and uploads. For SAML installations,
back up and restore ``SSO_DIR`` separately. Restrict access to the backup because it can
contain private keys.

The paths below assume the built-in defaults. The sample ``mscolab_settings.py`` sets
``BASE_DIR`` to the directory containing the settings file. Check your active configuration
and adjust the paths before running the commands.

**Backup** (SQLite or PostgreSQL):

#. Stop MSColab and any other writers. Keep them stopped until the backup is complete.
#. Back up the database configured by ``SQLALCHEMY_DATABASE_URI`` as shown below.
#. Copy ``OPERATIONS_DATA`` and ``UPLOAD_FOLDER`` into the same backup set. The built-in
   paths are ``~/mss/colabdata/filedata`` and ``~/mss/colabdata/uploads``, respectively.
   Include the hidden ``.git`` directories of the repositories created by MSColab.
#. Preserve symbolic links to operation directories. For each external target, record
   its path and back up the entire target repository, including its Git history.

MSColab creates standalone repositories. If you have configured a linked Git worktree
yourself, also preserve its ``.git`` file and the main repository, including the worktree
metadata in ``.git/worktrees``.

**Recovery** (SQLite or PostgreSQL):

#. Stop MSColab and any other processes using the database or files.
   Save the current database separately and move both current directories aside so you can roll back.
#. Restore the database and both directories from the same backup set. Restore the files
   into empty locations at the configured paths, preserving ownership and permissions.
#. Move any existing external targets aside and restore the saved repositories to their
   original paths, including any main repository saved above. Check that each link
   resolves and that you can read the operation's Git history.
#. Restart MSColab only after verifying the database, tracks and uploads.

For SQLite, use the `sqlite3 command-line shell <https://www.sqlite.org/cli.html>`_.
Use a new backup filename. The following example uses the default database path and restricts access
to the new backup to its owner. The ``umask`` does not change permissions on an existing file::

    (
        umask 077
        sqlite3 -readonly "$HOME/mss/colabdata/mscolab.db" ".backup '$HOME/mscolab-backup.db'"
    )

Keep MSColab stopped during recovery. The following commands copy the backup to a
temporary database and run ``PRAGMA integrity_check`` before restoring the checked copy.
The subshell returns a nonzero status if the backup is missing or empty, a command
fails or the integrity check reports a problem::

    (
        umask 077
        backup="$HOME/mscolab-backup.db"
        if [ ! -f "$backup" ] || [ ! -s "$backup" ]; then
            echo "Backup file missing or empty. Database was not restored." >&2
            exit 1
        fi

        tmp=$(mktemp "${TMPDIR:-/tmp}/mscolab.XXXXXXXX") || exit 1
        trap 'rm -f "$tmp"' EXIT
        sqlite3 -readonly "$backup" ".backup '$tmp'" || exit 1
        result=$(sqlite3 "$tmp" "PRAGMA integrity_check;") || exit 1
        if [ "$result" != "ok" ]; then
            echo "Integrity check failed. Database was not restored." >&2
            exit 1
        fi
        sqlite3 "$HOME/mss/colabdata/mscolab.db" ".restore '$tmp'"
    )

For PostgreSQL, ``pg_dump`` and ``psql`` do not read ``mscolab_settings.py``. In both
the shell and the cron job, set the
`connection environment variables <https://www.postgresql.org/docs/current/libpq-envars.html>`_
to match ``SQLALCHEMY_DATABASE_URI``. Set ``PGHOST``, ``PGPORT`` and ``PGUSER`` for the host,
port and user. Carry over any TLS settings as well. For example, if the URI specifies
``sslmode=verify-full`` and ``sslrootcert``, set ``PGSSLMODE=verify-full`` and point
``PGSSLROOTCERT`` to the same root certificate file.

If a password is required, use the
`password file <https://www.postgresql.org/docs/current/libpq-pgpass.html>`_
of the account running the command.

PostgreSQL dumps contain email addresses and password hashes. Use a new filename so
``umask 077`` restricts the dump to its owner. To back up the ``mscolab`` database,
run `pg_dump <https://www.postgresql.org/docs/current/app-pgdump.html>`_::

    (
        umask 077
        pg_dump -d mscolab -f output.sql
    )

Create an empty PostgreSQL database (named ``mscolab_restored`` in this example), then restore the same dump
with `psql <https://www.postgresql.org/docs/current/app-psql.html>`_::

    psql -d mscolab_restored -v ON_ERROR_STOP=1 -f output.sql

Before restarting MSColab, update ``SQLALCHEMY_DATABASE_URI`` in ``mscolab_settings.py`` to point
to ``mscolab_restored`` and verify that the matching files are in place.

The following cron script dumps the database while MSColab is running. It does not
capture matching operation files and uploads. For a matching backup set, follow the steps
above with all writers stopped.

Use the database name from ``SQLALCHEMY_DATABASE_URI`` in the script. If you switch
to ``mscolab_restored``, change ``-d mscolab`` to ``-d mscolab_restored``::

    #!/bin/bash
    umask 077
    timestamp=$(date +%Y%m%d_%H%M)
    pg_dump -d mscolab -f "/home/mscolab/dump/$timestamp.sql"


Database Migration from Version 8 or 9
......................................

From v10 onwards MSColab uses `Flask-Migrate <https://flask-migrate.readthedocs.io/en/latest/>` to automatically deal with database migrations.
To upgrade from v8 or v9 a recreation of the database and subsequent copy of existing data is necessary.
To do this follow these steps:

#. Stop MSColab completely, no process interacting with the MSColab database should remain running
#. **Make a backup of your existing database**
#. Set ``SQLALCHEMY_DATABASE_URI_TO_MIGRATE_FROM`` to your existing database
#. Set ``SQLALCHEMY_DATABASE_URI`` to a new database
#. If you are not using SQLite: create the new database
#. Start MSColab
#. Check that everything was migrated successfully
#. Unset ``SQLALCHEMY_DATABASE_URI_TO_MIGRATE_FROM``

If you want to keep using your old database URI you can first rename your existing database so that it has a different URI
and just set ``SQLALCHEMY_DATABASE_URI_TO_MIGRATE_FROM`` to that.


Database Upgrade to Version 12
..............................

**Make a backup of your database before the first start of MSColab 12.** Its migration enforces the foreign keys
of the database, also on SQLite, and repairs the rows that older versions left behind when a user or an
operation was deleted:

- chat messages and flight track changes of a deleted user stay in their operations, shown as from a deleted user;
- permissions, chat messages and flight track changes of a deleted operation are deleted;
- a reply to a deleted chat message stays, as a message of its own.

Operations whose creator was deleted by an earlier version have no creator: the migration makes their admin
who is a member longest the creator. The log names the ids of every row the migration changes. A later server start changes no rows: if a database
still has such rows, e.g. one that ran a development state of 12.0.0, the server warns at its start; repair them
after a backup with ``mscolab db --repair_references``.


Steps to use the MSColab UI features
------------------------------------

To get access to the mscolab feature click Connect.


User based features
....................
  - A user can register and login.
  - A user can also delete his/her account. The account and its permissions are deleted; its chat messages and
    flight track changes stay in their operations, shown as from a deleted user, without the name. An operation the
    user created goes to its admin who is a member longest, the chat says so without naming the deleted user. An
    operation without other members is deleted. One with members but without an admin stays without creator.
    Servers that publish a privacy policy should mention that the messages and changes of a deleted account stay.

Operation based features
........................

  - In MSColab, each flight track is referred to as an operation.
  - An operation can be created by a user, once he/she has logged in.
  - The users can either select a starting FTML file while creating the operation or can later import a FTML file to the operation.
  - All the operations the user has created or has been added to can be found in Mscolab's main window along with the user's access level.
  - To start working on an operation the user needs to select it which enables all the operation related buttons.
  - Any change made to an operation by a user will be shared with everyone in real-time unless `Work Locally` is turned on.(More on this later)
  - Operations can be manually archived to remove them from normal view without having to delete them.
    They can be found again in the Archive view, where they can be unarchived for further use.

Operation Permissions
.....................

There are 4 different access levels of user:


  - **Creator**

    Creator is the user who creates the operation, they have all the rights which ‘admins’ have.
    Additionally, they can delete the operation, make administrators and revoke administrators’ status.

  - **Admins**

    Admins can add users to the operation and can update their access levels. They can also view the version history of the operation and revert to a previous version if need arises.
    They have all the capabilities of a collaborator.

  - **Collaborators**

    Collaborators can make changes to the operation and have access to the chat room. Additionally, they can view the version history of the operation.

  - **Viewer**

    Viewers can only view the flight track and have the least amount of access.

All the changes to users’ permission are in real-time.


Adding Users To Your Operation
..............................

To add users to a operation, you need to be the admin or creator of that operation. Select the desired operation and click on the `Manage Users` button in Mscolab's main window.
An admin window will open where you can manage the permission of all the users in bulk by selecting multiple users at once and add, updating or deleting their access to the operation.
If you have another operation and want to have the same users as on that operation you can use the `Clone Permissions` option in the admin window to quickly add all the users of a operation to your selected one.


Chatting With Operation Members
...............................

If a user has the permission of collaborator or above, they can use the chat window in Mscolab. You can send normal text messages or use markdown to format them.
The currently supported markdown syntax is:

- # : Headings
- \*\*text\*\* : Bold text
- \*text\* : Italicise Text
- [text](link) : Add hyper-link to text

Only http and https links can be opened from the chat, after you have confirmed their target. A link without scheme,
e.g. www.example.org, is opened with https. Other links, e.g. ftp: or mailto:, are shown as text.

You can use the `Preview` button to see how your text is formatted before sending it.

There is also support for image/document upload. You can set the upload size limit with ``MAX_UPLOAD_SIZE`` in the
mscolab_settings.py file. The default limit is 2 MiB. Any other request, e.g. creating an operation from a large
flight track, is limited by ``MAX_CONTENT_LENGTH``, by default 16 MiB. A single form field is limited by Flask's
``MAX_FORM_MEMORY_SIZE``, by default 500 kB; only the flight track of a new operation may be as large as the whole
request. Without a ``MAX_CONTENT_LENGTH`` (``None``) requests are not limited, but form fields, also the flight
track, are limited by ``MAX_FORM_MEMORY_SIZE``.

Only files with an extension of ``MSCOLAB_ATTACHMENT_EXTENSIONS`` can be sent as chat attachments. By default these are
flight tracks (ftml, csv, txt, kml, gpx), science data (nc, nc4, h5, json), documents (pdf, md, docx, xlsx, pptx, odt,
ods, odp), images (png, jpg, jpeg, gif, bmp, webp) and videos (mp4, mov). Files a browser or Windows can run, e.g. html,
svg or exe, office files with macros and archives are not accepted by default. Attachments are always served as
downloads. msui gets the accepted extensions and the upload limit from the server when it connects, offers these file
types when you attach a file and tells you before uploading when the server would refuse a file.

Right-clicking on a message would open a context-menu giving you options to copy, edit, delete or reply to a message.


Managing Operation Versions
...........................

If you have the access level of collaborator or higher to a operation you can view all the change history of the operation by clicking on the `Version History` button in Mscolab's main window.
A new version history window will be opened where you can view all the changes made to the operation and compare them with the current flight track by selecting a previous version.
You can also set names to important versions to keep track of all the important milestones.


Working Locally on an Operation
...............................

If you want to try out your changes on a operation without disturbing the common shared file. You can use the `Work Locally` toggle in the Mscolab main window.
You can turn that toggle on at any time which would send you into local work mode. In this mode you will have a copy of the operation on your system and all your changes will be made to this file.
Once you're done with all your local work and think you're ready to push your changes to everyone, you can use the `Save to Server` button.
This would prompt you with a dialog where you can compare your local flight track and the common flight track on the server and select what you would like to keep.
You can also fetch the common flight track to your local file at any time using the `Fetch from Server` button which prompts you with a similar dialog.
You can turn the `Work Locally` toggle off at any points and work on the common shared file on the server. All your local changes are saved and you can return to them at any point by toggling the checkbox back on.
