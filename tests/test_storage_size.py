"""``history.size_on_disk``: what a build takes on disk, from the folders' listings."""

import os

import pytest

from cxscale.sets.history import size_on_disk


def test_files_in_every_folder_are_counted_and_links_are_not(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "x.3mf").write_bytes(b"1" * 10)
    (tmp_path / "a" / "y.png").write_bytes(b"2" * 20)
    (tmp_path / "a" / "b" / "z.txt").write_bytes(b"3" * 30)
    assert size_on_disk(tmp_path) == 60
    try:
        os.symlink(tmp_path / "x.3mf", tmp_path / "a" / "link.3mf")
        os.symlink(tmp_path / "a", tmp_path / "loop", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here")
    assert size_on_disk(tmp_path) == 60


def test_nothing_there_is_nothing(tmp_path):
    assert size_on_disk(tmp_path / "gone") == 0
    (tmp_path / "f").write_bytes(b"123")
    assert size_on_disk(tmp_path / "f") == 0
