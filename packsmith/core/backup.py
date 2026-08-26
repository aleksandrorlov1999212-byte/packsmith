import shutil, pathlib, datetime, json

def create_backup(instance_path: pathlib.Path) -> pathlib.Path:
    ts=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = instance_path.parent / f"{instance_path.name}_backup_{ts}"
    # copy mods + config primarily, but for prototype backup full instance (excluding worlds if large? Include for safety small)
    shutil.copytree(instance_path, backup_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("logs","crash-reports",".cache"))
    # write manifest
    (backup_dir / ".packsmith_backup.json").write_text(json.dumps({"original":str(instance_path),"timestamp":ts}), encoding="utf-8")
    return backup_dir

def apply_verified_fix(instance_path: pathlib.Path, candidate, test_env, provider=None):
    """Apply candidate changes to real instance (after backup). Uses real provider downloads when available."""
    try:
        from packsmith.core.scanner import scan_instance
        info = scan_instance(instance_path)
        mc_version = info.minecraft_version
        loader = info.loader
    except:
        mc_version = None
        loader = None
    try:
        test_env.apply_changes(instance_path, candidate.changes, provider=provider, mc_version=mc_version, loader=loader)
    except TypeError:
        test_env.apply_changes(instance_path, candidate.changes)
    fail_marker = instance_path / ".packsmith_fail"
    if fail_marker.exists(): fail_marker.unlink()
    (instance_path / ".packsmith_success").write_text("verified fix applied", encoding="utf-8")

def rollback(instance_path: pathlib.Path, backup_path: pathlib.Path):
    # restore from backup: copy backup over instance
    for item in backup_path.iterdir():
        if item.name==".packsmith_backup.json": continue
        dest = instance_path / item.name
        if dest.exists():
            if dest.is_dir(): shutil.rmtree(dest, ignore_errors=True)
            else: dest.unlink()
        if item.is_dir(): shutil.copytree(item, dest, dirs_exist_ok=True)
        else: shutil.copy2(item, dest)
