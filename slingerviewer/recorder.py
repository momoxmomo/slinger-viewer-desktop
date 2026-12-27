"""ソニーのレコーダー(BDZ)と家のLANで直接やりとりする。予約、録画の一覧、再生、選局、リモコンのキー。

Video & TV SideView と同じ窓口(UPnP の X_ScheduledRecording / X_PvrControl)を使う。
形式は公開プロジェクト hiroaki0923/bdzbridge(MIT)の文書と、BDZ-EW510 での確認による。
どれも時間がかかるので画面のスレッドでは呼ばない。失敗したら Failure(文はそのまま画面に出せる)。
"""
from __future__ import annotations

import html
import http.client
import re
import select
import socket
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .channels import fold

JST = timezone(timedelta(hours=9))
HDD, USB = "HDD", "USBHDD"
MODES = [("100", "DR(放送のまま)"), ("210", "XR"), ("220", "XSR"), ("230", "SR"), ("240", "LSR"), ("250", "LR"),
         ("260", "ER"), ("270", "EER(長時間)")]
DESTS = [(HDD, "レコーダーのHDD"), (USB, "USBのHDD")]
GENRES = ["ニュース・報道", "スポーツ", "情報・ワイドショー", "ドラマ", "音楽", "バラエティ", "映画", "アニメ・特撮",
          "ドキュメンタリー・教養", "劇場・公演", "趣味・教育", "福祉"]

_SCHEDULE = ("urn:schemas-xsrs-org:service:X_ScheduledRecording:2", "/XSRS")
_CONTROL = ("urn:schemas-s-bras-org:service:X_PvrControl:1", "/X_PvrControl")
_XSRS = '<xsrs xmlns="urn:schemas-xsrs-org:metadata-1-0/x_srs/">'


def span(start: int, seconds: int) -> str:
    """例: 12/25(金) 21:00〜22:00"""
    a, b = (datetime.fromtimestamp(t, JST) for t in (start, start + seconds))
    return f"{a.month}/{a.day}({'月火水木金土日'[a.weekday()]}) {a.hour}:{a.minute:02d}〜{b.hour}:{b.minute:02d}"


def _genre(x: str) -> int:
    """ジャンルを GENRES の番号にする。分からなければ -1。

    type="4" はCS放送だけの表(0番台スポーツ、1番台洋画、2番台邦画)で、ふつうの表とは番号の意味が違う。
    """
    m = re.search(r"<genreID([^>]*)>(\d+)</genreID>", x)
    if not m:
        return -1
    major = int(m[2]) // 16
    if 'type="4"' not in m[1]:
        return major
    return {0: 1, 1: 6, 2: 6}.get(major, -1)


class Failure(Exception):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Reservation:
    id: str
    title: str
    start: int
    seconds: int
    channel: tuple[int, int]
    matching: str
    mode: str
    repeat: str
    dest: str
    auto: bool = False
    conflict: bool = False
    recording: bool = False

    @property
    def event(self) -> int | None:
        try:
            return int(self.matching.rsplit(",", 1)[-1].removeprefix("0x"), 16)
        except ValueError:
            return None


@dataclass(frozen=True)
class Recording:
    id: str
    title: str
    start: int
    seconds: int
    channel: tuple[int, int]
    dest: str
    genre: int
    protected: bool
    unwatched: bool
    recording: bool


def mode_name(v: str) -> str:
    return next((n.split("(")[0] for k, n in MODES if k == v), v)


def repeats(start: int) -> list[tuple[str, str]]:
    """毎回録画の選択肢。毎週は、番組の曜日のものだけ"""
    day = datetime.fromtimestamp(start, JST).weekday()
    return [("1", "しない"), ("S001", "番組名で毎回"), (f"w{day + 1}", f"毎週{'月火水木金土日'[day]}曜日"),
            ("w15", "月〜金"), ("w16", "月〜土"), ("d", "毎日")]


