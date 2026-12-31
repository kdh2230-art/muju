"""
기상청 예보 -> 지정 지점의 '시각별' 눈/비 여부를 지도에 색으로 표시

- 내 PC에서:  python snow_map.py  -> snow_map.html 생성 후 브라우저로 열림
              (인증키는 같은 폴더의 key.txt 에 한 줄로 저장)
- GitHub Actions에서: 환경변수 SERVICE_KEY 사용 -> site/index.html 생성 (자동 게시용)
"""
import json
import math
import os
import re
import sys
import time
import traceback
import webbrowser
from datetime import datetime, timedelta

import folium
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# 연결을 재사용하고, 서버가 응답 없이 끊거나(RemoteDisconnected) 5xx 를 주면 자동으로 다시 시도하는 공용 세션


class Blocked(requests.exceptions.ConnectTimeout):
    """접속이 안 되는 상태라 요청을 보내지 않고 바로 포기할 때 쓰는 예외 (재시도·대기 없이 바로 위로 올림)"""


RUN_START = time.time()
RUN_BUDGET = 400  # 초. 이 시간이 지나면 더 받지 않고 가진 값으로 페이지를 만든다 (GitHub 10분 제한 전에 끝내기 위해)


class _Session(requests.Session):
    """접속 자체가 안 되는 상태(ConnectTimeout)가 연속 3번 나오면 이번 실행에서는 한동안 더 기다리지 않고 바로 실패시킨다.
    (예전에는 접속이 막힌 실행이 요청마다 1분씩 기다리다 10분을 다 쓰고 취소됐음)"""
    blocked_until = 0.0
    fails = 0

    def get(self, *args, **kwargs):
        if time.time() - RUN_START > RUN_BUDGET:
            raise Blocked("실행 시간 한도에 가까워 더 요청하지 않음")
        if time.time() < self.blocked_until:
            raise Blocked("기상청 서버에 접속이 안 되어 잠시 시도를 건너뜀")
        try:
            r = super().get(*args, **kwargs)
            self.fails = 0
            return r
        except requests.exceptions.ConnectTimeout:
            self.fails += 1
            if self.fails >= 2:
                self.fails = 1  # 60초 뒤 한 번 다시 시험해 보고, 또 안 되면 곧바로 다시 차단
                self.blocked_until = time.time() + 60
                print("  !! 연속 접속 실패 - 60초 동안 요청을 멈춥니다", flush=True)
            raise


HTTP = _Session()
HTTP.headers.update({"User-Agent": "Mozilla/5.0 (compatible; muju-weather-map/1.0)", "Accept": "application/json"})
_retry = Retry(total=3, connect=1, read=3, status=2, backoff_factor=1.0,
               status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset(["GET"]),
               raise_on_status=False)
HTTP.mount("https://", HTTPAdapter(max_retries=_retry, pool_connections=4, pool_maxsize=4))
HTTP.mount("http://", HTTPAdapter(max_retries=_retry))

HERE = os.path.dirname(os.path.abspath(__file__))
IS_CI = bool(os.environ.get("GITHUB_ACTIONS"))
HOURS_AHEAD = 120  # 앞으로 몇 시간까지 볼지 (2026.11 개편 이후 단기예보가 4~5일 뒤까지 나옴 → 5일=120)

# 고속도로 본선상의 IC/JC 위치 (위도, 경도). IC는 요금소(영업소) 기준. 무주IC = 한국도로공사 무주영업소.
# 위치가 어긋나 보이면 이 숫자만 고치면 됩니다. (구글맵에서 지점 우클릭 -> 첫 줄 숫자 클릭하면 복사됨)
PLACES = {
    "산내JC": (36.2816, 127.4509),
    "추부IC": (36.1963, 127.4809),
    "금산IC": (36.1054, 127.5252),
    "무주IC": (35.9746, 127.6530),
    "덕유산IC": (35.8429, 127.6489),
    "장수JC": (35.7314, 127.6064),
    "서상IC": (35.6665, 127.6797),
}

# 통영대전선(고속국도 제35호선) 서상IC -> 산내JC 본선 (위도, 경도).
# 모양은 OpenStreetMap(© OpenStreetMap contributors, ODbL)의 도로공사 노선을 단순화한 것(도로에서 약 100m 이내)을
# 서상IC~산내JC 구간만 잘라 쓴 것입니다. 지도에 회색 선으로 표시됩니다.
ROUTE = [
    (35.66334, 127.67628),
    (35.6739, 127.6665),
    (35.6861, 127.6594),
    (35.705, 127.6273),
    (35.7188, 127.6129),
    (35.7308, 127.6082),
    (35.7386, 127.5978),
    (35.7552, 127.5951),
    (35.7669, 127.5991),
    (35.7918, 127.6234),
    (35.805, 127.6404),
    (35.8095, 127.6434),
    (35.8264, 127.6471),
    (35.8665, 127.6474),
    (35.872, 127.6498),
    (35.8873, 127.6616),
    (35.8967, 127.6648),
    (35.9126, 127.666),
    (35.93, 127.6592),
    (35.9494, 127.6635),
    (35.9559, 127.6632),
    (35.9657, 127.6587),
    (35.9846, 127.6395),
    (35.9921, 127.6231),
    (35.9952, 127.5974),
    (36.0013, 127.5894),
    (36.0281, 127.5756),
    (36.0467, 127.5598),
    (36.0643, 127.5506),
    (36.0735, 127.5428),
    (36.0854, 127.5361),
    (36.1132, 127.5097),
    (36.126, 127.5091),
    (36.1371, 127.5121),
    (36.1421, 127.5114),
    (36.1561, 127.4945),
    (36.1682, 127.4847),
    (36.1799, 127.4872),
    (36.1917, 127.4851),
    (36.2099, 127.4909),
    (36.2436, 127.4749),
    (36.2621, 127.4757),
    (36.2669, 127.4723),
    (36.2781, 127.4544),
    (36.2814, 127.4525),
]

# 장수IC(새만금포항선) -> 장수JC(통영대전선과 만나는 곳) 연결 구간. OSM 노선 데이터가 장수IC 근처에서 끝나서, 그 끝점부터 통영대전선까지(약 2.5km)는 직선으로 이었습니다. 실제 연결로 모양과 다를 수 있습니다.
BRANCHES = [
    [(35.7155, 127.5877), (35.73188, 127.60676)],
]

LABEL_DIR = {"산내JC": "left", "추부IC": "left", "장수JC": "left"}  # 나머지는 오른쪽

PTY_NAME = {"0": "없음", "1": "비", "2": "비/눈", "3": "눈", "4": "소나기",
            "5": "빗방울", "6": "빗방울/눈날림", "7": "눈날림", "?": "자료 없음"}
PTY_COLOR = {"0": "#9ca3af", "1": "#059669", "2": "#7c3aed", "3": "#2563eb",
             "4": "#059669", "5": "#059669", "6": "#7c3aed", "7": "#2563eb", "?": "#374151"}
WEEK = "월화수목금토일"


def load_key():
    k = os.environ.get("SERVICE_KEY", "").strip()
    if k:
        return k
    p = os.path.join(HERE, "key.txt")
    if os.path.exists(p):
        return open(p, encoding="utf-8").read().strip()
    return ""


SERVICE_KEY = load_key()


def now_kst():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def latlon_to_grid(lat, lon):
    """기상청 격자(nx, ny) 변환 (Lambert Conformal Conic)"""
    RE, GRID = 6371.00877, 5.0
    SLAT1, SLAT2, OLON, OLAT = 30.0, 60.0, 126.0, 38.0
    XO, YO = 43, 136
    D = math.pi / 180.0
    re = RE / GRID
    slat1, slat2, olon, olat = SLAT1 * D, SLAT2 * D, OLON * D, OLAT * D
    sn = math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5)
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(slat1) / sn
    ro = math.tan(math.pi * 0.25 + olat * 0.5)
    ro = re * sf / math.pow(ro, sn)
    ra = math.tan(math.pi * 0.25 + lat * D * 0.5)
    ra = re * sf / math.pow(ra, sn)
    theta = lon * D - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn
    nx = int(math.floor(ra * math.sin(theta) + XO + 0.5))
    ny = int(math.floor(ro - ra * math.cos(theta) + YO + 0.5))
    return nx, ny


def latest_base(now):
    """단기예보: 02,05,08,11,14,17,20,23시 발표 (약 10분 뒤부터 조회 가능)"""
    hours = [2, 5, 8, 11, 14, 17, 20, 23]
    t = now - timedelta(minutes=10)
    cands = [h for h in hours if h <= t.hour]
    if cands:
        return t.strftime("%Y%m%d"), f"{cands[-1]:02d}00"
    y = t - timedelta(days=1)
    return y.strftime("%Y%m%d"), "2300"


def latest_ultra_base(now):
    """초단기예보: 매시 30분 발표 (약 45분 뒤부터 조회 가능, 6시간 이내 예보)"""
    t = now - timedelta(minutes=45)
    return t.strftime("%Y%m%d"), f"{t.hour:02d}30"


class NoData(Exception):
    """발표 직후 등으로 해당 발표분 자료가 아직 없을 때"""


CACHE_FILE = os.path.join("cache", "short.json")
SHORT_CACHE = {}


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load_short_cache():
    return load_json(CACHE_FILE)


ROUTE_CACHE_FILE = os.path.join("cache", "route.json")
MID_CACHE_FILE = os.path.join("cache", "mid.json")
MID_CACHE = {}
ROUTE_CACHE = {}


def route_segments():
    """노선을 0.3km 간격으로 쪼개 격자별 구간으로 묶는다 -> (격자 목록, [[격자번호, [[lat,lon],...]], ...])"""
    grids, segs = [], []
    lines = ([ROUTE] if len(ROUTE) > 1 else []) + [b for b in BRANCHES if len(b) > 1]
    for line in lines:
        dense = []
        for (a, b), (c, d) in zip(line, line[1:]):
            n = max(1, int(math.hypot(c - a, (d - b) * 0.82) * 111 / 0.3))
            dense += [(a + (c - a) * i / n, b + (d - b) * i / n) for i in range(n)]
        dense.append(line[-1])
        cur_g, cur_pts = None, []
        for pt in dense:
            g = latlon_to_grid(*pt)
            if g not in grids:
                grids.append(g)
            gi = grids.index(g)
            if gi != cur_g and cur_pts:
                cur_pts.append([round(pt[0], 5), round(pt[1], 5)])  # 끊김 없이 이어지게 경계점 공유
                segs.append([cur_g, cur_pts])
                cur_pts = []
            cur_g = gi
            cur_pts.append([round(pt[0], 5), round(pt[1], 5)])
        if cur_pts:
            segs.append([cur_g, cur_pts])
    return grids, segs


def save_caches():
    """저장해 둔 단기예보·노선 초단기예보. 워크플로가 cache/dirty 파일이 있을 때만 캐시를 갱신한다"""
    try:
        os.makedirs("cache", exist_ok=True)
        for f, d in ((CACHE_FILE, SHORT_CACHE), (ROUTE_CACHE_FILE, ROUTE_CACHE), (MID_CACHE_FILE, MID_CACHE)):
            with open(f, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False)
        open(os.path.join("cache", "dirty"), "w").close()
    except Exception as e:
        print("캐시 저장 실패:", e)


# ---- 중기예보 (단기예보 이후 3~10일). 하루 두 번(06시, 18시) 발표, 지점별이 아니라 지역 단위 예보.
# 지점별 지역: (육상예보 구역코드, 기온 지점코드). 코드는 기상청 중기예보 지역코드표(2025.12) 기준으로 확인함.
MID_URL = "https://apis.data.go.kr/1360000/MidFcstInfoService/"
MID_REG = {
    "산내JC": ("11C20000", "11C20401"),   # 충청남도(대전·세종 포함) / 대전
    "추부IC": ("11C20000", "11C20601"),   #                        / 금산
    "금산IC": ("11C20000", "11C20601"),
    "무주IC": ("11F10000", "11F10302"),   # 전북자치도 / 무주
    "덕유산IC": ("11F10000", "11F10302"),
    "장수JC": ("11F10000", "11F10301"),   #            / 장수
    "서상IC": ("11H20000", "11H20501"),   # 경상남도 / 함양
}
MID_REG_NAME = {"11C20000": "충남", "11F10000": "전북", "11H20000": "경남"}


def mid_bases(now):
    """중기예보 발표 후보: [가장 최근, 직전]. 2026.11.27부터 하루 1회 18시 발표 (약 10분 뒤부터 조회)"""
    t = now - timedelta(minutes=10)
    d0 = t.replace(hour=18, minute=0, second=0, microsecond=0)
    if t.hour < 18:
        d0 -= timedelta(days=1)
    return [d0.strftime("%Y%m%d%H%M"), (d0 - timedelta(days=1)).strftime("%Y%m%d%H%M")]


def _mid_call(op, reg, tmfc):
    for attempt in range(3):
        try:
            r = HTTP.get(MID_URL + op, params={"serviceKey": SERVICE_KEY, "pageNo": 1, "numOfRows": 10,
                                                    "dataType": "JSON", "regId": reg, "tmFc": tmfc}, timeout=25)
            r.raise_for_status()
            j = r.json()
            code = j["response"]["header"]["resultCode"]
            if code == "03":
                raise NoData()
            if code != "00":
                raise RuntimeError(j["response"]["header"].get("resultMsg", code))
            it = j["response"]["body"]["items"]["item"]
            return it[0] if isinstance(it, list) else it
        except (NoData, Blocked):
            raise
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def _mid_days(land, ta, base_date):
    """응답 한 건을 날짜별 [오전날씨, 오후날씨, 오전강수%, 오후강수%, 최저, 최고] 로 정리 (3~10일 뒤)"""
    out = []
    for n in range(3, 11):
        if land:
            if n <= 7:
                wa, wp = land.get(f"wf{n}Am"), land.get(f"wf{n}Pm")
                ra, rp = land.get(f"rnSt{n}Am"), land.get(f"rnSt{n}Pm")
            else:
                wa = wp = land.get(f"wf{n}")
                ra = rp = land.get(f"rnSt{n}")
        else:
            wa = wp = ra = rp = None
        tn, tx = (ta.get(f"taMin{n}"), ta.get(f"taMax{n}")) if ta else (None, None)
        out.append([wa, wp, ra, rp, tn, tx])
    return out


def fetch_mid(now, fresh):
    """중기예보를 받아 {"tm": "MM/DD HH:MM", "days": ["11/27(금)", ...], "cells": {지점: [[...], ...]}, "reg": {지점: 지역이름}}.
    발표(06·18시)가 바뀔 때만 새로 받고, 나머지는 저장해 둔 값을 씀. 실패하면 None."""
    bases = mid_bases(now)
    c = MID_CACHE.get("out")
    if c and MID_CACHE.get("tmFc") == bases[0] and c.get("v") == 2:
        return c
    for tmfc in bases:
        got = {}
        try:
            for reg in {v[0] for v in MID_REG.values()}:
                got[("L", reg)] = _mid_call("getMidLandFcst", reg, tmfc)
            for reg in {v[1] for v in MID_REG.values() if v[1]}:
                try:
                    got[("T", reg)] = _mid_call("getMidTa", reg, tmfc)
                except NoData:
                    raise
                except Exception as e:
                    print(f"  (중기기온 {reg} 실패: {e})")
        except NoData:
            continue  # 새 발표가 아직 없음 -> 직전 발표 시도
        except Exception as e:
            print("중기예보 조회 실패:", e)
            break
        # 지역코드가 맞는지 스스로 점검: 응답의 지역코드가 요청과 같은지, 날씨/기온 항목이 들어 있는지
        for (kind, reg), it in got.items():
            rid = str(it.get("regId", reg))
            key = "wf5Am" if kind == "L" else "taMax5"
            if rid != reg or it.get(key) in (None, ""):
                print(f"중기예보 코드 확인 필요: 요청 {reg} / 응답 {rid} / {key}={it.get(key)} / 항목 {sorted(it)[:8]}")
        print(f"중기예보 {tmfc} 발표: 육상 {sum(1 for k in got if k[0] == 'L')}곳 · 기온 {sum(1 for k in got if k[0] == 'T')}곳")
        base_dt = datetime.strptime(tmfc, "%Y%m%d%H%M")
        wd = "월화수목금토일"
        days = [f"{(base_dt + timedelta(days=n)):%m/%d}({wd[(base_dt + timedelta(days=n)).weekday()]})" for n in range(3, 11)]
        cells = {nm: _mid_days(got.get(("L", lr)), got.get(("T", tr)) if tr else None, base_dt)
                 for nm, (lr, tr) in MID_REG.items()}
        # 진단: 기상청이 실제로 준 원본 항목 (3~5일 뒤 칸만)
        for (kind, reg), it in list(got.items())[:2]:
            print("  [중기 원본]", kind, reg, tmfc, {k: v for k, v in it.items() if any(x in k for x in ("3", "4", "5")) or k == "regId"})
        fill = {}
        out = {"v": 2, "fill": fill, "tm": f"{base_dt:%m/%d %H:%M}", "days": days, "cells": cells,
               "reg": {nm: MID_REG_NAME.get(lr, "") for nm, (lr, tr) in MID_REG.items()}}
        MID_CACHE.clear()
        MID_CACHE.update({"tmFc": tmfc, "out": out})  # 직전 발표분을 받았으면 tmFc 가 달라서 다음 실행에서 최신 발표를 다시 시도
        fresh.add("mid")
        return out
    return c  # 새로 못 받으면 저장해 둔 이전 값(없으면 None)


