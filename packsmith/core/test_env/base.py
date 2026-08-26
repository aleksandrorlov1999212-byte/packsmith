from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
import pathlib

@dataclass
class TestResult:
    success: bool
    stdout: str
    stderr: str
    log_tail: str
    duration: float
    crashed: bool
    reason: str

class TestEnvironment(ABC):
    @abstractmethod
    def create_temporary_copy(self, instance_path: pathlib.Path) -> pathlib.Path: pass
    @abstractmethod
    def apply_changes(self, temp_path: pathlib.Path, changes: list[dict]): pass
    @abstractmethod
    def run_test(self, temp_path: pathlib.Path, timeout: int=60) -> TestResult: pass
    @abstractmethod
    def cleanup(self, temp_path: pathlib.Path): pass
    @abstractmethod
    def revert(self, temp_path: pathlib.Path, backup_path: pathlib.Path | None = None): pass
