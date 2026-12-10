import signal
import threading

from pipeline import thread_signals


def test_signal_in_worker_thread_does_not_raise():
    thread_signals.install()
    errors = []

    def worker():
        try:
            signal.signal(signal.SIGINT, lambda *a: None)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    before = signal.getsignal(signal.SIGINT)
    t = threading.Thread(target=worker)
    t.start(); t.join()
    assert errors == []
    assert signal.getsignal(signal.SIGINT) is before


def test_signal_in_main_thread_still_works():
    thread_signals.install()
    old = signal.signal(signal.SIGUSR1, lambda *a: None)
    try:
        assert signal.getsignal(signal.SIGUSR1) is not old
    finally:
        signal.signal(signal.SIGUSR1, old)
