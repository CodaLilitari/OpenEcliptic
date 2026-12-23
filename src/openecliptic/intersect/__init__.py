"""Intersect Engine v0.8.0-beta target database, LZ4Pickler, writer, and verifier."""

from __future__ import annotations

from openecliptic.intersect.lz4pickler import (
    PickleHeaderInfo,
    inspect_header,
    pickle,
    pickle_string,
    unpickle,
    unpickle_string,
)
from openecliptic.intersect.schema import (
    EF_PRODUCT_VERSION,
    GAME_MIGRATION_IDS,
    GAME_TABLES,
    JSON_GUID_EMPTY,
    SQL_GUID_EMPTY,
    dotnet_time_binary,
    init_gamedata_db,
    json_guid,
    sql_guid,
)
from openecliptic.intersect.config import build_client_config, build_server_config
from openecliptic.intersect.maps import VALID_MAP_ATTRIBUTE_TYPES
from openecliptic.intersect.verify import VerificationResult, verify_gamedata_db
from openecliptic.intersect.writer import OutputExistsError, write_intersect_project

__all__ = [
    "EF_PRODUCT_VERSION",
    "GAME_MIGRATION_IDS",
    "GAME_TABLES",
    "JSON_GUID_EMPTY",
    "OutputExistsError",
    "PickleHeaderInfo",
    "SQL_GUID_EMPTY",
    "VALID_MAP_ATTRIBUTE_TYPES",
    "VerificationResult",
    "build_client_config",
    "build_server_config",
    "dotnet_time_binary",
    "init_gamedata_db",
    "inspect_header",
    "json_guid",
    "pickle",
    "pickle_string",
    "sql_guid",
    "unpickle",
    "unpickle_string",
    "verify_gamedata_db",
    "write_intersect_project",
]
