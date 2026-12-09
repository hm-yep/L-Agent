# Windows exe 使用说明

仓库已移除 `启动助手.bat` 与 `启动API服务.bat`，统一使用 `release/凌零桌面AI助手.exe` 启动。

## 直接运行

| 操作 | 方式 | 效果 |
| --- | --- | --- |
| 双击 `凌零桌面AI助手.exe` | 无参数 | 启动桌面助手 |
| 命令行运行 `凌零桌面AI助手.exe --api` | 带 `--api` | 桌面助手 + 后台 API 服务 |
| 命令行运行 `凌零桌面AI助手.exe --selftest` | 带 `--selftest` | 冒烟自检后自动退出 |

API 服务启动后，本机浏览器打开 `http://127.0.0.1:8000/` 即为网页调试台。
若要把 API 暴露给局域网其它机器，先设置 `LINGLING_API_TOKEN`，避免无鉴权访问。

exe 内置了原 bat 中的 Hugging Face 镜像设置（`HF_ENDPOINT=https://hf-mirror.com`、
`HF_HUB_DISABLE_XET=1`）。用户设置仍保存在 `%APPDATA%\DesktopPet\user_settings.json`，
换电脑或移动 exe 不会丢失 API Key。

## 重新构建

在 Windows 上准备打包环境：

```bash
python -m pip install -r requirements.txt pyinstaller
python tools/build_exe.py
```

脚本会调用 `packaging/lingling.spec` 生成单文件 exe，并复制到
`release/凌零桌面AI助手.exe`，同时更新 `release/SHA256SUMS`。

## 产物校验

```bash
python tools/verify_exe_package.py
```

该脚本检查 exe 内是否包含最新代码与资源，并确认没有把 API Key、聊天记录打进包里。
注意：它会读取 `dist/凌零桌面AI助手.exe`，因此需要先运行 `python tools/build_exe.py`。
