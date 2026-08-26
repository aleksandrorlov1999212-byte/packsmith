"""
Metadata parsers for Fabric and Forge/NeoForge.
Canonical, no displayName guessing, no pluralization.
"""
from __future__ import annotations
import json, re, zipfile, pathlib
from typing import List
from .model import Mod, Dependency

def _strip_quotes(s: str) -> str:
    return s.strip().strip('"').strip("'").strip()

def parse_fabric_mod_json(data: dict, file_name: str, file_path: str) -> Mod:
    mod_id = data.get("id","unknown").strip()
    version = data.get("version","unknown").strip()
    name = data.get("name", mod_id).strip()
    env = data.get("environment","*").strip()  # fabric: environment field
    deps = []
    optional = []
    conflicts = []
    # depends -> mandatory
    for k,v in data.get("depends", {}).items():
        if k in ("java","minecraft"):
            continue
        vr = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "*")
        # Fabric itself provides fabricloader etc - treat fabric-loader variations as loader-provided but keep as dependency for now
        deps.append(Dependency(mod_id=k.strip(), version_range=str(vr).strip() or "*", mandatory=True, type="required", raw=f'fabric depends {k} {vr}', parent=mod_id, environment=env))
    # recommends -> optional
    for k,v in data.get("recommends", {}).items():
        vr = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "*")
        optional.append(Dependency(mod_id=k.strip(), version_range=str(vr).strip() or "*", mandatory=False, type="recommends", raw=f'fabric recommends {k} {vr}', parent=mod_id, environment=env))
    # suggests -> optional
    for k,v in data.get("suggests", {}).items():
        vr = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "*")
        optional.append(Dependency(mod_id=k.strip(), version_range=str(vr).strip() or "*", mandatory=False, type="suggests", raw=f'fabric suggests {k} {vr}', parent=mod_id, environment=env))
    # conflicts / breaks -> incompatible
    for k,v in data.get("conflicts", {}).items():
        vr = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "*")
        conflicts.append(Dependency(mod_id=k.strip(), version_range=str(vr).strip() or "*", mandatory=False, type="conflicts", raw=f'fabric conflicts {k} {vr}', parent=mod_id, environment=env))
    for k,v in data.get("breaks", {}).items():
        vr = v if isinstance(v, str) else (v[0] if isinstance(v, list) and v else "*")
        conflicts.append(Dependency(mod_id=k.strip(), version_range=str(vr).strip() or "*", mandatory=False, type="breaks", raw=f'fabric breaks {k} {vr}', parent=mod_id, environment=env))
    # provides
    provides = []
    if "provides" in data:
        prov = data["provides"]
        if isinstance(prov, list):
            provides = [p.strip() for p in prov]
        elif isinstance(prov, str):
            provides = [prov.strip()]
    all_deps = deps  # main dependencies; optional/conflicts kept separate
    return Mod(id=mod_id, name=name, version=version, file_path=pathlib.Path(file_path), file_name=file_name, loader="fabric", environment=env, source="mods", dependencies=all_deps, optional_dependencies=optional, conflicts=conflicts, provides=provides, metadata_source="fabric.mod.json", raw_metadata=json.dumps(data))

def parse_quilt_mod_json(data: dict, file_name: str, file_path: str) -> Mod:
    q = data.get("quilt_loader",{})
    mod_id = q.get("id","unknown").strip()
    version = q.get("version","unknown").strip()
    meta = q.get("metadata",{})
    name = meta.get("name", mod_id).strip()
    env = meta.get("environment","*") if isinstance(meta, dict) else "*"
    deps = []
    for d in q.get("depends",[]):
        mid = d.get("id","").strip()
        if not mid or mid in ("minecraft","java"):
            continue
        vr = d.get("versions","*")
        if isinstance(vr, list):
            vr = vr[0] if vr else "*"
        deps.append(Dependency(mod_id=mid, version_range=str(vr).strip() or "*", mandatory=True, type="required", raw=f'quilt depends {mid} {vr}', parent=mod_id, environment=env))
    return Mod(id=mod_id, name=name, version=version, file_path=pathlib.Path(file_path), file_name=file_name, loader="quilt", environment=env, dependencies=deps, metadata_source="quilt.mod.json", raw_metadata=json.dumps(data))

