"""Stage 2: Detect.

Parse an existing WordPress theme and infer its conventions into a ThemeContext.
This runs with the standard library only and degrades gracefully on a sparse
theme (missing files simply yield empty / unknown fields rather than errors).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class ThemeContext:
    """Everything the generator needs to match a theme.

    Populated by `detect()`. Printed by `python -m podpress detect`.
    """

    theme_path: str
    theme_name: str = "Unknown Theme"
    theme_type: str = "classic"  # "block" (FSE, has theme.json) or "classic"
    text_domain: str = "textdomain"
    text_domain_source: str = "default"  # "style.css header" | "php i18n calls" | "default"
    prefix: str = "theme_"
    has_theme_json: bool = False
    color_tokens: list = field(default_factory=list)
    spacing_tokens: list = field(default_factory=list)
    font_families: list = field(default_factory=list)
    uses_acf: bool = False
    build_tooling: str = "none"  # "@wordpress/scripts" or "none"
    coding_standard: str = "unknown"  # "phpcs.xml" or "unknown"
    min_php: str = "unknown"  # style.css "Requires PHP", e.g. "7.4"
    min_wp: str = "unknown"   # style.css "Requires at least", e.g. "6.4"

    # ---- convenience helpers used by generate/approve -------------------------

    def supports_php(self, version: str) -> Optional[bool]:
        """Whether the theme's declared PHP floor is at least `version`.

        A code-generating agent must not emit syntax newer than the theme
        supports: before using, say, PHP 8.0 features (match, named args,
        nullsafe, union types) it should check ``ctx.supports_php("8.0")``.

        Returns True when the theme's "Requires PHP" floor is >= `version`,
        False when it is lower, and None when the theme declares no floor
        (so the caller can decide how conservative to be).
        """
        floor = _version_tuple(self.min_php)
        if floor is None:
            return None
        target = _version_tuple(version)
        if target is None:
            return None
        return floor >= target

    def php_syntax_allowed(self, version: str, *, default: bool = True) -> bool:
        """Concrete yes/no on whether generated code may use syntax from `version`.

        Where :meth:`supports_php` returns ``None`` for a theme that declares no
        floor, a code generator still has to emit one spelling or the other.
        This wraps that decision: when the floor is declared it is honored,
        and when it is undeclared ``default`` decides. Callers pass
        ``default=False`` to stay maximally conservative, or ``default=True``
        for syntax so widely supported that it is safe on any maintained theme.
        """
        decided = self.supports_php(version)
        return default if decided is None else decided

    def primary_color(self) -> Optional[str]:
        """Return the most likely primary color slug, if any token was found."""
        if not self.color_tokens:
            return None
        for preferred in ("primary", "accent", "contrast"):
            if preferred in self.color_tokens:
                return preferred
        return self.color_tokens[0]

    def primary_spacing(self) -> Optional[str]:
        return self.spacing_tokens[0] if self.spacing_tokens else None

    def primary_font(self) -> Optional[str]:
        return self.font_families[0] if self.font_families else None

    def summary_lines(self) -> list:
        """Human-readable lines for the detect command and the approval screen."""
        return [
            f"Theme name      : {self.theme_name}",
            f"Theme type      : {self.theme_type}",
            f"Text domain     : {self.text_domain}",
            f"Text domain src : {self.text_domain_source}",
            f"Function prefix : {self.prefix}",
            f"theme.json      : {'yes' if self.has_theme_json else 'no'}",
            f"Color tokens    : {', '.join(self.color_tokens) or '(none)'}",
            f"Spacing tokens  : {', '.join(self.spacing_tokens) or '(none)'}",
            f"Font families   : {', '.join(self.font_families) or '(none)'}",
            f"Uses ACF        : {'yes' if self.uses_acf else 'no'}",
            f"Build tooling   : {self.build_tooling}",
            f"Coding standard : {self.coding_standard}",
            f"Requires PHP    : {self.min_php}",
            f"Requires WP     : {self.min_wp}",
        ]


# --------------------------------------------------------------------------- #
# Low-level readers. Each is defensive: a missing file returns a neutral value.
# --------------------------------------------------------------------------- #

def _version_tuple(value: str) -> Optional[tuple]:
    """Parse a version-ish string ("7.4", "8", "8.1.3") into a comparable tuple.

    Returns None for empty / "unknown" / non-numeric input so callers can treat
    an undeclared floor distinctly from a real one. Trailing noise such as
    "8.0+" or "7.4 or higher" is tolerated: only the leading numeric run counts.
    """
    if not value:
        return None
    m = re.match(r"\s*(\d+(?:\.\d+)*)", value)
    if not m:
        return None
    return tuple(int(part) for part in m.group(1).split("."))


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeError):
        return ""


def _parse_style_header(theme_dir: Path) -> dict:
    """Read the WordPress style.css header block (Theme Name, Text Domain, ...)."""
    header: dict = {}
    text = _read_text(theme_dir / "style.css")
    if not text:
        return header
    # The header lives in the first comment block.
    comment = text.split("*/", 1)[0]
    for line in comment.splitlines():
        m = re.match(r"\s*\*?\s*([A-Za-z ]+):\s*(.+?)\s*$", line)
        if m:
            key = m.group(1).strip().lower()
            header[key] = m.group(2).strip()
    return header


def _parse_theme_json(theme_dir: Path) -> Optional[dict]:
    path = theme_dir / "theme.json"
    if not path.exists():
        return None
    try:
        return json.loads(_read_text(path))
    except (ValueError, OSError):
        return None


def _tokens_from_theme_json(data: dict) -> tuple:
    """Pull color/spacing/font preset slugs out of a theme.json v2 settings block."""
    colors: list = []
    spacing: list = []
    fonts: list = []
    settings = data.get("settings", {}) if isinstance(data, dict) else {}

    palette = settings.get("color", {}).get("palette", [])
    for item in palette:
        slug = item.get("slug")
        if slug:
            colors.append(slug)

    spacing_sizes = settings.get("spacing", {}).get("spacingSizes", [])
    for item in spacing_sizes:
        slug = item.get("slug")
        if slug:
            spacing.append(str(slug))

    font_families = settings.get("typography", {}).get("fontFamilies", [])
    for item in font_families:
        slug = item.get("slug")
        if slug:
            fonts.append(slug)

    return colors, spacing, fonts


def _php_files(theme_dir: Path) -> list:
    return sorted(theme_dir.rglob("*.php"))


def _detect_prefix(theme_dir: Path, fallback: str) -> str:
    """Infer the project's function-name prefix by frequency.

    We scan `function <name>_...(` declarations and take the most common leading
    token followed by an underscore. This is how a human skims an unfamiliar
    theme for its naming convention.
    """
    counts: dict = {}
    pattern = re.compile(r"function\s+([a-z0-9]+)_[a-z0-9_]+\s*\(", re.IGNORECASE)
    for php in _php_files(theme_dir):
        for match in pattern.findall(_read_text(php)):
            token = match.lower()
            # Ignore generic WordPress-ish tokens that are not project prefixes.
            if token in {"wp", "the", "get", "is", "add", "register", "my"}:
                continue
            counts[token] = counts.get(token, 0) + 1
    if not counts:
        return fallback
    best = max(counts.items(), key=lambda kv: kv[1])[0]
    return f"{best}_"


def _detect_acf(theme_dir: Path) -> bool:
    needles = ("acf_add_local_field_group", "register_field_group",
               "acf_register_block_type", "get_field(")
    for php in _php_files(theme_dir):
        text = _read_text(php)
        if any(n in text for n in needles):
            return True
    return False


# WordPress i18n gettext-family functions. In every one of these the text
# domain is the LAST string-literal argument (the translatable text, and any
# context / plural forms, come first). We use that fact to read the domain back
# out of real calls without parsing PHP.
_I18N_FUNCS = (
    "esc_html__", "esc_html_e", "esc_html_x",
    "esc_attr__", "esc_attr_e", "esc_attr_x",
    "_nx_noop", "_n_noop", "_ex", "_nx", "_n", "_x", "_e", "__",
)
# An explicit textdomain registration (load_theme_textdomain / the child-theme,
# plugin and mu-plugin variants). Its first argument is the authoritative domain.
_LOAD_TEXTDOMAIN_RE = re.compile(
    r"load_(?:theme|child_theme|(?:mu)?plugin)_textdomain\s*\(\s*['\"]([A-Za-z0-9_\-]+)['\"]"
)
# A gettext-family call and its argument list (single call, no nested parens).
_I18N_CALL_RE = re.compile(
    r"\b(?:" + "|".join(_I18N_FUNCS) + r")\s*\(([^()]*)\)"
)
_PHP_STRING_LITERAL_RE = re.compile(r"""['"]([^'"]*)['"]""")
_DOMAIN_SLUG_RE = re.compile(r"[A-Za-z0-9_\-]+")


def _detect_text_domain_from_php(theme_dir: Path) -> Optional[str]:
    """Infer a theme's text domain from its PHP, for a theme whose style.css
    header does not declare one.

    This is exactly how a human reads an unfamiliar codebase: an explicit
    ``load_theme_textdomain( 'my-domain', ... )`` registration is authoritative,
    so it wins outright. Failing that, we take the most common domain passed as
    the trailing argument to real i18n calls (``__()``, ``esc_html__()``,
    ``_x()``, ``_n()``, ...). Returns None when nothing usable is found, so the
    caller keeps the neutral default rather than guessing.
    """
    load_counts: dict = {}
    gettext_counts: dict = {}
    for php in _php_files(theme_dir):
        text = _read_text(php)
        for domain in _LOAD_TEXTDOMAIN_RE.findall(text):
            load_counts[domain] = load_counts.get(domain, 0) + 1
        for args in _I18N_CALL_RE.findall(text):
            literals = _PHP_STRING_LITERAL_RE.findall(args)
            # A real translatable call has at least the text plus the domain; a
            # domain-less __( 'x' ) is skipped so it can't be mistaken for one.
            if len(literals) < 2:
                continue
            domain = literals[-1].strip()
            if _DOMAIN_SLUG_RE.fullmatch(domain):
                gettext_counts[domain] = gettext_counts.get(domain, 0) + 1
    if load_counts:
        return max(load_counts.items(), key=lambda kv: kv[1])[0]
    if gettext_counts:
        return max(gettext_counts.items(), key=lambda kv: kv[1])[0]
    return None


def _detect_build_tooling(theme_dir: Path) -> str:
    pkg = theme_dir / "package.json"
    if pkg.exists():
        text = _read_text(pkg)
        if "@wordpress/scripts" in text:
            return "@wordpress/scripts"
        return "npm (custom)"
    return "none"


def _detect_coding_standard(theme_dir: Path) -> str:
    for name in ("phpcs.xml", "phpcs.xml.dist", ".phpcs.xml"):
        if (theme_dir / name).exists():
            return name
    return "unknown"


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def detect(theme_path: str) -> ThemeContext:
    """Inspect a theme directory and return a populated ThemeContext."""
    theme_dir = Path(theme_path).expanduser().resolve()
    if not theme_dir.is_dir():
        raise FileNotFoundError(f"Theme path is not a directory: {theme_dir}")

    ctx = ThemeContext(theme_path=str(theme_dir), theme_name=theme_dir.name)

    header = _parse_style_header(theme_dir)
    if header.get("theme name"):
        ctx.theme_name = header["theme name"]
    if header.get("text domain"):
        ctx.text_domain = header["text domain"]
        ctx.text_domain_source = "style.css header"
    else:
        # No "Text Domain:" header (common in child themes and quick builds):
        # read the real domain back out of the theme's own i18n calls.
        inferred = _detect_text_domain_from_php(theme_dir)
        if inferred:
            ctx.text_domain = inferred
            ctx.text_domain_source = "php i18n calls"
    if header.get("requires php"):
        ctx.min_php = header["requires php"]
    if header.get("requires at least"):
        ctx.min_wp = header["requires at least"]

    theme_json = _parse_theme_json(theme_dir)
    if theme_json is not None:
        ctx.has_theme_json = True
        ctx.theme_type = "block"
        colors, spacing, fonts = _tokens_from_theme_json(theme_json)
        ctx.color_tokens = colors
        ctx.spacing_tokens = spacing
        ctx.font_families = fonts
    else:
        ctx.theme_type = "classic"

    # Fall back to a text-domain-derived prefix if the scan finds nothing.
    prefix_fallback = f"{re.sub(r'[^a-z0-9]', '', ctx.text_domain.lower()) or 'theme'}_"
    ctx.prefix = _detect_prefix(theme_dir, prefix_fallback)

    ctx.uses_acf = _detect_acf(theme_dir)
    ctx.build_tooling = _detect_build_tooling(theme_dir)
    ctx.coding_standard = _detect_coding_standard(theme_dir)

    return ctx
