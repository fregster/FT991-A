"""Command-line interface.

``ft991a identify | verify | extract | build | symbols | preflight | images | layout |
release``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ft991a import (
    __version__,
    build,
    display_fw,
    dsp_fw,
    evidence,
    fonts,
    known_files,
    main_fw,
    preflight,
    release,
    sfl2,
    symbols,
    tft_generated,
    tft_images,
)
from ft991a.errors import Ft991aError
from ft991a.patchset import PatchSet

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from ft991a import glyphs


LOGS = Path("docs/bench/logs")


def _is_sfl(raw: bytes) -> bool:
    return raw.startswith(b";")


def _is_tft(raw: bytes) -> bool:
    """A raw TFT image starts with its big-endian reset PC, inside 0x0C000000-0x0CFFFFFF."""
    return raw[:1] == b"\x0c"


def _identify(path: Path) -> int:
    known = known_files.identify(path.read_bytes())
    if known is None:
        print(f"{path}: unknown (not a pinned file)")
        return 1
    print(
        f"{path}: {known.origin} {known.model} {known.kind} {known.name} {known.version}"
        f" - {known.note}"
    )
    return 0


def _verify(path: Path) -> int:
    raw = path.read_bytes()
    if _is_tft(raw):
        return _verify_tft(path, raw)
    if raw.startswith(b"*"):
        salt = sfl2.salt_for(raw)
        newer = sfl2.decode(raw, salt)
        roundtrip = sfl2.encode(newer, salt) == raw
        _, _, value = sfl2.parse_id_line(raw)
        print(
            f"{path}: {salt.model} {newer.tag} ok (newer .SFL), CRC {value:08X}, "
            f"{len(newer.body)} payload bytes, roundtrip {roundtrip}"
        )
    elif _is_sfl(raw):
        main = main_fw.MainFirmware.from_bytes(raw)
        roundtrip = main.to_bytes() == raw
        print(f"{path}: MAIN ok, CHECK SUM {main.computed_checksum():08X}, roundtrip {roundtrip}")
    else:
        dsp = dsp_fw.DspFirmware.from_bytes(raw)
        roundtrip = dsp.to_bytes() == raw
        print(
            f"{path}: DSP ok, checksum {dsp_fw.checksum(raw):08X}, "
            f"entry 0x{dsp.entry_point:08X}, {len(dsp.sections)} sections, roundtrip {roundtrip}"
        )
        for section in dsp.sections:
            print(f"  0x{section.load_address:08X}..0x{section.end:08X}  {len(section.data):#x}")
    return 0 if roundtrip else 1


def _verify_tft(path: Path, raw: bytes) -> int:
    """The TFT image has no checksum (``analysis/tft/NOTES.md`` §1): check what there is."""
    tft = display_fw.DisplayFirmware.from_bytes(raw)
    vectors = (int.from_bytes(raw[:4], "big"), int.from_bytes(raw[4:8], "big"))
    stock_vectors = vectors == preflight.TFT_VECTORS
    known = known_files.identify(raw)
    identity = (
        f"pinned {known.name} {known.version}"
        if known is not None
        else "not a pinned file (a built image: check it with `ft991a preflight` and its manifest)"
    )
    print(
        f"{path}: TFT ok, {len(tft.to_bytes())} bytes, PC 0x{vectors[0]:08X} SP "
        f"0x{vectors[1]:08X} ({'stock' if stock_vectors else 'NOT the stock'} vectors), "
        f"no checksum to verify (the image has none), {identity}"
    )
    return 0 if stock_vectors else 1


def _extract(path: Path, out: Path) -> int:
    raw = path.read_bytes()
    if _is_sfl(raw):
        out.write_bytes(main_fw.MainFirmware.from_bytes(raw).image())
    else:
        dsp = dsp_fw.DspFirmware.from_bytes(raw)
        flat = bytearray(dsp_fw.L2_END - dsp_fw.L2_START)
        for section in dsp.sections:
            offset = section.load_address - dsp_fw.L2_START
            flat[offset : offset + len(section.data)] = section.data
        out.write_bytes(bytes(flat))
    print(f"wrote {out} (local use only: never commit decoded images)")
    return 0


def _fonts(patch_sets: Sequence[PatchSet], root: Path) -> dict[str, glyphs.Font]:
    """The pinned fonts the sets' ``[[generated]]`` records draw with, read from ``root``."""
    names = [
        name
        for p in patch_sets
        for image in p.images
        if image.generator is not None
        for name in tft_generated.fonts_used(image.generator)
    ]
    return fonts.load(root, names)


