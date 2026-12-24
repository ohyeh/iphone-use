"""iOS 16 relative pointer through ghosthand: turn a real target into the coordinate to send.

ghosthand scales relative moves with the iOS 15 table. iOS 16 uses another curve, so a sent
distance d really moves CURVE(d).

  ghpointer.py setup UDID        write the pointer row ghosthand cannot calibrate itself (once)
  ghpointer.py LEASE tap X Y     tap the real screen point X,Y
  ghpointer.py LEASE move X Y    move there without a click (sends one wheel tick)

Between commands the pointer position is kept in a temp file, one per lease.
Not solved: swipe and drag. Text input is US-ASCII only (a ghosthand limit).
"""
import json, math, os, sqlite3, subprocess, sys, tempfile, time

DB = os.path.expanduser("~/.ghosthand/state.db")
REPORT_MAP = "classic-365690913f841e99"  # FNV-1a of the HID report map in ghosthand 0.14.0

# sent distance -> real distance, points. iPhone 8, iOS 16.7.16, measured 2026-12-24.
CURVE = [(0, 0), (20, 17.5), (40, 39), (60, 71), (80, 106), (100, 132), (120, 165),
         (140, 191), (160, 214), (180, 250), (200, 273), (240, 333), (480, 693)]
IDLE = 60  # ghosthand homes the pointer to the corner after this many idle seconds


def _interp(x, table):
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (x - x0) * (y1 - y0) / (x1 - x0)
    raise ValueError(f"distance {x:.0f} is outside the measured curve")


class Pointer:
    def __init__(self, lease):
        self.lease, self.sent, self.real, self.last = lease, (0.0, 0.0), (0.0, 0.0), None

    def gh(self, *args):
        r = subprocess.run(["ghosthand", *map(str, args), "-l", self.lease],
                           capture_output=True, text=True, timeout=40)
        if r.returncode:
            raise RuntimeError((r.stdout + r.stderr)[:400])
        return r.stdout

    def home(self):
        """Stay idle until ghosthand homes the pointer to the corner on the next input."""
        time.sleep(IDLE + 3 if self.last is None else max(0, IDLE + 3 - (time.time() - self.last)))
        self.sent = self.real = (0.0, 0.0)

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
        self.last = time.time()
        return to

    def move(self, x, y, wheel="down"):
        """Move without a click. Costs one wheel tick at the new spot."""
        to = self._aim(x, y)
        self.gh("scroll", wheel, 1, "--at", f"{to[0]},{to[1]}")
        self.last = time.time()
        return to


def setup(udid):
    db = sqlite3.connect(DB)
    db.execute("INSERT OR REPLACE INTO bluetooth_pointer VALUES (?, 'relative', 1.0, 375, 667, ?, ?)",
               (udid, REPORT_MAP, int(time.time())))
    db.commit()


def main(argv):
    if len(argv) == 2 and argv[0] == "setup":
        return setup(argv[1])
    if len(argv) != 4 or argv[1] not in ("tap", "move"):
        sys.exit(__doc__)
    lease, action, x, y = argv
    path = os.path.join(tempfile.gettempdir(), "ghpointer-" + lease.replace(":", "-") + ".json")
    p = Pointer(lease)
    if os.path.exists(path):
        with open(path) as f:
            p.sent, p.real, p.last = json.load(f)
    getattr(p, action)(float(x), float(y))
    with open(path, "w") as f:
        json.dump([p.sent, p.real, p.last], f)


if __name__ == "__main__":
    main(sys.argv[1:])
