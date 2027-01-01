# -*- coding: utf-8 -*-
"""

    tests._test_msui.test_kmloverlay_dockwidget
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

    This module provides pytest functions to tests msui.kmloverlay_dockwidget

    This file is part of MSS.

    :copyright: Copyright 2017 Joern Ungermann
    :copyright: Copyright 2017-2026 by the MSS team, see AUTHORS.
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

import mock
import pytest
from pathlib import Path
from PyQt5 import QtCore, QtTest, QtGui, QtWidgets
from tests.constants import ROOT_DIR
import mslib.msui.kmloverlay_dockwidget as kd

sample_path = Path(__file__).parent.parent / "data"
save_kml = ROOT_DIR / "merged_file123.kml"


def _kml(start, name, end, encoding="UTF-8"):
    """the bytes of a KML file with one placemark between <start> and <end>"""
    return (f'<?xml version="1.0" encoding="{encoding}"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">{start}'
            f'<Placemark><name>{name}</name><Point><coordinates>1,2</coordinates></Point></Placemark>'
            f'{end}</kml>').encode(encoding)


def _placemark_names(kmlfile):
    """the names of the placemarks the KMLPatch of <kmlfile> draws"""
    view_map = mock.Mock(side_effect=lambda x, y: (x, y), projection="stere")
    view_map.plot = mock.Mock(return_value=[mock.Mock()])
    kd.KMLPatch(view_map, kd.KML.parse(kmlfile, strict=False))
    return [call.args[0] for call in view_map.ax.annotate.call_args_list]


# ToDo refactoring, extract helper methods into functions
# ToDo review needed helper functions
class Test_KmlOverlayDockWidget:

    @pytest.fixture(autouse=True)
    def setup(self, qtbot):
        self.view = mock.Mock()
        self.view.map = mock.Mock(side_effect=lambda x, y: (x, y))
        self.view.map.plot = mock.Mock(return_value=[mock.Mock()])
        self.view.map.gcpoints_path = mock.Mock(side_effect=lambda x, y: (x, y))

        self.window = kd.KMLOverlayControlWidget(view=self.view)
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window)
        # start load test
        self.window.select_all()
        self.window.remove_file()
        yield
        self.window.close()
        if save_kml.exists() and save_kml.is_file() and save_kml.stat().st_size > 0:
            save_kml.unlink()

    def count_patches(self):
        return sum([len(_x["patch"].patches) for _x in self.window.dict_files.values() if _x["patch"] is not None])

    def select_file(self, file):  # Utility function for single file
        path = sample_path / file
        filename = (str(path),)  # converted to tuple
        self.window.select_file(filename)
        self.window.load_file()
        return path

    def select_files(self):  # Utility function for multiple files
        for sample in ["folder.kml", "line.kml", "color.kml", "style.kml", "features.kml"]:
            path = sample_path / sample
            filename = (str(path),)  # converted to tuple
            self.window.select_file(filename)

    @mock.patch("mslib.msui.kmloverlay_dockwidget.get_open_filenames",
                return_value=[str(sample_path / "line.kml")])
    def test_get_file(self, mockopen):  # Tests opening of QFileDialog
        QtTest.QTest.mouseClick(self.window.btSelectFile, QtCore.Qt.LeftButton)
        assert mockopen.call_count == 1

    def test_select_file(self):
        """
        Test All geometries and styles are being parsed without crashing
        """
        index = 0
        assert self.window.listWidget.count() == 0
        for sample in ["folder.kml", "line.kml", "color.kml", "style.kml"]:
            path = self.select_file(sample)
            assert self.window.listWidget.item(index).checkState() == QtCore.Qt.Checked
            index = index + 1
        assert self.window.directory_location == str(path)
        assert self.window.listWidget.count() == index
        assert len(self.window.dict_files) == index
        assert self.count_patches() == 9
        self.window.select_all()
        self.window.remove_file()

    def test_select_file_error(self):
        """
        Test that program mitigates loading a non-existing file
        """
        with mock.patch("PyQt5.QtWidgets.QMessageBox.critical") as critbox:
            # load a non existing path
            self.window.select_all()
            self.window.remove_file()
            path = sample_path / "satellite_predictor.txt"
            filename = (str(path),)  # converted to tuple
            self.window.select_file(filename)
            self.window.load_file()
            critbox.assert_called_once()
        self.window.listWidget.clear()
        self.window.dict_files = {}

    def test_remove_file(self):
        """
        Test removing all files except one
        """
        self.select_files()
        self.window.listWidget.item(0).setCheckState(QtCore.Qt.Unchecked)
        QtTest.QTest.mouseClick(self.window.pushButton_remove, QtCore.Qt.LeftButton)
        assert self.window.listWidget.count() == 1
        assert len(self.window.dict_files) == 1
        self.window.select_all()
        self.window.remove_file()

    def test_remove_all_files(self):
        """
        Test removing all files
        """
        self.select_files()
        assert self.window.listWidget.count() == 5
        QtTest.QTest.mouseClick(self.window.pushButton_remove, QtCore.Qt.LeftButton)
        assert self.window.listWidget.count() == 0  # No items in list
        assert self.window.dict_files == {}  # Dictionary should be empty
        assert self.count_patches() == 0

    @mock.patch("mslib.msui.kmloverlay_dockwidget.get_save_filename", return_value=save_kml)
    def test_merge_file(self, mocksave):
        """
        Test merging files into a single file without crashing
        """
        self.select_files()
        QtTest.QTest.mouseClick(self.window.pushButton_merge, QtCore.Qt.LeftButton)
        assert mocksave.call_count == 1
        assert save_kml.exists()

    @pytest.mark.parametrize("first, second", [
        # the bytes of Í and 東 do not exist in cp1252, the encoding of many Windows systems
        (_kml("<Document>", "Ísafjörður", "</Document>"), _kml("<Document>", "東京", "</Document>")),
        (_kml("<Document>", "S&#252;d", "</Document>"), _kml("<Document>", "&#26481;", "</Document>")),
        (_kml("<Document>", "Süd", "</Document>", "ISO-8859-1"), _kml("<Document>", "Süd", "</Document>", "UTF-16")),
        (_kml("", "no document", ""), _kml("<Document>", "b", "</Document>")),
        (_kml("<!-- comment --><Document>", "a", "</Document>"), _kml("<Document>", "b", "</Document>")),
        (_kml("<Document>", "a", "</Document>"), _kml("<!-- comment --><Document>", "b", "</Document>")),
    ], ids=["utf-8", "character-references", "other-encodings", "placemark", "comment-first", "comment-second"])
    def test_merge_file_keeps_all_placemarks(self, tmp_path, first, second):
        """
        Test that the merged file can be read and has the placemarks of both files
        """
        sources = [tmp_path / "first.kml", tmp_path / "second.kml"]
        for source, content in zip(sources, (first, second)):
            source.write_bytes(content)
        self.window.select_file([str(source) for source in sources])
        merged = tmp_path / "merged.kml"
        with mock.patch("mslib.msui.kmloverlay_dockwidget.get_save_filename", return_value=str(merged)):
            self.window.merge_file()
        expected = _placemark_names(sources[0]) + _placemark_names(sources[1])
        assert len(expected) == 2
        assert _placemark_names(merged) == expected

    def test_customize_kml(self):
        """
        Test the pushbutton for color and double spin box for linewidth and checking specific
        file gets desired linewidth and colour
        """
        path = self.select_file("line.kml")  # selects file and returns path
        assert self.window.listWidget.count() == 1
        item = self.window.listWidget.item(0)
        rect = self.window.listWidget.visualItemRect(item)
        QtTest.QTest.mouseClick(self.window.listWidget.viewport(),
                                QtCore.Qt.LeftButton,
                                pos=rect.center())

        # Clicking on Push Button Colour opens the CustomColorDialog
        QtTest.QTest.mouseClick(self.window.pushButton_color, QtCore.Qt.LeftButton)
        color_dialog = self.window.findChild(QtWidgets.QDialog)
        assert color_dialog is not None
        # pick the first swatch
        color_dialog.color_buttons[0].click()

        # Testing the Double Spin Box for linewidth
        self.window.dsbx_linewidth.setValue(3)
        assert self.window.dsbx_linewidth.value() == 3

        # Testing the dictionary of files for color and linewidth
        expected = QtGui.QColor(color_dialog.colors[0]).getRgbF()
        assert self.window.dict_files[str(path)]["color"] == expected
        assert self.window.dict_files[str(path)]["linewidth"] == 3

    def test_check_uncheck(self):
        """
        Tests 'Displays plot on map when file is checked' and vice versa
        """
        self.select_file("line.kml")
        assert self.window.listWidget.item(0).checkState() == QtCore.Qt.Checked
        assert len([_x for _x in self.window.dict_files.values() if _x["patch"] is not None]) == 1
        self.window.listWidget.item(0).setCheckState(QtCore.Qt.Unchecked)
        assert self.window.listWidget.item(0).checkState() == QtCore.Qt.Unchecked
        assert len([_x for _x in self.window.dict_files.values() if _x["patch"] is not None]) == 0
        self.window.select_all()
        self.window.remove_file()

    # Matplotlib Plots Testing
    def test_kml_patches(self):
        """
        Tests the type of patches plotted by each Test Sample File
        """
        self.select_file("line.kml")
        assert self.count_patches() == 1  # 1 LineString Geometry Patch
        self.window.remove_file()

        self.select_file("folder.kml")
        assert self.count_patches() == 3  # 1 Point, 1 Polygon, 1 Text Patch
        self.window.remove_file()

        self.select_file("color.kml")
        assert self.count_patches() == 1  # 1 Polygon Patch
        self.window.remove_file()

        self.select_file("style.kml")
        assert self.count_patches() == 4  # 1 Point, 1 Text, 1 Polygon, 1 LineString Patch
        self.window.remove_file()

        self.select_file("features.kml")
        assert self.count_patches() == 17  # 3 Points, 11 LineStrings, 3 Polygons Patch
        self.window.remove_file()

        self.select_file("polygon_inner.kml")
        assert self.count_patches() == 5  # 5 Polygons Patch
        self.window.remove_file()

        self.select_file("Multilinestrings.kml")
        assert self.count_patches() == 10  # 10 LineStrings Patch
        self.window.remove_file()

        self.select_file("geometry_collection.kml")
        assert self.count_patches() == 3  # 1 Point, 1 Text, 1 Polygon Patch
        self.window.remove_file()

    # this fails with dependencies given by python 3.10 and MSS before 7.0.1
    # because we have not verified to pass always int to QtGui.QColor
    def test_show_color_icon(self):
        filename = str(self.select_file("fir.kml"))  # selects file and returns path
        assert filename.endswith('kml')
        clr = [0.6666666, 0.6666666, 0.6666666]
        assert self.window.show_color_icon(filename, clr) is not None


STYLED_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <Style id="red"><LineStyle><color>ff0000ff</color><width>3</width></LineStyle></Style>
  <Placemark><name>shared</name><styleUrl>#red</styleUrl>
    <LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
  <Placemark><name>shared and local</name><styleUrl>#red</styleUrl>
    <Style><LineStyle><width>5</width></LineStyle></Style>
    <LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
  <Placemark><name>local</name>
    <Style><LineStyle><color>ff00ff00</color></LineStyle></Style>
    <LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
  <Placemark><name>unknown style</name><styleUrl>#blue</styleUrl>
    <LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
</Document></kml>
"""


