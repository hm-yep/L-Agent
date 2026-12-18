# -*- coding: utf-8 -*-
"""模型接入测试：档位读写、旧配置迁移、免 Key 本机档、失败自动切备用。"""

import json

import pytest

from framework import ai_engine, config


def test_presets_are_complete():
    """每个预设都要有显示名；除自定义外都要有默认地址和候选模型。"""
    for name, preset in config.PROVIDER_PRESETS.items():
        assert preset.get("label"), name
        assert isinstance(preset.get("models"), list), name
        if name != "custom":
            assert preset.get("base_url", "").startswith("http"), name


def test_profile_falls_back_to_preset(monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    prof = config.profile("ollama")
    assert prof["base_url"] == "http://127.0.0.1:11434/v1"
    assert prof["no_key"] is True
    assert prof["model"] == "qwen2.5:7b"


def test_saved_profile_wins_over_preset(monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROFILES", {
        "ollama": {"base_url": "http://192.168.1.9:11434/v1",
                   "model": "llama3.1:70b"},
    })
    prof = config.profile("ollama")
    assert prof["base_url"] == "http://192.168.1.9:11434/v1"
    assert prof["model"] == "llama3.1:70b"
    assert "llama3.1:70b" in prof["models"]     # 手填的模型要出现在候选里


def test_save_and_activate_profile(tmp_path, monkeypatch):
    path = str(tmp_path / "user_settings.json")
    monkeypatch.setattr(config, "_user_settings_path", lambda: path)
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(config, "DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(config, "DEEPSEEK_MODEL", "deepseek-chat")
    monkeypatch.setattr(config, "USE_REAL_AI", True)
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")

    assert config.save_profile("moonshot", "https://api.moonshot.cn/v1",
                               "sk-moon", "moonshot-v1-32k") is True
    ok, why = config.activate_profile("moonshot")
    assert ok and "Kimi" in why
    assert config.DEEPSEEK_BASE_URL == "https://api.moonshot.cn/v1"
    assert config.DEEPSEEK_MODEL == "moonshot-v1-32k"
    assert config.ACTIVE_PROVIDER == "moonshot"

    saved = json.loads(open(path, encoding="utf-8").read())
    assert saved["active_provider"] == "moonshot"
    assert saved["model_profiles"]["moonshot"]["api_key"] == "sk-moon"


def test_activate_without_base_url_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    ok, why = config.activate_profile("custom")
    assert ok is False
    assert "地址" in why


def test_old_settings_migrate_to_a_profile(tmp_path, monkeypatch):
    """老版本只有一组 api_key/base_url/model：启动时要迁移成 deepseek 档。"""
    path = tmp_path / "user_settings.json"
    path.write_text(json.dumps({
        "api_key": "sk-old", "base_url": "https://api.deepseek.com",
        "model": "deepseek-reasoner"}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "_user_settings_path", lambda: str(path))
    monkeypatch.setattr(config, "MODEL_PROFILES", {})

    config.apply_user_settings()
    assert config.MODEL_PROFILES["deepseek"]["api_key"] == "sk-old"
    assert config.ACTIVE_PROVIDER == "deepseek"
    assert config.DEEPSEEK_MODEL == "deepseek-reasoner"
    assert config.model_ready() is True


def test_no_key_provider_is_ready_but_cloud_is_not(monkeypatch):
    monkeypatch.setattr(config, "USE_REAL_AI", True)
    monkeypatch.setattr(config, "DEEPSEEK_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "ollama")
    assert config.model_ready() is True          # 本机档不需要 Key

    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    assert config.model_ready() is False         # 云端档没 Key 不能用


def test_fallback_connection_ignores_same_profile(monkeypatch):
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "deepseek")
    assert config.fallback_connection() is None

    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "")
    assert config.fallback_connection() is None

    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "ollama")
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    alt = config.fallback_connection()
    assert alt["name"] == "ollama"
    assert alt["base_url"].startswith("http://127.0.0.1")


def test_apply_connection_does_not_touch_saved_choice(tmp_path, monkeypatch):
    """自动降级只改内存里的生效参数，用户保存的 active_provider 不变。"""
    path = tmp_path / "user_settings.json"
    path.write_text(json.dumps({"active_provider": "deepseek"}),
                    encoding="utf-8")
    monkeypatch.setattr(config, "_user_settings_path", lambda: str(path))
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    monkeypatch.setattr(config, "DEEPSEEK_BASE_URL", "https://api.deepseek.com")

    assert config.apply_connection(
        {"name": "ollama", "base_url": "http://127.0.0.1:11434/v1",
         "model": "qwen2.5:7b", "api_key": ""}) is True
    assert config.ACTIVE_PROVIDER == "ollama"
    assert config.DEEPSEEK_MODEL == "qwen2.5:7b"
    # 文件里仍是用户自己的选择
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["active_provider"] == "deepseek"


class _Resp:
    def __init__(self, code, body=None):
        self.status_code = code
        self._body = body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ai_engine.requests.HTTPError(response=self)


