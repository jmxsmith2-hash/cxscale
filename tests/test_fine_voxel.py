"""Bigger scales keep a fine voxel in mm: a part remeshed for a small scale is remade once when it would be stretched
too coarse for a big one, and never otherwise."""
import json

import pytest

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import remesh
from cxscale.library.build import PartBuilder
from cxscale.library.voxel import base_voxel, fine_voxel, finer, max_across, part_voxel

from .helpers import PassThroughRemesher, make_library


def test_the_voxel_is_held_in_mm_from_3x_and_halved_by_6x():
    st = Settings()
    assert [finer(s) for s in (1, 2, 3, 4.5, 6, 10)] == pytest.approx([1, 1, 1, 1.5, 2, 2])
    assert [base_voxel(st, s) for s in (1, 2, 3, 4.5, 6, 10)] == pytest.approx([0.06, 0.12, 0.18, 0.18, 0.18, 0.3])
    assert [max_across(st, s) for s in (2, 3, 4.5, 6, 10)] == [700, 700, 1050, 1400, 1400]


def test_a_part_is_never_finer_than_its_surface_allows_nor_coarser_than_before():
    st = Settings()
    for s in (1, 2, 3):          # 3x and below: as they always were, whatever the surface
        assert fine_voxel(st, s, 125.6 * s / 3, 1e9, True) == part_voxel(125.6 * s / 3, 0.06 * s, 700)
    assert fine_voxel(st, 6, 40.0, 5000.0, False) == pytest.approx(0.18)      # a small part: the finer voxel
    # gear 3649 at 6x: 251 mm, 217,164 mm2; at 0.18 mm, 6.7 million voxels over its surface (7 GB in Blender)
    assert fine_voxel(st, 6, 251.3, 217164.0, True) == pytest.approx((217164 / 2e6) ** 0.5)     # 0.33 mm
    assert fine_voxel(st, 6, 251.3, 217164.0, False) == pytest.approx((217164 / 4e6) ** 0.5)    # 0.23 mm
    assert fine_voxel(st, 6, 251.3, 1e9, False) == pytest.approx(0.36)        # but never coarser than before


def builder(tmp_path, closed=False):
    rem = PassThroughRemesher()
    return PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=closed), rem


def meta(b):
    return json.loads((b.watertight_dir() / "cube.meta.json").read_text())


def test_a_solid_is_stretched_while_fine_enough_and_remade_once_when_not(tmp_path):
    b, rem = builder(tmp_path)
    b.build(["cube"], 2, Tolerance.NORMAL)
    b.build(["cube"], 3.5, Tolerance.NORMAL)          # 0.21 mm stretched: within REMAKE of 0.18
    assert rem.calls == 1 and meta(b)["scale"] == 2 and meta(b)["voxel"]["mm"] == pytest.approx(0.12)
    r = b.build(["cube"], 6, Tolerance.NORMAL)[0]     # 0.36 mm stretched: twice 0.18, so made again
    assert rem.calls == 2 and rem.voxels[-1] == pytest.approx(0.18)
    assert r.status == "ok" and meta(b)["scale"] == 6 and meta(b)["voxel"]["mm"] == pytest.approx(0.18)
    for scale in (2, 3, 7.5, 6):                      # finer than asked, or 0.225 mm against 0.225: no more Blender
        assert b.build(["cube"], scale, Tolerance.LOOSE)[0].status == "ok"
    assert rem.calls == 2


def test_a_solid_from_before_the_rule_is_remade_at_a_big_scale(tmp_path):
    b, rem = builder(tmp_path)
    b.build(["cube"], 6, Tolerance.NORMAL)
    old = {k: v for k, v in meta(b).items() if k != "voxel"}       # made when 6x meant a 0.36 mm voxel
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(old))
    assert not b.fine_enough("cube", 6) and b.fine_enough("cube", 3)
    b.build(["cube"], 6, Tolerance.LOOSE)
    assert rem.calls == 2 and meta(b)["voxel"]["mm"] == pytest.approx(0.18)