def short_bases(now):
    """단기예보 발표 후보: [가장 최근, 직전] (발표 약 10분 뒤부터 조회 가능)"""
    hours = [2, 5, 8, 11, 14, 17, 20, 23]
    t = now - timedelta(minutes=10)
    cands = [h for h in hours if h <= t.hour]
    day, h = (t, cands[-1]) if cands else (t - timedelta(days=1), 23)
    out = [(day.strftime("%Y%m%d"), f"{h:02d}00")]
    i = hours.index(h)
    pday, ph = (day, hours[i - 1]) if i > 0 else (day - timedelta(days=1), 23)
    out.append((pday.strftime("%Y%m%d"), f"{ph:02d}00"))
    return out


def ultra_bases(now):
    """초단기예보 발표 후보: [가장 최근, 직전] (매시 30분 발표. 공식 안내는 45분 뒤부터 조회 가능이지만
    더 일찍 올라오는 경우가 있어 30분부터 먼저 시도하고, 아직 없으면(NO_DATA) 직전 발표로 대체)"""
    t = now - timedelta(minutes=30)
    p = t - timedelta(hours=1)
    return [(t.strftime("%Y%m%d"), f"{t.hour:02d}30"), (p.strftime("%Y%m%d"), f"{p.hour:02d}30")]


def _fetch(endpoint, nx, ny, base_date, base_time, rows):
    url = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/" + endpoint
    params = {
        "serviceKey": SERVICE_KEY, "pageNo": 1, "numOfRows": rows,
        "dataType": "JSON", "base_date": base_date, "base_time": base_time,
        "nx": nx, "ny": ny,
    }
    last = None
    for attempt in range(4):  # 일시적 실패 대비 4회 시도
        try:
            _t0 = time.time(); r = HTTP.get(url, params=params, timeout=(5, 25))
            if time.time() - _t0 > 8:
                print(f"    (느림: {url.rsplit('/', 1)[-1]} 응답까지 {time.time() - _t0:.0f}초)", flush=True)
            r.raise_for_status()
            try:
                j = r.json()
            except Exception:
                raise RuntimeError("JSON이 아닌 응답: " + r.text[:150].replace("\n", " "))
            head = j["response"]["header"]
            if head.get("resultCode") != "00":
                if head.get("resultCode") == "03":
                    raise NoData("03 NO_DATA")
                raise RuntimeError(f'{head.get("resultCode")} {head.get("resultMsg")}')
            items = j["response"]["body"]["items"]["item"]
            acc = {}
            for i in items:
                if i["category"] in ("PTY", "TMP", "T1H", "PCP", "RN1", "SNO"):
                    acc.setdefault((i["fcstDate"], i["fcstTime"]), {})[i["category"]] = i["fcstValue"]
            # {(날짜, 시각): (강수형태, 기온, 시간당 강수량, 시간당 신적설)}
            return {k: (v["PTY"], v.get("TMP", v.get("T1H")), clean_amt(v.get("PCP", v.get("RN1"))),
                        clean_amt(v.get("SNO")))
                    for k, v in acc.items() if "PTY" in v}
        except (NoData, Blocked):
            raise
        except Exception as e:
            last = e
            print(f"  [재시도 {attempt + 1}/4] {url.rsplit('/', 1)[-1]} {nx},{ny} {base_date} {base_time}: {type(e).__name__}: {str(e)[:120]}")
            if attempt < 3:
                time.sleep(3 * (attempt + 1))
    raise last


def obs_bases(now):
    """초단기실황 발표 후보: [가장 최근 정시, 직전 정시] (매 정시 생성, 약 10분 뒤부터 조회 가능)"""
    t = now - timedelta(minutes=10)
    p = t - timedelta(hours=1)
    return [(t.strftime("%Y%m%d"), f"{t.hour:02d}00"), (p.strftime("%Y%m%d"), f"{p.hour:02d}00")]


def _num(v):
    try:
        x = float(v)
        return None if x < -90 else x  # -99 등은 결측
    except Exception:
        return None


def _fetch_obs(nx, ny, base_date, base_time):
    """초단기실황: 격자별 대표 AWS 관측값 {PTY, 기온, 1시간 강수량}"""
    url = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
    params = {"serviceKey": SERVICE_KEY, "pageNo": 1, "numOfRows": 20, "dataType": "JSON",
              "base_date": base_date, "base_time": base_time, "nx": nx, "ny": ny}
    last = None
    for attempt in range(4):
        try:
            _t0 = time.time(); r = HTTP.get(url, params=params, timeout=(5, 25))
            if time.time() - _t0 > 8:
                print(f"    (느림: {url.rsplit('/', 1)[-1]} 응답까지 {time.time() - _t0:.0f}초)", flush=True)
            r.raise_for_status()
            try:
                j = r.json()
            except Exception:
                raise RuntimeError("JSON이 아닌 응답: " + r.text[:150].replace("\n", " "))
            head = j["response"]["header"]
            if head.get("resultCode") != "00":
                if head.get("resultCode") == "03":
                    raise NoData("03 NO_DATA")
                raise RuntimeError(f'{head.get("resultCode")} {head.get("resultMsg")}')
            vals = {i["category"]: i["obsrValue"] for i in j["response"]["body"]["items"]["item"]}
            if "PTY" not in vals:
                raise RuntimeError("실황에 PTY 없음")
            t, rn = _num(vals.get("T1H")), _num(vals.get("RN1"))
            return {"code": str(vals["PTY"]), "temp": None if t is None else round(t, 1),
                    "rain": f"{rn:g}mm" if rn else ""}
        except (NoData, Blocked):
            raise
        except Exception as e:
            last = e
            print(f"  [재시도 {attempt + 1}/4] {url.rsplit('/', 1)[-1]} {nx},{ny} {base_date} {base_time}: {type(e).__name__}: {str(e)[:120]}")
            if attempt < 3:
                time.sleep(3 * (attempt + 1))
    raise last


def clean_amt(v):
    """'1.0mm'->'1mm', '1mm 미만'->'<1mm', '50.0mm 이상'->'50mm+', '강수없음'->''"""
    if v is None:
        return ""
    v = str(v).strip()
    if v in ("", "강수없음", "적설없음", "0", "0.0"):
        return ""
    v = re.sub(r"(\d+)\.0(?!\d)", r"\1", v)
    if v.endswith("미만"):
        return "<" + v[:-2].strip().replace(" ", "")
    if v.endswith("이상"):
        return v[:-2].strip().replace(" ", "") + "+"
    return v.replace(" ", "")


def to_temp(v):
    try:
        return int(round(float(v)))
    except Exception:
        return None


def hour_label(dt):
    return f"{dt:%m/%d}({WEEK[dt.weekday()]}) {dt:%H}시"


UI = """
<style>
html,body{font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",system-ui,sans-serif;color:#111827}
.card{background:rgba(255,255,255,.97);border-radius:14px;box-shadow:0 4px 18px rgba(0,0,0,.2)}
#head{position:fixed;top:12px;left:12px;z-index:9999;width:330px;padding:14px 16px;box-sizing:border-box}
#head .top{display:flex;justify-content:space-between;align-items:baseline;font-size:12px;color:#6b7280}
#head .ttl{font-weight:800;font-size:14px;color:#111827}
#when{font-size:24px;font-weight:800;margin:8px 0}
#fold{display:none}
#sum{border-radius:10px;padding:9px 11px;font-size:14px;font-weight:700;line-height:1.45}
#sum.snow{background:#dbeafe;color:#1e40af}
#sum.mix{background:#ede9fe;color:#5b21b6}
#sum.rain{background:#d1fae5;color:#065f46}
#sum.clear{background:#f3f4f6;color:#374151}
.kr{margin:0 0 2px}
.kr:last-child{margin-bottom:0}
.kl{display:block;font-size:13px;font-weight:800}
.pt{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;min-width:56px;margin:4px 5px 0 0;padding:3px 9px;
  background:#fff;border-radius:10px;line-height:1.25;box-shadow:0 0 0 1px rgba(0,0,0,.10);color:inherit}
.pt b{font-size:12px;font-weight:800}
.pt i{font-style:normal;font-size:12px;font-weight:700}
.pt i:empty{display:none}
#tmp{font-size:12px;font-weight:700;color:#374151;margin-top:6px}
#tmp .lo{color:#2563eb}
#tmp .hi{color:#dc2626}
#tmp .nm{font-weight:500;color:#6b7280}
#head .row{display:flex;gap:3px;align-items:center;margin-top:12px}
#head .row button{border:0;background:#111827;color:#fff;border-radius:8px;width:30px;height:30px;font-size:12px;cursor:pointer;padding:0;flex:none}
.rw{flex:1;min-width:0}
#days{position:relative;height:24px}
#days i{position:absolute;top:0;width:1px;height:7px;background:#6b7280}
#days i.f{background:transparent}
#days b{position:absolute;top:9px;font-size:10px;font-weight:700;color:#4b5563;white-space:nowrap;line-height:1.2;text-align:center}
#rng{width:100%;display:block;min-width:0;-webkit-appearance:none;appearance:none;height:14px;margin:4px 0;padding:0;border-radius:7px;background:#e5e7eb;outline:none}
#rng::-webkit-slider-runnable-track{height:14px;background:transparent}
#rng::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;box-sizing:border-box;width:22px;height:22px;margin-top:-4px;border-radius:50%;background:#111827;border:3px solid #fff;box-shadow:0 0 0 1px #6b7280,0 1px 4px rgba(0,0,0,.4)}
#rng::-moz-range-thumb{box-sizing:border-box;width:22px;height:22px;border-radius:50%;background:#111827;border:3px solid #fff;box-shadow:0 0 0 1px #6b7280}
#rng::-moz-range-track{background:transparent;height:14px}
#legend{font-size:11px;color:#6b7280;margin-top:10px}
#wbar{margin-top:6px;border-radius:10px;padding:6px 10px;font-size:12px;line-height:1.5;background:#fef3c7;color:#92400e;border:1px solid #fcd34d}
#wbar.red{background:#fee2e2;color:#991b1b;border-color:#fca5a5}
#wbar:empty{display:none}
#panel{position:fixed;top:12px;right:12px;z-index:9999;display:flex;flex-direction:column;
  max-height:calc(100vh - 24px);overflow:hidden}
#grab{display:none}
#scroll{overflow:auto}
#midbar{display:none;padding:8px 10px 6px;border-bottom:1px solid #e5e7eb;flex:none}
#midbar.on{display:block}
#midbar .mh{font-size:11px;font-weight:800;color:#5b21b6;margin-bottom:5px}
#midbar .mh span{font-weight:600;color:#6b7280}
#midbar .md{display:flex;gap:4px}
#midbar .dc{flex:1;min-width:0;height:77px;position:relative;text-align:center;border-radius:9px;background:#fff;color:#fff;overflow:hidden;font-weight:800;cursor:pointer;line-height:1.2;text-shadow:0 1px 1px rgba(0,0,0,.28)}
#midbar .dc .row{position:absolute;left:2px;right:2px;top:2px;bottom:2px;display:flex;border-radius:7px;overflow:hidden;background:linear-gradient(#fff 0 27px,#858d9c 27px)}  /* 회색 테두리(2px) 안쪽만 쓰고, 그 안을 좌우 반으로 나눔 */
#midbar .hf{flex:1;min-width:0;display:block;text-align:center;padding:27px 2px 11px;cursor:pointer}  /* 가운데 정렬은 flex 대신 text-align:center로 (기기마다 어긋나지 않게) */
#midbar .hf{position:relative;--h:27px;background:linear-gradient(#fff 0 var(--h),var(--c,#858d9c) var(--h))}  /* 요일·날짜 칸은 한 색, 색 나눔은 그 아래부터 (클릭은 위쪽도 좌/우로 나뉨) */
#midbar .dc .hd{position:absolute;left:0;right:0;top:3px;pointer-events:none;z-index:2;color:#6b7280;text-shadow:none}
#midbar .dc b{display:block;font-size:12px;line-height:13px;height:13px}
#midbar .dc small{display:block;font-size:10px;font-weight:700;line-height:11px;height:11px}
#midbar .dc .tp{position:absolute;left:0;right:0;bottom:2px;font-size:10px;font-weight:700;pointer-events:none;z-index:2}
#midbar .hf .lb{display:block;width:100%;font-size:8px;font-weight:800;opacity:.9;line-height:8px;height:8px}
#midbar .hf .ic{display:flex;width:100%;font-size:13px;line-height:1.15;text-shadow:none;height:16px;align-items:center;justify-content:center}
.dr{text-shadow:1px 0 #fff,-1px 0 #fff,0 1px #fff,0 -1px #fff,1px 1px #fff,-1px -1px #fff,1px -1px #fff,-1px 1px #fff,0 0 2px rgba(0,0,0,.45)}  /* 빗방울 흰 테두리 */
.wi{width:1.35em;height:1.35em;vertical-align:-.3em;overflow:visible}
#midbar .wi{width:18px;height:18px;filter:drop-shadow(0 1px 1px rgba(0,0,0,.3))}
#midbar .hf .pc{display:block;width:100%;font-size:9px;font-weight:800;line-height:11px;height:11px}
#midbar .hf.d{padding:27px 2px 11px}
#midbar .hf.d .ic{font-size:15px}
#midbar .hf.d .pc{font-size:10px}
#midbar .hf:first-child:not(:last-child)>*{transform:translateX(2px)}  /* 오전은 오른쪽으로, 오후는 왼쪽으로 당겨 가운데로 모음 */
#midbar .hf:last-child:not(:first-child)>*{transform:translateX(-2px)}
#midbar .hf:first-child:not(:last-child).sel::after{left:4px}  /* 선택 테두리도 같이 가운데 쪽으로 */
#midbar .hf:last-child:not(:first-child).sel::after{right:4px}
#midbar .hf.t0{--c:#858d9c}
#midbar .hf.t1{--c:#2db88a}
#midbar .hf.t2{--c:#7c3aed}
#midbar .hf.t3{--c:#2563eb}
#midbar .hf.sel::after{content:'';position:absolute;left:0;right:0;top:25px;bottom:0;border:2px solid #111827;border-radius:6px;pointer-events:none}  /* 선택한 쪽: 요일·날짜 글자는 피해서 가운데 구간만 흰 테두리 */
#midbar .dc::after{content:'';position:absolute;inset:0;border:2px solid #6b7280;border-radius:9px;pointer-events:none;z-index:3}  /* 요일별 회색 테두리(헤더 글자색과 같음) */

#midbar .hf.d.sel::after{top:25px;bottom:0;left:2px;right:2px}  /* 하루 한 칸(8~10일): 안쪽 칸 전체를 한 겹으로만 표시 (바깥 겹테두리 없음) */
#midd{display:none}
#panel table{border-collapse:separate;border-spacing:0;font-size:12px;width:100%}
#panel th{position:sticky;top:0;background:#fff;z-index:2;padding:9px 2px;font-size:11px;color:#6b7280;
  font-weight:700;border-bottom:1px solid #e5e7eb;text-align:center;white-space:nowrap}
#panel th:first-child{text-align:left;padding-left:9px}
#panel td{padding:0}
#panel td.t{padding:7px 9px;font-weight:700;white-space:nowrap;color:#374151;border-radius:8px 0 0 8px}
#panel td.c{text-align:center;padding:7px 2px;min-width:50px;font-weight:700;white-space:nowrap;
  border:2px solid #fff;border-radius:8px}
#panel td.c .a{display:block;font-size:10px;font-weight:600;line-height:1.25;margin-top:1px}
#panel td.d{background:#f3f4f6;color:#374151;font-weight:800;padding:5px 9px;font-size:11px}
#panel tr.r{cursor:pointer}
#panel tr.r:hover td.t{background:#f3f4f6}
#panel tr.sel td.t{background:#111827;color:#fff}
#panel tr.sel td.c{box-shadow:inset 0 0 0 2px #111827}
.lbl{background:#fff;border:0;border-radius:12px;padding:2px 8px;font-size:11px;font-weight:600;
  color:#111827;box-shadow:0 1px 5px rgba(0,0,0,.35)}
.leaflet-tooltip-left:before,.leaflet-tooltip-right:before{display:none}
path.leaflet-interactive{filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))}
#edit{display:none;position:fixed;left:12px;bottom:12px;z-index:9999;width:340px;padding:14px 16px;box-sizing:border-box;font-size:13px}
#edit h3{margin:0 0 6px;font-size:15px}
#edit .hint{color:#6b7280;line-height:1.5;margin-bottom:8px}
#elist label{display:inline-block;margin:2px 10px 2px 0;font-weight:700;cursor:pointer}
#etext{width:100%;height:150px;box-sizing:border-box;margin-top:8px;font:12px/1.4 ui-monospace,Consolas,monospace}
#ecopy{margin-top:8px;border:0;background:#111827;color:#fff;border-radius:10px;padding:9px 14px;font-size:14px;cursor:pointer}
.chip{display:inline-block;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;
  vertical-align:middle;margin-left:8px}
.chip.u{background:#dbeafe;color:#1e40af}
.chip.s{background:#e5e7eb;color:#374151}
.chip.o{background:#fef3c7;color:#92400e}
.chip.w{background:#ffedd5;color:#9a3412}
.chip.m{background:#ede9fe;color:#5b21b6}
#upd{cursor:pointer}
#warn{font-size:12px;font-weight:700;color:#b45309;margin-top:6px;line-height:1.4}
#meta{margin-top:10px;border-top:1px solid #e5e7eb;padding-top:8px;display:grid;grid-template-columns:1fr 1fr;gap:6px}
.mt{background:#f9fafb;border:1px solid #eef0f3;border-radius:10px;padding:6px 9px;line-height:1.3;min-width:0}
.mt .chip{margin-left:0}
.mt .mtt{display:block;margin-top:3px;font-size:17px;font-weight:800;color:#111827;letter-spacing:-.3px}
.mt .mtt small{font-size:11px;font-weight:700;color:#6b7280;margin-right:3px}
.mt .mts{display:block;font-size:11px;color:#6b7280}
.mt .mts b{color:#374151}
.lg{display:inline-flex;align-items:center;gap:4px;margin-right:9px;white-space:nowrap}
.lg i{display:inline-block;width:12px;height:12px;border-radius:4px}
.lgr{margin-top:5px;line-height:1.6}
#panel td.t.u{box-shadow:inset 4px 0 0 #2563eb}
#panel td.t.s{box-shadow:inset 4px 0 0 #d1d5db}
#panel td.sep.s{color:#4b5563;background:#f3f4f6}
#panel td.sep.m{color:#5b21b6;background:#f5f3ff}
#panel td.c.mid{padding:6px 2px;line-height:1.2}
#panel td.sep{font-size:10px;font-weight:800;color:#1e40af;background:#eff6ff;padding:3px 9px;
  border-top:1px dashed #93c5fd;border-bottom:1px dashed #93c5fd}
@media (max-width:700px){
  #edit{left:8px;right:8px;bottom:8px;width:auto}
  #etext{height:110px}
  #head{top:8px;left:8px;right:8px;width:auto;padding:9px 12px}
  #head .top{font-size:11px}
  #when{font-size:17px;margin:2px 0 4px;display:flex;align-items:center;gap:6px}
  #fold{display:inline-block;margin-left:auto;border:0;background:#f3f4f6;color:#374151;border-radius:8px;padding:4px 10px;font-size:12px;font-weight:700}
  #head.fold #sum,#head.fold #tmp,#head.fold #meta,#head.fold #legend{display:none}
  #sum{font-size:12px;padding:5px 8px;line-height:1.3}
  .kr{margin:0}
  .kl{display:inline-block;font-size:12px;margin:3px 4px 0 0}
  .pt{min-width:0;padding:1px 6px;margin:3px 3px 0 0;border-radius:8px;flex-direction:row;gap:4px}
  .pt b,.pt i{font-size:11px}
  #tmp{margin-top:4px;font-size:11.5px}
  #tmp.mid{display:none}   /* 폰: 중기예보를 눌렀을 땐 이 줄 숨김 */
  #head .row{margin-top:6px}
  #head .row button{height:28px;width:28px}
  #wbar{margin-top:4px;padding:4px 8px;font-size:11px}
  #legend{display:none;margin-top:6px}
  #meta{display:none;margin-top:6px;padding-top:6px;gap:5px}
  #head.info #meta{display:grid}
  .mt{padding:5px 8px}
  .mt .mtt{font-size:15px}
  #head.info #legend{display:block}
  .leaflet-control-zoom{display:none}
  #panel{top:auto;left:0;right:0;bottom:0;max-height:36vh;border-radius:16px 16px 0 0}
  #grab{display:block;text-align:center;font-size:12px;font-weight:700;color:#6b7280;padding:9px 0 7px;cursor:pointer}
  #panel.min #scroll{display:none}
  /* 표를 펼쳤을 때는 표가 잘 보이게: 패널을 더 높이고 중기예보 바는 한 줄로 줄임 */
  #panel:not(.min){max-height:62vh}
  #panel:not(.min) #midbar{padding:4px 10px}
  #panel:not(.min) #midbar .mh,#panel:not(.min) #midd,#panel:not(.min) #midbar .dc small,#panel:not(.min) #midbar .tp,#panel:not(.min) #midbar .hf .lb,#panel:not(.min) #midbar .hf .pc{display:none}
  #panel:not(.min) #midbar .dc{height:36px}
  #panel:not(.min) #midbar .dc .hd{top:2px}
  #panel:not(.min) #midbar .hf,#panel:not(.min) #midbar .hf.d{padding:14px 2px 0;--h:14px}
  #panel:not(.min) #midbar .dc .row{background:linear-gradient(#fff 0 14px,#858d9c 14px)}
  #panel:not(.min) #midbar .hf.sel::after,#panel:not(.min) #midbar .hf.d.sel::after{top:14px;bottom:0}
  #panel:not(.min) #midbar .hf .ic,#panel:not(.min) #midbar .hf.d .ic{font-size:12px;height:16px}
  #panel:not(.min) #midbar .wi{width:16px;height:16px}
  #panel th{font-size:10px;padding:7px 1px}
  #days b{line-height:1.15}
  #panel td.t{padding:8px 5px;font-size:12px}
  #panel td.c{min-width:0;padding:8px 1px;font-size:12px}
}
</style>
<div id="head" class="card">
  <div class="top"><span class="ttl">기상정보</span><span id="upd">__UPDATED__</span></div>
  <div id="when"><span id="wt"></span><span id="kind" class="chip"></span><button id="fold" type="button">▴ 접기</button></div>
  <div id="sum"></div>
  <div id="wbar"></div>
  <div id="tmp"></div>
  <div id="warn"></div>
  <div class="row"><button id="prev">◀</button><div class="rw"><input type="range" id="rng"><div id="days"></div></div><button id="next">▶</button></div>
  <div id="meta"></div>
  <div id="legend">
    <div class="lgr"><span class="lg"><i style="background:#2563eb"></i>눈</span><span class="lg"><i style="background:#7c3aed"></i>비/눈</span><span class="lg"><i style="background:#059669"></i>비</span><span class="lg"><i style="background:#9ca3af"></i>없음</span></div>
    <div class="lgr">시각 띠 <span class="lg"><i style="background:#2563eb"></i>초단기</span><span class="lg"><i style="background:#9ca3af"></i>단기</span></div>
    <div class="lgr">특보 구역 <span class="lg"><i style="background:#f59e0b"></i>주의보</span><span class="lg"><i style="background:#dc2626"></i>경보</span><span class="lg"><i style="background:#fff;box-shadow:0 0 0 2px #f59e0b inset"></i>예비특보</span></div>
    <div class="lgr">큰 숫자 기온(℃) · 작은 글씨 강수량(mm)·적설(cm)</div>
  </div>
</div>
<div id="edit" class="card">
  <h3>📍 위치 수정 모드</h3>
  <div class="hint">① 이름을 고르고 ② 지도를 확대해서 고속도로의 해당 IC/JC 위치를 <b>클릭</b>하세요. 클릭하면 다음 지점으로 자동으로 넘어가요. ③ 끝나면 아래 <b>복사</b>를 눌러 알려 주세요.</div>
  <div id="elist"></div>
  <textarea id="etext" readonly></textarea><br>
  <button id="ecopy">복사</button> <span id="emsg" style="color:#059669"></span>
</div>
<div id="panel" class="card">
  <div id="grab">▾ 시간별 표 접기</div>
  <div id="midbar"></div>
  <div id="scroll"></div>
</div>
"""

