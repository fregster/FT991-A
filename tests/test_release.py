import io
import json
import zipfile
from collections.abc import Mapping

import pytest

from builders import make_dat, patch_set_toml
from ft991a import known_files, release
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import L2_START
from ft991a.errors import Ft991aError, PatchError, PatchSetError
from ft991a.known_files import Kind, KnownFile, Origin
from ft991a.patchset import PatchSet
from ft991a.release import Product, ReleaseError

BASE = make_dat(L2_START, [(L2_START, bytes(range(64)))])
BASE_SHA = known_files.sha256(BASE)
SET_PATH = "patches/demo/demo.toml"
SET = patch_set_toml(
    base=BASE_SHA,
    name="demo",
    regions=[(L2_START, 64)],
    entries=[(L2_START + 4, "04050607", "deadbeef")],
)
OTHER_PATH = "patches/demo/other.toml"
OTHER = patch_set_toml(
    base="b" * 64, name="other", regions=[(L2_START, 64)], entries=[(L2_START + 8, "08", "09")]
)
MAIN_SET_PATH = "patches/demo/main.toml"
MAIN_SET = patch_set_toml(base=BASE_SHA, target="main", name="main-set")
SHA = "a" * 64

PRODUCT = f"""
[[product]]
name = "demo"
version = "1.2.3"
description = "A demo product."
target = "dsp"
patch_sets = ["{SET_PATH}"]
output_sha256 = "{SHA}"
bench = ["demo-proc"]
requires = []
"""


def pin(monkeypatch: pytest.MonkeyPatch) -> None:
    known = KnownFile(
        BASE_SHA,
        Kind.DSP,
        Origin.YAESU,
        "AH067_TEST.dat",
        "V9",
        "synthetic",
        provenance_verified=True,
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {BASE_SHA: known})


def product(**changes: object) -> Product:
    fields: dict[str, object] = {
        "name": "demo",
        "version": "1.0.0",
        "description": "d",
        "target": Kind.DSP,
        "patch_sets": (SET_PATH,),
        "output_sha256": SHA,
        "bench": ("demo-proc",),
        "requires": (),
    }
    fields.update(changes)
    return Product(**fields)  # type: ignore[arg-type]


FILES: dict[str, bytes] = {
    SET_PATH: SET,
    OTHER_PATH: OTHER,
    MAIN_SET_PATH: MAIN_SET,
    "patches/demo/bad.toml": b"not = [valid",
    "docs/bench/demo-proc.md": b"# Bench procedure",
}


def reader(files: Mapping[str, bytes] = FILES) -> "release.Reader":
    return files.get


PASS_LOG = {"demo-proc-2026-12-24.md": "## Outcome\n\nResult:                   PASS\n"}


# --------------------------------------------------------------------------- load_products


def test_loads_a_product() -> None:
    (loaded,) = release.load_products(f"format = 1\n{PRODUCT}")
    assert loaded == Product(
        name="demo",
        version="1.2.3",
        description="A demo product.",
        target=Kind.DSP,
        patch_sets=(SET_PATH,),
        output_sha256=SHA,
        bench=("demo-proc",),
        requires=(),
    )


@pytest.mark.parametrize("target", [Kind.MAIN, Kind.DSP, Kind.DISPLAY])
def test_every_buildable_target_is_accepted(target: Kind) -> None:
    text = f"format = 1\n{PRODUCT}".replace('target = "dsp"', f'target = "{target.value}"')
    assert release.load_products(text)[0].target is target


def test_bench_and_requires_default_to_empty() -> None:
    text = f"format = 1\n{PRODUCT}".replace('bench = ["demo-proc"]\n', "").replace(
        "requires = []\n", ""
    )
    loaded = release.load_products(text)[0]
    assert loaded.bench == ()
    assert loaded.requires == ()


def test_an_empty_list_has_no_products() -> None:
    assert release.load_products("format = 1\n") == ()


