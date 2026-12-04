"""Menu đa tài khoản tiếng Việt cho Plan A, được gọi từ các file .bat thuần ASCII."""

import os
import re
import subprocess
import sys
from pathlib import Path

from multiline_ultra import configure_console

STAGES = {
    "1": "inspect",
    "2": "auto",
    "3": "initial",
    "4": "add-ultra",
    "5": "strip-base",
}


def main():
    configure_console()
    if os.name == "nt":
        os.system("title Plan A - Dat hang da tai khoan")
    base = Path(__file__).resolve().parent
    print("=" * 60)
    print("  30GB + Gmail -> 30GB + AI Ultra -> AI Ultra")
    print("  Chi xac nhan thu cong, script khong tu dong bam dang ky")
    print("=" * 60)
    print("\n  1. Xem danh sach Offer và gói đăng ký hiện tại (chỉ đọc)")
    print("  2. Chạy đầy đủ 3 bước tự động")
    print("  3. Tiếp tục từ Bước 1")
    print("  4. Tiếp tục từ Bước 2")
    print("  5. Tiếp tục từ Bước 3")
    print("  0. Thoát\n")
    try:
        alias = input("Nhập bí danh tài khoản hiện tại (chữ cái/số/_/-): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", alias):
            print("Bí danh không hợp lệ; chỉ được dùng chữ cái, số, dấu gạch dưới và gạch ngang, không được để trống.")
            return 1
        choice = input("Vui lòng chọn [0-5]: ").strip()
        if choice == "0":
            print("Đã huỷ.")
            return 0
        if choice not in STAGES:
            print("Lựa chọn không hợp lệ, vui lòng nhập từ 0 đến 5.")
            return 1
        state = Path("multiline-ultra-report") / (alias + ".json")
        print("File trạng thái: %s" % state)
        command = [
            sys.executable,
            str(base / "multiline_ultra.py"),
            "--stage", STAGES[choice],
            "--state", str(state),
        ]
        return subprocess.call(command, cwd=str(base))
    except (EOFError, KeyboardInterrupt):
        print("\nĐã huỷ.")
        return 130
    finally:
        if sys.stdin.isatty():
            try:
                input("\nNhấn Enter để thoát...")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    sys.exit(main())
