"""
Canonical Mod model - single representation for all loaders.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional, List
import pathlib

@dataclass
class Dependency:
    mod_id: str
    version_range: str = "*"
    mandatory: bool = True
    type: str = "required"  # required, optional, incompatible, discouraged, recommends, suggests, conflicts, breaks
    environment: str = "both"  # client, server, both, *
    raw: str = ""
    parent: str = ""

@dataclass
class Mod:
    id: str  # canonical mod id, exact as declared (no pluralization)
    name: str
    version: str
    file_path: pathlib.Path
    file_name: str
    loader: str  # fabric, forge, neoforge, quilt, unknown
    environment: str = "*"  # client, server, *, both
    source: str = "mods"  # mods, jarjar_bundled, datapack, etc
    dependencies: List[Dependency] = field(default_factory=list)
    optional_dependencies: List[Dependency] = field(default_factory=list)
    conflicts: List[Dependency] = field(default_factory=list)
    provides: List[str] = field(default_factory=list)
    metadata_source: str = ""  # fabric.mod.json, neoforge.mods.toml, etc
    raw_metadata: str = ""

    @property
    def mod_id(self) -> str:
        return self.id
    @property
    def modId(self) -> str:
        return self.id

# For backward compat, alias ModInfo to Mod
ModInfo = Mod