def test_requires_a_listed_product() -> None:
    second = PRODUCT.replace('name = "demo"', 'name = "pair"').replace(
        "requires = []", 'requires = ["demo"]'
    )
    loaded = release.load_products(f"format = 1\n{PRODUCT}{second}")
    assert loaded[1].requires == ("demo",)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = [", "not valid TOML"),
        ("format = 2", "expected format = 1"),
        (f"{PRODUCT}", "expected format = 1"),
        ('format = 1\nextra = "x"', "expected format = 1"),
        (f"format = 1\n{PRODUCT}{PRODUCT}", "a name is listed twice"),
        (
            f"format = 1\n{PRODUCT}".replace("requires = []", 'requires = ["ghost"]'),
            "product demo: requires unknown products ['ghost']",
        ),
        ("format = 1\nproduct = [1]", "product 1: must be a table"),
        (
            f"format = 1\n{PRODUCT}".replace("requires = []", "colour = 1"),
            "unknown keys ['colour']",
        ),
        (f"format = 1\n{PRODUCT}".replace('name = "demo"', 'name = ""'), "name must be non-empty"),
        (f"format = 1\n{PRODUCT}".replace('name = "demo"', "name = 3"), "name must be non-empty"),
        (f"format = 1\n{PRODUCT}".replace('name = "demo"', 'name = "Demo"'), "lower-case"),
        (f"format = 1\n{PRODUCT}".replace('name = "demo"', 'name = "1demo"'), "lower-case"),
        (
            f"format = 1\n{PRODUCT}".replace('"1.2.3"', '"1.2"'),
            "product demo: version '1.2' is not",
        ),
        (f"format = 1\n{PRODUCT}".replace('"1.2.3"', '"01.2.3"'), "is not MAJOR.MINOR.PATCH"),
        (f"format = 1\n{PRODUCT}".replace('"1.2.3"', '"1.2.3x"'), "is not MAJOR.MINOR.PATCH"),
        (f"format = 1\n{PRODUCT}".replace('"dsp"', '"updater"'), "target 'updater' is not one of"),
        (f"format = 1\n{PRODUCT}".replace(SHA, "A" * 64), "64 lower-case hex digits"),
        (f"format = 1\n{PRODUCT}".replace(SHA, "a" * 63), "64 lower-case hex digits"),
        (f"format = 1\n{PRODUCT}".replace(SHA, "a" * 65), "64 lower-case hex digits"),
        (f"format = 1\n{PRODUCT}".replace(f'["{SET_PATH}"]', "[]"), "at least one patch set"),
        (f"format = 1\n{PRODUCT}".replace(f'["{SET_PATH}"]', '"x.toml"'), "must be a list of text"),
        (f"format = 1\n{PRODUCT}".replace(f'["{SET_PATH}"]', "[1]"), "must be a list of text"),
        (
            f"format = 1\n{PRODUCT}".replace(f'["{SET_PATH}"]', f'["{SET_PATH}", "{SET_PATH}"]'),
            "patch_sets lists an entry twice",
        ),
        (f"format = 1\n{PRODUCT}".replace('"description = ', ""), ""),
        (
            f"format = 1\n{PRODUCT}".replace('description = "A demo product."', ""),
            "description must be non-empty",
        ),
        (
            f"format = 1\n{PRODUCT}".replace('bench = ["demo-proc"]', 'bench = ["../x"]'),
            "bench entry '../x' is not an id",
        ),
        (
            f"format = 1\n{PRODUCT}".replace("requires = []", 'requires = ["X"]'),
            "requires entry 'X' is not an id",
        ),
    ],
)
def test_refuses_malformed_product_lists(text: str, message: str) -> None:
    if not message:
        release.load_products(text)  # an unchanged text still loads
        return
    with pytest.raises(ReleaseError, match=message.replace("[", r"\[").replace("]", r"\]")):
        release.load_products(text)


@pytest.mark.parametrize(
    "path",
    [
        "/abs/x.toml",
        "../x.toml",
        "patches/../x.toml",
        "patches/x.json",
        "patches//x.toml",
        "./x.toml",
    ],
)
def test_refuses_patch_set_paths_that_are_not_plain(path: str) -> None:
    text = f"format = 1\n{PRODUCT}".replace(SET_PATH, path)
    with pytest.raises(ReleaseError, match=r"must be a plain relative path to a \.toml file"):
        release.load_products(text)


# --------------------------------------------------------------------------- select


def test_select_keeps_list_order_and_defaults_to_all() -> None:
    one, two = product(name="one"), product(name="two")
    assert release.select([one, two], []) == (one, two)
    assert release.select([one, two], ["two", "one"]) == (one, two)
    assert release.select([one, two], ["two"]) == (two,)
    with pytest.raises(ReleaseError, match=r"no such products: \['zz'\]"):
        release.select([one, two], ["zz", "one"])


# --------------------------------------------------------------------------- problems


def test_a_product_with_a_passing_log_has_no_problems() -> None:
    assert release.problems([product()], reader(), PASS_LOG) == []


@pytest.mark.parametrize(
    "name",
    ["demo-proc-2026-12-24.md", "demo-proc-2026-12-24-2.md", "demo-proc-2026-12-24-13.md"],
)
def test_log_file_names_that_count(name: str) -> None:
    assert release.problems([product()], reader(), {name: "Result: PASS"}) == []


