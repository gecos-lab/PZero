"""view_tree.py
PZero© Andrea Bistacchi"""

# Standard library imports____
from functools import wraps

# PySide imports____
from PySide6.QtWidgets import (
    QTreeWidget,
    QTreeWidgetItem,
    QMenu,
    QHBoxLayout,
    QPushButton,
    QWidget,
    QSizePolicy,
    QComboBox,
    QApplication,
)
from PySide6.QtCore import (
    Qt,
    Signal,
    QMimeData,
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QSignalBlocker,
    QTimer,
)
from PySide6.QtGui import QDrag, QActionGroup, QKeySequence, QShortcut

from pzero.helpers.boundary_orientation import is_internal_boundary_property

MESH_SLICER_COLLECTION_PREFIXES = {
    "mesh3d_coll": "Mesh",
    "image_coll": "Image",
}


class DraggableButton(QPushButton):
    """
    A draggable button that inherits from QPushButton. It can be dragged across
    the interface while maintaining custom appearances and behavior.
    """

    def __init__(self, text, parent=None):
        """
        Initializes the checkable button with a fixed size, defaulting it to a checked state.
        """
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setChecked(True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setMinimumSize(self.sizeHint())
        self.setMaximumSize(self.sizeHint())

    def mouseMoveEvent(self, event):
        """
        Handle mouse move events to enable drag-and-drop functionality. This method is triggered
        when the mouse is moved while a mouse button is pressed and initiates a
        drag-and-drop action if the left mouse button is pressed.
        """
        if event.buttons() == Qt.LeftButton:
            drag = QDrag(self)
            mime_data = QMimeData()
            mime_data.setText(self.text())
            drag.setMimeData(mime_data)
            drag.setHotSpot(event.pos() - self.rect().topLeft())
            drag.exec(Qt.MoveAction)


class CustomHeader(QWidget):
    """
    A custom header widget with draggable buttons and signal support. The button layout
    can be rearranged dynamically through drag-and-drop interactions. Each button click
    emits a signal to trigger actions, and the current order of buttons can be extracted.
    """

    buttonToggled = Signal()

    def __init__(self, parent=None, labels=None):
        """
        A horizontal layout containing multiple draggable buttons. The constructor initializes a
        layout with buttons provided in the labels argument, connects their click events to a
        toggling method, and sets up the widget to accept drag-and-drop interactions.

        layout : QHBoxLayout - The horizontal layout to manage the arrangement of the draggable buttons.
        buttons : list - A list of DraggableButton objects representing the buttons within the layout.
        parent: Optional parent widget of the graphical component.
        labels: A sequence of strings to label and create the draggable buttons.
        """
        super().__init__(parent)
        self.layout = QHBoxLayout(self)
        self.layout.setSpacing(0)
        self.buttons = []
        for label in labels:
            button = DraggableButton(label)
            button.clicked.connect(self.on_button_toggled)
            self.layout.addWidget(button)
            self.buttons.append(button)
        self.layout.addStretch()
        self.setAcceptDrops(True)

    def on_button_toggled(self):
        """
        Emits the `buttonToggled` signal when the button's state is toggled.
        """
        self.buttonToggled.emit()

    def get_order(self):
        """
        Method that iterates through a list of buttons, checks which buttons are
        selected, and gathers their textual representations into a list. This list
        of ordered text values is then returned.
        """
        order = [button.text() for button in self.buttons if button.isChecked()]
        return order

    def dragEnterEvent(self, event):
        """
        Handles the drag enter event when a drag operation enters the widget's
        area. This function ensures that the drag operation is accepted if
        the conditions of the event are met.
        """
        event.accept()

    def dragMoveEvent(self, event):
        """
        Handles the event triggered when an item is dragged within the widget's boundaries.
        This method is a part of the drag-and-drop functionality. The event provided is
        processed to handle cases where a dragged item is moving over the widget, and
        actions are adjusted accordingly to maintain proper drag sequence and behavior.
        """
        event.accept()

    def dropEvent(self, event):
        """
        Handles the drop event for rearranging buttons.
        This method is triggered when a drag-and-drop event ends. It validates if the
        source of the event is part of the recognized buttons. If it is, the method
        rearranges the button to the designated position, updates the internal button
        list, and emits a signal indicating the button state has changed.
        """
        source_button = event.source()
        if source_button not in self.buttons:
            return

        self._rearrange_button(source_button, event.position().toPoint())
        self._update_button_list()
        self.buttonToggled.emit()

    def _rearrange_button(self, source_button, drop_position):
        """
        Rearranges a button within a layout by removing it from its current position
        and inserting it at a new position based on the provided drop position.
        The method determines the closest button to the drop position and adjusts
        the placement accordingly.
        """
        self.layout.removeWidget(source_button)
        closest_button, index = self._find_closest_button(drop_position)

        if closest_button:
            if self._should_insert_after(closest_button, drop_position):
                index += 1
            self.layout.insertWidget(index, source_button)
        else:
            self.layout.addWidget(source_button)

    def _find_closest_button(self, position):
        """
        Finds the closest button to a given position horizontally and returns it along with its index.
        This method calculates the horizontal distance between the given position
        and the center of each button. It identifies the button with the minimum
        distance and returns it alongside its index.
        """
        closest_button = None
        min_distance = float("inf")
        index = -1

        for i, button in enumerate(self.buttons):
            distance = abs(button.geometry().center().x() - position.x())
            if distance < min_distance:
                min_distance = distance
                closest_button = button
                index = i

        return closest_button, index

    def _should_insert_after(self, button, position):
        """
        Determines whether a button should be inserted after a given position
        based on the button's geometry and the provided position's x-coordinate.
        This private method compares the x-coordinate of the given position to the
        center point of the button's geometry and returns True if the position is
        on the right side of the button.
        """
        return position.x() > button.geometry().left() + button.geometry().width() / 2

    def _update_button_list(self):
        """
        Updates the list of buttons by iterating through the items in the layout, checking
        if each item is a widget of type DraggableButton, and storing matching widgets
        in the 'buttons' attribute.
        """
        self.buttons = [
            widget
            for i in range(self.layout.count())
            if isinstance((widget := self.layout.itemAt(i).widget()), DraggableButton)
        ]


class CustomTreeWidget(QTreeWidget):
    """
    A customized tree widget with hierarchical data structure, custom draggable headers, context menu
    functions, multi-level checkboxes, and selection preservation. The widget structure is customized
    via parameters passed at instantiation.
    """

    def __init__(
        self,
        parent=None,
        view=None,
        collection=None,
        tree_labels=None,
        name_label=None,
        uid_label=None,
        prop_label=None,
        prop_comp_label=None,
        default_labels=None,
    ):
        """
        Initializes CustomTreeWidget with the following parameters:

        parent: the parent in Qt, so the QtWidget where this tree is included.
        view: the parent view = the parent in the sense of the main application.
        collection: the collection used to populate the tree.
        tree_labels: list of labels for the tree's header columns.
        name_label: label representing the name column.
        prop_label: label representing additional property fields to be used in combo boxes.
        default_labels: initial list of default labels.
        uid_label: label representing a unique identifier for tree nodes.
        """
        super().__init__()
        # set all parameters with default values
        self.parent = parent
        self.view = view
        self.collection = collection
        self.tree_labels = tree_labels
        self.name_label = name_label
        self.prop_label = prop_label
        self.prop_comp_label = prop_comp_label
        self.default_labels = default_labels
        self.uid_label = uid_label  # could use "uid" as everywhere in PZero, without specifying it in input
        # True while the tree changes its own selection (mirroring the store, rebuilding items):
        # such selection changes must not be sent to the project selection store.
        self._syncing_selection = False

        # one column for the tree hierarchy, one for name and one for properties
        self.setColumnCount(3)
        self.header_labels = ["Tree", name_label]  # not shown
        self.setHeaderLabels(self.header_labels)  # not shown
        self.header().hide()  # not shown
        self.setSelectionMode(QTreeWidget.ExtendedSelection)

        # set header with draggable buttons
        self.header_widget = CustomHeader(labels=self.tree_labels)
        self.header_widget.buttonToggled.connect(self.populate_tree)

        # populate the tree with view entities
        self.populate_tree()

        # connect signals managing tree events
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.toggle_with_menu)
        self.itemExpanded.connect(self.resize_columns)
        self.itemCollapsed.connect(self.resize_columns)
        self._checkbox_timer = QTimer(self)
        self._checkbox_timer.setSingleShot(True)
        self._checkbox_timer.timeout.connect(self.emit_checkbox_toggled)
        self.itemChanged.connect(self.on_checkbox_changed)
        # Selection: user changes are sent to the project selection store by on_tree_selection_changed,
        # and the tree mirrors the store with set_selection_from_collection (called by the view).
        self.selectionModel().selectionChanged.connect(self.on_tree_selection_changed)
        self.itemClicked.connect(self.on_item_clicked)
        # Ctrl+Shift+A (Cmd+Shift+A on macOS) deselects all (Ctrl+A, select all, is built in).
        self._deselect_all_shortcut = QShortcut(QKeySequence("Ctrl+Shift+A"), self)
        self._deselect_all_shortcut.setContext(Qt.WidgetShortcut)
        self._deselect_all_shortcut.activated.connect(self.clearSelection)

        # Show the current project selection (populate_tree did it already, this is just to be sure)
        self.set_selection_from_collection()

    def selectionCommand(self, index, event=None):
        # Shift-right-click opens the menu without extending or replacing a range.
        if (
            event is not None
            and event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease)
            and event.button() == Qt.RightButton
            and event.modifiers() & Qt.ShiftModifier
        ):
            return QItemSelectionModel.NoUpdate
        return super().selectionCommand(index, event)

    @property
    def tree_name(self):
        return self.objectName()

    def preserve_selection(func):
        """
        Decorator for methods that add, remove or rebuild tree items. Selection changes caused by
        the items being edited are not sent to the project selection store, and afterwards the
        tree selection is re-applied from the store, which is never changed here.
        """

        @wraps(func)
        def wrapper(self, *args, **kwargs):
            was_syncing = self._syncing_selection
            self._syncing_selection = True
            try:
                return func(self, *args, **kwargs)
            finally:
                self._syncing_selection = was_syncing
                self.set_selection_from_collection()

        return wrapper

    def restore_selection(self, uids_to_select):
        """
        Select uids_to_select in this tree's collection (e.g. after a lasso selection in a view).
        The selection goes to the project selection store, so all trees and tables follow.
        """
        self.collection.selected_uids = list(uids_to_select or [])

    def create_property_combo(self, row=None):
        """
        Create and set up the property combo box to be added at each row in the tree.

        A QComboBox can store, for each row, an "index" (from the first to the last item),
        a "text" (the label that is shown), and optionally a "data". The latter can be
        used to broadcast a different value as the "text", that is the default, and we
        use this option e.g. to broadcast the uid of a textures instead of their names.
        For this we need to set also data and then retrieve them when sending around signals.

        The combo box must be created in a method and not directly in "populate_tree" and "add_items_to_tree", otherwise combos of
        different rows get mixed up. At least, this was happening in a previous implementation since all
        combo boxes had the same name, while now having them in a method shields the internal names.

        """

        uid = str(row[self.uid_label])

        property_combo = QComboBox()
        # X, Y, Z only for entities that store point coordinates (not for vtkImageData-based
        # entities: Voxet, XsVoxet, MapImage, XsImage).
        try:
            entity = self.collection.get_uid_vtk_obj(uid)
        except Exception:
            entity = None
        has_coordinates = entity is None or hasattr(entity, "points_X")
        for label in self.default_labels:
            if label in ("X", "Y", "Z") and not has_coordinates:
                continue
            property_combo.addItem(label)
            property_combo.setItemData(property_combo.findText(label), label)
        if self.prop_label:
            # for prop in row[self.prop_label]:
            #     property_combo.addItem(prop)
            #     property_combo.setItemData(property_combo.findText(prop), prop)
            # props = row[self.prop_label]
            # prop_comps = row[self.prop_comp_label]
            # for i in range(len(props)):
            #     prop = props[i]
            #     prop_comp = prop_comps[i]
            #     property_combo.addItem(prop)
            #     property_combo.setItemData(property_combo.findText(prop), prop)
            #     if prop_comp > 1:
            #         for j in range(prop_comp):
            #             prop_ = prop + f"[{j}]"
            #             property_combo.addItem(prop_)
            #             property_combo.setItemData(
            #                 property_combo.findText(prop_), prop_
            #             )
            is_dom_point_cloud = (
                getattr(self.collection, "collection_name", None) == "dom_coll"
                and row.get("topology") == "PCDom"
            )
            # DOM surfaces show their true colours from RGB or RGBA (point or cell data).
            is_dom_surface = (
                getattr(self.collection, "collection_name", None) == "dom_coll"
                and row.get("topology") == "TSDom"
            )
            for prop, prop_comp in zip(row[self.prop_label], row[self.prop_comp_label]):
                if (
                    getattr(self.collection, "collection_name", None) == "boundary_coll"
                    and is_internal_boundary_property(prop)
                ):
                    continue
                # property_combo.addItem(prop)
                # property_combo.setItemData(property_combo.findText(prop), prop)
                if prop_comp > 1:
                    if getattr(self.collection, "collection_name", None) == "image_coll":
                        # Images show a whole (e.g. RGB) property as texture: list it too.
                        property_combo.addItem(prop)
                        property_combo.setItemData(property_combo.count() - 1, prop)
                    if prop_comp >= 3 and (
                        (is_dom_point_cloud and prop == "RGB")
                        or (is_dom_surface and prop in ("RGB", "RGBA"))
                    ):
                        rgb_total = "RGB total"
                        if property_combo.findText(rgb_total) < 0:
                            property_combo.addItem(rgb_total)
                            property_combo.setItemData(
                                property_combo.count() - 1, rgb_total
                            )
                    for i in range(prop_comp):
                        prop_ = prop + f"[{i}]"
                        property_combo.addItem(prop_)
                        property_combo.setItemData(
                            property_combo.findText(prop_), prop_
                        )
                else:
                    property_combo.addItem(prop)
                    property_combo.setItemData(property_combo.findText(prop), prop)
        if "textures" in self.collection.df.columns.values.tolist():
            # This takes the texture uid from the "textures" column in the collection, then matches it with
            # the image's collection and retrieves the name of the texture. The texture name is shown in the
            # combo box with addItem() and the uid is stored in the combo box's itemData(), which allows
            # getting it later when on_combo_changed() is called and in turns it calls self.view.toggle_property().
            for texture_uid in self.collection.df.loc[
                self.collection.df["uid"] == uid, "textures"
            ].values[0]:
                texture_name = self.view.parent.image_coll.df.loc[
                    self.view.parent.image_coll.df["uid"] == texture_uid, "name"
                ].values[0]
                property_combo.addItem(texture_name)
                property_combo.setItemData(
                    property_combo.findText(texture_name), texture_uid
                )

        # set to property currently recorded as shown in self.view.actors_df
        shown_property = self.view.actors_df.loc[
            self.view.actors_df["uid"] == uid, "show_property"
        ].values[0]
        index = property_combo.findText(shown_property)
        if index < 0 and shown_property == "RGB":
            index = property_combo.findText("RGB total")
        if index >= 0:
            property_combo.blockSignals(True)
            property_combo.setCurrentIndex(index)
            property_combo.blockSignals(False)

        # connect signal used to change the property to be shown
        property_combo.currentTextChanged.connect(
            lambda text, this_uid=uid: self.on_combo_changed(
                this_uid, property_combo.itemData(property_combo.findText(text))
            )
        )
        return property_combo

    def populate_tree(self):
        """
        (Re-)Populates the tree widget with hierarchical data and configures each item
        with checkboxes and combo boxes. This function retains the state of the combo boxes
        from previous iterations, clears and resets the tree, and updates the widget hierarchy
        based on a defined order. It also ensures the synchronization of checkbox states with
        the external data source.
        """

        # Block signals temporarily to prevent unnecessary signal emissions during rebuild
        self.blockSignals(True)

        # Clean up existing widgets before clearing the tree
        self._cleanup_tree_widgets()
        self.clear()
        hierarchy = self.header_widget.get_order()

        for _, row in self.collection.df.iterrows():
            # Store the UID
            uid = str(row[self.uid_label])
            if uid not in self.view.actors_df["uid"].values:
                continue  # jump to next row if UID is not in actors_df
            parent = self.invisibleRootItem()
            for level in hierarchy:
                parent = self.get_or_create_item(parent, row[level])

            # Create item with empty first column and name in the second column
            name_item = QTreeWidgetItem(["", row[self.name_label]])

            # set the initial checkbox state
            is_checked = self.view.actors_df.loc[
                self.view.actors_df["uid"] == uid, "show"
            ].iloc[0]
            name_item.setData(0, Qt.UserRole, uid)
            name_item.setFlags(name_item.flags() | Qt.ItemIsUserCheckable)
            if is_checked:
                checkbox_state = Qt.Checked
            else:
                checkbox_state = Qt.Unchecked
            name_item.setCheckState(0, checkbox_state)

            parent.addChild(name_item)

            # Add the item and set the combo box in the last column
            self.setItemWidget(
                name_item,
                self.columnCount() - 1,
                self.create_property_combo(row=row),
            )

        # Expand all items and resize columns
        self.expandAll()
        self.resize_columns()

        # Update parent checkbox states based on the imported states
        self.update_all_parent_check_states()

        # The rebuilt tree has no selection: show the project selection again
        self.set_selection_from_collection()

        # Unblock signals
        self.blockSignals(False)

    @preserve_selection
    def add_items_to_tree(self, uids_to_add):
        """
        Adds the specified items to the tree view, updating the hierarchical
        structure dynamically based on the defined order. This method either adds new
        items into the current tree or rebuilds the entire tree depending on the number
        of items to add with respect to the total number of items. It initializes the
        checkbox state and additional properties for each new item, including setting
        up the QComboBox for custom labeling. Parent items in the tree are expanded
        after the addition of new child nodes.
        """
        # If adding more than 20% of total items, rebuild the entire tree
        total_items = len(self.collection.df)
        if len(uids_to_add) > total_items * 0.2:
            self.populate_tree()
            return False

        # Otherwise edit specific rows as follows
        hierarchy = self.header_widget.get_order()

        for uid in uids_to_add:
            # Get the row from collection.df for this UID
            row = self.collection.df.loc[
                self.collection.df[self.uid_label] == uid
            ].iloc[0]

            # Find or create the path in the tree hierarchy
            parent = self.invisibleRootItem()

            # Keep track of created/found parents to expand them later
            parents_to_expand = []

            for level in hierarchy:
                # Set checkbox flags for hierarchy items
                parent = self.get_or_create_item(parent, row[level])
                parents_to_expand.append(parent)
                if not (parent.flags() & Qt.ItemIsUserCheckable):
                    parent.setFlags(
                        parent.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate
                    )
                    parent.setCheckState(0, Qt.Unchecked)

            # Create item with empty first column and name in the second column
            name_item = QTreeWidgetItem(["", row[self.name_label]])
            name_item.setFlags(name_item.flags() | Qt.ItemIsUserCheckable)
            name_item.setCheckState(0, Qt.Unchecked)  # Set initial state

            # Set the UID and checkbox state
            name_item.setData(0, Qt.UserRole, uid)

            # Set the initial checkbox state based on actors_df
            is_checked = self.view.actors_df.loc[
                self.view.actors_df["uid"] == uid, "show"
            ].iloc[0]
            checkbox_state = Qt.Checked if is_checked else Qt.Unchecked
            name_item.setCheckState(0, checkbox_state)

            # Add item to the tree
            parent.addChild(name_item)

            # Add the item and set the combo box in the last column
            self.setItemWidget(
                name_item, self.columnCount() - 1, self.create_property_combo(row=row)
            )

            # Expand all parent items in the path
            for parent_item in parents_to_expand:
                parent_item.setExpanded(True)

        # Update parent checkbox states and resize columns
        self.update_all_parent_check_states()
        self.resize_columns()
        return True

    @preserve_selection
    def remove_items_from_tree(self, uids_to_remove):
        """
        Removes specified items from the tree structure and updates the state of the tree.

        This function handles the removal of items identified by their unique IDs from
        both a tree widget and an associated dataframe.

        If the specified number of items to be removed exceeds 20% of the total collection,
        it triggers a full rebuild of the tree structure. Otherwise, items are removed individually,
        handling any associated UI elements and maintaining data consistency.
        """

        # If removing more than 20% of total items, rebuild the entire tree
        total_items = len(self.collection.df)
        if len(uids_to_remove) > total_items * 0.2:
            self.populate_tree()
            return False

        # Otherwise remove items one by one
        for uid in uids_to_remove:
            # Find all items matching our UID
            items_to_remove = []
            for item in self.findItems("", Qt.MatchContains | Qt.MatchRecursive):
                if self.get_item_uid(item) == uid:
                    items_to_remove.append(item)

            # Remove found items
            for item in items_to_remove:
                # Clean up any associated widgets (like combo boxes)
                combo = self.itemWidget(item, self.columnCount() - 1)
                if combo:
                    combo.deleteLater()
                    self.removeItemWidget(item, self.columnCount() - 1)

                # Get the parent before removing the item
                parent = item.parent()
                if parent:
                    parent.removeChild(item)
                else:  # Item is at root level
                    index = self.indexOfTopLevelItem(item)
                    self.takeTopLevelItem(index)

                # Clean up empty parents recursively
                self._cleanup_empty_parents(parent)

        # Update parent checkbox states and resize columns
        self.update_all_parent_check_states()
        self.resize_columns()

    def get_or_create_item(self, parent, text):
        """
        Searches for a child item with the given text under the provided parent. If the child item does
        not exist, creates a new one with the specified text, assigns necessary flags, sets its initial
        state to unchecked, adds it to the parent, and then returns the item.
        """
        for i in range(parent.childCount()):
            if parent.child(i).text(0) == text:
                return parent.child(i)
        item = QTreeWidgetItem([text])
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
        item.setCheckState(0, Qt.Unchecked)
        parent.addChild(item)
        return item

    def _leaf_uids(self, item):
        """UIDs of the entities in item: its own uid, or those of all its descendants for a group item."""
        uid = self.get_item_uid(item)
        if uid:
            return [uid]
        uids = []
        for i in range(item.childCount()):
            uids.extend(self._leaf_uids(item.child(i)))
        return uids

    def set_selection_from_collection(self):
        """
        Mirror the project selection store in the tree: entity items are selected if their uid is
        selected, and group items if all the entities below them are selected. Done with a single
        select() call, flagged so that it is not sent back to the store.
        """
        selected_uids = set(self.collection.selected_uids)
        selection = QItemSelection()
        last_column = self.columnCount() - 1

        def visit(item):
            # Returns (has_entities, all_entities_selected) and adds selected items to selection.
            uid = self.get_item_uid(item)
            if uid:
                has_entities, is_selected = True, uid in selected_uids
            else:
                has_entities, is_selected = False, True
                for i in range(item.childCount()):
                    child_has, child_selected = visit(item.child(i))
                    if child_has:
                        has_entities = True
                        is_selected = is_selected and child_selected
                is_selected = has_entities and is_selected
            if is_selected:
                selection.select(
                    self.indexFromItem(item, 0), self.indexFromItem(item, last_column)
                )
            return has_entities, is_selected

        root = self.invisibleRootItem()
        for i in range(root.childCount()):
            visit(root.child(i))

        was_syncing = self._syncing_selection
        self._syncing_selection = True
        try:
            self.selectionModel().select(
                selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
            )
        finally:
            self._syncing_selection = was_syncing

    def on_tree_selection_changed(self, selected, deselected):
        """
        Send a selection made by the user in the tree to the project selection store, as additions
        and removals (so that entities not shown in this tree keep their selection state).
        - Selecting a group item selects all the entities below it.
        - Deselecting a group item deselects all the entities below it only if the user acted on
          that group (it is the current item, e.g. Ctrl-click); a group deselected as a side effect,
          e.g. by clicking one of its entities, only loses the entities deselected explicitly.
        Then the tree is normalized to mirror the store (group items follow their entities).
        """
        if self._syncing_selection or self.signalsBlocked():
            return
        if getattr(self.view.parent, "selection_frozen", False):
            # A tool is running: undo the change (e.g. from a right-click) in the tree.
            self.set_selection_from_collection()
            return

        def items_in(item_selection):
            return [
                self.itemFromIndex(index)
                for index in item_selection.indexes()
                if index.column() == 0
            ]

        current_item = self.currentItem()
        added_uids = []
        for item in items_in(selected):
            added_uids.extend(self._leaf_uids(item))
        removed_uids = []
        for item in items_in(deselected):
            uid = self.get_item_uid(item)
            if uid:
                removed_uids.append(uid)
            elif item is current_item:
                removed_uids.extend(self._leaf_uids(item))
        added_uids = list(dict.fromkeys(added_uids))
        added_set = set(added_uids)
        removed_uids = [uid for uid in dict.fromkeys(removed_uids) if uid not in added_set]

        project = self.view.parent
        collection_name = self.collection.collection_name
        if removed_uids:
            project.set_selection(
                uids=removed_uids, mode="remove", collection=collection_name, source=self
            )
        if added_uids:
            project.set_selection(
                uids=added_uids, mode="add", collection=collection_name, source=self
            )
        # The store skips the source when notifying, so mirror it here.
        self.set_selection_from_collection()

    def on_item_clicked(self, item=None, column=None):
        """Clicking an already selected item does not change the selection, but the table tab
        of this collection is still brought to front in the project window."""
        if item is not None and item.isSelected():
            self.view.parent.show_collection_tab(self.collection.collection_name)

    def update_child_check_states(self, item, check_state):
        """
        Recursively updates the check state of child items in the hierarchical structure. This method
        iterates through all children of `item` and sets their check states to the specified `check_state`.
        It ensures that all nested child items have their check state updated by calling itself recursively.
        """
        for i in range(item.childCount()):
            child = item.child(i)
            child.setCheckState(0, check_state)
            self.update_child_check_states(child, check_state)

    def update_parent_check_states(self, item):
        """
        Updates the check state of the parent item in a tree structure based on the check
        states of its child items. This method recursively evaluates the state of parent
        items up the tree structure until the root.
        """
        parent = item.parent()
        if parent:
            children = [parent.child(i) for i in range(parent.childCount())]
            check_states = [child.checkState(0) for child in children]

            if all(state == Qt.Checked for state in check_states):
                parent.setCheckState(0, Qt.Checked)
            elif all(state == Qt.Unchecked for state in check_states):
                parent.setCheckState(0, Qt.Unchecked)
            else:
                parent.setCheckState(0, Qt.PartiallyChecked)

            self.update_parent_check_states(parent)

    def update_all_parent_check_states(self):
        """
        Updates the check states of all parent items in the tree. This method traverses through all
        the items in the tree in reverse order, updating the check states of their respective
        parent items based on the check states of their children.
        """
        all_items = self.findItems("", Qt.MatchContains | Qt.MatchRecursive)
        for item in reversed(all_items):
            if item.parent():
                self.update_parent_check_states(item)

    def on_checkbox_changed(self, item, column):
        """Sync once after Qt has propagated checkbox changes through the tree."""
        if column != 0 or item.checkState(0) == Qt.PartiallyChecked:
            return

        self._checkbox_timer.start(0)

    def toggle_with_menu(self, position):
        """
        Provides functionality to toggle the states of checkboxes for selected
        items through a context menu initiated at a given position.
        This method displays a context menu at the specified position, allowing
        the user to toggle the checkbox states of the selected items in the view.
        When the "Toggle Checkboxes" option is chosen, the method checks the state
        of each selected item's checkbox and switches it to the opposite state
        (either checked or unchecked). It also updates the state of
        child and parent checkboxes for the affected items to maintain consistency.
        A signal indicating that a checkbox has been toggled is then emitted.
        """
        item = self.itemAt(position)
        keep_selection = QApplication.keyboardModifiers() & Qt.ShiftModifier and bool(
            self.selectedItems()
        )
        if item:
            if not keep_selection:
                self.clearSelection()
                item.setSelected(True)
            self.setCurrentItem(item, 0, QItemSelectionModel.NoUpdate)
        selected_items = self.selectedItems()

        menu = QMenu()
        menu.setToolTipsVisible(True)
        toggle_action = menu.addAction("Toggle Checkboxes")
        toggle_action.setToolTip(
            "Hold Shift when right-clicking to keep multiple items selected "
            "and toggle their checkboxes together."
        )
        open_mesh_slicer_action = None
        if self._mesh_slicer_label_for_item(item) and hasattr(
            self.view, "show_mesh_slicer_dialog"
        ):
            open_mesh_slicer_action = menu.addAction("Open Mesh Slicer")

        well_view_actions = self._create_well_view_mode_menu(menu)

        # Add Labels submenu (Background collection only)
        background_labels_actions = None
        if self._can_show_labels():
            background_labels_actions = self._create_show_labels_submenu(menu, item)

        action = menu.exec_(self.viewport().mapToGlobal(position))
        if action is None:
            return

        if action == toggle_action:
            with QSignalBlocker(self):
                for item in selected_items:
                    parent = item.parent()
                    while parent is not None and not parent.isSelected():
                        parent = parent.parent()
                    if parent is not None:
                        continue  # Its selected ancestor already toggles this subtree.
                    new_state = (
                        Qt.Checked
                        if item.checkState(0) == Qt.Unchecked
                        else Qt.Unchecked
                    )
                    item.setCheckState(0, new_state)
                    self.update_child_check_states(item, new_state)
                    self.update_parent_check_states(item)
            self.emit_checkbox_toggled()

        if action == open_mesh_slicer_action:
            self._open_mesh_slicer_for_item(item)

        if well_view_actions:
            if action == well_view_actions.get("trace"):
                self._set_borehole_view_mode("trace")
            elif action == well_view_actions.get("cylinder"):
                self._set_borehole_view_mode("cylinder")

        if background_labels_actions:
            for name, act in background_labels_actions.items():
                if action == act:
                    property_name = name if name != "None" else None
                    self._show_background_labels(item, property_name)

    def _create_show_labels_submenu(self, parent_menu, item):
        uid = self.get_item_uid(item)
        if not uid:
            return None

        try:
            object_name = self.collection.get_uid_name(uid)
        except Exception:
            object_name = (item.text(1) or item.text(0) or "").strip()

        if not object_name:
            return None

        parent_menu.addSeparator()
        submenu = parent_menu.addMenu("Show Labels")
        action_group = QActionGroup(submenu)
        action_group.setExclusive(True)

        actions = {}
        none_action = submenu.addAction("None")
        none_action.setCheckable(True)
        # We don't easily know current state so we default to unchecked or leave it logic-less for now
        # Ideally we'd check if any labels are currently shown.
        none_action.setChecked(
            True
        )  # Default to None being checked? OR try to find out.
        action_group.addAction(none_action)
        actions["None"] = none_action

        action = submenu.addAction(object_name)
        action.setCheckable(True)
        action_group.addAction(action)
        actions[object_name] = action

        return actions

    def _can_show_labels(self):
        return getattr(
            self.collection, "collection_name", None
        ) == "backgrnd_coll" and hasattr(self.view, "show_labels")

    def _show_background_labels(self, item, property_name):
        uid = self.get_item_uid(item)
        if uid:
            self.view.show_labels(
                uid=uid,
                coll_name="backgrnd_coll",
                show_property=property_name,
            )

    def _create_well_view_mode_menu(self, parent_menu):
        """
        Create the submenu with borehole visualization options when right-clicking wells.
        """
        if not self._can_change_borehole_view_mode():
            return None

        parent_menu.addSeparator()
        submenu = parent_menu.addMenu("Borehole View Mode")
        action_group = QActionGroup(submenu)
        action_group.setExclusive(True)

        current_method = getattr(self.view, "trace_method", "trace")

        trace_action = submenu.addAction("Trace (flag)")
        trace_action.setCheckable(True)
        trace_action.setChecked(current_method == "trace")
        action_group.addAction(trace_action)

        cylinder_action = submenu.addAction("Cylinder")
        cylinder_action.setCheckable(True)
        cylinder_action.setChecked(current_method == "cylinder")
        action_group.addAction(cylinder_action)

        return {"trace": trace_action, "cylinder": cylinder_action}

    def _can_change_borehole_view_mode(self):
        """
        Return True when the current context supports borehole view changes.
        """
        return getattr(
            self.collection, "collection_name", None
        ) == "well_coll" and hasattr(self.view, "change_bore_vis")

    def _set_borehole_view_mode(self, method):
        """
        Apply the requested borehole visualization method on the active view.
        """
        if not self._can_change_borehole_view_mode():
            return
        try:
            self.view.change_bore_vis(method)
        except Exception as exc:
            if hasattr(self.view, "print_terminal"):
                self.view.print_terminal(f"Failed to set borehole view mode: {exc}")

    @preserve_selection
    def emit_checkbox_toggled(self):
        """
        To be used when checking/unchecking, to send the new state to the main application.
        Updates the checked state of items in the actors DataFrame based on the current
        state of checkboxes in the tree widget and emits a signal to notify listeners
        about the changes. This function processes all items in the tree widget, compares
        their checkbox state with the corresponding `show` state in the actors DataFrame,
        updates the DataFrame accordingly, and emits a signal with lists of unique
        identifiers (UIDs) for items that were turned on or off.
        """
        self._checkbox_timer.stop()
        shown_by_uid = dict(
            zip(self.view.actors_df["uid"], self.view.actors_df["show"])
        )
        # Update the checked state in actors_df based on the current tree state
        turn_on_uids = []
        turn_off_uids = []
        for item in self.findItems(
            "", Qt.MatchContains | Qt.MatchRecursive, 1
        ):  # Search in the name column (1)
            uid = self.get_item_uid(item)
            if uid in shown_by_uid:
                is_checked = item.checkState(0) == Qt.Checked
                is_shown = shown_by_uid[uid]
                if is_checked != is_shown:
                    if is_checked:
                        turn_on_uids.append(uid)
                    else:
                        turn_off_uids.append(uid)
        self.view.toggle_visibility(
            collection_name=self.collection.collection_name,
            turn_on_uids=turn_on_uids,
            turn_off_uids=turn_off_uids,
        )

    @preserve_selection
    def on_combo_changed(self, uid, prop_text):
        """
        To be used to send the new combo state to the main application.
        Updates the combo box value and handles property toggling for the associated item
        while maintaining the state of the current selection.
        """
        # Update the stored combo value
        self.view.toggle_property(
            collection_name=self.collection.collection_name,
            uid=uid,
            prop_text=prop_text,
        )

    def resize_columns(self):
        """
        Adjusts the width of all columns in a table to fit the content within each column. It iterates over
        all columns of the table and resizes them based on their content.
        """
        for i in range(self.columnCount()):
            self.resizeColumnToContents(i)

    @preserve_selection
    def update_properties_for_uids(self, uids):
        """
        Updates properties for the provided UIDs by manipulating combo boxes and updating corresponding
        dataframes. This method temporarily blocks signals to avoid unnecessary updates during the operation.
        """

        # Block signals temporarily to prevent unnecessary updates
        self.blockSignals(True)

        for uid in uids:
            # Get the row from collection.df for this UID
            row = self.collection.df.loc[
                self.collection.df[self.uid_label] == uid
            ].iloc[0]
            # how to pick name_item???
            items = self.findItems(
                row[self.name_label],
                Qt.MatchContains | Qt.MatchRecursive,
                1,
            )
            item = items[0]
            # remove item widget, then se a new one
            self.removeItemWidget(item, self.columnCount() - 1)
            self.setItemWidget(
                item,
                self.columnCount() - 1,
                self.create_property_combo(row=row),
            )

        # Unblock signals
        self.blockSignals(False)

    def get_item_uid(self, item):
        """
        Retrieves the unique identifier (UID) of a given item.
        """
        return item.data(0, Qt.UserRole)

    def _mesh_slicer_label_for_item(self, item):
        """
        Return the mesh slicer target label for the provided tree item, if available.
        """
        if not item or self.get_item_uid(item) is None:
            return None

        collection_name = getattr(self.collection, "collection_name", None)
        prefix = MESH_SLICER_COLLECTION_PREFIXES.get(collection_name)
        if not prefix:
            return None

        entity_name = (item.text(1) or item.text(0) or "").strip()
        if not entity_name:
            return None

        return f"{prefix}: {entity_name}"

    def _open_mesh_slicer_for_item(self, item):
        """
        Open the mesh slicer dialog for the specified tree item.
        """
        target_label = self._mesh_slicer_label_for_item(item)
        if not target_label:
            return
        if not hasattr(self.view, "show_mesh_slicer_dialog"):
            return

        dialog = getattr(self.view, "mesh_slicer_dialog", None)
        if dialog is None or not dialog.isVisible():
            dialog = self.view.show_mesh_slicer_dialog()
        else:
            try:
                dialog.raise_()
                dialog.activateWindow()
            except Exception:
                pass
        if dialog is None:
            return

        combo = getattr(dialog, "single_entity_combo", None)
        if not isinstance(combo, QComboBox):
            combo = dialog.findChild(QComboBox, "mesh_slicer_entity_combo")
        if not isinstance(combo, QComboBox):
            return

        current_index = combo.currentIndex()
        target_index = combo.findText(target_label)
        if target_index == -1:
            return

        combo.setCurrentIndex(target_index)
        if current_index == target_index:
            initializer = getattr(dialog, "initialize_entity_controls", None)
            if callable(initializer):
                initializer(target_label)

    def _recursive_cleanup(self, item):
        """
        Recursively cleans up the provided item and its children in a tree-like structure.
        """
        for i in range(item.childCount()):
            child = item.child(i)
            self._recursive_cleanup(child)

        # Remove and delete the widget
        widget = self.itemWidget(item, self.columnCount() - 1)
        if widget:
            widget.blockSignals(True)
            widget.deleteLater()
            self.removeItemWidget(item, self.columnCount() - 1)

    def _cleanup_tree_widgets(self):
        """
        Recursively cleans up tree widgets by accessing the root and its child items.
        """
        root = self.invisibleRootItem()
        for i in range(root.childCount()):
            item = root.child(i)
            self._recursive_cleanup(item)

    def _cleanup_empty_parents(self, item):
        """
        Removes empty parent items from a tree structure. This method is used to clean up
        the hierarchy by removing items that have no children.
        """
        if not item:
            return

        while item and item.childCount() == 0:
            parent = item.parent()
            if parent:
                parent.removeChild(item)
            else:
                index = self.indexOfTopLevelItem(item)
                self.takeTopLevelItem(index)
            item = parent
