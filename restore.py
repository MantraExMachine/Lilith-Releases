"""Restore signed 0.8.3 applications from the public 0.8.1 release, without a signing key."""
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
    base, delta = Path("dopamine.apk"), Path("update-dopamine.zip")
    BASE_HASH = "89e0758c26fb30e74b1834c75643bdf6e7cdea5bb7829b6a1190a46bbe17c9eb"
    output = Path("dist/Dopamine-0.8.3.apk")
    need(digest(base) == BASE_HASH, "Wrong 0.8.1 input for dopamine")
    need(digest(delta) == "f4c75bdb8ff84155e4c8c2739e0dff32d8faa76b4eab2de065b1a2debd1f2e68", "Unexpected delta for dopamine")
    output.parent.mkdir(exist_ok=True)
    restore_delta(base, delta, output)
    need(digest(output) == "05c4f9b963c250b5087e35ae35509928b2f1f71386609cad8ba06f31aa61c085", "Unexpected APK")
    print(output, digest(output))

if __name__ == "__main__":
    base, delta = Path("live.apk"), Path("update-live.zip")
    BASE_HASH = "86097f920867984fd64c832133272a47f859e79b370e95cd86f6c6878fe0cd45"
    output = Path("dist/SETA-Live-0.8.3.apk")
    need(digest(base) == BASE_HASH, "Wrong 0.8.1 input for live")
    need(digest(delta) == "35024b15f98e8b5e3e4731ceed7931f3c02822609287304df95a7d745418faf4", "Unexpected delta for live")
    output.parent.mkdir(exist_ok=True)
    restore_delta(base, delta, output)
    need(digest(output) == "daefd847a454cfa4ac66653b030e0e17d863d6e157c35864420eafbcb1ca0434", "Unexpected APK")
    print(output, digest(output))
