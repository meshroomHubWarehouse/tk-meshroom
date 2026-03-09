# -*- coding: utf-8 -*-
#
# - menu_generation.py -
#
# Copyright (c) 2025 Alexandre Laurette
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# Your use of the Shotgun Pipeline Toolkit is governed by the applicable
# license agreement between you and Autodesk / Shotgun.

import os
import sys
import sgtk

from typing import Callable, Optional
from tank.platform.qt6 import QtWidgets, QtCore, QtQml, QtQuick


class MenuGenerator(object):
    """
    Menu generation functionality for Meshroom.
    """

    def __init__(self, engine, menu_name):
        self._engine = engine
        self._menu_name = menu_name
        self._menu_tree = {}

        app = QtWidgets.QApplication.instance()
        root = app.engine.rootObjects()[0]

        stackview_obj = None
        for child in root.findChildren(QtCore.QObject):
            if "StackView" in child.metaObject().className():
                stackview_obj = child
                break

        if stackview_obj:
            stackview_obj.currentItemChanged.connect(
                self.onStackviewCurrentItemChanged
            )

    ###########################################################################
    # public methods

    def destroy(self) -> None:
        self._menu_tree = {}

    def create_menu(self, disabled: bool = False) -> None:
        """Render the entire Shotgun menu.
        In order to have commands enable/disable themselves based on the
        enable_callback, re-create the menu items every time.

        :param disabled: Disabled the sgtk menu, defaults to False
        :type disabled: bool, optional
        """
        menu = self._make_menu(self._menu_name)

        if disabled:
            menu["items"].append(self._make_menu("FTPR is disabled."))
            self._menu_tree = menu
            return

        # Enumerate all items and create menu objects for them
        menu_items = []
        for cmd_name, cmd_details in self._engine.commands.items():
            menu_items.append(AppCommand(cmd_name, cmd_details))

        # Sort list of commands in name order
        menu_items.sort(key=lambda x: x.name)

        # Add favourites
        for fav in self._engine.get_setting("menu_favourites"):
            app_instance_name = fav["app_instance"]
            menu_name = fav["name"]

            for cmd in menu_items:
                if (
                    cmd.get_app_instance_name() == app_instance_name
                    and cmd.name == menu_name
                ):
                    menu["items"].append(cmd.build_item())
                    cmd.favourite = True

        # Separate commands into various sections
        commands_by_app = {}
        context_menu_items = []

        for cmd in menu_items:
            if cmd.get_type() == "context_menu":
                context_menu_items.append(cmd)
            else:
                app_name = cmd.get_app_name() or "Other Items"
                commands_by_app.setdefault(app_name, []).append(cmd)

        # Add context menu commands into the context sub menu
        context_menu = self._build_context_menu()
        for cmd in context_menu_items:
            context_menu["items"].append(cmd.build_item())

        # Add all apps to main menu
        app_items = self._build_app_menu(commands_by_app)
        menu["items"].extend(app_items)
        menu["items"].append(context_menu)

        self._menu_tree = menu

    ###########################################################################
    # privates methods

    @QtCore.Slot()
    def onStackviewCurrentItemChanged(self):
        self._inject_flow_menu()

    @QtCore.Slot(object)
    def onMenuOpened(self, menu):
        """Slot triggered when the Flow Production Tracking menu is opened.

        Clears the current menu content, rebuilds the menu tree and populates
        the QML menu with the new items.

        .. note::
            Sub-menus are not yet fully supported due to a segmentation fault
            issue. They are currently flattened: only their actions are added,
            preceded by a separator.

        :param menu: The QML menu object that was opened
        :type menu: QtQml.QQmlComponent
        """
        QtCore.QMetaObject.invokeMethod(
            menu, "clearMenu", QtCore.Q_ARG("QVariant", [])
        )

        # Get the menu tree
        self.create_menu()

        app = QtWidgets.QApplication.instance()

        # For this moment, submenus doesn't works (segfault)
        for item in self._menu_tree.get("items", []):
            item_type = item.get("type")

            if item_type == "separator":
                sep = self._create_separator(app.engine)
                self._add_menu_item(menu, sep)

            if item_type == "action":
                action = self._create_menu_item(
                    app.engine, item.get("name"), item.get("callback")
                )
                self._add_menu_item(menu, action)

            if item_type == "menu":
                # Submenu doesn't work yet
                sep = self._create_separator(app.engine)
                self._add_menu_item(menu, sep)
                for i in item.get("items", []):
                    if i.get("type") == "action":
                        action = self._create_menu_item(
                            app.engine, i.get("name"), i.get("callback")
                        )
                        self._add_menu_item(menu, action)

    def _inject_flow_menu(self):
        """Inject the Flow Production Tracking menu into the Meshroom menu bar.

        Loads the QML menu component from the ``qml/TkMeshroomMenu.qml`` file,
        attaches it to the existing menu bar found in the main window and sets
        its title.
        """
        app = QtWidgets.QApplication.instance()
        root_objects = app.engine.rootObjects()
        main_window = root_objects[0]

        existing_menu_bar = self._find_menubar_recursive(main_window)

        current_dir = os.path.dirname(os.path.realpath(__file__))
        qml_file = os.path.join(current_dir, "qml/TkMeshroomMenu.qml")
        component = QtQml.QQmlComponent(
            app.engine, QtCore.QUrl.fromLocalFile(qml_file)
        )

        if component.status() != QtQml.QQmlComponent.Ready:
            print("Erreur QML :", component.errorString())
            return

        menu = component.create()
        menu.menuOpened.connect(self.onMenuOpened)

        QtCore.QMetaObject.invokeMethod(
            menu, "magicAttach", QtCore.Q_ARG("QVariant", existing_menu_bar)
        )

        menu.setProperty("title", self._menu_name)

    def _find_menubar_recursive(self, item):
        """Try to find the menubar

        :param item: The item from where to search
        :type item: object
        :return: The menu bar object if found, None otherwise
        :rtype: object
        """
        if "MenuBar" in item.metaObject().className():
            return item

        for child in item.children():
            res = self._find_menubar_recursive(child)
            if res:
                return res
        return None

    @staticmethod
    def _add_menu_item(menu, item):
        """Add an item to a QML menu.

        :param menu: The QML menu to add the item to
        :type menu: QtQml.QQmlComponent
        :param item: The QML item to add to the menu
        :type item: QtQuick.QQuickItem
        """
        QtCore.QMetaObject.invokeMethod(
            menu,
            "addItem",
            QtCore.Qt.DirectConnection,
            QtCore.Q_ARG(QtQuick.QQuickItem, item),
        )

    @staticmethod
    def _create_menu_item(engine, text, callback=None):
        """Create a menu item.

        :param engine: The QML engine used to create the component
        :type engine: QtQml.QQmlEngine
        :param text: The text displayed on the menu item
        :type text: str
        :param callback: The callback to trigger when the item is clicked, defaults to None
        :type callback: callable, optional
        :return: The created menu item QML object
        :rtype: QtQml.QQmlComponent
        """
        component = QtQml.QQmlComponent(engine)
        component.setData(
            b"""
            import QtQuick 2.15
            import QtQuick.Controls 2.15
            MenuItem {
                text: ""
            }
        """,
            QtCore.QUrl(),
        )

        item = component.create()
        item.setProperty("text", text)
        item.setParent(engine)

        if callback:
            item.triggered.connect(callback)

        return item

    @staticmethod
    def _create_separator(engine):
        """Create a menu separator.

        :param engine: The QML engine used to create the component
        :type engine: QtQml.QQmlEngine
        :return: The created menu separator QML object
        :rtype: QtQml.QQmlComponent
        """
        component = QtQml.QQmlComponent(engine)
        component.setData(
            b"""
            import QtQuick 2.15
            import QtQuick.Controls 2.15
            MenuSeparator {}
        """,
            QtCore.QUrl(),
        )

        separator = component.create()
        separator.setParent(engine)
        return separator

    @staticmethod
    def _create_submenu(engine, title):
        """Create a sub-menu.

        :param engine: The QML engine used to create the component
        :type engine: QtQml.QQmlEngine
        :param title: The title of the sub-menu
        :type title: str
        :return: The created sub-menu QML object
        :rtype: QtQml.QQmlComponent
        """
        component = QtQml.QQmlComponent(engine)
        component.setData(
            b"""
            import QtQuick 2.15
            import QtQuick.Controls 2.15
            Menu {
                title: ""
            }
        """,
            QtCore.QUrl(),
        )

        submenu = component.create()
        submenu.setProperty("title", title)
        submenu.setParent(engine)

        return submenu

    def _make_menu(self, name: str, items: list = None) -> dict:
        """Create a menu dictionary entry.

        :param name: The menu name
        :type name: str
        :param items: Initial list of items, defaults to empty list
        :type items: list, optional
        :return: The menu dictionary
        :rtype: dict
        """
        return {
            "type": "menu",
            "name": name,
            "items": items if items is not None else [],
        }

    def _make_separator(self) -> dict:
        """Create a separator dictionary entry.

        :return: The separator dictionary
        :rtype: dict
        """
        return {"type": "separator"}

    def _make_action(
        self,
        name: str,
        callback: Callable,
        properties: dict = None,
    ) -> dict:
        """Create an action dictionary entry.

        :param name: The action name
        :type name: str
        :param callback: The callback to trigger
        :type callback: Callable
        :param properties: Some properties, defaults to None
        :type properties: dict, optional
        :return: The action dictionary
        :rtype: dict
        """
        return {
            "type": "action",
            "name": name,
            "callback": Callback(callback),
            "properties": properties or {},
        }

    def _build_context_menu(self) -> dict:
        """
        Builds the context sub menu dictionary.

        :return: The context menu dictionary
        :rtype: dict
        """
        ctx = self._engine.context
        ctx_name = str(ctx)

        items = [
            self._make_action(
                "Jump to Flow Production Tracking",
                self._jump_to_sg,
            ),
        ]

        if ctx.filesystem_locations:
            items.append(
                self._make_action("Jump to File System", self._jump_to_fs)
            )

        return self._make_menu(ctx_name, items)

    def _build_app_menu(self, commands_by_app: dict) -> list:
        """
        Build the list of app menu items.

        :param commands_by_app: Commands grouped by app name
        :type commands_by_app: dict
        :return: List of menu item dictionaries
        :rtype: list
        """
        items = []

        for app_name in sorted(commands_by_app.keys()):
            cmds = commands_by_app[app_name]

            if len(cmds) > 1:
                # More than one entry for this app: create a sub menu
                cmds.sort(key=lambda x: x.name)
                sub_menu = self._make_menu(
                    app_name,
                    [cmd.build_item() for cmd in cmds],
                )
                items.append(sub_menu)
            else:
                cmd_obj = cmds[0]
                if not cmd_obj.favourite:
                    items.append(cmd_obj.build_item())

        return items

    def _jump_to_sg(self):
        """
        Jump to shotgun, launch web browser
        """
        url = self._engine.context.shotgun_url
        sgtk.util.open_url_in_browser(url)

    def _jump_to_fs(self):
        """
        Jump from context to File system action.
        """
        paths = self._engine.context.filesystem_locations
        for disk_location in paths:
            if sgtk.util.is_linux():
                cmd = 'xdg-open "%s"' % disk_location
            elif sgtk.util.is_macos():
                cmd = 'open "%s"' % disk_location
            elif sgtk.util.is_windows():
                cmd = 'cmd.exe /C start "Folder" "%s"' % disk_location
            else:
                raise Exception(
                    "Platform '%s' is not supported." % sys.platform
                )

            exit_code = os.system(cmd)
            if exit_code != 0:
                self._engine.logger.error("Failed to launch '%s'!", cmd)


