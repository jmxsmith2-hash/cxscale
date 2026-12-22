"""The hand's wrist post, made so that it clicks into a printed arm and turns there (``minifigure.wrist``)."""

from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.core.scale import mm_per_ldu
from cxscale.library.geometry import manifold, mesh_of
from cxscale.minifigure import wrist
from cxscale.minifigure.figure import make_room


def hand(mm, post_end=13.0, extra=None):
    """A hand like LDraw's 3820: a block under the cuff (z below 0) and a post 2.5 round up z to ``post_end``."""
    post = trimesh.creation.cylinder(radius=2.5 * mm, segments=96,
                                     segment=np.array([[0, 0, -0.5], [0, 0, post_end]], float) * mm)
    block = trimesh.creation.box(bounds=np.array([(-6, -6, -12), (6, 6, 0)], float) * mm)
    made = manifold(block) + manifold(post)
    if extra is not None:
        made = made + manifold(extra)
    box = made.bounding_box()
    corner = np.array(box[:3])
    return mesh_of(made.translate(tuple(-corner))), corner


def arm(mm):
    """The arm's wrist, in the hand's frame: a block with a bore 2.5 round and 15 deep from z 0."""
    block = manifold(trimesh.creation.box(bounds=np.array([(-7, -7, 0.01), (7, 7, 20)], float) * mm))
    bore = trimesh.creation.cylinder(radius=2.5 * mm, segments=96, segment=np.array([[0, 0, -1], [0, 0, 15]], float) * mm)
    return mesh_of(block - manifold(bore))


def placed(mesh, corner):
    return manifold(mesh).translate(tuple(corner))


@pytest.mark.parametrize("scale, gap", [(3.24, 0.2), (3.24, 0.3), (6.0, 0.1), (2.0, 0.2)])
def test_the_post_gets_a_barb_a_tenth_over_the_bore_and_four_fingers(scale, gap):
    mm = mm_per_ldu(scale)
    mesh, corner = hand(mm)
    made = wrist.printable(mesh, corner, mm, gap)
    assert made is not None and made.is_watertight and made.body_count == 1
    solid = placed(made, corner)
    rings = solid.slice((wrist.BARB_AT + wrist.BARB_RISE + 0.4) * mm).to_polygons()
    over = max(float(np.hypot(*np.asarray(r).T).max()) for r in rings) - (2.5 * mm + gap)
    assert over == pytest.approx(wrist.SNAP_MM, abs=0.01)
    assert len(solid.slice(6.0 * mm).decompose()) == 4
    assert solid.bounding_box()[5] == pytest.approx(13.0 * mm, abs=1e-3)       # no longer than LDraw's
    below = manifold(trimesh.creation.box(bounds=np.array([(-30, -30, -30), (30, 30, 0)], float) * mm))
    assert (solid ^ below).volume() == pytest.approx((placed(mesh, corner) ^ below).volume(), rel=1e-4)


def test_the_arm_gets_a_groove_the_hand_turns_in_and_cannot_slide_out_of():
    mm, gap = mm_per_ldu(3.24), 0.2
    mesh, corner = hand(mm)
    post = mesh_of(placed(wrist.printable(mesh, corner, mm, gap), corner))
    socket, ok = make_room(arm(mm), post, gap)
    assert ok
    seated = manifold(post) ^ manifold(socket)
    assert seated.volume() < 1e-3                       # sits with room all around: it turns
    # pulled out, the barb meets the bore's mouth: it has to bend the fingers in to pass
    caught = max((manifold(post).translate((0, 0, -d * mm)) ^ manifold(socket)).volume()
                 for d in np.arange(0.5, 6, 0.5))
    assert caught > 0.05
    plain, ok = make_room(arm(mm), mesh_of(placed(mesh, corner)), gap)
    assert ok
    assert max((placed(mesh, corner).translate((0, 0, -d * mm)) ^ manifold(plain)).volume()
               for d in np.arange(0.5, 6, 0.5)) < 1e-3     # as LDraw draws it, it slides out