def test_an_exact_solid_is_never_remade(tmp_path):
    b, rem = builder(tmp_path, closed=True)           # the cube is closed: it needs no Blender at all
    b.build(["cube"], 2, Tolerance.NORMAL)
    b.build(["cube"], 10, Tolerance.NORMAL)
    assert rem.calls == 0 and meta(b)["solid"] == "exact" and b.fine_enough("cube", 10)


def test_a_part_cut_from_a_coarser_solid_is_cut_again(tmp_path, monkeypatch):
    from cxscale.library import voxel
    b, rem = builder(tmp_path)
    b.build(["cube"], 2, Tolerance.NORMAL)
    monkeypatch.setattr(voxel, "REMAKE", 100.0)        # as before: the 2x solid stretched to every scale
    for scale in (4.5, 6):
        b.build(["cube"], scale, Tolerance.NORMAL)
    assert rem.calls == 1
    monkeypatch.setattr(voxel, "REMAKE", 1.25)
    r = b.build(["cube"], 6, Tolerance.NORMAL)[0]      # made again at 6x, and cut again
    assert rem.calls == 2 and not r.cached and r.solid_scale == 6
    r = b.build(["cube"], 4.5, Tolerance.NORMAL)[0]    # the 6x solid serves 4.5x, but the part there was cut from 2x's
    assert rem.calls == 2 and not r.cached and r.solid_scale == 6
    assert b.build(["cube"], 4.5, Tolerance.NORMAL)[0].cached
    assert b.build(["cube"], 2, Tolerance.NORMAL)[0].cached       # 3x and below: cut from whatever solid, as before



def test_only_a_set_built_above_3x_is_built_again_for_the_finer_voxel(monkeypatch):
    from cxscale.library import voxel
    from cxscale.sets import run
    from cxscale.sets.model import SetDef

    def fingerprint(scale):
        return run._fingerprint(SetDef(id="t", name="t", parts=[]), scale, Tolerance.NORMAL, {}, 1.0, False, False,
                                Settings(), PartBuilder(library=None))

    before = {s: fingerprint(s) for s in (3.0, 4.0)}
    monkeypatch.setattr(voxel, "REMAKE", 2.0)
    assert fingerprint(3.0) == before[3.0] and fingerprint(4.0) != before[4.0]


def test_a_part_held_back_by_its_surface_is_not_made_again_for_nothing(tmp_path):
    b, rem = builder(tmp_path)
    b.build(["cube"], 3, Tolerance.NORMAL)
    note = meta(b)
    note["voxel"]["area_mm2"] = 1e9       # as if its surface were huge: at 6x it would get its 3x voxel anyway
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(note))
    assert b.fine_enough("cube", 6)
    b.build(["cube"], 6, Tolerance.NORMAL)
    assert rem.calls == 1


@pytest.mark.parametrize("how", ["fails", "no mesh"])
def test_when_blender_cannot_make_a_part_again_the_old_solid_still_serves(tmp_path, how):
    class Flaky(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            if self.calls == 1:
                self.calls += 1
                if how == "fails":
                    raise remesh.RemeshError("Blender did not finish")
                return            # Blender ran, but left nothing
            super().__call__(src, dst, voxel_mm, max_tris)

    rem = Flaky()
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=False)
    b.build(["cube"], 2, Tolerance.NORMAL)
    before = meta(b)
    r = b.build(["cube"], 6, Tolerance.NORMAL)[0]
    assert rem.calls == 2 and r.status == "ok"
    assert r.dims_mm == pytest.approx([20 * 0.4 * 6] * 3, abs=0.05)    # the 2x solid, stretched: the right size
    assert meta(b) == before and not (b.watertight_dir() / "cube.meta.next.json").exists()
    b.build(["cube"], 6, Tolerance.LOOSE)                               # tried again next time
    assert rem.calls == 3 and meta(b)["scale"] == 6


def test_blender_is_told_the_old_voxel_above_3x_only(tmp_path):
    seen = []

    def spy(src, dst, voxel_mm, max_tris):
        seen.append(json.loads((src / "coarse.json").read_text()) if (src / "coarse.json").is_file() else None)
        PassThroughRemesher()(src, dst, voxel_mm, max_tris)

    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=spy, closed=False)
    b.build(["cube"], 3, Tolerance.NORMAL)
    b.build(["cube"], 6, Tolerance.NORMAL)
    assert seen == [None, {"cube.stl": pytest.approx(0.36)}]       # 3x as ever; at 6x, the 0.36 mm it used to get


