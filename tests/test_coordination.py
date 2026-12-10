import threading
import time

from selfheal.coordination import control_lock


def test_second_holder_waits_for_the_first(tmp_path):
    path = str(tmp_path / "control.lock")
    order = []

    def second():
        with control_lock(path):
            order.append("second")

    with control_lock(path):
        thread = threading.Thread(target=second)
        thread.start()
        time.sleep(1)
        order.append("first")
    thread.join(timeout=10)
    assert order == ["first", "second"]
