# Packsmith — Minecraft Modpack Repair Tool (Prototype)

## How to run
```bash
python main.py
```
Requires Python 3.10+, Tkinter (bundled with Python), no extra pip deps.  
Java not needed for prototype test mode. Network optional (Modrinth API cached).

## What is actually implemented
- **Instance scanning** (`packsmith/core/scanner.py`): reads `mmc-pack.json`, `packsmith.json`, parses every `mods/*.jar` via `fabric.mod.json` / `quilt.mod.json` / `mods.toml` / `mcmod.info`, extracts Mc version, loader, mod IDs/versions/dependencies, plus `crash-reports/` and `logs/latest.log`.
- **Diagnostic engine** (`packsmith/core/diagnostics.py`): modular detectors for duplicate mods, missing dependency, version mismatch (`_satisfies` handles `>=`, `^`, `~`, `x` wildcards), and log evidence (MixinApplyError, ClassNotFound etc as warnings with evidence snippets).
- **ModProvider abstraction** (`packsmith/core/providers/base.py` + `modrinth.py` + `cache.py`): interface `searchMod/getModVersions/getVersionMetadata/getDependencies/getCompatibleVersions`; Modrinth uses `https://api.modrinth.com/v2`; `SimpleCache` caches 30 min; no scraping.
- **Repair candidates** (`packsmith/core/repair/candidates.py`): deterministic: update dependency, downgrade dependent, plus combined "Fix all" candidate; ordered by likelihood.
- **TestEnvironment abstraction** (`packsmith/core/test_env/base.py` + `local.py`): `LocalTestEnvironment` creates temp copy (excludes worlds/cache), `apply_changes` rewrites `fabric.mod.json` version inside JAR or creates new JAR, `run_test` re-scans temp copy for remaining `error`-severity problems (honest verification) or runs `packsmith.json:testCommand`; timeout + crash capture; `cleanup`.
- **Repair engine** (`packsmith/core/repair/engine.py`): `DIAGNOSE → FIND POSSIBLE FIXES → TEST → VERIFY → APPLY`; language `Possible solution` / `Verified fix` / `Fix failed` / `Unable to automatically repair…`; never modifies original during testing.
- **Backup/Apply/Rollback** (`packsmith/core/backup.py`): timestamped backup, apply verified fix to real instance, rollback.
- **.mrpack importer** (`packsmith/core/mrpack.py`): unzips `modrinth.index.json`, extracts `overrides/`, writes `packsmith.json`.
- **Desktop UI** (`packsmith/ui/app.py`): Tkinter, Home (Select Instance / Import .mrpack / Recent) and Instance screen (MC/loader/mods chips, Status errors/warnings, clickable problem cards with evidence, possible fixes list, Analyze/Repair/Apply Fix/Undo; repair progress dialog).

## Demo instance
`demo_instances/broken_pack` — 5 mods, 3 real errors (duplicate-mod, fabric-api 0.127→needs 0.129, library-x 2.1→needs 2.4) plus log evidence. Run Repair → 5 failed attempts then combined fix → VERIFIED FIX.

## Prototype / placeholder
- Real Minecraft launch not executed (requires Java + auth + heavy download). `LocalTestEnvironment.run_test` is simulated via static re-analysis; architecture is modular so a real launcher can replace it without changing repair engine. Verification is still honest (no fake success).
- Mod download from Modrinth not yet wired to actual file download (candidate `targetVersion` is simulated by rewriting JAR); provider already queries real API when online.
- No cloud testing yet — `CloudTestEnvironment` can subclass `TestEnvironment`.
- CurseForge provider not implemented (interface ready).

## Key locations
- Modrinth API: `packsmith/core/providers/modrinth.py:1`
- Test environment: `packsmith/core/test_env/local.py:25`, `packsmith/core/test_env/base.py:1`
- Repair engine: `packsmith/core/repair/engine.py:1`
- Diagnostics: `packsmith/core/diagnostics.py:1`
- Scanner: `packsmith/core/scanner.py:1`

## Next steps
1. Wire provider file download in `apply_changes`
2. Implement real `LocalTestEnvironment.run_test` via `java -jar fabric-loader` with `--help`/dry-run check
3. Add CurseForge provider
4. Implement `CloudTestEnvironment`
5. Incremental backup (mods only) + UI log viewer
