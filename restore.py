"""Restore the signed 0.8.2 game from the public 0.8.1 release, without a signing key."""
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

BASE_HASH = "89e0758c26fb30e74b1834c75643bdf6e7cdea5bb7829b6a1190a46bbe17c9eb"
MAX_SIZE = 256 << 20


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


def payload(src, entry):
    src.seek(entry.header_offset)
    head = src.read(30)
    need(len(head) == 30 and head[:4] == b"PK\x03\x04", "Bad ZIP local header")
    names, extra = struct.unpack_from("<HH", head, 26)
    return entry.header_offset + 30 + names + extra


def copy_bytes(src, dst, count):
    while count:
        block = src.read(min(count, 1 << 20))
        need(block, "Truncated ZIP data")
        dst.write(block)
        count -= len(block)


def restore_delta(base, patch, apk):
    with ZipFile(patch) as archive, ZipFile(base) as old, base.open("rb") as src:
        need(sorted(archive.namelist()) == ["literal.bin", "manifest.json"] and
             archive.getinfo("manifest.json").file_size < 1024**2, "Unexpected delta layout")
        meta = json.loads(archive.read("manifest.json"))
        need(meta["schema"] == "dopamine-082-v1" and meta["base"] == BASE_HASH, "Wrong delta or base")
        size = meta["bytes"]
        need(type(size) is int and 0 < size <= MAX_SIZE and
             archive.getinfo("literal.bin").file_size <= size, "Invalid APK size")
        cursor, seen = 0, set()
        with archive.open("literal.bin") as data, apk.open("xb") as out:
            for start, name in meta["refs"]:
                need(type(start) is int and cursor <= start < size and name not in seen,
                     "Bad stream reference")
                seen.add(name)
                entry = old.getinfo(name)
                need(start + entry.compress_size <= size, "ZIP stream out of range")
                copy_bytes(data, out, start - cursor)
                src.seek(payload(src, entry))
                copy_bytes(src, out, entry.compress_size)
                cursor = start + entry.compress_size
            copy_bytes(data, out, size - cursor)
            need(not data.read(1), "Unused delta bytes")
    need(apk.stat().st_size == size and digest(apk) == meta["sha256"], "Restored APK hash mismatch")


if __name__ == "__main__":
    base, delta = Path("old.apk"), Path("update-082.zip")
    output = Path("dist/Dopamine-0.8.2.apk")
    need(digest(base) == BASE_HASH, "Wrong game")
    need(digest(delta) == "56536022a64d14a16a222704a367e0d4084607bf5af59611d0f6e5089e0f77cd", "Wrong delta")
    output.parent.mkdir(exist_ok=True)
    restore_delta(base, delta, output)
    need(digest(output) == "ae0a2b7fa65f8ba3a099dae14be2ca1f1d080770d74005cf562dcceb012526cb", "Unexpected APK")
    print(output, digest(output))
