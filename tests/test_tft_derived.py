"""[[repack]] and [[image]] records: parsing, building, layout, preflight T7 and the CLI.

Everything runs on a synthetic TFT file (:func:`builders.make_tft`), pinned for the test.
"""

from __future__ import annotations

import json
import struct
from typing import TYPE_CHECKING

import pytest

from builders import TFT_LOOSE, make_tft, patch_set_toml
from ft991a import build, cli, known_files, preflight
from ft991a import tft_images as t
from ft991a.errors import PatchError, PatchSetError
from ft991a.known_files import Kind, KnownFile, Origin
from ft991a.patchset import PatchSet
from ft991a.preflight import Status

if TYPE_CHECKING:
    from pathlib import Path

KEY = 0x00666666  # not t.DEFAULT_KEY, so a kept key is told apart from the default
BLOCK = 0x0C020000
TABLE_REGION = (t.TABLE, 4 * t.SLOTS)
SOURCE = 5
KEYED_SOURCE = 6


def gradient(width: int, height: int) -> t.Pixmap:
    rows = tuple(tuple((x // 2 + 5 * y) & 0xFFFF for x in range(width)) for y in range(height))
    return t.Pixmap(width, height, rows)


def bands(width: int, height: int) -> t.Pixmap:
    return t.Pixmap(
        width, height, tuple(tuple(x // 8 + y for x in range(width)) for y in range(height))
    )


def frames() -> list[tuple[int, t.Encoded]]:
    return [
        (30, t.encode(bands(40, 12), t.ImageType.RAW)),
        (31, t.encode(bands(40, 12), t.ImageType.RAW)),
        (32, t.encode(gradient(8, 2), t.ImageType.KEYED_RLE, 0x00666666)),
    ]


def make_base() -> bytes:
    keyed = t.Pixmap(4, 2, ((0xF81F, 1, 1, 1), (2, 2, 0xF81F, 3)))
    return make_tft(
        [
            (BLOCK, frames()),
            (
                TFT_LOOSE,
                [
                    (SOURCE, t.encode(gradient(10, 6), t.ImageType.RAW)),
                    (KEYED_SOURCE, t.encode(keyed, t.ImageType.KEYED_RLE, KEY)),
                    (7, t.encode(gradient(3, 3), t.ImageType.RLE)),
                ],
            ),
        ]
    )


BASE = make_base()
_HEADER = t.table_entry(BASE, 32)
BLOCK_END = _HEADER + 24
FREE = t.repack(BASE, (30, 31, 32), BLOCK, BLOCK_END).free_start
CROP = '{ op = "crop", x = 1, y = 1, width = 5, height = 3 }'


@pytest.fixture(autouse=True)
def pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    known = KnownFile(
        known_files.sha256(BASE),
        Kind.DISPLAY,
        Origin.YAESU,
        "TFT",
        "V9",
        "t",
        provenance_verified=True,
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {known.sha256: known})


def repack_toml(
    images: str = "[30, 31, 32]", start: int = BLOCK, size: int = BLOCK_END - BLOCK
) -> str:
    return (
        f"[[repack]]\nimages = {images}\nstart = {start}\nsize = {size}\n"
        'reason = "free space"\nevidence = "notes/N.md#verified-section"\n'
    )


def image_toml(  # noqa: PLR0913 - keyword knobs for test data
    *,
    name: str = "small",
    source: int = SOURCE,
    transforms: str = f"[{CROP}]",
    address: int = FREE,
    sha256: str = "0" * 64,
    more: str = "",
) -> str:
    return (
        f'[[image]]\nname = "{name}"\nsource = {source}\ntransforms = {transforms}\n'
        f'address = {address}\nsha256 = "{sha256}"\n{more}'
        'reason = "compact"\nevidence = "notes/N.md#verified-section"\n'
    )


def a_set(
    extra: str,
    *,
    regions: list[tuple[int, int]] | None = None,
    target: str = "display",
    entries: list[tuple[int, str, str]] | None = None,
) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=known_files.sha256(BASE),
            target=target,
            regions=regions if regions is not None else [(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
            entries=entries if entries is not None else [],
            extra=extra,
        ),
        "s.toml",
    )


def pinned_sha(extra_image: str, *, repack: str | None = None) -> str:
    """The sha256 the image record needs, from the layout helper."""
    probe = a_set((repack if repack is not None else repack_toml()) + extra_image)
    return build.layout(BASE, [probe])[0][2]


def good_set(more: str = "", **knobs: object) -> PatchSet:
    sha = pinned_sha(image_toml(more=more, **knobs))  # type: ignore[arg-type]
    return a_set(repack_toml() + image_toml(sha256=sha, more=more, **knobs))  # type: ignore[arg-type]


# ------------------------------------------------------------------------------ parsing


def test_parse_records() -> None:
    patch_set = a_set(
        repack_toml()
        + image_toml(more="slot = 900\n")
        + image_toml(name="b", more="retarget = 7\n")
    )
    (repack,) = patch_set.repacks
    assert (repack.images, repack.start, repack.size, repack.end) == (
        (30, 31, 32),
        BLOCK,
        BLOCK_END - BLOCK,
        BLOCK_END,
    )
    assert repack.reason == "free space"
    first, second = patch_set.images
    assert first.source == SOURCE
    assert first.transforms == (t.Crop(1, 1, 5, 3),)
    assert (first.encoding, first.key, first.slot, first.retarget) == (None, None, 900, None)
    assert first.table_word == t.TABLE + 4 * 900
    assert (second.slot, second.retarget, second.table_word) == (None, 7, t.TABLE + 28)
    assert first.sha256 == "0" * 64
    assert (first.reason, first.evidence) == ("compact", "notes/N.md#verified-section")
    assert patch_set.evidence_links() == ("notes/N.md#verified-section",)
    plain = a_set(image_toml(transforms="[]", more='encoding = "keyed-rle"\nkey = 0x123456\n'))
    assert plain.images[0].transforms == ()
    assert (plain.images[0].encoding, plain.images[0].key) == (t.ImageType.KEYED_RLE, 0x123456)
    assert plain.images[0].table_word is None
    assert a_set(image_toml(more='encoding = "rle"\n')).images[0].encoding is t.ImageType.RLE
    assert a_set(image_toml(more='encoding = "raw"\n')).images[0].encoding is t.ImageType.RAW
    assert (
        a_set(image_toml(more='encoding = "keyed-rle"\nkey = 0xFFFFFF\n')).images[0].key == 0xFFFFFF
    )


def test_evidence_links_include_the_records() -> None:
    raw = patch_set_toml(
        base=known_files.sha256(BASE),
        target="display",
        regions=[(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
        entries=[],
        evidence="a/R.md#region",
        extra=repack_toml().replace("N.md#verified-section", "a/P.md#repack")
        + image_toml().replace("N.md#verified-section", "a/I.md#image"),
    )
    assert PatchSet.from_bytes(raw).evidence_links() == (
        "a/R.md#region",
        "notes/a/I.md#image",
        "notes/a/P.md#repack",
    )


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (
            image_toml(name="Big"),
            r"image\[0\]: name 'Big' must be lower-case letters, digits and hyphens$",
        ),
        (
            image_toml(transforms="{}"),
            r"image\[0\]: transforms must be an array of tables \(it may be empty\)$",
        ),
        (image_toml(transforms="[1]"), r"image\[0\]: transforms must be an array of tables"),
        (
            image_toml(transforms='[{ op = "spin" }]'),
            r"image\[0\]: transforms\[0\]: op must be row-map",
        ),
        (
            image_toml(more='encoding = "png"\n'),
            r"image\[0\]: encoding must be one of rle, keyed-rle, raw$",
        ),
        (
            image_toml(more="key = 1\n"),
            r"key is an 0x00RRGGBB colour, given only with encoding keyed-rle$",
        ),
        (image_toml(more='encoding = "rle"\nkey = 1\n'), "given only with encoding keyed-rle"),
        (
            image_toml(more='encoding = "keyed-rle"\nkey = 0x1000000\n'),
            "given only with encoding keyed-rle",
        ),
        (
            image_toml(more='encoding = "keyed-rle"\nkey = -1\n'),
            "given only with encoding keyed-rle",
        ),
        (
            image_toml(more="slot = 900\nretarget = 7\n"),
            r"give slot \(an empty entry\) or retarget \(a used one\), not both$",
        ),
        (
            image_toml(address=0x0C000000),
            r"image\[0\]: 0xC000000\+4 is outside every declared region$",
        ),
        (image_toml(address=BLOCK_END - 3), r"0x[0-9A-F]+\+4 is outside every declared region$"),
        (image_toml(sha256="AB" * 32), "sha256 must be a lower-case hex SHA-256"),
        (image_toml(source=0), r"source 0 is not an image index \(1 to 1023\)$"),
        (image_toml(source=1024), r"source 1024 is not an image index"),
        (image_toml().replace("source = 5", "source = true"), "source must be an integer"),
        (image_toml(more="slot = 0\n"), "slot 0 is not an image index"),
        (image_toml(more="retarget = 1024\n"), "retarget 1024 is not an image index"),
        (image_toml(more="colour = 1\n"), r"image\[0\]: unknown key\(s\) colour$"),
        (image_toml() + image_toml(), r"^s.toml: image name repeated: small$"),
        (
            repack_toml(images="[]"),
            r"repack\[0\]: images must be a non-empty array of image indices$",
        ),
        (repack_toml(images="30"), "images must be a non-empty array"),
        (repack_toml(images="[30, 30]"), r"repack\[0\]: image repeated: 30$"),
        (repack_toml(images="[0]"), r"repack\[0\]: image 0 is not an image index"),
        (repack_toml(size=0), r"repack\[0\]: size must be positive$"),
        (
            repack_toml(start=BLOCK - 4),
            r"repack\[0\]: 0x[0-9A-F]+\+[0-9]+ is outside every declared region$",
        ),
        (repack_toml().replace("reason", "why"), r"repack\[0\]: unknown key\(s\) why$"),
        (image_toml(more="key = true\n"), r"image\[0\]: key must be an integer"),
        (image_toml().replace(f"address = {FREE}", 'address = "x"'), r"image\[0\]: address"),
        (image_toml().replace('name = "small"', "name = 1"), r"image\[0\]: name must be"),
        (image_toml().replace('reason = "compact"', "reason = 1"), r"image\[0\]: reason must"),
        (
            image_toml().replace('evidence = "notes/N.md#verified-section"', "evidence = 1"),
            r"image\[0\]: evidence",
        ),
        (image_toml().replace('sha256 = "', "sha256 = 1 #"), r"image\[0\]: sha256 must"),
        (repack_toml().replace(f"start = {BLOCK}", 'start = "x"'), r"repack\[0\]: start"),
        (repack_toml().replace("size = ", 'size = "x" #'), r"repack\[0\]: size must be"),
        (repack_toml().replace('reason = "free space"', "reason = 1"), r"repack\[0\]: reason"),
        (
            repack_toml().replace('evidence = "notes/N.md#verified-section"', "evidence = 1"),
            r"repack\[0\]: evidence",
        ),
        (
            image_toml() + image_toml() + image_toml(name="b") + image_toml(name="b"),
            r"^s.toml: image name repeated: b, small$",
        ),
    ],
)
def test_parse_refuses(extra: str, message: str) -> None:
    with pytest.raises(PatchSetError, match=message) as exc:
        a_set(extra)
    assert str(exc.value).startswith("s.toml: ")
    assert "None" not in str(exc.value)


def test_parse_accepts_the_edges() -> None:
    edges = a_set(
        repack_toml(size=1).replace("[30, 31, 32]", "[1023]")
        + image_toml(source=1, more='encoding = "keyed-rle"\nkey = 0\nslot = 1\n')
    )
    assert edges.repacks[0].size == 1
    assert (edges.images[0].source, edges.images[0].key, edges.images[0].slot) == (1, 0, 1)
    assert a_set(image_toml(more='encoding = "keyed-rle"\nkey = 0xFFFFFF\n')).images


def test_table_words_must_be_declared() -> None:
    regions = [(BLOCK, BLOCK_END - BLOCK), (t.TABLE + 4 * 30, 12)]
    assert a_set(repack_toml(), regions=regions).repacks
    with pytest.raises(
        PatchSetError,
        match=rf"repack\[0\]: 0x{t.TABLE + 4 * 33:X}\+4 is outside every declared region$",
    ):
        a_set(repack_toml(images="[30, 31, 32, 33]"), regions=regions)
    with pytest.raises(
        PatchSetError,
        match=rf"image\[0\]: 0x{t.TABLE + 4 * 29:X}\+4 is outside every declared region$",
    ):
        a_set(image_toml(more="slot = 29\n"), regions=regions)
    assert a_set(image_toml(more="slot = 30\n"), regions=regions).images


@pytest.mark.parametrize("target", ["main", "dsp"])
@pytest.mark.parametrize(("extra", "what"), [(image_toml(), "image"), (repack_toml(), "repack")])
def test_records_are_display_only(target: str, extra: str, what: str) -> None:
    with pytest.raises(
        PatchSetError,
        match=(
            rf"^s.toml: {what}\[0\]: "
            rf"\[\[{what}\]\] records are for the display \(TFT\) image only$"
        ),
    ):
        a_set(extra, target=target)


# ------------------------------------------------------------------------------- build


def built(patch_set: PatchSet) -> tuple[bytes, dict[str, object]]:
    result = build.apply_patch_sets(BASE, [patch_set])
    return result.image, json.loads(result.manifest)


def test_build_repacks_and_derives() -> None:
    patch_set = good_set(more="slot = 900\n")
    image, manifest = built(patch_set)
    derived = t.stock_image(image, 900)
    assert derived.header.type == t.ImageType.RLE
    assert derived.pixmap() == t.Crop(1, 1, 5, 3).apply(gradient(10, 6))
    assert derived.sha256 == patch_set.images[0].sha256
    cell = int.from_bytes(image[FREE - t.LOAD_ADDRESS : FREE - t.LOAD_ADDRESS + 4], "big")
    assert cell == derived.address
    for index in (30, 31, 32):
        assert t.stock_image(image, index).pixmap() == t.stock_image(BASE, index).pixmap()
    assert t.stock_image(image, 30).header.type == t.ImageType.RLE
    assert t.stock_image(image, 32).header.type == t.ImageType.KEYED_RLE
    assert t.stock_image(image, SOURCE).data == t.stock_image(BASE, SOURCE).data
    assert manifest["images"] == {
        "repacks": [
            {
                "patch_set": "test-set",
                "images": [30, 31, 32],
                "block": [f"0x{BLOCK:08X}", f"0x{BLOCK_END:08X}"],
                "free": [f"0x{FREE:08X}", f"0x{BLOCK_END:08X}"],
            }
        ],
        "derived": [
            {
                "patch_set": "test-set",
                "name": "small",
                "source": SOURCE,
                "cell": f"0x{FREE:08X}",
                "header": f"0x{derived.address:08X}",
                "data": f"0x{FREE + 4:08X}",
                "sha256": patch_set.images[0].sha256,
                "table_slot": 900,
            }
        ],
    }
    after = derived.address + 20
    assert image[after - t.LOAD_ADDRESS : BLOCK_END - t.LOAD_ADDRESS] == bytes(BLOCK_END - after)


def test_manifest_without_images_has_no_images_key() -> None:
    patch_set = a_set("", entries=[(BLOCK, "0000", "0009")], regions=[(BLOCK, 4)])
    assert "images" not in json.loads(build.apply_patch_sets(BASE, [patch_set]).manifest)


def test_a_repack_alone() -> None:
    image, manifest = built(a_set(repack_toml()))
    assert manifest["images"]["derived"] == []  # type: ignore[index]
    assert t.stock_image(image, 31).pixmap() == bands(40, 12)
    assert image[FREE - t.LOAD_ADDRESS : BLOCK_END - t.LOAD_ADDRESS] == bytes(BLOCK_END - FREE)


def test_retarget_and_encodings() -> None:
    image, manifest = built(good_set(more="retarget = 7\n"))
    assert t.stock_image(image, 7).pixmap() == t.Crop(1, 1, 5, 3).apply(gradient(10, 6))
    assert manifest["images"]["derived"][0]["table_slot"] == 7  # type: ignore[index]
    keyed, _ = built(good_set(more='slot = 900\nencoding = "keyed-rle"\n'))
    assert t.stock_image(keyed, 900).header.key == t.DEFAULT_KEY
    own, _ = built(good_set(more='slot = 900\nencoding = "keyed-rle"\nkey = 0x010203\n'))
    assert t.stock_image(own, 900).header.key == 0x010203
    kept, _ = built(good_set(source=KEYED_SOURCE, transforms="[]", more="slot = 900\n"))
    assert t.stock_image(kept, 900).header.key == KEY
    assert t.stock_image(kept, 900).data == t.stock_image(BASE, KEYED_SOURCE).data
    raw, _ = built(good_set(more='slot = 900\nencoding = "raw"\n'))
    rows = t.stock_image(raw, 900)
    assert (rows.header.type, rows.header.flags, rows.header.key) == (3, 0, None)
    assert rows.pixmap() == t.Crop(1, 1, 5, 3).apply(gradient(10, 6))
    flat, _ = built(
        good_set(source=KEYED_SOURCE, transforms="[]", more='slot = 900\nencoding = "rle"\n')
    )
    assert t.stock_image(flat, 900).header.type == t.ImageType.RLE
    assert t.stock_image(flat, 900).header.key is None


def test_layout_places_images_in_order() -> None:
    patch_set = a_set(repack_toml() + image_toml() + image_toml(name="two", transforms="[]"))
    (first, a, sha_a), (second, b, sha_b) = build.layout(BASE, [patch_set])
    assert (first, second, a) == ("small", "two", FREE)
    assert b == FREE + t.block_size(build.derive(BASE, patch_set.images[0]))
    assert sha_a == build.derive(BASE, patch_set.images[0]).sha256
    assert sha_b == build.derive(BASE, patch_set.images[1]).sha256
    with pytest.raises(PatchError, match="no free span has room"):
        build.layout(BASE, [a_set(image_toml())])


def test_build_refuses_a_wrong_sha256() -> None:
    patch_set = a_set(repack_toml() + image_toml())
    with pytest.raises(
        PatchError,
        match=(
            r"^test-set: image small derives to data with SHA-256 [0-9a-f]{64}, "
            r"but the patch set pins 0{64}$"
        ),
    ):
        build.apply_patch_sets(BASE, [patch_set])


@pytest.mark.parametrize(
    ("knobs", "message"),
    [
        ({"source": 8}, "^image small: image 8 is an empty table slot$"),
        (
            {"transforms": '[{ op = "crop", x = 0, y = 0, width = 11, height = 1 }]'},
            r"^image small: crop 11 x 1 at \(0, 0\) leaves",
        ),
        ({"source": 900}, "^image small: image 900 is an empty table slot$"),
    ],
)
def test_build_refuses_a_bad_derivation(knobs: dict[str, object], message: str) -> None:
    with pytest.raises(PatchError, match=message):
        build.apply_patch_sets(BASE, [a_set(repack_toml() + image_toml(**knobs))])  # type: ignore[arg-type]


def test_build_wraps_source_format_errors() -> None:
    broken = bytearray(BASE)
    header = t.table_entry(BASE, 7)
    struct.pack_into(">H", broken, header - t.LOAD_ADDRESS + 2, 4)  # width 3 -> 4
    with pytest.raises(PatchError, match=r"^image small: row 0 decodes to 3 pixels, not 4$"):
        build.derive(bytes(broken), a_set(image_toml(source=7, transforms="[]")).images[0])


def test_build_refuses_misplaced_images() -> None:
    sha = pinned_sha(image_toml())
    with pytest.raises(
        PatchError, match=r"^test-set: image small: a derived image must start on a 4-byte boundary"
    ):
        build.apply_patch_sets(
            BASE, [a_set(repack_toml() + image_toml(address=FREE + 2, sha256=sha))]
        )
    with pytest.raises(
        PatchError,
        match=r"^test-set: image small 0x[0-9A-F]+\.\.0x[0-9A-F]+ is outside every declared",
    ):
        build.apply_patch_sets(
            BASE, [a_set(repack_toml() + image_toml(address=BLOCK_END - 8, sha256=sha))]
        )
    with pytest.raises(
        PatchError,
        match=r"^test-set: image small 0x[0-9A-F]+\.\.0x[0-9A-F]+ is not inside space freed by a ",
    ):
        build.apply_patch_sets(BASE, [a_set(image_toml(sha256=sha))])
    spare = 0x0C030000
    regions = [(BLOCK, BLOCK_END - BLOCK), TABLE_REGION, (spare, 0x1000)]
    outside = a_set(repack_toml() + image_toml(address=spare, sha256=sha), regions=regions)
    with pytest.raises(PatchError, match="is not inside space freed by a"):
        build.apply_patch_sets(BASE, [outside])
    with pytest.raises(
        PatchError, match=r"^repack test-set 0xC020000 overlaps image test-set/small$"
    ):
        build.apply_patch_sets(
            BASE, [a_set(repack_toml() + image_toml(address=FREE - 4, sha256=sha))]
        )


def test_build_refuses_slot_misuse() -> None:
    with pytest.raises(
        PatchError, match=r": table slot 7 is not empty \(use retarget to replace it\)$"
    ):
        build.apply_patch_sets(BASE, [good_set(more="slot = 7\n")])
    with pytest.raises(PatchError, match=r": table slot 900 is empty \(use slot to fill it\)$"):
        build.apply_patch_sets(BASE, [good_set(more="retarget = 900\n")])


def test_build_refuses_overlaps() -> None:
    sha = pinned_sha(image_toml())
    two = image_toml(sha256=sha) + image_toml(name="b", address=FREE + 8, sha256=sha)
    with pytest.raises(PatchError, match=r"^image test-set/small overlaps image test-set/b$"):
        build.apply_patch_sets(BASE, [a_set(repack_toml() + two)])
    size = t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    same_slot = image_toml(sha256=sha, more="slot = 900\n") + image_toml(
        name="b", address=FREE + size, sha256=sha, more="slot = 900\n"
    )
    with pytest.raises(
        PatchError,
        match=(
            rf"^table entry 0x{t.TABLE + 3600:X} \(image test-set/b\) overlaps "
            rf"table entry 0x{t.TABLE + 3600:X} \(image test-set/small\)$"
        ),
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml() + same_slot)])
    with pytest.raises(
        PatchError,
        match=r"\(image test-set/small\) overlaps table entry 0xC0F3570 \(repack test-set image 30",
    ):
        build.apply_patch_sets(BASE, [good_set(more="retarget = 30\n")])
    entry = [(BLOCK_END - 4, "0000", "0009")]
    with pytest.raises(
        PatchError,
        match=f"^repack test-set block 0x{BLOCK:X} overlaps patch test-set 0x{BLOCK_END - 4:X}$",
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml(), entries=entry)])
    entry = [(BLOCK, "0000", "0009")]
    with pytest.raises(
        PatchError, match=f"^patch test-set 0x{BLOCK:X} overlaps repack test-set 0x{BLOCK:X}$"
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml(), entries=entry)])


