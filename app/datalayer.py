# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT


import ast
import datetime
import json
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

# Value range of the integer types
INT_RANGES = {
    VariantType.INT8: (-2**7, 2**7 - 1),
    VariantType.UINT8: (0, 2**8 - 1),
    VariantType.INT16: (-2**15, 2**15 - 1),
    VariantType.UINT16: (0, 2**16 - 1),
    VariantType.INT32: (-2**31, 2**31 - 1),
    VariantType.UINT32: (0, 2**32 - 1),
    VariantType.INT64: (-2**63, 2**63 - 1),
    VariantType.UINT64: (0, 2**64 - 1),
}

FLOAT32_MAX = 3.4028234663852886e38

# Variant setter per scalar type
SCALAR_SETTERS = {
    VariantType.BOOL8: "set_bool8",
    VariantType.INT8: "set_int8",
    VariantType.UINT8: "set_uint8",
    VariantType.INT16: "set_int16",
    VariantType.UINT16: "set_uint16",
    VariantType.INT32: "set_int32",
    VariantType.UINT32: "set_uint32",
    VariantType.INT64: "set_int64",
    VariantType.UINT64: "set_uint64",
    VariantType.FLOAT32: "set_float32",
    VariantType.FLOAT64: "set_float64",
    VariantType.STRING: "set_string",
    VariantType.TIMESTAMP: "set_datetime",
}

# Variant setter and element type per array type
ARRAY_SETTERS = {
    VariantType.ARRAY_BOOL8: ("set_array_bool8", VariantType.BOOL8),
    VariantType.ARRAY_INT8: ("set_array_int8", VariantType.INT8),
    VariantType.ARRAY_UINT8: ("set_array_uint8", VariantType.UINT8),
    VariantType.ARRAY_INT16: ("set_array_int16", VariantType.INT16),
    VariantType.ARRAY_UINT16: ("set_array_uint16", VariantType.UINT16),
    VariantType.ARRAY_INT32: ("set_array_int32", VariantType.INT32),
    VariantType.ARRAY_UINT32: ("set_array_uint32", VariantType.UINT32),
    VariantType.ARRAY_INT64: ("set_array_int64", VariantType.INT64),
    VariantType.ARRAY_UINT64: ("set_array_uint64", VariantType.UINT64),
    VariantType.ARRAY_FLOAT32: ("set_array_float32", VariantType.FLOAT32),
    VariantType.ARRAY_FLOAT64: ("set_array_float64", VariantType.FLOAT64),
    VariantType.ARRAY_STRING: ("set_array_string", VariantType.STRING),
    VariantType.ARRAY_OF_TIMESTAMP: ("set_array_datetime", VariantType.TIMESTAMP),
}


def format_datetime(value: datetime.datetime) -> str:
    """timestamp as text, e.g. 2014-07-13 00:00:00 (can be written back)"""
    return value.isoformat(sep=" ")


def variant_value(data: Variant):
    """Python value of a Variant (except FLATBUFFERS)

    Returns:
        Result: OK or UNSUPPORTED
        value: bool, int, float, str or a list of them
    """
    variant_type = data.get_type()

    if variant_type == VariantType.TIMESTAMP:
        return Result.OK, format_datetime(data.get_datetime())

    if variant_type == VariantType.ARRAY_OF_TIMESTAMP:
        return Result.OK, [format_datetime(item) for item in data.get_array_datetime()]

    getter = VARIANT_GETTERS.get(variant_type)
    if getter is None:
        return Result.UNSUPPORTED, None
    return Result.OK, getattr(data, getter)()


def parse_element(variant_type: VariantType, text: str):
    """Convert the text of one value into the Python value for the given scalar type

    Raises:
        ValueError: text does not fit the type
    """
    if variant_type == VariantType.STRING:
        return text

    text = text.strip()

    if variant_type == VariantType.BOOL8:
        if text.lower() in ("true", "1", "on", "yes"):
            return True
        if text.lower() in ("false", "0", "off", "no"):
            return False
        raise ValueError("expected true or false, got '" + text + "'")

    if variant_type in INT_RANGES:
        number = int(text)
        low, high = INT_RANGES[variant_type]
        if number < low or number > high:
            raise ValueError(f"{number} is outside {variant_type.name} range {low}..{high}")
        return number

    if variant_type in (VariantType.FLOAT32, VariantType.FLOAT64):
        number = float(text)
        if variant_type == VariantType.FLOAT32 and abs(number) > FLOAT32_MAX:
            raise ValueError(f"{number} is outside FLOAT32 range")
        return number

    if variant_type == VariantType.TIMESTAMP:
        # e.g. 2014-07-13, 2014-07-13 08:30:00 or 2014-07-13T08:30:00.123
        return datetime.datetime.fromisoformat(text)

    raise ValueError("unsupported element type " + variant_type.name)


