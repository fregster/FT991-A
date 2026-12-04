"""[[repack]] and [[image]] records: parsing, building, layout, preflight T7 and the CLI.

Everything runs on a synthetic TFT file (:func:`builders.make_tft`), pinned for the test.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from builders import TFT_LOOSE, make_tft, patch_set_toml
from ft991a import build, cli, fonts, known_files, preflight, tft_generated
from ft991a import tft_images as t
from ft991a.errors import PatchError, PatchSetError
from ft991a.known_files import Kind, KnownFile, Origin
from ft991a.patchset import PatchSet
from ft991a.preflight import Status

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
    name: str = "test-set",
) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=known_files.sha256(BASE),
            target=target,
            name=name,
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
                "generator": None,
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


def test_identical_repacks_in_several_sets_are_applied_once() -> None:
    """The same [[repack]] in two sets (each buildable alone) is one repack in a build."""
    alone = build.apply_patch_sets(BASE, [good_set(more="slot = 900\n")])
    first = good_set(more="slot = 900\n")
    second = a_set(repack_toml(), name="other-set")
    both = build.apply_patch_sets(BASE, [first, second])
    assert both.image == alone.image
    manifest = json.loads(both.manifest)
    assert [r["patch_set"] for r in manifest["images"]["repacks"]] == ["test-set"]
    reversed_order = build.apply_patch_sets(BASE, [second, first])
    assert reversed_order.image == alone.image
    assert build.layout(BASE, [first, second]) == build.layout(BASE, [first])


def test_differing_overlapping_repacks_are_refused() -> None:
    """A second repack of part of the same block is a different record: still refused."""
    tail = t.table_entry(BASE, 30) + 20  # images 31 and 32 follow image 30's 20-byte header
    part = a_set(repack_toml(images="[31, 32]", start=tail, size=BLOCK_END - tail), name="other")
    with pytest.raises(
        PatchError,
        match=(
            rf"^table entry 0x{t.TABLE + 4 * 31:X} \(repack other image 31\) overlaps "
            rf"table entry 0x{t.TABLE + 4 * 31:X} \(repack test-set image 31\)$"
        ),
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml()), part])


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
            "references into freed space land only on derived cells, headers and pixel data"
        ),
    )


def test_t7_checks_a_shared_repack_once() -> None:
    """Two sets sharing a [[repack]], or one set repeating it, report what one set does."""
    first = good_set(more="slot = 900\n")
    image, _ = built(first)
    alone = preflight._Inputs(image, BASE, [first], b"", Kind.DISPLAY, ())  # noqa: SLF001
    shared = [first, a_set(repack_toml(), name="other-set")]
    both = preflight._Inputs(image, BASE, shared, b"", Kind.DISPLAY, ())  # noqa: SLF001
    assert preflight._tft_images(both) == preflight._tft_images(alone)  # noqa: SLF001
    assert preflight._tft_images(alone)[1].startswith("3 repacked image(s)")  # noqa: SLF001
    twice = a_set(repack_toml() + repack_toml())
    assert build.apply_patch_sets(BASE, [twice]).image == built(a_set(repack_toml()))[0]
    assert t7_of(built(twice)[0], twice)[1].startswith("3 repacked image(s)")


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
        "0x0C000100 points into freed space, not at a derived image or a section",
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
            "references into freed space land only on derived cells, headers and pixel data"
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


# ------------------------------------------------------------------- generated records

ROOT = Path(__file__).resolve().parents[1]
FONTS = fonts.load(ROOT, ["saira-italic", "saira-medium"])
STRIP = '{ font = "saira-italic", size = 12, chars = "01", fg = 0xFFFFFF, bg = 0x000000 }'


def generated_toml(  # noqa: PLR0913 - keyword knobs for test data
    *,
    name: str = "digits",
    generator: str = "glyph-strip",
    params: str = STRIP,
    address: int = FREE,
    sha256: str = "0" * 64,
    more: str = "",
) -> str:
    return (
        f'[[generated]]\nname = "{name}"\ngenerator = "{generator}"\nparams = {params}\n'
        f'address = {address}\nsha256 = "{sha256}"\n{more}'
        'reason = "VFO digits"\nevidence = "notes/N.md#verified-section"\n'
    )


def generated_set(more: str = "", **knobs: object) -> PatchSet:
    probe = a_set(repack_toml() + generated_toml(more=more, **knobs))  # type: ignore[arg-type]
    sha = build.layout(BASE, [probe], FONTS)[0][2]
    return a_set(repack_toml() + generated_toml(more=more, sha256=sha, **knobs))  # type: ignore[arg-type]


def test_parse_generated() -> None:
    patch_set = a_set(repack_toml() + image_toml(address=FREE + 0x100) + generated_toml())
    image, generated = patch_set.images
    assert (image.name, image.source, image.generator) == ("small", SOURCE, None)
    assert (generated.name, generated.source, generated.transforms) == ("digits", None, ())
    assert generated.generator == tft_generated.GlyphStrip("saira-italic", 12, "01", 0xFFFFFF, 0)
    assert "notes/N.md#verified-section" in patch_set.evidence_links()


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (generated_toml(params="1"), r"^s.toml: generated\[0\]: params must be a table$"),
        (
            generated_toml(generator="spin"),
            r"^s.toml: generated\[0\]: generator must be one of glyph-strip, arc-scale$",
        ),
        (
            generated_toml(params="{}"),
            r"^s.toml: generated\[0\]: params: unknown key\(s\) \[\], missing key\(s\)",
        ),
        (generated_toml(name="X"), r"^s.toml: generated\[0\]: name 'X' must be lower-case"),
        (
            generated_toml(more="source = 5\n"),
            r"^s.toml: generated\[0\]: unknown key\(s\) source$",
        ),
        (
            generated_toml(address=0x0C000000),
            r"^s.toml: generated\[0\]: 0xC000000\+4 is outside every declared region$",
        ),
        (image_toml(name="digits") + generated_toml(), r"^s.toml: image name repeated: digits$"),
    ],
)
def test_parse_generated_refuses(extra: str, message: str) -> None:
    with pytest.raises(PatchSetError, match=message):
        a_set(extra)


def test_generated_is_display_only() -> None:
    with pytest.raises(
        PatchSetError,
        match=r"^s.toml: generated\[0\]: \[\[generated\]\] records are for the display",
    ):
        a_set(generated_toml(), target="main")


def test_build_draws_a_generated_strip() -> None:
    patch_set = generated_set(more="slot = 901\n")
    image, manifest = built_with_fonts(patch_set)
    drawn = tft_generated.draw(patch_set.images[0].generator, FONTS)  # type: ignore[arg-type]
    placed = t.stock_image(image, 901)
    assert placed.header.type == t.ImageType.RLE
    assert placed.pixmap() == drawn
    record = manifest["images"]["derived"][0]  # type: ignore[index]
    assert (record["name"], record["source"], record["generator"]) == (
        "digits",
        None,
        "glyph-strip",
    )
    assert record["table_slot"] == 901


def built_with_fonts(patch_set: PatchSet) -> tuple[bytes, dict[str, object]]:
    result = build.apply_patch_sets(BASE, [patch_set], FONTS)
    return result.image, json.loads(result.manifest)


def test_generated_encodings_and_keys() -> None:
    keyed, _ = built_with_fonts(generated_set(more='slot = 901\nencoding = "keyed-rle"\n'))
    assert t.stock_image(keyed, 901).header.key == t.DEFAULT_KEY
    own, _ = built_with_fonts(
        generated_set(more='slot = 901\nencoding = "keyed-rle"\nkey = 0x000000\n')
    )
    assert t.stock_image(own, 901).header.key == 0
    raw, _ = built_with_fonts(generated_set(more='slot = 901\nencoding = "raw"\n'))
    assert t.stock_image(raw, 901).header.type == t.ImageType.RAW


def test_build_draws_a_keyed_strip() -> None:
    keyed = STRIP.replace("bg = 0x000000", 'bg = "key"')
    patch_set = generated_set(more='slot = 901\nencoding = "keyed-rle"\n', params=keyed)
    image, _ = built_with_fonts(patch_set)
    placed = t.stock_image(image, 901)
    assert placed.header.key == t.DEFAULT_KEY
    generator = patch_set.images[0].generator
    assert placed.pixmap() == tft_generated.draw(generator, FONTS, t.DEFAULT_KEY)  # type: ignore[arg-type]
    assert t.rgb565(t.DEFAULT_KEY) in placed.pixmap().rows[0]
    assert build.drawn_key(patch_set.images[0]) == t.DEFAULT_KEY
    black = generated_set(more='slot = 901\nencoding = "keyed-rle"\nkey = 0\n', params=keyed)
    assert build.drawn_key(black.images[0]) == 0
    assert build.drawn_key(generated_set(more="slot = 901\n").images[0]) is None
    unkeyed = a_set(repack_toml() + generated_toml(params=keyed))
    with pytest.raises(
        PatchError, match=r'^image digits: bg = "key" needs encoding = "keyed-rle"$'
    ):
        build.layout(BASE, [unkeyed], FONTS)


def test_build_refuses_what_cannot_be_drawn() -> None:
    patch_set = a_set(repack_toml() + generated_toml())
    with pytest.raises(PatchError, match=r"^image digits: font 'saira-italic' is not one of none"):
        build.apply_patch_sets(BASE, [patch_set])
    arc = (
        "{ width = 126, height = 50, cx = 63, cy = 104, radius = 96, start = -30.0, end = 30.0,"
        " arc = { thickness = 2, colour = 0xFFFFFF }, ticks = [], labels = [],"
        ' label_font = "saira-medium", label_size = 11, label_radius = 80,'
        " needle = { inner = 70, outer = 125 }, fg = 0xFFFFFF, bg = 0 }"
    )
    patch_set = a_set(repack_toml() + generated_toml(name="arc", generator="arc-scale", params=arc))
    with pytest.raises(PatchError, match=r"^image arc: needle end \(0.5, -4.3\) is outside"):
        build.layout(BASE, [patch_set], FONTS)
    glyph = STRIP.replace('"01"', '"0\u4e00"')
    with pytest.raises(PatchError, match=r"^image digits: the font has no glyph for '\u4e00'$"):
        build.layout(BASE, [a_set(repack_toml() + generated_toml(params=glyph))], FONTS)


def test_t7_covers_generated_images() -> None:
    patch_set = generated_set(more="slot = 901\n")
    image, manifest = built_with_fonts(patch_set)
    report = preflight.run(image, BASE, [patch_set], json.dumps(manifest).encode(), FONTS)
    assert t7(report)[0] is Status.PASS
    header = t.Header.read(image, t.table_entry(image, 901))
    last = header.data + header.size - 3  # the last row's final pixel
    tampered = poke(image, last, b"\x12\x34")
    report = preflight.run(tampered, BASE, [patch_set], json.dumps(manifest).encode(), FONTS)
    assert t7(report) == (
        Status.FAIL,
        f"image digits at 0x{FREE:08X} does not decode as derived",
    )


def test_cli_with_generated_images(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    stock = tmp_path / "stock.bin"
    stock.write_bytes(BASE)
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "N.md").write_text("# N\n\n## Verified section\n\n[verified]\n")
    toml = tmp_path / "s.toml"
    toml.write_bytes(
        patch_set_toml(
            base=known_files.sha256(BASE),
            target="display",
            regions=[(BLOCK, BLOCK_END - BLOCK), TABLE_REGION],
            entries=[],
            extra=repack_toml() + generated_toml(),
        )
    )
    assert cli.main(["layout", str(stock), str(toml), "--root", str(ROOT)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["# digits", f"address = 0x{FREE:08X}"]
    sha = out[2].split('"')[1]
    strip = tft_generated.glyph_strip(
        tft_generated.GlyphStrip("saira-italic", 12, "01", 0xFFFFFF, 0), FONTS["saira-italic"]
    )
    assert out[3] == (
        f"# glyph i at x = i * {strip.cell_width}; {strip.pixmap.width} x "
        f"{strip.pixmap.height}, baseline at row {strip.baseline}"
    )
    keyed = generated_toml(
        params=STRIP.replace("bg = 0x000000", 'bg = "key"'), more='encoding = "keyed-rle"\n'
    )
    keyed_toml = tmp_path / "keyed.toml"
    keyed_toml.write_bytes(toml.read_bytes().replace(generated_toml().encode(), keyed.encode()))
    assert b'bg = "key"' in keyed_toml.read_bytes()
    assert cli.main(["layout", str(stock), str(keyed_toml), "--root", str(ROOT)]) == 0
    assert capsys.readouterr().out.splitlines()[3] == out[3]  # same cells, transparent ground
    assert cli.main(["layout", str(stock), str(toml)]) == 2  # fonts resolve against --root
    assert "Saira-Italic.ttf" in capsys.readouterr().err
    # build and preflight read the fonts under --root too, as the evidence note is
    fonts_dir = tmp_path / "assets" / "fonts" / "saira"
    fonts_dir.mkdir(parents=True)
    for name in ("Saira-Italic.ttf", "Saira-Medium.ttf"):
        (fonts_dir / name).write_bytes((ROOT / "assets" / "fonts" / "saira" / name).read_bytes())
    toml.write_bytes(toml.read_bytes().replace(b'"' + b"0" * 64 + b'"', f'"{sha}"'.encode()))
    out_dir = tmp_path / "out"
    args = ["build", str(stock), str(toml), "-o", str(out_dir), "--root", str(tmp_path)]
    assert cli.main(args) == 0
    capsys.readouterr()
    built_image = next(p for p in out_dir.iterdir() if p.name != "manifest.json")
    check = ["preflight", str(built_image), "--stock", str(stock), "--manifest"]
    check += [str(out_dir / "manifest.json"), str(toml), "--root", str(tmp_path)]
    assert cli.main(check) == 0
    assert capsys.readouterr().out.startswith("## ft991a preflight: PASS\n")


# ------------------------------------------------------------------- display sections


def asm_value(data: str) -> str:
    """A locked sh2a ``asm`` value whose source is the bytes as ``.byte`` data."""
    source = ", ".join(f"0x{b:02x}" for b in bytes.fromhex(data))
    return (
        f'{{ arch = "sh2a", asm = "\\t.byte {source}\\n", bytes = "{data}", '
        'assembler = "GNU assembler (GNU Binutils) 2.43.1" }'
    )


def section_toml(address: int, data: str, *, raw: bool = False, kind: str | None = None) -> str:
    value = f'"{data}"' if raw else asm_value(data)
    return (
        f"[[section]]\naddress = {address}\ndata = {value}\n"
        + ("" if kind is None else f'kind = "{kind}"\n')
        + 'reason = "our table"\nevidence = "notes/N.md#verified-section"\n'
    )


def test_a_display_section_lands_in_freed_space_after_the_repack() -> None:
    size = t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    table = FREE + size
    sha = pinned_sha(image_toml())
    pointer = FREE.to_bytes(4, "big").hex()  # our table points at the derived cell
    patch_set = a_set(
        repack_toml() + image_toml(sha256=sha) + section_toml(table, pointer + "c0ffee00")
    )
    image, manifest = built(patch_set)
    offset = table - t.LOAD_ADDRESS
    assert image[offset : offset + 8] == bytes.fromhex(pointer + "c0ffee00")
    assert image[offset + 8 : BLOCK_END - t.LOAD_ADDRESS] == bytes(BLOCK_END - table - 8)
    assert manifest["images"]["sections"] == [  # type: ignore[index]
        {"patch_set": "test-set", "address": f"0x{table:08X}", "size": 8}
    ]
    assert manifest["sections"] == []
    # code outside the block may point into the section, and T7 says so
    poked = poke(image, 0x0C000100, (table + 4).to_bytes(4, "big"))
    status, detail = t7_of(poked, patch_set)
    assert status is Status.PASS
    assert detail.endswith(
        "land only on derived cells, headers and pixel data or 1 declared section(s)"
    )
    clobbered = poke(image, table + 4, bytes(4))
    assert t7_of(clobbered, patch_set) == (
        Status.FAIL,
        f"section 0x{table:08X} does not hold its 8 declared bytes",
    )
    stray = poke(image, 0x0C000100, (table + 8).to_bytes(4, "big"))
    assert t7_of(stray, patch_set) == (
        Status.FAIL,
        "0x0C000100 points into freed space, not at a derived image or a section",
    )


def test_a_section_alone_in_freed_space() -> None:
    patch_set = a_set(repack_toml() + section_toml(FREE, "0009"))
    image, manifest = built(patch_set)
    assert image[FREE - t.LOAD_ADDRESS :][:2] == b"\x00\x09"
    assert "derived" in manifest["images"]  # type: ignore[operator]


def test_display_sections_are_refused_outside_freed_space() -> None:
    with pytest.raises(
        PatchError, match=rf"^repack test-set 0x{BLOCK:X} overlaps section test-set 0x{FREE - 4:X}$"
    ):
        build.apply_patch_sets(BASE, [a_set(repack_toml() + section_toml(FREE - 4, "00000000"))])
    sha = pinned_sha(image_toml())
    with pytest.raises(
        PatchError, match=r"overlaps section test-set|section test-set .* overlaps image"
    ):
        build.apply_patch_sets(
            BASE, [a_set(repack_toml() + image_toml(sha256=sha) + section_toml(FREE + 8, "00"))]
        )
    beyond = a_set(
        repack_toml() + section_toml(BLOCK_END, "0009"),
        regions=[(BLOCK, BLOCK_END - BLOCK + 2), TABLE_REGION],
    )
    with pytest.raises(
        PatchError,
        match=(
            rf"^test-set: section 0x{BLOCK_END:X}\.\.0x{BLOCK_END + 2:X} is not inside space "
            r"freed by a \[\[repack\]\]$"
        ),
    ):
        build.apply_patch_sets(BASE, [beyond])
    with pytest.raises(PatchSetError, match=r"display section data must be an asm value"):
        a_set(repack_toml() + section_toml(FREE, "0009", raw=True))
    alone = a_set(section_toml(BLOCK, "0009"), regions=[(BLOCK, 4)])
    with pytest.raises(PatchError, match="is not inside space freed by a"):
        build.apply_patch_sets(BASE, [alone])


# ------------------------------------------------- T7: pixel-data pointers and byte tables


def test_t7_allows_a_pointer_at_a_derived_images_pixel_data_only() -> None:
    """Rule 1: a word equal to a derived image's pixel-data address (its header's +16
    word) is a reference to that image, as stock painters' sprite literals are."""
    patch_set = good_set()
    image, _ = built(patch_set)
    data = t.Header.read(image, int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big")).data
    assert t7_of(poke(image, 0x0C000100, data.to_bytes(4, "big")), patch_set)[0] is Status.PASS
    assert t7_of(poke(image, 0x0C000100, (data + 4).to_bytes(4, "big")), patch_set) == (
        Status.FAIL,
        "0x0C000100 points into freed space, not at a derived image or a section",
    )


def test_t7_refuses_a_header_whose_data_pointer_was_moved() -> None:
    """Rule 1 takes the pixel-data address from the layout (``place``: the cell + 4), not
    from the image under test, so a header +16 word moved off it fails."""
    patch_set = good_set()
    image, _ = built(patch_set)
    header = int.from_bytes(image[FREE - t.LOAD_ADDRESS :][:4], "big")
    data = FREE + t.CELL
    assert t.Header.read(image, header).data == data
    status, detail = t7_of(poke(image, header + 16, (data + 4).to_bytes(4, "big")), patch_set)
    assert status is Status.FAIL
    assert f"header data 0x{data + 4:08X} is not 0x{data:08X}" in detail


def _bytes_set(table: int, data: str, kind: str | None) -> PatchSet:
    sha = pinned_sha(image_toml())
    return a_set(repack_toml() + image_toml(sha256=sha) + section_toml(table, data, kind=kind))


def test_t7_skips_the_words_of_a_bytes_section() -> None:
    """Rule 2: a ``kind = "bytes"`` section's words are byte tables, not pointers. Bytes
    that happen to read as an address in freed space pass there and fail in any other
    section."""
    table = FREE + t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    looks_like = (table + 12).to_bytes(4, "big").hex()  # inside freed space, past the section
    as_bytes = _bytes_set(table, looks_like, "bytes")
    assert as_bytes.sections[0].kind == "bytes"
    image, _ = built(as_bytes)
    status, detail = t7_of(image, as_bytes)
    assert status is Status.PASS
    assert detail.endswith(
        f"; bytes section 0x{table:08X} (4 bytes): 1 word(s) read as freed-space addresses, "
        "not checked"
    )
    as_table = _bytes_set(table, looks_like, None)
    image, _ = built(as_table)
    assert t7_of(image, as_table) == (
        Status.FAIL,
        f"0x{table:08X} points into freed space, not at a derived image or a section",
    )


def test_t7_refuses_a_bytes_section_that_holds_a_known_address() -> None:
    """Rule 2 cannot hide a pointer: a bytes section's word equal to a derived cell, header,
    pixel-data address or section start fails."""
    table = FREE + t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    patch_set = _bytes_set(table, "00010203" + FREE.to_bytes(4, "big").hex(), "bytes")
    image, _ = built(patch_set)
    assert t7_of(image, patch_set) == (
        Status.FAIL,
        f"bytes section 0x{table:08X} holds the address 0x{FREE:08X} at 0x{table + 4:08X}",
    )


def t6_of(image: bytes, patch_set: PatchSet) -> tuple[Status, str]:
    inputs = preflight._Inputs(image, BASE, [patch_set], b"", Kind.DISPLAY, ())  # noqa: SLF001
    return preflight._tft_low_window(inputs)  # noqa: SLF001


def test_t6_skips_a_bytes_section_and_says_so() -> None:
    """A mov.l-shaped halfword whose literal lands in the low window warns in an ordinary
    section and is skipped, and counted, in a ``kind = "bytes"`` section."""
    table = FREE + t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    data = "d000000000001234"  # mov.l @(0,PC),r0; its literal 0x00001234
    as_bytes = _bytes_set(table, data, "bytes")
    image, _ = built(as_bytes)
    assert t6_of(image, as_bytes) == (
        Status.PASS,
        (
            "no new mov.l literal in 0x00000000-0x03FFFFFF outside image data"
            f"; bytes section 0x{table:08X} (8 bytes): 1 mov.l-shaped halfword(s) not checked"
        ),
    )
    as_code = _bytes_set(table, data, None)
    image, _ = built(as_code)
    assert t6_of(image, as_code) == (
        Status.WARN,
        (
            f"1 new, review each: mov.l at 0x{table:08X} loads 0x00001234 "
            f"(literal at 0x{table + 4:08X})"
        ),
    )


def test_t6_still_warns_outside_a_bytes_section() -> None:
    """The exemption covers the bytes section only: a load elsewhere still warns, and the
    skip count is still reported."""
    table = FREE + t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    as_bytes = _bytes_set(table, "00010203", "bytes")
    image, _ = built(as_bytes)
    poked = poke(image, 0x0C000200, bytes.fromhex("d000000000001234"))
    assert t6_of(poked, as_bytes) == (
        Status.WARN,
        (
            "1 new, review each: mov.l at 0x0C000200 loads 0x00001234 (literal at 0x0C000204)"
            f"; bytes section 0x{table:08X} (4 bytes): 0 mov.l-shaped halfword(s) not checked"
        ),
    )


def test_section_kind_is_bytes_and_display_only() -> None:
    table = FREE + t.block_size(build.derive(BASE, a_set(image_toml()).images[0]))
    with pytest.raises(PatchSetError, match=r"section\[0\]: kind 'code' is not \"bytes\"$"):
        _bytes_set(table, "00", "code")
    main = section_toml(0x1004, "00", raw=True, kind="bytes")
    with pytest.raises(PatchSetError, match=r"section\[0\]: kind is display-only$"):
        a_set(main, target="main", regions=[(0x1000, 0x100)])