def test_build_refuses_a_bad_repack() -> None:
    with pytest.raises(PatchError, match=f"^test-set: repack 0x{BLOCK:X}: the images end at"):
        build.apply_patch_sets(BASE, [a_set(repack_toml(images="[30, 31]"))])
    with pytest.raises(
        PatchError, match=f"^test-set: repack 0x{BLOCK:X}: image 9 is an empty table slot$"
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml(images="[30, 31, 32, 9]"))])
    broken = bytearray(BASE)
    struct.pack_into(">H", broken, _HEADER - t.LOAD_ADDRESS + 2, 9)  # keyed frame width 8 -> 9
    known = KnownFile(
        known_files.sha256(bytes(broken)),
        Kind.DISPLAY,
        Origin.YAESU,
        "T",
        "V",
        "t",
        provenance_verified=True,
    )
    raw = patch_set_toml(
        base=known.sha256,
        target="display",
        regions=[(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
        entries=[],
        extra=repack_toml(),
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(known_files, "_BY_HASH", {known.sha256: known})
        with pytest.raises(
            PatchError, match=f"^test-set: repack 0x{BLOCK:X}: row 0 decodes to 8 pixels, not 9$"
        ):
            build.apply_patch_sets(bytes(broken), [PatchSet.from_bytes(raw)])


# ------------------------------------------------------------------------------ preflight


def report(image: bytes, patch_set: PatchSet) -> preflight.Report:
    manifest = build.apply_patch_sets(BASE, [patch_set]).manifest
    return preflight.run(image, BASE, [patch_set], manifest)


def t7(result: preflight.Report) -> tuple[Status, str]:
    check = next(c for c in result.checks if c.ident == "T7")
    return check.status, check.detail


def t7_of(image: bytes, patch_set: PatchSet) -> tuple[Status, str]:
    """T7 alone, without the whole-image censuses of the other checks (they are slow)."""
    inputs = preflight._Inputs(image, BASE, [patch_set], b"", Kind.DISPLAY, ())  # noqa: SLF001
    return preflight._tft_images(inputs)  # noqa: SLF001


def test_t7_passes_a_clean_build() -> None:
    patch_set = good_set(more="slot = 900\n")
    image, _ = built(patch_set)
    result = report(image, patch_set)
    assert result.passed
    assert t7(result) == (
        Status.PASS,
        (
            "3 repacked image(s) keep their pixels; 1 derived image(s) decode as derived; "
            "references into freed space land only on derived cells and headers"
        ),
    )


def test_t7_allows_code_that_points_at_a_cell_or_header() -> None:
    patch_set = good_set()
    image, _ = built(patch_set)
    header = t.Header.read(image, int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big"))
    del header
    poked = bytearray(image)
    struct.pack_into(
        ">II", poked, 0x100, FREE, int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big")
    )
    assert t7_of(bytes(poked), patch_set)[0] is Status.PASS


def poke(image: bytes, address: int, data: bytes) -> bytes:
    offset = address - t.LOAD_ADDRESS
    return image[:offset] + data + image[offset + len(data) :]


def test_t7_failures() -> None:
    patch_set = good_set(more="slot = 900\n")
    image, _ = built(patch_set)
    header = t.table_entry(image, 900)
    data = t.Header.read(image, header).data
    status, detail = t7_of(poke(image, data + 10, b"\x12\x34\x00"), patch_set)
    assert status is Status.FAIL
    assert f"image small at 0x{FREE:08X} does not decode as derived" in detail
    status, detail = t7_of(poke(image, t.TABLE + 4 * 900, bytes(4)), patch_set)
    assert detail == f"image small: table entry 0x{t.TABLE + 3600:08X} is not set"
    stray = poke(image, 0x0C000100, (BLOCK_END - 8).to_bytes(4, "big"))
    status, detail = t7_of(stray, patch_set)
    assert (status, detail) == (
        Status.FAIL,
        "0x0C000100 points into freed space, not at a derived image",
    )
    frame = t.Header.read(image, t.table_entry(image, 31)).data
    status, detail = t7_of(poke(image, frame + 2 * 12 + 1, b"\x77\x77"), patch_set)
    assert detail == "repacked image 31 does not decode to its stock pixels"


def test_t7_with_one_record_kind_and_two_images() -> None:
    alone = a_set(repack_toml())
    image, _ = built(alone)
    assert t7_of(image, alone) == (
        Status.PASS,
        (
            "3 repacked image(s) keep their pixels; 0 derived image(s) decode as derived; "
            "references into freed space land only on derived cells and headers"
        ),
    )
    two = a_set(repack_toml() + image_toml() + image_toml(name="two", transforms="[]"))
    placed = build.layout(BASE, [two])
    pinned = a_set(
        repack_toml()
        + image_toml(sha256=placed[0][2])
        + image_toml(name="two", transforms="[]", address=placed[1][1], sha256=placed[1][2])
    )
    image, _ = built(pinned)
    first_header = int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big")
    poked = poke(image, 0x0C000100, struct.pack(">II", FREE, first_header))
    assert t7_of(poked, pinned)[0] is Status.PASS


def test_t7_checks_without_a_table_slot() -> None:
    patch_set = good_set()
    image, _ = built(patch_set)
    assert t7_of(image, patch_set)[0] is Status.PASS


def test_t6_skips_mov_l_sites_in_image_data() -> None:
    raw = bytearray(BASE)
    data = t.stock_image(BASE, SOURCE).header.data
    struct.pack_into(">H", raw, data - t.LOAD_ADDRESS, 0xD000)  # mov.l @(0,PC),r0 in pixels
    struct.pack_into(">H", raw, 0x200, 0xD000)  # the same in code
    found = preflight._code_literals(bytes(raw), (preflight.LOW_WINDOW,), ())  # noqa: SLF001
    assert any("0x0C000200" in site for site in found)
    assert not any(f"0x{data:08X}" in site for site in found)
    header = t.table_entry(BASE, SOURCE)
    struct.pack_into(">H", raw, header - t.LOAD_ADDRESS + 10, 0xD000)
    found = preflight._code_literals(bytes(raw), (preflight.LOW_WINDOW,), ())  # noqa: SLF001
    assert not any(f"0x{header + 10:08X}" in site for site in found)


def test_t5_and_t6_skip_mov_l_sites_in_derived_cells_headers_and_data() -> None:
    patch_set = good_set()
    image, _ = built(patch_set)
    header = int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big")
    data = t.Header.read(image, header).data
    window = (preflight.LOW_WINDOW,)
    for site in (data, header + 10):  # a mov.l-shaped halfword in the data, and in the header
        poked = poke(image, site, b"\xd0\x00")
        found = preflight._code_literals(poked, window, patch_set.images)  # noqa: SLF001
        assert not any(f"0x{site:08X}" in s for s in found)
        found = preflight._code_literals(poked, window, ())  # noqa: SLF001
        assert any(f"0x{site:08X}" in s for s in found)
    spans = preflight._data_spans(image, patch_set.images)  # noqa: SLF001
    assert (FREE, FREE + 4) in spans
    assert (header, header + t.Header.read(image, header).length) in spans
    flash = poke(poke(image, data, b"\xd0\x00"), (data & ~3) + 4, b"\x20\x00\x00\x00")
    result = report(flash, patch_set)
    assert {c.ident: c.status for c in result.checks}["T5"] is Status.PASS


# ------------------------------------------------------------------------------------ CLI


def test_cli_images_and_layout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stock = tmp_path / "stock.bin"
    stock.write_bytes(BASE)
    assert cli.main(["images", str(stock)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "index  type  width x height  bytes  data sha256"
    sha = t.stock_image(BASE, SOURCE).sha256
    assert f"{5:5}  {3:4}  {10:5} x {6:<6}  {120:6}  {sha}" in lines
    assert len(lines) == 7
    assert [line.split()[0] for line in lines[1:]] == ["5", "6", "7", "30", "31", "32"]
    toml = tmp_path / "s.toml"
    toml.write_text(repack_toml() + image_toml())
    raw = patch_set_toml(
        base=known_files.sha256(BASE),
        target="display",
        regions=[(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
        entries=[],
        extra=repack_toml() + image_toml(),
    )
    toml.write_bytes(raw)
    assert cli.main(["layout", str(stock), str(toml)]) == 0
    expected = build.derive(BASE, PatchSet.from_bytes(raw).images[0]).sha256
    assert capsys.readouterr().out == f'# small\naddress = 0x{FREE:08X}\nsha256 = "{expected}"\n'
    toml.write_bytes(raw.replace(b"format = 1", b"format = 9"))
    assert cli.main(["layout", str(stock), str(toml)]) == 2
    assert capsys.readouterr().err.startswith(f"error: {toml}: format must be 1")


def test_cli_images_refuses_other_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    other = tmp_path / "x.bin"
    other.write_bytes(b"not firmware")
    assert cli.main(["images", str(other)]) == 1
    assert capsys.readouterr().err == f"{other}: not a pinned TFT (display) image\n"
    dsp = KnownFile(
        known_files.sha256(b"dsp"), Kind.DSP, Origin.YAESU, "D", "V", "t", provenance_verified=True
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(known_files, "_BY_HASH", {dsp.sha256: dsp})
        other.write_bytes(b"dsp")
        assert cli.main(["images", str(other)]) == 1
