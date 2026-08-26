"""
Diagnostic engine - modular detectors.
Location: packsmith/core/diagnostics.py
"""
from __future__ import annotations
import re, pathlib
from dataclasses import dataclass, field

@dataclass
class Evidence:
    message: str

@dataclass
class Problem:
    id: str
    severity: str  # error, warning, suggestion
    title: str
    description: str
    evidence: list[str] = field(default_factory=list)
    affected_mods: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

# version comparison helper (simple semver)
def _parse_version(v:str):
    # extract numeric parts
    parts = re.findall(r"\d+", v)
    return tuple(int(x) for x in parts[:4]) if parts else (0,)

def _satisfies(installed: str, constraint: str) -> bool:
    """Check if installed satisfies constraint. Handles '>=2.4', '2.4.x', '*', '^1.2' and Maven ranges like '[1.21.1]', '[0.8.0,)', '[1.21,1.22)'."""
    if not constraint or constraint=="*": return True
    c = constraint.strip()
    # Maven version range: [lower,upper)  (see neoforge.mods.toml)
    if c and c[0] in ("[", "(") and (c[-1] in ("]", ")") or "," in c):
        try:
            lower_inclusive = c[0] == "["
            upper_inclusive = c[-1] == "]"
            inner = c[1:-1] if c[0] in ("[", "(") and c[-1] in ("]", ")") else c
            parts = [p.strip() for p in inner.split(",")]
            lower = parts[0] if len(parts) >= 1 else ""
            upper = parts[1] if len(parts) >= 2 else ""
            # Single value like "[1.21.1]" -> treat as exact inclusive
            if lower and not upper and len(parts) == 1:
                # "[1.21.1]" means >=1.21.1 and <=1.21.1 -> exact
                # For our purposes, check version equality via _parse_version
                # But many packs use "[1.21.1]" to mean >=1.21.1 inclusive; we treat as >= lower
                # To avoid false errors, consider both bounds same: require equality or >=
                # Check as >= lower (more permissive) if installed contains exact lower prefix
                # Fall through to lower/upper logic below which will check >=
                pass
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
    # handle multiple constraints split by comma/space
    # For prototype, handle simplest: >=, >, <=, <, =, exact, x wildcard
    # normalize
    # if contains '||' take any that satisfies
    if "||" in c:
        return any(_satisfies(installed, part) for part in c.split("||"))
    # split by comma (AND)
    parts = [p.strip() for p in re.split(r"[,\s]+", c) if p.strip()]
    # if parts like ">=2.4 <3.0" each must pass - but single token like ">=2.4" is one part
    # Actually constraint may be ">=2.4" single. We'll handle array.
    # Heuristic: if constraint has comma, split, otherwise treat whole
    checks = []
    # If constraint like ">=2.4" we already have one part; if ">=0.129" same
    # For cases with ranges like ">=1.0.0 <2.0.0" we need to split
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
            # wildcard: e.g. 1.21.x or 2.4.*
            prefix = re.sub(r"[\.x\*]+$", "", ver.lower().replace("*","").replace("x","")).strip(".")
            if not installed.startswith(prefix):
                # compare prefix parts
                pv = _parse_version(prefix)
                ivp = iv[:len(pv)]
                if ivp != pv: return False
            continue
        tv = _parse_version(ver)
        # pad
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
            # compatible: same major
            if ivp[0]!=tvp[0] or ivp < tvp: return False
        elif op=="~":
            if ivp[:2]!=tvp[:2] or ivp < tvp: return False
        else:
            if ivp != tvp: return False
    return True