def _build(base: Path, patch_set_paths: Sequence[Path], out: Path, root: Path) -> int:
    patch_sets = [PatchSet.from_bytes(p.read_bytes(), source=str(p)) for p in patch_set_paths]
    for patch_set in patch_sets:
        evidence.check(patch_set.evidence_links(), root)
    result = build.apply_patch_sets(base.read_bytes(), patch_sets, _fonts(patch_sets, root))
    out.mkdir(parents=True, exist_ok=True)
    (out / result.name).write_bytes(result.image)
    (out / build.MANIFEST_NAME).write_bytes(result.manifest)
    print(f"wrote {out / result.name} sha256 {known_files.sha256(result.image)}")
    print(f"wrote {out / build.MANIFEST_NAME} (local use only: never commit built images)")
    return 0


def _symbols(table_path: Path, firmware_path: Path) -> int:
    table = symbols.SymbolTable.from_bytes(table_path.read_bytes(), source=str(table_path))
    raw = firmware_path.read_bytes()
    if known_files.sha256(raw) != table.base:
        print(f"{firmware_path}: not the base this table describes ({table.base})")
        return 1
    firmware: main_fw.MainFirmware | dsp_fw.DspFirmware = (
        main_fw.MainFirmware.from_bytes(raw)
        if table.target is known_files.Kind.MAIN
        else dsp_fw.DspFirmware.from_bytes(raw)
    )
    problems = table.drift(firmware.read)
    for problem in problems:
        print(f"{table_path}: {problem}")
    hashed = sum(s.sha256 is not None for s in table.symbols)
    print(f"{table_path}: {hashed - len(problems)}/{hashed} hashed symbols match")
    return 1 if problems else 0


def _preflight(
    image: Path, stock: Path, patch_set_paths: Sequence[Path], manifest: Path, root: Path
) -> int:
    patch_sets = [PatchSet.from_bytes(p.read_bytes(), source=str(p)) for p in patch_set_paths]
    report = preflight.run(
        image.read_bytes(),
        stock.read_bytes(),
        patch_sets,
        manifest.read_bytes(),
        _fonts(patch_sets, root),
    )
    print(report.to_markdown(image.name, stock.name), end="")
    return 0 if report.passed else 1


def _images(stock: Path) -> int:
    raw = stock.read_bytes()
    known = known_files.identify(raw)
    if known is None or known.kind is not known_files.Kind.DISPLAY:
        print(f"{stock}: not a pinned TFT (display) image", file=sys.stderr)
        return 1
    print("index  type  width x height  bytes  data sha256")
    for index, address in tft_images.entries(raw):
        image = tft_images.read_image(raw, address)
        header = image.header
        print(
            f"{index:5}  {header.type:4}  {header.width:5} x {header.height:<6}  "
            f"{header.size:6}  {image.sha256}"
        )
    return 0


def _layout(base: Path, patch_set_paths: Sequence[Path], root: Path) -> int:
    patch_sets = [PatchSet.from_bytes(p.read_bytes(), source=str(p)) for p in patch_set_paths]
    loaded = _fonts(patch_sets, root)
    images = {image.name: image for p in patch_sets for image in p.images}
    for name, address, sha256 in build.layout(base.read_bytes(), patch_sets, loaded):
        print(f'# {name}\naddress = 0x{address:08X}\nsha256 = "{sha256}"')
        generator = images[name].generator
        if isinstance(generator, tft_generated.GlyphStrip):
            key = build.drawn_key(images[name])
            strip = tft_generated.glyph_strip(generator, loaded[generator.font], key)
            print(
                f"# glyph i at x = i * {strip.cell_width}; {strip.pixmap.width} x "
                f"{strip.pixmap.height}, baseline at row {strip.baseline}"
            )
    return 0


