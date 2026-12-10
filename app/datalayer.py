# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT


import threading

from comm.datalayer import Metadata

import ctrlxdatalayer
import ctrlxdatalayer.subscription
from ctrlxdatalayer.variant import Result, Variant, VariantType

from app.ctrlx_datalayer_helper import get_client

# Variant getter per type, used for values delivered by the subscription
VARIANT_GETTERS = {
    VariantType.BOOL8: "get_bool8",
    VariantType.INT8: "get_int8",
    VariantType.UINT8: "get_uint8",
    VariantType.INT16: "get_int16",
    VariantType.UINT16: "get_uint16",
    VariantType.INT32: "get_int32",
    VariantType.UINT32: "get_uint32",
    VariantType.INT64: "get_int64",
    VariantType.UINT64: "get_uint64",
    VariantType.FLOAT32: "get_float32",
    VariantType.FLOAT64: "get_float64",
    VariantType.STRING: "get_string",
    VariantType.ARRAY_BOOL8: "get_array_bool8",
    VariantType.ARRAY_INT8: "get_array_int8",
    VariantType.ARRAY_UINT8: "get_array_uint8",
    VariantType.ARRAY_INT16: "get_array_int16",
    VariantType.ARRAY_UINT16: "get_array_uint16",
    VariantType.ARRAY_INT32: "get_array_int32",
    VariantType.ARRAY_UINT32: "get_array_uint32",
    VariantType.ARRAY_INT64: "get_array_int64",
    VariantType.ARRAY_UINT64: "get_array_uint64",
    VariantType.ARRAY_FLOAT32: "get_array_float32",
    VariantType.ARRAY_FLOAT64: "get_array_float64",
    VariantType.ARRAY_STRING: "get_array_string",
}


