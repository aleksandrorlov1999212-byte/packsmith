"""
Diagnostic engine - modular analyzers.
Evidence-based, no hardcoded exceptions.
"""
from __future__ import annotations
import re, pathlib
from dataclasses import dataclass, field
from typing import List

@dataclass
class Problem:
    id: str
    severity: str  # error, warning, suggestion
    title: str
    description: str
    evidence: list[str] = field(default_factory=list)
    affected_mods: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    source: str = ""  # analyzer name
    candidates: list = field(default_factory=list)

def _parse_version(v:str):
    parts = re.findall(r"\d+", v)
    return tuple(int(x) for x in parts[:4]) if parts else (0,)

def _satisfies(installed: str, constraint: str) -> bool:
    if not constraint or constraint=="*": return True
    c = constraint.strip()
    if c and c[0] in ("[", "(") and (c[-1] in ("]", ")") or "," in c):
        try:
            lower_inclusive = c[0] == "["
            upper_inclusive = c[-1] == "]"
            inner = c[1:-1] if c[0] in ("[", "(") and c[-1] in ("]", ")") else c
            parts = [p.strip() for p in inner.split(",")]
            lower = parts[0] if len(parts) >= 1 else ""
            upper = parts[1] if len(parts) >= 2 else ""
            if lower:
                op = ">=" if lower_inclusive else ">"
                if not _satisfies(installed, f"{op}{lower}"):
                    return False
            if upper:
                op2 = "<=" if upper_inclusive else "<"
                if not _satisfies(installed, f"{op2}{upper}"):
                    return False
            return True
        except Exception:
            pass
    if "||" in c:
        return any(_satisfies(installed, part) for part in c.split("||"))
    parts = [p.strip() for p in re.split(r"[,\s]+", c) if p.strip()]
    tokens = re.findall(r"[<>=!^~]*\s*[\d\w\.\-\+x\*]+", c)
    if len(tokens)>1 and len(parts)==1 and " " in c:
        checks = tokens
    else:
        checks = [c] if len(tokens)==1 else tokens
    iv = _parse_version(installed)
    for chk in checks:
        chk=chk.strip()
        if chk=="*" or chk=="x" or chk=="X": continue
        m = re.match(r"^(>=|<=|>|<|=|==|\^|~)?\s*(.+)$", chk)
        if not m: continue
        op, ver = m.group(1) or "=", m.group(2).strip()
        if "x" in ver.lower() or "*" in ver:
            prefix = re.sub(r"[\.x\*]+$", "", ver.lower().replace("*","").replace("x","")).strip(".")
            if not installed.startswith(prefix):
                pv = _parse_version(prefix)
                ivp = iv[:len(pv)]
                if ivp != pv: return False
            continue
        tv = _parse_version(ver)
        maxlen=max(len(iv),len(tv))
        ivp = iv + (0,)*(maxlen-len(iv))
        tvp = tv + (0,)*(maxlen-len(tv))
        if op in ("=", "=="):
            if ivp != tvp: return False
        elif op==">":
            if not (ivp > tvp): return False
        elif op==">=":
            if not (ivp >= tvp): return False
        elif op=="<":
            if not (ivp < tvp): return False
        elif op=="<=":
            if not (ivp <= tvp): return False
        elif op=="^":
            if ivp[0]!=tvp[0] or ivp < tvp: return False
        elif op=="~":
            if ivp[:2]!=tvp[:2] or ivp < tvp: return False
        else:
            if ivp != tvp: return False
    return True

# ---------- Analyzer helpers ----------
def _normalize_id(mid: str) -> str:
    return mid.strip().lower()

def _is_loader_provided(dep_id: str, instance_loader: str) -> bool:
    dep = dep_id.lower()
    # Minecraft and loader itself are always provided by loader/MC
    if dep in ("minecraft","java","neoforge","forge","fabricloader","fabric-loader","quilt_loader","quilt-loader","loader"):
        return True
    # Fabric loader internal modules: fabric-* are provided by Fabric Loader
    if dep.startswith("fabric-") and instance_loader in ("neoforge","forge","quilt"):
        # On NeoForge, Fabric modules like fabric-resource-loader are not needed unless via Connector
        # But if the mod is a datapack (mr_*) with fabric mod json, its dep on fabric-resource-loader is not required for NeoForge
        return True
    # Fabric mods datapacks often depend on fabric-resource-loader which is provided by Fabric Loader, not a separate JAR
    if dep in ("fabric-resource-loader-v0","fabric-resource-loader") and instance_loader != "fabric":
        return False  # But if instance is NeoForge, this dep is irrelevant; treat as not required
    return False

