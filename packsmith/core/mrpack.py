"""
.mrpack importer - proper Modrinth pack handling.
Supports downloading mod JARs listed in modrinth.index.json via their CDN URLs.
Location: packsmith/core/mrpack.py
"""
from __future__ import annotations
import zipfile, json, pathlib, hashlib, urllib.request, urllib.parse, concurrent.futures, time, shutil
from typing import Callable

def _hash_bytes(data: bytes, algo: str) -> str:
    h = hashlib.new(algo)
    h.update(data)
    return h.hexdigest()

def import_mrpack(mrpack_path: pathlib.Path, dest_dir: pathlib.Path, progress_cb: Callable[[str], None] | None = None) -> dict:
    mrpack_path = pathlib.Path(mrpack_path)
    dest_dir = pathlib.Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    log: list[str] = []
    def _log(msg: str):
        log.append(msg)
        if progress_cb:
            try: progress_cb(msg)
            except: pass
        print(msg)

    info = {
        "name": mrpack_path.stem,
        "mcVersion": None,
        "loader": None,
        "loaderVersion": None,
        "files": [],
        "log": log,
    }

    # 1. Open ZIP
    try:
        z = zipfile.ZipFile(mrpack_path)
    except Exception as e:
        _log(f"Failed to open .mrpack: {e}")
        raise ValueError(f"Cannot open .mrpack as ZIP: {e}")
    _log(".mrpack opened successfully")

    with z:
        namelist = z.namelist()
        if "modrinth.index.json" not in namelist:
            _log("ERROR: modrinth.index.json not found in archive")
            raise ValueError("Invalid .mrpack: missing modrinth.index.json")
        # 2. Read manifest
        try:
            data = json.loads(z.read("modrinth.index.json").decode("utf-8"))
        except Exception as e:
            _log(f"ERROR parsing modrinth.index.json: {e}")
            raise
        _log("modrinth.index.json parsed")

        # 3/4. Parse MC version + loader
        deps = data.get("dependencies", {})
        mc_version = deps.get("minecraft")
        _log(f"Minecraft version: {mc_version or 'unknown'}")
        loader = None
        loader_version = None
        for k in ("neoforge", "forge", "fabric-loader", "quilt-loader"):
            if k in deps:
                loader = k
                loader_version = deps[k]
                break
        # also try keys with different casing? neoforge already covered
        if loader is None:
            for k, v in deps.items():
                if k.lower() in ("neoforge", "forge", "fabric-loader", "quilt-loader"):
                    loader = k; loader_version = v; break
        _log(f"Loader: {loader or 'unknown'} {loader_version or ''}".strip())
        info["mcVersion"] = mc_version
        info["loader"] = loader
        info["loaderVersion"] = loader_version
        info["name"] = data.get("name", info["name"])

        all_files = data.get("files", [])
        _log(f"Number of manifest files: {len(all_files)}")
        # 6. Identify mod files
        mod_entries = [f for f in all_files if f.get("path", "").startswith("mods/") and f.get("path", "").endswith(".jar")]
        # Also consider path case-insensitive? keep as is
        # Count mod files vs other paths (resourcepacks/shaderpacks/config etc)
        other_entries = [f for f in all_files if f not in mod_entries]
        _log(f"Number of mod files: {len(mod_entries)}")
        if other_entries:
            _log(f"Number of non-mod files: {len(other_entries)} -> {[e.get('path') for e in other_entries[:5]]}")

        # 8. Prepare directory structure
        for needed in ("mods", "config", "resourcepacks", "shaderpacks", "global_packs", "kubejs", "local"):
            (dest_dir / needed).mkdir(parents=True, exist_ok=True)

        # 5/7/8 Extract overrides + download files
        # First extract overrides/client-overrides from ZIP
        overrides_count = 0
        for member in namelist:
            if member.startswith("overrides/"):
                rel = member[len("overrides/"):]
                if not rel: continue
                target = dest_dir / rel
                if member.endswith("/"):
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        target.write_bytes(z.read(member))
                        overrides_count += 1
                    except Exception as e:
                        _log(f"Failed to extract override {member}: {e}")
            elif member.startswith("client-overrides/"):
                rel = member[len("client-overrides/"):]
                if not rel: continue
                target = dest_dir / rel
                if member.endswith("/"):
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        target.write_bytes(z.read(member))
                        overrides_count += 1
                    except Exception as e:
                        _log(f"Failed to extract client-override {member}: {e}")
        if overrides_count:
            _log(f"Extracted {overrides_count} override file(s)")

        # Download manifest files (both mods and other assets)
        # For each file in manifest, download to dest_dir / path if downloads available.
        # Some files may be optional/client-only where env.client=optional and env.server=optional - skip server-only?
        # For prototype, include all where path starts with mods/ or relevant dirs, but respect env: skip if both optional? Keep required/unsupported logic simple.

        def should_include(entry) -> bool:
            env = entry.get("env")
            if not env: return True
            # If either client or server is unsupported, skip only if current target is that env.
            # For Packsmith we are importing for generic instance — include if at least one of client/server is not unsupported.
            client = env.get("client", "required")
            server = env.get("server", "required")
            if client == "unsupported" and server == "unsupported":
                return False
            return True

        downloadable = [e for e in all_files if should_include(e)]
        _log(f"Resolving {len(downloadable)} file(s) to download/extract...")

        downloaded = 0
        unresolved: list[str] = []
        # Use thread pool for parallel downloads (max 6 threads)
        def _download_entry(entry):
            path = entry.get("path", "")
            if not path:
                return ("skip", path, "no path")
            target = dest_dir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            expected_sha1 = entry.get("hashes", {}).get("sha1")
            expected_sha512 = entry.get("hashes", {}).get("sha512")
            downloads = entry.get("downloads", [])
            if not downloads:
                return ("unresolved", path, "no download URL")
            last_err = None
            for dl_url in downloads:
                data_bytes = None
                for attempt in range(2):
                    try:
                        req = urllib.request.Request(dl_url, headers={"User-Agent": "Packsmith/0.1 (prototype) mrpack-importer"})
                        with urllib.request.urlopen(req, timeout=60) as resp:
                            data_bytes = resp.read()
                        break
                    except Exception as e:
                        last_err = str(e)
                        if attempt == 0 and "timed out" in str(e).lower():
                            try: _log(f"Retrying {path} after timeout...")
                            except: pass
                            time.sleep(1)
                            continue
                        break
                if data_bytes is None:
                    continue
                # verify hash if present
                if expected_sha1:
                    got = _hash_bytes(data_bytes, "sha1")
                    if got.lower() != expected_sha1.lower():
                        if expected_sha512:
                            got512 = _hash_bytes(data_bytes, "sha512")
                            if got512.lower() != expected_sha512.lower():
                                last_err = f"hash mismatch sha1 {got} != {expected_sha1}"
                                continue
                if expected_sha512 and not expected_sha1:
                    got512 = _hash_bytes(data_bytes, "sha512")
                    if got512.lower() != expected_sha512.lower():
                        last_err = f"sha512 mismatch"
                        continue
                try:
                    target.write_bytes(data_bytes)
                except Exception as e:
                    last_err = str(e)
                    continue
                return ("ok", path, dl_url)
            return ("unresolved", path, last_err or "download failed")

        # Run downloads
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(_download_entry, e): e for e in downloadable}
            for fut in concurrent.futures.as_completed(futures):
                status, path, detail = fut.result()
                if status == "ok":
                    downloaded += 1
                    _log(f"Downloaded: {path}")
                elif status == "unresolved":
                    unresolved.append(f"{path} ({detail})")
                    _log(f"Unresolved: {path} - {detail}")
                # skip others silently

        _log(f"Number of files downloaded/resolved: {downloaded}/{len(downloadable)}")
        if unresolved:
            _log(f"Files that could not be resolved ({len(unresolved)}):")
            for u in unresolved[:10]:
                _log(f"  - {u}")

        # 9. Ensure dir structure accounted + write packsmith.json
        # Normalize loader name
        loader_norm = None
        if loader:
            if loader == "fabric-loader": loader_norm = "fabric"
            elif loader == "quilt-loader": loader_norm = "quilt"
            else: loader_norm = loader  # forge/neoforge as is
        (dest_dir / "packsmith.json").write_text(json.dumps({
            "minecraftVersion": mc_version,
            "loader": loader_norm,
            "loaderVersion": loader_version,
            "mrpackName": info["name"],
            "mrpackFiles": len(all_files),
            "modFiles": len(mod_entries),
            "downloaded": downloaded,
        }, indent=2), encoding="utf-8")

        # Also write a minimal mods listing for debugging
        # 10. Scan resulting instance using normal scanner
        try:
            from packsmith.core.scanner import scan_instance
            scanned = scan_instance(dest_dir)
            _log(f"Number of mods successfully parsed: {len(scanned.mods)}")
            for m in scanned.mods[:10]:
                _log(f"  - {m.file_name} -> {m.mod_id} {m.version}")
            if len(scanned.mods) > 10:
                _log(f"  ... and {len(scanned.mods)-10} more")
            info["mods"] = len(scanned.mods)
            info["scannedMods"] = scanned.mods
        except Exception as e:
            _log(f"Scan after import failed: {e}")
            info["mods"] = 0

        # 11. Final logs
        info["files"] = all_files
        info["modEntries"] = mod_entries
        info["downloadedCount"] = downloaded
        info["unresolved"] = unresolved
        info["log"] = log
        # Also write import log to file
        try:
            (dest_dir / "packsmith_import.log").write_text("\n".join(log), encoding="utf-8")
        except: pass

    return info
