from typing import TypeAlias


Version: TypeAlias = float
FlagsCount: TypeAlias = int

# Feature order for each version. Versions not listed explicitly use the
# latest layout (version floor semantics, same as upstream scfile).
VERSION_FEATURES: dict[Version, tuple[str, ...]] = {
    7.0: ("skeleton", "uv", "normals", "colors"),
    8.0: ("skeleton", "uv", "normals", "tangents", "colors"),
}

LATEST_FEATURES: tuple[str, ...] = (
    "skeleton",
    "uv",
    "uv2",
    "normals",
    "tangents",
    "colors",
)

VERSION_FLAGS: dict[Version, FlagsCount] = {
    7.0: 4,
    8.0: 5,
    9.0: 6,
    10.0: 6,
    11.0: 6,
    12.0: 6,
    15.0: 6,
}

SUPPORTED_VERSIONS: list[Version] = list(VERSION_FLAGS.keys())


def version_features(version: Version) -> tuple[str, ...]:
    return VERSION_FEATURES.get(version, LATEST_FEATURES)