JS = """
window.addEventListener('load', function() {
  var MAP = __MAP__;
  var PLACES = __PLACES__, TIMES = __TIMES__, KEYS = __KEYS__, TD = __TD__;
  var NAMES = __NAMES__, COLORS = __COLORS__, DIRS = __DIRS__, ULTRA = __ULTRA__, META = __META__;
  var ROUTE = __ROUTE__, BRANCH = __BRANCH__, RSEG = __RSEG__, RGC = __RGC__;
  var WRN = __WRN__, ZONEGEO = __ZONEGEO__, MID = __MID__;
  function wet(c) { return c !== '0' && c !== '?' && c !== undefined && c !== null; }
  function kind(c) { return (c === '3' || c === '7') ? 'snow' : (c === '2' || c === '6') ? 'mix' : wet(c) ? 'rain' : 'none'; }
  // 날씨 그림: 이모티콘은 기기마다 모양·색이 달라서 직접 그린 SVG로 통일 (해=노랑, 구름=흰색, 비=파란 물방울, 눈=점, 비/눈=물방울+점)
  var CLD = '<path d="M7 18a4 4 0 0 1-.6-7.96A5.5 5.5 0 0 1 17 9.5a4.2 4.2 0 0 1 .5 8.5z" fill="#fff" stroke="#4b5563" stroke-width="1" stroke-linejoin="round"/>';
  var SUN = function(cx, cy, r, ray) {
    var o = '<g stroke="#f59e0b" stroke-width="1.8" stroke-linecap="round">';
    for (var a = 0; a < 8; a++) { var t = a * Math.PI / 4, c = Math.cos(t), n = Math.sin(t);
      o += '<line x1="' + (cx + c * (r + 2)).toFixed(1) + '" y1="' + (cy + n * (r + 2)).toFixed(1) + '" x2="' + (cx + c * (r + 2 + ray)).toFixed(1) + '" y2="' + (cy + n * (r + 2 + ray)).toFixed(1) + '"/>'; }
    return o + '</g><circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="#fbbf24" stroke="#b45309" stroke-width=".9"/>';
  };
  var DROP = function(x) { return '<path d="M' + x + ' 15.5l-1 3.6" stroke="#0ea5e9" stroke-width="2.2" stroke-linecap="round" fill="none"/>'; };
  var FLK = function(x, y) { return '<circle cx="' + x + '" cy="' + y + '" r="1.7" fill="#fff" stroke="#0369a1" stroke-width="1"/>'; };
  var FLK2 = function(x, y) { return '<circle cx="' + x + '" cy="' + y + '" r="1.3" fill="#fff"/>'; };  // 비/눈 전용: 테두리 없는 작은 눈 점
  var WSVG = {
    sun: SUN(12, 12, 4.6, 2.2),
    pc: SUN(8.5, 8.5, 3.2, 1.6) + '<g transform="translate(3.5 3.5) scale(.82)">' + CLD + '</g>',
    cloud: '<g transform="translate(0 1.5)">' + CLD + '</g>',
    rain: '<g transform="translate(1.2 -3) scale(.88)">' + CLD + '</g>' + DROP(8) + DROP(12.5) + DROP(17),
    snow: '<g transform="translate(1.2 -3) scale(.88)">' + CLD + '</g>' + FLK(8, 18.5) + FLK(12.5, 20.5) + FLK(17, 18.5),
    mix: '<g transform="translate(1.2 -3) scale(.88)">' + CLD + '</g>' + DROP(5.5) + FLK2(8.6, 18.8) + DROP(11.4) + FLK2(14.2, 18.8) + DROP(17.2) + FLK2(20, 18.8)
  };
  function wsvg(k) { return WSVG[k] ? '<svg class="wi wk-' + k + '" viewBox="0 0 24 24" aria-hidden="true">' + WSVG[k] + '</svg>' : '–'; }
  function wkind(txt) {
    if (!txt) return '';
    var c = wcode(txt);
    if (c === '3' || c === '7') return 'snow';
    if (c === '2' || c === '6') return 'mix';
    if (wet(c)) return 'rain';
    return txt.indexOf('맑') >= 0 ? 'sun' : txt.indexOf('구름') >= 0 ? 'pc' : txt.indexOf('흐') >= 0 ? 'cloud' : '';
  }
  function wicon(txt) { return txt ? (wsvg(wkind(txt)) || '·') : '–'; }
  var ICON = {'3':'❄','7':'❄','2':'🌨','6':'🌨','1':'💧','4':'💧','5':'💧'};
  function amt(p, i) {
    var a = [];
    if (p.rain[i]) a.push(p.rain[i]);
    if (p.snow[i]) a.push(p.snow[i]);
    return a.join('·');
  }
  // 지점별 작은 카드 (이름 + 양)
  function rowHtml(label, list) {
    return '<div class="kr"><span class="kl">' + label + '</span>' + list.map(function(x) {
      return '<span class="pt"><b>' + x.n + '</b><i>' + (x.a || '') + '</i></span>';
    }).join('') + '</div>';
  }
  function fmt(t) { return (t === null || t === undefined) ? '' : String(t).replace('-', '−') + '°'; }

  L.control.zoom({position: 'bottomleft'}).addTo(MAP);

  // 지도 범위를 한반도로 제한 (세계지도 반복/먼 바깥은 안 보이게)
  MAP.options.zoomSnap = 0.1;
  try {
    var KB = L.latLngBounds([[33.0, 124.0], [43.1, 131.9]]);
    MAP.options.maxBoundsViscosity = 1.0;
    MAP.setMaxBounds(KB);
    var mz = MAP.getBoundsZoom(KB, true);
    if (isFinite(mz)) MAP.setMinZoom(mz);
  } catch (e) {}
  // ---- 기상특보: 노선이 지나는 시군 구역을 색으로 칠함 (주의보 노랑, 경보 빨강, 예비특보 점선) ----
  (function() {
    if (!WRN) return;
    var ZN = {'함양': '함양군', '장수': '장수군', '무주': '무주군', '금산': '금산군', '대전': '대전'};
    var TI = {'대설': '❄', '호우': '🌧', '강풍': '💨', '한파': '🥶', '건조': '🏜', '안개': '🌫', '폭염': '🔥', '태풍': '🌀', '황사': '😷'};
    function ti(t) { return (TI[t] || '⚠') + ' ' + t; }
    var TODAY = (function() { var k = new Date(Date.now() + 9 * 3600 * 1000); return ('0' + (k.getUTCMonth() + 1)).slice(-2) + '/' + ('0' + k.getUTCDate()).slice(-2); })();
    function dt(s) { return !s ? '' : (s.indexOf(TODAY + ' ') === 0 ? s.slice(6) : s); }   // 오늘이면 날짜 생략
    function wt(a, b) {  // 발표/발효 시각 글자 (둘이 같으면 한 번에)
      if (!a && !b) return '';
      if (a && b && a === b) return ' · 발표·발효 ' + dt(a);
      return ' · ' + (a ? '발표 ' + dt(a) : '') + (a && b ? ' · ' : '') + (b ? '발효 ' + dt(b) : '');
    }
    try {
      MAP.createPane('zones'); MAP.getPane('zones').style.zIndex = 350;
      Object.keys(ZONEGEO).forEach(function(z) {
        var w = WRN.zones[z] || {cur: [], pre: []};
        var red = w.cur.some(function(x) { return x[1] === '경보'; });
        var st = {pane: 'zones', color: '#9ca3af', weight: 1, dashArray: '3 4', fillColor: '#ffffff', fillOpacity: 0, opacity: 0.8};
        if (w.cur.length) st = {pane: 'zones', color: red ? '#dc2626' : '#f59e0b', weight: 2, fillColor: red ? '#dc2626' : '#f59e0b', fillOpacity: 0.28, opacity: 0.95};
        else if (w.pre.length) st = {pane: 'zones', color: '#f59e0b', weight: 2, dashArray: '6 5', fillColor: '#f59e0b', fillOpacity: 0.08, opacity: 0.95};
        var tip = '<b>' + ZN[z] + '</b>';
        w.cur.forEach(function(x) { tip += '<br>' + ti(x[0]) + x[1] + wt(x[2], x[3]); });
        w.pre.forEach(function(x) { tip += '<br>예비 ' + ti(x[0]) + ' · 발효 예정 ' + x[1] + (x[2] ? ' · 발표 ' + dt(x[2]) + (x[3] ? ' 이전' : '') : ''); });
        if (!w.cur.length && !w.pre.length) tip += ' · 특보 없음';
        L.polygon(ZONEGEO[z], st).addTo(MAP).bindTooltip(tip, {sticky: true});
      });
    } catch (e) {}
    // 카드 맨 위 알림 (노선 지역에 특보가 있을 때만)
    var cur = {}, pre = {}, anyRed = false;
    Object.keys(WRN.zones).forEach(function(z) {
      WRN.zones[z].cur.forEach(function(x) {
        var k = x[0] + x[1] + wt(x[2], x[3]); (cur[k] = cur[k] || []).push(ZN[z]); if (x[1] === '경보') anyRed = true;
      });
      WRN.zones[z].pre.forEach(function(x) {
        var k = x[0] + ' 예비특보 · 발효 예정 ' + x[1] + (x[2] ? ' · 발표 ' + dt(x[2]) + (x[3] ? ' 이전' : '') : ''); (pre[k] = pre[k] || []).push(ZN[z]);
      });
    });
    var h = '';
    Object.keys(cur).forEach(function(k) { h += '<div>⚠ <b>' + k + '</b> ' + cur[k].join('·') + '</div>'; });
    Object.keys(pre).forEach(function(k) { h += '<div>' + k + ' — ' + pre[k].join('·') + '</div>'; });
    var wb = document.getElementById('wbar');
    if (wb) { wb.innerHTML = h; wb.className = anyRed ? 'red' : ''; }
  })();
  if (ROUTE.length > 1 && location.hash !== '#edit') {  // 노선(도로 모양) 표시
    L.polyline(ROUTE, {color: '#ffffff', weight: 8, opacity: 0.9}).addTo(MAP);
    BRANCH.forEach(function(b) { L.polyline(b, {color: '#ffffff', weight: 8, opacity: 0.9}).addTo(MAP); });
    L.polyline(ROUTE, {color: '#4b5563', weight: 4, opacity: 0.95}).addTo(MAP);
    BRANCH.forEach(function(b) { L.polyline(b, {color: '#4b5563', weight: 4, opacity: 0.95}).addTo(MAP); });
  }
  // 구간별 날씨 색칠: 노선이 지나는 5km 격자마다 그 시각의 비/눈 색을 입힘 (비·눈이 없으면 회색 그대로)
  var segLines = (location.hash !== '#edit') ? RSEG.map(function(sg) {
    return L.polyline(sg[1], {color: '#4b5563', weight: 5, opacity: 0, lineCap: 'butt'}).addTo(MAP);
  }) : [];
  function paintRoute(i) {
    segLines.forEach(function(ln, k) {
      var code = RGC[RSEG[k][0]] ? RGC[RSEG[k][0]][i] : '?';
      if (wet(code)) ln.setStyle({color: COLORS[code], opacity: 1});
      else ln.setStyle({opacity: 0});
    });
  }
  var mk = [], rows = [];
  PLACES.forEach(function(p) {
    var c = L.circleMarker([p.lat, p.lon], {radius: 8, color: '#fff', weight: 2.5, fillOpacity: 1}).addTo(MAP);
    var left = DIRS[p.name] === 'left';
    c.bindTooltip('', {permanent: true, direction: left ? 'left' : 'right',
                       offset: [left ? -9 : 9, 0], className: 'lbl'});
    mk.push(c);
  });

  var tbl = document.createElement('table');
  var h = '<tr><th>시각</th>';
  PLACES.forEach(function(p) { h += '<th>' + p.name + '</th>'; });
  tbl.innerHTML = h + '</tr>';
  var lastDate = '';
  TD.forEach(function(t, i) {
    if (t[0] !== lastDate) {
      lastDate = t[0];
      var dc = tbl.insertRow().insertCell();
      dc.colSpan = PLACES.length + 1; dc.className = 'd'; dc.textContent = t[0];
    }
    if (ULTRA[i] && (i === 0 || !ULTRA[i - 1])) {  // 파란 띠가 시작되는 곳에만 '초단기예보' 표시
      var sc = tbl.insertRow().insertCell();
      sc.colSpan = PLACES.length + 1; sc.className = 'sep';
      sc.textContent = '초단기예보';
    }
    if (!ULTRA[i] && (i === 0 || ULTRA[i - 1])) {  // 회색 띠가 시작되는 곳에 '단기예보' 표시
      var sc2 = tbl.insertRow().insertCell();
      sc2.colSpan = PLACES.length + 1; sc2.className = 'sep s';
      sc2.textContent = '단기예보 · 시간별 (5km 격자)';
    }
    var tr = tbl.insertRow(); tr.className = 'r';
    var c0 = tr.insertCell(); c0.className = 't ' + (ULTRA[i] ? 'u' : 's'); c0.textContent = t[1];
    PLACES.forEach(function(p) {
      var code = p.codes[i], c = tr.insertCell(), tp = fmt(p.temps[i]);
      if (code === '?') tp = '?'; else if (!tp && code === '0') tp = '·';
      c.className = 'c';
      if (ICON[code]) c.insertAdjacentHTML('beforeend', wsvg(kind(code)));
      c.appendChild(document.createTextNode((ICON[code] ? ' ' : '') + tp));
      var am = amt(p, i);
      if (am) { var sp = document.createElement('span'); sp.className = 'a'; sp.textContent = am; c.appendChild(sp); }
      c.style.background = (code === '0') ? '#f3f4f6' : COLORS[code];
      c.style.color = (code === '0') ? '#6b7280' : '#fff';
    });
    tr.onclick = function() { show(i); };
    rows.push(tr);
  });
  // 중기예보(단기예보 이후 3~10일): 날짜별 한 줄, 지점 열마다 그 지점이 속한 지역의 예보
  function wcode(txt) {  // 날씨 글자 -> 비/눈 코드
    if (!txt) return '?';
    var sn = txt.indexOf('눈') >= 0, rn = txt.indexOf('비') >= 0 || txt.indexOf('소나기') >= 0;
    return sn && rn ? '2' : sn ? '3' : rn ? '1' : '0';
  }
  // 기상청 중기예보가 비워 보내는 날(3~4일 뒤)은 단기예보(시간별 표)가 맡으므로, 중기예보 칩·표에서는 뺌
  if (MID && MID.days) {
    var keepD = [];
    MID.days.forEach(function(dl, di) {
      var any = PLACES.some(function(p) {
        var c0 = MID.cells[p.name] && MID.cells[p.name][di];
        return c0 && c0.some(function(v) { return v !== null && v !== undefined && v !== ''; });
      });
      if (any) keepD.push(di);
    });
    MID.days = keepD.map(function(di) { return MID.days[di]; });
    PLACES.forEach(function(p) { if (MID.cells[p.name]) MID.cells[p.name] = keepD.map(function(di) { return MID.cells[p.name][di]; }); });
  }
  if (MID && MID.days && MID.days.length) {
    var mr = tbl.insertRow().insertCell();
    mr.colSpan = PLACES.length + 1; mr.className = 'sep m';
    mr.textContent = '중기예보 · 지역 단위 (' + MID.tm + ' 발표' + (MID.fill && Object.keys(MID.fill).length ? ' · 빈 날은 ' + MID.fill[Object.keys(MID.fill)[0]].slice(6) + ' 발표분' : '') + ')';
    MID.days.forEach(function(dl, di) {
      var tr2 = tbl.insertRow();
      var d0 = tr2.insertCell(); d0.className = 't s'; d0.textContent = dl;
      PLACES.forEach(function(p) {
        var c2 = tr2.insertCell(); c2.className = 'c mid';
        var m = MID.cells[p.name] && MID.cells[p.name][di];
        if (!m || (!m[0] && !m[1])) { c2.textContent = '–'; c2.style.color = '#9ca3af'; return; }
        var ca = wcode(m[0]), cp = wcode(m[1]);
        var worst = [ca, cp].indexOf('3') >= 0 ? '3' : [ca, cp].indexOf('2') >= 0 ? '2' : [ca, cp].indexOf('1') >= 0 ? '1' : '0';
        var ic = (m[0] === m[1] || !m[1]) ? wicon(m[0]) : wicon(m[0]) + wicon(m[1]);
        c2.insertAdjacentHTML('beforeend', ic);
        var pr = Math.max(+m[2] || 0, +m[3] || 0);
        var s1 = document.createElement('span'); s1.className = 'a'; s1.textContent = pr + '%'; c2.appendChild(s1);
        if (m[4] !== null && m[4] !== undefined && m[5] !== null && m[5] !== undefined) {
          var s2 = document.createElement('span'); s2.className = 'a'; s2.textContent = m[4] + '~' + m[5] + '°'; c2.appendChild(s2);
        }
        c2.style.background = worst === '0' ? '#f3f4f6' : COLORS[worst];
        c2.style.color = worst === '0' ? '#6b7280' : '#fff';
        c2.title = (m[0] || '') + (m[1] && m[1] !== m[0] ? ' / ' + m[1] : '');
      });
    });
  }
  // 중기예보 바: 3~10일 뒤 각 날짜에 눈·비가 오는지 한눈에 (슬라이더와는 별도, 폰에서는 표를 접어도 보임)
  if (MID && MID.days && MID.days.length) {
    var mb = document.getElementById('midbar');
    var mh = '<div class="mh">중기예보 <span>' + MID.tm + ' 발표 · 날짜 클릭 시 IC별 기온</span></div><div class="md">';
    var chips = [];
    function halfOf(di, k) {  // 그날 오전(k=0)/오후(k=1)를 모든 지점에서 모아: 가장 심한 날씨와 가장 높은 확률
      var worst = '?', pr = 0, first = null;
      PLACES.forEach(function(p) {
        var m = MID.cells[p.name] && MID.cells[p.name][di];
        if (!m) return;
        var t = m[k] || m[0], c = wcode(t);
        if (!first) first = t;
        if (c === '3' || (c === '2' && worst !== '3') || (c === '1' && worst !== '3' && worst !== '2') || (c === '0' && worst === '?')) worst = c;
        pr = Math.max(pr, +m[k + 2] || 0);
      });
      var wet = worst === '1' || worst === '2' || worst === '3';
      return {t: wet ? worst : '0', ic: wet ? wsvg(worst === '3' ? 'snow' : worst === '2' ? 'mix' : 'rain') : (first ? wicon(first) : '–'), pr: pr};
    }
    MID.days.forEach(function(dl, di) {
      var daily = PLACES.every(function(p) {  // 8~10일 뒤는 하루 단위로만 와서 한 칸
        var mm = MID.cells[p.name] && MID.cells[p.name][di];
        return !mm || (mm[0] === mm[1] && mm[2] === mm[3]) || !mm[1];
      });
      var tlo = null, thi = null;
      PLACES.forEach(function(p) {
        var m = MID.cells[p.name] && MID.cells[p.name][di];
        if (!m) return;
        if (m[4] !== null && m[4] !== undefined) tlo = tlo === null ? +m[4] : Math.min(tlo, +m[4]);
        if (m[5] !== null && m[5] !== undefined) thi = thi === null ? +m[5] : Math.max(thi, +m[5]);
      });
      var trng = (tlo !== null && thi !== null) ? String(tlo).replace('-', '−') + '/' + String(thi).replace('-', '−') + '°' : '';
      var parts = dl.match(/^(\\d+)\\/(\\d+)\\((.)\\)$/) || [0, '', dl, ''];
      function hb(h, k, lab) {
        return '<div class="hf t' + h.t + (k < 0 ? ' d' : '') + '" data-di="' + di + '" data-h="' + k + '">' + (lab ? '<span class="lb">' + lab + '</span>' : '') + '<span class="ic">' + h.ic + '</span><span class="pc">' + h.pr + '%</span></div>';
      }
      var hh = daily ? hb(halfOf(di, 0), -1, '') : hb(halfOf(di, 0), 0, '오전') + hb(halfOf(di, 1), 1, '오후');  // 왼쪽 오전 / 오른쪽 오후
      chips.push({dl: dl, di: di});
      mh += '<div class="dc" data-di="' + di + '"><div class="hd"><b>' + parts[3] + '</b><small>' + (+parts[1]) + '/' + (+parts[2]) + '</small></div><div class="row">' + hh + '</div>' + (trng ? '<div class="tp">' + trng + '</div>' : '<div class="tp">&nbsp;</div>') + '</div>';
    });
    mb.innerHTML = mh + '</div><div id="midd"></div>';
    mb.classList.add('on');
    [].forEach.call(mb.querySelectorAll('.dc'), function(el) {
      el.onclick = function() { showMid(+el.getAttribute('data-di'), -1); };  // 요일·기온 쪽을 누르면 하루 전체
    });
    [].forEach.call(mb.querySelectorAll('.hf'), function(el) {
      el.onclick = function(ev) { ev.stopPropagation(); showMid(+el.getAttribute('data-di'), +el.getAttribute('data-h')); };  // 오전/오후를 각각 누르면 그 반나절
    });
  }
  document.getElementById('scroll').appendChild(tbl);

  var panel = document.getElementById('panel'), head = document.getElementById('head');
  var rng = document.getElementById('rng'), sum = document.getElementById('sum');
  rng.min = 0; rng.max = TIMES.length - 1; rng.step = 1;
  // 게이지바: 시각별로 어느 지점이든 눈/비 예보가 있으면 그 색으로 칠함 (눈 > 비/눈 > 비 순으로 우선)
  (function() {
    var n = TIMES.length, T = 22, stops = [], BC = {snow: '#2563eb', mix: '#7c3aed', rain: '#059669', none: '#e5e7eb'};
    function pos(f) { return 'calc(' + (T / 2) + 'px + (100% - ' + T + 'px) * ' + f.toFixed(4) + ')'; }
    for (var i = 0; i < n; i++) {
      var best = 'none';
      PLACES.forEach(function(p) {
        var k = kind(p.codes[i]);
        if (k === 'snow' || (k === 'mix' && best !== 'snow') || (k === 'rain' && best === 'none')) best = k;
      });
      var a = n > 1 ? Math.max(0, (i - 0.5) / (n - 1)) : 0, b = n > 1 ? Math.min(1, (i + 0.5) / (n - 1)) : 1;
      var from = i === 0 ? '0%' : pos(a), to = i === n - 1 ? '100%' : pos(b);
      stops.push(BC[best] + ' ' + from + ' ' + to);
    }
    rng.style.backgroundImage = 'linear-gradient(to right,' + stops.join(',') + ')';
    // 날짜가 바뀌는 지점에 눈금과 '날짜(요일)' 표시 -> 눈·비 색이 며칠 언제인지 바로 보임
    var dh = '', gs = [];
    TD.forEach(function(t, i) {  // 날짜별 구간 [시작, 끝] 모으기
      if (!gs.length || gs[gs.length - 1].t !== t[0]) gs.push({t: t[0], a: i, z: i}); else gs[gs.length - 1].z = i;
    });
    gs.forEach(function(g, gi) {
      var fs = g.a === 0 ? 0 : (g.a - 0.5) / (n - 1), fe = g.z === n - 1 ? 1 : (g.z + 0.5) / (n - 1);
      var pd = g.t.split('/'), pe = (pd[1] || '').split('(');  // '12/05(토)' -> '12.5(토)' 한 줄
      var lab = pd.length > 1 ? (+pd[0]) + '.' + (+pe[0]) + '<br>(' + (pe[1] || '') : g.t;
      dh += '<i' + (gi > 0 ? '' : ' class="f"') + ' style="left:' + pos(fs) + '"></i>';
      // 글자는 눈금 바로 밑에서 시작 (눈금 = 그 날짜가 시작되는 지점)
      dh += '<b data-w="' + (fe - fs).toFixed(4) + '" style="left:' + pos(fs) + '">' + lab + '</b>';
    });
    var dEl = document.getElementById('days');
    dEl.innerHTML = dh;
    function centerOn(el, minL, maxR) {  // 글자 가운데를 눈금 바로 밑/위에 맞춤. 양 끝에서 잘리면 안쪽으로만 당김. [왼쪽, 폭] 반환
      el.style.transform = 'translateX(-50%)';
      var r = el.getBoundingClientRect(), w = r.right - r.left, L = r.left, sh = 0;
      if (L + w > maxR) sh = maxR - (L + w); else if (L < minL) sh = minL - L;
      if (sh) el.style.transform = 'translateX(calc(-50% + ' + sh + 'px))';
      return [L + sh, w];
    }
    function fitDays() {  // 눈금 정중앙 밑에 날짜를 두되, 한 줄에 다 들어갈 때까지 글자를 줄임 (그래도 안 되면 한 줄 아래로)
      var bs = dEl.querySelectorAll('b'), minL = dEl.getBoundingClientRect().left - 12, maxR = dEl.getBoundingClientRect().right + 12, q;
      function place() {
        var rr = [-1e9, -1e9, -1e9], nrow = 1, step = (bs.length ? bs[0].offsetHeight : 24) + 1;
        for (q = 0; q < bs.length; q++) { bs[q].style.visibility = 'visible'; bs[q].style.top = ''; }
        for (q = 0; q < bs.length; q++) {
          var cp = centerOn(bs[q], minL, maxR), w = cp[1], L = cp[0], row = -1, k;
          if (q === 1 && L < rr[0] + 3) { bs[0].style.visibility = 'hidden'; rr[0] = -1e9; }  // 오늘 남은 시간이 짧아 첫 글자가 다음 날과 겹치면 첫 글자(위 큰 제목에 이미 나옴)를 숨김
          for (k = 0; k < 3; k++) { if (L >= rr[k] + 3) { row = k; break; } }
          if (row < 0) { bs[q].style.visibility = 'hidden'; continue; }
          rr[row] = L + w; bs[q].style.top = (9 + row * step) + 'px'; nrow = Math.max(nrow, row + 1);
        }
        dEl.style.height = (11 + nrow * step) + 'px';
        return nrow;
      }
      var sizes = [10, 9, 8, 7, 6.5];
      for (var z = 0; z < sizes.length; z++) {
        for (q = 0; q < bs.length; q++) bs[q].style.fontSize = sizes[z] + 'px';
        if (place() === 1) break;
      }
    }
    function tightRow() {  // 버튼과 슬라이더 사이가 넓으면 슬라이더(와 눈금)를 양옆으로 늘림
      var rw = document.querySelector('.rw'), pv = document.getElementById('prev'), nx = document.getElementById('next');
      rw.style.marginLeft = rw.style.marginRight = '';
      var dl = rw.getBoundingClientRect().left - pv.getBoundingClientRect().right, dr = nx.getBoundingClientRect().left - rw.getBoundingClientRect().right;
      if (dl > 4) rw.style.marginLeft = (-(dl - 2)) + 'px';
      if (dr > 4) rw.style.marginRight = (-(dr - 2)) + 'px';
    }
    tightRow(); fitDays();
    window.addEventListener('resize', function() { tightRow(); fitDays(); });
    window.addEventListener('load', function() { tightRow(); fitDays(); });  // 글꼴이 늦게 적용돼도 다시 맞춤
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function() { tightRow(); fitDays(); });
  })();
  var grab = document.getElementById('grab');
  grab.onclick = function() {
    var min = panel.classList.toggle('min');
    grab.textContent = min ? '▴ 시간별 표 보기' : '▾ 시간별 표 접기';
    if (!min && rows[cur] && rows[cur].scrollIntoView) rows[cur].scrollIntoView({block: 'nearest'});
  };

  // 예보 발표 시각 / 초단기 구간 / 대체 여부 안내
  // 기상청 발표 일정: 단기예보 3시간마다(02,05,...,23시 정각), 초단기예보 매시 30분. 다음 발표 시각 계산(한국시간)
  function z2(n) { return ('0' + n).slice(-2); }
  var kn = new Date(Date.now() + 9 * 3600 * 1000), nowMin = kn.getUTCHours() * 60 + kn.getUTCMinutes();
  function nextOf(mins) {  // 오늘 남은 발표가 없으면 내일 첫 발표
    for (var q = 0; q < mins.length; q++) if (mins[q] > nowMin) return {t: z2(Math.floor(mins[q] / 60)) + ':' + z2(mins[q] % 60), tom: false};
    return {t: z2(Math.floor(mins[0] / 60)) + ':' + z2(mins[0] % 60), tom: true};
  }
  var SH = [2, 5, 8, 11, 14, 17, 20, 23].map(function(h) { return h * 60; });
  var UL = []; for (var hh = 0; hh < 24; hh++) UL.push(hh * 60 + 30);
  var ns = nextOf(SH), nu = nextOf(UL);
  var todayMD = z2(kn.getUTCMonth() + 1) + '/' + z2(kn.getUTCDate());
  function tm(v) {  // 'MM/DD HH:MM' 에서 오늘 날짜는 생략 (여러 값이면 모두)
    return String(v).split(' / ').map(function(x) {
      return x.indexOf(todayMD + ' ') === 0 ? x.slice(6) : '<small>' + x.slice(0, 5) + '</small>' + x.slice(6);
    }).join(' / ');
  }
  function tile(chip, cls, time, sub) {
    return '<div class="mt"><span class="chip ' + cls + '">' + chip + '</span><span class="mtt">' + time + '</span><span class="mts">' + sub + '</span></div>';
  }
  var mt = '';
  var rg = (META.ultra_range || '').match(/(\\d+)시/g);
  if (META.ultra) mt += tile('초단기', 'u', tm(META.ultra), '다음 <b>' + (nu.tom ? '내일 ' : '') + nu.t + '</b>' + (rg && rg.length > 1 ? ' · ' + rg[0] + '~' + rg[rg.length - 1] : ''));
  if (META.short) mt += tile('단기', 's', tm(META.short), '다음 <b>' + (ns.tom ? '내일 ' : '') + ns.t + '</b>');
  if (MID && MID.tm) { var nm = nextOf([18 * 60]); mt += tile('중기', 'm', tm(MID.tm), '다음 <b>' + (nm.tom ? '내일 ' : '') + nm.t + '</b> · 5~10일 뒤'); }
  if (WRN) mt += tile('특보', 'w', tm(WRN.tm), Object.keys(WRN.zones).length ? '<b style="color:#b45309">노선 지역 ' + Object.keys(WRN.zones).length + '곳 있음</b>' : '노선 지역 없음');
  document.getElementById('meta').innerHTML = mt;
  document.getElementById('upd').onclick = function() { head.classList.toggle('info'); };
  // 폰에서 위쪽 카드를 접어 지도를 넓게 볼 수 있게 (접은 상태는 이 폰에 기억)
  var fb = document.getElementById('fold');
  function setFold(v) {
    head.classList.toggle('fold', v); fb.textContent = v ? '▾ 펼치기' : '▴ 접기';
    try { localStorage.setItem('fold', v ? '1' : '0'); } catch (e) {}
  }
  var f0 = false; try { f0 = localStorage.getItem('fold') === '1'; } catch (e) {}
  setFold(f0);
  fb.onclick = function() { setFold(!head.classList.contains('fold')); };

  var mobile0 = window.innerWidth <= 700;
  if (mobile0) { panel.classList.add('min'); grab.textContent = '▴ 시간별 표 보기'; }
  var cur = 0, curMid = -1, curHalf = -1;
  function show(i) {
    i = Math.max(0, Math.min(TIMES.length - 1, i)); cur = i; rng.value = i;
    document.getElementById('wt').textContent = TIMES[i];
    var kd = document.getElementById('kind');
    kd.textContent = ULTRA[i] ? '초단기' : '단기';
    kd.className = 'chip ' + (ULTRA[i] ? 'u' : 's');
    rows.forEach(function(r, k) { r.classList.toggle('sel', k === i); });
    clearMidSel(); curMid = -1; curHalf = -1;
    paintRoute(i);
    if (rows[i].scrollIntoView) rows[i].scrollIntoView({block: 'nearest'});

    var g = {snow: [], mix: [], rain: [], unk: 0}, temps = [];
    PLACES.forEach(function(p, j) {
      var mc = p.codes[i], mt2 = p.temps[i];
      var ma = amt(p, i);
      var lab = {n: p.name, a: ma};
      if (mc === '3' || mc === '7') g.snow.push(lab);
      else if (mc === '2' || mc === '6') g.mix.push(lab);
      else if (mc === '1' || mc === '4' || mc === '5') g.rain.push(lab);
      else if (mc === '?') g.unk++;
      if (mt2 !== null && mt2 !== undefined) temps.push(mt2);
      mk[j].setStyle({fillColor: COLORS[mc]});
      mk[j].setTooltipContent('<b>' + p.name + '</b> ' + (ICON[mc] ? NAMES[mc] + ' ' : '') + fmt(mt2) + (ICON[mc] && ma ? ' · ' + ma : ''));
    });
    var lines = [];
    if (g.snow.length) lines.push(rowHtml(wsvg('snow') + ' 눈', g.snow));
    if (g.mix.length) lines.push(rowHtml(wsvg('mix') + ' 비/눈', g.mix));
    if (g.rain.length) lines.push(rowHtml(wsvg('rain') + ' 비', g.rain));
    if (!lines.length) lines.push('<div>' + (g.unk === PLACES.length ? '자료 없음' : '✅ 비·눈 예보 없음') + '</div>');
    sum.className = g.snow.length ? 'snow' : g.mix.length ? 'mix' : g.rain.length ? 'rain' : 'clear';
    sum.innerHTML = lines.join('');
    var tmp = document.getElementById('tmp');
    var lo = null, hi = null;
    PLACES.forEach(function(p) { var t = p.temps[i]; if (t === null || t === undefined) return;
      if (lo === null || t < lo.t) lo = {t: t, n: p.name}; if (hi === null || t > hi.t) hi = {t: t, n: p.name}; });
    tmp.className = '';
    tmp.innerHTML = lo ? ('기온 최저 <span class="lo">' + fmt(lo.t) + '</span> <span class="nm">' + lo.n + '</span> · 최고 <span class="hi">' + fmt(hi.t) + '</span> <span class="nm">' + hi.n + '</span>') : '';
  }
  rng.oninput = function() { show(parseInt(rng.value)); };

  // ---- 중기예보 날짜를 눌렀을 때: 지도·위쪽 카드를 그 날의 중기예보로 바꿈 (시간별 노선 색칠과 기온은 숨김)
  function clearMidSel() {
    [].forEach.call(document.querySelectorAll('#midbar .dc, #midbar .hf'), function(x) { x.classList.remove('sel'); });
    var md0 = document.getElementById('midd'); if (md0) md0.innerHTML = '';
  }
  function showMid(di, hf) {  // hf: 0=오전, 1=오후, -1(없음)=하루 전체
    if (hf === undefined || hf === null) hf = -1;
    curMid = di; curHalf = hf;
    var tHalf = hf === 0 || hf === 1;
    [].forEach.call(document.querySelectorAll('#midbar .dc'), function(x) { x.classList.toggle('sel', !tHalf && +x.getAttribute('data-di') === di); });
    [].forEach.call(document.querySelectorAll('#midbar .hf'), function(x) { x.classList.toggle('sel', +x.getAttribute('data-di') === di && (tHalf ? +x.getAttribute('data-h') === hf : x.getAttribute('data-h') === '-1')); });
    rows.forEach(function(r) { r.classList.remove('sel'); });
    segLines.forEach(function(ln) { ln.setStyle({opacity: 0}); });   // 시간별 노선 색칠 숨김
    document.getElementById('wt').textContent = MID.days[di] + (hf === 0 ? ' 오전' : hf === 1 ? ' 오후' : '');
    var kd = document.getElementById('kind'); kd.textContent = '중기'; kd.className = 'chip m';
    var g = {snow: [], mix: [], rain: [], unk: 0}, temps = [];
    PLACES.forEach(function(p, j) {
      var m = MID.cells[p.name] && MID.cells[p.name][di], rn = MID.reg && MID.reg[p.name];
      var code = '?';
      if (m) {
        var ab = tHalf ? [wcode(m[hf] || m[0])] : [wcode(m[0]), wcode(m[1])];
        code = ab.indexOf('3') >= 0 ? '3' : ab.indexOf('2') >= 0 ? '2' : ab.indexOf('1') >= 0 ? '1' : ab.indexOf('0') >= 0 ? '0' : '?';
      }
      var pr = m ? (tHalf ? (+m[hf + 2] || 0) : Math.max(+m[2] || 0, +m[3] || 0)) : 0, a = pr + '%';
      var rg = (m && m[4] !== null && m[4] !== undefined && m[5] !== null && m[5] !== undefined) ? m[4] + '~' + m[5] + '°' : '';
      if (m && m[4] !== null && m[4] !== undefined) temps.push(+m[4]);
      if (m && m[5] !== null && m[5] !== undefined) temps.push(+m[5]);
      if (code === '3') g.snow.push({n: p.name, a: a}); else if (code === '2') g.mix.push({n: p.name, a: a});
      else if (code === '1') g.rain.push({n: p.name, a: a}); else if (code === '?') g.unk++;
      mk[j].setStyle({fillColor: COLORS[code]});
      mk[j].setTooltipContent('<b>' + p.name + '</b> ' + (m ? (tHalf ? wicon(m[hf] || m[0]) : wicon(m[0]) + (m[1] && m[1] !== m[0] ? wicon(m[1]) : '')) : '–') + (rg ? ' ' + rg : '') + (code !== '0' && code !== '?' ? ' · ' + a : ''));
    });
    var lines = [];
    if (g.snow.length) lines.push(rowHtml(wsvg('snow') + ' 눈', g.snow));
    if (g.mix.length) lines.push(rowHtml(wsvg('mix') + ' 비/눈', g.mix));
    if (g.rain.length) lines.push(rowHtml(wsvg('rain') + ' 비', g.rain));
    if (!lines.length) lines.push('<div>' + (g.unk === PLACES.length ? '자료 없음' : '✅ 비·눈 예보 없음') + '</div>');
    sum.className = g.snow.length ? 'snow' : g.mix.length ? 'mix' : g.rain.length ? 'rain' : 'clear';
    sum.innerHTML = lines.join('');
    document.getElementById('tmp').className = 'mid';
    document.getElementById('tmp').textContent = temps.length ? ('지점 시군 기온 ' + fmt(Math.min.apply(null, temps)) + ' ~ ' + fmt(Math.max.apply(null, temps)) + ' · 중기예보(지역 단위)') : '';
  }
  document.getElementById('prev').onclick = function() { show(cur - 1); };
  document.getElementById('next').onclick = function() { show(cur + 1); };

  // 열어 본 '지금' 시각(한국시간)에 맞는 줄을 처음에 선택
  function z(n) { return ('0' + n).slice(-2); }
  var d = new Date(Date.now() + 9 * 3600 * 1000);
  var nk = '' + d.getUTCFullYear() + z(d.getUTCMonth() + 1) + z(d.getUTCDate()) + z(d.getUTCHours());
  var start = KEYS.length - 1;
  for (var i = 0; i < KEYS.length; i++) { if (KEYS[i] >= nk) { start = i; break; } }
  show(start);

  // 새로고침: 서버는 5분마다 갱신되므로 화면은 5분마다만 새로 불러옴. 보는 중에 날아가지 않게
  //  (1) 최근 2분 안에 만졌으면 미루고, (2) 새로고침 뒤에도 보던 시각/중기 날짜/표 열림 상태를 되살림. 위치 수정 모드(#edit)에서는 안 함
  var lastAct = Date.now(), loadedAt = Date.now();
  ['pointerdown', 'touchstart', 'keydown', 'wheel'].forEach(function(ev) {
    document.addEventListener(ev, function() { lastAct = Date.now(); }, {passive: true});
  });
  try {  // 새로고침 직전에 저장해 둔 상태 되살리기 (15분 이내 것만)
    var sv = JSON.parse(sessionStorage.getItem('st') || 'null');
    if (sv && Date.now() - sv.t < 15 * 60 * 1000) {
      if (sv.mid >= 0 && MID && MID.days && MID.days[sv.mid]) showMid(sv.mid, sv.half);
      else if (sv.key) { var ix = KEYS.indexOf(sv.key); if (ix >= 0) show(ix); }
      if (sv.open && panel.classList.contains('min')) grab.onclick();
    }
  } catch (e) {}
  setInterval(function() {
    if (location.hash === '#edit') return;
    var now = Date.now();
    if (now - loadedAt < 5 * 60 * 1000 || now - lastAct < 2 * 60 * 1000) return;  // 5분 지났고, 최근 2분 동안 안 만졌을 때만
    try {
      sessionStorage.setItem('st', JSON.stringify({mid: curMid, half: curHalf, key: KEYS[cur] || null, open: !panel.classList.contains('min'), t: now}));
    } catch (e) {}
    location.replace(location.pathname + '?t=' + now);
  }, 15000);

  // 핀 7개가 카드/표에 가려지지 않게 화면 맞춤
  try {
    var mobile = window.innerWidth <= 700;
    var b = L.latLngBounds(PLACES.map(function(p) { return [p.lat, p.lon]; }).concat(ROUTE));
    MAP.fitBounds(b, {
      paddingTopLeft: [mobile ? 16 : head.offsetWidth + 50, mobile ? head.offsetHeight + 18 : 50],
      paddingBottomRight: [(mobile ? 16 : panel.offsetWidth + 40) + (mobile ? 64 : 80),
                           mobile ? panel.offsetHeight + 18 : 50],
      maxZoom: 12,
      animate: false
    });
    if (mobile) MAP.setZoom(MAP.getZoom() - 0.3, {animate: false});   // 폰: 맞춤 배율에서 조금 더 축소
  } catch (e) {}

  // 위쪽 카드가 길어지면(중기예보 눌러 지점 칩이 두 줄이 되면) 맨 위 지점이 가려지니, 배율은 그대로 두고 지도만 아래로 밀어 줌
  try {
    if (mobile) {
      var topP = PLACES.reduce(function(m, p) { return p.lat > m.lat ? p : m; }, PLACES[0]);
      var botP = PLACES.reduce(function(m, p) { return p.lat < m.lat ? p : m; }, PLACES[0]);
      var keepTop = function() {
        var need = head.getBoundingClientRect().bottom + 26;
        var y = MAP.latLngToContainerPoint([topP.lat, topP.lon]).y;
        if (y >= need) return;
        var room = panel.getBoundingClientRect().top - 22 - MAP.latLngToContainerPoint([botP.lat, botP.lon]).y;  // 아래 지점이 표에 가려지지 않는 한도
        var d = Math.min(need - y, Math.max(room, 0));
        if (d > 0.5) MAP.panBy([0, -d], {animate: false});
      };
      if (window.ResizeObserver) { var ro = new ResizeObserver(function() { setTimeout(keepTop, 30); }); ro.observe(head); ro.observe(panel); }
    }
  } catch (e) {}

  // ---- 위치 수정 모드: 주소 끝에 #edit 를 붙이면 켜짐 ----
  if (location.hash === '#edit') {
    head.style.display = 'none'; panel.style.display = 'none';
    var legendEl = document.getElementById('legend'); if (legendEl) legendEl.style.display = 'none';
    document.getElementById('edit').style.display = 'block';
    var elist = document.getElementById('elist'), etext = document.getElementById('etext');
    var selIdx = 0;
    function mark() {
      mk.forEach(function(m, j) { m.setStyle({radius: j === selIdx ? 12 : 8, weight: j === selIdx ? 4 : 2.5}); });
      var rs = elist.querySelectorAll('input'); if (rs[selIdx]) rs[selIdx].checked = true;
    }
    function dump() {
      etext.value = PLACES.map(function(p) {
        return '    "' + p.name + '": (' + p.lat.toFixed(5) + ', ' + p.lon.toFixed(5) + '),';
      }).join('\\n');
    }
    PLACES.forEach(function(p, i) {
      var lb = document.createElement('label');
      lb.innerHTML = '<input type="radio" name="ep"> ' + p.name;
      lb.querySelector('input').onchange = function() { selIdx = i; mark(); };
      elist.appendChild(lb);
    });
    MAP.on('click', function(e) {
      var p = PLACES[selIdx];
      p.lat = e.latlng.lat; p.lon = e.latlng.lng;
      mk[selIdx].setLatLng(e.latlng);
      selIdx = (selIdx + 1) % PLACES.length;
      mark(); dump();
    });
    document.getElementById('ecopy').onclick = function() {
      etext.select();
      try { document.execCommand('copy'); } catch (e) {}
      if (navigator.clipboard) { try { navigator.clipboard.writeText(etext.value); } catch (e) {} }
      document.getElementById('emsg').textContent = '복사됨!';
    };
    mark(); dump();
  }
});
"""