def test_another_kind_of_hand_or_a_small_one_is_left_as_it_is():
    mm = mm_per_ldu(3.24)
    assert wrist.printable(*hand(mm, post_end=18.0), mm, 0.2) is None           # a longer post
    ring = trimesh.creation.box(bounds=np.array([(3.5, -1, 4), (5, 1, 8)], float) * mm)
    assert wrist.printable(*hand(mm, extra=ring), mm, 0.2) is None               # something beside it
    assert wrist.printable(*hand(mm, post_end=1.0), mm, 0.2) is None             # no post
    small = mm_per_ldu(1.5)
    assert wrist.printable(*hand(small), small, 0.2) is None                     # fingers too thin to print
    assert wrist.barb_radius(0.4, 0.3) == wrist.POST_R + wrist.MOST_OVER


@pytest.mark.parametrize("arm_cut", [True, False])
def test_a_hand_keeps_its_barb_only_when_its_arm_was_cut_for_it(tmp_path, monkeypatch, arm_cut):
    """The barb is wider than a plain bore, so a hand whose arm could not be cut is left as LDraw draws it."""
    from types import SimpleNamespace

    from cxscale.core.tolerance import Tolerance
    from cxscale.library.build import PartResult
    from cxscale.sets import minifigures

    def built(pid, name):
        f = tmp_path / f"{pid}.stl"
        trimesh.creation.box((4, 4, 4)).export(f)
        return PartResult(pid=pid, name=name, file=str(f), corner_mm=[0, 0, 0])

    res = {"3818": built("3818", "Minifig Arm Right"), "3820": built("3820", "Minifig Hand")}
    barbed = str(tmp_path / "barbed.stl")
    monkeypatch.setattr(minifigures, "_snap_post", lambda r, *a: r.model_copy(update={"file": barbed}))

    def cut_all(cuts, results, builder, scale):
        assert [pp for pp, file, _, _ in cuts["3818"][1]] == ["3820"] and cuts["3818"][1][0][1] == barbed
        if arm_cut:
            cuts["3818"][0].parent.mkdir(parents=True, exist_ok=True)
            trimesh.creation.box((4, 4, 4)).export(cuts["3818"][0])
        return {"3818": ["3820"] if arm_cut else []}

    monkeypatch.setattr(minifigures, "_cut_all", cut_all)
    builder = SimpleNamespace(library=None, part_dir=lambda *a: tmp_path / "parts")
    out, cut_for, warnings = minifigures.cut_joints(res, builder, 3, Tolerance.NORMAL)
    if arm_cut:
        assert out["3820"].file == barbed and cut_for == {"3818": ["3820"]} and not warnings
    else:
        assert out["3820"] == res["3820"] and out["3818"] == res["3818"] and cut_for == {}
        assert len(warnings) == 2 and "3820" in warnings[1] and "clicks in" in warnings[1]


def test_a_snapped_part_is_kept_and_taken_from_the_cache_and_one_that_cannot_be_is_left_as_it_is(tmp_path):
    """``minifigures._snapped``, which the arms' pins and the hands' posts share: made once, kept with what it was cut
    for and its print, then read from the cache; a part ``make`` can't remake (None) comes back as it was."""
    import json
    from types import SimpleNamespace

    from cxscale.library.build import PartResult
    from cxscale.sets import minifigures

    src = tmp_path / "3820.stl"
    trimesh.creation.box((4, 4, 4)).export(src)
    r = PartResult(pid="3820", name="Minifig Hand", file=str(src), corner_mm=[1.0, 2.0, 3.0])
    painted = []
    builder = SimpleNamespace(_paint=lambda real, mesh, corner, scale, path: painted.append((real, list(corner), path)))
    calls = []

    def make(mesh, corner):
        calls.append(list(corner))
        return trimesh.creation.box((4, 4, 6))

    folder = tmp_path / "joints"
    first = minifigures._snapped(r, "k1", folder, builder, 3, ["arm"], make)
    again = minifigures._snapped(r, "k1", folder, builder, 3, ["arm"], make)
    assert calls == [[1.0, 2.0, 3.0]] and first == again and first.file != r.file      # made once, then kept
    assert first.volume_mm3 == pytest.approx(96.0) and Path(first.file).with_suffix(".json").is_file()
    assert json.loads(Path(first.file).with_suffix(".json").read_text()) == ["arm"] and painted[0][0] == "3820"
    assert minifigures._snapped(r, "k2", folder, builder, 3, ["arm"], lambda m, c: None) == r
    assert len(list(folder.glob("*.stl"))) == 1                                         # (nothing kept for k2)
