"""A big part that Blender leaves cracked, or can make only without the snap, is made again at twice the voxels
across, and the better kept (``remesh.retry_voxel``, ``finer.json`` and ``<name>.finer`` in bl_remesh.py)."""
import json

import pytest

from cxscale.core.settings import Settings
from cxscale.library import remesh
from cxscale.library.build import REMESHED, PartBuilder

from .helpers import PassThroughRemesher, make_library


def test_only_a_big_part_gets_a_finer_try_and_never_finer_than_the_usual_voxel():
    assert remesh.retry_voxel(0.12, 0.12, 5000) is None                     # the usual voxel already
    assert remesh.retry_voxel(0.384, 0.12, 7348) == pytest.approx(0.192)    # 208c01 at 2x: 700 -> 1400 across
    assert remesh.retry_voxel(0.16, 0.12, 5000) == pytest.approx(0.12)      # halfway would be finer than usual


def test_a_part_too_big_for_the_memory_gets_none():
    # a 525 mm track base at 2x: 0.75 mm voxels, and at half that tens of gigabytes
    assert remesh.retry_voxel(0.75, 0.12, 2.0e6) is None
    assert remesh.peak_gb(236757, 0.224, True) <= remesh.RETRY_MOST_GB          # 51560-f2 fits (6.3 GB measured)


class Spy(PassThroughRemesher):
    """Notes the finer voxels Blender is told, and (with ``keep``) leaves ``<name>.finer`` as bl_remesh.py does
    when it kept the finer try."""

    def __init__(self, keep=False):
        super().__init__()
        self.keep, self.seen = keep, []

    def __call__(self, src, dst, voxel_mm, max_tris):
        super().__call__(src, dst, voxel_mm, max_tris)
        f = src / "finer.json"
        finer = json.loads(f.read_text()) if f.is_file() else None
        self.seen.append(finer)
        if self.keep and finer:
            for name, mm in finer.items():
                (dst / name.replace(".stl", ".finer")).write_text(repr(mm))


def builder(tmp_path, rem, **kw):
    return PartBuilder(Settings(**kw), library=make_library(tmp_path / "ld"), remesher=rem, closed=False)


def meta(b, pid="cube"):
    return json.loads((b.watertight_dir() / f"{pid}.meta.json").read_text())


def test_blender_is_told_a_finer_voxel_for_a_big_part_only(tmp_path, monkeypatch):
    rem = Spy()
    builder(tmp_path / "a", rem).make_solids(["cube"], 2)                         # 16 mm: the usual voxel
    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home2"))
    builder(tmp_path / "b", rem, max_voxels_across=100).make_solids(["cube"], 2)  # 0.16 mm: big
    assert rem.seen == [None, {"cube.stl": pytest.approx(0.12)}]


def test_no_finer_try_for_a_draft_or_without_the_snap(tmp_path, monkeypatch):
    rem = Spy()
    builder(tmp_path / "a", rem, max_voxels_across=100, draft=True).make_solids(["cube"], 2)
    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home2"))
    builder(tmp_path / "b", rem, max_voxels_across=100, remesh_snap_voxels=0).make_solids(["cube"], 2)
    assert rem.seen == [None, None]


def test_a_part_blender_kept_at_the_finer_voxel_is_noted_with_it(tmp_path):
    b = builder(tmp_path, Spy(keep=True), max_voxels_across=100)
    b.make_solids(["cube"], 2)
    note = meta(b)
    assert note["voxel"]["mm"] == pytest.approx(0.12) and note["made"] == REMESHED
    assert b.stale() == []


def test_a_part_kept_at_its_own_voxel_keeps_it(tmp_path):
    b = builder(tmp_path, Spy(keep=False), max_voxels_across=100)
    b.make_solids(["cube"], 2)
    assert meta(b)["voxel"]["mm"] == pytest.approx(0.16)
