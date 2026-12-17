"""Making a part's solid afresh (``cxscale part ID --again``), and finding the big parts' solids Blender made before
its step was last improved (``cxscale solids``)."""
import json

import pytest

from cxscale import cli
from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import REMESHED, PartBuilder
from cxscale.library.geometry import stl_longest

from .helpers import PassThroughRemesher, make_library


def builder(tmp_path, across=700, remesher=None):
    rem = remesher or PassThroughRemesher()
    st = Settings(max_voxels_across=across)
    return PartBuilder(st, library=make_library(tmp_path / "ld"), remesher=rem, closed=False), rem


def meta(b, pid="cube"):
    return json.loads((b.watertight_dir() / f"{pid}.meta.json").read_text())


def run_cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_a_solid_blender_makes_is_noted_with_its_step(tmp_path):
    b, _ = builder(tmp_path)
    b.make_solids(["cube"], 2)
    assert meta(b)["made"] == REMESHED and "unsnapped" not in meta(b)


def test_a_solid_blender_made_without_the_snap_is_noted_so(tmp_path):
    class Unsnapped(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            super().__call__(src, dst, voxel_mm, max_tris)
            (dst / "cube.unsnapped").touch()        # as bl_remesh.py leaves it

    b, _ = builder(tmp_path, remesher=Unsnapped())
    b.make_solids(["cube"], 2)
    assert meta(b)["unsnapped"] is True and meta(b)["made"] == REMESHED


def test_forget_drops_the_solid_and_its_parts_at_every_scale_and_nothing_else(tmp_path):
    b, rem = builder(tmp_path)
    b.build(["cube"], 2, Tolerance.NORMAL)
    b.build(["cube"], 3, Tolerance.LOOSE)
    wt = b.watertight_dir()
    other = [wt / "cube.1.stl", wt / "cubes.stl", b.part_dir(2, Tolerance.NORMAL) / "cube.1.json"]
    for f in other:                                  # another part's, whose id begins the same way
        f.write_text("x")
    assert b.forget("cube") >= 6
    assert not list(wt.glob("cube.*.json")) and not (wt / "cube.stl").is_file()
    assert not b.is_cached("cube", 2, Tolerance.NORMAL) and not b.is_cached("cube", 3, Tolerance.LOOSE)
    assert all(f.is_file() for f in other)
    assert b.build(["cube"], 2, Tolerance.NORMAL)[0].status == "ok" and rem.calls == 2


def test_only_big_parts_made_before_the_step_are_stale(tmp_path):
    b, _ = builder(tmp_path)
    b.make_solids(["cube"], 2)                       # 16 mm at 2x: the usual voxel, not big
    note = meta(b)
    note.pop("made")
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(note))
    assert b.stale() == []
    small = Settings(max_voxels_across=100)          # 16 mm / 100 = 0.16 mm, coarser than 0.12: big
    big = PartBuilder(small, library=b.library, remesher=b.remesher, closed=False)
    note["voxel"]["longest_mm"], note["voxel"]["mm"] = 16.0, 0.16
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(note))
    assert big.stale() == [("cube", 2.0)]
    note["made"] = REMESHED                          # made since: not stale
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(note))
    assert big.stale() == []


def test_a_note_from_before_voxels_were_noted_is_sized_from_its_solid_once(tmp_path, monkeypatch):
    b, _ = builder(tmp_path, across=100)
    b.make_solids(["cube"], 2)
    wt = b.watertight_dir()
    note = {k: v for k, v in meta(b).items() if k not in ("voxel", "made")}
    (wt / "cube.meta.json").write_text(json.dumps(note))
    assert stl_longest(wt / "cube.stl") == pytest.approx(16, abs=0.2)
    assert b.stale() == [("cube", 2.0)] and meta(b)["longest_mm"] == pytest.approx(16, abs=0.2)
    monkeypatch.setattr("cxscale.library.build.stl_longest", lambda p: 1 / 0)
    assert b.stale() == [("cube", 2.0)]              # read from the note now


def test_stl_longest_reads_an_ascii_stl_too(tmp_path):
    import trimesh

    m = trimesh.creation.box((3, 5, 7))
    m.export(tmp_path / "a.stl", file_type="stl_ascii")
    assert stl_longest(tmp_path / "a.stl") == pytest.approx(7)


@pytest.fixture
def cli_builder(monkeypatch, tmp_path):
    rem = PassThroughRemesher()
    real, library = PartBuilder, make_library(tmp_path / "ldraw")
    monkeypatch.setattr("cxscale.library.build.PartBuilder", lambda settings=None: real(
        Settings(max_voxels_across=100), library=library, remesher=rem, closed=False))
    return rem


def test_part_again_makes_the_solid_afresh(capsys, cli_builder):
    assert run_cli(capsys, "part", "cube")[0] == 0
    assert run_cli(capsys, "part", "cube")[0] == 0 and cli_builder.calls == 1
    assert run_cli(capsys, "part", "cube", "--again")[0] == 0 and cli_builder.calls == 2


def test_solids_lists_the_stale_and_again_makes_them_afresh(capsys, cli_builder):
    from cxscale.library.build import PartBuilder as made

    run_cli(capsys, "part", "cube")
    b = made()
    note = meta(b)
    note.pop("made")
    (b.watertight_dir() / "cube.meta.json").write_text(json.dumps(note))
    code, out = run_cli(capsys, "solids")
    assert code == 0 and out.startswith("1 big part with a solid made before") and "cube  (made at 2x)" in out
    code, out = run_cli(capsys, "solids", "--again", "--json")
    assert code == 0 and json.loads(out.strip().splitlines()[-1] if not out.startswith("{") else out) == {
        "made": ["cube"], "failed": []}
    assert cli_builder.calls == 2 and meta(b)["made"] == REMESHED
    code, out = run_cli(capsys, "solids", "--json")
    assert code == 0 and json.loads(out) == {"stale": []}


def test_a_cached_part_has_its_name_as_ldraw_has_it_now(tmp_path):
    """A part cut when LDraw called it something else (or before a moved part's name was followed) isn't
    stuck with that name: the cache keeps the cut, the name is read again."""
    b, _ = builder(tmp_path)
    first = b.build(["cube"], 2, Tolerance.NORMAL)[0]
    assert first.name == "Test Cube"
    kept = b.part_dir(2, Tolerance.NORMAL, None) / "cube.json"
    kept.write_text(kept.read_text(encoding="utf-8").replace("Test Cube", "Moved to cube2"), encoding="utf-8")
    again = b.build(["cube"], 2, Tolerance.NORMAL)[0]
    assert again.cached and again.name == "Test Cube"