def test_kml_styles_are_applied(tmp_path):
    # with fastkml 1.x the styles were never applied (#3273)
    styles = _drawn_styles(tmp_path, STYLED_KML)
    # KML colors are aabbggrr
    red, green = [1., 0., 0., 1.], [0., 1., 0., 1.]
    assert styles == [
        (red, 3.),  # the shared style
        (red, 5.),  # the local style overrides the width of the shared one
        (green, 1),  # a local style alone, the width of the dock
        ((0, 0, 0, 1), 1),  # an unknown style, the color and width of the dock
    ]


def _drawn_styles(tmp_path, content):
    """color and linewidth of every line the KMLPatch of <content> draws, the dock has black and 1"""
    kmlfile = tmp_path / "styled.kml"
    kmlfile.write_text(content)
    view_map = mock.Mock(side_effect=lambda x, y: (x, y), projection="stere")
    view_map.plot = mock.Mock(return_value=[mock.Mock()])
    view_map.gcpoints_path = mock.Mock(side_effect=lambda x, y: (x, y))
    kd.KMLPatch(view_map, kd.KML.parse(kmlfile, strict=False), color=(0, 0, 0, 1), linewidth=1)
    return [(call.kwargs["color"], call.kwargs["linewidth"]) for call in view_map.plot.call_args_list]


