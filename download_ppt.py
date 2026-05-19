#!/usr/bin/env python3
"""
长江雨课堂 PPT 批量下载脚本（多课堂版）

安装依赖:
    pip install requests Pillow

使用方法（任选其一）:
  A. 修改脚本底部 CLASSROOM_IDS 列表，直接运行:
         python download_ppt.py

  B. 命令行传入课堂 ID（逗号分隔），临时覆盖列表:
         python download_ppt.py 12345678,87654321

  C. 交互式输入（不传参数且列表为空时）:
         python download_ppt.py
         > 请输入课堂 ID（多个用逗号分隔）: 12345678,87654321

Cookie 获取方法:
    1. 浏览器登录 changjiang.yuketang.cn
    2. F12 -> Application -> Cookies -> changjiang.yuketang.cn
    3. 复制全部 Cookie 粘贴到下面 COOKIE_STRING
"""

import os
import sys
import time
import io
import requests
from pathlib import Path
from PIL import Image

# 优先读取本目录的 yuketang_config.py，找不到则回退到父目录（兼容共享配置）
_here = Path(__file__).parent
for _p in (_here, _here.parent):
    if (_p / "yuketang_config.py").exists():
        sys.path.insert(0, str(_p))
        break
try:
    from yuketang_config import COOKIE_STRING, UNIVERSITY_ID
except ImportError:
    print("[错误] 未找到 yuketang_config.py")
    print("       请复制 yuketang_config.example.py 为 yuketang_config.py 并填入 Cookie")
    sys.exit(1)

# ============================================================
#   配置区域 — Cookie 在 yuketang_config.py 中填写
# ============================================================

# 要下载的课堂 ID 列表，每行一个，也可命令行传入
# 例：https://changjiang.yuketang.cn/v2/web/studentLog/12345678  →  12345678
CLASSROOM_IDS = [
    # "12345678",   # 在此填入课堂 ID
    # "87654321",   # 多个课堂依次添加
]

# PDF 保存根目录（每个课堂自动创建子目录）
OUTPUT_DIR = "./ppt_downloads"

# ============================================================
#   以下内容无需修改
# ============================================================

BASE_URL = "https://changjiang.yuketang.cn"


def parse_cookies(cookie_str: str) -> dict:
    cookies = {}
    for item in cookie_str.split(";"):
        item = item.strip()
        if "=" in item:
            key, value = item.split("=", 1)
            cookies[key.strip()] = value.strip()
    return cookies


def build_session(cookies: dict, classroom_id: str) -> requests.Session:
    csrf_token = cookies.get("csrftoken", "")
    session = requests.Session()
    session.cookies.update(cookies)
    session.headers.update({
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "X-CSRFToken": csrf_token,
        "X-Client": "web",
        "Xt-Agent": "web",
        "classroom-id": classroom_id,
        "university-id": UNIVERSITY_ID,
        "uv-id": UNIVERSITY_ID,
        "xtbz": "ykt",
        "Referer": f"{BASE_URL}/v2/web/studentLog/{classroom_id}",
    })
    return session


def get_lesson_list(session: requests.Session, classroom_id: str) -> list:
    """获取课堂全部课程记录，支持翻页"""
    lessons = []
    page = 0
    while True:
        resp = session.get(
            f"{BASE_URL}/v2/api/web/logs/learn/{classroom_id}",
            params={"actype": 14, "page": page, "offset": 20, "sort": -1},
        )
        data = resp.json()
        if data.get("errcode") != 0:
            print(f"  [错误] 获取课程列表失败: {data}")
            break
        activities = data["data"].get("activities", [])
        lessons.extend(activities)
        if not data["data"].get("has_more", False):
            break
        page += 1
        time.sleep(0.5)
    return lessons


def get_presentation_ids(session: requests.Session, lesson_id: str) -> list:
    resp = session.get(
        f"{BASE_URL}/api/v3/classroom-report/student/lesson-info",
        params={"lesson_id": lesson_id, "front_time": int(time.time() * 1000)},
    )
    data = resp.json()
    if data.get("code") != 0:
        print(f"  [警告] 获取 presentation 列表失败: {data.get('msg')}")
        return []
    return data["data"].get("presentationIds", [])


def get_slides(session: requests.Session, lesson_id: str, presentation_id: str) -> list:
    resp = session.get(
        f"{BASE_URL}/api/v3/classroom-report/student/ppt",
        params={
            "lesson_id": lesson_id,
            "presentationId": presentation_id,
            "front_time": int(time.time() * 1000),
        },
    )
    data = resp.json()
    if data.get("code") != 0:
        print(f"  [警告] 获取幻灯片失败: {data.get('msg')}")
        return []
    slides = sorted(data["data"].get("slideList", []), key=lambda s: s["index"])
    return [{"index": s["index"], "cover": s["cover"]} for s in slides]