@pytest.mark.parametrize(
    ("logs", "why"),
    [
        ({}, "no log"),
        ({"demo-proc-2026-12-24.md": "Result:                   FAIL\n"}, "failed"),
        ({"demo-proc-2026-12-24.md": "Result: PASS / FAIL / STOPPED"}, "template"),
        ({"demo-proc-2026-12-24.md": "Result: PASSED"}, "not exactly PASS"),
        ({"demo-proc-2026-12-24.md": "x Result: PASS"}, "not at a line start"),
        ({"demo-proc.md": "Result: PASS"}, "no date"),
        ({"other-demo-proc-2026-12-24.md": "Result: PASS"}, "other procedure"),
        ({"demo-proc-2026-12-24.md.bak": "Result: PASS"}, "not a log name"),
        ({"demo-proc-2026-12-24-x.md": "Result: PASS"}, "bad suffix"),
        ({"demoxproc-2026-12-24.md": "Result: PASS"}, "regex escape"),
    ],
)
def test_bench_logs_that_do_not_count(logs: dict[str, str], why: str) -> None:
    assert release.problems([product()], reader(), logs) == [
        "product demo: no bench log of demo-proc with Result: PASS"
    ], why


def test_pass_on_a_later_line_counts() -> None:
    logs = {"demo-proc-2026-12-24.md": "# Results\n\nResult: PASS\n"}
    assert release.problems([product()], reader(), logs) == []


def test_reports_every_problem() -> None:
    bad = product(
        patch_sets=("patches/demo/missing.toml", "patches/demo/bad.toml", MAIN_SET_PATH),
        bench=("ghost",),
        requires=("pair",),
    )
    found = release.problems([bad], reader(), PASS_LOG)
    assert found[0] == "product demo: patch set patches/demo/missing.toml does not exist"
    assert found[1].startswith("product demo: patches/demo/bad.toml")
    assert found[2] == "product demo: patches/demo/main.toml targets main, not dsp"
    assert found[3:] == [
        "product demo: bench procedure ghost does not exist",
        "product demo: requires pair, which is not in this release",
    ]


def test_patch_sets_with_different_bases_are_a_problem() -> None:
    mixed = product(patch_sets=(SET_PATH, OTHER_PATH))
    assert release.problems([mixed], reader(), PASS_LOG) == [
        "product demo: its patch sets name different bases"
    ]


def test_a_required_product_in_the_release_is_fine() -> None:
    pair = product(name="pair", requires=("demo",))
    assert release.problems([product(), pair], reader(), PASS_LOG) == []


# --------------------------------------------------------------------------- manifest


def test_manifest_records_hashes() -> None:
    document = json.loads(release.manifest([product(requires=("x",))], FILES.__getitem__, "0.9.0"))
    assert document == {
        "format": 1,
        "version": "0.9.0",
        "products": [
            {
                "name": "demo",
                "version": "1.0.0",
                "description": "d",
                "target": "dsp",
                "base_sha256": BASE_SHA,
                "patch_sets": [{"path": SET_PATH, "sha256": known_files.sha256(SET)}],
                "output_sha256": SHA,
                "bench": ["demo-proc"],
                "requires": ["x"],
            }
        ],
    }
    raw = release.manifest([product()], FILES.__getitem__, "0.9.0")
    assert raw.endswith(b"}\n")
    assert raw.startswith(b'{\n  "format": 1,\n  "products": [\n')


def test_manifest_refuses_an_invalid_patch_set() -> None:
    with pytest.raises(ReleaseError, match=r"product demo: patches/demo/main\.toml targets main"):
        release.manifest([product(patch_sets=(MAIN_SET_PATH,))], FILES.__getitem__, "1.0.0")


# --------------------------------------------------------------------------- bundle


def test_bundle_paths() -> None:
    files = {SET_PATH: SET, "patches/demo/README.md": b"# demo\n"}
    paths = release.bundle_paths([product(), product(patch_sets=("x/y.toml",))], files.get)
    assert paths == [
        "SAFETY.md",
        "docs/release/README.md",
        "patches/demo/README.md",
        SET_PATH,
        "x/y.toml",
    ]


def files_for_bundle() -> dict[str, bytes]:
    return {release.MANIFEST_NAME: b"{}\n", SET_PATH: SET, "SAFETY.md": "# Safety é\n".encode()}


def test_bundle_is_reproducible_and_holds_exactly_the_files() -> None:
    files = files_for_bundle()
    first = release.bundle(files)
    assert release.bundle(dict(reversed(files.items()))) == first
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert archive.namelist() == sorted(files)
        for info in archive.infolist():
            assert info.date_time == release.ZIP_TIME
            assert info.compress_type == zipfile.ZIP_DEFLATED
            assert info.external_attr == 0o644 << 16
            assert archive.read(info) == files[info.filename]


