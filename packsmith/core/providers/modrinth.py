"""
Modrinth provider - real API.
Docs: https://docs.modrinth.com/api
Location: packsmith/core/providers/modrinth.py
"""
from __future__ import annotations
import urllib.request, urllib.parse, json, pathlib
from .base import ModProvider, ProviderVersion
from .cache import SimpleCache

API = "https://api.modrinth.com/v2"

class ModrinthProvider(ModProvider):
    def __init__(self, cache_dir: pathlib.Path=None):
        self.cache = SimpleCache(cache_dir or pathlib.Path.home()/".cache/packsmith/modrinth", ttl=1800)

    def _get(self, path: str, cache_key: str=None):
        if cache_key:
            c=self.cache.get(cache_key)
            if c is not None: return c
        url = API + path
        req = urllib.request.Request(url, headers={"User-Agent":"Packsmith/0.1 (prototype)"})
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.loads(r.read().decode("utf-8"))
                if cache_key: self.cache.set(cache_key, data)
                return data
        except Exception as e:
            # network failure -> return None/empty
            return None

    def search_mod(self, query: str) -> list[dict]:
        q = urllib.parse.quote(query)
        data = self._get(f"/search?query={q}&limit=8", cache_key=f"search:{query}")
        if not data: return []
        return data.get("hits",[])

    def _to_provider_version(self, v: dict) -> ProviderVersion:
        return ProviderVersion(
            version_id=v.get("id",""),
            version_number=v.get("version_number",""),
            mc_versions=v.get("game_versions",[]),
            loaders=v.get("loaders",[]),
            dependencies=v.get("dependencies",[]),
            files=v.get("files",[])
        )

    def get_mod_versions(self, project_id: str, mc_version: str=None, loader: str=None) -> list[ProviderVersion]:
        # project_id can be slug or id
        params=[]
        if mc_version: params.append(f"game_versions=[\"{mc_version}\"]")
        if loader: params.append(f"loaders=[\"{loader}\"]")
        qs = "&".join(params)
        path = f"/project/{project_id}/version" + (f"?{qs}" if qs else "")
        data = self._get(path, cache_key=f"versions:{project_id}:{mc_version}:{loader}")
        if not data: return []
        return [self._to_provider_version(x) for x in data]

    def get_version_metadata(self, project_id: str, version_id: str):
        data = self._get(f"/version/{version_id}", cache_key=f"version:{version_id}")
        if not data: return None
        return self._to_provider_version(data)

    def get_dependencies(self, project_id: str, version_id: str):
        v = self.get_version_metadata(project_id, version_id)
        return v.dependencies if v else []

    def get_compatible_versions(self, project_id: str, mc_version: str, loader: str):
        return self.get_mod_versions(project_id, mc_version, loader)

    # helper to resolve slug -> id via search/project
    def resolve_project(self, mod_id: str) -> str | None:
        # try direct project fetch
        data = self._get(f"/project/{mod_id}", cache_key=f"project:{mod_id}")
        if data and data.get("id"): return data.get("id")
        # fallback search
        hits = self.search_mod(mod_id)
        if hits:
            # prefer exact slug match
            for h in hits:
                if h.get("slug")==mod_id or h.get("project_id")==mod_id:
                    return h.get("project_id")
            return hits[0].get("project_id")
        return None