def test_kml_style_map_and_folder_styles(tmp_path):
    assert _drawn_styles(tmp_path, """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <!-- as Google Earth writes it, the StyleMap may come before the style it names -->
  <StyleMap id="map"><Pair><key>normal</key><styleUrl>#red</styleUrl></Pair>
    <Pair><key>highlight</key><styleUrl>#wide</styleUrl></Pair></StyleMap>
  <Style id="red"><LineStyle><color>ff0000ff</color><width>3</width></LineStyle></Style>
  <Style id="wide"><LineStyle><width>9</width></LineStyle></Style>
  <Placemark><styleUrl>#map</styleUrl><LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
  <Folder>
    <Style id="folder"><LineStyle><width>7</width></LineStyle></Style>
    <Placemark><styleUrl>#folder</styleUrl><LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
  </Folder>
</Document></kml>
""") == [([1., 0., 0., 1.], 3.), ((0, 0, 0, 1), 7.)]


def test_kml_broken_color_falls_back(tmp_path):
    # the file is still drawn, with the color of the dock
    assert _drawn_styles(tmp_path, """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <Placemark><Style><LineStyle><color>zz0000ff</color><width>2</width></LineStyle></Style>
    <LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
</Document></kml>
""") == [((0, 0, 0, 1), 2.)]
