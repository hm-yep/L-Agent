# -*- coding: utf-8 -*-
"""一键构建 Windows 单文件 exe，并复制到 release/ 供分发。

用法：
    python tools/build_exe.py

需要：
    python -m pip install -r requirements.txt pyinstaller

注意：PyInstaller 的 Qt 钩子在非 ASCII 路径下会把路径截断成 ????，
因此脚本自动为这类目录创建一个纯 ASCII 的 NTFS junction 再构建；
junction 只是一条目录入口，构建结束即移除，不会复制或改动源码。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_DIR = os.path.join(ROOT, "release")
RELEASE_EXE = os.path.join(RELEASE_DIR, "凌零桌面AI助手.exe")
CHECKSUMS = os.path.join(RELEASE_DIR, "SHA256SUMS")
EXE_NAME = "凌零桌面AI助手.exe"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_ascii(path):
    try:
        path.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _make_build_root():
    """返回 (构建目录, 退出时清理函数)。"""
    if _is_ascii(ROOT) or os.name != "nt":
        return ROOT, lambda: None

    link = os.path.join(tempfile.gettempdir(), f"lagent-build-{os.getpid()}")
    if os.path.exists(link):
        raise SystemExit(f"临时目录入口已存在，请先删除: {link}")

    # mklink /J 创建的 junction 不需要管理员权限，也不会复制数据。
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", link, ROOT],
        check=True,
        capture_output=True,
        text=True,
    )
    return link, lambda: os.rmdir(link)


def main():
    build_root, cleanup = _make_build_root()
    try:
        spec = os.path.join(build_root, "packaging", "lingling.spec")
        python = os.path.join(build_root, ".venv", "Scripts", "python.exe")
        if not os.path.isfile(python):
            python = sys.executable

        subprocess.run(
            [python, "-m", "PyInstaller", "--clean", "--noconfirm", spec],
            cwd=build_root,
            check=True,
        )
        dist_exe = os.path.join(build_root, "dist", EXE_NAME)
        if not os.path.isfile(dist_exe):
            raise SystemExit(f"构建结束但未找到产物: {dist_exe}")

        os.makedirs(RELEASE_DIR, exist_ok=True)
        shutil.copy2(dist_exe, RELEASE_EXE)

        # 语音 worker 单独打成 onedir：单文件包里的 Qt 和 ctranslate2 原生库会
        # 撞车（worker 进程 0xC0000005），独立 worker 不含 Qt，放在 exe 同级目录。
        voice_spec = os.path.join(build_root, "packaging", "voice_worker.spec")
        if os.path.isfile(voice_spec):
            subprocess.run(
                [python, "-m", "PyInstaller", "--clean", "--noconfirm",
                 "--distpath", os.path.join(build_root, "dist_voice"),
                 "--workpath", os.path.join(tempfile.gettempdir(), "build_voice"),
                 voice_spec],
                cwd=build_root,
                check=True,
            )
            built_voice = os.path.join(build_root, "dist_voice", "voice_worker")
            if not os.path.isdir(built_voice):
                raise SystemExit(f"语音 worker 构建失败: {built_voice}")
            for dest_root in (os.path.join(build_root, "dist"), RELEASE_DIR):
                dest = os.path.join(dest_root, "voice_worker")
                shutil.rmtree(dest, ignore_errors=True)
                shutil.copytree(built_voice, dest)
    finally:
        cleanup()

    digest = sha256(RELEASE_EXE)
    with open(CHECKSUMS, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{digest}  {EXE_NAME}\n")

    size_mb = os.path.getsize(RELEASE_EXE) / 1024 / 1024
    print(f"exe: {RELEASE_EXE} ({size_mb:.1f} MB)")
    print(f"SHA256: {digest}")


if __name__ == "__main__":
    main()
