"""Draft parts: curves less finely rounded and no refine in Blender, in caches and build folders of their own."""

import json

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.library import rounding
from cxscale.library.build import DRAFT_SAG_LDU, PartBuilder, write_remesh_options
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}


def builder(tmp_path, draft, hires=False):
    return PartBuilder(st.Settings(draft=draft), library=make_library(tmp_path / f"ld-{draft}-{hires}"),
                       remesher=PassThroughRemesher(), hires=hires)


def test_a_draft_builder_keeps_its_own_solids_and_parts_and_cuts_curves_coarser(tmp_path):
    full, draft = builder(tmp_path, False), builder(tmp_path, True)
    assert draft.draft and not full.draft
    assert draft.watertight_dir().name == "solids-draft" and full.watertight_dir().name == "solids"
    from cxscale.core.tolerance import Tolerance
    assert draft.part_dir(2, Tolerance.NORMAL).name.endswith("-draft")
    assert not full.part_dir(2, Tolerance.NORMAL).name.endswith("-draft")
    assert draft.library.sag_ldu == DRAFT_SAG_LDU and full.library.sag_ldu is None
    assert not builder(tmp_path, True, hires=True).draft          # a hires (minifigure) build is never a draft


def test_a_draft_library_loads_parts_at_the_draft_sag(tmp_path, monkeypatch):
    lib = builder(tmp_path, True).library
    seen = []
    monkeypatch.setattr(type(lib), "_load_part_sagged", lambda self, pid, seams=True: seen.append(rounding.sag()))
    lib.load_part("cube")
    assert seen == [DRAFT_SAG_LDU] and rounding.sag() == rounding.SAG_LDU      # only while it loads


def test_blender_is_not_asked_to_refine_a_draft(tmp_path):
    staged = {"cube": {"voxel": None, "geared": False, "decimate": False}}
    for draft in (False, True):
        write_remesh_options(tmp_path, staged, st.Settings(draft=draft), 2.0)
        assert ("refine" in json.loads((tmp_path / "remesh.json").read_text())) is not draft


def test_a_draft_build_goes_to_its_own_folder_and_says_so(tmp_path):
    s = SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 2, "color": "red"}])
    full = build_set(s, 2, builder=builder(tmp_path, False), settings=st.Settings())
    draft = build_set(s, 2, builder=builder(tmp_path, True), settings=st.Settings(draft=True))
    assert draft.draft and not full.draft
    assert draft.out_dir.endswith("2x-normal-draft") and full.out_dir.endswith("2x-normal")


def test_the_window_and_the_command_line_choose_draft(capsys):
    c = TestClient(create_app())
    assert c.put("/api/settings/draft", json={"on": True}, headers=H).json() == {"draft": True}
    assert st.load().draft and c.get("/api/state").json()["setup"]["draft"] is True
    c.put("/api/settings/draft", json={"on": False}, headers=H)
    assert not st.load().draft
    with pytest.raises(SystemExit):
        cli.main(["build", "--help"])
    assert "--draft" in capsys.readouterr().out