def analyze(instance) -> list[Problem]:
    problems=[]
    mods_by_id = {m.mod_id: m for m in instance.mods}

    # 1. Duplicate mods — only for top-level JARs in mods/ (ignore JarJar bundled "!" paths)
    seen={}
    for m in instance.mods:
        # Bundled JarJar mods are not top-level files; duplicates among them are not user-visible duplicates
        if "!" in m.path:
            continue
        norm = m.mod_id.strip().lower()
        seen.setdefault(norm, []).append(m)
    for norm_id, lst in seen.items():
        if len(lst)>1:
            display_id = lst[0].mod_id
            problems.append(Problem(
                id=f"duplicate:{display_id}",
                severity="error",
                title=f"Duplicate mod: {display_id}",
                description=f"Found {len(lst)} JARs providing mod '{display_id}'. Minecraft will fail to load with duplicates.",
                evidence=[f"{x.file_name} -> {x.mod_id} {x.version} [{x.path}]" for x in lst],
                affected_mods=[display_id],
                raw={"files":[x.file_name for x in lst]}
            ))

    # 2. Missing dependency / version mismatch — operate on FINAL RESOLVED MOD SET
    # Build canonical list: every actually installed/resolved mod (including JarJar bundled)
    # Match against MOD ID (not display name), normalized case-insensitive
    # For version checks, keep all versions per modId (multiple bundled versions)
    from collections import defaultdict
    mods_by_id_multi: dict[str, list] = defaultdict(list)
    for m in instance.mods:
        mods_by_id_multi[m.mod_id.strip().lower()].append(m)
    mods_by_id_norm = {k: v[0] for k, v in mods_by_id_multi.items()}  # primary for file lookup
    # Also build file-name fallback (for jars where parsing fell back to filename)
    mods_dir = instance.path / "mods" if hasattr(instance, "path") and instance.path else None
    jar_names_lower: list[str] = []
    if mods_dir and mods_dir.exists():
        jar_names_lower = [p.name.lower() for p in mods_dir.glob("*.jar")]
    for mod in instance.mods:
        current_norm = mod.mod_id.strip().lower()
        for dep in mod.dependencies:
            dep_id_raw = dep.get("modId")
            if not dep_id_raw: continue
            dep_id = dep_id_raw.strip()
            dep_norm = dep_id.strip().lower()
            constraint = dep.get("versionRange","*")
            raw_decl = dep.get("raw") or f'modId="{dep_id}" versionRange="{constraint}"'
            # Self-dependency sanity check
            if dep_norm == current_norm:
                continue
            if dep.get("mandatory") is False or str(dep.get("type","")).lower() in ("optional","incompatible","discouraged"):
                continue
            if dep_norm in ("minecraft","java","fabricloader","fabric-loader","neoforge","forge","quilt_loader","quilt-loader","loader"):
                continue
            # 10. Final check against resolved mod ID list + normalized + actual JAR files
            found = dep_norm in mods_by_id_norm
            if not found and jar_names_lower:
                # Fallback: check if any JAR filename contains the dep id (handles edge where metadata parsing used displayName)
                # Do not pluralize/singularize; direct substring normalized
                for jf in jar_names_lower:
                    # normalize file id part before version
                    stem = jf.rsplit(".",1)[0]
                    # Use same heuristic as scanner fallback for comparison
                    # Check if dep_norm is substring of file name (e.g., flywheel in flywheel-neoforge-1.0.6.jar)
                    if dep_norm in jf:
                        # Verify that file's parsed mod actually corresponds to dep via fallback modId
                        # Treat as found to avoid false positive
                        found = True
                        break
            if not found:
                problems.append(Problem(
                    id=f"missing_dep:{mod.mod_id}->{dep_id}",
                    severity="error",
                    title=f"{mod.name} requires missing dependency: {dep_id}",
                    description=f"{mod.name} {mod.version} declares dependency on {dep_id} {constraint} but it is not installed.",
                    evidence=[f"{mod.mod_id} {mod.version} declares {dep_id} {constraint}", f"Raw declaration: {raw_decl}", f"Installed {dep_id}: not found (checked {len(mods_by_id_norm)} resolved mods + {len(jar_names_lower)} JARs)"],
                    affected_mods=[mod.mod_id, dep_id],
                    raw={"mod":mod.mod_id,"dep":dep_id,"constraint":constraint,"installed":None, "raw": raw_decl, "dep_norm": dep_norm}
                ))
            else:
                # Check if any installed version satisfies constraint (handles multiple bundled versions)
                candidates = mods_by_id_multi.get(dep_norm, [])
                # If found via JAR fallback but not in mods_by_id_multi, skip version check
                if not candidates:
                    continue
                # Find satisfying version
                satisfies_any = False
                best = None
                for cand in candidates:
                    if cand.version == "unknown" or "${" in cand.version:
                        satisfies_any = True
                        best = cand
                        break
                    if _satisfies(cand.version, constraint):
                        satisfies_any = True
                        best = cand
                        break
                    if best is None:
                        best = cand
                if not satisfies_any and best:
                    installed_mod = best
                    installed = installed_mod.version
                    problems.append(Problem(
                        id=f"version_mismatch:{mod.mod_id}->{dep_id}",
                        severity="error",
                        title=f"Incompatible version: {mod.name} requires {dep_id} {constraint}",
                        description=f"{mod.name} {mod.version} requires {dep_id} {constraint} but installed is {installed}.",
                        evidence=[f"{mod.mod_id} {mod.version} declares {dep_id} {constraint}", f"Raw declaration: {raw_decl}", f"Installed {dep_id} version: {installed}"],
                        affected_mods=[mod.mod_id, dep_id],
                        raw={"mod":mod.mod_id,"dep":dep_id,"constraint":constraint,"installed":installed, "dep_file":installed_mod.file_name, "raw": raw_decl, "dep_norm": dep_norm}
                    ))

    # 3. Parse crash reports / latest.log for known exception patterns
    combined_text = ""
    for cr in instance.crash_reports:
        combined_text += "\n" + cr.get("content","")
    if instance.latest_log:
        combined_text += "\n" + instance.latest_log

    patterns = [
        (r"ClassNotFoundException[:\s]+([^\s\n]+)", "ClassNotFoundException", "warning"),
        (r"NoClassDefFoundError[:\s]+([^\s\n]+)", "NoClassDefFoundError", "warning"),
        (r"NoSuchMethodError[:\s]*([^\n]+)", "NoSuchMethodError", "warning"),
        (r"MixinApplyError[:\s]*([^\n]+)", "MixinApplyError", "warning"),
        (r"Caused by:.*Mixin.*", "MixinApplyError", "warning"),
        (r"ModResolutionException[:\s]*([^\n]+)", "Mod loading failure", "warning"),
        (r"Missing.*dependency.*", "Missing dependency (log)", "warning"),
        (r"requires.*fabric.*api", "Fabric API mismatch", "warning"),
    ]
    for pat, title, sev in patterns:
        for m in re.finditer(pat, combined_text, re.I):
            snippet = m.group(0).strip()[:300]
            # avoid duplicates
            if any(snippet in p.evidence for p in problems): continue
            # try to guess affected mod from nearby text
            problems.append(Problem(
                id=f"log:{title}:{hash(snippet)%10000}",
                severity=sev,
                title=title + (" detected in log" if "log" not in title.lower() else ""),
                description=snippet,
                evidence=[snippet],
                affected_mods=[],
                raw={"snippet":snippet}
            ))

    # 4. Minecraft version mismatch (mod declares minecraft dep)
    # Already skipped above, but check explicit minecraft constraint if present in dependencies raw?
    # For fabric mods, depends.minecraft often present
    # We have stored excludes, so re-parse? Instead check each mod's original depends for minecraft
    # For prototype, if instance has mc version, check nothing else.

    # Deduplicate problems by id
    uniq={}
    for p in problems:
        uniq[p.id]=p
    return list(uniq.values())

