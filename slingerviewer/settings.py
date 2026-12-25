"""設定の保存。以前の版(赤外線)の config.json / channels.json には触れず、別のファイルを使う。"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "SlingerViewer"


def config_dir() -> Path:
    """SLINGERVIEWER_HOME は試験用(本来の設定を汚さない)"""
    own = os.environ.get("SLINGERVIEWER_HOME")
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    d = Path(own) if own else Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_text(path: Path, text: str) -> None:
    """途中で止まっても壊れたファイルを残さない"""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


@dataclass
class Settings:
    host: str = ""
    away_host: str = ""   # 外出先用(PCのTailscale経由)。自宅につながらないときに試す
    port: int = 8080
    stream_path: str = "/slingbox/Main"
    low_stream_path: str = "/slingbox/Low"
    data_saver: bool = False
    caching_ms: int = 1000
    recorder_host: str = ""
    recorder_mac: str = ""   # 眠ったレコーダーを起こすのに使う。つながったときに自動で覚える
    # 画面の状態
    channel_band: str = "地デジ"
    collapsed: bool = False
    aspect: str = "16:9"
    audio_delay_ms: int = 0
    volume: int = 100
    muted: bool = False

    def path(self) -> str:
        p = self.low_stream_path if self.data_saver and self.low_stream_path.strip() else self.stream_path
        return p if p.startswith("/") else "/" + p

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            raw = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        for k, v in raw.items() if isinstance(raw, dict) else ():
            # 形の違う値は捨てて、初期値のままにする
            if k in cls.__dataclass_fields__ and type(v) is type(getattr(s, k)):
                setattr(s, k, v)
        return s

    def save(self) -> None:
        write_text(config_dir() / "settings.json", json.dumps(asdict(self), ensure_ascii=False, indent=2))
