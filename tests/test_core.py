"""通信をしない部分の試験。  python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["SLINGERVIEWER_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parents[1]))

from slingerviewer import channels, recorder  # noqa: E402
from slingerviewer.settings import Settings, config_dir  # noqa: E402

START = 1798142400   # 2026-12-25 05:00 JST


class Core(unittest.TestCase):
    def test_span(self):
        self.assertEqual(recorder.span(START, 1800), "12/25(金) 5:00〜5:30")

    def test_channels(self):
        c = channels.Channel
        self.assertEqual(c("a", "3", "地デジ").service, (2, 0x4400))
        self.assertEqual(c("a", "031", "地デジ").service, (2, 0x4400))
        self.assertEqual(c("a", "032", "地デジ").service, (2, 0x4401))
        self.assertEqual(c("a", "055", "CS").service, (4, 55))
        self.assertIsNone(c("a", "9", "地デジ").service)
        self.assertIsNone(c("a", "x", "BS").service)
        self.assertEqual(len(channels.PRESETS), 86)
        self.assertTrue(all(x.service for x in channels.PRESETS))
        self.assertEqual(channels.channel_name([], 2, 0x4401), "NHK総合")
        self.assertEqual(channels.find_preset("フジONE").digits, "307")

    def test_series(self):
        t = recorder.series_title
        self.assertEqual(t("[初]NFL on 日テレジータス2026-27 WEEK15(2)編集版"), t("[生]NFL on 日テレジータス2026-27 WEEK15(2) ライオンズ"))
        self.assertEqual(t("魔術師クノンは見えている #01"), "魔術師クノンは見えている")
        self.assertEqual(t("【ホークス PICK UP GAME 2026】5.24"), "【ホークス PICK UP GAME 2026】")

    def test_elements(self):
        r = recorder.Reservation("", "A&B", START, 1800, (2, 0x4400), ",,0x4400,0x587", "230", "1", "HDD")
        x = recorder.elements(r)
        self.assertIn("<title>A&amp;B</title><scheduledStartDateTime>2026-12-25T05:00:00+09:00</scheduledStartDateTime>", x)
        self.assertIn('channelType="2">0x4400<', x)
        self.assertEqual(r.event, 0x587)

    def test_wake(self):
        p = recorder.magic("3C:07:71:00:00:01")
        self.assertEqual((len(p), p[:12]), (102, b"\xff" * 6 + bytes.fromhex("3c0771000001")))
        saved, calls, asleep = [], [], [True]
        r = recorder.Recorder(lambda: "127.0.0.1:9", lambda: "3C:07:71:00:00:01", saved.append, lambda: calls.append("起こす"))

        def request(path, body, action):
            calls.append(action.partition("#")[2].strip('"'))
            if asleep[0]:
                raise recorder.Asleep("眠っている")
            return "<Result>&lt;macAddress&gt;3C:07:71:00:00:02&lt;/macAddress&gt;" \
                   "&lt;wirelessMacAddress&gt;00:00:00:00:00:00&lt;/wirelessMacAddress&gt;</Result>"

        def wake(ip, port, mac):
            asleep[0] = False
            return True
        r._request = request
        old, recorder.wake = recorder.wake, wake
        try:
            r.press("X")
        finally:
            recorder.wake = old
        self.assertEqual(calls, ["X_InputRemoteKey", "起こす", "X_InputRemoteKey", "X_GetPrivateIp"])
        self.assertEqual(saved, ["3C:07:71:00:00:02"])

    def test_settings_ignore_broken(self):
        f = config_dir() / "settings.json"
        f.write_text('{"port": "x", "host": "1.2.3.4", "nazo": 1}', encoding="utf-8")
        s = Settings.load()
        self.assertEqual((s.port, s.host), (8080, "1.2.3.4"))
        f.write_text("こわれた", encoding="utf-8")
        self.assertEqual(Settings.load().port, 8080)
        f.unlink()


if __name__ == "__main__":
    unittest.main()
