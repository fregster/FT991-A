"""Release bundles: tools and patch sets only, built by the user from their own stock files.

See ``docs/adr/0008-release-bundle.md``. A **product** is one image a user can build: a
target, an ordered list of patch sets, and the SHA-256 of the image they produce from the
pinned stock file. Products are listed in ``release/products.toml``.

- :func:`problems` says why products cannot be released yet: a missing or invalid patch
  set, a missing bench log with ``Result: PASS``, or a required product left out.
- :func:`bundle` writes the zip a release ships: ``release-manifest.json`` plus the patch
  sets and documents, each checked to be UTF-8 text that is not a pinned file, and the
  pinned OFL fonts that generated TFT images draw with (ADR 0010), each checked against
  its pin. It never contains an image.
- :func:`build_product` is the user's side: it rebuilds a product from the bundle and the
  user's stock file, and refuses unless every hash matches the manifest.

This module returns bytes; the CLI does the file I/O.
"""

from __future__ import annotations

import io
import json
import re
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Final

from ft991a import build, fonts, known_files, tft_generated
from ft991a.errors import Ft991aError
from ft991a.patchset import PatchSet

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence


#: Reads a repository file by its relative path; ``None`` if it does not exist.
type Reader = Callable[[str], bytes | None]


class ReleaseError(Ft991aError):
    """A product list, manifest or bundle is invalid, or a release build is refused."""


#: Version of the ``release-manifest.json`` layout and of ``products.toml``.
FORMAT: Final = 1
MANIFEST_NAME: Final = "release-manifest.json"
#: Documents every bundle carries, besides the patch sets and their READMEs.
DOCUMENTS: Final = ("SAFETY.md", "docs/release/README.md")
#: The only text file types a bundle may hold (``.txt`` for font licences).
BUNDLE_SUFFIXES: Final = frozenset({".toml", ".md", ".json", ".txt"})
#: The one binary type a bundle may hold: a pinned font, at its pinned path (ADR 0010).
FONT_SUFFIX: Final = ".ttf"
#: The files that go with a font, next to it, when they exist: its licence and README.
FONT_COMPANIONS: Final = ("OFL.txt", "README.md")
MAX_FILE_BYTES: Final = 256 * 1024
#: The fixed timestamp of every zip entry, so a bundle is reproducible.
ZIP_TIME: Final = (1980, 1, 1, 0, 0, 0)

_TARGETS: Final = {
    k.value: k for k in (known_files.Kind.MAIN, known_files.Kind.DSP, known_files.Kind.DISPLAY)
}
_NAME: Final = re.compile(r"[a-z][a-z0-9-]*")
_SEMVER: Final = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_PASS: Final = re.compile(r"^Result:[ \t]+PASS[ \t]*$", re.MULTILINE)
_KEYS: Final = frozenset(
    {"name", "version", "description", "target", "patch_sets", "output_sha256", "bench", "requires"}
)


@dataclass(frozen=True, slots=True)
class Product:
    """One image a release lets users build."""

    name: str
    version: str
    description: str
    target: known_files.Kind
    patch_sets: tuple[str, ...]
    output_sha256: str
    bench: tuple[str, ...]
    requires: tuple[str, ...]


def _fail(where: str, why: str) -> ReleaseError:
    return ReleaseError(f"{where}: {why}")