_ROOT_HELP = "repository root that evidence links and fonts resolve against (default: .)"


def _reader(root: Path) -> release.Reader:
    def read(path: str) -> bytes | None:
        file = root / path
        return file.read_bytes() if file.is_file() else None

    return read


def _release_products(args: argparse.Namespace) -> tuple[release.Product, ...]:
    products = release.load_products(args.products.read_text(encoding="utf-8"))
    return release.select(products, args.names)


def _release_check(args: argparse.Namespace) -> int:
    products = _release_products(args)
    found = release.problems(products, _reader(args.root), _logs(args.root))
    for problem in found:
        print(problem)
    blocked = {line.split(":", 1)[0] for line in found}
    for product in products:
        state = "blocked" if f"product {product.name}" in blocked else "ready"
        print(f"{product.name} {product.version} ({product.target}): {state}")
    return 1 if found else 0


def _logs(root: Path) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in (root / LOGS).glob("*.md")}


def _release_bundle(args: argparse.Namespace) -> int:
    read = _reader(args.root)
    if args.ready:
        products = release.ready(_release_products(args), read, _logs(args.root))
        print(f"bundling the ready products: {', '.join(p.name for p in products) or 'none'}")
    elif _release_check(args):
        print("error: not releasable; nothing written", file=sys.stderr)
        return 1
    else:
        products = _release_products(args)
    for product in products:
        for path in product.patch_sets:
            evidence.check(
                PatchSet.from_bytes(args.root.joinpath(path).read_bytes()).evidence_links(),
                args.root,
            )
    files = {
        path: args.root.joinpath(path).read_bytes() for path in release.bundle_paths(products, read)
    }
    files[release.MANIFEST_NAME] = release.manifest(
        products, lambda path: args.root.joinpath(path).read_bytes(), args.version
    )
    zipped = release.bundle(files)
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"ft991a-patches-{args.version}.zip"
    target.write_bytes(zipped)
    print(f"wrote {target} sha256 {known_files.sha256(zipped)}")
    return 0


def _release_build(args: argparse.Namespace) -> int:
    result = release.build_product(args.bundle.read_bytes(), args.product, args.stock.read_bytes())
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / result.name).write_bytes(result.image)
    (args.out / build.MANIFEST_NAME).write_bytes(result.manifest)
    print(f"wrote {args.out / result.name} sha256 {known_files.sha256(result.image)}")
    print(
        f"{args.product}: the SHA-256 matches the release. Compare it with the release notes, "
        "then flash with the official updater (docs/release/README.md)."
    )
    return 0


def _release(args: argparse.Namespace) -> int:
    steps = {"check": _release_check, "bundle": _release_bundle, "build": _release_build}
    return steps[args.release_command](args)


