import os
import sys

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

main = pytest.importorskip("main")  # macOS の pyobjc が無い環境では飛ばす


def test_loop_keeps_running_after_an_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []

    def capture():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("画面を読めなかった")

    def sleep(seconds):
        assert seconds == main.INTERVAL_SECONDS
        if len(calls) >= 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(main, "capture_once", capture)
    with pytest.raises(SystemExit) as stopped:
        main.main_loop(sleep=sleep)
    # 1回目の失敗の後も、2回目・3回目を読む
    assert len(calls) == 3 and stopped.value.code == 0