# ---------------- 기상특보 (노선이 지나는 시군 구역) ----------------
# 구역 경계: 통계청 2018 시군구 경계를 노선이 지나는 5곳만 뽑아 단순화한 것 ([위도, 경도] 목록)
ZONES_GEO = json.loads(r'''{"함양":[[[35.7633,127.6843],[35.7577,127.6994],[35.7474,127.7097],[35.7311,127.7162],[35.7197,127.7337],[35.7311,127.7481],[35.7335,127.7552],[35.7308,127.761],[35.721,127.7641],[35.7129,127.777],[35.707,127.7816],[35.7042,127.7954],[35.6957,127.8012],[35.6859,127.8034],[35.6857,127.8114],[35.681,127.8127],[35.6751,127.8184],[35.6756,127.8216],[35.6698,127.8264],[35.6699,127.8329],[35.6595,127.8348],[35.6608,127.8381],[35.6565,127.8468],[35.6594,127.8615],[35.6632,127.8621],[35.6709,127.869],[35.6694,127.8769],[35.6671,127.8778],[35.6633,127.8753],[35.6519,127.8744],[35.6427,127.8751],[35.641,127.8779],[35.634,127.8707],[35.6256,127.8695],[35.6211,127.8714],[35.6112,127.8632],[35.608,127.8641],[35.5965,127.8538],[35.5946,127.8472],[35.5872,127.8426],[35.5831,127.8352],[35.5773,127.8355],[35.5779,127.8504],[35.5694,127.8564],[35.5606,127.8523],[35.558,127.8478],[35.5458,127.8404],[35.5399,127.832],[35.5291,127.8243],[35.5254,127.8169],[35.5217,127.816],[35.5166,127.8233],[35.5097,127.8203],[35.5066,127.8229],[35.4997,127.8228],[35.4907,127.8163],[35.4912,127.8061],[35.4894,127.8054],[35.4856,127.8053],[35.4827,127.8095],[35.4781,127.8077],[35.4705,127.814],[35.4665,127.7967],[35.4591,127.7823],[35.4518,127.7894],[35.446,127.7893],[35.4443,127.7858],[35.4469,127.7773],[35.4447,127.7733],[35.4397,127.7727],[35.4393,127.7759],[35.4343,127.78],[35.4262,127.7689],[35.4207,127.77],[35.4153,127.7593],[35.4027,127.7585],[35.3971,127.7484],[35.3832,127.7526],[35.3724,127.7386],[35.3648,127.7388],[35.3612,127.7341],[35.3552,127.7329],[35.3471,127.7352],[35.3375,127.7312],[35.3344,127.7185],[35.3158,127.6996],[35.3227,127.6839],[35.3206,127.6647],[35.3288,127.6582],[35.3246,127.6402],[35.3326,127.6207],[35.3422,127.6233],[35.3559,127.6122],[35.3659,127.6102],[35.3769,127.6257],[35.3847,127.6253],[35.3992,127.6363],[35.4027,127.6464],[35.4139,127.6568],[35.4144,127.6605],[35.4262,127.6636],[35.4274,127.6658],[35.4356,127.6652],[35.4457,127.6741],[35.4487,127.6704],[35.4475,127.6612],[35.4516,127.6534],[35.4491,127.6452],[35.4594,127.6367],[35.4782,127.6366],[35.4869,127.6531],[35.4913,127.65],[35.4979,127.6504],[35.5001,127.6442],[35.5133,127.6336],[35.5202,127.6344],[35.5253,127.6257],[35.5314,127.6253],[35.536,127.6287],[35.5337,127.6247],[35.5338,127.6207],[35.5366,127.6192],[35.5356,127.6127],[35.5409,127.6093],[35.5474,127.5968],[35.5534,127.5915],[35.5539,127.5849],[35.5648,127.5888],[35.5737,127.5961],[35.5776,127.6048],[35.5816,127.6063],[35.5839,127.6112],[35.5949,127.6075],[35.5989,127.6121],[35.6082,127.613],[35.6104,127.6182],[35.6151,127.6214],[35.6185,127.6353],[35.6291,127.6257],[35.638,127.6245],[35.6416,127.6203],[35.6461,127.6201],[35.651,127.6222],[35.6566,127.6295],[35.664,127.6289],[35.6728,127.6405],[35.679,127.6391],[35.6929,127.6418],[35.7014,127.6498],[35.7038,127.6494],[35.7058,127.6574],[35.7099,127.661],[35.7158,127.6599],[35.7249,127.6631],[35.7375,127.6604],[35.7416,127.6631],[35.7608,127.6623],[35.7688,127.6658],[35.7714,127.6695],[35.7709,127.6758],[35.7633,127.6843]]],"장수":[[[35.8241,127.621],[35.8148,127.6295],[35.8185,127.6343],[35.8122,127.6467],[35.8117,127.6549],[35.8181,127.6635],[35.8098,127.6708],[35.8103,127.6773],[35.8039,127.6868],[35.7955,127.6882],[35.7882,127.6997],[35.7777,127.6848],[35.7685,127.6794],[35.7714,127.6695],[35.764,127.6635],[35.7416,127.6631],[35.7375,127.6604],[35.7249,127.6631],[35.7158,127.6599],[35.7099,127.661],[35.7058,127.6574],[35.7038,127.6494],[35.7014,127.6498],[35.6929,127.6418],[35.679,127.6391],[35.6728,127.6405],[35.664,127.6289],[35.6566,127.6295],[35.651,127.6222],[35.6461,127.6201],[35.6416,127.6203],[35.638,127.6245],[35.6291,127.6257],[35.6185,127.6353],[35.6151,127.6214],[35.6104,127.6182],[35.6082,127.613],[35.5989,127.6121],[35.5949,127.6075],[35.5839,127.6112],[35.5816,127.6063],[35.5776,127.6048],[35.5737,127.5961],[35.5648,127.5888],[35.5528,127.5842],[35.5475,127.5785],[35.5461,127.5728],[35.5347,127.5715],[35.5333,127.5686],[35.5248,127.5685],[35.5189,127.5711],[35.5139,127.58],[35.502,127.5801],[35.4909,127.5635],[35.4801,127.5596],[35.4735,127.5618],[35.4678,127.545],[35.4716,127.5416],[35.4704,127.5358],[35.4789,127.515],[35.4811,127.5153],[35.4858,127.5267],[35.4958,127.5273],[35.4983,127.5161],[35.5089,127.5134],[35.5146,127.5036],[35.5217,127.5016],[35.5271,127.4913],[35.5341,127.4924],[35.5408,127.4709],[35.5464,127.4675],[35.5465,127.4562],[35.5401,127.4528],[35.5472,127.4412],[35.5516,127.4402],[35.5505,127.4241],[35.5608,127.4105],[35.5601,127.4056],[35.5531,127.3992],[35.5483,127.4026],[35.5461,127.3841],[35.558,127.3637],[35.5668,127.3635],[35.5764,127.3789],[35.5836,127.377],[35.5866,127.3718],[35.5981,127.3749],[35.6062,127.3727],[35.6132,127.3817],[35.6148,127.4253],[35.6221,127.4363],[35.6189,127.4427],[35.6214,127.4687],[35.6288,127.4701],[35.6375,127.4664],[35.6471,127.4739],[35.6547,127.4741],[35.6586,127.4777],[35.6611,127.4766],[35.6676,127.4642],[35.6746,127.4598],[35.6848,127.4669],[35.693,127.4649],[35.7025,127.4778],[35.7184,127.4761],[35.7223,127.4835],[35.7369,127.4952],[35.7543,127.5225],[35.7712,127.5128],[35.7777,127.5111],[35.7864,127.5134],[35.7916,127.5108],[35.7995,127.5133],[35.803,127.5184],[35.8122,127.5214],[35.8153,127.5331],[35.8068,127.5429],[35.8082,127.5529],[35.8003,127.5591],[35.7976,127.5673],[35.7944,127.5701],[35.7939,127.5787],[35.8029,127.5919],[35.8085,127.5946],[35.8053,127.599],[35.8066,127.6006],[35.8298,127.6067],[35.8388,127.6178],[35.8389,127.62],[35.8313,127.6227],[35.8241,127.621]]],"무주":[[[36.0668,127.6446],[36.0626,127.6484],[36.058,127.6491],[36.0559,127.6544],[36.0382,127.6609],[36.0387,127.6691],[36.0416,127.6727],[36.0514,127.6698],[36.0627,127.689],[36.058,127.6907],[36.0588,127.695],[36.0459,127.695],[36.0353,127.7019],[36.0357,127.7134],[36.0319,127.7192],[36.0323,127.7348],[36.0248,127.7415],[36.0297,127.7473],[36.0241,127.7539],[36.0252,127.7616],[36.0216,127.7626],[36.0152,127.7593],[36.0123,127.7651],[36.0165,127.7815],[36.0145,127.7876],[36.0266,127.8007],[36.0282,127.816],[36.0352,127.8304],[36.0391,127.8528],[36.0329,127.8557],[36.0315,127.8606],[36.0243,127.8661],[36.0225,127.8768],[36.0089,127.8757],[36.0025,127.8786],[35.9969,127.8756],[35.9859,127.8939],[35.9797,127.8896],[35.9777,127.8963],[35.9719,127.8963],[35.9569,127.9023],[35.9512,127.9101],[35.9459,127.9101],[35.9406,127.9061],[35.9342,127.8957],[35.9289,127.8822],[35.9195,127.8824],[35.9148,127.8882],[35.9096,127.8851],[35.9099,127.8795],[35.904,127.8693],[35.9065,127.8595],[35.897,127.8583],[35.8901,127.8507],[35.8813,127.8537],[35.8776,127.8511],[35.8779,127.8468],[35.8756,127.8449],[35.8703,127.8449],[35.8662,127.8418],[35.8683,127.8266],[35.8625,127.8194],[35.8596,127.8194],[35.8568,127.8145],[35.8536,127.8139],[35.8587,127.8044],[35.8508,127.7838],[35.8432,127.7772],[35.8383,127.7688],[35.8368,127.7578],[35.8444,127.7445],[35.8352,127.738],[35.8271,127.7386],[35.8209,127.7325],[35.8149,127.7312],[35.8125,127.7246],[35.8053,127.724],[35.7973,127.7194],[35.7918,127.7105],[35.7882,127.6997],[35.7916,127.6934],[35.7955,127.6882],[35.8039,127.6868],[35.8103,127.6773],[35.8098,127.6708],[35.8181,127.6635],[35.8117,127.6549],[35.8122,127.6467],[35.8185,127.6343],[35.8148,127.6295],[35.8241,127.621],[35.8313,127.6227],[35.8406,127.6194],[35.8474,127.6248],[35.8593,127.6177],[35.8585,127.6128],[35.8723,127.5992],[35.8776,127.5981],[35.8803,127.6031],[35.8811,127.6016],[35.8817,127.5931],[35.8776,127.5892],[35.8765,127.5813],[35.8789,127.5746],[35.8979,127.5849],[35.9085,127.5767],[35.9127,127.5684],[35.9183,127.5673],[35.9229,127.5631],[35.9234,127.554],[35.9331,127.5486],[35.9375,127.553],[35.9469,127.5549],[35.9542,127.5479],[35.9602,127.5466],[35.9651,127.5395],[35.9708,127.5366],[35.9712,127.5338],[35.9782,127.5369],[35.9775,127.5279],[35.9851,127.5244],[35.9949,127.5359],[36.0005,127.5361],[36.008,127.5321],[36.0117,127.5399],[36.0199,127.5361],[36.0259,127.5388],[36.0326,127.5369],[36.0346,127.532],[36.0408,127.5314],[36.0381,127.5469],[36.0328,127.5522],[36.0312,127.5663],[36.0233,127.5745],[36.0272,127.5826],[36.026,127.5898],[36.021,127.5915],[36.019,127.5963],[36.0119,127.6001],[36.0119,127.6066],[36.001,127.6106],[36.0006,127.6135],[36.008,127.6187],[36.0191,127.6164],[36.0223,127.611],[36.0253,127.6107],[36.0246,127.6229],[36.0269,127.6269],[36.032,127.6284],[36.0295,127.635],[36.0323,127.6397],[36.0354,127.6327],[36.0422,127.6305],[36.0423,127.6251],[36.0392,127.6191],[36.0642,127.6206],[36.0673,127.6239],[36.0667,127.638],[36.0686,127.6382],[36.0668,127.6446]]],"금산":[[[36.2715,127.3776],[36.2623,127.3903],[36.2525,127.3866],[36.2459,127.3879],[36.2429,127.3909],[36.2342,127.3873],[36.2325,127.3993],[36.2229,127.4045],[36.2176,127.4106],[36.2129,127.408],[36.2052,127.4294],[36.1986,127.4335],[36.1948,127.4411],[36.2008,127.4556],[36.207,127.4542],[36.2097,127.4592],[36.2129,127.4603],[36.2148,127.4691],[36.2223,127.4673],[36.2267,127.4778],[36.2297,127.4779],[36.2325,127.4885],[36.2371,127.49],[36.238,127.4926],[36.2406,127.5181],[36.2509,127.5326],[36.2509,127.5368],[36.2473,127.5351],[36.2428,127.5379],[36.2393,127.5494],[36.2255,127.5453],[36.2277,127.5639],[36.2335,127.5703],[36.2328,127.5795],[36.2175,127.5978],[36.2051,127.5997],[36.1952,127.5925],[36.1849,127.5977],[36.1774,127.5931],[36.169,127.6015],[36.16,127.6017],[36.1448,127.5909],[36.1345,127.5894],[36.1235,127.599],[36.1182,127.6055],[36.1185,127.6101],[36.1118,127.6131],[36.1089,127.6191],[36.1049,127.6169],[36.0936,127.6173],[36.0824,127.6321],[36.0736,127.6342],[36.0679,127.6383],[36.0673,127.6239],[36.0642,127.6206],[36.0392,127.6191],[36.0423,127.6251],[36.0422,127.6305],[36.0354,127.6327],[36.0323,127.6397],[36.0295,127.635],[36.032,127.6284],[36.0269,127.6269],[36.0246,127.6229],[36.0253,127.6107],[36.0223,127.611],[36.0191,127.6164],[36.008,127.6187],[36.0008,127.6142],[36.001,127.6106],[36.0119,127.6066],[36.0119,127.6001],[36.019,127.5963],[36.021,127.5915],[36.026,127.5898],[36.0272,127.5826],[36.0233,127.5745],[36.0312,127.5663],[36.0328,127.5522],[36.0381,127.5469],[36.0408,127.5314],[36.0346,127.532],[36.0326,127.5369],[36.0259,127.5388],[36.0199,127.5361],[36.0117,127.5399],[36.008,127.5321],[36.0005,127.5361],[35.9949,127.5359],[35.9851,127.5244],[35.9796,127.5067],[35.9874,127.4993],[35.9862,127.4944],[35.9783,127.4877],[35.9806,127.4759],[35.9881,127.4684],[35.9839,127.4639],[35.9838,127.4558],[35.9932,127.4486],[35.9989,127.4481],[36.0036,127.4442],[36.0066,127.445],[36.0093,127.4372],[36.0146,127.4352],[36.0206,127.4373],[36.0295,127.4346],[36.0227,127.4196],[36.0152,127.4134],[36.0142,127.4073],[36.0087,127.4012],[36.0169,127.392],[36.0162,127.3896],[36.0213,127.3839],[36.0229,127.3765],[36.0306,127.3782],[36.0345,127.3735],[36.0411,127.3736],[36.0545,127.3604],[36.0615,127.3606],[36.0658,127.3643],[36.0682,127.364],[36.0692,127.3595],[36.0762,127.3617],[36.0815,127.357],[36.0869,127.3573],[36.0894,127.3601],[36.0946,127.3502],[36.0983,127.3477],[36.1083,127.3549],[36.1136,127.3531],[36.1179,127.3444],[36.1305,127.3385],[36.1306,127.3228],[36.1459,127.3232],[36.1541,127.3184],[36.1643,127.3191],[36.1678,127.3217],[36.1711,127.3204],[36.1753,127.327],[36.1836,127.3306],[36.1834,127.3355],[36.1967,127.344],[36.1976,127.3476],[36.2041,127.3469],[36.2118,127.353],[36.2139,127.3594],[36.2182,127.3604],[36.2189,127.3642],[36.2267,127.3601],[36.2323,127.3634],[36.2342,127.3619],[36.2436,127.3651],[36.2516,127.3642],[36.2547,127.3596],[36.2691,127.3629],[36.2699,127.3712],[36.2722,127.3725],[36.2715,127.3776]]],"대전":[[[36.2041,127.4309],[36.2129,127.408],[36.2176,127.4106],[36.2229,127.4045],[36.2325,127.3993],[36.2342,127.3873],[36.2429,127.3909],[36.2459,127.3879],[36.2525,127.3866],[36.2623,127.3903],[36.2715,127.3776],[36.2722,127.3725],[36.2699,127.3712],[36.2691,127.3629],[36.2622,127.3602],[36.2547,127.3596],[36.2516,127.3642],[36.2436,127.3651],[36.2342,127.3619],[36.2323,127.3634],[36.2267,127.3601],[36.2189,127.3642],[36.2185,127.3606],[36.2139,127.3594],[36.2118,127.353],[36.208,127.3495],[36.2033,127.3467],[36.1976,127.3476],[36.1967,127.344],[36.1834,127.3355],[36.1835,127.3327],[36.1942,127.3298],[36.2007,127.3336],[36.2041,127.3281],[36.2037,127.323],[36.2134,127.3215],[36.2213,127.3153],[36.2297,127.3036],[36.2226,127.3032],[36.2215,127.2973],[36.2231,127.2938],[36.2298,127.2923],[36.2358,127.2818],[36.2524,127.2794],[36.2585,127.2826],[36.2647,127.2918],[36.2652,127.2812],[36.2761,127.2588],[36.291,127.2467],[36.2969,127.2541],[36.2957,127.2598],[36.3019,127.2607],[36.3035,127.2584],[36.3099,127.258],[36.3217,127.2608],[36.3272,127.2598],[36.3285,127.2661],[36.3314,127.2681],[36.3372,127.2654],[36.341,127.2686],[36.3448,127.2791],[36.3541,127.2724],[36.3609,127.2706],[36.3653,127.2777],[36.3749,127.281],[36.3867,127.2781],[36.4146,127.2821],[36.4162,127.2911],[36.4232,127.2964],[36.4247,127.3109],[36.4205,127.3164],[36.4234,127.322],[36.4221,127.3263],[36.4305,127.3405],[36.4357,127.3403],[36.4444,127.3449],[36.4479,127.3534],[36.4559,127.3586],[36.4633,127.3565],[36.4748,127.364],[36.4826,127.3589],[36.4885,127.3602],[36.4886,127.3692],[36.4995,127.3803],[36.5002,127.3839],[36.4855,127.403],[36.4766,127.4042],[36.4618,127.3997],[36.456,127.4021],[36.4564,127.4359],[36.4504,127.4441],[36.4493,127.4513],[36.4561,127.4626],[36.4645,127.4638],[36.4737,127.4703],[36.4766,127.484],[36.4573,127.4783],[36.4528,127.4869],[36.4562,127.5006],[36.4519,127.5045],[36.4412,127.4935],[36.4341,127.4897],[36.4087,127.5016],[36.4096,127.5105],[36.4225,127.5145],[36.4216,127.5209],[36.4234,127.5243],[36.4192,127.5294],[36.4193,127.5423],[36.4121,127.5429],[36.4088,127.5456],[36.3982,127.5597],[36.3949,127.554],[36.3979,127.5392],[36.3917,127.5334],[36.3875,127.5249],[36.3701,127.5266],[36.3543,127.5224],[36.3461,127.512],[36.3463,127.5074],[36.3432,127.5081],[36.3393,127.5006],[36.3256,127.503],[36.3208,127.5],[36.3199,127.496],[36.3164,127.4978],[36.312,127.4946],[36.3057,127.499],[36.3016,127.4974],[36.2999,127.4924],[36.297,127.4912],[36.2828,127.4988],[36.2727,127.4888],[36.2684,127.4903],[36.2612,127.486],[36.2578,127.4898],[36.2514,127.4876],[36.2411,127.4932],[36.2335,127.49],[36.2297,127.4779],[36.226,127.4768],[36.223,127.4679],[36.2152,127.4696],[36.2129,127.4603],[36.2097,127.4592],[36.207,127.4542],[36.2011,127.4559],[36.1948,127.4437],[36.1986,127.4335],[36.2041,127.4309]]]}''')
ZONE_NAME = {"함양": "함양군", "장수": "장수군", "무주": "무주군", "금산": "금산군", "대전": "대전"}
ZONE_PROV = {"함양": ("경상남도", "경남"), "장수": ("전북", "전라북"), "무주": ("전북", "전라북"),
             "금산": ("충청남도", "충남"), "대전": ("대전",)}
