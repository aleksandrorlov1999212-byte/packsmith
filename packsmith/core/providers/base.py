from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

@dataclass
class ProviderVersion:
    version_id: str
    version_number: str
    mc_versions: list
    loaders: list
    dependencies: list  # list of {project_id/slug, versionRequirement}
    files: list  # list of {filename, url}

class ModProvider(ABC):
    @abstractmethod
    def search_mod(self, query: str) -> list[dict]: pass
    @abstractmethod
    def get_mod_versions(self, project_id: str, mc_version: str=None, loader: str=None) -> list[ProviderVersion]: pass
    @abstractmethod
    def get_version_metadata(self, project_id: str, version_id: str) -> Optional[ProviderVersion]: pass
    @abstractmethod
    def get_dependencies(self, project_id: str, version_id: str) -> list: pass
    @abstractmethod
    def get_compatible_versions(self, project_id: str, mc_version: str, loader: str) -> list[ProviderVersion]: pass
