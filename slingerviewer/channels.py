"""局の一覧。最初から入れておく局は、地デジが宮城県のもの、BS/CSが全国共通。"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass

from .settings import config_dir, write_text

# 放送の種類 → レコーダーでの番号
BANDS = {"地デジ": 2, "BS": 3, "CS": 4}
# 宮城の地デジ: リモコンの番号 → 局の番号(service_id)
MIYAGI = {1: 0x4410, 2: 0x4408, 3: 0x4400, 4: 0x4420, 5: 0x4428, 8: 0x4418}


@dataclass(frozen=True)
class Channel:
    name: str
    digits: str   # 地デジはリモコンの番号、BS/CSは放送の番号
    band: str     # 地デジ / BS / CS

    @property
    def number(self) -> str:
        """番組表の番号。地デジの3桁(031など)はリモコンの番号(3)に、BS/CSは先頭の0なしにする"""
        n = int(self.digits)
        return str(n // 10 if self.band == "地デジ" and len(self.digits) == 3 else n)

    @property
    def service(self) -> tuple[int, int] | None:
        """(放送の種類, 局の番号)。わからなければ None"""
        kind = BANDS.get(self.band)
        if kind is None or not re.fullmatch(r"[0-9]+", self.digits):
            return None
        n = int(self.number)
        if kind != 2:
            return kind, n
        sub = max(int(self.digits[-1]) - 1, 0) if len(self.digits) == 3 else 0
        return (kind, MIYAGI[n] + sub) if n in MIYAGI else None


_PRESETS = {
    "地デジ": "3 NHK総合|2 NHK Eテレ|1 TBCテレビ|4 ミヤギテレビ|5 KHB東日本放送|8 仙台放送",
    "BS": ("101 NHK BS|141 BS日テレ|151 BS朝日|161 BS-TBS|171 BSテレ東|181 BSフジ|191 WOWOWプライム|"
           "192 WOWOWライブ|193 WOWOWシネマ|200 BS10|201 BS10プレミアム|211 BS11|222 BS12 トゥエルビ|"
           "231 放送大学|234 グリーンチャンネル|236 アニマックス|242 J SPORTS 1|243 J SPORTS 2|244 J SPORTS 3|"
           "245 J SPORTS 4|251 BS釣りビジョン|252 WOWOWプラス|255 時代劇専門チャンネル|256 ディズニー・チャンネル|"
           "260 J:COM BS|265 BSよしもと"),
    "CS": ("055 ショップチャンネル|161 QVC|218 東映チャンネル|219 衛星劇場|223 映画・チャンネルNECO|227 ザ・シネマ|"
           "240 ムービープラス|250 スカイA|254 GAORA SPORTS|257 日テレジータス|262 ゴルフネットワーク|"
           "290 TAKARAZUKA SKY STAGE|292 日本映画専門チャンネル|293 ファミリー劇場|294 ホームドラマチャンネル|"
           "295 MONDO TV|296 TBSチャンネル1|297 TBSチャンネル2|298 テレ朝チャンネル1|299 テレ朝チャンネル2|300 日テレプラス|"
           "301 メ〜テレNEXT|305 チャンネル銀河|307 フジテレビONE|308 フジテレビTWO|309 フジテレビNEXT|310 V☆パラダイス|"
           "311 アクションチャンネル|312 Dlife|314 LaLa TV|316 ミステリーチャンネル|317 KBS World|318 Mnet|"
           "321 ミュージック・ジャパンTV|322 スペースシャワーTV|323 MTV|324 ミュージック・エア|325 MUSIC ON! TV|"
           "329 歌謡ポップスチャンネル|330 キッズステーション|331 カートゥーン ネットワーク|333 アニメシアターX(AT-X)|339 ディズニージュニア|"
           "340 ディスカバリーチャンネル|341 アニマルプラネット|342 ヒストリーチャンネル|343 ナショナル ジオグラフィック|349 日テレNEWS24|"
           "351 TBS NEWS|353 BBCニュース|354 CNNj|363 囲碁・将棋チャンネル|800 スポーツライブ+|801 スカチャン1"),
}
PRESETS: list[Channel] = [Channel(name, digits, band) for band, text in _PRESETS.items()
                          for digits, name in (row.split(" ", 1) for row in text.split("|"))]


def channel_name(channels: list[Channel], kind: int, service: int) -> str:
    known = list(channels) + PRESETS
    for want in ((kind, service), (kind, service & 0xFFF8) if kind == 2 else None):
        for c in known:
            if want and c.service == want:
                return c.name
    band = next((b for b, k in BANDS.items() if k == kind), "")
    return f"{band} {service}".strip()


def fold(s: str) -> str:
    """全角と半角、大文字と小文字の違いを無視して比べるための形"""
    return unicodedata.normalize("NFKC", s).lower()


def find_preset(name: str) -> Channel | None:
    def norm(s: str) -> str:
        return re.sub(r"[\s・]", "", fold(s).replace("フジテレビ", "フジ"))
    n = norm(name)
    return next((c for c in PRESETS if norm(c.name) == n), None) if n else None


def load_channels() -> list[Channel]:
    try:
        raw = json.loads((config_dir() / "channels3.json").read_text(encoding="utf-8"))
        return [c for c in (Channel(str(o["name"]), str(o["digits"]), str(o["band"])) for o in raw) if c.service]
    except (OSError, ValueError, KeyError, TypeError):
        return list(PRESETS)


def save_channels(channels: list[Channel]) -> None:
    write_text(config_dir() / "channels3.json",
               json.dumps([asdict(c) for c in channels], ensure_ascii=False, indent=1))