def test_bundle_needs_a_manifest() -> None:
    with pytest.raises(ReleaseError, match=r"a bundle needs release-manifest\.json"):
        release.bundle({SET_PATH: SET})


@pytest.mark.parametrize(
    ("path", "raw", "message"),
    [
        ("image.bin", b"x", r"image.bin: only \['.json', '.md', '.toml', '.txt'\] files"),
        ("notes.ini", b"x", "only"),
        ("big.md", b"x" * (release.MAX_FILE_BYTES + 1), "big.md: larger than 262144 bytes"),
        ("pinned.md", b"pinned", "pinned.md: matches a pinned firmware or tool SHA-256"),
        ("binary.md", b"\xff\xfe\x00", "binary.md: not UTF-8 text"),
    ],
)
def test_bundle_refuses_anything_but_small_text(
    monkeypatch: pytest.MonkeyPatch, path: str, raw: bytes, message: str
) -> None:
    pinned = KnownFile(
        known_files.sha256(b"pinned"),
        Kind.DSP,
        Origin.YAESU,
        "x",
        "v",
        "n",
        provenance_verified=True,
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {pinned.sha256: pinned})
    with pytest.raises(ReleaseError, match=message):
        release.bundle(files_for_bundle() | {path: raw})


def test_bundle_accepts_a_file_of_exactly_the_limit() -> None:
    release.bundle(files_for_bundle() | {"edge.md": b"x" * release.MAX_FILE_BYTES})


# --------------------------------------------------------------------------- build_product


def make_bundle(output: str | None = None, **overrides: bytes) -> bytes:
    products = [product()]
    document = json.loads(release.manifest(products, FILES.__getitem__, "1.0.0"))
    if output is not None:
        document["products"][0]["output_sha256"] = output
    files = {release.MANIFEST_NAME: json.dumps(document).encode(), SET_PATH: SET} | overrides
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return out.getvalue()


def expected_output(monkeypatch: pytest.MonkeyPatch) -> str:
    pin(monkeypatch)
    image = apply_patch_sets(BASE, [PatchSet.from_bytes(SET)]).image
    return known_files.sha256(image)


def test_builds_a_released_product(monkeypatch: pytest.MonkeyPatch) -> None:
    output = expected_output(monkeypatch)
    result = release.build_product(make_bundle(output), "demo", BASE)
    assert known_files.sha256(result.image) == output
    assert json.loads(result.manifest)["output"]["sha256"] == output


def test_refuses_an_image_with_another_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    expected_output(monkeypatch)
    with pytest.raises(ReleaseError, match=f"not the released {SHA}: do not flash it"):
        release.build_product(make_bundle(SHA), "demo", BASE)


def test_refuses_the_wrong_stock_file(monkeypatch: pytest.MonkeyPatch) -> None:
    output = expected_output(monkeypatch)
    other = known_files.sha256(b"other")
    with pytest.raises(ReleaseError, match=f"SHA-256 is {other}; product demo needs {BASE_SHA}"):
        release.build_product(make_bundle(output), "demo", b"other")


def test_refuses_a_patch_set_that_differs_from_the_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = expected_output(monkeypatch)
    tampered = make_bundle(output, **{SET_PATH: SET + b"\n"})
    with pytest.raises(ReleaseError, match="does not have the SHA-256 the manifest records"):
        release.build_product(tampered, "demo", BASE)


def test_build_errors_pass_through(monkeypatch: pytest.MonkeyPatch) -> None:
    output = expected_output(monkeypatch)
    monkeypatch.setattr(known_files, "_BY_HASH", {})
    with pytest.raises(PatchError, match="not pinned"):
        release.build_product(make_bundle(output), "demo", BASE)


