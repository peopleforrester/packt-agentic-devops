# ABOUTME: Checks publisher-patches/README.md against the patches beside it: one table row per patch, and
# ABOUTME: a series block for issue #65 that applies without the held prompt library and errata patch.
#
# prompt-library-and-errata.patch waits for Michael to read it (#68). A series patch that edits the
# same two files cannot be applied before it, which is how the book-print patches came to be held up
# with it (#126). These checks need no network. Applying the series to the publisher's main does, and
# publisher-patches/README.md gives the commands.
import glob
import os
import re

from conftest import REPO_ROOT

PATCH_DIR = os.path.join(REPO_ROOT, "publisher-patches")
README = os.path.join(PATCH_DIR, "README.md")
SERIES_BLOCK = re.compile(r"^```series\n(.*?)^```$", re.MULTILINE | re.DOTALL)
TABLE_ROW = re.compile(r"^\| `([^`]+\.patch)` \|", re.MULTILINE)
CHANGED_FILE = re.compile(r"^diff --git a/(\S+) b/", re.MULTILINE)
HELD_FILES = {"README.md", "prompts/prompt-library.md"}
# What the series makes untrue: the errata rows it fixes, the page 177 row's statement that the prompt
# guard's adapter does not ship, and the prompt library's note that Alertmanager runs without a claim.
FIXED_BY_THE_SERIES = re.compile(
    r"^\+(\| 80, 82, 84, 91 \||\| 230 \||\| 177 \|.*does not ship|.*Alertmanager has no PVC"
    r"|.*missing Alertmanager claim|.*no Alertmanager$).*",
    re.MULTILINE,
)


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _patches():
    return sorted(os.path.basename(path) for path in glob.glob(os.path.join(PATCH_DIR, "*.patch")))


def _series():
    blocks = SERIES_BLOCK.findall(_read(README))
    assert len(blocks) == 1, f"publisher-patches/README.md has {len(blocks)} series blocks, not one"
    return blocks[0].split()


def test_every_patch_has_one_table_row():
    assert sorted(TABLE_ROW.findall(_read(README))) == _patches()


def test_the_series_names_patches_that_exist_once_each():
    series = _series()
    assert len(series) == len(set(series)), f"the series names a patch twice: {series}"
    missing = [name for name in series if name not in _patches()]
    assert not missing, f"the series names patches that are not here: {missing}"


def test_every_book_print_patch_is_in_the_series():
    left_out = [name for name in _patches() if name.startswith("book-print-") and name not in _series()]
    assert not left_out, f"book-print patches missing from the series: {left_out}"


def test_the_series_leaves_the_held_files_alone():
    offenders = {
        name: sorted(HELD_FILES.intersection(CHANGED_FILE.findall(_read(os.path.join(PATCH_DIR, name)))))
        for name in _series()
    }
    offenders = {name: files for name, files in offenders.items() if files}
    assert not offenders, f"series patches edit files the held patch owns: {offenders}"


def test_no_patch_adds_errata_the_series_fixes():
    offenders = [
        f"{name}: {match.group(0)[:80]}"
        for name in _patches()
        for match in FIXED_BY_THE_SERIES.finditer(_read(os.path.join(PATCH_DIR, name)))
    ]
    assert not offenders, "a patch states a defect the series fixes:\n" + "\n".join(offenders)


def test_the_errata_describe_what_the_series_ships():
    """Pages 166 and 222 print what the series changed: no adapter, and a catalog path that fails (#143)."""
    errata = _read(os.path.join(PATCH_DIR, "prompt-library-and-errata.patch"))
    adapter = _read(os.path.join(PATCH_DIR, "llm-guard-adapter-ships.patch"))
    addresses = _read(os.path.join(PATCH_DIR, "golden-path-addresses.patch"))

    (row_166,) = re.findall(r"^\+\| 166 \|.*That adapter is yours to build.*$", errata, re.MULTILINE)
    manifest = "solution/platform/2-ai-plane/llm-guard/manifests/llm-guard-adapter.yaml"
    assert f"`{manifest}`" in row_166
    assert manifest in CHANGED_FILE.findall(adapter)

    (row_222,) = re.findall(r"^\+\| 222 \|.*$", errata, re.MULTILINE)
    printed, corrected = "catalogInfoPath: /catalog-info.yaml", "catalogInfoPath: catalog-info.yaml"
    assert row_222.startswith(f"+| 222 | `{printed}` | `{corrected}`")
    assert re.search(rf"^- +{re.escape(printed)}$", addresses, re.MULTILINE)
    assert re.search(rf"^\+ +{re.escape(corrected)}$", addresses, re.MULTILINE)


def test_the_errata_cover_the_skeleton_lines_the_book_prints():
    """Pages 223, 225 and 226 print skeleton lines that paste a form value in unquoted (#158)."""
    errata = _read(os.path.join(PATCH_DIR, "prompt-library-and-errata.patch"))
    quoting = _read(os.path.join(PATCH_DIR, "skeleton-quotes-form-values.patch"))

    for pages, field, printed in (
        ("223, 225, 226", "name", "name: ${{ values.name }}"),
        ("223, 225, 226", "app.kubernetes.io/name", "app.kubernetes.io/name: ${{ values.name }}"),
        ("223", "modelConfig", "modelConfig: ${{ values.modelRoute }}"),
        ("223", "systemMessage", "systemMessage: >-"),
    ):
        rows = re.findall(rf"^\+\| {pages} \| .*`{re.escape(printed)}`.*$", errata, re.MULTILINE)
        assert len(rows) == 1, f"{len(rows)} errata rows for pages {pages} quote `{printed}`"
        # A pipe inside a table cell is escaped, so the row spells the filter `\| dump`.
        correction = re.compile(rf"`{re.escape(field)}: \$\{{\{{ [^`]* \\\| dump \}}\}}`")
        assert correction.search(rows[0]), f"the row for `{printed}` gives no quoted value"
        assert re.search(rf"^- +(- )?{re.escape(field)}: ", quoting, re.MULTILINE)
        assert re.search(rf"^\+ +{re.escape(field)}: \$\{{\{{ .* \| dump \}}\}}$", quoting, re.MULTILINE)