def download_image(session: requests.Session, url: str) -> bytes | None:
    try:
        resp = session.get(url, timeout=30)
        if resp.status_code == 200:
            return resp.content
        print(f"\n  [警告] 图片下载失败 HTTP {resp.status_code}: {url}")
    except Exception as e:
        print(f"\n  [警告] 图片下载异常: {e}")
    return None


def images_to_pdf(image_bytes_list: list, output_path: str) -> bool:
    pil_images = []
    for img_bytes in image_bytes_list:
        if not img_bytes:
            continue
        try:
            img = Image.open(io.BytesIO(img_bytes))
            if img.mode != "RGB":
                img = img.convert("RGB")
            pil_images.append(img)
        except Exception as e:
            print(f"  [警告] 图片解码失败: {e}")
    if not pil_images:
        return False
    pil_images[0].save(
        output_path, save_all=True, append_images=pil_images[1:], format="PDF"
    )
    return True


def safe_filename(name: str) -> str:
    invalid = r'\/:*?"<>|'
    return "".join(c if c not in invalid else "_" for c in name).strip()


def download_classroom(cookies: dict, classroom_id: str, classroom_dir: str):
    """下载单个课堂的全部 PPT"""
    session = build_session(cookies, classroom_id)
    Path(classroom_dir).mkdir(parents=True, exist_ok=True)

    print(f"\n正在获取课程列表（课堂 {classroom_id}）…")
    lessons = get_lesson_list(session, classroom_id)
    if not lessons:
        print("  [错误] 未能获取到任何课程，请检查 Cookie 是否有效。")
        return

    print(f"共找到 {len(lessons)} 节课\n")

    for idx, lesson in enumerate(lessons):
        lesson_id = lesson["courseware_id"]
        title = lesson["title"]
        print(f"[{idx + 1}/{len(lessons)}] {title}")

        pres_ids = get_presentation_ids(session, lesson_id)
        if not pres_ids:
            print("  无 PPT，跳过\n")
            continue

        for p_idx, pres_id in enumerate(pres_ids):
            suffix = f"_P{p_idx + 1}" if len(pres_ids) > 1 else ""
            fname = safe_filename(title) + suffix + ".pdf"
            out_path = os.path.join(classroom_dir, fname)

            if os.path.exists(out_path):
                print(f"  已存在，跳过: {fname}")
                continue

            slides = get_slides(session, lesson_id, pres_id)
            if not slides:
                print("  无幻灯片，跳过")
                continue

            print(f"  下载 {len(slides)} 张幻灯片 …")
            images = []
            for i, slide in enumerate(slides):
                print(f"    第 {i + 1}/{len(slides)} 张", end="\r", flush=True)
                images.append(download_image(session, slide["cover"]))
                time.sleep(0.05)

            print()
            if images_to_pdf(images, out_path):
                print(f"  保存成功: {fname}")
            else:
                print(f"  [错误] PDF 生成失败")
            time.sleep(0.3)
        print()


def main():
    if "在此粘贴" in COOKIE_STRING:
        print("[错误] 请先在 random_projects/yuketang_config.py 中填写 COOKIE_STRING！")
        sys.exit(1)

    # 确定要下载的课堂 ID 列表（命令行 > 配置 > 交互输入）
    if len(sys.argv) > 1:
        classroom_ids = [cid.strip() for cid in sys.argv[1].split(",") if cid.strip()]
    elif CLASSROOM_IDS:
        classroom_ids = CLASSROOM_IDS
    else:
        raw = input("请输入课堂 ID（多个用逗号分隔）: ").strip()
        classroom_ids = [cid.strip() for cid in raw.split(",") if cid.strip()]

    if not classroom_ids:
        print("[错误] 未指定任何课堂 ID。")
        sys.exit(1)

    cookies = parse_cookies(COOKIE_STRING)
    root = Path(OUTPUT_DIR)

    for classroom_id in classroom_ids:
        # 多课堂时每个课堂一个子目录，单课堂直接用根目录
        classroom_dir = str(root / classroom_id) if len(classroom_ids) > 1 else str(root)
        download_classroom(cookies, classroom_id, classroom_dir)

    print("全部完成！文件保存在:", root.resolve())


if __name__ == "__main__":
    main()