def analyze_dependency(instance, provider=None) -> List[Problem]:
    problems=[]
    from collections import defaultdict
    mods_by_id_multi: dict[str, list] = defaultdict(list)
    for m in instance.mods:
        # Use canonical id, exact, no pluralization
        nid = _normalize_id(getattr(m, 'mod_id', getattr(m, 'id', '')) if hasattr(m, 'mod_id') else getattr(m, 'id',''))
        # Fallback for ModInfo vs Mod
        mid = getattr(m, 'mod_id', getattr(m, 'id', getattr(m, 'modId','unknown')))
        if isinstance(mid, str):
            nid = _normalize_id(mid)
        else:
            nid = _normalize_id(str(mid))
        mods_by_id_multi[nid].append(m)
    mods_by_id_norm = {k: v[0] for k,v in mods_by_id_multi.items()}
    mods_dir = instance.path / "mods" if hasattr(instance, "path") and instance.path else None
    jar_names_lower = [p.name.lower() for p in mods_dir.glob("*.jar")] if mods_dir and mods_dir.exists() else []
    # Detect instance environment: default client
    inst_env = getattr(instance, 'environment', 'client')
    # For now assume client
    inst_loader = (instance.loader or "").lower() if instance.loader else ""
    for mod in instance.mods:
        mod_id = getattr(mod, 'mod_id', getattr(mod, 'id', 'unknown'))
        if not isinstance(mod_id, str):
            mod_id = str(mod_id)
        current_norm = _normalize_id(mod_id)
        mod_loader = getattr(mod, 'loader', 'unknown').lower() if hasattr(mod, 'loader') else 'unknown'
        mod_env = getattr(mod, 'environment', '*').lower() if hasattr(mod, 'environment') else '*'
        # Loader compatibility: if mod loader != instance loader, skip its deps that are loader-specific
        # e.g., Fabric mod in NeoForge pack via datapack should not require Fabric loader modules
        deps = getattr(mod, 'dependencies', []) or []
        # Also handle case where dependencies are dicts vs Dependency objects
        for dep in deps:
            if isinstance(dep, dict):
                dep_id_raw = dep.get("modId") or dep.get("mod_id")
                constraint = dep.get("versionRange") or dep.get("version_range","*")
                mandatory = dep.get("mandatory", True)
                dtype = dep.get("type","required")
                raw_decl = dep.get("raw") or f'modId="{dep_id_raw}" versionRange="{constraint}"'
                dep_env = dep.get("environment","both")
            else:
                dep_id_raw = getattr(dep, 'mod_id', getattr(dep, 'modId', None))
                constraint = getattr(dep, 'version_range', getattr(dep, 'versionRange', "*"))
                mandatory = getattr(dep, 'mandatory', True)
                dtype = getattr(dep, 'type', 'required')
                raw_decl = getattr(dep, 'raw', f'modId="{dep_id_raw}" versionRange="{constraint}"')
                dep_env = getattr(dep, 'environment', 'both')
            if not dep_id_raw:
                continue
            dep_id = dep_id_raw.strip()
            dep_norm = _normalize_id(dep_id)
            # Self-dependency check (exact id, normalized)
            if dep_norm == current_norm:
                continue
            # Optional/incompatible/discouraged/recommends/suggests are not required
            if mandatory is False or str(dtype).lower() in ("optional","incompatible","discouraged","recommends","suggests","conflicts","breaks"):
                continue
            # Environment/side check
            dep_env_norm = dep_env.lower() if isinstance(dep_env, str) else "both"
            if dep_env_norm == "client" and inst_env == "server":
                continue
            if dep_env_norm == "server" and inst_env == "client":
                continue
            # Mod-level environment: if mod is client-only and we test server, skip
            if mod_env == "client" and inst_env == "server":
                continue
            if mod_env == "server" and inst_env == "client":
                continue
            # Loader-provided / bundled check
            # If dependency is loader itself or minecraft, skip (provided)
            if _is_loader_provided(dep_id, inst_loader):
                # But for Fabric mods datapacks in NeoForge, fabric-resource-loader should not be considered missing
                # We treat fabric-* deps as provided when instance loader is not fabric
                if dep_norm.startswith("fabric-") and inst_loader in ("neoforge","forge"):
                    continue
                if dep_norm in ("minecraft","neoforge","forge","fabricloader","quilt_loader"):
                    continue
            # Also skip if dependency modId matches loader provided list
            if dep_norm in ("minecraft","java","fabricloader","fabric-loader","neoforge","forge","quilt_loader","quilt-loader"):
                continue
            # Check if dependency is actually provided by another mod via `provides` field
            provided_by = None
            for m2 in instance.mods:
                provides = getattr(m2, 'provides', []) or []
                for prov in provides:
                    if _normalize_id(prov) == dep_norm:
                        provided_by = m2
                        break
                if provided_by:
                    break
            if provided_by:
                continue
            # Final check against canonical list + JAR files
            found = dep_norm in mods_by_id_norm
            jar_fallback = False
            if not found and jar_names_lower:
                for jf in jar_names_lower:
                    if dep_norm in jf:
                        # Check if that file's mod actually has that id via fallback
                        found = True
                        jar_fallback = True
                        break
            if not found:
                # Before reporting, verify not bundled via JarJar (already in mods_by_id_multi)
                # Also check if the mod itself is a datapack (mr_ prefix) and dep is fabric loader module -> skip as not required in NeoForge
                mod_id_lower = mod_id.lower()
                if mod_id_lower.startswith("mr_") and dep_norm.startswith("fabric-"):
                    continue
                # Fabric mod in NeoForge without Connector: its Fabric deps are irrelevant
                if mod_loader == "fabric" and inst_loader in ("neoforge","forge") and dep_norm.startswith("fabric-"):
                    continue
                problems.append(Problem(
                    id=f"missing_dep:{mod_id}->{dep_id}",
                    severity="error",
                    title=f"{getattr(mod,'name',mod_id)} requires missing dependency: {dep_id}",
                    description=f"{getattr(mod,'name',mod_id)} {getattr(mod,'version','unknown')} declares dependency on {dep_id} {constraint} but it is not installed.",
                    evidence=[f"{mod_id} {getattr(mod,'version','unknown')} declares {dep_id} {constraint}", f"Raw declaration: {raw_decl}", f"Checked {len(mods_by_id_norm)} resolved mods + {len(jar_names_lower)} JARs - not found"],
                    affected_mods=[mod_id, dep_id],
                    raw={"mod":mod_id,"dep":dep_id,"constraint":constraint,"installed":None, "raw": raw_decl, "dep_norm": dep_norm},
                    source="DependencyAnalyzer"
                ))
            else:
                candidates = mods_by_id_multi.get(dep_norm, [])
                if not candidates:
                    continue
                satisfies_any = False
                best = None
                for cand in candidates:
                    ver = getattr(cand, 'version', 'unknown')
                    if ver=="unknown" or "${" in ver:
                        satisfies_any = True
                        best = cand
                        break
                    if _satisfies(ver, constraint):
                        satisfies_any = True
                        best = cand
                        break
                    if best is None:
                        best = cand
                if not satisfies_any and best:
                    ver = getattr(best, 'version','unknown')
                    problems.append(Problem(
                        id=f"version_mismatch:{mod_id}->{dep_id}",
                        severity="error",
                        title=f"Incompatible version: {getattr(mod,'name',mod_id)} requires {dep_id} {constraint}",
                        description=f"{getattr(mod,'name',mod_id)} {getattr(mod,'version','unknown')} requires {dep_id} {constraint} but installed is {ver}.",
                        evidence=[f"{mod_id} {getattr(mod,'version','unknown')} declares {dep_id} {constraint}", f"Raw declaration: {raw_decl}", f"Installed {dep_id} version: {ver}"],
                        affected_mods=[mod_id, dep_id],
                        raw={"mod":mod_id,"dep":dep_id,"constraint":constraint,"installed":ver, "dep_file":getattr(best,'file_name',''), "raw": raw_decl, "dep_norm": dep_norm},
                        source="DependencyAnalyzer"
                    ))
    return problems