WARN_URL = "https://apis.data.go.kr/1360000/WthrWrnInfoService/getPwnStatus"


def split_top(s):
    """괄호 안의 쉼표는 무시하고 가장 바깥 쉼표로만 나눔"""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [x.strip() for x in out if x.strip()]


def zones_in(text):
    """'충청남도(태안, 금산), 대전' 같은 지역 글자에서 우리 구역(함양/장수/무주/금산/대전) 찾기"""
    found = set()
    for tok in split_top(text):
        m = re.match(r"^([^()]+?)\s*(?:\((.*)\))?\s*$", tok, re.S)
        if not m:
            continue
        prov, subs = m.group(1).strip(), m.group(2)
        for z, prefixes in ZONE_PROV.items():
            if not any(prov.startswith(x) for x in prefixes):
                continue
            if z == "대전" or subs is None:  # 대전 전체이거나 도 전체
                found.add(z)
            elif any(z in sub for sub in split_top(subs)):
                found.add(z)
    return found


def parse_warnings(item):
    """특보 통보문 한 건(t1~t7, other 글자)에서 우리 구역의 현재 특보/예비특보를 뽑는다.
    반환: {구역: {"cur": [[종류, 단계]], "pre": [[종류, 시간]]}}"""
    res = {}
    texts = [str(v) for k, v in item.items() if isinstance(v, str) and (k.startswith("t") or k == "other")]
    for text in texts:
        cur_type = None
        for line in re.split(r"[\r\n]+", text):
            line = line.strip()
            m = re.match(r"^o\s*(.+?)(주의보|경보)\s*:\s*(.+)$", line)
            if m:
                for z in zones_in(m.group(3)):
                    d = res.setdefault(z, {"cur": [], "pre": []})
                    if [m.group(1).strip(), m.group(2)] not in d["cur"]:
                        d["cur"].append([m.group(1).strip(), m.group(2)])
                continue
            h = re.match(r"^\(\d+\)\s*(.+?)\s*예비특보", line)
            if h:
                cur_type = h.group(1).strip()
                continue
            if cur_type and line.startswith("o") and ":" in line:
                when, regions = line[1:].split(":", 1)
                for z in zones_in(regions):
                    d = res.setdefault(z, {"cur": [], "pre": []})
                    if [cur_type, when.strip()] not in d["pre"]:
                        d["pre"].append([cur_type, when.strip()])
    return res


