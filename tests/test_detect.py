"""Detection picks up the right, DIFFERENT conventions from both sample themes."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import BLOCK_THEME, CLASSIC_THEME, run_module_tests  # noqa: E402

from podpress.detect import ThemeContext, detect  # noqa: E402


def test_block_theme_is_block_with_tokens():
    ctx = detect(str(BLOCK_THEME))
    assert ctx.theme_type == "block", ctx.theme_type
    assert ctx.has_theme_json is True
    assert ctx.text_domain == "blocksample", ctx.text_domain
    assert ctx.prefix == "blocksample_", ctx.prefix
    assert "primary" in ctx.color_tokens, ctx.color_tokens
    assert ctx.spacing_tokens, "expected spacing tokens"
    assert "body" in ctx.font_families, ctx.font_families
    assert ctx.build_tooling == "@wordpress/scripts", ctx.build_tooling


def test_classic_theme_is_classic_with_acf():
    ctx = detect(str(CLASSIC_THEME))
    assert ctx.theme_type == "classic", ctx.theme_type
    assert ctx.has_theme_json is False
    assert ctx.text_domain == "classicco", ctx.text_domain
    assert ctx.prefix == "classicco_", ctx.prefix
    assert ctx.uses_acf is True
    assert ctx.color_tokens == [], ctx.color_tokens
    assert ctx.coding_standard == "phpcs.xml", ctx.coding_standard


def test_detects_php_and_wp_floor_from_header():
    block = detect(str(BLOCK_THEME))
    classic = detect(str(CLASSIC_THEME))
    # Both sample themes declare these in their style.css header.
    assert block.min_php == "7.4", block.min_php
    assert block.min_wp == "6.4", block.min_wp
    assert classic.min_php == "7.4", classic.min_php
    assert classic.min_wp == "6.0", classic.min_wp
    # The floor is surfaced on the detect/approval summary.
    summary = "\n".join(block.summary_lines())
    assert "Requires PHP    : 7.4" in summary, summary


def test_supports_php_gates_on_declared_floor():
    ctx = ThemeContext(theme_path=".", min_php="7.4")
    # A 7.4 floor is safe for <=7.4 syntax but not for 8.0+ features.
    assert ctx.supports_php("7.4") is True
    assert ctx.supports_php("7.0") is True
    assert ctx.supports_php("8.0") is False
    assert ctx.supports_php("8.1") is False


def test_supports_php_handles_missing_and_noisy_floors():
    # No declared floor -> None (caller decides how conservative to be).
    assert ThemeContext(theme_path=".").supports_php("8.0") is None
    assert ThemeContext(theme_path=".", min_php="unknown").supports_php("8.0") is None
    # Trailing noise and bare major versions still compare numerically.
    assert ThemeContext(theme_path=".", min_php="8.0+").supports_php("8.0") is True
    assert ThemeContext(theme_path=".", min_php="8").supports_php("7.4") is True
    assert ThemeContext(theme_path=".", min_php="7.4").supports_php("bogus") is None


def test_php_syntax_allowed_decides_with_a_default():
    # Unlike supports_php(), this always returns a concrete bool so the
    # generator can commit to one spelling of the output.
    declared = ThemeContext(theme_path=".", min_php="7.4")
    assert declared.php_syntax_allowed("7.0") is True
    assert declared.php_syntax_allowed("8.0") is False
    # With no declared floor the caller's default decides, both ways.
    undeclared = ThemeContext(theme_path=".")
    assert undeclared.php_syntax_allowed("7.0", default=True) is True
    assert undeclared.php_syntax_allowed("8.0", default=False) is False


def test_contexts_are_different():
    block = detect(str(BLOCK_THEME))
    classic = detect(str(CLASSIC_THEME))
    assert block.theme_type != classic.theme_type
    assert block.text_domain != classic.text_domain
    assert block.prefix != classic.prefix
    assert block.has_theme_json != classic.has_theme_json


if __name__ == "__main__":
    raise SystemExit(run_module_tests(dict(globals())))
