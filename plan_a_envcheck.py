#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kiểm tra và tự động sửa môi trường Plan A.

Được gọi từ 01_Kiem_Tra_Va_Sua_Moi_Truong.bat. Các mục kiểm tra:
  Phiên bản Python, frida 16.x, adb, kết nối giả lập/thiết bị thật, root,
  Play Store, Google One, module Billing 9.1.0 cục bộ, frida-server (tùy chọn tải trước),
  và quyền ghi thư mục làm việc.

Các lỗi tự sửa được sẽ xử lý trực tiếp: sai phiên bản frida sẽ cài 16.x (có fallback mirror),
thiếu adb sẽ tìm theo đường dẫn phổ biến để ghi ADB_PATH, chưa kết nối thiết bị sẽ tự adb connect,
thiếu frida-server sẽ tải trước theo ABI thiết bị và đẩy lên máy.

Cách dùng:
  python plan_a_envcheck.py            Chỉ kiểm tra
  python plan_a_envcheck.py --fix      Kiểm tra và tự động sửa
  python plan_a_envcheck.py --fix --prefetch-frida-server
"""

import argparse
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPORT_DIR = BASE / "multiline-ultra-report"
RUNTIME_DIR = BASE / ".runtime"
ENV_LOCAL = BASE / "_env.local.bat"
MODULE_APK = BASE / "modules" / "module_910.apk"

PKG_ONE = "com.google.android.apps.subscriptions.red"
PKG_PLAY = "com.android.vending"
FRIDA_SPEC = "frida>=16,<17"
FRIDA_MAJOR = 16

EMULATOR_PORTS = ("16384", "7555", "16416", "62001", "21503", "5555")

ADB_CANDIDATES = [
    os.environ.get("ADB_PATH", ""),
    os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"),
    r"E:\MuMu\MuMuPlayer\nx_main\adb.exe",
    r"E:\MuMu\MuMuPlayer\nx_device\12.0\shell\adb.exe",
    r"E:\MuMu\MuMuPlayer\nx_device\15.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer\nx_device\15.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer\nx_device\12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMu\emulator\nemu\vmonitor\bin\adb_server.exe",
    r"C:\Program Files\Netease\MuMu\nx_main\adb.exe",
    r"C:\Program Files (x86)\Netease\MuMuPlayer-12.0\shell\adb.exe",
    r"C:\LDPlayer\LDPlayer9\adb.exe",
    r"C:\LDPlayer\LDPlayer4.0\adb.exe",
    r"C:\Program Files\Nox\bin\adb.exe",
    r"C:\Program Files (x86)\Nox\bin\adb.exe",
]

ADB = None
SERIAL = None
FAILS = []
WARNS = []


# --------------------------------------------------------------------------- Xuất thông báo

def ok(msg):
    print("   [OK] %s" % msg, flush=True)


def warn(msg):
    print("   [!]  %s" % msg, flush=True)
    WARNS.append(msg)


def bad(msg):
    print("   [X]  %s" % msg, flush=True)
    FAILS.append(msg)


def note(msg):
    print("   ... %s" % msg, flush=True)


def head(msg):
    print("\n== %s ==" % msg, flush=True)


# --------------------------------------------------------------------------- Công cụ

def run(cmd, timeout=120):
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return (
            proc.returncode,
            proc.stdout.decode("utf-8", "ignore").strip(),
            proc.stderr.decode("utf-8", "ignore").strip(),
        )
    except FileNotFoundError:
        return 127, "", "Lệnh không tồn tại: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "Lệnh quá thời gian chờ: %s" % " ".join(cmd)
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


def sh(*args, timeout=60):
    if not ADB:
        return ""
    cmd = [ADB] + (["-s", SERIAL] if SERIAL else []) + list(args)
    code, out, _err = run(cmd, timeout=timeout)
    return out if code == 0 else ""


# --------------------------------------------------------------------------- Các mục kiểm tra

def check_python():
    head("Python")
    version = "%d.%d.%d" % sys.version_info[:3]
    if sys.version_info < (3, 9):
        bad("Python %s quá thấp (yêu cầu 3.9+): %s" % (version, sys.executable))
        return False
    ok("Python %s (%s)" % (version, sys.executable))
    if "WindowsApps" in sys.executable:
        warn("Đang dùng bản Python stub từ Microsoft Store, nên chuyển sang bản cài đặt trực tiếp; nếu không cài được frida hãy đổi thứ tự PATH")
    return True


def frida_version():
    code, out, _err = run([sys.executable, "-c", "import frida;print(frida.__version__)"], timeout=120)
    if code != 0 or not out:
        return ""
    return out.splitlines()[-1].strip()


def install_frida():
    spec = FRIDA_SPEC
    variants = [
        ([], "nguồn mặc định"),
        (["-i", "https://pypi.tuna.tsinghua.edu.cn/simple"], "mirror Tsinghua"),
        (["-i", "https://mirrors.aliyun.com/pypi/simple/"], "mirror Aliyun"),
    ]
    for extra, label in variants:
        note("pip install %s (%s)" % (spec, label))
        code, out, err = run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"] + extra + [spec],
            timeout=1800,
        )
        if code == 0:
            ok("Đã cài đặt frida xong (%s)" % label)
            return True
        tail = (err or out).splitlines()[-3:]
        warn("Cài đặt thất bại (%s): %s" % (label, " / ".join(tail)))
    return False


def check_frida(fix):
    head("frida (trên máy tính)")
    version = frida_version()
    if version and version.split(".")[0] == str(FRIDA_MAJOR):
        ok("frida %s, khớp với requirements (16.x)" % version)
        return version
    if version:
        bad("Phiên bản frida %s không khớp (script yêu cầu 16.x, frida-server phải trùng hoàn toàn với máy tính)" % version)

        if fix:
            if install_frida():
                version = frida_version()
                if version and version.split(".")[0] == str(FRIDA_MAJOR):
                    ok("Đã sửa về frida %s" % version)
                    return version
        return ""
    bad("Chưa cài frida (không tìm thấy trong pip)")
    if fix:
        if install_frida():
            version = frida_version()
            if version and version.split(".")[0] == str(FRIDA_MAJOR):
                ok("Đã cài frida %s" % version)
                return version
            bad("Đã cài nhưng không phải bản 16.x: %s" % (version or "không rõ"))
            return ""
    return ""


def find_adb():
    global ADB
    head("adb")
    found = ""
    which = shutil.which("adb")
    if which and Path(which).is_file():
        code, _out, _err = run([which, "version"], timeout=20)
        if code == 0:
            found = which
    if not found:
        for candidate in ADB_CANDIDATES:
            if not candidate:
                continue
            path = Path(candidate)
            if not path.is_file():
                continue
            code, _out, _err = run([str(path), "version"], timeout=20)
            if code == 0:
                found = str(path)
                break
    if not found:
        bad("Không tìm thấy adb.exe khả dụng; hãy cài Android platform-tools hoặc dùng adb đi kèm MuMu")
        return ""
    ADB = found
    ok("adb: %s" % found)
    if "MuMu" in found:
        warn("Đang dùng adb đi kèm MuMu, một số máy có thể xung đột cổng dịch vụ; nếu có platform-tools nên ưu tiên dùng bản đó")
    run([ADB, "start-server"], timeout=60)
    return found


def pick_device(fix):
    global SERIAL
    head("Kết nối thiết bị")
    out = sh("devices", timeout=30)
    lines = [line for line in out.splitlines()[1:] if "\tdevice" in line]
    if not lines and fix:
        for port in EMULATOR_PORTS:
            note("Đang thử adb connect 127.0.0.1:%s" % port)
            run([ADB, "connect", "127.0.0.1:%s" % port], timeout=15)
        out = sh("devices", timeout=30)
        lines = [line for line in out.splitlines()[1:] if "\tdevice" in line]
    if not lines:
        bad("Không phát hiện thiết bị: hãy mở MuMu trước và bật «ADB debugging» cùng «ROOT» trong cài đặt")
        return False
    serials = [line.split("\t")[0] for line in lines]
    SERIAL = serials[0]
    ok("Thiết bị: %s (tổng %d: %s)" % (SERIAL, len(serials), ", ".join(serials)))
    if len(serials) > 1:
        warn("Phát hiện nhiều thiết bị, script sẽ dùng thiết bị đầu tiên %s; chỉ nên giữ 1 thiết bị để tránh chọn nhầm" % SERIAL)
    return True


def check_root():
    head("Quyền ROOT")
    uid = sh("shell", "id", timeout=20)
    if "uid=0" not in uid:
        sh("root", timeout=25)
        time.sleep(2)
        uid = sh("shell", "id", timeout=20)
    if "uid=0" not in uid:
        uid = sh("shell", "su -c id", timeout=20)
    if "uid=0" in uid:
        ok("Đã có quyền root: %s" % uid.split(" ")[0])
        return True
    bad("Thiết bị chưa có root: Vào Cài đặt MuMu -> Khác -> Bật ROOT rồi khởi động lại giả lập")
    return False


def check_packages():
    head("Play Store / Google One")
    have = sh("shell", "pm list packages", timeout=60)
    if PKG_PLAY in have:
        ok("Play Store %s đã cài đặt" % PKG_PLAY)
    else:
        bad("Thiếu Play Store %s: cần ROM có GMS, bản thường không thể đăng nhập tài khoản Google" % PKG_PLAY)
    if PKG_ONE in have:
        ok("Google One %s đã cài đặt" % PKG_ONE)
    else:
        bad(
            "Thiếu Google One %s -- đây là app mà script gọi lên, không cài sẽ lỗi ngay; "
            "hãy cài «Google One» trên Play Store của thiết bị rồi chạy lại" % PKG_ONE
        )
        return False
    if sh("shell", "pidof %s" % PKG_PLAY, timeout=20):
        ok("Tiến trình Play Store đang chạy")
    else:
        warn("Play Store hiện chưa chạy; script sẽ tự mở lên, nếu lỗi hãy mở thủ công một lần")
    return True


def check_module():
    head("Module Billing 9.1.0")
    if not MODULE_APK.is_file():
        bad("Thiếu file module cục bộ: %s" % MODULE_APK)
        return False
    size = MODULE_APK.stat().st_size
    try:
        with zipfile.ZipFile(MODULE_APK) as archive:
            broken = archive.testzip()
        if broken:
            bad("File APK module bị hỏng ở mục: %s" % broken)
            return False
    except Exception as exc:  # noqa: BLE001
        bad("Không đọc được file APK module: %s" % exc)
        return False
    ok("modules/module_910.apk nguyên vẹn (%d byte)" % size)
    return True


def device_abi():
    abi = sh("shell", "getprop ro.product.cpu.abi", timeout=20).strip()
    return abi or "arm64-v8a"


def prefetch_frida_server(version):
    head("frida-server (trên thiết bị, tuỳ chọn tải trước)")
    if not version or not ADB or not SERIAL:
        warn("Bỏ qua: cần phiên bản frida và kết nối thiết bị đều ổn định")
        return False
    remote = "/data/local/tmp/frida-server-%s" % version
    if sh("shell", "ls %s 2>/dev/null" % remote, timeout=20):
        ok("Thiết bị đã có sẵn %s, không cần tải lại" % remote)
        return True
    abi = device_abi()
    arch = {
        "arm64-v8a": "arm64",
        "armeabi-v7a": "arm",
        "armeabi": "arm",
        "x86_64": "x86_64",
        "x86": "x86",
    }.get(abi, "arm64")
    url = (
        "https://github.com/frida/frida/releases/download/%s/"
        "frida-server-%s-android-%s.xz" % (version, version, arch)
    )
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    packed = RUNTIME_DIR / ("frida-server-%s.xz" % version)
    raw = RUNTIME_DIR / ("frida-server-%s" % version)
    if not raw.is_file():
        note("Đang tải %s" % url)
        try:
            with urllib.request.urlopen(url, timeout=180) as response, open(packed, "wb") as target:
                target.write(response.read())
            with lzma.open(packed, "rb") as source, open(raw, "wb") as target:
                target.write(source.read())
            packed.unlink(missing_ok=True)
            ok("Đã tải và giải nén (%d byte)" % raw.stat().st_size)
        except Exception as exc:  # noqa: BLE001
            bad("Tải thất bại: %s (có thể bật proxy rồi thử lại, hoặc chép thủ công frida-server vào %s)" % (exc, remote))
            return False
    code, out, err = run([ADB, "-s", SERIAL, "push", str(raw), remote], timeout=180)
    if code != 0:
        bad("Đẩy file lên thiết bị thất bại: %s" % (err or out))
        return False
    sh("shell", "chmod 755 %s" % remote, timeout=30)
    ok("Đã đẩy %s (%s / %s)" % (remote, abi, arch))
    return True


def check_dirs():
    head("Thư mục làm việc")
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        probe = REPORT_DIR / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        ok("Thư mục trạng thái ghi được: %s" % REPORT_DIR)
    except Exception as exc:  # noqa: BLE001
        bad("Thư mục làm việc không ghi được (%s): hãy chuyển cả thư mục ra Desktop hoặc ổ D rồi chạy lại" % exc)
        return False
    ok("Thư mục chương trình: %s" % BASE)
    return True


def write_env_local(adb_path):
    if not adb_path:
        return
    try:
        content = (
            "@echo off\n"
            "rem generated by plan_a_envcheck.py - do not edit (ASCII only on purpose)\n"
            'set "ADB_PATH=%s"\n' % adb_path
        )
        # Dùng newline="\r\n" để cmd nhận CRLF chuẩn và không bị nhân đôi ký tự xuống dòng
        with open(ENV_LOCAL, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(content)
        ok("Đã ghi %s (các file bat khác sẽ dùng lại đường dẫn adb này)" % ENV_LOCAL.name)
    except Exception as exc:  # noqa: BLE001
        warn("Ghi _env.local.bat thất bại: %s" % exc)


def check_pip_health():
    head("Kiểm tra pip")
    code, out, _err = run([sys.executable, "-m", "pip", "--version"], timeout=120)
    if code == 0:
        ok(out.splitlines()[0])
        return True
    warn("pip không khả dụng; nếu không cài được frida hãy sửa pip trước: %s -m ensurepip --upgrade" % sys.executable)
    return False


# --------------------------------------------------------------------------- Luồng chính

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Kiểm tra và tự động sửa môi trường Plan A")
    parser.add_argument("--fix", action="store_true", help="Tự động sửa các mục có thể khắc phục")
    parser.add_argument("--prefetch-frida-server", action="store_true", help="Tải trước và đẩy frida-server lên thiết bị")
    parser.add_argument("--skip-device", action="store_true", help="Chỉ kiểm tra trên máy tính, không kết nối thiết bị")
    args = parser.parse_args(argv)

    print("=" * 64)
    print("  Kiểm tra môi trường Plan A%s" % (" (chế độ tự động sửa)" if args.fix else " (chỉ kiểm tra)"))
    print("=" * 64)

    check_python()
    check_pip_health()
    version = check_frida(args.fix)
    adb_path = find_adb()
    check_dirs()
    check_module()
    write_env_local(adb_path)

    if args.skip_device:
        warn("Đã bỏ qua kiểm tra thiết bị (--skip-device)")
    elif adb_path and pick_device(args.fix):
        check_root()
        check_packages()
        if args.prefetch_frida_server:
            prefetch_frida_server(version)
        else:
            if version and not sh("shell", "ls /data/local/tmp/frida-server-%s 2>/dev/null" % version, timeout=20):
                note("Thiết bị chưa có frida-server (khi chạy lần đầu script sẽ tự tải về, khoảng hơn chục MB)")

    print("\n" + "=" * 64)
    if FAILS:
        print("  Chưa đạt %d mục:" % len(FAILS))
        for item in FAILS:
            print("   - %s" % item)
        print("\n  Hãy xử lý các mục trên rồi chạy lại kiểm tra; khi tất cả đều [OK] mới bắt đầu đặt đơn.")
        return 1
    if WARNS:
        print("  Đã qua kiểm tra, nhưng có %d lưu ý:" % len(WARNS))
        for item in WARNS:
            print("   - %s" % item)
    print("  Môi trường đã sẵn sàng. Bước tiếp theo: chạy file 02 tra cứu chỉ đọc để xác nhận đọc được Offer và gói đăng ký của tài khoản.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
