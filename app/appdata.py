# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT

"""Persist application data in the active ctrlX solution, see samples-python/appdata"""

import datetime
import json
import os

# MUST be the same as configuration/appDirectories/name in the package-manifest.json
STORAGE_FOLDER = "CtrlxAppDemo"
STORAGE_FILE = "appdata.json"

# Fields that can be edited on the web page
FIELDS = {
    "note": "",
    "secretNumber": "1811",
}


def _common_path() -> str:
    """$SNAP_COMMON inside the snap, current folder when running in the build environment"""
    return os.getenv("SNAP_COMMON") if "SNAP" in os.environ else os.getcwd()


def storage_file(file_name: str = STORAGE_FILE) -> str:
    """full path of a file in the application data folder"""
    return os.path.join(_common_path(), "solutions", "activeConfiguration",
                        STORAGE_FOLDER, file_name)


def read_json(file_name: str):
    """read a JSON file of the application data folder

    Returns:
        str: OK, NOT_FOUND or LOAD_FAILED
        content of the file or None
    """
    path = storage_file(file_name)
    if not os.path.isfile(path):
        return "NOT_FOUND", None
    try:
        with open(path) as file:
            return "OK", json.load(file)
    except (OSError, ValueError) as error:
        print("ERROR Loading", path, "failed:", error, flush=True)
        return "LOAD_FAILED", None


def write_json(file_name: str, content) -> str:
    """write a JSON file into the application data folder

    Returns:
        str: OK, SOLUTION_NOT_MOUNTED or SAVE_FAILED
    """
    # Inside the snap the solution folder is provided by the active-solution content interface
    if "SNAP" in os.environ and not os.path.isdir(os.path.join(_common_path(), "solutions")):
        return "SOLUTION_NOT_MOUNTED"

    path = storage_file(file_name)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            json.dump(content, file, indent=2)
    except OSError as error:
        print("ERROR Saving", path, "failed:", error, flush=True)
        return "SAVE_FAILED"

    print("INFO Saved", path, flush=True)
    return "OK"


def load():
    """load the application data

    Returns:
        str: result text
        dict: application data (defaults if no file exists yet)
    """
    data = dict(FIELDS)
    data["savedAt"] = ""

    result, stored = read_json(STORAGE_FILE)
    if result == "NOT_FOUND":
        return "OK (no file yet, defaults)", data
    if result != "OK":
        return result, data
    if not isinstance(stored, dict):
        return "INVALID_FILE", data

    for key in data:
        if key in stored:
            data[key] = str(stored[key])
    return "OK", data


def save(values: dict):
    """save the application data

    Args:
        values (dict): new values, only keys of FIELDS are used

    Returns:
        str: result text
        dict: saved application data
    """
    data = {key: str(values.get(key, default)) for key, default in FIELDS.items()}
    data["savedAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return write_json(STORAGE_FILE, data), data
