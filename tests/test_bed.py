"""The bed of the printer in use sets the plate size, and the 3MF's project settings describe it."""

import json
import zipfile

import trimesh

from cxscale.core import settings as st
from cxscale.outputs import bambu
from cxscale.outputs.threemf import Filament, Plate, mesh_block

RED = [Filament("red", "#C91A09")]
BIG = (350.0, 320.0, 325.0)


def project(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


def pack(path, bed=None, copies=60):
    """Write ``copies`` of one 40 x 40 mm block and say how many plates they took."""
    with Plate(path, "T", RED, bed_mm=bed) as plate:
        plate.add(mesh_block(trimesh.creation.box((40, 40, 10))), "block", 1, copies=copies)
    return len(plate.plates)


def test_a_bigger_bed_packs_more_onto_each_plate(tmp_path):
    small = pack(tmp_path / "a.3mf", (256.0, 256.0, 256.0))
    big = pack(tmp_path / "b.3mf", BIG)
    assert big < small


def test_the_3mf_project_settings_carry_the_bed(tmp_path):
    pack(tmp_path / "b.3mf", BIG, copies=2)
    cfg = project(tmp_path / "b.3mf")
    assert cfg["printable_area"] == ["0x0", "350x0", "350x320", "0x320"] and cfg["printable_height"] == "325"
    assert cfg["wrapping_exclude_area"][0] == "153x320"      # the strip on the back edge moves with the depth


def test_the_printer_in_use_is_the_default_bed(tmp_path):
    s = st.load()
    s.bed_mm = BIG
    st.save(s)
    pack(tmp_path / "a.3mf", copies=2)
    assert project(tmp_path / "a.3mf")["printable_area"][2] == "350x320" and bambu.bed_mm() == (350.0, 320.0)


def test_the_default_bed_leaves_the_saved_project_as_it_was(tmp_path):
    pack(tmp_path / "a.3mf", copies=2)
    cfg = project(tmp_path / "a.3mf")
    saved = bambu._template()["base"]
    for key in ("printable_area", "printable_height", "wrapping_exclude_area", "bed_exclude_area"):
        assert cfg[key] == saved[key], key
    assert json.loads(bambu.project_settings(["#C91A09"], bed=(256.0, 256.0, 256.0))) == \
        json.loads(bambu.project_settings(["#C91A09"]))
