"""Verify catches an unescaped output and a wrong/missing text domain, and the
auto-fix pass repairs the fixable issues.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import run_module_tests  # noqa: E402

from podpress.detect import ThemeContext  # noqa: E402
from podpress.verify import run_checks, verify  # noqa: E402

CTX = ThemeContext(theme_path="/tmp/x", theme_name="Classicco",
                   theme_type="classic", text_domain="classicco", prefix="classicco_")

# A deliberately broken render file: unescaped echo + WRONG text domain.
BROKEN = {
    "blocks/x/block.php": (
        "<?php\n"
        "$name = get_field( 'name' );\n"
        "?>\n"
        "<section>\n"
        "\t<span><?php echo $name; ?></span>\n"
        "\t<em><?php echo esc_html__( 'Label', 'wrongdomain' ); ?></em>\n"
        "</section>\n"
    ),
}

# A file with NO i18n at all (to exercise the i18n check).
NO_I18N = {
    "blocks/y/block.php": (
        "<?php\n$v = get_field( 'v' );\n?>\n<p><?php echo esc_html( $v ); ?></p>\n"
    ),
}

# A $wpdb->get_col() read with a variable interpolated straight into the SQL:
# a classic injection that must be flagged. get_col is a standard read method,
# so leaving it out of the rubric would let this slip through.
SQL_GET_COL_UNSAFE = {
    "blocks/z/data.php": (
        "<?php\n"
        "$ids = $wpdb->get_col( \"SELECT ID FROM {$wpdb->posts} "
        "WHERE post_author = $author\" );\n"
    ),
}

# The same get_col() read, but routed through $wpdb->prepare(): safe.
SQL_GET_COL_SAFE = {
    "blocks/z/data.php": (
        "<?php\n"
        "$ids = $wpdb->get_col( $wpdb->prepare( \"SELECT ID FROM {$wpdb->posts} "
        "WHERE post_author = %d\", $author ) );\n"
    ),
}


def test_catches_unescaped_output():
    checks = {c.check_id: c for c in run_checks(BROKEN, CTX)}
    assert checks["escaping"].status == "fail", checks["escaping"].line()


def test_catches_wrong_text_domain():
    checks = {c.check_id: c for c in run_checks(BROKEN, CTX)}
    assert checks["text_domain"].status == "fail", checks["text_domain"].line()


def test_catches_missing_i18n():
    checks = {c.check_id: c for c in run_checks(NO_I18N, CTX)}
    assert checks["i18n"].status == "fail", checks["i18n"].line()


def test_catches_sql_injection_in_get_col():
    checks = {c.check_id: c for c in run_checks(SQL_GET_COL_UNSAFE, CTX)}
    assert checks["sql"].status == "fail", checks["sql"].line()


def test_prepared_get_col_passes_sql_check():
    checks = {c.check_id: c for c in run_checks(SQL_GET_COL_SAFE, CTX)}
    assert checks["sql"].status == "pass", checks["sql"].line()


def test_autofix_repairs_escaping_and_domain():
    result = verify(BROKEN, CTX)  # runs checks, then the single auto-fix pass
    assert result.autofixed is True
    fixed = result.files["blocks/x/block.php"]
    # Unescaped echo is now wrapped.
    assert "echo esc_html( $name )" in fixed, fixed
    # Wrong domain is rewritten to the theme's domain.
    assert "'wrongdomain'" not in fixed, fixed
    assert "'classicco'" in fixed, fixed
    checks = {c.check_id: c for c in result.checks}
    assert checks["escaping"].status == "pass", checks["escaping"].line()
    assert checks["text_domain"].status == "pass", checks["text_domain"].line()


if __name__ == "__main__":
    raise SystemExit(run_module_tests(dict(globals())))