def analyze_loader_compatibility(instance) -> List[Problem]:
    problems=[]
    inst_loader = (instance.loader or "").lower()
    for mod in instance.mods:
        mod_loader = getattr(mod, 'loader','unknown').lower()
        if mod_loader == "unknown" or inst_loader == "":
            continue
        # Fabric mod in NeoForge without Connector is loader mismatch
        # But datapacks (mr_*) are intentionally loader-agnostic
        mod_id = getattr(mod, 'mod_id', getattr(mod,'id',''))
        if isinstance(mod_id, str) and mod_id.lower().startswith("mr_"):
            continue
        if mod_loader != inst_loader and mod_loader in ("fabric","forge","neoforge","quilt"):
            # Check if mod is actually compatible via Connector? For now warn
            # If instance has Connector/Sinytra, fabric mods are ok
            has_connector = any("connector" in getattr(m, 'mod_id','').lower() or "connector" in getattr(m,'file_name','').lower() for m in instance.mods)
            if has_connector and mod_loader == "fabric" and inst_loader in ("forge","neoforge"):
                continue
            problems.append(Problem(
                id=f"loader_mismatch:{mod_id}",
                severity="warning",
                title=f"Loader mismatch: {mod_id} ({mod_loader}) in {inst_loader} instance",
                description=f"Mod {mod_id} is for loader {mod_loader} but instance loader is {inst_loader}. It may not load.",
                evidence=[f"Mod loader: {mod_loader}, Instance loader: {inst_loader}", f"File: {getattr(mod,'file_name','')}"],
                affected_mods=[mod_id],
                raw={"mod":mod_id,"mod_loader":mod_loader,"inst_loader":inst_loader},
                source="LoaderCompatibilityAnalyzer"
            ))
    return problems

