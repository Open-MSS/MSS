MSUI (Mission Support User Interface)
=====================================

The executable for the user interface application is "**msui**".
A short description of how to start the program is given by the --help option.
The program should open the main window of the user interface, from which you can
open further windows, including top view, side view and so on.

Configuration for the user interface is located in
"msui_settings.json". In this file, you can specify, for instance, the
default WMS URLs for the WMS client, the size of the local image cache
(the MSUI caches retrieved WMS images to accelerate repeated
retrievals), or the predefined locations that the user can select in
the table view.

A few options influencing the appearance of the displayed plots and
flight tracks (colours etc.) can be set directly in the user
interface (top view and side view).

.. _msui-configuration:

HINT Changes Version 12
-----------------------

Default storage directories now follow the XDG convention (via the `platformdirs`
library) instead of being hardcoded relative to your home directory:

 - ``data_dir`` (flight tracks, exported plots) now defaults to ``~/Documents/mss``
   instead of ``~/mssdata``.
 - The mscolab local operations mirror now has its own config key,
   ``mscolab_local_data_dir``, which defaults to your XDG data directory
   (e.g. ``~/.local/share/msui/mss`` on Linux) instead of ``~/mss``. If your
   msui_settings.json still had the old ``mss_dir`` key, it is renamed to
   ``mscolab_local_data_dir`` automatically the next time msui starts, and the
   previous file is kept as a ``.bak`` backup.

These are only the *default* locations used when a value isn't set. If you rely on
the previous defaults, e.g. because you already have flight tracks stored in
``~/mssdata`` or a local mscolab mirror in ``~/mss``, add the paths explicitly to
your msui_settings.json to keep using them::

    {
        "data_dir": "~/mssdata",
        "mscolab_local_data_dir": "~/mss"
    }

Existing files are never moved automatically.

HINT Changes Version 11
-----------------------

We have removed the `fs` library and the `conda-forge` package `fs_filepicker` by version 11.
Internally, we are now using `Pathlib` and `os.path`.

The change does not affect directories that use `~` to represent the home directory.
But we have dropped support for FS_URLs.

Configuration of MSUI
---------------------

The settings file msui_settings file includes configuration settings central to the entire
Mission Support User Interface (command: **msui**). Among others, define

 - available map projections
 - vertical section interpolation options
 - the lists of predefined web service URLs
 - predefined waypoints for the table view

If you don't have a msui_settings.json then default configuration is in place.

Store this msui_settings.json in a path, e.g. "$HOME/.config/msui"

The file could be loaded by the File Configuration dialog or
by the environment variable MSUI_SETTINGS pointing to your msui_settings.json.
While the configuration editor is open, the other msui windows are blocked: the editor saves all settings it
shows, and msui itself changes some of them, e.g. the lists of WMS servers.

**/$HOME/.config/msui/msui_settings.json**


.. literalinclude:: samples/config/msui/msui_settings.json.sample

Give paths in this file, e.g. :code:`data_dir`, as absolute paths and replace :code:`<user>` by your user
name. msui doesn't expand a path starting with "~" in this file, it uses the default value instead.

File I/O
........

The default data dir is predefined as a directory: `~/Documents/mss` (see :ref:`msui-configuration`).



Battery Mode
............

When running on battery mode, many laptops automatically switch to a power-saving profile. This profile is designed to conserve battery life by reducing the performance of hardware components, including the CPU and GPU. Power-saving settings may throttle the CPU speed, limit background tasks, or prioritize energy efficiency over performance.

As a result, applications that require significant computational resources to initialize may take longer to start in battery mode. The MSUI during its startup sequence could experience noticeable delays. The reduced CPU frequency and limited power allocation in power-saving mode directly impact the speed at which the application can load and initialize its processes.

This behavior is particularly pronounced in scenarios where the system has aggressive power-saving configurations or when running on low battery levels, as these conditions further limit the system's performance to extend runtime.

Additionally, different systems implement power-saving measures with varying levels of aggressiveness. Some devices might drastically reduce CPU clock speeds or disable processor cores to extend battery life, resulting in longer startup times for the MSUI.

MSColab Login and WWW-authentication
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
You can setup which accounts are used to login into MSColab and used for authenticate to the webservers.

A dictionary by Server-Url and username provide the username for logging into our services
(by http-auth request for WMS).

.. code:: text

   "MSS_auth": {
                  "http://www.your-server.de/forecasts": "authuser",
                  "http://www.your-mscolab-server.de": "your-email"
                },


All passwords are stored by using an OS-provided keyring after entering them
the first time. Also the token required for accessing the MSColab server will
be stored there. You can also use an OS-provided keyring app to set, change and delete passwords.

The login of a WMS is only sent to the server it was entered for. The capabilities of a WMS name the
address used for the maps (GetMap). msui sends the login with the map requests only when this address has
the same scheme, host and port as the address of the capabilities. Otherwise the maps are requested without
the login, and msui warns once per session. It also warns when the capabilities were loaded with https and
the maps are to be requested with http.

