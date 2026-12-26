"""第九轮审计回归测试：pip 安装布局下配置落入每用户目录，不写进 site-packages。"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager


class TestPipInstallConfigPath(unittest.TestCase):
    """非 frozen 模式下已有配置优先，否则回退到每用户配置目录。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.user_home = os.path.join(self.temp_dir, "home")
        self.xdg_config_home = os.path.join(self.temp_dir, "xdg")
        self.appdata = os.path.join(self.temp_dir, "appdata")
        os.makedirs(self.user_home, exist_ok=True)
        os.makedirs(self.xdg_config_home, exist_ok=True)
        os.makedirs(self.appdata, exist_ok=True)

        self._had_frozen = hasattr(sys, "frozen")
        self._orig_frozen = getattr(sys, "frozen", False)
        if self._had_frozen:
            delattr(sys, "frozen")

        self._saved_env = {
            "HOME": os.environ.get("HOME"),
            "USERPROFILE": os.environ.get("USERPROFILE"),
            "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME"),
            "APPDATA": os.environ.get("APPDATA"),
        }
        os.environ["HOME"] = self.user_home
        os.environ["USERPROFILE"] = self.user_home
        os.environ["XDG_CONFIG_HOME"] = self.xdg_config_home
        os.environ["APPDATA"] = self.appdata
        config_manager._config_cache = None

    def tearDown(self):
        if self._had_frozen:
            sys.frozen = self._orig_frozen
        elif hasattr(sys, "frozen"):
            delattr(sys, "frozen")

        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        config_manager._config_cache = None
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _make_pip_layout(self):
        site_packages = os.path.join(self.temp_dir, "site-packages")
        config_dir = os.path.join(site_packages, "config")
        os.makedirs(config_dir, exist_ok=True)
        fake_module_file = os.path.join(config_dir, "config_manager.py")
        with open(fake_module_file, "w", encoding="utf-8") as f:
            f.write("# simulated site-packages layout\n")
        return site_packages, config_dir, fake_module_file

    def _expected_user_config_path(self):
        return os.path.join(config_manager.user_config_dir(), "config.json")

    def test_pip_layout_without_config_uses_user_config_dir(self):
        site_packages, _, fake_file = self._make_pip_layout()
        with patch.object(config_manager, "__file__", fake_file):
            resolved = config_manager._config_path()

        expected = self._expected_user_config_path()
        self.assertEqual(resolved, expected)
        self.assertNotEqual(
            os.path.commonpath([os.path.abspath(site_packages), os.path.abspath(resolved)]),
            os.path.abspath(site_packages),
        )

    def test_pip_layout_with_existing_local_config_keeps_legacy_path(self):
        _, config_dir, fake_file = self._make_pip_layout()
        legacy_config = os.path.join(config_dir, "config.json")
        with open(legacy_config, "w", encoding="utf-8") as f:
            json.dump({"language": "en"}, f)

        with patch.object(config_manager, "__file__", fake_file):
            resolved = config_manager._config_path()

        self.assertEqual(resolved, legacy_config)

    def test_source_layout_with_config_json_returns_local_path(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        expected = os.path.join(repo_root, "config", "config.json")
        self.assertTrue(os.path.isfile(expected))
        self.assertEqual(os.path.abspath(config_manager._config_path()), os.path.abspath(expected))

    def test_pip_layout_update_and_load_end_to_end(self):
        site_packages, config_dir, fake_file = self._make_pip_layout()
        expected = self._expected_user_config_path()

        with patch.object(config_manager, "__file__", fake_file):
            ok = config_manager.update(language="en")
            self.assertTrue(ok)
            self.assertTrue(os.path.isfile(expected))
            self.assertFalse(os.path.exists(os.path.join(config_dir, "config.json")))
            self.assertFalse(os.path.exists(os.path.join(site_packages, "config.json")))

            config_manager._config_cache = None
            loaded = config_manager.load()
            self.assertEqual(loaded.language, "en")


if __name__ == "__main__":
    unittest.main()
