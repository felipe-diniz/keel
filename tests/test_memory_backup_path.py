"""memory.py backups keep each file under its absolute path without the root, and the drive becomes a folder on Windows.

`os.path.relpath(path, root)` raised `ValueError: path is on mount 'C:', start on mount 'D:'` when the auto memory sat on
another drive than the current one, so `/keel:memory` could not back up on such a Windows machine.
"""
import ntpath
import posixpath

from conftest import load_script

memory = load_script("memory.py")


def test_posix_path_drops_the_root(monkeypatch):
    monkeypatch.setattr(memory.os, "path", posixpath)
    assert memory.backup_relative("/home/ana/.claude/projects/x/memory") == "home/ana/.claude/projects/x/memory"


def test_windows_path_on_another_drive_keeps_the_drive_as_a_folder(monkeypatch):
    monkeypatch.setattr(memory.os, "path", ntpath)
    assert memory.backup_relative("C:\\Users\\ana\\.claude\\memory") == "C\\Users\\ana\\.claude\\memory"
    assert memory.backup_relative("D:/a/repo/.claude/memory") == "D\\a\\repo\\.claude\\memory"


def test_windows_unc_path_becomes_one_folder(monkeypatch):
    monkeypatch.setattr(memory.os, "path", ntpath)
    assert memory.backup_relative("\\\\server\\share\\x\\memory") == "server_share\\x\\memory"