WMS server list
~~~~~~~~~~~~~~~
The list of WMS URLs of a view is its setting in the msui settings file (``default_WMS`` for the top view,
``default_VSEC_WMS`` for the side view, ``default_LSEC_WMS`` for the linear view), most recently used first.
All views of a kind show the same list, and every server loaded in a view is in its list, unless the settings file
can't be written (see below).
When the capabilities of a server load, also by autoplot, msui puts the server at the top of the list and saves
it. If the server answers from another address, e.g. with a trailing slash or after a redirect, that address
replaces the one entered, and views that loaded the server from the entered address unload it.
At startup the first server is selected.

To remove a server, open the list, highlight the URL, press Del or Backspace and confirm. All views of the kind
unload the server. The last server of a list can't be removed, as the settings file can't hold an empty list.
msui reads the list from the settings file before every change, so a list edited by hand is kept. Settings edited by
hand while msui runs take effect when msui next writes the settings file, e.g. when a WMS server loads. Once msui saved
a list, the user's settings file holds it, and changes to the default servers of later msui versions don't
change it. If the settings file can't be written, msui warns once and the list stays as it was.


MSUI Flight track import/export plugins
.......................................


MSS currently offers several import/export filters in the mslib.plugins.io module, which may serve
as an example for the definition of own plugins. Take care that added plugins use different file extensions.
They are listed below. The CSV plugin is enabled by default.
Enabling the experimental FliteStar text import plugin would require those lines in
the UI settings file:

.. code:: text

    "import_plugins": {
        "FliteStar": ["fls", "mslib.plugins.io.flitestar", "load_from_flitestar"]
    },


More details about Plugins on :ref:`msuiplugins`.


Web Proxy
.........

If you are in an area with a very low bandwidth you may consider to use a squid web proxy
and add those lines in your msui_settings pointing to the proxy server.

.. literalinclude:: samples/config/msui/snippets/proxies.sample


Caching
.......

For changing the default cache directory and behaviour to a named directory
you can use these parameters. If you use shared directories you may have to solve access rights.

.. literalinclude:: samples/config/msui/snippets/caching.sample


Data values in Table View
-------------------------

The Linear View shows the values of a data field along the flight path, as retrieved
from a WMS server. Enabling the *show data* checkbox of the Table View appends one
column per layer plotted in the Linear View of the same flight track, giving the exact
value at each waypoint. Waypoints for which the server provides no data, e.g. because
the aircraft is on the ground, stay empty.

The columns are refreshed with every plot of the Linear View and are removed when the
Linear View is closed.

As long as no Linear View provides data for the active flight track there is nothing to
show, hence the checkbox is unchecked and greyed out. Activating another flight track
therefore empties the columns first: the values the Linear View retrieved for the flight
track it does not plot any more are dropped, they would be outdated. The columns are
filled again with the plot of the newly activated flight track, which the Linear View
requests right away. The checkbox remembers your wish while it is greyed out,
so the columns come back on their own, also when you switch
back and forth between flight tracks.


Docking Widgets Configurations
------------------------------


Performance
...........

MSS may also roughly estimate the fuel consumption and thus range of the aircraft
neglecting weather conditions given a proper configuration file specifying the
aircraft performance. Such a file may be loaded using the 'performance settings' button
in Table View. The table shows the estimated time (UTC) at each waypoint. Edit the time of any
waypoint to shift the whole flight; all other times follow. Edit the remaining fuel of the first
waypoint to set the take-off fuel; the fuel at the other waypoints follows from the aircraft model.
Aircraft, empty weight, take-off fuel and take-off time are one set of performance settings for all
flight tracks, they are not stored in the flight track file. Switching to another flight track, e.g. to
compare flights of the same day, keeps them. Viewers of an MSColab operation can't edit the table:
they set the take-off time and fuel on a local flight track, the operation then uses them as well.
The aircraft performance is specified using tables given in the JSON format.
A basic configuration looks like the following file:

.. literalinclude:: samples/config/msui/performance_simple.json.sample

This example file assumes a constant speed of 400 nm/h and a constant fuel consumption of
2900 lbs/h irrespective of flight level changes. The take-off weight and the empty
weight of the aircraft are also given: loading the file sets the take-off fuel to their difference.
The empty weight may be adjusted in the performance settings after loading, which keeps the fuel.

The columns of the cruise table are aircraft weight (lbs), aircraft altitude (feet),
speed (nm/h), and fuel consumption (lbs/h). MSS bilinearily interpolates in aircraft
weight and altitude and extrapolates assuming a constant behaviour outside the given data.
The climb table specifies the aircraft performance when climbing up from 0 feet altitude,
while the descent table specifies the behaviour when descending down to 0 feet altitude.
The column headers are aircraft weight (lbs), aircraft altitude (feet), time spent (minutes),
distance required (nm), and fuel consumed (lbs). To compute the required data for a flight
level change, a bilinear interpolation in the table for current aircraft weight and the
two involved altitudes is performed and the difference of the resulting value is used in
the calculation.


Satellite Track Docking Widget
..............................