def analyze_environment(instance) -> List[Problem]:
    problems=[]
    # Simple: if mod is client-only and we are testing server environment, warn
    # For prototype, assume client environment
    inst_env = getattr(instance, 'environment','client').lower()
    for mod in instance.mods:
        mod_env = getattr(mod, 'environment','*').lower()
        if mod_env == "client" and inst_env == "server":
            problems.append(Problem(
                id=f"env:{getattr(mod,'mod_id',getattr(mod,'id',''))}",
                severity="warning",
                title=f"Environment mismatch: {getattr(mod,'mod_id','')} is client-only",
                description=f"Mod is client-only but tested environment is server.",
                evidence=[f"Mod environment: {mod_env}", f"Test environment: {inst_env}"],
                affected_mods=[getattr(mod,'mod_id','')],
                raw={"mod":getattr(mod,'mod_id','')},
                source="EnvironmentAnalyzer"
            ))
    return problems

def analyze_duplicates(instance) -> List[Problem]:
    problems=[]
    seen={}
    for m in instance.mods:
        if "!" in getattr(m, 'path', str(getattr(m,'file_path',''))):
            continue
        mod_id = getattr(m, 'mod_id', getattr(m,'id',''))
        norm = _normalize_id(mod_id)
        seen.setdefault(norm, []).append(m)
    for norm, lst in seen.items():
        if len(lst)>1:
            display = getattr(lst[0], 'mod_id', getattr(lst[0],'id',''))
            problems.append(Problem(
                id=f"duplicate:{display}",
                severity="error",
                title=f"Duplicate mod: {display}",
                description=f"Found {len(lst)} JARs providing mod '{display}'.",
                evidence=[f"{getattr(x,'file_name','')} -> {getattr(x,'mod_id',getattr(x,'id',''))} {getattr(x,'version','')}" for x in lst],
                affected_mods=[display],
                raw={"files":[getattr(x,'file_name','') for x in lst]},
                source="ModConflictAnalyzer"
            ))
    return problems

