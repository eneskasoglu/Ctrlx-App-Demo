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


def storage_file() -> str:
    """full path of the application data file"""
    return os.path.join(_common_path(), "solutions", "activeConfiguration",
                        STORAGE_FOLDER, STORAGE_FILE)


def load():
    """load the application data

    Returns:
        str: result text
        dict: application data (defaults if no file exists yet)
    """
    data = dict(FIELDS)
    data["savedAt"] = ""

    path = storage_file()
    if not os.path.isfile(path):
        return "OK (no file yet, defaults)", data

    try:
        with open(path) as file:
            stored = json.load(file)
    except (OSError, ValueError) as error:
        print("ERROR Loading application data from", path, "failed:", error, flush=True)
        return "LOAD_FAILED", data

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

    # Inside the snap the solution folder is provided by the active-solution content interface
    if "SNAP" in os.environ and not os.path.isdir(os.path.join(_common_path(), "solutions")):
        return "SOLUTION_NOT_MOUNTED", data

    path = storage_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            json.dump(data, file, indent=2)
    except OSError as error:
        print("ERROR Saving application data to", path, "failed:", error, flush=True)
        return "SAVE_FAILED", data

    print("INFO Saved application data to", path, flush=True)
    return "OK", data