def split_array(text: str) -> list:
    """Split the text of an array value into the texts of its elements

    Accepted: 1, 2, 3   or   [1, 2, 3]   or a JSON array like ["Red", "Green"]
    or the Python list shown by Read like ['Red', 'Green'] or ['2014-07-13 00:00:00']
    """
    text = text.strip()

    if text.startswith("[") and text.endswith("]"):
        # JSON first, then the Python list syntax shown by Read (literals only, no code is run)
        for parse in (json.loads, ast.literal_eval):
            try:
                items = parse(text)
            except (ValueError, SyntaxError, TypeError, RecursionError):
                continue
            if isinstance(items, list):
                return [item if isinstance(item, str) else json.dumps(item) for item in items]
        text = text[1:-1].strip()

    if len(text) <= 0:
        return []

    items = [item.strip() for item in text.split(",")]
    # remove quotes around the elements: 'Red' or "Red"
    return [item[1:-1] if len(item) >= 2 and item[0] == item[-1] and item[0] in "'\"" else item
            for item in items]


def set_variant_from_text(variant: Variant, variant_type: VariantType, text: str) -> Result:
    """Convert the text into a value of the given type and store it in the variant

    Returns:
        Result: OK, INVALID_VALUE (text does not fit the type) or UNSUPPORTED (type)
    """
    try:
        if variant_type in SCALAR_SETTERS:
            new_value = parse_element(variant_type, text)
            return getattr(variant, SCALAR_SETTERS[variant_type])(new_value)

        if variant_type in ARRAY_SETTERS:
            setter, element_type = ARRAY_SETTERS[variant_type]
            new_value = [parse_element(element_type, item) for item in split_array(text)]
            return getattr(variant, setter)(new_value)

    except (ValueError, TypeError) as error:
        print("ERROR Invalid value for", variant_type.name, ":", error, flush=True)
        return Result.INVALID_VALUE

    print("ERROR Unsupported Variant Type:", variant_type, flush=True)
    return Result.UNSUPPORTED


def variant_text(data: Variant) -> str:
    """Value of a Variant as text in the format accepted by set_variant_from_text"""
    result, value = variant_value(data)
    if result != Result.OK:
        return ""
    if isinstance(value, list):
        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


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

            value_result, value = variant_value(data)
            if value_result != Result.OK:
                value = "(" + variant_type.name + ")"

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

            if variant_type == VariantType.FLATBUFFERS:
                return self.getFlatbuffersAsJsonStr(address, data)

            result, value = variant_value(data)
            if result != Result.OK:
                print("WARNING Unsupported Variant Type:", variant_type, flush=True)
            return result, value

    def get_flatbuffers_type(self, addr: str, reference_types):
        """get_flatbuffers_type: read the bfbs type of a flatbuffers node

        Args:
            addr (str): address of the node
            reference_types (list): metadata reference types to look for, e.g. ["writetype", "readtype"]

        Returns:
            Result: result
            Variant: type (bfbs) or None
        """
        result, fbs_metadata = self.client.metadata_sync(addr)
        if result != Result.OK:
            return result, None

        with fbs_metadata:
            metadata_root = Metadata.Metadata.GetRootAsMetadata(
                fbs_metadata.get_flatbuffers())
            if metadata_root is None:
                return Result.INVALID_VALUE, None

            references = {}
            for i in range(0, metadata_root.ReferencesLength()):
                reference = metadata_root.References(i)
                if reference is None:
                    continue
                references[reference.Type().decode('utf-8').lower()] = \
                    reference.TargetAddress().decode('utf-8')

        for reference_type in reference_types:
            type_address = references.get(reference_type, "")
            if type_address != "":
                return self.client.read_sync(type_address)

        return Result.INVALID_VALUE, None

    def getFlatbuffersAsJsonStr(self, addr: str, fbs_value: Variant):
        """getFlatbuffersAsJsonStr

        Args:
            addr (str): address of the node
            fbs_value (Variant): fbs value

        Returns:
            Result: result
            str: value as JSON
        """
        result, fbs_type = self.get_flatbuffers_type(addr, ["readtype"])
        if result != Result.OK:
            return result, ""

        with fbs_type:
            result, jsonVariant = self.system.json_converter(
            ).converter_generate_json_complex(fbs_value, fbs_type, 2)
        if result != Result.OK:
            return result, ""

        with jsonVariant:
            return Result.OK, jsonVariant.get_string()

    def write_flatbuffers(self, address: str, value: str):
        """write_flatbuffers: convert a JSON text into flatbuffers and write it

        Args:
            address (str): address of the node
            value (str): value as JSON, e.g. as shown by Read

        Returns:
            Result: result
        """
        result, fbs_type = self.get_flatbuffers_type(address, ["writetype", "readtype"])
        if result != Result.OK:
            return result

        with fbs_type:
            result, data, error = self.system.json_converter().parse_json_complex(value, fbs_type)

        with error:
            if result != Result.OK:
                print("ERROR Converting JSON to flatbuffers failed:", result, error.get_string(), flush=True)
                data.close()
                return Result.INVALID_VALUE

        with data:
            result, _ = self.client.write_sync(address, data)
        return result

    def set_value(self, address, value):
        """set_value

        Args:
            address (str): address of node
            value (str): value as text
                         scalars: 42, -0.5, true, Hello, 2014-07-13 08:30:00
                         arrays:  1, 2, 3  or  [1, 2, 3]  or  ["Red", "Green"]
                         flatbuffers: JSON as shown by Read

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

            if variant_type == VariantType.FLATBUFFERS:
                return self.write_flatbuffers(address, value)

            result = set_variant_from_text(variant, variant_type, value)
            if result != Result.OK:
                return result

            result, _ = self.client.write_sync(address, variant)
            return result
