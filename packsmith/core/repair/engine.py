"""
Repair engine - DIAGNOSE → FIND POSSIBLE FIXES → TEST → VERIFY → APPLY
Location: packsmith/core/repair/engine.py
"""
from __future__ import annotations
import pathlib, time
from dataclasses import dataclass, field
from typing import Optional, Callable
from packsmith.core.scanner import scan_instance
from packsmith.core.diagnostics import analyze
from packsmith.core.repair.candidates import generate_candidates, Candidate
from packsmith.core.test_env.base import TestEnvironment

@dataclass
class Attempt:
    index: int
    candidate: Candidate
    success: bool
    reason: str
    stdout: str
    stderr: str
    duration: float

@dataclass
class RepairResult:
    verified_fix: Optional[Candidate] = None
    attempts: list[Attempt] = field(default_factory=list)
    success: bool = False
    message: str = ""

class RepairEngine:
    def __init__(self, test_env: TestEnvironment, provider=None):
        self.test_env=test_env
        self.provider=provider

    def diagnose(self, instance_path: pathlib.Path):
        info=scan_instance(instance_path)
        # Pass provider for version compatibility checks (e.g., 8.9.1 hotfix via Modrinth)
        try:
            problems=analyze(info, provider=self.provider)
        except TypeError:
            problems=analyze(info)
        return info, problems

    def find_candidates(self, info, problems):
        return generate_candidates(problems, info, self.provider)

    def try_repairs(self, instance_path: pathlib.Path, candidates: list[Candidate], on_attempt: Callable=None, timeout:int=60) -> RepairResult:
        result=RepairResult()
        # Read MC/loader for provider queries
        mc_version = None
        loader = None
        try:
            from packsmith.core.scanner import scan_instance
            info = scan_instance(instance_path)
            mc_version = info.minecraft_version
            loader = info.loader
        except:
            pass
        for idx, cand in enumerate(candidates, start=1):
            temp = self.test_env.create_temporary_copy(pathlib.Path(instance_path))
            try:
                # Pass provider and MC/loader for real downloads
                try:
                    self.test_env.apply_changes(temp, cand.changes, provider=self.provider, mc_version=mc_version, loader=loader)
                except TypeError:
                    # Backward compat: old signature without provider
                    self.test_env.apply_changes(temp, cand.changes)
                test_result = self.test_env.run_test(temp, timeout=timeout)
                attempt = Attempt(
                    index=idx,
                    candidate=cand,
                    success=test_result.success,
                    reason=test_result.reason,
                    stdout=test_result.stdout,
                    stderr=test_result.stderr,
                    duration=test_result.duration
                )
                result.attempts.append(attempt)
                if on_attempt: on_attempt(attempt)
                if test_result.success:
                    result.verified_fix=cand
                    result.success=True
                    result.message=f"Verified fix: {cand.description}"
                    # keep temp for inspection? cleanup anyway but save result
                    self.test_env.cleanup(temp)
                    return result
                # fail -> cleanup and try next
                self.test_env.cleanup(temp)
            except Exception as e:
                attempt = Attempt(index=idx, candidate=cand, success=False, reason=str(e), stdout="", stderr=str(e), duration=0)
                result.attempts.append(attempt)
                if on_attempt: on_attempt(attempt)
                try: self.test_env.cleanup(temp)
                except: pass
        # No candidate succeeded
        if not result.success:
            result.message="Unable to automatically repair this instance. No tested candidate successfully started Minecraft."
        return result