def test_a_part_blender_kept_at_the_old_voxel_is_noted_so_and_not_made_again(tmp_path):
    class Coarse(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            super().__call__(src, dst, voxel_mm, max_tris)
            if (src / "coarse.json").is_file():
                (dst / "cube.coarse").touch()      # as bl_remesh.py leaves it: the finer voxel did worse

    rem = Coarse()
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=False)
    b.build(["cube"], 2, Tolerance.NORMAL)
    r = b.build(["cube"], 6, Tolerance.NORMAL)[0]
    assert r.status == "ok" and rem.calls == 2
    vox = meta(b)["voxel"]
    assert vox["mm"] == pytest.approx(0.36) and vox["fine_mm"] == pytest.approx(0.18) and meta(b)["scale"] == 6
    b.build(["cube"], 7.5, Tolerance.NORMAL)          # it counts as made at the finer voxel: no Blender again
    assert rem.calls == 2 and b.fine_enough("cube", 6)


def test_a_part_made_again_no_closer_to_ldraw_keeps_its_old_solid(tmp_path):
    import trimesh

    class Worse(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            super().__call__(src, dst, voxel_mm, max_tris)
            if self.calls == 2:         # made again for 6x: a little off LDraw's surface
                m = trimesh.load(dst / "cube.stl")
                m.apply_scale(1.02)
                m.export(dst / "cube.stl")

    rem = Worse()
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=False)
    b.build(["cube"], 2, Tolerance.NORMAL)
    before = meta(b)
    r = b.build(["cube"], 6, Tolerance.NORMAL)[0]
    assert rem.calls == 2 and r.status == "ok" and r.solid_scale == 2
    assert r.dims_mm == pytest.approx([20 * 0.4 * 6] * 3, abs=0.05)         # the old solid, stretched: true to size
    assert meta(b) == {**before, "finer_tried": 6}
    b.build(["cube"], 7, Tolerance.NORMAL)                                 # not tried again for about this scale
    assert rem.calls == 2 and not b.fine_enough("cube", 10)


@pytest.mark.parametrize("workers", ["1", "2"])       # one part at a time, and the stream
def test_the_build_clock_counts_a_solid_made_again_for_a_bigger_scale(tmp_path, monkeypatch, workers):
    from cxscale.core.eta import BuildClock
    from cxscale.library import cutpool

    b, rem = builder(tmp_path)
    cube = (tmp_path / "ld" / "parts" / "cube.dat").read_text(encoding="latin-1")
    (tmp_path / "ld" / "parts" / "cube2.dat").write_text(cube, encoding="latin-1")
    parts = ["cube", "cube2"]
    b.build(parts, 2, Tolerance.NORMAL)
    monkeypatch.setenv("CXSCALE_WORKERS", workers)
    seen = []

    class Watching(BuildClock):
        def solids(self, ready, waiting, again=0):
            seen.append((sorted(ready), waiting, again))
            super().solids(ready, waiting, again)

    cutpool.close()
    try:
        b.build(parts, 3.5, Tolerance.LOOSE, clock=Watching(rates={}))   # stretched: fine enough
        assert seen[0] == (parts, 0, 0)
        seen.clear()
        b.build(parts, 6, Tolerance.NORMAL, clock=Watching(rates={}))    # made again, finer
        assert seen[0] == ([], 2, 2)
    finally:
        cutpool.close()


def test_blenders_memory_follows_the_voxels_over_the_surface():
    # measured at 6x: 32526, 3.2 million voxels, adaptive: 0.9 GB+; 32269, 2.6 million, a gear: 4.1 GB
    assert remesh.peak_gb(3.2e6 * 0.18 ** 2, 0.18, False) == pytest.approx(0.3 + 3.2 * 0.3)
    assert remesh.peak_gb(2.6e6 * 0.18 ** 2, 0.18, True) == pytest.approx(0.3 + 2.6 * 1.5)
