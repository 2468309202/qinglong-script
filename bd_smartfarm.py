#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cron: 10 8,12,18,21 * * *
new Env('百度智慧农场');

================================================================================
百度 App - 百度智慧农场 (se-act.baidu.com) 青龙自动化脚本 v2.1
功能：收水壶 / 回归水滴 / 随机偷好友&路人水滴 / 签到与定时水滴 / 链式搜索 / 趣味答题 / 自动浇水与阶段宝箱
================================================================================

【抓包教程（Reqable / 小黄鸟 / Stream / Charles 通用）】
1. 准备：开启抓包工具 HTTPS 解密并信任证书（若百度 App 联网异常，抓包目标仅勾选「百度 com.baidu.searchbox」）。
2. 操作：划掉后台百度 App -> 开启抓包并过滤域名 `se-act.baidu.com` -> 打开百度 App 搜「百度农场」进入主页。
3. 定位：在抓包列表中找到以下请求（只看这一条即可）：
   GET https://se-act.baidu.com/farm/maincardapi?actid=3483&...&zid=...
4. 提取参数（只需 Cookie 和 zid 两项）：
   - zid   ：在【参数 / Params】标签页复制 `zid` 的值（`_6F2H...` 开头约 87 位字符）。
   - Cookie：切到【Cookies】标签页全选复制（或右键请求「复制为 cURL」提取 cookie 字符串）。
     ⚠️ 避坑1：HTTP/2 会把原始 Header 里的 cookie 拆成 20 多行，切勿在原始头里只点单行复制！
               提取结果必须包含 BDUSS，建议同时保留 BDUSS_BFESS、BAIDUID、BAIDUCUID、ZFY、BA_HECTOR。
     ⚠️ 避坑2：抓多账号请用「手机分身」或「清除百度 App 数据」，切勿点“退出登录”，否则上一个号的 BDUSS 会失效！
   - 懒人命令：也可导出 HAR 后执行 `python3 bd_smartfarm.py --extract-har xxx.har` 自动生成配置。

【青龙环境变量配置】
新建环境变量，名称：BD_FARM_ACCOUNTS（支持以下两种格式任选其一）

格式一：单行极简格式（推荐，字段用 # 分隔，多账号直接回车换行）
备注#Cookie字符串#zid值
示例：
大号#BDUSS=xxx; BDUSS_BFESS=xxx; BAIDUID=xxx; BAIDUCUID=xxx; ZFY=xxx;#_6F2HXLHRHB0...
小号#BDUSS=yyy; BDUSS_BFESS=yyy; BAIDUID=yyy; BAIDUCUID=yyy; ZFY=yyy;#_6F2HXLHRHB0...

格式二：JSON 数组格式（需自定义 UA 或 loc 时使用）
[{"name": "大号", "cookie": "BDUSS=xxx; BAIDUID=xxx; ...", "zid": "_6F2HXL..."}]

