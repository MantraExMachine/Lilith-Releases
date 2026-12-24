"""Раскрытие автономного комплекта Lilith Core 0.8.1. Python 3.10+."""
import argparse
import filecmp
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile

REPO = "MantraExMachine/Lilith-Releases"
VERSION = "0.8.1"
TAG = "v" + VERSION
CORE = "Lilith-Core-" + VERSION + ".apk"
INDEX = "seta-catalog.json"
IDS = ("dopamine", "live", "bridge", "studio", "coach")
BUNDLE = "assets/bundle/"
MAX_BYTES = 2 * 1024**3
PINNED_CORE_SHA256 = "4cc023a6dd838a74d1084dbe38d7f19c4f65c0ebe7686bfd5971e08165c917f5"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def check_apk(archive):
    # Structural sanity only. The optional release pin identifies the trusted
    # Core, and the index and recipes identify the exact signed module bytes.
    require("AndroidManifest.xml" in archive.namelist(), "Отсутствует AndroidManifest.xml")
    archive.fp.seek(archive.start_dir - 16)
    require(archive.fp.read(16) == b"APK Sig Block 42", "Отсутствует блок подписи APK")


def read_exact(stream, size):
    part = stream.read(size)
    require(len(part) == size, "Оборванный блок комплекта")
    return part


def restore(archive, item, path):
    """Stream the LCB1 recipe directly out of the signed Core. No APK rebuilding."""
    folder = BUNDLE + "data/"
    digest = hashlib.sha256()
    with archive.open(folder + path.name + ".recipe") as recipe, path.open("xb") as apk:
        magic, size, expected = struct.unpack(">4sQ32s", read_exact(recipe, 44))
        require(magic == b"LCB1" and size == item["bytes"] and expected.hex() == item["sha256"],
                "Описание модуля расходится с каталогом: " + path.name)
        remaining = size
        while remaining:
            n, = struct.unpack(">i", read_exact(recipe, 4))
            require(0 < abs(n) <= min(remaining, 4 * 1024**2), "Неверная длина блока")
            if n > 0:
                data = read_exact(recipe, n)
            else:
                key = read_exact(recipe, 32)
                info = archive.getinfo(folder + key.hex() + ".blk")
                require(info.file_size == -n, "Неверная длина ресурса")
                data = archive.read(info)
                require(hashlib.sha256(data).digest() == key, "Повреждён ресурс комплекта")
            apk.write(data)
            digest.update(data)
            remaining -= len(data)
        require(not recipe.read(1) and digest.digest() == expected, "Ошибка SHA-256: " + path.name)
    with zipfile.ZipFile(path) as module:
        check_apk(module)


def release_info(role):
    frozen = role in ("studio", "bridge")
    return {"packageName": "app.setapublic." + role, "versionCode": 8 if frozen else 9,
            "version": "0.8.0" if frozen else VERSION, "tag": TAG}


def extract(core, stage):
    require(0 < core.stat().st_size <= MAX_BYTES, "Неверный размер Core")
    full = stage / CORE
    shutil.copyfile(core, full)
    checksum = sha(full)
    if PINNED_CORE_SHA256:
        require(checksum == PINNED_CORE_SHA256, "SHA-256 исходного Core не совпадает с выпуском")
    with zipfile.ZipFile(full) as archive:
        check_apk(archive)
        names = archive.namelist()
        require(len(names) == len(set(names)), "Повторяющийся путь в Core")
        info = archive.getinfo(BUNDLE + INDEX)
        require(0 < info.file_size <= 65536, "Неверный размер каталога")
        index = json.loads(archive.read(info))
        modules = index["components"]
        require(type(index["schema"]) is int and index["schema"] == 1
                and isinstance(modules, dict) and set(modules) == set(IDS),
                "В автономном комплекте должны быть ровно пять модулей")
        result = {}
        used = {CORE.lower()}
        for role in IDS:
            item = modules[role]
            expected = release_info(role)
            require(type(item["versionCode"]) is int and all(item[key] == value for key, value in expected.items()),
                    "Неподходящий пакет, версия или тег: " + role)
            name = item["asset"]
            require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,140}\.apk", name)
                    and name.lower() not in used, "Недопустимое или повторяющееся имя APK")
            require(type(item["bytes"]) is int and 0 < item["bytes"] <= MAX_BYTES
                    and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]), "Неверный размер или SHA-256")
            used.add(name.lower())
            restore(archive, item, stage / name)
            result[role] = dict(expected, asset=name, bytes=item["bytes"], sha256=item["sha256"])
    result["core"] = dict(release_info("lilith"), asset=CORE, bytes=full.stat().st_size, sha256=checksum)
    output = {"schema": 1, "components": result}
    (stage / INDEX).write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    return [CORE, *(result[role]["asset"] for role in IDS), INDEX]


def prepare(core, out):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        names = extract(core, stage)
        for name in names:
            dest = out / name
            if dest.is_symlink() or (dest.exists() and
                    (not dest.is_file() or not filecmp.cmp(dest, stage / name, shallow=False))):
                raise ValueError(f"Файл уже существует и отличается: {dest}. Укажите другую папку --out")
        for name in names:
            if not (out / name).exists():
                (stage / name).rename(out / name)
    return names


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("core",type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    for entry in prepare(args.core,args.out):
        print(entry)
