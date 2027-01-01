Autoplot configurations
-----------------------

The Autoplot docking widget of the Top View collects flights and WMS layers for plots and keeps this setup
in a configuration file, which can be loaded again later or used by mssautoplot. With a start time, an end time
and a time interval, "Download Plots" saves a plot of every flight and layer for each of these valid times.

  .. video:: ../videos/mp4/tutorial_autoplot.mp4
     :alt: Connect to the local MSColab server and log in.
           Activate the operation "one" and open the TopView (CTRL+H).
           After clicking on "(select to open control)", click on Autoplot.
           In the tab of the Web Map Service docking widget, load a layer of the local MSWMS server,
           then go back to the Autoplot tab.
           Click on Add of the right tree to add the WMS layer with its URL, style and level.
           Click on Add of the left tree to add the flight of the active operation with the map section.
           Change the map section to Europe and add the flight again.
           Activate the operation "three" and add its flight too.
           Click on "Update/Create Configuration File" and save the setup as autoplot_tutorial.json.
           Select each row and click on Remove until both trees are empty.
           Click on "Select Configuration File" and open autoplot_tutorial.json: all rows are back.
           Choose 2012-10-17T12:00:00Z as Start Time, 2012-10-17T18:00:00Z as End Time and 6 hours as Time Interval.
           Click on "Download Plots": the plots of all flights for both valid times are saved.
           MSUI is closed and the tutorial ends.
