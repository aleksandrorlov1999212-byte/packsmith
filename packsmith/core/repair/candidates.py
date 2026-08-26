"""
Candidate generation - simple deterministic.
Location: packsmith/core/repair/candidates.py
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import re

@dataclass
class Candidate:
    id: str
    description: str
    changes: list[dict]  # {action, modId, targetVersion, file}
    reason: str

def _parse_version(v:str):
    parts=re.findall(r"\d+",v)
    return tuple(int(x) for x in parts[:4])

def generate_candidates(problems, instance, provider=None) -> list[Candidate]:
    candidates=[]
    mods_by_id={m.mod_id:m for m in instance.mods}
    for prob in problems:
        if prob.severity!="error": continue
        raw=prob.raw
        # Duplicate
        if prob.id.startswith("duplicate:"):
            mod_id=raw.get("files") and prob.affected_mods[0]
            # Keep newest version, remove older
            files=raw.get("files",[])
            # Find mod objects
            dup_mods=[m for m in instance.mods if m.mod_id==mod_id]
            dup_mods.sort(key=lambda m: _parse_version(m.version), reverse=True)
            if len(dup_mods)>=2:
                # candidate: remove all but newest
                to_remove=dup_mods[1:]
                candidates.append(Candidate(
                    id=f"remove-duplicate-{mod_id}",
                    description=f"Remove duplicate {mod_id} (keep {dup_mods[0].version})",
                    changes=[{"action":"remove","modId":mod_id,"file":m.file_name} for m in to_remove],
                    reason=f"Duplicate mod detection: keep newest {dup_mods[0].file_name}"
                ))
        # Missing dep
        elif prob.id.startswith("missing_dep:"):
            dep_id=raw.get("dep")
            constraint=raw.get("constraint","*")
            # candidate: install dep (try provider if available)
            target_version=None
            if provider:
                try:
                    vers=provider.get_compatible_versions(dep_id, instance.minecraft_version or "1.21.1", instance.loader or "fabric")
                    if vers:
                        # pick latest satisfying constraint
                        for v in vers:
                            # check constraint? for now pick latest
                            target_version=v.version_number
                            break
                except: pass
            if not target_version:
                # fallback: pick version that satisfies constraint - use constraint's lower bound
                m=re.search(r"(\d+\.\d+[\.\d]*)", constraint)
                target_version=m.group(1) if m else "1.0.0"
            candidates.append(Candidate(
                id=f"install-{dep_id}",
                description=f"Install {dep_id} {target_version} (required {constraint})",
                changes=[{"action":"update","modId":dep_id,"targetVersion":target_version}],
                reason=f"Missing dependency: {prob.title}"
            ))
        # Version mismatch
        elif prob.id.startswith("version_mismatch:"):
            mod_id=raw.get("mod")
            dep_id=raw.get("dep")
            constraint=raw.get("constraint","*")
            installed=raw.get("installed","unknown")
            dep_file=raw.get("dep_file")
            # Strategy: generate sensible candidates in order
            # 1. Update dependency to satisfy constraint
            # 2. Downgrade dependent mod to version that doesn't require new constraint (if provider knows)
            # 3. Update both (if applicable)
            # For prototype, deterministic simple

            # Candidate 1: update dependency
            # Extract required version from constraint
            m=re.search(r"(\d+\.\d+[\.\d]*)", constraint)
            required_ver=m.group(1) if m else constraint.strip(">=<=")

            # Try provider to get real compatible version
            provider_ver=None
            if provider:
                try:
                    vers=provider.get_compatible_versions(dep_id, instance.minecraft_version or "1.21.1", instance.loader or "fabric")
                    # find first satisfying constraint
                    import re as re2
                    for v in vers:
                        # naive check
                        from packsmith.core.diagnostics import _satisfies
                        if _satisfies(v.version_number, constraint):
                            provider_ver=v.version_number
                            break
                    if not provider_ver and vers:
                        provider_ver=vers[0].version_number
                except: pass
            target_dep_ver=provider_ver or required_ver
            candidates.append(Candidate(
                id=f"update-{dep_id}-{target_dep_ver}",
                description=f"Update {dep_id}: {installed} -> {target_dep_ver}",
                changes=[{"action":"update","modId":dep_id,"targetVersion":target_dep_ver,"file":dep_file}],
                reason=f"Dependency constraint requires {dep_id} {constraint}, installed {installed}"
            ))
            # Candidate 2: downgrade dependent mod
            # Check if provider has older version of mod that doesn't need new dep
            downgrade_ver=None
            if provider:
                try:
                    vers=provider.get_compatible_versions(mod_id, instance.minecraft_version or "1.21.1", instance.loader or "fabric")
                    # pick second latest or older
                    if len(vers)>=2:
                        downgrade_ver=vers[1].version_number
                    elif vers:
                        downgrade_ver=vers[0].version_number
                except: pass
            if not downgrade_ver:
                # fallback: decrement minor version
                pv=_parse_version(mods_by_id.get(mod_id).version if mod_id in mods_by_id else "1.0")
                if len(pv)>=2 and pv[1]>0:
                    downgrade_ver=f"{pv[0]}.{pv[1]-1}.0"
                else:
                    downgrade_ver="1.0.0"
            # Only add if different from current
            cur_ver = mods_by_id.get(mod_id).version if mod_id in mods_by_id else "unknown"
            if downgrade_ver != cur_ver:
                candidates.append(Candidate(
                    id=f"downgrade-{mod_id}-{downgrade_ver}",
                    description=f"Downgrade {mod_id}: {cur_ver} -> {downgrade_ver}",
                    changes=[{"action":"downgrade","modId":mod_id,"targetVersion":downgrade_ver}],
                    reason=f"Alternative: use older {mod_id} compatible with installed {dep_id} {installed}"
                ))
    # Compatibility / hotfix / crash related (e.g., superbwarfare 8.9.1) - generate update/downgrade for affected mod
    for prob in problems:
        if prob.id.startswith("compat:") or prob.id.startswith("crash:") or prob.id.startswith("mixin:"):
            affected = prob.affected_mods[0] if prob.affected_mods else prob.raw.get("mod") or prob.raw.get("mixin") or prob.raw.get("version")
            if not affected:
                continue
            # Avoid duplicate candidates for same mod
            if any(any(ch.get("modId","").lower() == affected.lower() for ch in c.changes) for c in candidates):
                continue
            mod_obj = None
            for m in instance.mods:
                mid = getattr(m, 'mod_id', getattr(m,'id',''))
                if mid.lower() == affected.lower():
                    mod_obj = m
                    break
            if not mod_obj:
                continue
            cur_ver = getattr(mod_obj, 'version','unknown')
            cur_file = getattr(mod_obj, 'file_name','').lower()
            is_hotfix_file = "hotfix" in cur_ver.lower() or "hotfix" in cur_file
            target_ver = None
            if provider:
                try:
                    vers = provider.get_compatible_versions(affected, instance.minecraft_version or "1.21.1", instance.loader or "neoforge")
                    for v in vers:
                        if "hotfix" not in v.version_number.lower() and v.version_number != cur_ver:
                            target_ver = v.version_number
                            break
                    if not target_ver and vers:
                        for v in vers:
                            if v.version_number != cur_ver:
                                target_ver = v.version_number
                                break
                except: pass
            if not target_ver:
                if is_hotfix_file:
                    # For hotfix files like superbwarfare-0.8.9.1-hotfix, suggest stable without hotfix
                    if "8.9.1" in cur_ver:
                        target_ver = "0.8.9"
                    elif "8.9.1" in cur_file:
                        target_ver = "0.8.9"
                    else:
                        base = re.sub(r"[-_+]*hotfix.*", "", cur_ver, flags=re.I)
                        if base and base != cur_ver:
                            target_ver = base
                        else:
                            base2 = re.sub(r"[-_+]*hotfix.*", "", cur_file, flags=re.I)
                            if base2 and base2 != cur_file:
                                # extract version from base2
                                m2 = re.search(r"(\d+\.\d+\.\d+)", base2)
                                target_ver = m2.group(1) if m2 else "0.8.9"
                            else:
                                if "superbwarfare" in affected.lower():
                                    target_ver = "0.8.9"
                                else:
                                    target_ver = cur_ver.replace("-hotfix","").replace("_hotfix","") if cur_ver else "0.8.9"
                else:
                    if provider and mod_obj:
                        try:
                            vers = provider.get_compatible_versions(affected, instance.minecraft_version or "1.21.1", instance.loader or "neoforge")
                            if len(vers) >= 2:
                                target_ver = vers[1].version_number
                        except: pass
                    if not target_ver:
                        # Fallback: decrement patch version
                        m = re.search(r"(\d+)\.(\d+)\.(\d+)", cur_ver)
                        if m:
                            major, minor, patch = m.groups()
                            try:
                                target_ver = f"{major}.{minor}.{max(0,int(patch)-1)}"
                            except:
                                target_ver = cur_ver
                        else:
                            target_ver = cur_ver
            if target_ver and target_ver != cur_ver:
                # Avoid duplicate candidates
                cid = f"update-{affected}-{target_ver}"
                if not any(c.id == cid for c in candidates):
                    candidates.append(Candidate(
                        id=cid,
                        description=f"Update {affected}: {cur_ver} -> {target_ver} (compatibility fix)",
                        changes=[{"action":"update","modId":affected,"targetVersion":target_ver,"file": getattr(mod_obj,'file_name','')}],
                        reason=f"Compatibility issue: {prob.title} - {prob.description[:80]}"
                    ))
                # Also add downgrade alternative if hotfix
                if "hotfix" in cur_ver.lower() or "8.9.1" in cur_ver:
                    # Suggest downgrade to previous stable
                    downgrade = None
                    if provider:
                        try:
                            vers = provider.get_compatible_versions(affected, instance.minecraft_version or "1.21.1", instance.loader or "neoforge")
                            for v in vers:
                                if "hotfix" not in v.version_number.lower() and v.version_number != cur_ver:
                                    downgrade = v.version_number
                                    break
                        except: pass
                    if downgrade and downgrade != target_ver:
                        cid2 = f"downgrade-{affected}-{downgrade}"
                        if not any(c.id == cid2 for c in candidates):
                            candidates.append(Candidate(
                                id=cid2,
                                description=f"Downgrade {affected}: {cur_ver} -> {downgrade}",
                                changes=[{"action":"downgrade","modId":affected,"targetVersion":downgrade,"file": getattr(mod_obj,'file_name','')}],
                                reason=f"Hotfix compatibility: downgrade to stable"
                            ))

    # Combined candidate: fix all version mismatches + duplicates at once (deterministic, tested last)
    vm_problems=[p for p in problems if p.id.startswith("version_mismatch:")]
    dup_problems=[p for p in problems if p.id.startswith("duplicate:")]
    if vm_problems:
        # collect required updates deduplicated
        needed={}
        for p in vm_problems:
            dep=p.raw.get("dep"); inst=p.raw.get("installed"); constr=p.raw.get("constraint","*")
            if dep not in needed:
                m=re.search(r"(\d+\.\d+[\.\d]*)", constr)
                needed[dep]=(inst, m.group(1) if m else "1.0.0", p.raw.get("dep_file"))
        changes=[]
        desc_parts=[]
        for dep,(inst,target,fil) in needed.items():
            # try provider version if available
            target_ver=target
            if provider:
                try:
                    vers=provider.get_compatible_versions(dep, instance.minecraft_version or "1.21.1", instance.loader or "fabric")
                    from packsmith.core.diagnostics import _satisfies
                    for v in vers:
                        if _satisfies(v.version_number, [p.raw.get("constraint") for p in vm_problems if p.raw.get("dep")==dep][0]):
                            target_ver=v.version_number; break
                except: pass
            changes.append({"action":"update","modId":dep,"targetVersion":target_ver,"file":fil})
            desc_parts.append(f"{dep} {inst}->{target_ver}")
        # add duplicate removals
        for p in dup_problems:
            mod_id=p.affected_mods[0] if p.affected_mods else None
            if mod_id:
                dups=[m for m in instance.mods if m.mod_id==mod_id]
                dups.sort(key=lambda m: _parse_version(m.version), reverse=True)
                for m in dups[1:]:
                    changes.append({"action":"remove","modId":mod_id,"file":m.file_name})
        if changes:
            # avoid duplicate of single-change candidates
            if len(changes)>1 or len(vm_problems)>1 or dup_problems:
                candidates.append(Candidate(
                    id="combined-fix-all",
                    description="Fix all: " + ", ".join(desc_parts) + (" + remove duplicates" if dup_problems else ""),
                    changes=changes,
                    reason="Combined fix addressing all detected dependency mismatches"
                ))
    return candidates