def _parse_mods_toml_canonical(text: str, file_name: str, file_path: str, loader_hint: str = "forge") -> List[Mod]:
    """Parse mods.toml / neoforge.mods.toml into canonical Mods. loader_hint is 'forge' or 'neoforge'."""
    mods_blocks = list(re.finditer(r'\[\[mods\]\](.*?)(?=\[\[|\Z)', text, re.S))
    mods_list = []
    if mods_blocks:
        for blk in mods_blocks:
            body = blk.group(1)
            mid_m = re.search(r'modId\s*=\s*"([^"]+)"', body)
            ver_m = re.search(r'version\s*=\s*"([^"]+)"', body)
            dname_m = re.search(r'displayName\s*=\s*"([^"]+)"', body)
            if not mid_m:
                continue
            mid = mid_m.group(1).strip()
            mv = ver_m.group(1).strip() if ver_m else "unknown"
            dname = dname_m.group(1).strip() if dname_m else mid
            mods_list.append({"modId": mid, "version": mv, "displayName": dname, "deps": [], "optional": [], "conflicts": [], "provides": [], "raw": body})
    else:
        mid_m = re.search(r'modId\s*=\s*"([^"]+)"', text)
        ver_m = re.search(r'version\s*=\s*"([^"]+)"', text)
        if mid_m:
            mods_list.append({"modId": mid_m.group(1).strip(), "version": ver_m.group(1).strip() if ver_m else "unknown", "displayName": mid_m.group(1).strip(), "deps": [], "optional": [], "conflicts": [], "provides": [], "raw": text[:500]})
    if not mods_list:
        return []
    parent_map = {m["modId"].strip().lower(): m for m in mods_list}
    # Also check for provides: some mods declare provides = ["extra_mod"]
    for m in re.finditer(r'\[\[mods\]\](.*?)(?=\[\[|\Z)', text, re.S):
        body = m.group(1)
        mid_m = re.search(r'modId\s*=\s*"([^"]+)"', body)
        if not mid_m:
            continue
        mid = mid_m.group(1).strip().lower()
        # provides field inside mods block
        prov_m = re.search(r'provides\s*=\s*\[(.*?)\]', body, re.S)
        if prov_m:
            provs = re.findall(r'"([^"]+)"', prov_m.group(1))
            parent_map[mid]["provides"] = [p.strip() for p in provs]
    for m in re.finditer(r'\[\[dependencies\.([^\]]+)\]\](.*?)(?=\[\[|\Z)', text, re.S):
        raw_header = m.group(1).strip()
        parent_id = _strip_quotes(raw_header)
        parent_norm = parent_id.strip().lower()
        block = m.group(2)
        dep_id_m = re.search(r'modId\s*=\s*"([^"]+)"', block)
        if not dep_id_m:
            continue
        dep_id = dep_id_m.group(1).strip()
        vr_m = re.search(r'versionRange\s*=\s*"([^"]+)"', block)
        vr = vr_m.group(1).strip() if vr_m else "*"
        type_m = re.search(r'type\s*=\s*"([^"]+)"', block, re.I)
        type_val = type_m.group(1).lower().strip() if type_m else None
        side_m = re.search(r'side\s*=\s*"([^"]+)"', block, re.I)
        side = side_m.group(1).lower().strip() if side_m else "both"
        # ordering not needed for diagnostics
        mandatory = True
        if re.search(r'mandatory\s*=\s*false', block, re.I):
            mandatory = False
        if type_val == "optional":
            mandatory = False
        elif type_val in ("incompatible","discouraged"):
            mandatory = False
        elif type_val == "required":
            mandatory = True
        # side/environment: client/server/both - keep as environment
        env = side
        entry = Dependency(mod_id=dep_id, version_range=vr, mandatory=mandatory, type=type_val or ("required" if mandatory else "optional"), environment=env, raw=f'[[dependencies.{parent_id}]] modId="{dep_id}" versionRange="{vr}" type="{type_val or "required"}" side="{side}"', parent=parent_id)
        target = parent_map.get(parent_norm)
        if target is None:
            if len(mods_list) == 1:
                target = mods_list[0]
            else:
                continue
        if entry.type in ("optional","recommends","suggests"):
            target["optional"].append(entry)
        elif entry.type in ("incompatible","discouraged","conflicts","breaks"):
            target["conflicts"].append(entry)
        else:
            target["deps"].append(entry)
    result = []
    for m in mods_list:
        result.append(Mod(id=m["modId"], name=m["displayName"], version=m["version"], file_path=pathlib.Path(file_path), file_name=file_name, loader=loader_hint, environment="*", source="mods", dependencies=m["deps"], optional_dependencies=m["optional"], conflicts=m["conflicts"], provides=m.get("provides",[]), metadata_source="neoforge.mods.toml" if loader_hint=="neoforge" else "mods.toml", raw_metadata=text[:2000]))
    return result

def parse_jar_metadata(jar_path: pathlib.Path) -> List[Mod]:
    """Parse a JAR file and return canonical Mods (including possible multi-mod)."""
    mods = []
    try:
        with zipfile.ZipFile(jar_path) as z:
            if "fabric.mod.json" in z.namelist():
                data = json.loads(z.read("fabric.mod.json").decode("utf-8"))
                mods.append(parse_fabric_mod_json(data, jar_path.name, str(jar_path)))
            elif "quilt.mod.json" in z.namelist():
                data = json.loads(z.read("quilt.mod.json").decode("utf-8"))
                mods.append(parse_quilt_mod_json(data, jar_path.name, str(jar_path)))
            else:
                toml_path = None
                for cand in ("META-INF/neoforge.mods.toml","META-INF/mods.toml"):
                    if cand in z.namelist():
                        toml_path = cand
                        break
                if toml_path:
                    text = z.read(toml_path).decode("utf-8", errors="ignore")
                    hint = "neoforge" if "neoforge" in toml_path else "forge"
                    mods.extend(_parse_mods_toml_canonical(text, jar_path.name, str(jar_path), loader_hint=hint))
                elif "mcmod.info" in z.namelist():
                    data = json.loads(z.read("mcmod.info").decode("utf-8"))
                    lst = data if isinstance(data, list) else data.get("mods",[])
                    for m in lst:
                        mods.append(Mod(id=m.get("modid","unknown").strip(), name=m.get("name","unknown").strip(), version=m.get("version","unknown").strip(), file_path=jar_path, file_name=jar_path.name, loader="forge", dependencies=[], metadata_source="mcmod.info", raw_metadata=json.dumps(m)))
    except Exception:
        pass
    return mods