def test_401_switches_to_fallback_and_answers(monkeypatch):
    """主 Key 失效（401）时自动切备用档，用户看到的是答案而不是报错。"""
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        if len(calls) == 1:
            return _Resp(401, {"error": "invalid key"})
        return _Resp(200, {"choices": [{"message": {"content": "备用档答的"},
                                        "finish_reason": "stop"}],
                           "usage": {}})

    monkeypatch.setattr(ai_engine.requests, "post", fake_post)
    monkeypatch.setattr(config, "USE_REAL_AI", True)
    monkeypatch.setattr(config, "AI_PROTOCOL", "json")
    monkeypatch.setattr(config, "AI_MAX_RETRIES", 0)
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "sk-bad")
    monkeypatch.setattr(config, "DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(config, "DEEPSEEK_MODEL", "deepseek-chat")
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "ollama")
    monkeypatch.setattr(config, "MODEL_PROFILES", {})

    worker = ai_engine.AIWorker("你好", [], "干练")
    actions = worker._request_deepseek()

    assert actions, "备用档应给出可执行结果"
    assert worker.provider_fallback and "Ollama" in worker.provider_fallback
    assert len(calls) == 2 and "11434" in calls[1]
    assert config.ACTIVE_PROVIDER == "ollama"


def test_401_without_fallback_still_reports(monkeypatch):
    """没配备用档时仍然如实报错，不能假装成功。"""
    monkeypatch.setattr(ai_engine.requests, "post",
                        lambda *a, **k: _Resp(401, {"error": "invalid key"}))
    monkeypatch.setattr(config, "USE_REAL_AI", True)
    monkeypatch.setattr(config, "AI_PROTOCOL", "json")
    monkeypatch.setattr(config, "AI_MAX_RETRIES", 0)
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "sk-bad")
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "")

    worker = ai_engine.AIWorker("你好", [], "干练")
    failures = []
    worker.failed.connect(lambda t: failures.append(t))
    result = worker._request_deepseek()
    assert result is ai_engine._FAILED
    assert any("Key" in f for f in failures)

# ------------------------------------------------------------
# 设置窗口：选一家就填好地址与模型，保存即生效
# ------------------------------------------------------------
_APP = None      # 留住 QApplication 引用，否则它被 GC 时窗口也跟着没


@pytest.fixture
def dialog(monkeypatch):
    global _APP
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtWidgets import QApplication
    _APP = QApplication.instance() or QApplication([])
    from ui.ui_manager import SettingsDialog
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    monkeypatch.setattr(config, "ACTIVE_PROVIDER", "deepseek")
    monkeypatch.setattr(config, "FALLBACK_PROVIDER", "")
    dlg = SettingsDialog()
    try:
        yield dlg
    finally:
        dlg.close()


def test_switch_provider_fills_preset_address_and_model(dialog):
    idx = dialog._provider.findData("ollama")
    dialog._provider.setCurrentIndex(idx)
    assert "11434" in dialog._base_url.text()
    assert "qwen2.5" in dialog._model.currentText()
    assert dialog._api_key.text() == "", "不能把上一家的 Key 串到别家"


def test_save_persists_active_and_fallback(dialog, monkeypatch):
    saved = {}
    monkeypatch.setattr(config, "save_profile",
                        lambda name, *a: saved.update(profile=name) or True)
    monkeypatch.setattr(config, "activate_profile",
                        lambda name: saved.update(active=name) or (True, "ok"))
    monkeypatch.setattr(config, "set_fallback_profile",
                        lambda name: saved.update(fallback=name) or True)
    dialog._provider.setCurrentIndex(dialog._provider.findData("moonshot"))
    dialog._fallback.setCurrentIndex(dialog._fallback.findData("ollama"))
    dialog._save()
    assert saved["profile"] == "moonshot"
    assert saved["active"] == "moonshot"
    assert saved["fallback"] == "ollama"


def test_advanced_is_collapsed_by_default(dialog):
    """常用的只有「选一家 + 填 Key」，地址/模型/备用档默认不占地方。"""
    assert dialog._adv.isHidden() is True
    dialog._adv_btn.setChecked(True)
    assert dialog._adv.isHidden() is False
    assert "▴" in dialog._adv_btn.text()


def test_hint_says_what_is_still_missing(dialog):
    """状态提示要直接告诉用户还差什么，不用他去猜哪个字段。"""
    dialog._provider.setCurrentIndex(dialog._provider.findData("moonshot"))
    dialog._api_key.setText("")
    assert "还差一步" in dialog._ai_hint.text()

    dialog._api_key.setText("sk-x")
    assert "Key 已填" in dialog._ai_hint.text()

    dialog._provider.setCurrentIndex(dialog._provider.findData("ollama"))
    assert "不用填 Key" in dialog._ai_hint.text()


def test_custom_expands_advanced_automatically(dialog):
    """选「自定义」时没有默认地址，高级区自动展开，免得用户找不到。"""
    dialog._provider.setCurrentIndex(dialog._provider.findData("custom"))
    assert dialog._adv.isHidden() is False


def test_no_key_profile_survives_restart(tmp_path, monkeypatch):
    """选了本机档，重启后不能悄悄退回离线模式。"""
    path = tmp_path / "user_settings.json"
    path.write_text(json.dumps({
        "active_provider": "ollama",
        "model_profiles": {"ollama": {
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b"}}}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "_user_settings_path", lambda: str(path))
    monkeypatch.setattr(config, "MODEL_PROFILES", {})
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(config, "USE_REAL_AI", False)

    config.apply_user_settings()
    assert config.ACTIVE_PROVIDER == "ollama"
    assert config.model_ready() is True, "本机档重启后要仍然可用"
    assert config.DEEPSEEK_MODEL == "qwen2.5:7b"
