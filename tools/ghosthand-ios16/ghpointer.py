"""iOS 16 relative pointer through ghosthand: turn a real target into the coordinate to send.

ghosthand scales relative moves with the iOS 15 table. iOS 16 uses another curve, so a sent
distance d really moves CURVE(d).

  ghpointer.py setup UDID        write the pointer row ghosthand cannot calibrate itself (once)
  ghpointer.py LEASE tap X Y     tap the real screen point X,Y
  ghpointer.py LEASE move X Y    move there without a click (sends one wheel tick)
  ghpointer.py LEASE swipe X Y DX DY   quick finger swipe, for example 187 500 0 -300
  ghpointer.py LEASE copy TEXT   put any text on the clipboard; then `ghosthand key cmd+v`

The pointer position is kept in ~/.ghosthand/ghpointer.json between commands.
`copy` opens Safari, so go back to the target app before you paste.
"""
import json, math, os, sqlite3, subprocess, sys, time, urllib.parse

DB = os.path.expanduser("~/.ghosthand/state.db")
LOCK = os.path.expanduser("~/.ghosthand/daemon.lock")   # rewritten when the daemon starts
STATE = os.path.expanduser("~/.ghosthand/ghpointer.json")
REPORT_MAP = "classic-365690913f841e99"  # FNV-1a of the HID report map in ghosthand 0.14.0

# sent distance -> real distance, points. iPhone 8, iOS 16.7.16, measured 2026-12-24.
CURVE = [(0, 0), (20, 17.5), (40, 39), (60, 71), (80, 106), (100, 132), (120, 165),
         (140, 191), (160, 214), (180, 250), (200, 273), (240, 333), (480, 693)]
IDLE = 60  # ghosthand itself homes the pointer to the corner after this many idle seconds


def _interp(x, table):
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (x - x0) * (y1 - y0) / (x1 - x0)
    raise ValueError(f"distance {x:.0f} is outside the measured curve")


class Pointer:
    def __init__(self, lease):
        self.lease, self.sent, self.real, self.last = lease, (0.0, 0.0), (0.0, 0.0), None
        if os.path.exists(STATE):
            with open(STATE) as f:
                self.sent, self.real, self.last = json.load(f)
            if os.path.getmtime(LOCK) > self.last:  # a new daemon homes on the first input
                self.last = 0

    def _save(self):
        self.last = time.time()
        with open(STATE, "w") as f:
            json.dump([self.sent, self.real, self.last], f)

    def gh(self, *args):
        r = subprocess.run(["ghosthand", *map(str, args), "-l", self.lease],
                           capture_output=True, text=True, timeout=40)
        if r.returncode:
            raise RuntimeError((r.stdout + r.stderr)[:400])
        return r.stdout

    def home(self):
        """Push the pointer into the top-left corner, from anywhere. Sends two wheel ticks."""
        for x, y in ((370, 660), (1, 1)):     # the second push is longer than the screen
            self.gh("scroll", "down", 1, "--at", f"{x},{y}")
            time.sleep(.2)                    # iOS drops moves right after an edge
        self.sent, self.real = (1.0, 1.0), (0.0, 0.0)

    def _send(self, x, y):
        dx, dy = x - self.real[0], y - self.real[1]
        dist = math.hypot(dx, dy)
        k = _interp(dist, [(b, a) for a, b in CURVE]) / dist if dist else 0
        return round(self.sent[0] + dx * k), round(self.sent[1] + dy * k)

    def _aim(self, x, y):
        if self.last is None or time.time() - self.last > IDLE - 5:
            self.home()
        to = self._send(x, y)
        if not (0 <= to[0] < 375 and 0 <= to[1] < 667):  # sent and real drifted apart
            self.home()
            to = self._send(x, y)
        sx, sy = to[0] - self.sent[0], to[1] - self.sent[1]
        d = math.hypot(sx, sy)
        f = _interp(d, CURVE) / d if d else 0
        self.real = (self.real[0] + sx * f, self.real[1] + sy * f)
        self.sent = to
        return to

    def tap(self, x, y):
        to = self._aim(x, y)
        self.gh("tap", *to)
        self._save()
        return to

    def swipe(self, x, y, dx, dy):
        """Quick finger swipe from the real point X,Y. Lists keep rolling a little after it."""
        self.move(x, y)
        time.sleep(.2)
        x, y = self.sent
        k = 1 / 1.45                          # 80 ms swipes move about 1.45 times the sent length
        to = max(1, min(373, round(x + dx * k))), max(1, min(665, round(y + dy * k)))
        self.gh("swipe", round(x), round(y), *to, "--duration", 80)
        self._save()
        self.last = 0                         # position unknown now: home before the next move
        with open(STATE, "w") as f:
            json.dump([self.sent, self.real, 0], f)

    def copy(self, text):
        """Put any text on the iPhone clipboard through a Safari page. Then paste with cmd+v."""
        def key(k, wait):
            self.gh("key", k)
            time.sleep(wait)
        key("home", 1); key("cmd+space", 1.2); key("cmd+a", .1); key("backspace", .2)
        self.gh("type", "Safari"); time.sleep(1); key("enter", 2); key("cmd+t", 1); key("cmd+l", .8)
        url = "data:text/plain;charset=utf-8," + urllib.parse.quote(text, safe="")
        self.gh("type", url + "#end"); time.sleep(.6); key("enter", 4)
        key("cmd+a", .6); key("cmd+c", .8); key("cmd+w", .5)

    def move(self, x, y, wheel="down"):
        """Move without a click. Costs one wheel tick at the new spot."""
        to = self._aim(x, y)
        self.gh("scroll", wheel, 1, "--at", f"{to[0]},{to[1]}")
        self._save()
        return to


def setup(udid):
    db = sqlite3.connect(DB)
    db.execute("INSERT OR REPLACE INTO bluetooth_pointer VALUES (?, 'relative', 1.0, 375, 667, ?, ?)",
               (udid, REPORT_MAP, int(time.time())))
    db.commit()


def main(argv):
    if len(argv) == 2 and argv[0] == "setup":
        return setup(argv[1])
    count = {"tap": 2, "move": 2, "swipe": 4, "copy": 1}
    if len(argv) < 2 or len(argv) - 2 != count.get(argv[1]):
        sys.exit(__doc__)
    args = argv[2:] if argv[1] == "copy" else map(float, argv[2:])
    getattr(Pointer(argv[0]), argv[1])(*args)


if __name__ == "__main__":
    main(sys.argv[1:])