MSG_URL = "https://apis.data.go.kr/1360000/WthrWrnInfoService/getWthrWrnMsg"
EV_LINE = re.compile(r"^\((\d+)\)\s*(.+?)\s*:\s*(.+)$")


def _fc_str(v):
    """202611232110 -> '11/23 21:10'"""
    t = str(v)
    return f"{t[4:6]}/{t[6:8]} {t[8:10]}:{t[10:12]}" if len(t) >= 12 else ""


def _kor_time(v):
    """'2026년 11월 23일 21시 00분' -> '11/23 21:00'"""
    m = re.search(r"(\d+)년\s*(\d+)월\s*(\d+)일\s*(\d+)시\s*(\d+)분", v or "")
    return f"{int(m.group(2)):02d}/{int(m.group(3)):02d} {int(m.group(4)):02d}:{int(m.group(5)):02d}" if m else ""


def msg_events(item):
    """통보문 한 건에서 [(종류, 단계, 발표/해제, 우리 구역들, 발효시각)] 을 뽑는다"""
    times = {}
    for line in re.split(r"[\r\n]+", str(item.get("t3", ""))):
        m = EV_LINE.match(line.strip())
        if m:
            times[int(m.group(1))] = _kor_time(m.group(3))
    out = []
    for line in re.split(r"[\r\n]+", str(item.get("t2", ""))):
        m = EV_LINE.match(line.strip())
        if not m:
            continue
        a = re.match(r"^(.+?)(주의보|경보)\s*(.*)$", m.group(2))
        if not a:
            continue
        action = "off" if "해제" in a.group(3) else ("on" if "발표" in a.group(3) else "")
        zs = zones_in(m.group(3))
        if action and zs:
            out.append((a.group(1).strip(), a.group(2), action, zs, times.get(int(m.group(1)), "")))
    return out