The TopView has a docking widget allowing the visualisation of satellite tracks.
A `web site <https://cloudsgate2.larc.nasa.gov/cgi-bin/predict/predict.cgi>`_ to generate the data for
such tracks is operated by NASA. The data can be downloaded as ASCII file that can be open by the docking
widget. An example file is located at
:download:`docs/samples/satellite_tracks/satellite_predictor.txt <samples/satellite_tracks/satellite_predictor.txt>`.



KML Overlay Docking Widget
..........................


The TopView has a docking widget that allows the visualization of KML files on top of the map.

This feature supports all *essential* elements of KML relevant to MSS' usage namely:

* Placemarks (*present in Folder/ Document or otherwise*)
* Style (LineStyle & PolyStyle)
* Geometries defined in KML such as

   - Point
   - LineString
   - LinearRing
   - Polygon (*Inner and Outer Rings*)
   - MultiGeometries (*MultiPoint, MultiLineString, MultiPolygon*)
   - Geometry Collection (*combination of various types of MultiGeometries*)


The KML Support has been enhanced to parse all legal KML Files, and a clear visualization
on the map, with the relevant geometries and styles.

The KML Interface now supports display of multiple KML Files simultaneously, with easy to use Buttons such
as 'Add KML Files', 'Remove File', 'Select/ Unselect All Files' for the user's benefit.

A Check/ Uncheck feature allows users to display/hide individual plots on the map, at the User's leisure.

A **KML Customize Option** improves the User Experience by allowing user to customize the colour & linewidth
of each of the KML Files displayed, realtime. This allows for better understanding of the map and the plots.
(*The Customize Option can be accessed for each file, by double clicking on the name of that file in the list.*)

The 'Merge KML Files' Button allows users to combine all the displayed plotted files, to be *combined* into a
single KML File 'output.kml', which will be present in the last working directory of the user.


*Have to head out somewhere? Important KML Files open?*
Close the software with ease of mind. Next time you open your software, all your work will be present, right where
you left it! KML Overlay supports **Saving Open files** so that you can jump back in, anytime!


KML Examples
~~~~~~~~~~~~

Curious to test out some KML Files? We have a vibrant sample collection ready just for this!

Example KML Files are located at :

* Displays LineString :download:`docs/samples/kml/line.kml <samples/kml/line.kml>`
* Displays Point & Polygon :download:`docs/samples/kml/folder.kml <samples/kml/folder.kml>`
* Displays Polygon :download:`docs/samples/kml/color.kml <samples/kml/color.kml>`
* Displays Style (*The green blob with the Airport*) :download:`docs/samples/kml/style.kml <samples/kml/style.kml>`
* Displays Area in South America (*Points, LineStrings, Polygons*) :download:`docs/samples/kml/features.kml <samples/kml/features.kml>`
* Displays the World Map (*MultiPolygon*) :download:`docs/samples/kml/World_Map.kml <samples/kml/World_Map.kml>`
* Displays Square Fractal plot in North America (*Polygon Rings*) :download:`docs/samples/kml/polygon_inner.kml <samples/kml/polygon_inner.kml>`
* Displays parallel lines in south-west Scotland (*MultiLineStrings*) :download:`docs/samples/kml/Multilinestrings.kml <samples/kml/Multilinestrings.kml>`
* Displays Geometry Collection in Adelaide, Australia  :download:`docs/samples/kml/geometry_collection.kml <samples/kml/geometry_collection.kml>`



Multiple Flightpath Dockwidget
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~


The topview has a dockwidget allowing to plot multiple flighttracks/operations on top of map.
It lists the local flight tracks and the operations of the main window's lists, and follows the category filter there.

New flightpaths can be added or removed, and a clear visualization on map, with
relevant geometries and styles.

The multiple flightpath dockwidget interface supports display of multiple flighttracks on map simultaneously,
with a check box to display/hide individual plots on map.

Activated flighttrack/operation is shown in bold letters and can't be unchecked.

"Change Linewidth" and "Change Color" button improves the User experience by allowing user to customize
color & linewidth of each of flightpath displayed, realtime. This allows for better understanding of map and
flightpath.

For Activated Flightpath, use "options" menu on topview interface.

Remote sensing Docking Widget
.............................

The TopView has a docking widget that allows the visualization of remote sensing related features.
It may visualize the position of tangent points of limb sounders and can overlay the flight path with colours
according to the relative position of sun, moon, and some planets (to either avoid or seek out alignments).
The positions are computed by the skyfield python package from the JPL ephemeris de421
(`see here for more information <https://rhodesmill.org/skyfield/files.html>`_), which the skyfield-data package
provides and which is valid until 2053. The time scale comes from the tables bundled with skyfield. Nothing is
downloaded.



publicly accessible WMS Servers
-------------------------------

Some examples for publicly accessible WMS Servers

 * http://osmwms.itc-halle.de/maps/osmfree
 * http://ows.terrestris.de/osm/service
 * http://eumetview.eumetsat.int/geoserver/wms
 * https://apps.ecmwf.int/wms/?token=public
 * https://maps.dwd.de/geoserver/wms