class DataLayer:
    """DataLayer
    """

    def __init__(self, ip="192.168.1.1",
                 user="boschrexroth",
                 password="boschrexroth",
                 ssl_port=443) -> None:
        """__init__
        """
        self.system = ctrlxdatalayer.system.System("")
        self.client = None

        # Subscription: latest values of the subscribed nodes, filled by the notify callback
        self.subscription = None
        self.subscription_properties = None
        self.live_values = {}
        self.live_lock = threading.Lock()
        self.notify_callback = self.__on_notify  # keep a reference for the C library

        # Variant type name of the last read value, shown on the web page
        self.last_read_type = ""

    def __enter__(self):
        """
        use the python context manager
        """
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """
        use the python context manager
        """
        self.system = None
        self.client = None

    def start(self):
        """
        start
        """
        self.system.start(False)

    def stop(self):
        """
        stop
        """
        self.close_subscription()
        self.system.stop(False)

    def connect_client(self, ip="192.168.1.1",
                       user="boschrexroth",
                       password="boschrexroth",
                       https_port=443):
        """
        client connect

        Args:
            ip (str, optional): device address. Defaults to "192.168.1.1".
            user (str, optional): username. Defaults to "boschrexroth".
            password (str, optional): password. Defaults to "boschrexroth".
            https_port (int, optional): port. Defaults to 443.

        Returns:
            client: client
            connection_string: connection string
        """

        self.client, connection_string = get_client(
            self.system, ip, user, password, https_port)

        return self.client, connection_string

    def read_node(self, address: str):
        """
        read node

        Args:
            address (str): address of the node

        Returns:
           see get_value
        """
        self.last_read_type = ""
        result, value = self.get_value(address)
        return result.name, value

    def write_node(self, address: str, value: str):
        """
        write node
        Args:
            address (str): address of node
            value (str): value

        Returns:
            Result: result
        """
        result = self.set_value(address, value)
        return result.name

    def browse_node(self, address: str):
        """browse node

        Args:
            address (str): address of the node, "" for the root

        Returns:
            Result: result
            list: names of the child nodes
        """
        result, data = self.client.browse_sync(address)
        if result != Result.OK:
            print("ERROR Browsing ctrlX Data Layer failed with:", result, flush=True)
            return result, []

        with data:
            return result, data.get_array_string()

    def subscribe_node(self, address: str):
        """subscribe node

        Creates the subscription on first use, then adds the node to it.

        Args:
            address (str): address of the node

        Returns:
            Result: result
        """
        address = address.strip("/")
        if self.subscription is None:
            self.subscription_properties = ctrlxdatalayer.subscription.create_properties(
                "python-webserver-sub", publish_interval=1000)
            result, self.subscription = self.client.create_subscription_sync(
                self.subscription_properties, self.notify_callback)
            if result != Result.OK or self.subscription is None:
                print("ERROR create_subscription_sync() failed with:", result, flush=True)
                self.close_subscription()
                return result

        with self.live_lock:
            if address in self.live_values:
                return Result.OK  # already subscribed
            self.live_values[address] = {'value': None, 'type': '', 'time': ''}

        result = self.subscription.subscribe(address)
        if result != Result.OK:
            print("ERROR Subscribing", address, "failed with:", result, flush=True)
            with self.live_lock:
                self.live_values.pop(address, None)
        return result

    def unsubscribe_node(self, address: str):
        """unsubscribe node

        Args:
            address (str): address of the node

        Returns:
            Result: result
        """
        address = address.strip("/")
        with self.live_lock:
            self.live_values.pop(address, None)

        if self.subscription is None:
            return Result.OK

        return self.subscription.unsubscribe(address)

    def get_live_values(self):
        """get live values

        Returns:
            dict: {address: {'value', 'type', 'time'}} of the subscribed nodes
        """
        with self.live_lock:
            return {address: dict(entry) for address, entry in self.live_values.items()}

    def close_subscription(self):
        """close subscription
        """
        if self.subscription is not None:
            self.subscription.unsubscribe_all()
            self.subscription.close()
            self.subscription = None

        if self.subscription_properties is not None:
            self.subscription_properties.close()
            self.subscription_properties = None

        with self.live_lock:
            self.live_values.clear()

    def __on_notify(self, result: Result, items, userdata):
        """__on_notify

        Called by the ctrlX Data Layer when subscribed values change.
        """
        if result != Result.OK or items is None:
            return

        for item in items:
            address = item.get_address().strip("/")
            data = item.get_data()
            variant_type = data.get_type()

            getter = VARIANT_GETTERS.get(variant_type)
            value = getattr(data, getter)() if getter else "(" + variant_type.name + ")"

            time = ctrlxdatalayer.subscription.to_datetime(
                item.get_timestamp()).strftime("%H:%M:%S")

            with self.live_lock:
                if address in self.live_values:
                    self.live_values[address] = {
                        'value': value, 'type': variant_type.name, 'time': time}

    def get_value(self, address):
        """
        get value

        Args:
            address (_type_): address of the node

        Returns:
            Result: result
            Variant: data
        """

        print("Reading", address, flush=True)

        result, data = self.client.read_sync(address)
        if result != Result.OK:
            print("ERROR Reading ctrlX Data Layer failed with:", result, flush=True)
            return result, data

        with data:

            variant_type = data.get_type()
            self.last_read_type = variant_type.name

            if variant_type == VariantType.ARRAY_BOOL8:
                return Result.OK, data.get_array_bool8()

            if variant_type == VariantType.ARRAY_FLOAT32:
                return Result.OK, data.get_array_float32()

            if variant_type == VariantType.ARRAY_FLOAT64:
                return Result.OK, data.get_array_float64()

            if variant_type == VariantType.ARRAY_INT16:
                return Result.OK, data.get_array_int16()

            if variant_type == VariantType.ARRAY_INT32:
                return Result.OK, data.get_array_int32()

            if variant_type == VariantType.ARRAY_INT64:
                return Result.OK, data.get_array_int64()

            if variant_type == VariantType.ARRAY_INT8:
                return Result.OK, data.get_array_int8()

            if variant_type == VariantType.ARRAY_STRING:
                return Result.OK, data.get_array_string()

            if variant_type == VariantType.ARRAY_UINT16:
                return Result.OK, data.get_array_uint16()

            if variant_type == VariantType.ARRAY_UINT32:
                return Result.OK, data.get_array_uint32()

            if variant_type == VariantType.ARRAY_UINT64:
                return Result.OK, data.get_array_uint64()

            if variant_type == VariantType.ARRAY_UINT8:
                return Result.OK, data.get_array_uint8()

            if variant_type == VariantType.BOOL8:
                return Result.OK, data.get_bool8()

            if variant_type == VariantType.FLATBUFFERS:
                return self.getFlatbuffersAsJsonStr(address, data)

            if variant_type == VariantType.FLOAT32:
                return Result.OK, data.get_float32()

            if variant_type == VariantType.FLOAT64:
                return Result.OK, data.get_float64()

            if variant_type == VariantType.INT16:
                return Result.OK, data.get_int16()

            if variant_type == VariantType.INT32:
                return Result.OK, data.get_int32()

            if variant_type == VariantType.INT64:
                return Result.OK, data.get_int64()

            if variant_type == VariantType.INT8:
                return Result.OK, data.get_int8()

            if variant_type == VariantType.STRING:
                return Result.OK, data.get_string()

            if variant_type == VariantType.UINT16:
                return Result.OK, data.get_uint16()

            if variant_type == VariantType.UINT32:
                return Result.OK, data.get_uint32()

            if variant_type == VariantType.UINT64:
                return Result.OK, data.get_uint64()

            if variant_type == VariantType.UINT8:
                return Result.OK, data.get_uint8()

            print(
                f"WARNING Supported Variant Type: {variant_type}", flush=True)
            return Result.UNSUPPORTED, None

    def getFlatbuffersAsJsonStr(self, addr: str, fbs_value: Variant):
        """getFlatbuffersAsJsonStr

        Args:
            addr (str): address of the node
            fbs_value (Variant): fbs value

        Returns:
            Result: result
        """
        result, fbs_metadata = self.client.metadata_sync(addr)
        if result != Result.OK:
            return result, ""

        metadata_root = Metadata.Metadata.GetRootAsMetadata(
            fbs_metadata.get_flatbuffers())
        if metadata_root is None:
            return result, ""

        address_read_type = ""
        for i in range(0, metadata_root.ReferencesLength()):
            reference = metadata_root.References(i)

            if reference is None:
                continue

            if reference.Type().decode('utf-8').lower() == "readtype":
                address_read_type = reference.TargetAddress().decode('utf-8')
                break

        if address_read_type == "":
            return Result.INVALID_VALUE, ""

        result, fbs_type = self.client.read_sync(address_read_type)
        if result != Result.OK:
            return result, ""

        result, jsonVariant = self.system.json_converter(
        ).converter_generate_json_complex(fbs_value, fbs_type, 2)
        if result != Result.OK:
            return result, ""

        return Result.OK, jsonVariant.get_string()

    def set_value(self, address, value):
        """set_value

        Args:
            address (_type_): address of node
            value (_type_): value

        Returns:
            Result: result
        """
        print("Checking VarianType of", address, flush=True)

        # Read first to check VariantType
        result, variant = self.client.read_sync(address)
        if result != Result.OK:
            return result

        with variant:

            variant_type = variant.get_type()

            if variant_type == VariantType.BOOL8:
                variant.set_bool8(bool(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.FLOAT32:
                variant.set_float32(float(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.FLOAT64:
                variant.set_float64(float(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.INT16:
                variant.set_int16(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.INT32:
                variant.set_int32(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.INT64:
                variant.set_int64(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.INT8:
                variant.set_int8(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.STRING:
                variant.set_string(value)
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.UINT16:
                variant.set_uint16(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.UINT32:
                variant.set_uint32(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.UINT64:
                variant.set_uint64(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            if variant_type == VariantType.UINT8:
                variant.set_uint8(int(value))
                result, _ = self.client.write_sync(address, variant)
                return result

            print("ERROR Unsupported Variant Type:", variant_type, flush=True)
            return Result.UNSUPPORTED
