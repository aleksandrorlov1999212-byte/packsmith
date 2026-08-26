"""
Instance scanner - canonical.
"""
from __future__ import annotations
import json, re, zipfile, pathlib
from dataclasses import dataclass, field
from typing import Optional

from packsmith.mods.metadata_parser import parse_jar_metadata
from packsmith.mods.model import Mod

@dataclass
class InstanceInfo:
    path: pathlib.Path
    minecraft_version: Optional[str] = None
    loader: Optional[str] = None
    loader_version: Optional[str] = None
    mods: list[Mod] = field(default_factory=list)
    crash_reports: list[dict] = field(default_factory=list)
    latest_log: Optional[str] = None
    errors: list[str] = field(default_factory=list)

def _read_json(p: pathlib.Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except:
        return None

def _extract_jarjar_mods(zip_file: zipfile.ZipFile, outer_path: str) -> list[Mod]:
    import io
    bundled = []
    for name in zip_file.namelist():
        if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
            try:
                inner_bytes = zip_file.read(name)
                with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
                    if "fabric.mod.json" in inner.namelist():
                        data = json.loads(inner.read("fabric.mod.json").decode("utf-8"))
                        from packsmith.mods.metadata_parser import parse_fabric_mod_json
                        m = parse_fabric_mod_json(data, pathlib.Path(name).name, f"{outer_path}!{name}")
                        bundled.append(m)
                    else:
                        for cand in ("META-INF/neoforge.mods.toml","META-INF/mods.toml"):
                            if cand in inner.namelist():
                                text = inner.read(cand).decode("utf-8", errors="ignore")
                                from packsmith.mods.metadata_parser import _parse_mods_toml_canonical
                                hint = "neoforge" if "neoforge" in cand else "forge"
                                mods = _parse_mods_toml_canonical(text, pathlib.Path(name).name, f"{outer_path}!{name}", loader_hint=hint)
                                for mm in mods:
                                    mm.file_name = pathlib.Path(name).name
                                    mm.file_path = pathlib.Path(f"{outer_path}!{name}")
                                    mm.source = "jarjar_bundled"
                                    mm.loader = hint
                                bundled.extend(mods)
                                break
            except Exception:
                continue
    return bundled

def scan_instance(instance_path: str | pathlib.Path) -> InstanceInfo:
    p = pathlib.Path(instance_path)
    info = InstanceInfo(path=p)
    # loader detection
    mmc = p / "mmc-pack.json"
    if mmc.exists():
        j = _read_json(mmc)
        if j:
            for comp in j.get("components",[]):
                uid = comp.get("uid","")
                ver = comp.get("version","")
                if uid == "net.minecraft": info.minecraft_version = ver
                elif uid == "net.fabricmc.fabric-loader": info.loader="fabric"; info.loader_version=ver
                elif uid == "org.quiltmc.quilt-loader": info.loader="quilt"; info.loader_version=ver
                elif uid in ("net.minecraftforge","net.neoforged"): info.loader="forge" if "forge" in uid else "neoforge"; info.loader_version=ver
    meta = p / "packsmith.json"
    if meta.exists():
        j = _read_json(meta)
        if j:
            if j.get("minecraftVersion"): info.minecraft_version=j["minecraftVersion"]
            if j.get("loader"): info.loader=j["loader"]
            if j.get("loaderVersion"): info.loader_version=j["loaderVersion"]
    if not info.minecraft_version:
        vjson = p / "minecraft" / "version.json"
        if vjson.exists():
            j=_read_json(vjson)
            if j and j.get("id"): info.minecraft_version=j["id"]
    # mods - canonical
    mods_dir = p / "mods"
    if mods_dir.exists() and mods_dir.is_dir():
        for jar in mods_dir.glob("*.jar"):
            parsed = parse_jar_metadata(jar)
            if parsed:
                for m in parsed:
                    # fix file_name/path already set
                    info.mods.append(m)
                # JarJar bundled
                try:
                    with zipfile.ZipFile(jar) as zf:
                        for inner in _extract_jarjar_mods(zf, str(jar)):
                            info.mods.append(inner)
                except:
                    pass
            else:
                # fallback: guess from filename only when no metadata
                stem = jar.stem
                m = re.match(r"(.+?)[-_](\d+\.\d+.*)", stem)
                if m:
                    modid_guess = re.sub(r"[^a-z0-9_-]", "", m.group(1).lower().replace("_","-"))
                    ver_guess = m.group(2)
                else:
                    modid_guess = stem.lower()
                    ver_guess = "unknown"
                # Do not invent ID from display name; use filename heuristic only as last resort
                from packsmith.mods.model import Mod
                info.mods.append(Mod(id=modid_guess, name=stem, version=ver_guess, file_path=jar, file_name=jar.name, loader="unknown", source="fallback_filename", metadata_source="fallback", raw_metadata=""))
    # crash reports
    crash_dir = p / "crash-reports"
    if crash_dir.exists():
        for cr in sorted(crash_dir.glob("*.txt"), key=lambda x: x.stat().st_mtime, reverse=True)[:5]:
            try:
                txt = cr.read_text(encoding="utf-8", errors="ignore")
                info.crash_reports.append({"file":cr.name, "content":txt[:8000]})
            except: pass
    log_path = p / "logs" / "latest.log"
    if log_path.exists():
        try:
            txt = log_path.read_text(encoding="utf-8", errors="ignore")
            info.latest_log = txt[-12000:]
        except: pass
    else:
        alt = p / "latest.log"
        if alt.exists():
            info.latest_log = alt.read_text(encoding="utf-8", errors="ignore")[-12000:]
    return info

# Backward compat aliases
ModInfo = Mod
def _parse_fabric_mod_json(jar_path: pathlib.Path):
    mods = parse_jar_metadata(jar_path)
    if mods:
        # Convert Dependency objects to dicts for old diagnostics compatibility
        # Keep Mod as is but add dict-style dependencies for old code that expects dicts
        m = mods[0]
        # Convert dependencies to dict format if needed
        if m.dependencies and not isinstance(m.dependencies[0], dict):
            # Convert to dicts
            dict_deps = []
            for d in m.dependencies:
                dict_deps.append({"modId": d.mod_id, "versionRange": d.version_range, "mandatory": d.mandatory, "type": d.type, "raw": d.raw, "parent": d.parent, "environment": d.environment})
            m.dependencies = dict_deps
        if hasattr(m, "_extra_mods"):
            pass
        return m
    return None
def _parse_mods_toml(text, file_name, inner_mode=False):
    from packsmith.mods.metadata_parser import _parse_mods_toml_canonical
    return _parse_mods_toml_canonical(text, file_name, file_name)