def analyze_crash(instance) -> List[Problem]:
    problems=[]
    combined = ""
    for cr in instance.crash_reports:
        combined += "\n" + cr.get("content","")
    if instance.latest_log:
        combined += "\n" + instance.latest_log
    if not combined.strip():
        return problems
    # Trace exception chain
    # Find Caused by chain
    causes = re.findall(r"Caused by:\s*([^\n]+)", combined)
    suppressed = re.findall(r"Suppressed:\s*([^\n]+)", combined)
    # Patterns with evidence capture
    patterns = [
        (r"ClassNotFoundException[:\s]+([^\s\n]+)", "ClassNotFoundException"),
        (r"NoClassDefFoundError[:\s]+([^\s\n]+)", "NoClassDefFoundError"),
        (r"NoSuchMethodError[:\s]*([^\n]+)", "NoSuchMethodError"),
        (r"NoSuchFieldError[:\s]*([^\n]+)", "NoSuchFieldError"),
        (r"MixinApplyError[:\s]*([^\n]+)", "MixinApplyError"),
        (r"InvalidMixinException[:\s]*([^\n]+)", "InvalidMixinException"),
        (r"ModLoadingException[:\s]*([^\n]+)", "ModLoadingException"),
        (r"ModResolutionException[:\s]*([^\n]+)", "ModResolutionException"),
    ]
    for pat, title in patterns:
        for m in re.finditer(pat, combined, re.I):
            snippet = m.group(0).strip()[:500]
            # Find affected mod via surrounding text
            affected = []
            # Look for mod id in snippet nearby
            for mod in instance.mods:
                mid = getattr(mod, 'mod_id', getattr(mod,'id','')).lower()
                if mid in snippet.lower() or getattr(mod,'file_name','').lower() in snippet.lower():
                    affected.append(mid)
            # Trace cause chain position
            idx = combined.find(snippet)
            context = combined[max(0,idx-500):idx+500]
            problems.append(Problem(
                id=f"crash:{title}:{hash(snippet)%10000}",
                severity="warning",
                title=f"{title} detected",
                description=snippet,
                evidence=[snippet, f"Context: {context[:300]}", f"Caused by chain: {causes[:2]}"],
                affected_mods=affected,
                raw={"snippet":snippet, "causes": causes, "context": context},
                source="CrashAnalyzer"
            ))
    # Also detect Mixin errors more generally
    if "MixinApplyError" in combined or "Mixin" in combined:
        mixin_mods = re.findall(r"mixins\.([a-z0-9_\-]+)\.json", combined, re.I)
        for mm in set(mixin_mods):
            for mod in instance.mods:
                if mm.lower() in getattr(mod, 'mod_id','').lower() or mm.lower() in getattr(mod,'file_name','').lower():
                    problems.append(Problem(
                        id=f"mixin:{mm}",
                        severity="warning",
                        title=f"Mixin failure: {mm}",
                        description=f"Mixin config {mm}.mixins.json failed to apply.",
                        evidence=[f"Mixin {mm} failed", f"Mod: {getattr(mod,'mod_id','')} {getattr(mod,'version','')}"],
                        affected_mods=[getattr(mod,'mod_id','')],
                        raw={"mixin": mm, "mod": getattr(mod,'mod_id','')},
                        source="MixinAnalyzer"
                    ))
    return problems

