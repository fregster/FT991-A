# Semgrep rule tests: run `semgrep --test tools/semgrep/`. Not part of the package.
import struct

# ruleid: struct-explicit-byte-order
struct.pack("I", 1)
# ruleid: struct-explicit-byte-order
struct.unpack_from("=II", b"\0" * 8, 0)
# ruleid: struct-explicit-byte-order
struct.Struct("@H")
# ok: struct-explicit-byte-order
struct.pack("<I", 1)
# ok: struct-explicit-byte-order
struct.Struct(">HH")

# ruleid: int-bytes-explicit-byte-order
int.from_bytes(b"\x01\x02")
# ruleid: int-bytes-explicit-byte-order
(5).to_bytes(4)
# ok: int-bytes-explicit-byte-order
int.from_bytes(b"\x01\x02", "little")
# ok: int-bytes-explicit-byte-order
(5).to_bytes(4, "big")