def enrich_warnings(zones, msgs):
    """현재 특보/예비특보에 발표시각·발효시각을 붙인다.
    msgs: 통보문 목록(오래된 것 -> 최신). 현재 특보는 [종류, 단계, 발표, 발효], 예비특보는 [종류, 발효예정, 발표, 이전여부]"""
    last_on = {}
    for it in msgs:
        fc = _fc_str(it.get("tmFc", ""))
        for typ, lvl, action, zs, eff in msg_events(it):
            for z in zs:
                if action == "on":
                    last_on[(z, typ, lvl)] = (fc, eff)
                else:
                    last_on.pop((z, typ, lvl), None)
    for z, d in zones.items():
        for x in d["cur"]:
            got = last_on.get((z, x[0], x[1]))
            x += list(got) if got else ["", ""]
        for x in d["pre"]:
            first, older = "", False
            for k in range(len(msgs) - 1, -1, -1):  # 최신부터 거슬러 올라가 처음 나온 통보문을 찾음
                pw = parse_warnings(msgs[k]).get(z, {"pre": []})["pre"]
                if [x[0], x[1]] in [y[:2] for y in pw]:
                    first, older = _fc_str(msgs[k].get("tmFc", "")), (k == 0)
                else:
                    break
            x += [first, older]
    return zones


def fetch_warn_msgs():
    """최근 이틀치 특보 통보문(전국 108). 실패하면 빈 목록 -> 시각 없이 표시"""
    now = now_kst()
    params = {"serviceKey": SERVICE_KEY, "pageNo": 1, "numOfRows": 100, "dataType": "JSON", "stnId": 108,
              "fromTmFc": (now - timedelta(days=1)).strftime("%Y%m%d"), "toTmFc": now.strftime("%Y%m%d")}
    for attempt in range(2):
        try:
            r = HTTP.get(MSG_URL, params=params, timeout=25)
            r.raise_for_status()
            j = r.json()
            if j["response"]["header"]["resultCode"] != "00":
                raise RuntimeError(j["response"]["header"].get("resultMsg", ""))
            items = j["response"]["body"]["items"]["item"]
            if isinstance(items, dict):
                items = [items]
            items.sort(key=lambda x: (int(x.get("tmFc", 0)), int(x.get("tmSeq", 0))))
            return items
        except Blocked:
            return []
        except Exception as e:
            print(f"특보 통보문 조회 실패({attempt + 1}/2): {e}")
            time.sleep(2)
    return []


def fetch_warnings():
    """기상특보 현황 통보문 중 가장 최근 발표분을 읽는다. 실패하면 None (화면에는 특보 표시를 하지 않음)"""
    params = {"serviceKey": SERVICE_KEY, "pageNo": 1, "numOfRows": 10, "dataType": "JSON"}
    for attempt in range(5):
        try:
            r = HTTP.get(WARN_URL, params=params, timeout=20)
            r.raise_for_status()
            j = r.json()
            if j["response"]["header"]["resultCode"] != "00":
                raise RuntimeError(j["response"]["header"].get("resultMsg", ""))
            items = j["response"]["body"]["items"]["item"]
            if isinstance(items, dict):
                items = [items]
            items.sort(key=lambda x: (int(x.get("tmFc", 0)), int(x.get("tmSeq", 0))))
            it = items[-1]
            tm = str(it.get("tmFc", ""))
            when = f"{tm[4:6]}/{tm[6:8]} {tm[8:10]}:{tm[10:12]}" if len(tm) >= 12 else ""
            zones = parse_warnings(it)
            try:
                zones = enrich_warnings(zones, fetch_warn_msgs())
            except Exception as e:
                print("특보 시각 정리 실패:", e)
            return {"tm": when, "zones": zones}
        except Blocked:
            print("특보: 접속이 안 되어 건너뜀")
            return None
        except Exception as e:
            print(f"특보 조회 실패({attempt + 1}/5): {e}")
            if attempt < 4:
                time.sleep(3 * (attempt + 1))
    return None