def elements(r: Reservation) -> str:
    """予約の中身。要素の順番と、時刻の「+09:00」は、この形でないと断られる"""
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    matching = f'<desiredMatchingID type="SI_PROGRAMID">{e(r.matching)}</desiredMatchingID>' if r.matching else ""
    start = datetime.fromtimestamp(r.start, JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")
    return (f'{_XSRS}<item id="{r.id}"><title>{e(r.title)}</title>'
            f"<scheduledStartDateTime>{start}</scheduledStartDateTime>"
            f"<scheduledDuration>{r.seconds}</scheduledDuration>"
            f"<scheduledConditionID>{r.repeat}</scheduledConditionID>"
            f'<scheduledChannelID broadcastingType="{r.channel[0]}" channelType="2">0x{r.channel[1]:04x}</scheduledChannelID>'
            f"{matching}<desiredQualityMode>{r.mode}</desiredQualityMode><priorityFlag>0</priorityFlag>"
            f"<recordDestinationID>{r.dest}</recordDestinationID>"
            '<portableRecordFile target="preselect" transferPath="none"></portableRecordFile></item></xsrs>')


def series_title(title: str) -> str:
    """シリーズとしてまとめるための、題名の共通部分(話数や副題を除く)"""
    # 先頭の [字] や 【生】 のような短い印は外す。長い 【…】 は番組名そのもの
    t = re.sub(r"^([\[【][^\]】]{1,3}[\]】]\s*)+", "", title).strip()
    if m := re.match(r"【[^】]{4,}】", t):
        return m[0]
    head = re.split(r"[#＃「『▼▽◆★☆]|[（(]?第?\s*[0-9０-９]+\s*[話回夜章)）]|\s(?i:week)\s*[0-9]", t, maxsplit=1)[0]
    head = re.sub(r"\s*[-－〜~]?[0-9０-９]{1,3}\s*$", "", head).strip()
    return head if len(head) >= 3 else t


def series_key(r: Recording) -> tuple:
    return r.channel, re.sub(r"\s+", "", fold(series_title(r.title)))


def _text(x: str, tag: str) -> str:
    m = re.search(rf"(?s)<{tag}(?: [^>]*)?>(.*?)</{tag}>", x)
    return html.unescape(m[1]).strip() if m else ""


def _number(x: str, tag: str) -> int:
    s = _text(x, tag)
    return int(s) if re.fullmatch(r"-?\d+", s) else 0


def _start(x: str) -> int:
    try:
        return int(datetime.strptime(_text(x, "scheduledStartDateTime")[:19], "%Y-%m-%dT%H:%M:%S")
                   .replace(tzinfo=JST).timestamp())
    except ValueError:
        return 0


def _channel(x: str) -> tuple[int, int]:
    m = re.search(r'<scheduledChannelID broadcastingType="(\d+)"[^>]*>0x([0-9a-fA-F]+)<', x)
    return (int(m[1]), int(m[2], 16)) if m else (0, 0)


def client_name() -> str:
    """レコーダーの「登録機器一覧」に出る名前。どの機器か分かるよう、PCの名前(Linuxは機種名)を付ける"""
    name = ""
    if sys.platform.startswith("linux"):   # ホスト名は「fedora」などのままで、見分けられないことがある
        try:
            with open("/sys/class/dmi/id/product_version", encoding="ascii") as f:
                name = f.read()
        except (OSError, ValueError):
            pass
        if not re.search(r"[A-Za-z]{3}", name) or re.search(r"(?i)o\.e\.m|default|not |none|version", name):
            name = ""
    name = re.sub(r"[^A-Za-z0-9 ._-]", "", name or socket.gethostname()).strip()[:24]
    return f"SlingerViewer {name}".strip()


class Recorder:
    def __init__(self, get_host, get_mac=lambda: "", set_mac=lambda mac: None, waking=lambda: None):
        """get_mac / set_mac: 起こす合図に使うMACの読み書き。waking: 起こし始めたときに呼ぶ"""
        self._get_host, self._get_mac, self._set_mac, self._waking = get_host, get_mac, set_mac, waking
        self._learned = False
        self._on_at = -99.0

    # -------------------------------------------------- 予約
    def reservations(self) -> list[Reservation]:
        return sorted((Reservation(
            i, _text(x, "title"), _start(x), _number(x, "scheduledDuration"), _channel(x), _text(x, "desiredMatchingID"),
            _text(x, "desiredQualityMode"), _text(x, "scheduledConditionID"), _text(x, "recordDestinationID"),
            _text(x, "reservationCreatorID") == "1100", _text(x, "conflictID") not in ("", "0"),
            _text(x, "recordingFlag") == "1") for i, x in self._items("X_GetRecordScheduleList")), key=lambda r: r.start)

    def save(self, r: Reservation) -> None:
        """id が空なら新しく作る。入っていれば、その予約を変える"""
        self._call(_SCHEDULE, "X_UpdateRecordSchedule" if r.id else "X_CreateRecordSchedule", Elements=elements(r))

    def cancel(self, r: Reservation) -> None:
        """消す直前に一覧を読み直す。おまかせ予約の番号は、レコーダーが付け直すことがあるため"""
        now = next((x for x in self.reservations() if x.channel == r.channel and x.start == r.start), None)
        if not now:
            raise Failure("この予約はもうありません", 804)
        self._call(_SCHEDULE, "X_DeleteRecordSchedule", RecordScheduleID=now.id)

    # -------------------------------------------------- 録画した番組
    def recordings(self, dest: str) -> list[Recording]:
        """新しい順"""
        return sorted((Recording(
            i, _text(x, "title"), _start(x), _number(x, "scheduledDuration"), _channel(x), dest,
            _genre(x), _text(x, "titleProtectFlag") == "1", _text(x, "titleNewFlag") == "1",
            _text(x, "recordingFlag") == "1")
            for i, x in self._items("X_GetTitleList", "" if dest == HDD else f'recordDestinationID="{dest}"')),
            key=lambda r: -r.start)

    def delete(self, t: Recording) -> None:
        self._call(_SCHEDULE, "X_DeleteTitle", TitleID=t.id)

    def delete_checked(self, t: Recording) -> None:
        """まとめて消すとき用。番号がずれていても別の番組を消さないよう、直前に一覧を読み直して照合する"""
        now = next((x for x in self.recordings(t.dest)
                    if x.channel == t.channel and x.start == t.start and x.title == t.title), None)
        if not now:
            raise Failure("この録画はもうありません", 804)
        if now.protected or now.recording:
            raise Failure("保護中か録画中です", 1)
        self.delete(now)

    def protect(self, t: Recording, on: bool) -> None:
        self._update(t, f"<titleProtectFlag>{int(on)}</titleProtectFlag>")

    def rename(self, t: Recording, title: str) -> None:
        self._update(t, f"<title>{html.escape(title, quote=True)}</title>")

    def _update(self, t: Recording, change: str) -> None:
        self._call(_SCHEDULE, "X_UpdateTitle", Elements=f'{_XSRS}<item id="{t.id}">{change}</item></xsrs>')

    def detail(self, t: Recording) -> str:
        x = self._call(_CONTROL, "X_GetTitleDetail", Id=t.id)
        found = (html.unescape(m[2]).strip() for m in re.finditer(r"(?s)<(summary|detail\d*)>(.*?)</\1>", x))
        return "\n\n".join(s for s in found if s)

    def play(self, t: Recording) -> None:
        """レコーダーで再生を始める(映像はSlingboxから見える)。電源が切れていれば入れる"""
        self.power_on()
        self._call(_CONTROL, "X_PlayControlTitle", TitleID=t.id, Operation="play", Position="")

    def free_mb(self, dest: str) -> int | None:
        """空き。つながっていなければ None"""
        x = self._call(_CONTROL, "X_GetMediaInfo", recordDestinationID=dest)
        return _number(x, "remain") if _text(x, "mount") == "1" else None

    # -------------------------------------------------- 操作
    def is_on(self) -> bool:
        # 電源を切った直後は、つながっても答えないことがある。調べるだけなので、早めにあきらめて起こし直してよい
        on = _text(self._call(_CONTROL, "X_GetPlayStatus"), "powerstatus") == "PowerOn"
        self._on_at = time.monotonic() if on else -99.0
        return on

    def surely_on(self) -> bool:
        """10秒以内にオンと確かめていれば、調べ直さない(キーの続け押しを速くする)"""
        return time.monotonic() - self._on_at < 10 or self.is_on()

    def power_on(self) -> None:
        """電源が切れていれば入れて、入るまで待つ"""
        if self.is_on():
            return
        self._call(_CONTROL, "X_PowerControl", Operation="on")
        for _ in range(20):
            time.sleep(1)
            if self.is_on():
                time.sleep(4)   # 直後のキーは黙って捨てられる
                return
        raise Failure("レコーダーの電源が入りませんでした")

    def press(self, name: str) -> None:
        if name == "POWER":
            self._on_at = -99.0
        self._call(_CONTROL, "X_InputRemoteKey", RemoteKey=name)

    def is_recording(self) -> bool:
        """いま録画しているか(予約と、手で始めた録画の両方を調べる)"""
        return any(r.recording for r in self.reservations()) or \
            any(t.recording for d in (HDD, USB) for t in self.recordings(d))

    def tune(self, channel: tuple[int, int]) -> bool:
        """直接選局する。本当に切り替わったら True"""
        self._call(_CONTROL, "X_ChangeLiveCh", BroadcastType=str(channel[0]), ServiceID=str(channel[1]))
        for _ in range(8):
            if _channel(self._call(_CONTROL, "X_GetWatchingChInfo")) == channel:
                return True
            time.sleep(0.4)
        return False

    def check(self) -> str:
        """接続テスト。機種の名前を返す"""
        name = _text(self._http("/description.xml", None, ""), "friendlyName")
        self._call(_CONTROL, "X_GetPlayStatus")
        return name

    # -------------------------------------------------- 通信
    def _items(self, action: str, search: str = "") -> list[tuple[str, str]]:
        x = self._call(_SCHEDULE, action, SearchCriteria=search, Filter="", StartingIndex="0", RequestedCount="0",
                       SortCriteria="")
        return re.findall(r'(?s)<item id="([^"]*)">(.*?)</item>', x)

    def _call(self, service: tuple[str, str], action: str, **args: str) -> str:
        kind, path = service
        body = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{kind}">'
                + "".join(f"<{k}>{html.escape(v, quote=True)}</{k}>" for k, v in args.items())
                + f"</u:{action}></s:Body></s:Envelope>")
        x = self._http(path, body.encode(), f'"{kind}#{action}"')
        m = re.search(r"(?s)<Result>(.*?)</Result>", x)
        return html.unescape(m[1]) if m else ""

    def _http(self, path: str, body: bytes | None, action: str) -> str:
        """電源を切ってしばらくたつと、レコーダーは受け口を閉じて眠る。そのときは起こしてから送り直す"""
        try:
            answer = self._request(path, body, action)
        except Asleep:
            ip, _, port = self._get_host().strip().partition(":")
            mac = self._get_mac()
            if not mac:
                raise
            self._waking()
            if not wake(ip, int(port or 64220), mac):
                raise Asleep("レコーダーを起こせませんでした。本体かリモコンで電源を入れてください") from None
            answer = self._request(path, body, action)
        if not self._learned:
            self._learned = True
            try:
                self._learn_mac()
            except Failure:
                pass
        return answer

    def _learn_mac(self) -> None:
        x = self._call(_CONTROL, "X_GetPrivateIp")
        macs = [m for m in (_text(x, "macAddress"), _text(x, "wirelessMacAddress"))
                if re.fullmatch(r"(?i)([0-9a-f]{2}:){5}[0-9a-f]{2}", m) and m != "00:00:00:00:00:00"]
        if macs and ",".join(macs) != self._get_mac():
            self._set_mac(",".join(macs))

    def _request(self, path: str, body: bytes | None, action: str) -> str:
        host = self._get_host().strip()
        if not host:
            raise Failure("レコーダーのIPが未設定です(設定)")
        if ":" not in host:
            host += ":64220"
        headers = {"X-AV-Client-Info": f'av=5.0; mn="{client_name()}";', "Connection": "close"}
        status = action.endswith('#X_GetPlayStatus"')
        connected = False
        if body is not None:
            headers |= {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": action}
        c = http.client.HTTPConnection(host, timeout=5)   # つなぐまでは5秒、答えは20秒まで待つ
        try:
            c.connect()
            connected = True
            c.sock.settimeout(6 if status else 20)
            c.request("GET" if body is None else "POST", path, body, headers)
            r = c.getresponse()
            answer = r.read().decode("utf-8", "replace")
            if r.status >= 400:
                raise _failure(r.status, _number(answer, "errorCode"))
            return answer
        except (TimeoutError, socket.timeout):
            raise (Failure if connected and not status else Asleep)("レコーダーから応答がありません") from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            if not connected and isinstance(e, OSError) and not isinstance(e, socket.gaierror):
                raise Asleep("レコーダーが眠っています。本体かリモコンで電源を入れてください") from None
            raise Failure(f"レコーダーにつながりません: {e}") from None
        finally:
            c.close()


class Asleep(Failure):
    """眠っているらしい(操作はまだ届いていないので、起こして送り直してよい)"""


def magic(mac: str) -> bytes:
    """起こす合図(Wake on LAN)の中身"""
    return b"\xff" * 6 + bytes.fromhex(mac.replace(":", "").replace("-", "")) * 16


def wake(ip: str, port: int, macs: str, seconds: float = 45) -> bool:
    """家のLANに起こす合図を送り、受け口が開くまで待つ。macs は「,」区切り(有線と無線)"""
    to = (ip.rpartition(".")[0] + ".255", 9)
    start = time.monotonic()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while (passed := time.monotonic() - start) < seconds:
            if passed < 10:
                for mac in macs.split(","):
                    try:
                        s.sendto(magic(mac), to)
                    except OSError:
                        pass
            try:
                socket.create_connection((ip, port), 2).close()
                return True
            except OSError:
                time.sleep(1)
    return False


def _failure(status: int, code: int) -> Failure:
    known = {804: "この予約はもうありません", 820: "この番組は操作できませんでした(保護されているか、もうありません)",
             831: "受信できない局なので、予約できません(契約が必要な局かもしれません)",
             880: "レコーダーの電源が切れているため、できませんでした"}
    if not code and status == 403:
        return Failure("レコーダーに登録されていません。レコーダーの「設定」→「通信設定」→「ホームサーバー設定」→"
                       "「未登録機器一覧」で SlingerViewer を登録してください", 403)
    return Failure(known.get(code, f"レコーダーが受け付けませんでした(エラー {code or f'HTTP {status}'})"), code or status)


def find() -> str | None:
    """家のLANからレコーダーを探す。見つかれば IP"""
    ask = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
           f"ST: {_SCHEDULE[0]}\r\n\r\n").encode()
    try:
        mine = [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")]
    except OSError:
        mine = []
    try:   # Linux では上で自分のIPが出ないことがあるので、ふだん使う口も加える
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("239.255.255.250", 1900))
            mine = list(dict.fromkeys(mine + [s.getsockname()[0]]))
    except OSError:
        pass
    socks = []
    try:
        # PCには回線の口が複数ある(仮想ネットワークなど)ので、全部の口から探す
        for ip in mine or ["0.0.0.0"]:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            socks.append(s)
            try:
                s.bind((ip, 0))
                for _ in range(2):
                    s.sendto(ask, ("239.255.255.250", 1900))
            except OSError:
                continue
        end = time.monotonic() + 3.5
        while (left := end - time.monotonic()) > 0:
            for s in select.select(socks, [], [], left)[0]:
                try:
                    data, addr = s.recvfrom(2048)
                except OSError:
                    continue
                if b"Sony-BDZ" in data:
                    return addr[0]
    finally:
        for s in socks:
            s.close()
    return None