def _release_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    release_cmd = commands.add_parser(
        "release", help="check, bundle or build released products (docs/release/README.md)"
    )
    steps = release_cmd.add_subparsers(dest="release_command", required=True)
    for name, text in (
        ("check", "say which products can be released (bench logs, patch sets, pairings)"),
        ("bundle", "write the release bundle zip (refuses unless check passes)"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("names", nargs="*", help="products to include (default: all)")
        step.add_argument("--products", type=Path, default=Path("release/products.toml"))
        step.add_argument("--root", type=Path, default=Path(), help="repository root")
        if name == "bundle":
            step.add_argument("--version", default=__version__, help="release version")
            step.add_argument("-o", "--out", type=Path, default=Path("dist"))
            step.add_argument(
                "--ready",
                action="store_true",
                help="bundle only the products that are ready (none: a tools-only release)",
            )
    build_step = steps.add_parser(
        "build", help="build a released product from the bundle and your own stock file"
    )
    build_step.add_argument("bundle", type=Path, help="ft991a-patches-<version>.zip")
    build_step.add_argument("product", help="the product name")
    build_step.add_argument("--stock", type=Path, required=True, help="your official stock file")
    build_step.add_argument("-o", "--out", type=Path, default=Path("build"))


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser (exposed for testing and documentation)."""
    parser = argparse.ArgumentParser(prog="ft991a", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    identify = commands.add_parser("identify", help="identify files by pinned SHA-256")
    identify.add_argument("files", nargs="+", type=Path)

    verify = commands.add_parser(
        "verify", help="validate structure and checksums, and check byte-exact re-encoding"
    )
    verify.add_argument("files", nargs="+", type=Path)

    extract = commands.add_parser(
        "extract", help="write the flat memory image (MAIN: 512 KiB flash; DSP: 256 KiB L2)"
    )
    extract.add_argument("file", type=Path)
    extract.add_argument("out", type=Path)

    build_cmd = commands.add_parser(
        "build", help="apply patch sets to a pinned stock file; write the image and manifest.json"
    )
    build_cmd.add_argument("base", type=Path, help="the stock file the patch sets name")
    build_cmd.add_argument("patch_sets", nargs="+", type=Path, metavar="patch_set")
    build_cmd.add_argument(
        "-o", "--out", type=Path, default=Path("build"), help="output directory (default: build)"
    )
    build_cmd.add_argument("--root", type=Path, default=Path(), help=_ROOT_HELP)

    symbols_cmd = commands.add_parser(
        "symbols", help="check a symbol table's hashes against its stock image"
    )
    symbols_cmd.add_argument("table", type=Path, help="re/symbols/<target>.toml")
    symbols_cmd.add_argument("firmware", type=Path, help="the stock file the table names")

    preflight_cmd = commands.add_parser(
        "preflight",
        help="check a built image before it is flashed; print a Markdown report for the bench log",
        description="Exit status: 0 every check passed (warnings allowed), 1 a check failed, "
        "2 the inputs could not be read.",
    )
    preflight_cmd.add_argument("image", type=Path, help="the built image to be flashed")
    preflight_cmd.add_argument(
        "--stock", type=Path, required=True, help="the stock file the patch sets name"
    )
    preflight_cmd.add_argument(
        "--manifest", type=Path, required=True, help="the manifest.json written with the image"
    )
    preflight_cmd.add_argument("patch_sets", nargs="+", type=Path, metavar="patch_set")
    preflight_cmd.add_argument("--root", type=Path, default=Path(), help=_ROOT_HELP)

    images_cmd = commands.add_parser(
        "images", help="list the TFT image table: index, type, size and the data's SHA-256"
    )
    images_cmd.add_argument("stock", type=Path, help="the stock TFT file")

    layout_cmd = commands.add_parser(
        "layout",
        help="print the address and sha256 each [[image]] and [[generated]] record needs "
        "(first fit in freed space)",
    )
    layout_cmd.add_argument("base", type=Path, help="the stock file the patch sets name")
    layout_cmd.add_argument("patch_sets", nargs="+", type=Path, metavar="patch_set")
    layout_cmd.add_argument("--root", type=Path, default=Path(), help=_ROOT_HELP)

    _release_parser(commands)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit status."""
    args = build_parser().parse_args(argv)
    commands: dict[str, Callable[[argparse.Namespace], int]] = {
        "identify": lambda a: max(_identify(path) for path in a.files),
        "verify": lambda a: max(_verify(path) for path in a.files),
        "extract": lambda a: _extract(a.file, a.out),
        "build": lambda a: _build(a.base, a.patch_sets, a.out, a.root),
        "symbols": lambda a: _symbols(a.table, a.firmware),
        "preflight": lambda a: _preflight(a.image, a.stock, a.patch_sets, a.manifest, a.root),
        "images": lambda a: _images(a.stock),
        "layout": lambda a: _layout(a.base, a.patch_sets, a.root),
        "release": _release,
    }
    try:
        return commands[args.command](args)
    except (Ft991aError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
