"""Release bundles carry the pinned OFL fonts their generated TFT images draw with (ADR 0010)."""

import io
import json
import zipfile
from collections.abc import Mapping
from pathlib import Path

import pytest

from builders import patch_set_toml
from ft991a import build, fonts, known_files, release
from ft991a.errors import FormatError
from ft991a.known_files import Kind, KnownFile, Origin
from ft991a.patchset import PatchSet
from ft991a.release import Product, ReleaseError
from test_tft_derived import (
    BASE,
    BLOCK,
    BLOCK_END,
    FONTS,
    TABLE_REGION,
    generated_toml,
    repack_toml,
)

ROOT = Path(__file__).resolve().parents[1]
ITALIC = fonts.pinned("saira-italic")
ITALIC_RAW = (ROOT / ITALIC.path).read_bytes()
FONT_DIR = "assets/fonts/saira"
OFL = f"{FONT_DIR}/OFL.txt"
FONT_README = f"{FONT_DIR}/README.md"
SET_PATH = "patches/digits/digits.toml"
PLAIN_PATH = "patches/plain/plain.toml"
BASE_SHA = known_files.sha256(BASE)
STRIP_MEDIUM = '{ font = "saira-medium", size = 12, chars = "01", fg = 0xFFFFFF, bg = 0x000000 }'


