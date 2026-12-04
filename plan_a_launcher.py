#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Giao diện tiếng Việt cho Plan A.

Mọi thông báo tiếng Việt, hỏi bí danh và giải thích kết quả đều xuất ra từ đây;
file .bat chỉ làm 3 việc: xin quyền Admin, gọi file này và pause. Nhờ vậy .bat giữ
nguyên thuần ASCII, tránh lỗi cmd giải mã theo khối dưới UTF-8 rồi chạy nhầm nửa câu làm lệnh.

Cách dùng:
  python plan_a_launcher.py --stage menu
  python plan_a_launcher.py --stage envcheck
  python plan_a_launcher.py --stage inspect | auto | initial | add-ultra | strip-base
  python plan_a_launcher.py --stage selftest
  python plan_a_launcher.py --stage cleanup
  python plan_a_launcher.py --stage docs
"""

import argparse
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPORT = BASE / "multiline-ultra-report"
MAIN = BASE / "multiline_ultra.py"
MENU = BASE / "plan_a_menu.py"
ENVCHECK = BASE / "plan_a_envcheck.py"
MODULE_APK = BASE / "modules" / "module_910.apk"
GUIDE = BASE / "HUONG_DAN_SU_DUNG.md"

ALIAS_RULE = r"[A-Za-z0-9_-]+"
DEFAULT_ALIAS = "acc1"


def console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def rule(char="=", width=64):
    print(char * width)


def banner(title, lines=()):
    rule()
    print("  " + title)
    if lines:
        rule("-", 64)
        for line in lines:
            print("  " + line)
    rule()


def existing_states():
    if not REPORT.is_dir():
        return []
    return sorted(path.name for path in REPORT.glob("*.json"))


def run_py(args):
    # Tiến trình con ghi thẳng ra stdout của nó, cần flush bộ đệm trước để thứ tự log không bị đảo
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (AttributeError, ValueError):
        pass
    rc = subprocess.call([sys.executable] + [str(item) for item in args], cwd=str(BASE))
    try:
        sys.stdout.flush()
    except (AttributeError, ValueError):
        pass
    return rc


def ask_alias(require_existing=False):
    """Bí danh = tên mã ngắn đặt cho tài khoản, chỉ dùng để tách riêng file trạng thái."""
    print("  Bí danh là gì: tên mã ngắn bạn đặt cho tài khoản Google này, chỉ để phân biệt file trạng thái.")
    print("    Ví dụ: acc1, acc2, work-01 -- chỉ dùng chữ cái, số, dấu gạch dưới (_), gạch ngang (-).")
    print("    Chạy tiếp cho cùng một tài khoản phải dùng đúng bí danh cũ; đổi tài khoản thì đặt bí danh mới.")
    print("    Nhấn Enter luôn = dùng bí danh mặc định %s." % DEFAULT_ALIAS)
    names = existing_states()
    if names:
        print("  File trạng thái đã có: %s" % ", ".join(names))
    else:
        print("  Hiện chưa có file trạng thái nào (thư mục này chưa từng chạy bước đặt đơn nào).")
    print()

    for _ in range(3):
        try:
            answer = input("Nhập bí danh: ").strip()
        except EOFError:
            answer = ""
        if not answer:
            answer = DEFAULT_ALIAS
            print("  (Enter -> dùng bí danh mặc định %s)" % answer)
        if re.fullmatch(ALIAS_RULE, answer):
            state = REPORT / (answer + ".json")
            if require_existing and not state.is_file():
                print("  [X] Không tìm thấy %s -- bí danh này chưa chạy bước trước hoặc bạn nhập nhầm." % state.name)
                print("      Hãy hoàn thành bước trước, hoặc nhập lại đúng bí danh đã dùng ở bước trước.")
                return ""
            return answer
        print("  [!] Bí danh chỉ được dùng chữ cái, số, dấu gạch dưới (_), gạch ngang (-) và không được để trống, hãy nhập lại.")
    print("  [X] Nhập sai liên tiếp, đã thoát.")
    return ""


# --------------------------------------------------------------------------- Các giai đoạn

def stage_envcheck():
    banner("01 Kiểm tra và sửa môi trường", [
        "Kiểm tra Python / frida / adb / thiết bị / ROOT / Play Store / Google One / module Billing",
        "Các mục tự sửa được sẽ xử lý luôn: phiên bản frida, ADB_PATH, tải trước frida-server, thư mục trạng thái",
    ])
    rc = run_py([ENVCHECK, "--fix", "--prefetch-frida-server"])
    print()
    if rc == 0:
        print("  [OK] Môi trường đã sẵn sàng. Gợi ý bước tiếp theo: chạy 02 tra cứu chỉ đọc để xác nhận lấy được Offer và gói đăng ký.")
    else:
        print("  [!] Vẫn còn mục chưa đạt, hãy xử lý theo hướng dẫn ở từng dòng [X] phía trên rồi chạy lại file này.")
    return rc


def stage_selftest():
    banner("07 Tự kiểm tra offline (không đụng tới điện thoại)", [
        "Unit test + kiểm tra biên dịch cú pháp + tính toàn vẹn của APK module Billing",
        "Nên chạy bước này khi đổi máy, vừa sửa file .py hoặc nghi ngờ bộ cài tải bị thiếu",
    ])
    print("[1/3] Unit test")
    rc = run_py(["-m", "unittest", "discover", "-s", "tests", "-v"])
    if rc != 0:
        print("\n  [X] Unit test không đạt, có thể file mã nguồn đã bị sửa hoặc hỏng.")
        return rc

    print("\n[2/3] Biên dịch kiểm tra cú pháp")
    rc = run_py(["-m", "py_compile", "multiline_ultra.py", "plan_a_device.py",
                 "plan_a_menu.py", "plan_a_envcheck.py", "plan_a_launcher.py"])
    if rc != 0:
        print("\n  [X] Kiểm tra cú pháp thất bại, xem tên file và số dòng ở trên.")
        return rc
    print("      [OK] Tất cả 5 file .py đều biên dịch thành công")

    print("\n[3/3] Tính toàn vẹn của APK module Billing")
    if not MODULE_APK.is_file():
        print("  [X] Thiếu %s" % MODULE_APK)
        return 1
    try:
        with zipfile.ZipFile(MODULE_APK) as archive:
            broken = archive.testzip()
    except Exception as exc:  # noqa: BLE001
        print("  [X] Không đọc được file APK: %s" % exc)
        return 1
    if broken:
        print("  [X] Mục bên trong APK bị hỏng: %s" % broken)
        return 1
    print("      [OK] modules/module_910.apk nguyên vẹn (%d byte)" % MODULE_APK.stat().st_size)

    print()
    print("  [OK] Đã vượt qua toàn bộ kiểm tra offline. Lỗi phía thiết bị hãy chạy 01_Kiem_Tra_Va_Sua_Moi_Truong.bat.")
    return 0


def stage_cleanup():
    banner("99 Dọn dẹp và dừng Frida", [
        "Dừng tiến trình frida trên thiết bị, xoá library.db tạm trong /data/local/tmp, dọn cache trên máy tính",
        "Không xoá file trạng thái (giữ nguyên multiline-ultra-report\\*.json)",
        "Khi nào dùng: lần trước bị tắt ngang, báo lỗi khởi động frida-server, hoặc muốn làm sạch trước lượt mới",
    ])
    import plan_a_envcheck as env

    adb = env.find_adb()
    if adb:
        env.ADB = adb
        env.SERIAL = None
        code, out, _err = env.run([adb, "devices"], timeout=30)
        serials = []
        if code == 0:
            for line in out.splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    serials.append(parts[0])
        if not serials:
            print("  [!] Không phát hiện thiết bị đang trực tuyến, bỏ qua bước dọn dẹp trên thiết bị.")
        for serial in serials:
            print("  Thiết bị %s" % serial)
            env.run([adb, "-s", serial, "shell",
                     "ps -A | grep frida | awk '{print $2}' | xargs -r kill -9"], timeout=30)
            env.run([adb, "-s", serial, "shell",
                     "rm -f /data/local/tmp/plan_a_library_live.db"], timeout=30)
            print("      [OK] Đã dừng tiến trình frida và xoá library.db tạm")
    else:
        print("  [!] Không tìm thấy adb, chỉ dọn cache trên máy tính.")

    print()
    print("  Dọn cache trên máy tính:")
    import shutil as _shutil
    for path in (BASE / "__pycache__", BASE / "tests" / "__pycache__"):
        _shutil.rmtree(path, ignore_errors=True)
    for name in ("library-live.db",):
        target = REPORT / name
        if target.exists():
            target.unlink()
    print("      [OK] Đã xoá __pycache__ và library-live.db cục bộ (giữ lại cache .runtime)")
    print()
    names = existing_states()
    print("  Các file trạng thái được giữ lại: %s" % (", ".join(names) if names else "(không có)"))
    print()
    print("  [OK] Dọn dẹp hoàn tất.")
    return 0


def stage_docs():
    if not GUIDE.is_file():
        print("  [X] Không tìm thấy HUONG_DAN_SU_DUNG.md, hãy kiểm tra xem đã giải nén đủ toàn bộ thư mục chưa.")
        return 1
    try:
        os.startfile(str(GUIDE))  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        print("  [!] Tự mở thất bại (%s), bạn có thể mở thủ công file này: %s" % (exc, GUIDE))
        return 1
    print("  Đã mở HUONG_DAN_SU_DUNG.md bằng chương trình mặc định")
    return 0


def stage_menu():
    banner("Menu chính Plan A", [
        "30GB + Gmail -> 30GB + AI Ultra -> AI Ultra",
        "Chỉ mở hộp thoại thanh toán Play, không tự động bấm đăng ký",
    ])
    return run_py([MENU])


def stage_inspect():
    banner("02 Tra cứu chỉ đọc: Danh sách Offer + Gói đang có", [
        "Không đặt đơn, không mở hộp thoại thanh toán, chỉ xem thông tin",
        "Liệt kê được Offer nghĩa là thiết bị, ROOT, frida và module Billing đều thông suốt",
    ])
    rc = run_py([MAIN, "--stage", "inspect", "--state", REPORT / "_inspect.json"])
    print()
    if rc == 0:
        print("  [OK] Tra cứu hoàn tất. Để bắt đầu đặt đơn: tài khoản mới đi theo 04 -> 05 -> 06, hoặc chạy thẳng 03.")
    else:
        print("  [!] Tra cứu thất bại. Nguyên nhân thường gặp:")
        print("      - Giả lập chưa cài Google One hoặc chưa đăng nhập đúng tài khoản")
        print("      - MuMu chưa bật ROOT / frida-server bị phần mềm diệt virus chặn")
        print("      - Phiên bản Play Store quá cũ, không lấy được Offer của Billing 9.1.0")
        print("      Hãy chạy 01_Kiem_Tra_Va_Sua_Moi_Truong.bat trước để xem mục nào chưa đạt.")
    return rc


STAGE_TEXT = {
    "initial": {
        "title": "04 Bước 1: Mua 30GB + Gmail Add On",
        "lines": [
            "Hộp thoại thanh toán sẽ mang theo: g1.30gb + g1.workspace_addon",
            "Điểm cần đối chiếu: số tiền trả hôm nay của 30GB và Gmail Add On, ưu đãi và tổng giá kỳ sau",
            "Sau khi kiểm tra và mua xong, quay lại cửa sổ này nhập y để script tra cứu đơn và lưu trạng thái",
            "Chỉ dùng bước này cho tài khoản mới chưa có bất kỳ gói Google One nào",
        ],
        "prompt": "Nhập bí danh cho tài khoản này (đặt tên lần đầu, ví dụ acc1):",
    },
    "add-ultra": {
        "title": "05 Bước 2: Giữ 30GB, đổi Gmail sang AI Ultra",
        "lines": [
            "Hộp thoại thanh toán sẽ mang theo: giữ g1.30gb + thay g1.workspace_addon bằng g1.ai.pro",
            "Chế độ thay thế WITHOUT_PRORATION (thay thế cấp Item, không tính khấu trừ theo tỷ lệ)",
            "Điểm cần đối chiếu: vẫn giữ 30GB, Gmail bị thay, thời điểm Ultra hiệu lực, tổng hôm nay và tổng kỳ sau",
            "Điều kiện: cùng bí danh này đã chạy xong bước 04 và có purchaseToken của 30GB+Gmail trong file trạng thái",
        ],
        "prompt": "Nhập bí danh (phải trùng hoàn toàn với bước 04):",
    },
    "strip-base": {
        "title": "06 Bước 3: Bỏ 30GB, chỉ giữ lại AI Ultra",
        "lines": [
            "Hộp thoại thanh toán chỉ mang theo g1.ai.pro (gói 30GB cũ bị gỡ theo WITHOUT_PRORATION)",
            "Điểm cần đối chiếu: 30GB được gỡ bỏ, tổng hôm nay, giá kỳ sau và ngày hiệu lực",
            "Xong bước này hãy vào trang Đăng ký của Play để xác nhận «lần thanh toán tiếp theo chỉ gồm Ultra»",
            "Điều kiện: cùng bí danh này đã chạy xong bước 05 và đang có trạng thái 30GB+Ultra",
        ],
        "prompt": "Nhập bí danh (phải trùng hoàn toàn với bước 05):",
    },
    "auto": {
        "title": "03 Chạy đủ 3 bước: 30GB+Gmail -> 30GB+Ultra -> Chỉ Ultra",
        "lines": [
            "Chạy lần lượt initial -> add-ultra -> strip-base",
            "Mỗi bước đều mở hộp thoại thanh toán và chờ bạn tự kiểm tra, mua xong rồi bấm y để tra cứu lại",
            "Script không tự bấm đăng ký; điều kiện là tài khoản hiện chưa có gói Google One nào",
        ],
        "prompt": "Nhập bí danh cho tài khoản này (bước khởi đầu, ví dụ acc1):",
    },
}


def run_stage(stage):
    text = STAGE_TEXT[stage]
    banner(text["title"], text["lines"])
    print()
    print(text["prompt"])

    need_exist = stage in ("add-ultra", "strip-base")
    alias = ask_alias(require_existing=need_exist)
    if not alias:
        return 1
    state = REPORT / (alias + ".json")
    if stage == "initial" and state.is_file():
        print("  [!] Bí danh này đã có file trạng thái; chạy lại initial sẽ ghi đè token mới nhất: %s" % state.name)
    print("  File trạng thái: multiline-ultra-report\\%s.json" % alias)
    print()

    rc = run_py([MAIN, "--stage", stage, "--state", state])
    print()
    if rc == 0:
        if stage == "auto":
            print("  [OK] Đã tra cứu và lưu xong cả 3 bước.")
            print("       Cuối cùng hãy vào trang Đăng ký trên Play xác nhận: lần thanh toán tới chỉ gồm Ultra.")
        elif stage == "initial":
            print("  [OK] Xong Bước 1. Bước tiếp theo: chạy 05_Buoc_2_Doi_Sang_Ultra.bat với cùng bí danh %s." % alias)
        elif stage == "add-ultra":
            print("  [OK] Xong Bước 2. Bước tiếp theo: chạy 06_Buoc_3_Bo_30GB_Chi_Giu_Ultra.bat với cùng bí danh %s." % alias)
        elif stage == "strip-base":
            print("  [OK] Xong Bước 3, quy trình Plan A cho tài khoản này đã hoàn tất.")
    elif rc == 2:
        print("  [!] Bạn đã không nhập y tại bước xác nhận và chủ động dừng lại.")
        print("      Phần đã mua trước đó vẫn được lưu, có thể chạy tiếp 05 / 06 với bí danh %s." % alias)
    else:
        print("  [!] Mã thoát %d, chưa tra cứu được đơn mới khớp với bước hiện tại nên không chuyển bước tiếp." % rc)
        if stage == "strip-base":
            print("      Việc gỡ 30GB có thể tới hết chu kỳ mới hiệu lực: hãy chụp màn hình trang Đăng ký trên Play rồi chạy lại file này sau khi hiệu lực.")
        else:
            print("      Nếu trạng thái không khớp bước hiện tại, nghĩa là bước trước chưa xong hoặc đã đổi nhầm bí danh; hãy chạy lại bước trước bằng đúng bí danh cũ.")
    return rc


STAGES = {
    "menu": stage_menu,
    "envcheck": stage_envcheck,
    "inspect": stage_inspect,
    "auto": lambda: run_stage("auto"),
    "initial": lambda: run_stage("initial"),
    "add-ultra": lambda: run_stage("add-ultra"),
    "strip-base": lambda: run_stage("strip-base"),
    "selftest": stage_selftest,
    "cleanup": stage_cleanup,
    "docs": stage_docs,
}


def main(argv=None):
    console()
    parser = argparse.ArgumentParser(description="Giao diện tiếng Việt cho Plan A")
    parser.add_argument("--stage", required=True, choices=sorted(STAGES))
    args = parser.parse_args(argv)
    try:
        return STAGES[args.stage]()
    except KeyboardInterrupt:
        print("\n  Đã ngắt bởi người dùng.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