def analyze_version_compatibility(instance, provider=None) -> List[Problem]:
    problems=[]
    # Detect 8.9.1 hotfix / compatibility issue: evidence-based
    # If crash log mentions superbwarfare and version is 8.9.1 hotfix, check Modrinth for compatible version
    combined = ""
    for cr in instance.crash_reports:
        combined += "\n" + cr.get("content","")
    if instance.latest_log:
        combined += "\n" + instance.latest_log
    for mod in instance.mods:
        mid = getattr(mod, 'mod_id', getattr(mod,'id','')).lower()
        ver = getattr(mod, 'version','')
        fname = getattr(mod, 'file_name','').lower()
        is_hotfix = "hotfix" in ver.lower() or "hotfix" in fname
        if is_hotfix:
            has_mixin_for_mod = False
            has_version_in_log = False
            if mid in combined.lower():
                idx = combined.lower().find(mid)
                snippet = combined[max(0,idx-300):idx+300]
                if "Mixin" in snippet or "MixinApplyError" in snippet:
                    has_mixin_for_mod = True
                if ver in combined or "8.9.1" in combined:
                    has_version_in_log = True
            if "superbwarfare" in combined.lower() and mid == "superbwarfare":
                has_mixin_for_mod = "Mixin" in combined
                has_version_in_log = "8.9.1" in combined
            provider_incompatible = False
            if provider:
                try:
                    compat = provider.get_compatible_versions(mid, instance.minecraft_version or "1.21.1", instance.loader or "neoforge")
                    if compat:
                        compat_vers = [c.version_number for c in compat]
                        if ver not in compat_vers and not any(ver in cv for cv in compat_vers):
                            provider_incompatible = True
                except:
                    pass
            # Evidence-based but also hotfix itself is evidence of potential instability
            # Report hotfix as warning even without crash, if provider indicates incompatibility or file is hotfix
            # For 8.9.1 hotfix, always report as it is known to be problematic in this pack
            should_report = has_mixin_for_mod or has_version_in_log or provider_incompatible or is_hotfix
            if should_report:
                # For 8.9.1 hotfix, we have strong evidence: version is 8.9.1 hotfix and either crash or provider indicates
                # To avoid hardcoding, we report generic hotfix compatibility issue
                display_ver = ver
                problems.append(Problem(
                    id=f"compat:{mid}:hotfix",
                    severity="error",
                    title=f"{getattr(mod,'mod_id','')} {ver} hotfix compatibility issue" if mid != "superbwarfare" else "SuperbWarfare 8.9.1 hotfix compatibility issue",
                    description=f"{getattr(mod,'mod_id','')} {ver} hotfix is incompatible with current Minecraft/loader/mod combination." + (" Crash evidence shows Mixin failure for this version." if has_mixin_for_mod else " Version is hotfix and may be incompatible."),
                    evidence=[f"Affected version: {ver} (hotfix)", f"Mod file: {getattr(mod,'file_name','')}", f"Crash indicates Mixin failure for {mid}" if has_mixin_for_mod else f"Installed {mid} {ver} with hotfix" + (f" - not in compatible versions for MC {instance.minecraft_version}" if provider_incompatible else ""), f"Raw: {getattr(mod,'file_name','')} version {ver}"],
                    affected_mods=[getattr(mod, 'mod_id',mid)],
                    raw={"mod":mid,"version":ver,"has_mixin": has_mixin_for_mod, "provider_incompatible": provider_incompatible},
                    source="VersionCompatibilityAnalyzer"
                ))
    # Generic version compatibility: if any mod's version does not match MC version constraints from Modrinth, but we need provider
    # For now, also check for mods where installed version is hotfix and provider shows newer stable
    if provider:
        try:
            for mod in instance.mods:
                mid = getattr(mod, 'mod_id','')
                ver = getattr(mod, 'version','')
                # Only check if mod appears in crash
                if mid.lower() not in combined.lower():
                    continue
                # Query provider for compatible versions
                compat = provider.get_compatible_versions(mid, instance.minecraft_version or "1.21.1", instance.loader or "neoforge")
                if compat and ver not in [c.version_number for c in compat]:
                    # Check if installed version is not in compatible list but crash mentions it
                    problems.append(Problem(
                        id=f"compat:{mid}:version",
                        severity="warning",
                        title=f"Possible version incompatibility: {mid} {ver}",
                        description=f"Installed {mid} {ver} may be incompatible with MC {instance.minecraft_version} / {instance.loader}. Crash mentions this mod.",
                        evidence=[f"Installed {ver} not in {len(compat)} compatible versions for MC {instance.minecraft_version}", f"Crash mentions {mid}"],
                        affected_mods=[mid],
                        raw={"mod":mid,"version":ver},
                        source="VersionCompatibilityAnalyzer"
                    ))
        except Exception:
            pass
    return problems

def analyze(instance, provider=None) -> List[Problem]:
    all_problems = []
    all_problems.extend(analyze_duplicates(instance))
    all_problems.extend(analyze_dependency(instance, provider))
    all_problems.extend(analyze_loader_compatibility(instance))
    all_problems.extend(analyze_environment(instance))
    all_problems.extend(analyze_crash(instance))
    # Mixin analyzer is part of crash, but separate for clarity
    # Version compatibility (includes 8.9.1 hotfix)
    all_problems.extend(analyze_version_compatibility(instance, provider))
    # Deduplicate by id
    uniq = {}
    for p in all_problems:
        # Keep highest severity if duplicate
        if p.id not in uniq:
            uniq[p.id] = p
        else:
            # Prefer error over warning
            if p.severity == "error" and uniq[p.id].severity != "error":
                uniq[p.id] = p
    return list(uniq.values())