class Callback(object):
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *_):
        """
        Execute the callback deferred to avoid potential problems with the
        command resulting in the menu being deleted.
        """
        self._execute_within_exception_trap()

    def _execute_within_exception_trap(self):
        """
        Execute the callback and log any exception that gets raised.
        """
        try:
            self.callback()
        except Exception:
            current_engine = sgtk.platform.current_engine()
            current_engine.logger.exception(
                "An exception was raised from Toolkit"
            )


class AppCommand(object):
    """
    Wraps around a single command that you get from engine.commands
    """

    def __init__(self, name: str, command_dict: dict):
        self.name = name
        self.properties = command_dict["properties"] or {}
        self.favourite = False
        self._callback = command_dict["callback"]

    def get_app_name(self) -> Optional[str]:
        """
        Returns the name of the app that this command belongs to.
        """
        if "app" in self.properties:
            return self.properties["app"].display_name
        return None

    def get_app_instance_name(self) -> Optional[str]:
        """
        Returns the name of the app instance, as defined in the environment.
        Returns None if not found.
        """
        if "app" not in self.properties:
            return None

        app_instance = self.properties["app"]
        engine = app_instance.engine

        for app_instance_name, app_instance_obj in engine.apps.items():
            if app_instance_obj == app_instance:
                return app_instance_name

        return None

    def get_type(self) -> str:
        """
        Returns the command type. Returns node, custom_pane or default.
        """
        return self.properties.get("type", "default")

    def build_item(self) -> dict:
        """
        Builds the dictionary representation of this command, handling
        slash-separated names as nested sub menus.

        :return: A menu item dictionary (action or nested menus)
        :rtype: dict
        """
        parts = self.name.split("/")

        # Build the leaf action
        action = {
            "type": "action",
            "name": parts[-1],
            "callback": Callback(self._callback),
            "properties": self.properties,
        }

        # Wrap in nested menus if the name contains slashes
        for part in reversed(parts[:-1]):
            action = {
                "type": "menu",
                "name": part,
                "items": [action],
            }

        return action
