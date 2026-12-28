"""Mock generation returns valid-looking, theme-matched block files, and the
SAME spec produces visibly DIFFERENT output on the two themes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import BLOCK_THEME, CLASSIC_THEME, run_module_tests  # noqa: E402

from podpress.detect import ThemeContext, detect  # noqa: E402
from podpress.generate import generate, parse_spec  # noqa: E402
from podpress.llm import MockEngine  # noqa: E402
from podpress.verify import verify  # noqa: E402

SPEC = "a testimonials block with name, role, quote and avatar"


def test_spec_parsing():
    spec = parse_spec(SPEC)
    assert spec.slug == "testimonials", spec.slug
    names = [f.name for f in spec.fields]
    assert names == ["name", "role", "quote", "avatar"], names
    types = {f.name: f.type for f in spec.fields}
    assert types["avatar"] == "image", types
    assert types["quote"] == "textarea", types


def test_multiword_field_type_inference():
    # Real specs use multi-word field names; each must still be classified by
    # its meaningful word, not fall back to a plain text field.
    spec = parse_spec(
        "a team profile block with full name, profile photo, short bio and company website"
    )
    types = {f.name: f.type for f in spec.fields}
    assert types["profile_photo"] == "image", types
    assert types["short_bio"] == "textarea", types
    assert types["company_website"] == "url", types
    assert types["full_name"] == "text", types


def test_multiword_spec_generates_and_verifies():
    ctx = detect(str(BLOCK_THEME))
    result = generate(
        "a team profile block with full name, profile photo and company website",
        ctx,
        engine=MockEngine(),
    )
    render = next(v for p, v in result.files.items() if p.endswith("render.php"))
    # The image word drives an <img> tag; the url word drives an escaped <a>.
    assert "<img" in render, render
    assert "esc_url( $company_website )" in render, render
    verified = verify(result.files, ctx)
    assert verified.passed, [c.line() for c in verified.failed_checks]


def test_block_theme_generation():
    ctx = detect(str(BLOCK_THEME))
    result = generate(SPEC, ctx, engine=MockEngine())
    paths = set(result.files)
    assert any(p.endswith("block.json") for p in paths), paths
    assert any(p.endswith("render.php") for p in paths), paths

    block_json = next(result.files[p] for p in paths if p.endswith("block.json"))
    data = json.loads(block_json)
    assert data["name"] == "blocksample/testimonials", data["name"]
    assert data["textdomain"] == "blocksample"
    assert data["title"] and data["category"]

    render = next(result.files[p] for p in paths if p.endswith("render.php"))
    assert "esc_html" in render
    assert "'blocksample'" in render
    assert "get_field(" not in render  # block theme does not use ACF


def test_classic_theme_generation():
    ctx = detect(str(CLASSIC_THEME))
    result = generate(SPEC, ctx, engine=MockEngine())
    paths = set(result.files)
    assert any(p.endswith("fields.php") for p in paths), paths
    assert any(p.endswith("block.php") for p in paths), paths
    assert not any(p.endswith("block.json") for p in paths), "classic theme must not emit block.json"

    fields = next(result.files[p] for p in paths if p.endswith("fields.php"))
    assert "acf_add_local_field_group" in fields
    assert "classicco_register_testimonials_block" in fields
    assert "'classicco'" in fields

    block = next(result.files[p] for p in paths if p.endswith("block.php"))
    assert "get_field(" in block
    assert "esc_html" in block


def test_same_spec_differs_across_themes():
    block_ctx = detect(str(BLOCK_THEME))
    classic_ctx = detect(str(CLASSIC_THEME))
    block_out = generate(SPEC, block_ctx, engine=MockEngine())
    classic_out = generate(SPEC, classic_ctx, engine=MockEngine())

    block_paths = {p.split("/")[-1] for p in block_out.files}
    classic_paths = {p.split("/")[-1] for p in classic_out.files}
    assert block_paths != classic_paths, (block_paths, classic_paths)

    block_blob = "\n".join(block_out.files.values())
    classic_blob = "\n".join(classic_out.files.values())
    assert "blocksample" in block_blob and "blocksample" not in classic_blob
    assert "classicco" in classic_blob and "classicco" not in block_blob


def test_render_uses_null_coalesce_on_modern_floor():
    # The block sample declares "Requires PHP: 7.4", so 7.0+ syntax is allowed.
    ctx = detect(str(BLOCK_THEME))
    result = generate(SPEC, ctx, engine=MockEngine())
    render = next(v for p, v in result.files.items() if p.endswith("render.php"))
    assert "$avatar['alt'] ?? ''" in render, render
    assert "isset( $avatar['alt'] )" not in render, render
    # The choice is recorded honestly, naming the floor it keyed off.
    assert any("null-coalescing" in n and "7.4" in n for n in result.adaptation_notes), \
        result.adaptation_notes


def test_render_falls_back_to_isset_on_legacy_floor():
    # A theme pinned to PHP 5.6 must NOT receive the 7.0 null-coalescing operator.
    ctx = ThemeContext(
        theme_path=".", theme_name="Legacy", theme_type="classic",
        text_domain="legacy", prefix="legacy_", min_php="5.6",
    )
    result = generate(SPEC, ctx, engine=MockEngine())
    block = next(v for p, v in result.files.items() if p.endswith("block.php"))
    assert "isset( $avatar['alt'] )" in block, block
    assert "?? ''" not in block, block
    assert any("predates 7.0" in n for n in result.adaptation_notes), result.adaptation_notes


def test_php_floor_note_omitted_without_an_image_field():
    # The note is only meaningful when an <img> is actually rendered.
    ctx = detect(str(BLOCK_THEME))
    result = generate("a notice block with message", ctx, engine=MockEngine())
    assert not any("null-coalescing" in n for n in result.adaptation_notes), \
        result.adaptation_notes


def test_generated_output_passes_verification():
    for theme in (BLOCK_THEME, CLASSIC_THEME):
        ctx = detect(str(theme))
        result = generate(SPEC, ctx, engine=MockEngine())
        verified = verify(result.files, ctx)
        assert verified.passed, [c.line() for c in verified.failed_checks]
        assert not verified.autofixed, "clean generation should need no auto-fix"


if __name__ == "__main__":
    raise SystemExit(run_module_tests(dict(globals())))