def zipped(files: Mapping[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return out.getvalue()


def manifest_with(product_entry: object) -> bytes:
    return zipped(
        {release.MANIFEST_NAME: json.dumps({"format": 1, "products": [product_entry]}).encode()}
    )


GOOD_ENTRY = {
    "name": "demo",
    "base_sha256": BASE_SHA,
    "output_sha256": SHA,
    "patch_sets": [{"path": SET_PATH, "sha256": "c" * 64}],
}


@pytest.mark.parametrize(
    ("bundle", "message"),
    [
        (b"not a zip", "not a release bundle"),
        (zipped({}), "the bundle has no release-manifest.json"),
        (zipped({release.MANIFEST_NAME: b"{"}), "release-manifest.json: not valid JSON"),
        (zipped({release.MANIFEST_NAME: b"\xff"}), "not valid JSON"),
        (zipped({release.MANIFEST_NAME: b"[]"}), "expected an object with format 1"),
        (zipped({release.MANIFEST_NAME: b'{"format": 2}'}), "expected an object with format 1"),
        (zipped({release.MANIFEST_NAME: b'{"format": 1}'}), "no product 'demo'"),
        (zipped({release.MANIFEST_NAME: b'{"format": 1, "products": {}}'}), "no product 'demo'"),
        (zipped({release.MANIFEST_NAME: b'{"format": 1, "products": [1]}'}), "no product 'demo'"),
        (
            zipped(
                {
                    release.MANIFEST_NAME: json.dumps(
                        {"format": 1, "products": [GOOD_ENTRY, GOOD_ENTRY]}
                    ).encode()
                }
            ),
            "no product 'demo'",
        ),
        (manifest_with(GOOD_ENTRY | {"base_sha256": 1}), "product 'demo' is malformed"),
        (manifest_with(GOOD_ENTRY | {"output_sha256": None}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"patch_sets": []}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"patch_sets": "x"}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"patch_sets": [1]}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"patch_sets": [{"path": SET_PATH}]}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"patch_sets": [{"sha256": SHA}]}), "is malformed"),
        (manifest_with(GOOD_ENTRY | {"base_sha256": "x" * 64}), "needs " + "x" * 64),
        (manifest_with(GOOD_ENTRY), f"the bundle has no {SET_PATH}"),
    ],
)
def test_refuses_malformed_bundles(bundle: bytes, message: str) -> None:
    with pytest.raises(ReleaseError, match=message):
        release.build_product(bundle, "demo", BASE)


def test_refuses_an_oversized_member() -> None:
    bundle = zipped({release.MANIFEST_NAME: b" " * (release.MAX_FILE_BYTES + 1)})
    with pytest.raises(ReleaseError, match=r"release-manifest\.json in the bundle is larger than"):
        release.build_product(bundle, "demo", BASE)


def test_release_error_is_a_package_error() -> None:
    assert issubclass(ReleaseError, Ft991aError)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('description = "A demo product."', "", "product demo: description must be non-empty text"),
        ("requires = []", "colour = 1", "product 1: unknown keys ['colour']"),
        (f'["{SET_PATH}"]', '"x"', "product demo: patch_sets must be a list of text"),
        (
            SET_PATH,
            "../x.toml",
            "product demo: patch set '../x.toml' must be a plain relative path to a .toml file",
        ),
        (
            "requires = []",
            'requires = ["ghost"]',
            "product demo: requires unknown products ['ghost']",
        ),
    ],
)
def test_error_messages_name_the_product(old: str, new: str, message: str) -> None:
    with pytest.raises(ReleaseError) as caught:
        release.load_products(f"format = 1\n{PRODUCT}".replace(old, new))
    assert str(caught.value) == message


def test_a_twice_listed_name_message() -> None:
    with pytest.raises(ReleaseError) as caught:
        release.load_products(f"format = 1\n{PRODUCT}{PRODUCT}")
    assert str(caught.value) == "products: a name is listed twice"


def test_a_member_of_exactly_the_limit_is_read() -> None:
    bundle = zipped({release.MANIFEST_NAME: b" " * release.MAX_FILE_BYTES})
    with pytest.raises(ReleaseError, match="not valid JSON"):
        release.build_product(bundle, "demo", BASE)


def test_an_invalid_patch_set_in_a_bundle_names_its_path() -> None:
    bad = b"format = 1\n"
    entry = GOOD_ENTRY | {"patch_sets": [{"path": SET_PATH, "sha256": known_files.sha256(bad)}]}
    bundle = zipped(
        {
            release.MANIFEST_NAME: json.dumps({"format": 1, "products": [entry]}).encode(),
            SET_PATH: bad,
        }
    )
    with pytest.raises(PatchSetError, match=SET_PATH):
        release.build_product(bundle, "demo", BASE)


def test_ready_keeps_products_without_problems() -> None:
    assert release.ready([product()], reader(), PASS_LOG) == (product(),)
    assert release.ready([], reader(), PASS_LOG) == ()


def test_ready_drops_blocked_products_and_what_requires_them() -> None:
    good = product(name="good")
    unlogged = product(name="unlogged", bench=("ghost",))
    pair = product(name="pair", requires=("unlogged",))
    chain = product(name="chain", requires=("pair",))
    assert release.ready([good, unlogged, pair, chain], reader(), PASS_LOG) == (good,)
    assert release.ready([good, unlogged, pair, chain], reader(), {}) == ()
