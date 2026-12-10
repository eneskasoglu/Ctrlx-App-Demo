# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT

"""The app as ctrlX Data Layer provider: nodes created from the web page and the App Data values

Based on samples-python/datalayer.provider.all-data (ProviderNodeAllData, NodeManagerAllData).
"""

import re
import threading

import ctrlxdatalayer
from comm.datalayer import NodeClass
from ctrlxdatalayer.metadata_utils import MetadataBuilder
from ctrlxdatalayer.provider_node import NodeCallback, ProviderNode, ProviderNodeCallbacks
from ctrlxdatalayer.variant import Result, Variant, VariantType

import app.appdata
from app.ctrlx_datalayer_helper import get_provider
from app.datalayer import ARRAY_SETTERS, SCALAR_SETTERS, set_variant_from_text, variant_text

ROOT = "sdk/py/webserver"
NODES_BRANCH = ROOT + "/nodes/"
APPDATA_BRANCH = ROOT + "/appdata/"

# Definitions of the nodes created on the web page, stored next to appdata.json
NODES_FILE = "nodes.json"

ADDRESS_PATTERN = re.compile(r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")

# Types that can be created on the web page
CREATABLE_TYPES = list(SCALAR_SETTERS) + list(ARRAY_SETTERS)


def type_path(variant_type: VariantType) -> str:
    """Data Layer type address, e.g. types/datalayer/int8 or types/datalayer/array-of-int8"""
    if variant_type in ARRAY_SETTERS:
        _, element_type = ARRAY_SETTERS[variant_type]
        return "types/datalayer/array-of-" + element_type.name.lower()
    return "types/datalayer/" + variant_type.name.lower()


class DemoNode:
    """One provider node; keeps its value in memory like ProviderNodeAllData"""

    def __init__(self, manager, address: str, name: str, variant_type: VariantType, data: Variant,
                 writable: bool, persistent: bool, description: str):
        self.manager = manager
        self.address = address
        self.name = name
        self.variant_type = variant_type
        self.writable = writable
        self.persistent = persistent
        self.initial_text = variant_text(data)

        self.data = data
        self.data_lock = threading.Lock()

        self.cbs = ProviderNodeCallbacks(
            self.__on_create,
            self.__on_remove,
            self.__on_browse,
            self.__on_read,
            self.__on_write,
            self.__on_metadata
        )
        self.provider_node = ProviderNode(self.cbs)

        self.metadata = MetadataBuilder.create_metadata(
            name, description, "", "", NodeClass.NodeClass.Variable,
            read_allowed=True, write_allowed=writable, create_allowed=False, delete_allowed=False,
            browse_allowed=True, type_path=type_path(variant_type))

    def value_text(self) -> str:
        """current value as text"""
        with self.data_lock:
            return variant_text(self.data)

    def set_text(self, text: str) -> Result:
        """set the value from the app itself (not over the Data Layer)"""
        data = Variant()
        result = set_variant_from_text(data, self.variant_type, text)
        if result != Result.OK:
            data.close()
            return result
        with self.data_lock:
            self.data.close()
            self.data = data
        return Result.OK

    def close(self):
        """release the C resources"""
        self.provider_node.close()
        self.metadata.close()
        with self.data_lock:
            self.data.close()

    def __on_create(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, data: Variant, cb: NodeCallback):
        cb(Result.UNSUPPORTED, None)

    def __on_remove(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, cb: NodeCallback):
        cb(Result.UNSUPPORTED, None)

    def __on_browse(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, cb: NodeCallback):
        cb(Result.OK, None)

    def __on_read(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, data: Variant, cb: NodeCallback):
        with self.data_lock:
            cb(Result.OK, self.data)

    def __on_write(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, data: Variant, cb: NodeCallback):
        if not self.writable:
            cb(Result.PERMISSION_DENIED, None)
            return

        if data.get_type() != self.variant_type:
            cb(Result.TYPE_MISMATCH, None)
            return

        print("Provider write", self.address, flush=True)
        with self.data_lock:
            self.data.close()
            _, self.data = data.clone()
        cb(Result.OK, data)

        # Persist outside of the data lock
        self.manager.on_node_written(self)

    def __on_metadata(self, userdata: ctrlxdatalayer.clib.userData_c_void_p, address: str, cb: NodeCallback):
        cb(Result.OK, self.metadata)


class ProviderManager:
    """Starts the provider, registers the nodes and stores their definitions"""

    def __init__(self, system: ctrlxdatalayer.system.System, client):
        self.system = system
        self.client = client     # used to check that an address is free
        self.provider = None
        self.connection_string = ""
        self.nodes = {}          # address -> DemoNode (created on the web page)
        self.appdata_nodes = {}  # field -> DemoNode
        self.lock = threading.RLock()

    def is_connected(self) -> bool:
        return self.provider is not None

    def start(self, ip: str, https_port: int):
        """connect the provider and register all nodes"""
        self.provider, self.connection_string = get_provider(self.system, ip=ip, ssl_port=https_port)
        if self.provider is None:
            print("ERROR Provider connection failed:", self.connection_string, flush=True)
            return False
        print("INFO Provider connected:", self.connection_string, flush=True)

        self.__create_appdata_nodes()
        self.__create_stored_nodes()
        return True

    def stop(self):
        """unregister all nodes and close the provider"""
        if self.provider is None:
            return
        with self.lock:
            for node in list(self.nodes.values()) + list(self.appdata_nodes.values()):
                self.provider.unregister_node(node.address)
                node.close()
            self.nodes.clear()
            self.appdata_nodes.clear()
        self.provider.stop()
        self.provider.close()
        self.provider = None

    def address_in_use(self, address: str) -> bool:
        """True if the address is already a node or a folder in the Data Layer

        IMPORTANT: the Data Layer accepts a second registration of an existing address,
        and unregistering it later also removes the node of the other app.
        So never register an address that is already in use.
        """
        result, data = self.client.read_sync(address)
        data.close()
        if result != Result.INVALID_ADDRESS:
            return True  # a node (or not readable, e.g. PERMISSION_DENIED): in use

        result, data = self.client.browse_sync(address)
        with data:
            children = data.get_array_string() if result == Result.OK else []
        return bool(children)  # a folder with nodes of some app

    # --- nodes created on the web page ---

    def create_node(self, address: str, type_name: str, value: str, writable: bool, persistent: bool,
                    save: bool = True) -> str:
        """create and register a node at a free address

        Returns:
            str: result text
        """
        if self.provider is None:
            return "PROVIDER_NOT_CONNECTED"

        address = str(address).strip().strip("/")
        if len(address) > 256 or not ADDRESS_PATTERN.match(address):
            return "INVALID_ADDRESS (parts of letters, digits, - and _ separated by /)"

        variant_type = VariantType.__members__.get(str(type_name))
        if variant_type not in CREATABLE_TYPES:
            return "UNSUPPORTED_TYPE"

        with self.lock:
            own = list(self.nodes) + [node.address for node in self.appdata_nodes.values()]
            for other in own:
                if address == other:
                    return "ALREADY_EXISTS"
                if address.startswith(other + "/") or other.startswith(address + "/"):
                    return "ADDRESS_CONFLICT (a node cannot be inside another node: " + other + ")"

            if self.address_in_use(address):
                return "ADDRESS_IN_USE (already provided by another app)"

            data = Variant()
            result = set_variant_from_text(data, variant_type, str(value))
            if result != Result.OK:
                data.close()
                return result.name

            node = DemoNode(self, address, address.split("/")[-1], variant_type, data,
                            bool(writable), bool(persistent), "Created on the Provider page")
            result = self.provider.register_node(node.address, node.provider_node)
            if result != Result.OK:
                node.close()
                return result.name

            self.nodes[address] = node
            print("INFO Provider node created:", node.address, variant_type.name, flush=True)
            if save:
                return self.__save_nodes()
            return "OK"

    def remove_node(self, address: str) -> str:
        """unregister a node created on the web page (only nodes of this app)"""
        with self.lock:
            node = self.nodes.pop(str(address).strip().strip("/"), None)
            if node is None:
                return "NOT_FOUND"
            self.provider.unregister_node(node.address)
            node.close()
            print("INFO Provider node removed:", node.address, flush=True)
            return self.__save_nodes()

    def list_nodes(self) -> list:
        """all nodes of the app for the web page"""
        with self.lock:
            entries = []
            for kind, nodes in (("appdata", self.appdata_nodes), ("node", self.nodes)):
                for node in nodes.values():
                    entries.append({
                        "kind": kind,
                        "name": node.name,
                        "address": node.address,
                        "type": node.variant_type.name,
                        "writable": node.writable,
                        "persistent": node.persistent,
                        "value": node.value_text(),
                    })
            return entries

    def on_node_written(self, node: DemoNode):
        """called after a successful write over the Data Layer"""
        if node in self.appdata_nodes.values():
            values = {field: n.value_text() for field, n in self.appdata_nodes.items()}
            result, _ = app.appdata.save(values)
            print("INFO App Data saved after Data Layer write:", result, flush=True)
            return

        if node.persistent:
            # No manager lock here: this runs in a Data Layer thread while the web thread
            # may hold the lock and wait for the Data Layer (unregister_node)
            self.__save_nodes()

    def __save_nodes(self) -> str:
        nodes = list(self.nodes.values())  # snapshot
        definitions = [{
            "address": node.address,
            "type": node.variant_type.name,
            "writable": node.writable,
            "persistent": node.persistent,
            "initial": node.initial_text,
            "value": node.value_text(),
        } for node in nodes]
        return app.appdata.write_json(NODES_FILE, {"nodes": definitions})

    def __create_stored_nodes(self):
        result, content = app.appdata.read_json(NODES_FILE)
        if result != "OK" or not isinstance(content, dict):
            return
        for definition in content.get("nodes", []):
            if not isinstance(definition, dict):
                continue
            # older files stored only the name below NODES_BRANCH
            address = definition.get("address") or NODES_BRANCH + str(definition.get("name", ""))
            persistent = bool(definition.get("persistent", False))
            value = definition.get("value" if persistent else "initial", "")
            result = self.create_node(address, definition.get("type", ""), value,
                                      bool(definition.get("writable", True)), persistent, save=False)
            print("INFO Restoring provider node", address, ":", result, flush=True)

    # --- App Data values as nodes ---

    def __create_appdata_nodes(self):
        _, values = app.appdata.load()
        with self.lock:
            for field in app.appdata.FIELDS:
                address = APPDATA_BRANCH + field
                if self.address_in_use(address):
                    # e.g. the snap and main.py in the build environment run at the same time
                    print("WARNING", address, "is already provided by another app, skipped", flush=True)
                    continue
                data = Variant()
                data.set_string(str(values.get(field, "")))
                node = DemoNode(self, address, field, VariantType.STRING, data,
                                True, True, "App Data value, stored in appdata.json")
                result = self.provider.register_node(node.address, node.provider_node)
                if result != Result.OK:
                    print("ERROR Registering", node.address, "failed:", result, flush=True)
                    node.close()
                    continue
                self.appdata_nodes[field] = node

    def update_appdata_nodes(self, values: dict):
        """called after App Data was saved on the web page"""
        with self.lock:
            for field, node in self.appdata_nodes.items():
                if field in values:
                    node.set_text(str(values[field]))
