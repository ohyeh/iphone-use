# ghosthand on iOS 16

ghosthand 0.14.0 refuses to tap on iOS 16: `pointer-not-found`. The pointer does move,
but ghosthand scales relative moves with the iOS 15 table and iOS 16 uses another curve,
so its own check fails. `ghpointer.py` skips that check and converts each real target
with a measured curve.

Tested on one iPhone 8 with iOS 16.7.16: Clock opened from the Home Screen 10 times out
of 10, from 10 different start points. One tap takes 0.60 s (median), 0.64 s (worst).
Other models, iOS versions or tracking speeds may need a new `CURVE`.

## From the cable to the first tap

1. Plug the iPhone in over USB, unlock it, and pair it: `ghosthand setup`.
2. `python3 ghpointer.py setup <UDID>` (once per iPhone; `idevice_id -l` prints the UDID).
3. `ghosthand acquire --reason "<task>"` prints the lease.
4. `ghosthand key home -l <lease>`
5. `python3 ghpointer.py <lease> tap 143 148`. The first tap waits about 63 s, so that
   ghosthand moves the pointer to a known corner. Later taps are fast. After 55 s
   without a tap it waits again.
6. Take a screenshot and check the result before the next tap.
7. `ghosthand release -l <lease>`

If captures return no frame, run `ghosthand daemon restart`.

Do not use `ghosthand tap` or `scroll --at` with other coordinates in between: the script
would lose the pointer position.

Not solved: `swipe` moves the pointer but does not drag the content; use `scroll`.
Typing is US-ASCII only.