def dependency_debug_view(instance) -> str:
    """Build dependency-resolution debug tree: Create ├── Ponder [OK] ..."""
    lines = []
    from collections import defaultdict
    mods_by_id_multi: dict[str, list] = defaultdict(list)
    for m in instance.mods:
        mods_by_id_multi[m.mod_id.strip().lower()].append(m)
    mods_by_id_norm = {k: v[0] for k, v in mods_by_id_multi.items()}
    mods_dir = instance.path / "mods" if hasattr(instance, "path") and instance.path else None
    jar_names_lower = [p.name.lower() for p in mods_dir.glob("*.jar")] if mods_dir and mods_dir.exists() else []
    for mod in sorted(instance.mods, key=lambda x: x.mod_id.lower()):
        if not mod.dependencies:
            continue
        lines.append(f"{mod.mod_id} ({mod.version}) [{mod.file_name}]")
        for dep in mod.dependencies:
            dep_id = dep.get("modId","?").strip()
            dep_norm = dep_id.strip().lower()
            constraint = dep.get("versionRange","*")
            raw = dep.get("raw","")
            is_optional = dep.get("mandatory") is False or str(dep.get("type","")).lower() in ("optional","incompatible","discouraged")
            kind = "optional" if is_optional else "required"
            if dep_norm in ("minecraft","java","fabricloader","fabric-loader","neoforge","forge","quilt_loader","quilt-loader","loader"):
                # loader/minecraft — show but not checked
                lines.append(f"  ├── {dep_id} {constraint} (loader/mc) - skipped")
                continue
            found = dep_norm in mods_by_id_norm
            jar_fallback = False
            if not found and jar_names_lower:
                for jf in jar_names_lower:
                    if dep_norm in jf:
                        found = True
                        jar_fallback = True
                        break
            if is_optional:
                status = "[OPTIONAL] skipped"
            elif not found:
                status = "[MISSING]"
            else:
                installed = mods_by_id_norm.get(dep_norm)
                # handle multi-version
                candidates = mods_by_id_multi.get(dep_norm, [])
                if candidates and not jar_fallback:
                    satisfies_any = any(_satisfies(c.version, constraint) for c in candidates if c.version != "unknown")
                    if not satisfies_any:
                        best = candidates[0]
                        status = f"[VERSION MISMATCH] installed {best.version} does not satisfy {constraint}"
                    else:
                        vers = ", ".join(c.version for c in candidates)
                        status = f"[OK] {vers} satisfies {constraint}"
                elif installed and not jar_fallback and installed.version != "unknown" and not _satisfies(installed.version, constraint):
                    status = f"[VERSION MISMATCH] installed {installed.version} does not satisfy {constraint}"
                else:
                    ver_info = f" {installed.version}" if installed else ""
                    status = f"[OK]{ver_info} satisfies {constraint}" if not jar_fallback else f"[OK] via JAR file satisfies {constraint}"
            lines.append(f"  ├── {dep_id} {constraint} [{kind}] {status}")
            lines.append(f"  │   raw: {raw}")
        lines.append("")
    # Summary canonical list
    lines.append("Canonical resolved mods:")
    for m in sorted(instance.mods, key=lambda x: x.mod_id.lower()):
        src = "bundled" if "!" in m.path else "mods/"
        lines.append(f"  - {m.mod_id} {m.version} ({m.file_name}) [{src}]")
    return "\n".join(lines)