def main():
    now = now_kst()
    start = now.replace(minute=0, second=0, microsecond=0)
    limit = now + timedelta(hours=HOURS_AHEAD)
    sbases, ubases, obases = short_bases(now), ultra_bases(now), obs_bases(now)
    last_obs_err = None
    SHORT_CACHE.update(load_short_cache())
    FRESH = set()
    print(f"현재(한국시간) {now:%m/%d %H:%M} / 단기예보 후보 {sbases} / 초단기예보 후보 {ubases}\n")
    print(f"서비스키: {'있음' if SERVICE_KEY else '없음'} (길이 {len(SERVICE_KEY or '')}자, 인코딩된 형태(%) {'맞음' if '%' in (SERVICE_KEY or '') else '아님'})")
    if not SERVICE_KEY:
        print("인증키가 없습니다. key.txt 에 키를 저장하거나 SERVICE_KEY 환경변수를 설정하세요.")
        sys.exit(1)

    def fetch_first(endpoint, nx, ny, bases, rows):
        """최신 발표분을 먼저 시도하고, 아직 자료가 없으면 직전 발표분 사용"""
        last = None
        for idx, (d, t) in enumerate(bases):
            try:
                return _fetch(endpoint, nx, ny, d, t, rows), (d, t), idx
            except Exception as e:
                last = e
        raise last

    def short_for(name, nx, ny):
        """단기예보는 3시간마다만 바뀌므로, 새 발표가 있을 때만 부르고 나머지는 저장해 둔 값을 쓴다"""
        c = SHORT_CACHE.get(name)
        if c and tuple(c["base"]) == sbases[0]:
            return {(a, b): (v, t, r, sn) for a, b, v, t, r, sn in c["rows"]}, sbases[0], 0
        try:
            rows = _fetch("getVilageFcst", nx, ny, sbases[0][0], sbases[0][1], 2000)
            base, idx = sbases[0], 0
        except Exception as e:
            if c:  # 새 발표가 아직 없거나 실패 -> 저장해 둔 이전 값
                return {(a, b): (v, t, r, sn) for a, b, v, t, r, sn in c["rows"]}, tuple(c["base"]), 1
            rows = _fetch("getVilageFcst", nx, ny, sbases[1][0], sbases[1][1], 2000)
            base, idx = sbases[1], 1
        SHORT_CACHE[name] = {"base": list(base), "rows": [[a, b, *v] for (a, b), v in rows.items()]}
        FRESH.add(name)
        return dict(rows), base, idx

    def load(name):
        lat, lon = PLACES[name]
        nx, ny = latlon_to_grid(lat, lon)
        merged, sb, sidx = short_for(name, nx, ny)
        ub, uidx, ukeys = None, 0, set()
        try:  # 가까운 6시간은 초단기예보로 덮어쓰기 (더 정확). 적설은 초단기에 없어 단기값 유지
            ultra, ub, uidx = fetch_first("getUltraSrtFcst", nx, ny, ubases, 100)
            for k, (v, t, r, _) in ultra.items():
                merged[k] = (v, t, r, merged[k][3] if k in merged else "")
                ukeys.add(k[0] + k[1][:2])  # 초단기가 적용된 시각 (YYYYMMDDHH)
        except Exception as e:
            print(f"  ({name}: 초단기예보 실패 - 단기예보만 사용: {e})")
        ob, oidx, obs = None, 0, None
        for idx, (d, t) in enumerate(obases):  # 관측: 최신 정시 -> 없으면 직전 정시
            try:
                obs, ob, oidx = _fetch_obs(nx, ny, d, t), (d, t), idx
                break
            except Exception as e:
                last_obs_err = e
        if obs is None:
            print(f"  ({name}: 관측(초단기실황) 실패 - 관측 없이 표시: {last_obs_err})")
        per = {}
        for (d, t), (v, tmp, rain, snow) in merged.items():
            dt = datetime.strptime(d + t, "%Y%m%d%H%M")
            if start <= dt <= limit:
                per[dt.strftime("%Y%m%d%H")] = (v, to_temp(tmp), rain, snow)
        return {"nx": nx, "ny": ny, "per": per, "sb": sb, "sidx": sidx, "ub": ub, "uidx": uidx, "ukeys": ukeys,
                "obs": obs, "ob": ob, "oidx": oidx}

    # 초단기예보 발표(:30) 직후라면, 새 자료가 올라올 때까지 최대 4분 기다리며 1분마다 확인 (다음 5분 실행을 기다리지 않도록)
    if 30 <= now.minute < 55:
        first = next(iter(PLACES))
        fx, fy = latlon_to_grid(*PLACES[first])
        for k in range(4):
            try:
                _fetch("getUltraSrtFcst", fx, fy, ubases[0][0], ubases[0][1], 10)
                break
            except NoData:
                if k < 3:
                    print(f"초단기예보 {ubases[0][1]} 발표 대기 중 ({k + 1}/3)")
                    time.sleep(60)
            except Exception:
                break

    results, pending = {}, list(PLACES)
    for rnd in range(3):  # 실패한 지점은 잠시 뒤 최대 2번 더 시도
        failed = []
        for name in pending:
            try:
                _t = time.time()
                print(f"[{name}] 조회 시작", end="", flush=True)
                results[name] = load(name)
                print(f" -> 완료 {time.time() - _t:.1f}초", flush=True)
            except Exception as e:
                print(f"{name}: 조회 실패 ({e})")
                failed.append(name)
            time.sleep(0.5)
        pending = failed
        if not pending:
            break
        if rnd < 2:
            print(f"-> {len(pending)}곳 실패, 잠시 뒤 다시 시도: {', '.join(pending)}")
            time.sleep(10)

    if FRESH:
        save_caches()
    data = {}
    for name in PLACES:
        if name not in results:
            data[name] = {}
            continue
        nx, ny, per = results[name]["nx"], results[name]["ny"], results[name]["per"]
        data[name] = per
        wet = [f"{hour_label(datetime.strptime(k, '%Y%m%d%H'))} {PTY_NAME[v]}({tp}°"
               + (f", 강수 {r}" if r else "") + (f", 적설 {sn}" if sn else "") + ")"
               for k, (v, tp, r, sn) in sorted(per.items()) if v != "0"]
        print(f"{name} (격자 {nx},{ny}): " + (", ".join(wet) if wet else "비/눈 예보 없음"))

    keys = sorted({k for per in data.values() for k in per})
    if not keys:
        print("\n받아온 예보가 없습니다. 인증키/신청 승인 여부를 확인하세요.")
        sys.exit(1)
    times = [hour_label(datetime.strptime(k, "%Y%m%d%H")) for k in keys]
    td = []
    for k in keys:
        d = datetime.strptime(k, "%Y%m%d%H")
        td.append([f"{d:%m/%d}({WEEK[d.weekday()]})", f"{d:%H}시"])
    ok = [results[n] for n in PLACES if n in results]
    ultra_union = set().union(*[r["ukeys"] for r in ok]) if ok else set()
    ultra_flags = [k in ultra_union for k in keys]
    ukeys_in = [k for k in keys if k in ultra_union]

    def top(field):
        vals = [r[field] for r in ok if r[field] is not None]
        return max(set(vals), key=vals.count) if vals else None

    def all_bases(field):
        vals = sorted({r[field] for r in ok if r[field] is not None})
        return " / ".join(fmt_base(b) for b in vals)

    def fmt_base(b):
        return f"{datetime.strptime(b[0] + b[1], '%Y%m%d%H%M'):%m/%d %H:%M}" if b else ""

    meta = {
        "short": all_bases("sb"),
        "ultra": all_bases("ub"),
        "ultra_range": (hour_label(datetime.strptime(ukeys_in[0], "%Y%m%d%H")) + " ~ "
                        + hour_label(datetime.strptime(ukeys_in[-1], "%Y%m%d%H"))) if ukeys_in else "",
        "short_old": any(r["sidx"] > 0 for r in ok),
        "ultra_old": any(r["ub"] is not None and r["uidx"] > 0 for r in ok),
        "ultra_fail": [n for n in PLACES if n in results and results[n]["ub"] is None],
        "fail": [n for n in PLACES if n not in results],
        "obs": all_bases("ob"),
        "obs_key": (lambda b: b[0] + b[1][:2] if b else "")(top("ob")),
        "obs_old": any(r["ob"] is not None and r["oidx"] > 0 for r in ok),
        "obs_fail": [n for n in PLACES if n in results and results[n]["obs"] is None],
    }
    wrn = fetch_warnings()
    MID_CACHE.update(load_json(MID_CACHE_FILE))
    try:
        mid = fetch_mid(now, FRESH)
    except Exception as e:
        print("중기예보 처리 실패:", e)
        mid = None
    if "mid" in FRESH:
        save_caches()
    print("특보:", json.dumps(wrn, ensure_ascii=False) if wrn else "조회 실패")
    print(f"\n단기예보 발표 {meta['short']} / 초단기예보 발표 {meta['ultra'] or '없음'} ({meta['ultra_range']})"
          f" / 초단기 대체 {meta['ultra_fail']} / 조회 실패 {meta['fail']}")
    print(f"관측(초단기실황) 기준 {meta['obs'] or '없음'} / 관측 실패 {meta['obs_fail']}")
    for n in PLACES:
        o = results.get(n, {}).get("obs")
        if o:
            print(f"  관측 {n}: {PTY_NAME.get(o['code'], o['code'])} {o['temp']}°" + (f" 강수 {o['rain']}" if o["rain"] else ""))
    # 관측(정시 기준)이 그 지점의 초단기예보(30분 발표)보다 나중 시각이면, 관측 시각의 값을 관측값으로 바꿔 넣는다
    for n in PLACES:
        r = results.get(n)
        if not r or r["obs"] is None or r["ob"] is None:
            continue
        k = r["ob"][0] + r["ob"][1][:2]
        if k not in keys:
            continue
        obs_dt = datetime.strptime(r["ob"][0] + r["ob"][1], "%Y%m%d%H%M")
        if r["ub"] is not None and datetime.strptime(r["ub"][0] + r["ub"][1], "%Y%m%d%H%M") >= obs_dt:
            continue  # 예보가 더 최신이면 예보를 그대로 사용
        o = r["obs"]
        old = data[n].get(k, ("?", None, "", ""))
        snow_amt = old[3] if o["code"] in ("3", "7") else ""
        data[n][k] = (o["code"], o["temp"], o["rain"] or "", snow_amt)
    places_js = [{"name": n, "lat": la, "lon": lo,
                  "codes": [data[n].get(k, ("?", None, "", ""))[0] for k in keys],
                  "temps": [data[n].get(k, ("?", None, "", ""))[1] for k in keys],
                  "rain": [data[n].get(k, ("?", None, "", ""))[2] for k in keys],
                  "snow": [data[n].get(k, ("?", None, "", ""))[3] for k in keys]}
                 for n, (la, lo) in PLACES.items()]

    # ---- 노선 전체 날씨: 노선이 지나는 격자 중 IC/JC가 아닌 곳은 초단기예보(+실황)만 받아 구간을 색칠한다.
    # 초단기예보·실황은 한 시간에 한 번만 바뀌므로 새 발표가 있을 때만 받고 나머지는 저장해 둔 값을 쓴다.
    rseg, rgc = [], []
    try:
        rgrids, rseg = route_segments()
        place_by_grid = {latlon_to_grid(*la_lo): n for n, la_lo in PLACES.items()}
        ROUTE_CACHE.update(load_json(ROUTE_CACHE_FILE))
        skip = {"u": False, "o": False}
        fails = {"o": 0}
        route_fresh = False

        def route_one(g):
            nonlocal route_fresh
            key = f"{g[0]},{g[1]}"
            c = ROUTE_CACHE.get(key, {})
            # 초단기예보
            if c.get("ub") != list(ubases[0]):
                got = None
                if not skip["u"]:
                    try:
                        got = (_fetch("getUltraSrtFcst", g[0], g[1], ubases[0][0], ubases[0][1], 100), ubases[0])
                    except NoData:
                        skip["u"] = True
                    except Exception as e:
                        print(f"  (노선 격자 {key}: 초단기예보 실패 {e})")
                if got is None and not c.get("ult"):
                    try:
                        got = (_fetch("getUltraSrtFcst", g[0], g[1], ubases[1][0], ubases[1][1], 100), ubases[1])
                    except Exception:
                        got = None
                if got:
                    c["ult"] = [[a, b, *v] for (a, b), v in got[0].items()]
                    c["ub"] = list(got[1])
                    route_fresh = True
            # 실황(관측)
            if c.get("ob") != list(obases[0]):
                got = None
                if not skip["o"]:
                    try:
                        got = (_fetch_obs(g[0], g[1], obases[0][0], obases[0][1]), obases[0])
                        fails["o"] = 0
                    except Exception:
                        # 한 곳 실패했다고 나머지를 포기하지 않고, 연속 3곳이 실패하면 그때 건너뜀(기상청 장애 대비)
                        fails["o"] += 1
                        if fails["o"] >= 3:
                            skip["o"] = True
                if got is None and not c.get("obs"):
                    try:
                        got = (_fetch_obs(g[0], g[1], obases[1][0], obases[1][1]), obases[1])
                    except Exception:
                        got = None
                if got:
                    c["obs"], c["ob"] = got[0], list(got[1])
                    route_fresh = True
            ROUTE_CACHE[key] = c
            return c

        for gi, g in enumerate(rgrids):
            n = place_by_grid.get(g)
            if n:  # IC/JC 격자는 이미 받은 값 그대로
                rgc.append([data[n].get(k, ("?",))[0] for k in keys])
                continue
            c = route_one(g)
            per = {r[0] + r[1][:2]: r[2:] for r in c.get("ult", [])}
            if c.get("obs") and c.get("ob"):
                ok_ = c["ob"][0] + c["ob"][1][:2]
                ub_dt = datetime.strptime(c["ub"][0] + c["ub"][1], "%Y%m%d%H%M") if c.get("ub") else None
                if ub_dt is None or ub_dt < datetime.strptime(c["ob"][0] + c["ob"][1], "%Y%m%d%H%M"):
                    per[ok_] = [c["obs"]["code"]]
            rgc.append([per.get(k, ["?"])[0] for k in keys])
        if route_fresh:
            FRESH.add("route")
            save_caches()
        print(f"노선 격자 {len(rgrids)}곳 (IC/JC 제외 {len(rgrids) - len(place_by_grid)}곳 추가 조회), 구간 {len(rseg)}개")
    except Exception as e:
        print("노선 날씨 처리 실패(노선은 회색으로 표시):", e)
        rseg, rgc = [], []

    m = folium.Map(location=[36.0, 127.55], zoom_start=9, tiles=None, zoom_control=False)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Esri · 노선 © OpenStreetMap contributors (ODbL)", name="Esri", no_wrap=True, max_zoom=17,
    ).add_to(m)
    m.get_root().header.add_child(folium.Element(
        '<title>기상정보</title>'))
    m.get_root().html.add_child(folium.Element(UI.replace("__UPDATED__", f"ⓘ 수집 {now:%m/%d %H:%M} · 5분마다 새로고침")))
    js = (JS.replace("__PLACES__", json.dumps(places_js, ensure_ascii=False))
            .replace("__TIMES__", json.dumps(times, ensure_ascii=False))
            .replace("__KEYS__", json.dumps(keys))
            .replace("__ULTRA__", json.dumps(ultra_flags))
            .replace("__META__", json.dumps(meta, ensure_ascii=False))
            .replace("__TD__", json.dumps(td, ensure_ascii=False))
            .replace("__NAMES__", json.dumps(PTY_NAME, ensure_ascii=False))
            .replace("__COLORS__", json.dumps(PTY_COLOR))
            .replace("__DIRS__", json.dumps(LABEL_DIR, ensure_ascii=False))
            .replace("__WRN__", json.dumps(wrn, ensure_ascii=False))
            .replace("__MID__", json.dumps(mid, ensure_ascii=False))
            .replace("__ZONEGEO__", json.dumps(ZONES_GEO, ensure_ascii=False))
            .replace("__BRANCH__", json.dumps(BRANCHES))
            .replace("__ROUTE__", json.dumps(ROUTE))
            .replace("__RSEG__", json.dumps(rseg))
            .replace("__RGC__", json.dumps(rgc))
            .replace("__MAP__", m.get_name()))
    m.get_root().html.add_child(folium.Element("<script>" + js + "</script>"))

    if IS_CI:
        os.makedirs(os.path.join(HERE, "site"), exist_ok=True)
        out = os.path.join(HERE, "site", "index.html")
    else:
        out = os.path.join(HERE, "snow_map.html")
    m.save(out)
    print(f"\n{out} 저장 완료.")
    if not IS_CI:
        webbrowser.open("file://" + out)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        if IS_CI:
            sys.exit(1)
    if not IS_CI:
        input("\n엔터를 누르면 창이 닫힙니다...")