【可选开关变量（不配则按默认值生效）】
BD_FARM_DO_STEAL="true"    # 是否自动随机偷水滴     BD_FARM_DO_TASK="true"    # 是否做每日任务
BD_FARM_DO_SEARCH="true"   # 是否做搜索任务         BD_FARM_DO_ANSWER="true"  # 是否做答题任务
BD_FARM_DO_WATER="true"    # 是否自动浇水           BD_FARM_MAX_STEPS="30"    # 单任务最大步数上限
BD_FARM_MIN_IDLE="10"      # 水壶满多少滴收取
"""

import argparse
import json
import os
import random
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

try:
    import requests
except ImportError:
    print("❌ 缺少 requests 依赖，请在青龙面板【依赖管理 -> Python3】中安装 requests")
    sys.exit(1)


# ==================== 青龙通知模块加载 ====================
def load_ql_notify():
    notify_paths = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "notify.py"),
        "/ql/data/scripts/notify.py",
        "/ql/scripts/notify.py",
    ]
    for p in notify_paths:
        if os.path.exists(p):
            sys.path.insert(0, os.path.dirname(p))
            break
    try:
        from notify import send  # type: ignore
        return send
    except Exception:
        return None


QL_SEND = load_ql_notify()

# ==================== 全局常量与默认配置 ====================
ACT_HOST = "https://se-act.baidu.com"
SEARCH_HOST = "https://m.baidu.com"
ACT_ID = "3483"
ACT_NAME = "farm"
DEFAULT_SA = "searchpromo_smartfarm_cash_dati"
DATI_SA = "searchpromo_smartfarm_cash_dati"
DEFAULT_UA = (
    "Mozilla/5.0 (Linux; Android 13; RMX3357 Build/TP1A.220905.001; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/142.0.7444.58 "
    "Mobile Safari/537.36 T7/15.85 SP-engine/3.66.0 bd_dvt/0 "
    "baiduboxapp/15.85.0.10 (Baidu; P1 13) NABar/1.0"
)

REQUIRED_COOKIES = ["BDUSS"]
RECOMMENDED_COOKIES = [
    "BDUSS",
    "BDUSS_BFESS",
    "BAIDUID",
    "BAIDUID_BFESS",
    "BAIDUCUID",
    "BAIDUCUID_BFESS",
    "ZFY",
    "BA_HECTOR",
    "ST",
    "MBD_AT",
    "BDORZ",
    "H_WISE_SIDS",
]


def env_bool(key: str, default: bool = True) -> bool:
    val = os.environ.get(key, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "on", "y")


DO_STEAL = env_bool("BD_FARM_DO_STEAL", True)
DO_TASK = env_bool("BD_FARM_DO_TASK", True)
DO_SEARCH = env_bool("BD_FARM_DO_SEARCH", True)
DO_ANSWER = env_bool("BD_FARM_DO_ANSWER", True)
DO_WATER = env_bool("BD_FARM_DO_WATER", True)
MAX_STEPS_PER_TASK = int(os.environ.get("BD_FARM_MAX_STEPS", os.environ.get("BD_FARM_MAX_ROUNDS", "30")))
MIN_IDLE_WATER = int(os.environ.get("BD_FARM_MIN_IDLE", "10"))
DELAY_MIN = float(os.environ.get("BD_FARM_DELAY_MIN", "1.5"))
DELAY_MAX = float(os.environ.get("BD_FARM_DELAY_MAX", "3.0"))


# ==================== 工具函数 ====================
def jitter_sleep(min_s: float = DELAY_MIN, max_s: float = DELAY_MAX, label: str = ""):
    delay = random.uniform(min_s, max(min_s, max_s))
    if label:
        print(f"   ⏳ 等待 {delay:.1f}s ({label})...")
    time.sleep(delay)


def strip_jsonp(text: str) -> Dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {}
    if raw.startswith("{") or raw.startswith("["):
        return json.loads(raw)
    match = re.search(r"^[a-zA-Z0-9_$]+\((.*)\)\s*;?\s*$", raw, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    raise ValueError(f"无法解析响应内容: {raw[:200]}")


def parse_cookie_str(cookie_str: str) -> Dict[str, str]:
    cookies: Dict[str, str] = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return cookies


def make_jsonp_cb() -> str:
    return f"jsonp_{int(time.time() * 1000)}_{random.randint(1000, 99999)}"


# ==================== 单个账号自动化客户端 ====================
class BaiduSmartFarmClient:
    def __init__(self, idx: int, cfg: Dict[str, Any]):
        self.idx = idx
        self.name = cfg.get("name") or f"账号{idx}"
        self.cookie_str = (cfg.get("cookie") or "").strip()
        self.zid = (cfg.get("zid") or "").strip()
        self.loc = (cfg.get("loc") or "").strip()
        self.ua = (cfg.get("ua") or DEFAULT_UA).strip()
        self.encodeid = (cfg.get("encodeid") or "").strip()
        self.logs: List[str] = []

        self.session = requests.Session()
        self.cookies_dict = parse_cookie_str(self.cookie_str)
        self.base_headers = {
            "Accept": "*/*",
            "Origin": "https://m.baidu.com",
            "Referer": "https://m.baidu.com/",
            "User-Agent": self.ua,
            "X-Requested-With": "com.baidu.searchbox",
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Sec-Fetch-Site": "same-site",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
            "Cookie": self.cookie_str,
        }

    def log(self, msg: str, notify: bool = False):
        line = f"[{self.name}] {msg}"
        print(line)
        if notify:
            self.logs.append(line)

    def check_credentials(self) -> bool:
        missing = [k for k in REQUIRED_COOKIES if k not in self.cookies_dict]
        if missing:
            self.log(f"❌ Cookie 缺少关键登录字段: {', '.join(missing)}，请重新抓包！", notify=True)
            return False
        if not self.zid:
            self.log("⚠️ 未配置 zid（百度设备安全指纹），建议补充 zid！", notify=True)
        present_rec = [k for k in RECOMMENDED_COOKIES if k in self.cookies_dict]
        self.log(f"已加载核心 Cookie ({len(present_rec)}/{len(RECOMMENDED_COOKIES)}): {', '.join(present_rec)}")
        return True

    def common_params(self, sa: str = DEFAULT_SA, include_loc: bool = False) -> Dict[str, str]:
        params = {
            "actid": ACT_ID,
            "encodeid": self.encodeid,
            "act": ACT_NAME,
            "activity_id": ACT_ID,
            "sa": sa,
            "yyfrom": "smart_farm",
        }
        if include_loc:
            params["loc"] = self.loc
        if self.zid:
            params["zid"] = self.zid
        return params

    def api_get(
        self,
        path_or_url: str,
        extra_params: Optional[Dict[str, Any]] = None,
        sa: str = DEFAULT_SA,
        include_loc: bool = False,
        use_jsonp: bool = False,
        exact_url: bool = False,
    ) -> Dict[str, Any]:
        """
        发送 GET 请求。
        当 exact_url=True 时，直接原样请求 path_or_url（用于已带精确编码签名与 userInfo 的 completeApi）。
        """
        headers = dict(self.base_headers)
        if use_jsonp:
            headers.pop("Origin", None)
            headers["Sec-Fetch-Mode"] = "no-cors"
            headers["Sec-Fetch-Dest"] = "script"

        if exact_url:
            resp = self.session.get(path_or_url, headers=headers, timeout=15)
            resp.raise_for_status()
            return strip_jsonp(resp.text)

        url = path_or_url if path_or_url.startswith("http") else f"{ACT_HOST}{path_or_url}"
        params = self.common_params(sa=sa, include_loc=include_loc)
        if extra_params:
            params.update({k: str(v) for k, v in extra_params.items() if v is not None})
        if use_jsonp and "callback" not in params:
            params["callback"] = make_jsonp_cb()

        resp = self.session.get(url, params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        return strip_jsonp(resp.text)

    # -------------------- 1. 查询主面板 --------------------
    def fetch_maincard(self, sa: str = DEFAULT_SA) -> Optional[Dict[str, Any]]:
        try:
            res = self.api_get("/farm/maincardapi", sa=sa, include_loc=True)
        except Exception as e:
            self.log(f"❌ 请求 /farm/maincardapi 异常: {e}", notify=True)
            return None

        if res.get("status") != 0:
            self.log(f"❌ 主面板返回失败: status={res.get('status')} msg={res.get('msg') or res.get('errmsg')}", notify=True)
            return None

        data = res.get("data") or {}
        if str(data.get("isLogin")) == "0" or data.get("isLogin") is False:
            self.log("❌ 登录态已失效 (isLogin=0)，请更新 Cookie 中的 BDUSS！", notify=True)
            return None

        new_encodeid = data.get("encodeid")
        if new_encodeid:
            self.encodeid = new_encodeid
        return data

    def format_summary(self, data: Dict[str, Any]) -> str:
        syq = data.get("shouyiqu") or {}
        act_data = data.get("actData") or {}
        lvl_mod = (act_data.get("level") or {}).get("module_data") or {}
        idle_mod = (act_data.get("idle") or {}).get("module_data") or {}

        point = syq.get("point", 0)
        amount_small = syq.get("amountSmall", 0)
        global_pt = syq.get("globalPoint", 0)
        cur_lvl = lvl_mod.get("curLevel", "?")
        cur_prog = lvl_mod.get("curProgress", 0)
        threshold = (lvl_mod.get("levelData") or {}).get("threshold", "?")
        idle_water = idle_mod.get("currentWater", 0)
        idle_max = idle_mod.get("currentMax", 100)

        return (
            f"等级 Lv.{cur_lvl} ({cur_prog}/{threshold}) | "
            f"当前水滴={point} | 浇水进度值={amount_small} | 累计总水滴={global_pt} | 水壶={idle_water}/{idle_max}"
        )

    # -------------------- 2. 水壶蓄水池收水滴 (/act/idle/receive) --------------------
    def collect_idle_water(self, main_data: Dict[str, Any]):
        idle_mod = ((main_data.get("actData") or {}).get("idle") or {}).get("module_data") or {}
        cur_water = int(idle_mod.get("currentWater") or 0)
        cur_max = int(idle_mod.get("currentMax") or 100)

        if cur_water < MIN_IDLE_WATER:
            self.log(f"🪣 水壶当前蓄水 {cur_water}/{cur_max} 滴（未达收取阈值 {MIN_IDLE_WATER} 滴，暂不收取）")
            return

        try:
            res = self.api_get("/act/idle/receive")
            if res.get("status") == 0:
                rdata = res.get("data") or {}
                new_pt = (rdata.get("userAsset") or {}).get("point")
                self.log(f"🪣 成功收取水壶蓄水池: +{cur_water} 水滴 (当前水滴={new_pt})", notify=True)
            else:
                self.log(f"⚠️ 收取水壶蓄水失败: {res.get('msg') or res.get('errmsg')}")
        except Exception as e:
            self.log(f"⚠️ 请求 /act/idle/receive 异常: {e}")

    # -------------------- 3. 回归水滴 & 任务待入账水滴池领取 (/act/back/asset) --------------------
    def claim_back_asset(self, source: str = "entrance") -> int:
        """
        source="entrance": 每日首次进入农场的回归/偷水滴奖励
        source="task"    : 关键接口！将外部搜索/答题任务产出的水滴从暂存池回流打入农场 point 余额
        """
        label = "入口回归水滴" if source == "entrance" else "任务回流水滴池"
        try:
            res = self.api_get(
                "/act/back/asset",
                extra_params={"source": source, "tp": int(time.time())},
            )
            if res.get("status") == 0:
                rdata = res.get("data") or {}
                prize = rdata.get("prize") or {}
                amt = int(prize.get("amount_point") or 0)
                if amt > 0:
                    new_pt = (rdata.get("newUserAsset") or {}).get("point", "?")
                    ext_info = prize.get("ext") or {}
                    task_num = ext_info.get("taskNum")
                    extra_str = f" (来自 {task_num} 次外部任务)" if task_num else ""
                    self.log(f"💧 成功入账{label}: +{amt} 水滴{extra_str} -> 当前水滴={new_pt}", notify=True)
                    return amt
                else:
                    if source == "entrance":
                        self.log(f"{label}今日已领或暂无可领")
            return 0
        except Exception as e:
            self.log(f"⚠️ 领取{label}异常: {e}")
            return 0

    # -------------------- 4. 每日签到 & 三餐定时领水滴 & 自动订阅 --------------------
    def handle_daily_perks(self, main_data: Dict[str, Any]):
        # 4.1 自动订阅农场
        topic_id = main_data.get("topicid") or ""
        sub_state = (main_data.get("subscribe") or {}).get("state")
        if topic_id and str(sub_state) == "0":
            try:
                res = self.api_get(
                    "/subscribe/sub",
                    extra_params={"topic_id": topic_id, "from": "farm"},
                    use_jsonp=True,
                )
                if res.get("status") == 0:
                    self.log(f"✅ 自动订阅农场成功 (topic_id={topic_id})")
                    jitter_sleep(1.0, 2.0)
            except Exception as e:
                self.log(f"⚠️ 订阅农场异常: {e}")

        # 4.2 每日签到 (/act/signin/receive)
        signin_today = int(main_data.get("signinToday") or 0)
        if signin_today == 0:
            try:
                res = self.api_get(
                    "/act/signin/receive",
                    extra_params={"type": "signin", "taskId": "3521"},
                    use_jsonp=True,
                )
                if res.get("status") == 0:
                    self.log(f"📅 每日签到成功: {json.dumps(res.get('data') or {}, ensure_ascii=False)}", notify=True)
                jitter_sleep(1.0, 2.0)
            except Exception as e:
                self.log(f"每日签到尝试跳过: {e}")

        # 4.3 三餐定时领水滴 (08:00-10:00, 12:00-14:00, 18:00-20:00, taskId=4937)
        sched_mod = ((main_data.get("actData") or {}).get("scheduledTime") or {}).get("module_data") or {}
        sched_task_id = sched_mod.get("taskId") or 4937
        now_ts = int(time.time())
        for slot in sched_mod.get("allScheduledList") or []:
            s_time = int(slot.get("sTime") or 0)
            e_time = int(slot.get("eTime") or 0)
            is_fin = int(slot.get("isFinish") or 0)
            if s_time <= now_ts <= e_time and is_fin == 0:
                try:
                    res = self.api_get(
                        "/act/task/register",
                        extra_params={"type": "scheduledTime", "taskId": sched_task_id},
                        use_jsonp=True,
                    )
                    if res.get("status") == 0:
                        self.log(f"⏰ 成功领取定时时段水滴奖励 (taskId={sched_task_id})!", notify=True)
                    jitter_sleep(1.0, 2.0)
                except Exception as e:
                    self.log(f"⚠️ 定时水滴领取异常: {e}")

    # -------------------- 5. 直接完成类任务 (directComplete) --------------------
    def do_direct_complete_task(self, task_id: int, title: str, remaining: int):
        rounds = min(remaining, 10)
        for r in range(rounds):
            try:
                res = self.api_get(
                    "/act/task/register",
                    extra_params={
                        "type": "directComplete",
                        "taskId": task_id,
                        "link_id": "",
                        "source": "point",
                    },
                    use_jsonp=True,
                )
                if res.get("status") == 0:
                    reward = (res.get("data") or {}).get("reward") or {}
                    val = int(reward.get("value") or 0)
                    if val > 0:
                        self.log(f"🎁 完成直接任务 [{title}](ID={task_id}) 第{r+1}次: +{val} 水滴", notify=True)
                        jitter_sleep(1.2, 2.5)
                    else:
                        self.log(f"⏭️ 直接任务 [{title}](ID={task_id}) 当前无直接水滴奖励，跳过")
                        break
                else:
                    self.log(f"跳过直接任务 [{title}](ID={task_id}): {res.get('msg') or res.get('errmsg')}")
                    break
            except Exception as e:
                self.log(f"⚠️ 直接任务 [{title}](ID={task_id}) 请求失败: {e}")
                break

    # -------------------- 6. 手百原生搜索页请求与动态签名提取 --------------------
    def fetch_bdbox_search_page(self, search_url: str) -> Tuple[Optional[str], int, List[str]]:
        """
        复刻 HAR 2 [676]/[581] 的手百客户端原生搜索请求（携带 service=bdbox 与 Accept: application/x-protobuffer），
        从返回的阿拉丁任务卡片数据中精准提取：
        1. 带动态 sign、token、userInfo 的完整 completeApi URL
        2. 服务端要求的浏览倒计时秒数 taskDuration（通常为 5 秒）
        3. 若为答题页，同时提取 questionList 中的 query 列表
        """
        parsed = urlparse(search_url)
        qs_raw = parsed.query
        extra_box_qs = (
            f"&ref_sa={DEFAULT_SA}&service=bdbox&from=1026859v"
            f"&osname=baiduboxapp&osbranch=a0&branchname=baiduboxapp"
            f"&pkgname=com.baidu.searchbox&p_sv=33&mpv=1&network=1_-1"
            f"&cfrom=1026859v&ctv=2"
        )
        if self.zid and "zid=" not in qs_raw:
            extra_box_qs += f"&zid={self.zid}"

        full_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{qs_raw}{extra_box_qs}"
        headers = {
            "Host": "m.baidu.com",
            "Connection": "keep-alive",
            "X-Requested-With": "com.baidu.searchbox",
            "Accept": "application/x-protobuffer",
            "X-Use-Search-BFF": "1",
            "User-Agent": self.ua,
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cookie": self.cookie_str,
        }

        resp = self.session.get(full_url, headers=headers, timeout=15)
        resp.raise_for_status()
        raw_text = resp.content.decode("utf-8", errors="ignore")
        unq_text = unquote(raw_text)

        # 提取 completeApi（unquote 一次后即为标准 URL 编码的完整签名接口）
        comp_match = re.search(r'"completeApi"\s*:\s*"(https://se-act\.baidu\.com/task/complete[^"\\]+)"', unq_text)
        if not comp_match:
            comp_match = re.search(
                r'\\"completeApi\\"\s*:\s*\\"(https://se-act\.baidu\.com/task/complete[^"\\]+)\\"',
                unq_text,
            )
        complete_api = comp_match.group(1).replace("\\u0026", "&").replace("\\/", "/") if comp_match else None

        # 提取倒计时秒数 taskDuration（默认 5 秒）
        dur_match = re.search(r'"taskDuration"\s*:\s*(\d+)', unq_text)
        duration = int(dur_match.group(1)) if dur_match else 5

        # 提取题库搜索词（供答题任务使用）
        q_matches = re.findall(r'\\"query\\":\\"([^\\"]+)\\"', unq_text)
        if not q_matches:
            q_matches = re.findall(r'"query":"([^"]+)"', unq_text)

        return complete_api, duration, q_matches

    @staticmethod
    def extract_complete_result(cdata: Dict[str, Any]) -> Tuple[int, Optional[int], Optional[str], Optional[str]]:
        """
        解析 /task/complete 响应 data：
        返回 (count, 本次获得水滴数, 下一步接力搜索 url, 下一步搜索词 query)
        """
        count = int(cdata.get("count") or 0)
        prize_val: Optional[int] = None
        next_url: Optional[str] = None
        next_query: Optional[str] = None

        disp = cdata.get("dispdetail") or {}
        pdata = disp.get("prizedata") if isinstance(disp, dict) else None
        if isinstance(pdata, dict) and pdata:
            pconf = pdata.get("prizeConf")
            if isinstance(pconf, dict) and pconf.get("value") is not None:
                prize_val = int(pconf["value"])
            elif pdata.get("value") is not None:
                prize_val = int(pdata["value"])

            tdetail = pdata.get("taskDetail")
            if isinstance(tdetail, dict):
                next_url = tdetail.get("url")
                next_query = tdetail.get("query")

        if prize_val is None and isinstance(cdata.get("reward"), dict):
            val = cdata["reward"].get("value")
            if val is not None:
                prize_val = int(val)

        return count, prize_val, next_url, next_query

    # -------------------- 7. 链式搜索浏览任务 (3677/4140/3531/4122/3837) --------------------
    def do_search_task(self, task_id: int, title: str, remaining: int, total: int):
        steps = min(remaining, MAX_STEPS_PER_TASK)
        self.log(f"🔎 开始搜索任务 [{title}](ID={task_id}) | 剩余 {remaining}/{total} 次...")

        # 第一步：调用 /act/task/register?type=search&source=point 拿到初始跳转链接
        try:
            reg = self.api_get(
                "/act/task/register",
                extra_params={"type": "search", "taskId": task_id, "source": "point"},
                use_jsonp=True,
            )
        except Exception as e:
            self.log(f"⚠️ 搜索任务 [{title}](ID={task_id}) 注册失败: {e}")
            return

        if reg.get("status") != 0:
            self.log(f"跳过搜索任务 [{title}](ID={task_id}): {reg.get('msg') or reg.get('errmsg')}")
            return

        current_search_url = (reg.get("data") or {}).get("url") or ""
        if not current_search_url:
            self.log(f"⚠️ 搜索任务 [{title}] 未返回搜索跳转 URL，跳过")
            return

        earned_in_task = 0
        for step in range(1, steps + 1):
            # 第二步：访问带 token=yy_task@... 的手百原生搜索页，提取带 sign + userInfo 的 completeApi
            try:
                complete_api, duration, _ = self.fetch_bdbox_search_page(current_search_url)
            except Exception as e:
                self.log(f"   ⚠️ 搜索页请求异常: {e}")
                break

            if not complete_api:
                self.log(f"   ⚠️ 未在搜索结果页中解析到 completeApi，停止当前任务")
                break

            # 第三步：严格等待服务端要求的浏览倒计时（HAR 实测 taskDuration=5 秒）
            wait_sec = max(5.5, float(duration) + random.uniform(0.8, 2.2))
            time.sleep(wait_sec)

            # 第四步：原样请求提取出的 completeApi 完成本节点结算并获取下一跳接力 URL
            try:
                comp_res = self.api_get(complete_api, exact_url=True)
            except Exception as e:
                self.log(f"   ⚠️ 调用搜索结算接口异常: {e}")
                break

            if comp_res.get("status") != 0:
                self.log(f"   ⚠️ 搜索任务 [{title}] 结算中断: {comp_res.get('msg') or comp_res.get('errmsg')}")
                break

            cdata = comp_res.get("data") or {}
            count, prize_val, next_url, next_query = self.extract_complete_result(cdata)
            finish_all = bool(cdata.get("finishall"))

            if prize_val:
                earned_in_task += prize_val
                self.log(f"   ✅ [{title}] 进度 {count}/{total} 完成: +{prize_val} 水滴 (下一词: {next_query or '无'})")
            else:
                self.log(f"   ✅ [{title}] 进度 {count}/{total} 已记录")

            if finish_all or count >= total or not next_url:
                self.log(f"🏁 搜索任务 [{title}] 本轮执行完毕 (累计产出 +{earned_in_task} 待回流水滴)")
                break

            current_search_url = next_url
            jitter_sleep(1.0, 2.0)

        # 第五步：关键！调用 source=task 将刚才搜索攒下的水滴立即提现到农场水滴余额！
        if earned_in_task > 0:
            jitter_sleep(1.0, 1.8)
            self.claim_back_asset(source="task")

    # -------------------- 8. 趣味答题类任务 (3532/3555/3935) --------------------
    def do_question_task(self, task_id: int, title: str, remaining: int, round_questions: int = 10):
        target_steps = min(remaining, max(round_questions, min(remaining, MAX_STEPS_PER_TASK)))
        self.log(f"📝 开始答题任务 [{title}](ID={task_id}) | 每 {round_questions} 题开奖一次，执行最多 {target_steps} 题...")

        any_completed = False
        cached_queries: List[str] = []

        for step in range(1, target_steps + 1):
            try:
                reg = self.api_get(
                    "/act/task/register",
                    extra_params={"type": "question", "taskId": task_id},
                    use_jsonp=True,
                )
            except Exception as e:
                self.log(f"⚠️ 注册答题任务失败: {e}")
                break

            if reg.get("status") != 0:
                self.log(f"答题任务 [{title}] 结束: {reg.get('msg') or reg.get('errmsg')}")
                break

            reg_data = reg.get("data") or {}
            search_url = reg_data.get("url") or ""
            complete_api = reg_data.get("completeApi") or ""

            if search_url and (step == 1 or not cached_queries):
                try:
                    page_comp_api, _, q_list = self.fetch_bdbox_search_page(search_url)
                    if q_list:
                        cached_queries = q_list
                    if page_comp_api and "userInfo=" in page_comp_api:
                        complete_api = page_comp_api
                except Exception:
                    pass
            elif cached_queries:
                q_word = cached_queries[(step - 1) % len(cached_queries)]
                try:
                    self.session.get(
                        f"{SEARCH_HOST}/s",
                        params={"word": q_word, "sa": f"{DATI_SA}2", "ref_sa": DEFAULT_SA},
                        headers={"User-Agent": self.ua, "Cookie": self.cookie_str, "X-Requested-With": "com.baidu.searchbox"},
                        timeout=12,
                    )
                except Exception:
                    pass

            if not complete_api:
                self.log(f"⚠️ 答题任务 [{title}] 未下发 completeApi，跳过")
                break

            jitter_sleep(2.0, 3.5)

            try:
                # 若 complete_api 已含 userInfo 则原样请求，否则补齐 zid 与 encodeid
                if "userInfo=" in complete_api:
                    comp_res = self.api_get(complete_api, exact_url=True)
                else:
                    parsed = urlparse(complete_api)
                    qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                    if self.zid and "zid" not in qs:
                        qs["zid"] = self.zid
                    if self.encodeid and "encodeid" not in qs:
                        qs["encodeid"] = self.encodeid
                    comp_res = self.session.get(
                        f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
                        params=qs,
                        headers=self.base_headers,
                        timeout=15,
                    ).json()

                if comp_res.get("status") == 0 or comp_res.get("errno") == 0:
                    any_completed = True
                    cdata = comp_res.get("data") or {}
                    count, prize_val, _, _ = self.extract_complete_result(cdata)
                    finish_all = bool(cdata.get("finishall"))

                    if prize_val is not None:
                        self.log(f"   🎉 [{title}] 第 {count} 题触发奖励: +{prize_val} 水滴", notify=True)
                    else:
                        self.log(f"   ✅ [{title}] 答题计数 count={count} (每 {round_questions} 题结算一次)")

                    if finish_all or (count > 0 and count >= target_steps and count % round_questions == 0):
                        break
                else:
                    self.log(f"⚠️ 答题任务 [{title}] 结算返回: {comp_res.get('msg') or comp_res.get('errmsg')}")
                    break
            except Exception as e:
                self.log(f"⚠️ 调用答题 completeApi 异常: {e}")
                break

            jitter_sleep(1.0, 2.0)

        if any_completed:
            jitter_sleep(1.0, 1.8)
            self.claim_back_asset(source="task")

    # -------------------- 9. 遍历任务列表调度 --------------------
    def process_tasks(self, main_data: Dict[str, Any]):
        task_list = (
            ((main_data.get("actData") or {}).get("task") or {})
            .get("module_data", {})
            .get("taskList")
            or []
        )
        if not task_list:
            self.log("未获取到任务列表")
            return

        self.log(f"📋 共获取到 {len(task_list)} 个任务配置，开始执行高价值水滴任务...")

        for item in task_list:
            ts = item.get("taskshow") or {}
            task_id = ts.get("taskid")
            status = ts.get("status")
            playtype = ts.get("playtype") or ""
            cc = ts.get("customconfig") or {}
            td = ts.get("taskdetail") or {}
            ext = td.get("ext") if isinstance(td, dict) else {}
            if not isinstance(ext, dict):
                ext = {}

            custom_type = ext.get("customType") or ext.get("taskType") or ""
            title = cc.get("title") or cc.get("taskRewardWording") or f"任务{task_id}"
            reward_type = cc.get("taskAdditionType") or ""
            reward_val_str = str(cc.get("taskAdditionValue") or "0")
            reward_val = int(reward_val_str) if reward_val_str.isdigit() else 0

            finished = int(item.get("finishedNum") or ext.get("finishedNum") or 0)
            total = int(item.get("total") or ext.get("total") or 1)
            remaining = max(0, total - finished)

            if status == 3 or remaining <= 0:
                continue

            is_point_task = reward_type in ("point", "")

            # A. 直接领奖类任务（过滤掉配置奖励为 0 的纯导流入口）
            if custom_type == "directComplete":
                if reward_val <= 0 and task_id != 4416:
                    continue
                self.do_direct_complete_task(task_id, title, remaining)
                jitter_sleep(1.0, 2.0)

            # B. 链式搜索浏览任务（HAR 2 验证：每次搜索立得水滴并回流入账）
            elif DO_SEARCH and playtype == "selftask" and custom_type == "search" and is_point_task:
                querys = ext.get("querys") or []
                if querys:
                    self.do_search_task(task_id, title, remaining, total=total)
                    jitter_sleep(1.5, 3.0)

            # C. 趣味答题任务
            elif DO_ANSWER and playtype == "question" and reward_type == "point":
                q_num_list = ext.get("questionNumList") or [10]
                round_q = int(q_num_list[0]) if q_num_list else 10
                self.do_question_task(task_id, title, remaining, round_questions=round_q)
                jitter_sleep(1.5, 3.0)

    # -------------------- 10. 自动随机偷好友/路人水滴 (/farm/steal/*) --------------------
    def auto_steal_water(self, main_data: Dict[str, Any]):
        """
        复刻抓包完整偷水滴链路：
        1. 读取 mainIP.module_data.stolen 获取每日总可偷次数 totalNum(默认10) 与已偷 finishNum
        2. 预热请求 /farm/steal/friendList 与 /farm/steal/strangerList
        3. 循环调用 /farm/steal/userInfo 随机抽取一个有水滴的路人农场 -> 提取 stolenUidStr 与可偷气泡 taskType
        4. 调用 /farm/steal/receive 一键偷取对方 10% 水滴（每日白嫖约 90~100+ 水滴）
        """
        steal_sa = "searchpromo_smartfarm_rukouka"
        mip_mod = ((main_data.get("actData") or {}).get("mainIP") or {}).get("module_data") or {}
        stolen_cfg = mip_mod.get("stolen") or {}
        finish_num = int(stolen_cfg.get("finishNum") or 0)
        total_num = int(stolen_cfg.get("totalNum") or 10)
        remain = max(0, total_num - finish_num)

        if remain <= 0:
            self.log(f"🕵️ 今日偷水滴次数已满 ({finish_num}/{total_num})，跳过")
            return

        self.log(f"🕵️ 开始自动随机偷水滴：今日已偷 {finish_num}/{total_num} 次，剩余可偷 {remain} 次...")

        # 模拟打开好友/路人弹窗预热请求
        try:
            self.api_get("/farm/steal/friendList", extra_params={"pn": 1, "rn": 20}, sa=steal_sa)
            self.api_get("/farm/steal/strangerList", sa=steal_sa)
        except Exception:
            pass
        jitter_sleep(1.0, 1.8)

        stolen_count = 0
        stolen_water_sum = 0
        seen_uids = set()
        max_attempts = remain + 6  # 容错：若抽到不可偷对象自动跳下一个

        for _ in range(max_attempts):
            if stolen_count >= remain:
                break

            try:
                u_res = self.api_get("/farm/steal/userInfo", sa=steal_sa)
            except Exception as e:
                self.log(f"   ⚠️ 随机匹配目标农场异常: {e}")
                break

            if u_res.get("status") != 0:
                self.log(f"   ⚠️ 随机匹配结束: {u_res.get('msg') or u_res.get('errmsg')}")
                break

            udata = u_res.get("data") or {}
            s_user = udata.get("stolenUser") or {}
            uid_str = s_user.get("uidStr") or ""
            uname = s_user.get("uname") or "神秘路人"
            prizes = udata.get("prize") or []

            if not uid_str or uid_str in seen_uids:
                jitter_sleep(1.0, 1.8)
                continue
            seen_uids.add(uid_str)

            # 筛选 status == 1 且 value > 0 的可偷水滴气泡
            stealable_types: List[str] = []
            for p in prizes:
                if int(p.get("status") or 0) == 1 and int(p.get("value") or 0) > 0:
                    t_type = p.get("taskType")
                    if t_type and t_type not in stealable_types:
                        stealable_types.append(t_type)

            if not stealable_types:
                self.log(f"   ⏭️ 路人 [{uname}] 当前暂无可偷气泡，切换下一个...")
                jitter_sleep(1.0, 1.8)
                continue

            jitter_sleep(1.5, 2.6)

            stolen_data_json = json.dumps({"taskTypes": ",".join(stealable_types)}, separators=(",", ":"))
            try:
                r_res = self.api_get(
                    "/farm/steal/receive",
                    extra_params={
                        "stolenUidStr": uid_str,
                        "stolenData": stolen_data_json,
                    },
                    sa=steal_sa,
                )
            except Exception as e:
                self.log(f"   ⚠️ 偷取 [{uname}] 请求异常: {e}")
                break

            if r_res.get("status") == 0:
                r_prizes = (r_res.get("data") or {}).get("prize") or []
                gained = sum(int(x.get("stolenValue") or 0) for x in r_prizes)
                stolen_count += 1
                stolen_water_sum += gained
                self.log(f"   🫳 第 {stolen_count}/{remain} 次偷取 [{uname}] 成功: +{gained} 水滴")
            else:
                msg = r_res.get("msg") or r_res.get("errmsg") or "未知原因"
                self.log(f"   ⚠️ 偷取 [{uname}] 未成功: {msg}")
                if "上限" in msg or "次数" in msg:
                    break

            jitter_sleep(1.5, 2.8)

        if stolen_water_sum > 0:
            self.log(f"🕵️ 自动偷水滴完成：共成功偷取 {stolen_count} 人，累计斩获 +{stolen_water_sum} 水滴！", notify=True)

    # -------------------- 11. 自动循环浇水 + 阶段宝箱解锁 --------------------
    def check_stage_chests(self, main_data: Dict[str, Any]):
        """浇水后自动检测并解锁已达标的阶段浇水宝箱 (HAR 2 [808]: taskId=3520/3522)"""
        cond_list = ((main_data.get("actData") or {}).get("conditionTask") or {}).get("module_data") or []
        if not isinstance(cond_list, list):
            return

        for cond in cond_list:
            t_id = cond.get("taskID")
            t_type = cond.get("taskType") or "condition"
            s_data_list = cond.get("stageData") or []
            if not s_data_list:
                continue
            s_data = s_data_list[0]
            cur_cnt = int(s_data.get("currentCnt") or 0)
            cnt_list = [int(x) for x in (s_data.get("cntList") or [])]
            status_list = [int(x) for x in (s_data.get("stageStatus") or [])]

            for stage_idx, req_cnt in enumerate(cnt_list):
                st = status_list[stage_idx] if stage_idx < len(status_list) else 0
                if cur_cnt >= req_cnt and st == 0:
                    try:
                        res = self.api_get(
                            "/act/task/register",
                            extra_params={
                                "taskId": t_id,
                                "type": t_type,
                                "customData": json.dumps({"currStage": stage_idx}, separators=(",", ":")),
                            },
                        )
                        if res.get("status") == 0:
                            self.log(
                                f"📦 成功解锁阶段浇水宝箱 (taskID={t_id}, 第{stage_idx+1}档 满{req_cnt}次)!",
                                notify=True,
                            )
                        jitter_sleep(1.0, 2.0)
                    except Exception as e:
                        self.log(f"⚠️ 解锁阶段宝箱异常: {e}")

    def auto_water(self, main_data: Dict[str, Any]):
        syq = main_data.get("shouyiqu") or {}
        lvl_mod = ((main_data.get("actData") or {}).get("level") or {}).get("module_data") or {}

        point = int(syq.get("point") or 0)
        lvl_data = lvl_mod.get("levelData") or {}
        exchange_cost = int(lvl_data.get("exchangeCost") or 20)
        one_click_tiers = sorted([int(x) for x in (lvl_mod.get("oneClick") or [5, 10, 20, 30, 50, 100])])

        if point < exchange_cost:
            self.log(f"🌱 当前水滴 ({point}) 不足单次浇水消耗 ({exchange_cost})，跳过浇水")
            return

        self.log(f"🌊 开始自动浇水：可用水滴={point}，单单位消耗={exchange_cost}")
        water_loops = 0
        total_used = 0

        while point >= exchange_cost and water_loops < 30:
            water_loops += 1
            max_units = point // exchange_cost
            chosen_val = 1
            for tier in one_click_tiers:
                if tier <= max_units:
                    chosen_val = tier

            try:
                res = self.api_get(
                    "/asset/exchange",
                    extra_params={"in": "amountSmall", "out": "point", "value": chosen_val},
                )
            except Exception as e:
                self.log(f"❌ 浇水请求异常: {e}", notify=True)
                break

            if res.get("status") != 0:
                self.log(f"⚠️ 浇水停止: {res.get('msg') or res.get('errmsg')}", notify=True)
                break

            rdata = res.get("data") or {}
            exchanged_money = int(rdata.get("exchangedMoney") or 0)
            new_point = int(rdata.get("point") if rdata.get("point") is not None else 0)
            ext_lvl = (rdata.get("ext") or {}).get("levelData") or {}
            cur_lvl = ext_lvl.get("curLevel", "?")
            cur_prog = ext_lvl.get("curProgress", "?")
            next_th = (ext_lvl.get("levelData") or {}).get("threshold", "?")
            exchange_cost = int((ext_lvl.get("levelData") or {}).get("exchangeCost") or exchange_cost)

            used_this_turn = max(0, point - new_point)
            total_used += used_this_turn
            point = new_point

            self.log(
                f"   🚿 第 {water_loops} 次浇水 (value={chosen_val}): 消耗 {used_this_turn} 水滴 "
                f"(+{exchanged_money} 进度) -> Lv.{cur_lvl} ({cur_prog}/{next_th}), 剩余水滴={point}"
            )

            if used_this_turn == 0:
                break
            if point >= exchange_cost:
                jitter_sleep(2.0, 3.5)

        if total_used > 0:
            self.log(f"🌳 自动浇水完成，共浇水 {water_loops} 次，累计消耗 {total_used} 水滴", notify=True)

    # -------------------- 单账号主流程 --------------------
    def run(self) -> str:
        print("\n" + "=" * 68)
        self.log("🚀 开始执行百度智慧农场自动化任务 v2.1")
        if not self.check_credentials():
            return "\n".join(self.logs)

        # 1. 初次查询农场状态
        main_data = self.fetch_maincard()
        if not main_data:
            return "\n".join(self.logs)
        uname = ((((main_data.get("actData") or {}).get("mainIP") or {}).get("module_data") or {}).get("oneself") or {}).get("uname")
        if uname:
            self.log(f"👤 当前百度昵称: {uname}")
        self.log(f"📊 初始状态: {self.format_summary(main_data)}", notify=True)
        jitter_sleep(1.2, 2.2)

        # 2. 收取水壶蓄水池 (/act/idle/receive)
        self.collect_idle_water(main_data)
        jitter_sleep(1.0, 2.0)

        # 3. 领取入口回归水滴 + 补领任何未入账的历史外部任务水滴池
        self.claim_back_asset(source="entrance")
        jitter_sleep(0.8, 1.5)
        self.claim_back_asset(source="task")
        jitter_sleep(1.0, 2.0)

        # 4. 自动订阅、每日签到、三餐定时水滴
        self.handle_daily_perks(main_data)

        # 5. 自动随机偷好友/路人水滴 (每日 10 次，约 +90~100 水滴)
        if DO_STEAL:
            main_data = self.fetch_maincard() or main_data
            self.auto_steal_water(main_data)
            jitter_sleep(1.2, 2.2)

        # 6. 执行任务列表（直接领奖 + 链式搜索 + 趣味答题）
        if DO_TASK:
            main_data = self.fetch_maincard() or main_data
            self.process_tasks(main_data)
            # 任务全部跑完后再兜底调一次 source=task 确保所有水滴悉数归仓
            self.claim_back_asset(source="task")
            jitter_sleep(1.2, 2.2)

        # 7. 刷新状态 -> 自动循环浇水 -> 检查解锁阶段浇水宝箱
        if DO_WATER:
            main_data = self.fetch_maincard() or main_data
            # 浇水前若水壶又满了顺手收一次
            self.collect_idle_water(main_data)
            main_data = self.fetch_maincard() or main_data
            self.auto_water(main_data)
            jitter_sleep(1.0, 2.0)
            main_data = self.fetch_maincard() or main_data
            self.check_stage_chests(main_data)

        # 8. 最终资产汇总
        final_data = self.fetch_maincard() or main_data
        self.log(f"🏁 结束状态: {self.format_summary(final_data)}", notify=True)
        return "\n".join(self.logs)


# ==================== 环境变量解析与 HAR 一键提取工具 ====================
LOCAL_JSON_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ql_env_BD_FARM_ACCOUNTS.json")


def load_accounts_from_env() -> List[Dict[str, Any]]:
    raw = os.environ.get("BD_FARM_ACCOUNTS", "").strip()

    # 若未配置青龙环境变量，自动回退读取同目录下的 ql_env_BD_FARM_ACCOUNTS.json，或自动扫描同目录最新 .har 生成它！
    if not raw:
        if os.path.exists(LOCAL_JSON_FILE):
            print(f"📂 未检测到环境变量 BD_FARM_ACCOUNTS，自动加载同目录配置文件: {LOCAL_JSON_FILE}")
            with open(LOCAL_JSON_FILE, "r", encoding="utf-8") as f:
                raw = f.read().strip()
        else:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            har_files = [
                os.path.join(script_dir, fn)
                for fn in os.listdir(script_dir)
                if fn.lower().endswith(".har")
            ]
            if har_files:
                newest_har = max(har_files, key=os.path.getmtime)
                print(f"🔍 自动发现抓包文件 {os.path.basename(newest_har)}，正在自动生成 {os.path.basename(LOCAL_JSON_FILE)}...")
                cfg = extract_config_from_har(newest_har)
                with open(LOCAL_JSON_FILE, "w", encoding="utf-8") as f:
                    json.dump([cfg], f, ensure_ascii=False, indent=2)
                print(f"✅ 已自动生成 {LOCAL_JSON_FILE}！")
                return [cfg]
            return []

    if raw.startswith("[") or raw.startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return [parsed]
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
        except Exception as e:
            print(f"❌ BD_FARM_ACCOUNTS JSON 解析失败: {e}")
            return []

    accounts: List[Dict[str, Any]] = []
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", raw) if ln.strip() and not ln.strip().startswith("//")]
    for i, line in enumerate(lines, 1):
        parts = [p.strip() for p in line.split("#")]
        if len(parts) >= 3:
            accounts.append({"name": parts[0], "cookie": parts[1], "zid": parts[2]})
        elif len(parts) == 2:
            if "BDUSS=" in parts[0]:
                accounts.append({"name": f"账号{i}", "cookie": parts[0], "zid": parts[1]})
            else:
                accounts.append({"name": parts[0], "cookie": parts[1], "zid": ""})
        else:
            accounts.append({"name": f"账号{i}", "cookie": parts[0], "zid": ""})
    return accounts


def extract_config_from_har(har_path: str) -> Dict[str, Any]:
    with open(har_path, "r", encoding="utf-8", errors="replace") as f:
        har = json.load(f)

    entries = har.get("log", {}).get("entries", [])
    # 优先匹配 /farm/maincardapi，其次匹配任意带 zid= 的 se-act.baidu.com 请求
    candidates = [
        e for e in entries if "se-act.baidu.com/farm/maincardapi" in e.get("request", {}).get("url", "")
    ] or [
        e
        for e in entries
        if "se-act.baidu.com/" in e.get("request", {}).get("url", "")
        and "zid=" in e.get("request", {}).get("url", "")
    ]

    for e in candidates:
        req = e.get("request", {})
        url = req.get("url", "")
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        zid = (qs.get("zid") or [""])[0]
        loc = (qs.get("loc") or [""])[0]

        cookie_map: Dict[str, str] = {}
        for c in req.get("cookies", []):
            if c.get("name") and c.get("value") is not None:
                cookie_map[c["name"]] = c["value"]
        for h in req.get("headers", []):
            if h.get("name", "").lower() == "cookie":
                cookie_map.update(parse_cookie_str(h.get("value", "")))

        if "BDUSS" not in cookie_map:
            continue

        ua = DEFAULT_UA
        for h in req.get("headers", []):
            if h.get("name", "").lower() == "user-agent":
                ua = h.get("value", DEFAULT_UA)
                break

        slim_keys = [k for k in RECOMMENDED_COOKIES if k in cookie_map]
        slim_cookie = "; ".join(f"{k}={cookie_map[k]}" for k in slim_keys)

        return {
            "name": "百度农场账号1",
            "cookie": slim_cookie,
            "zid": zid,
            "loc": loc,
            "ua": ua,
        }

    raise RuntimeError("未在 HAR 文件中找到包含 BDUSS 与 zid 的 se-act.baidu.com 请求！")


def main():
    parser = argparse.ArgumentParser(description="百度智慧农场青龙面板自动化脚本 v2.0")
    parser.add_argument("--extract-har", metavar="HAR_FILE", help="从 Reqable 导出的 HAR 文件一键生成青龙环境变量配置")
    args = parser.parse_args()

    if args.extract_har:
        cfg = extract_config_from_har(args.extract_har)
        ql_obj = [cfg]
        with open(LOCAL_JSON_FILE, "w", encoding="utf-8") as f:
            json.dump(ql_obj, f, ensure_ascii=False, indent=2)
        print(f"✅ 成功从 HAR 文件提取账号配置，并已自动写入文件：\n   {LOCAL_JSON_FILE}\n")
        print("👉 青龙面板【环境变量】名称: BD_FARM_ACCOUNTS")
        print("👉 值:")
        print(json.dumps(ql_obj, ensure_ascii=False, indent=2))
        return

    accounts = load_accounts_from_env()
    if not accounts:
        print("❌ 未检测到环境变量 BD_FARM_ACCOUNTS！")
        print("💡 可执行以下命令从 HAR 自动生成配置：python3 bd_smartfarm.py --extract-har 你的抓包文件.har")
        sys.exit(0)

    print(f"🌱 百度智慧农场 v2.0 启动 | 共加载 {len(accounts)} 个账号 | 时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    all_summaries: List[str] = []

    for idx, acc in enumerate(accounts, 1):
        client = BaiduSmartFarmClient(idx, acc)
        summary = client.run()
        if summary:
            all_summaries.append(summary)
        if idx < len(accounts):
            jitter_sleep(5.0, 10.0, label="切换下一个账号")

    if QL_SEND and all_summaries:
        try:
            QL_SEND("百度智慧农场", "\n\n".join(all_summaries))
        except Exception as e:
            print(f"⚠️ 青龙通知发送失败: {e}")


if __name__ == "__main__":
    main()
