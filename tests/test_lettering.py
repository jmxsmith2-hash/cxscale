"""Lettering: a scale such as 3.24x cut into the front of a part, readable, and never through a thin wall."""

import pytest
import shapely
import trimesh

from cxscale.library import lettering


def block(length=60.0, depth=20.0, height=20.0) -> trimesh.Trimesh:
    """A solid block on the origin; its front is the face at y = 0."""
    b = trimesh.creation.box(extents=[length, depth, height])
    b.apply_translation([length / 2, depth / 2, height / 2])
    return b


def test_every_character_a_scale_needs_has_a_letter():
    for text in ("1x", "3.24x", "10x", "0123456789.x"):
        shapes = lettering.text_outline(text)
        assert shapes and all(p.is_valid and p.area > 0 for p in shapes)
    with pytest.raises(ValueError, match="no letter"):
        lettering.text_outline("3X")


def test_an_o_and_an_8_keep_their_holes():
    assert len(lettering.text_outline("0")[0].interiors) == 1
    assert len(lettering.text_outline("8")[0].interiors) == 2


def test_the_text_is_cut_into_the_front_to_the_depth_and_reads_the_right_way():
    part = block()
    cut, ok = lettering.engrave_front(part, "7", depth=0.6)
    assert ok and cut.is_watertight and cut.volume < part.volume
    # a 7: a bar across the top, and nothing at the bottom left; seen from the front, x runs to the right
    face = lettering._front_face(part)
    assert face is not None
    x0, x1, z0, z1 = face
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    h = lettering.HEIGHT_SHARE * (z1 - z0) * 6 / 7          # the glyph's height without its rounded ends
    top_bar = [cx, 0.3, cz + 0.45 * h]
    bottom_left = [cx - 0.3 * h, 0.3, cz - 0.45 * h]
    assert not cut.contains([top_bar])[0]                  # cut
    assert cut.contains([bottom_left])[0]                  # left
    assert cut.contains([[cx, 0.7, cz + 0.45 * h]])[0]     # only 0.6 mm deep


def test_a_thin_wall_is_never_cut_through():
    shell = trimesh.boolean.difference([block(), trimesh.creation.box(extents=[56, 18, 16],
                                        transform=trimesh.transformations.translation_matrix([30, 10, 10]))],
                                       engine="manifold")         # hollow, with a front wall 1 mm thick (y 0 to 1)
    cut, ok = lettering.engrave_front(shell, "8", depth=0.9)
    assert ok and cut.is_watertight
    removed = shell.volume - cut.volume
    area = sum(p.area for p in lettering.text_outline("8"))
    face = lettering._front_face(shell)
    unit = lettering.HEIGHT_SHARE * (face[3] - face[2]) / (
        shapely.union_all(lettering.text_outline("8")).bounds[3] - shapely.union_all(lettering.text_outline("8")).bounds[1])
    assert removed == pytest.approx(area * unit ** 2 * lettering.WALL_SHARE * 1.0, rel=0.05)   # 0.4 mm, not 0.9


def test_a_part_with_no_flat_front_is_left_alone():
    ball = trimesh.creation.icosphere(subdivisions=3, radius=10)
    cut, ok = lettering.engrave_front(ball, "1x")
    assert not ok and cut.volume == pytest.approx(ball.volume)
