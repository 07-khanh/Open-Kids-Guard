"""Acknowledged worker-to-interactive-Tk explanation delivery.

The service host transports notices through authenticated IPC; this bridge belongs
in the user-session companion. Native icon health is supplied by that companion,
never inferred from the existence of a withdrawn Tk root.
"""
from queue import Empty, Queue
from threading import Event


class TrayNotices:
    def __init__(self, *, visible, recover, deliver, timeout=2):
        self.visible, self.recover = visible, recover
        self._deliver, self._timeout = deliver, timeout
        self._queue = Queue(maxsize=100)

    def notice(self, decision):
        """Return only after the UI displays the explanation; failure stops host."""
        if not self.visible():
            raise RuntimeError("companion unavailable")
        receipt = Event()
        status = []
        self._queue.put_nowait((decision, receipt, status))
        if not receipt.wait(self._timeout) or status != [True]:
            raise RuntimeError("companion did not display explanation")

    def drain(self):
        """Call on the GUI thread (e.g. Tk root.after), never the worker thread."""
        while True:
            try:
                decision, receipt, status = self._queue.get_nowait()
            except Empty:
                return
            try:
                if not self.visible():
                    raise RuntimeError("companion unavailable")
                self._deliver(decision)
                status.append(True)
            finally:
                receipt.set()

    @classmethod
    def attach_tk(cls, root, *, visible, recover):
        """Attach to an existing visible companion on its Tk thread."""
        import tkinter as tk
        window = None
        text = None

        def deliver(decision):
            nonlocal window, text
            if window is None or not window.winfo_exists():
                window = tk.Toplevel(root)
                window.title("MMT — Thông báo")
                window.attributes("-topmost", True)
                text = tk.Label(window, wraplength=420, justify="left", padx=24, pady=24)
                text.pack()
                tk.Button(window, text="Đã hiểu", command=window.destroy).pack(pady=12)
            text.configure(text=f"{decision.name}\n\n{decision.reason}\n\nNgười đặt quy tắc: {decision.author}")
            window.deiconify()
            window.update_idletasks()

        bridge = cls(visible=visible, recover=recover, deliver=deliver)

        def poll():
            bridge.drain()
            root.after(100, poll)

        root.after(100, poll)
        return bridge