def _text(table: Mapping[str, object], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise _fail(where, f"{key} must be non-empty text")
    return value


def _names(table: Mapping[str, object], key: str, where: str) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _fail(where, f"{key} must be a list of text")
    if len(set(value)) != len(value):
        raise _fail(where, f"{key} lists an entry twice")
    return tuple(value)


def _path(text: str, where: str) -> str:
    path = PurePosixPath(text)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".toml" or str(path) != text:
        raise _fail(where, f"patch set {text!r} must be a plain relative path to a .toml file")
    return text


def _product(table: object, index: int) -> Product:
    where = f"product {index + 1}"
    if not isinstance(table, dict):
        raise _fail(where, "must be a table")
    if unknown := sorted(set(table) - _KEYS):
        raise _fail(where, f"unknown keys {unknown}")
    name = _text(table, "name", where)
    if not _NAME.fullmatch(name):
        raise _fail(where, f"name {name!r} must be lower-case letters, digits and hyphens")
    where = f"product {name}"
    version = _text(table, "version", where)
    if not _SEMVER.fullmatch(version):
        raise _fail(where, f"version {version!r} is not MAJOR.MINOR.PATCH")
    target = _text(table, "target", where)
    if target not in _TARGETS:
        raise _fail(where, f"target {target!r} is not one of {sorted(_TARGETS)}")
    output = _text(table, "output_sha256", where)
    if not _SHA256.fullmatch(output):
        raise _fail(where, "output_sha256 must be 64 lower-case hex digits")
    patch_sets = tuple(_path(p, where) for p in _names(table, "patch_sets", where))
    if not patch_sets:
        raise _fail(where, "needs at least one patch set")
    bench, requires = _names(table, "bench", where), _names(table, "requires", where)
    for key, value in [("bench", v) for v in bench] + [("requires", v) for v in requires]:
        if not _NAME.fullmatch(value):
            raise _fail(where, f"{key} entry {value!r} is not an id")
    return Product(
        name=name,
        version=version,
        description=_text(table, "description", where),
        target=_TARGETS[target],
        patch_sets=patch_sets,
        output_sha256=output,
        bench=bench,
        requires=requires,
    )


def load_products(text: str) -> tuple[Product, ...]:
    """Parse ``release/products.toml``.

    Raises:
        ReleaseError: the file is not valid TOML, has the wrong format, or a product is
            malformed, listed twice or requires a product that is not listed.
    """
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        msg = f"products: not valid TOML: {exc}"
        raise ReleaseError(msg) from exc
    if document.get("format") != FORMAT or set(document) - {"format", "product"}:
        msg = f"products: expected format = {FORMAT} and [[product]] tables only"
        raise ReleaseError(msg)
    raw = document.get("product", [])
    products = tuple(_product(table, i) for i, table in enumerate(raw))
    names = [p.name for p in products]
    if len(set(names)) != len(names):
        msg = "products: a name is listed twice"
        raise ReleaseError(msg)
    for product in products:
        if missing := sorted(set(product.requires) - set(names)):
            msg = f"product {product.name}: requires unknown products {missing}"
            raise ReleaseError(msg)
    return products


def select(products: Sequence[Product], names: Sequence[str]) -> tuple[Product, ...]:
    """The products called ``names``, in list order; every product if ``names`` is empty.

    Raises:
        ReleaseError: a name is not a listed product.
    """
    if missing := sorted(set(names) - {p.name for p in products}):
        msg = f"no such products: {missing}"
        raise ReleaseError(msg)
    return tuple(p for p in products if not names or p.name in names)


def _patch_set(product: Product, path: str, raw: bytes) -> PatchSet:
    try:
        patch_set = PatchSet.from_bytes(raw, source=path)
    except Ft991aError as exc:
        msg = f"product {product.name}: {exc}"
        raise ReleaseError(msg) from exc
    if patch_set.target is not product.target:
        msg = f"product {product.name}: {path} targets {patch_set.target}, not {product.target}"
        raise ReleaseError(msg)
    return patch_set


def _log_of(procedure: str, file_name: str) -> bool:
    return (
        re.fullmatch(rf"{re.escape(procedure)}-\d{{4}}-\d{{2}}-\d{{2}}(-\d+)?\.md", file_name)
        is not None
    )


def _product_problems(
    product: Product, names: set[str], read: Reader, passed: set[str]
) -> list[str]:
    where = f"product {product.name}"
    found: list[str] = []
    bases: set[str] = set()
    for path in product.patch_sets:
        raw = read(path)
        if raw is None:
            found.append(f"{where}: patch set {path} does not exist")
            continue
        try:
            bases.add(_patch_set(product, path, raw).base)
        except ReleaseError as exc:
            found.append(str(exc))
    if len(bases) > 1:
        found.append(f"{where}: its patch sets name different bases")
    for procedure in product.bench:
        if read(f"docs/bench/{procedure}.md") is None:
            found.append(f"{where}: bench procedure {procedure} does not exist")
        elif not any(_log_of(procedure, n) for n in passed):
            found.append(f"{where}: no bench log of {procedure} with Result: PASS")
    found.extend(
        f"{where}: requires {other}, which is not in this release"
        for other in product.requires
        if other not in names
    )
    return found


def _passed(bench_logs: Mapping[str, str]) -> set[str]:
    return {name for name, text in bench_logs.items() if _PASS.search(text)}


def problems(
    products: Sequence[Product],
    read: Reader,
    bench_logs: Mapping[str, str],
) -> list[str]:
    """Why ``products`` cannot be released together; an empty list means they can.

    Args:
        products: the products of the release.
        read: returns a repository file's bytes by its relative path, or ``None``.
        bench_logs: every committed bench log, file name (``<procedure>-<date>.md``) to text.
    """
    names, passed = {p.name for p in products}, _passed(bench_logs)
    return [line for p in products for line in _product_problems(p, names, read, passed)]


def ready(
    products: Sequence[Product],
    read: Reader,
    bench_logs: Mapping[str, str],
) -> tuple[Product, ...]:
    """The products that can be released together: drop blocked ones until none is left.

    Dropping a product can block another that requires it, so this repeats until stable.
    The result may be empty: a release of the tools alone.
    """
    chosen, passed = tuple(products), _passed(bench_logs)
    while True:
        names = {p.name for p in chosen}
        kept = tuple(p for p in chosen if not _product_problems(p, names, read, passed))
        if kept == chosen:
            return kept
        chosen = kept


def manifest(products: Sequence[Product], read: Callable[[str], bytes], version: str) -> bytes:
    """The canonical ``release-manifest.json`` for ``products``.

    Raises:
        ReleaseError: a patch set is invalid or its target does not match the product.
    """
    entries = []
    for product in products:
        patch_sets = [_patch_set(product, p, read(p)) for p in product.patch_sets]
        entry: dict[str, object] = {
            "name": product.name,
            "version": product.version,
            "description": product.description,
            "target": product.target.value,
            "base_sha256": patch_sets[0].base,
            "patch_sets": [
                {"path": path, "sha256": ps.sha256}
                for path, ps in zip(product.patch_sets, patch_sets, strict=True)
            ],
            "output_sha256": product.output_sha256,
            "bench": list(product.bench),
            "requires": list(product.requires),
        }
        if used := fonts_used(patch_sets):
            entry["fonts"] = [{"name": f.name, "path": f.path, "sha256": f.sha256} for f in used]
        entries.append(entry)
    document = {"format": FORMAT, "version": version, "products": entries}
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def fonts_used(patch_sets: Sequence[PatchSet]) -> tuple[fonts.FontFile, ...]:
    """The pinned fonts the sets' ``[[generated]]`` images draw with, by name.

    Raises:
        FormatError: a set names a font that is not pinned.
    """
    names = {
        name
        for patch_set in patch_sets
        for image in patch_set.images
        if image.generator is not None
        for name in tft_generated.fonts_used(image.generator)
    }
    return tuple(fonts.pinned(name) for name in sorted(names))


def bundle_paths(products: Sequence[Product], read: Reader) -> list[str]:
    """Every file a bundle of ``products`` carries, except the manifest, sorted.

    That is the documents, each patch set and its README, and every pinned font the
    patch sets draw with, with the licence and README next to it.
    """
    paths = set(DOCUMENTS)
    for product in products:
        sets = []
        for path in product.patch_sets:
            paths.add(path)
            readme = str(PurePosixPath(path).parent / "README.md")
            if read(readme) is not None:
                paths.add(readme)
            raw = read(path)
            if raw is not None:
                sets.append(PatchSet.from_bytes(raw, source=path))
        for font in fonts_used(sets):
            paths.add(font.path)
            for name in FONT_COMPANIONS:
                companion = str(PurePosixPath(font.path).parent / name)
                if read(companion) is not None:
                    paths.add(companion)
    return sorted(paths)


def _check_font(path: str, raw: bytes) -> None:
    pins = [f for f in fonts.FONTS if f.path == path]
    if not pins or known_files.sha256(raw) != pins[0].sha256:
        msg = f"{path}: a {FONT_SUFFIX} file in a bundle must be a pinned font at its pinned path"
        raise ReleaseError(msg)


def _check_file(path: str, raw: bytes) -> None:
    suffix = PurePosixPath(path).suffix
    if suffix == FONT_SUFFIX:
        _check_font(path, raw)
        return
    if suffix not in BUNDLE_SUFFIXES:
        msg = f"{path}: only {sorted(BUNDLE_SUFFIXES)} files and pinned fonts may go in a bundle"
        raise ReleaseError(msg)
    if len(raw) > MAX_FILE_BYTES:
        msg = f"{path}: larger than {MAX_FILE_BYTES} bytes"
        raise ReleaseError(msg)
    if known_files.identify(raw) is not None:
        msg = f"{path}: matches a pinned firmware or tool SHA-256"
        raise ReleaseError(msg)
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        msg = f"{path}: not UTF-8 text"
        raise ReleaseError(msg) from exc


def bundle(files: Mapping[str, bytes]) -> bytes:
    """A reproducible zip of ``files`` (path to bytes), after checking every file.

    Raises:
        ReleaseError: a file is not a ``.toml``, ``.md``, ``.json`` or ``.txt`` UTF-8 text
            file or a pinned font at its pinned path, is larger than
            :data:`MAX_FILE_BYTES`, or is a pinned firmware or tool file.
    """
    if MANIFEST_NAME not in files:
        msg = f"a bundle needs {MANIFEST_NAME}"
        raise ReleaseError(msg)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            _check_file(path, files[path])
            info = zipfile.ZipInfo(path, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[path])
    return out.getvalue()


def _member(archive: zipfile.ZipFile, path: str) -> bytes:
    try:
        info = archive.getinfo(path)
    except KeyError as exc:
        msg = f"the bundle has no {path}"
        raise ReleaseError(msg) from exc
    if info.file_size > MAX_FILE_BYTES:
        msg = f"{path} in the bundle is larger than {MAX_FILE_BYTES} bytes"
        raise ReleaseError(msg)
    return archive.read(info)


def _entry(document: object, name: str) -> dict[str, object]:
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        msg = f"{MANIFEST_NAME}: expected an object with format {FORMAT}"
        raise ReleaseError(msg)
    products = document.get("products")
    found = (
        [p for p in products if isinstance(p, dict) and p.get("name") == name]
        if isinstance(products, list)
        else []
    )
    if len(found) != 1:
        msg = f"{MANIFEST_NAME}: no product {name!r}"
        raise ReleaseError(msg)
    return found[0]


def _recorded(entry: Mapping[str, object]) -> tuple[str, str, list[tuple[str, str]]]:
    base, output, raw = (
        entry.get("base_sha256"),
        entry.get("output_sha256"),
        entry.get("patch_sets"),
    )
    pairs = (
        [(p.get("path"), p.get("sha256")) for p in raw if isinstance(p, dict)]
        if isinstance(raw, list)
        else []
    )
    texts = [base, output, *(v for pair in pairs for v in pair)]
    if not pairs or not all(isinstance(v, str) for v in texts):
        msg = f"{MANIFEST_NAME}: product {entry.get('name')!r} is malformed"
        raise ReleaseError(msg)
    return str(base), str(output), [(str(p), str(s)) for p, s in pairs]


def _fonts(entry: Mapping[str, object]) -> list[tuple[str, str]]:
    """The recorded fonts of a manifest entry, as (name, path); each must be a pin."""
    raw = entry.get("fonts", [])
    items = raw if isinstance(raw, list) else [None]
    pins = {(f.name, f.path, f.sha256): (f.name, f.path) for f in fonts.FONTS}
    found = []
    for item in items:
        key = (
            (item.get("name"), item.get("path"), item.get("sha256"))
            if isinstance(item, dict)
            else None
        )
        if key not in pins:
            msg = f"{MANIFEST_NAME}: product {entry.get('name')!r} records an unpinned font"
            raise ReleaseError(msg)
        found.append(pins[key])
    return found


def build_product(bundle_zip: bytes, name: str, stock: bytes) -> build.BuildResult:
    """Build product ``name`` from a release bundle and the user's own stock file.

    Raises:
        ReleaseError: the bundle or manifest is malformed; the stock file, a patch set or
            the built image does not have the SHA-256 the manifest records.
        PatchError, PatchSetError, FormatError: the build itself is refused, or a
            font in the bundle is not its pinned file.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(bundle_zip))
    except zipfile.BadZipFile as exc:
        msg = f"not a release bundle: {exc}"
        raise ReleaseError(msg) from exc
    with archive:
        try:
            document = json.loads(_member(archive, MANIFEST_NAME))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            msg = f"{MANIFEST_NAME}: not valid JSON"
            raise ReleaseError(msg) from exc
        entry = _entry(document, name)
        base, output, recorded = _recorded(entry)
        if (digest := known_files.sha256(stock)) != base:
            msg = f"the stock file's SHA-256 is {digest}; product {name} needs {base}"
            raise ReleaseError(msg)
        patch_sets = []
        for path, sha in recorded:
            raw = _member(archive, path)
            if known_files.sha256(raw) != sha:
                msg = f"{path} in the bundle does not have the SHA-256 the manifest records"
                raise ReleaseError(msg)
            patch_sets.append(PatchSet.from_bytes(raw, source=path))
        loaded = {font: fonts.parse(font, _member(archive, path)) for font, path in _fonts(entry)}
    result = build.apply_patch_sets(stock, patch_sets, loaded)
    if (digest := known_files.sha256(result.image)) != output:
        msg = f"the built image's SHA-256 is {digest}, not the released {output}: do not flash it"
        raise ReleaseError(msg)
    return result
