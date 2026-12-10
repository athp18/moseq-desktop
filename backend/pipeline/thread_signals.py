"""Let MoSeq and its libraries run in worker threads.

Pipeline steps run via asyncio.to_thread so the server stays responsive.
Some libraries MoSeq calls (dask, jax, ...) install signal handlers, and
Python only allows signal.signal() in the main thread, so they raise
"signal only works in main thread of the main interpreter".

Off the main thread we skip the handler install and return the current
handler instead. Ctrl+C still reaches the backend's own main-thread handler.
"""
import signal
import threading

_original_signal = signal.signal


def _thread_safe_signal(signalnum, handler):
    if threading.current_thread() is threading.main_thread():
        return _original_signal(signalnum, handler)
    return signal.getsignal(signalnum)


def install() -> None:
    if signal.signal is not _thread_safe_signal:
        signal.signal = _thread_safe_signal