def display_toml(extra: str) -> bytes:
    return patch_set_toml(
        base=BASE_SHA,
        target="display",
        regions=[(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
        entries=[],
        extra=extra,
    )


def _set_raw() -> bytes:
    probe = PatchSet.from_bytes(display_toml(repack_toml() + generated_toml()))
    sha = build.layout(BASE, [probe], FONTS)[0][2]
    return display_toml(repack_toml() + generated_toml(sha256=sha))


SET_RAW = _set_raw()
PLAIN_RAW = display_toml(repack_toml())


def pin(monkeypatch: pytest.MonkeyPatch) -> None:
    known = KnownFile(
        BASE_SHA, Kind.DISPLAY, Origin.YAESU, "TFT", "V9", "t", provenance_verified=True
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {BASE_SHA: known})


@pytest.fixture(autouse=True)
def pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)


def _output() -> str:
    with pytest.MonkeyPatch.context() as monkeypatch:
        pin(monkeypatch)
        image = build.apply_patch_sets(BASE, [PatchSet.from_bytes(SET_RAW)], FONTS).image
    return known_files.sha256(image)


OUTPUT = _output()
FILES: dict[str, bytes] = {
    SET_PATH: SET_RAW,
    PLAIN_PATH: PLAIN_RAW,
    ITALIC.path: ITALIC_RAW,
    OFL: b"licence\n",
    FONT_README: b"# Saira\n",
}


def product(patch_sets: tuple[str, ...] = (SET_PATH,)) -> Product:
    return Product("digits", "1.0.0", "d", Kind.DISPLAY, patch_sets, OUTPUT, (), ())


def entry_fonts(document: bytes) -> object:
    return json.loads(document)["products"][0].get("fonts")


# --------------------------------------------------------------------------- fonts_used


def test_fonts_used_lists_each_pinned_font_once_by_name() -> None:
    twice = PatchSet.from_bytes(SET_RAW)
    medium = PatchSet.from_bytes(display_toml(repack_toml() + generated_toml(params=STRIP_MEDIUM)))
    assert release.fonts_used([medium, twice, twice]) == (
        ITALIC,
        fonts.pinned("saira-medium"),
    )
    assert release.fonts_used([PatchSet.from_bytes(PLAIN_RAW)]) == ()


def test_fonts_used_refuses_an_unpinned_font() -> None:
    strip = STRIP_MEDIUM.replace("saira-medium", "comic")
    patch_set = PatchSet.from_bytes(display_toml(repack_toml() + generated_toml(params=strip)))
    with pytest.raises(FormatError, match="font 'comic' is not pinned"):
        release.fonts_used([patch_set])


# --------------------------------------------------------------------------- bundle_paths


def test_bundle_paths_add_the_fonts_with_their_licence_and_readme() -> None:
    paths = release.bundle_paths([product()], FILES.get)
    assert paths == sorted(
        [*release.DOCUMENTS, SET_PATH, ITALIC.path, OFL, FONT_README],
    )


def test_bundle_paths_skip_missing_companions_and_unreadable_sets() -> None:
    files = {SET_PATH: SET_RAW}
    assert release.bundle_paths([product()], files.get) == sorted(
        [*release.DOCUMENTS, SET_PATH, ITALIC.path]
    )
    nothing: dict[str, bytes] = {}
    assert release.bundle_paths([product()], nothing.get) == sorted([*release.DOCUMENTS, SET_PATH])


def test_bundle_paths_without_generated_images_have_no_fonts() -> None:
    paths = release.bundle_paths([product((PLAIN_PATH,))], FILES.get)
    assert paths == sorted([*release.DOCUMENTS, PLAIN_PATH])


# --------------------------------------------------------------------------- manifest


def test_manifest_records_the_fonts_a_product_draws_with() -> None:
    document = release.manifest([product()], FILES.__getitem__, "1.0.0")
    assert entry_fonts(document) == [
        {"name": "saira-italic", "path": ITALIC.path, "sha256": ITALIC.sha256}
    ]


def test_manifest_has_no_fonts_key_without_generated_images() -> None:
    document = release.manifest([product((PLAIN_PATH,))], FILES.__getitem__, "1.0.0")
    assert entry_fonts(document) is None


# --------------------------------------------------------------------------- bundle


def bundle_files(**more: bytes) -> dict[str, bytes]:
    return {release.MANIFEST_NAME: b"{}\n", SET_PATH: SET_RAW} | more


def test_bundle_accepts_a_pinned_font_at_its_pinned_path_and_a_licence() -> None:
    files = bundle_files() | {ITALIC.path: ITALIC_RAW, OFL: b"licence\n"}
    with zipfile.ZipFile(io.BytesIO(release.bundle(files))) as archive:
        assert archive.read(ITALIC.path) == ITALIC_RAW
        assert archive.read(OFL) == b"licence\n"


@pytest.mark.parametrize(
    "files",
    [
        {"assets/fonts/other/Saira-Italic.ttf": ITALIC_RAW},
        {ITALIC.path: ITALIC_RAW + b"\0"},
        {fonts.pinned("saira-medium").path: ITALIC_RAW},
    ],
    ids=["another path", "other bytes", "another pin's path"],
)
def test_bundle_refuses_a_font_that_is_not_a_pin(files: dict[str, bytes]) -> None:
    with pytest.raises(ReleaseError, match=r"\.ttf file in a bundle must be a pinned font"):
        release.bundle(bundle_files() | files)


def test_bundle_still_refuses_other_binaries() -> None:
    with pytest.raises(
        ReleaseError, match=r"x\.otf: only \['.json', '.md', '.toml', '.txt'\] files and pinned"
    ):
        release.bundle(bundle_files() | {"x.otf": ITALIC_RAW})


# --------------------------------------------------------------------------- build_product


def zipped(files: Mapping[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return out.getvalue()


def make_bundle(recorded: object = ..., **overrides: bytes) -> bytes:
    document = json.loads(release.manifest([product()], FILES.__getitem__, "1.0.0"))
    if recorded is not ...:
        document["products"][0]["fonts"] = recorded
    files = {
        release.MANIFEST_NAME: json.dumps(document).encode(),
        SET_PATH: SET_RAW,
        ITALIC.path: ITALIC_RAW,
    }
    return zipped(files | overrides)


def test_builds_a_generated_image_from_the_bundle_alone() -> None:
    result = release.build_product(make_bundle(), "digits", BASE)
    assert known_files.sha256(result.image) == OUTPUT


def test_without_the_recorded_fonts_the_build_is_refused() -> None:
    with pytest.raises(Exception, match="font 'saira-italic' is not one of none loaded"):
        release.build_product(make_bundle([]), "digits", BASE)


@pytest.mark.parametrize(
    "recorded",
    [
        "saira-italic",
        ["saira-italic"],
        [{"name": "saira-italic", "path": ITALIC.path}],
        [{"name": "saira-italic", "path": "x.ttf", "sha256": ITALIC.sha256}],
        [{"name": "saira-medium", "path": ITALIC.path, "sha256": ITALIC.sha256}],
        [{"name": "saira-italic", "path": ITALIC.path, "sha256": "0" * 64}],
    ],
)
def test_refuses_a_recorded_font_that_is_not_a_pin(recorded: object) -> None:
    with pytest.raises(
        ReleaseError, match=r"release-manifest\.json: product 'digits' records an unpinned font"
    ):
        release.build_product(make_bundle(recorded), "digits", BASE)


def test_refuses_font_bytes_that_differ_from_the_pin() -> None:
    tampered = make_bundle(**{ITALIC.path: ITALIC_RAW + b"\0"})
    with pytest.raises(FormatError, match=f"not the pinned {ITALIC.sha256}"):
        release.build_product(tampered, "digits", BASE)


def test_refuses_a_bundle_missing_a_recorded_font() -> None:
    document = json.loads(release.manifest([product()], FILES.__getitem__, "1.0.0"))
    bundle = zipped({release.MANIFEST_NAME: json.dumps(document).encode(), SET_PATH: SET_RAW})
    with pytest.raises(ReleaseError, match=f"the bundle has no {ITALIC.path}"):
        release.build_product(bundle, "digits", BASE)