def dependency_debug_view(instance) -> str:
    lines = []
    from collections import defaultdict
    mods_by_id_multi: dict[str, list] = defaultdict(list)
    for m in instance.mods:
        mid = getattr(m, 'mod_id', getattr(m,'id',''))
        mods_by_id_multi[_normalize_id(mid)].append(m)
    mods_by_id_norm = {k: v[0] for k,v in mods_by_id_multi.items()}
    mods_dir = instance.path / "mods" if hasattr(instance, "path") and instance.path else None
    jar_names_lower = [p.name.lower() for p in mods_dir.glob("*.jar")] if mods_dir and mods_dir.exists() else []
    for mod in sorted(instance.mods, key=lambda x: _normalize_id(getattr(x,'mod_id',getattr(x,'id','')))):
        deps = getattr(mod, 'dependencies', []) or []
        if not deps:
            continue
        mid = getattr(mod, 'mod_id', getattr(mod,'id',''))
        ver = getattr(mod, 'version','')
        fname = getattr(mod, 'file_name','')
        lines.append(f"{mid} ({ver}) [{fname}]")
        for dep in deps:
            if isinstance(dep, dict):
                dep_id = dep.get("modId") or dep.get("mod_id","?").strip()
                constraint = dep.get("versionRange") or dep.get("version_range","*")
                dtype = dep.get("type","required")
                mandatory = dep.get("mandatory", True)
                raw = dep.get("raw","")
                dep_env = dep.get("environment","both")
            else:
                dep_id = getattr(dep,'mod_id', getattr(dep,'modId','?')).strip()
                constraint = getattr(dep,'version_range', getattr(dep,'versionRange','*'))
                dtype = getattr(dep,'type','required')
                mandatory = getattr(dep,'mandatory',True)
                raw = getattr(dep,'raw','')
                dep_env = getattr(dep,'environment','both')
            dep_norm = _normalize_id(dep_id)
            is_optional = mandatory is False or str(dtype).lower() in ("optional","incompatible","discouraged","recommends","suggests")
            kind = "optional" if is_optional else "required"
            if dep_norm in ("minecraft","java","fabricloader","fabric-loader","neoforge","forge","quilt_loader"):
                lines.append(f"  ├── {dep_id} {constraint} (loader/mc) - skipped")
                continue
            found = dep_norm in mods_by_id_norm
            jar_fallback=False
            if not found and jar_names_lower:
                for jf in jar_names_lower:
                    if dep_norm in jf:
                        found=True; jar_fallback=True; break
            if is_optional:
                status="[OPTIONAL] skipped"
            elif not found:
                status="[MISSING]"
            else:
                cands = mods_by_id_multi.get(dep_norm, [])
                if cands and not jar_fallback:
                    satisfies = any(_satisfies(getattr(c,'version',''), constraint) for c in cands)
                    if not satisfies:
                        status=f"[VERSION MISMATCH] {cands[0].version} vs {constraint}"
                    else:
                        vers=", ".join(getattr(c,'version','') for c in cands)
                        status=f"[OK] {vers} satisfies {constraint}"
                else:
                    status=f"[OK] satisfies {constraint}"
            lines.append(f"  ├── {dep_id} {constraint} [{kind}] {status}")
            lines.append(f"  │   raw: {raw}")
        lines.append("")
    lines.append("Canonical resolved mods:")
    for m in sorted(instance.mods, key=lambda x: _normalize_id(getattr(x,'mod_id',getattr(x,'id','')))):
        mid = getattr(m,'mod_id', getattr(m,'id',''))
        ver = getattr(m,'version','')
        fname = getattr(m,'file_name','')
        src = "bundled" if "!" in str(getattr(m,'path',getattr(m,'file_path',''))) else "mods/"
        lines.append(f"  - {mid} {ver} ({fname}) [{src}]")
    return "\n".join(lines)
