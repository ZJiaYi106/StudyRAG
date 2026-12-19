"""在目标文件所在目录写入临时文件，读者只能看到完整的旧版或新版。"""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return default


def write_json(path: str, data) -> None:
    temp = NamedTemporaryFile(
        mode="w", dir=Path(path).parent, encoding="utf-8", delete=False
    )
    try:
        with temp:
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)
