import json
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from unittest.mock import MagicMock

import ghelper

SETTERS = ["set_profile", "set_fan_preset", "set_refresh_rate", "apply_power_mode",
           "set_kbd_brightness", "set_slash", "set_gpu_mode"]


class Laptop:
    """Real window on a fake backend: no test touches the hardware."""

    def __init__(self, monkeypatch, tmp_path):
        self.ac = True
        self.calls = []
        self.config = tmp_path / "ghelper.json"
        self.wake = MagicMock()
        self.wake.return_value.stat.return_value.st_mtime = 1
        monkeypatch.setattr(ghelper, "_CONFIG_PATH", self.config)
        monkeypatch.setattr(ghelper, "Path", self.wake)
        monkeypatch.setattr(ghelper, "_run", lambda *a, **k: ("", "", 0))
        monkeypatch.setattr(ghelper.Backend, "get_ac_online", lambda: self.ac)
        for name in SETTERS:
            def record(*args, _name=name):
                self.calls.append((_name, *args))
                return True, ""
            monkeypatch.setattr(ghelper.Backend, name, record)

    def launch(self, **settings):
        self.config.write_text(json.dumps({"auto_switch": True, **settings}))
        self.win = ghelper.MainWindow()
        self.win._native_rate = 120
        self.poll()

    def poll(self):
        self.calls.clear()
        self.win._apply_status({})

    def sleep_and_wake(self):
        self.wake.return_value.stat.return_value.st_mtime += 1
        self.poll()


@pytest.fixture(scope="session")
def app():
    return ghelper.QApplication([])


@pytest.fixture
def laptop(app, monkeypatch, tmp_path):
    return Laptop(monkeypatch, tmp_path)


def test_plug_in_only_changes_keyboard(laptop):
    laptop.ac = False
    laptop.launch(profile="LowPower", gpu="Integrated")
    laptop.ac = True
    laptop.poll()
    assert laptop.calls == [("set_kbd_brightness", "High")]


def test_unplug_applies_battery_bundle(laptop):
    laptop.launch(profile="Performance", fan_preset="Turbo")
    laptop.ac = False
    laptop.poll()
    assert set(laptop.calls) == {
        ("set_profile", "LowPower"), ("set_fan_preset", "Silent"),
        ("set_refresh_rate", 60), ("apply_power_mode", "battery"),
        ("set_kbd_brightness", "Off"), ("set_slash", False),
    }
    saved = json.loads(laptop.config.read_text())
    assert (saved["profile"], saved["fan_preset"], saved["refresh_rate"]) == (
        "LowPower", "Silent", "60 Hz")


def test_manual_choice_on_battery_survives_poll_wake_and_plug_in(laptop):
    laptop.launch(profile="Performance")
    laptop.ac = False
    laptop.poll()
    laptop.win._profile.buttons["Balanced"].click()
    laptop.poll()
    assert laptop.calls == []
    laptop.sleep_and_wake()
    assert laptop.calls == [("set_profile", "Balanced"), ("apply_power_mode", "ac")]
    laptop.ac = True
    laptop.poll()
    assert laptop.calls == [("set_kbd_brightness", "High")]


@pytest.mark.parametrize("ac", [True, False])
def test_launch_restores_saved_choices(laptop, ac):
    laptop.ac = ac
    laptop.launch(profile="Performance", power_mode="battery")
    assert laptop.calls == [("set_profile", "Performance"), ("apply_power_mode", "battery")]


def test_unplug_during_sleep_applies_battery_bundle(laptop):
    laptop.launch(profile="Performance")
    laptop.ac = False
    laptop.sleep_and_wake()
    assert laptop.win._intended_profile == "LowPower"
    assert laptop.win._power_mode_state == "battery"
    assert ("set_kbd_brightness", "Off") in laptop.calls
