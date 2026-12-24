# ghosthand on iOS 16

ghosthand 0.14.0 refuses to tap on iOS 16: `pointer-not-found`. The pointer does move,
but ghosthand scales relative moves with the iOS 15 table and iOS 16 uses another curve,
so its own check fails. `ghpointer.py` skips that check and converts each real target
with a measured curve.

Tested on one iPhone 8 with iOS 16.7.16. The pointer landed on the Clock icon every time
in the repeat runs. A tap takes about 0.6 s. Other models, iOS versions or tracking
speeds may need a new `CURVE`.

**Known fault: about 1 tap in 20 becomes a long press.** On the Home Screen that opens the
icon menu, which contains Remove App. Check the screen after each tap, and press Home if
the menu is open. A longer or fixed press (400 ms), Touch Duration set to Slow, and an
extra button-up report did not fix it. The cause is not known.

To open an app, prefer the keyboard. It needs no pointer:
`key cmd+space`, `type Settings`, `key enter`.

## From the cable to the first tap

1. Plug the iPhone in over USB, unlock it, and pair it: `ghosthand setup`.
2. `python3 ghpointer.py setup <UDID>` (once per iPhone; `idevice_id -l` prints the UDID).
3. `ghosthand acquire --reason "<task>"` prints the lease.
4. `ghosthand key home -l <lease>`
5. `python3 ghpointer.py <lease> tap 143 148`. When the position is not known, the script
   first pushes the pointer into the top-left corner. That sends two wheel ticks, so a
   list can scroll: take a new screenshot after a pause of 55 s or more.
6. Take a screenshot and check the result before the next tap.
7. `ghosthand release -l <lease>`

If captures return no frame, run `ghosthand daemon restart`.

Do not use `ghosthand tap` or `scroll --at` with other coordinates in between: the script
would lose the pointer position.

## Other actions

- Scroll: `ghosthand scroll down 4` (about 450 points in Settings).
- Swipe: `ghpointer.py <lease> swipe 187 500 0 -300`. Swipes must be quick. Slow ones
  hardly move on iOS 16. The distance is approximate, because lists keep rolling.
- English: `ghosthand type "text"`.
- Any other text: `ghpointer.py <lease> copy "苗栗幣"`, go back to the app, focus the field,
  then `ghosthand key cmd+v`. It takes about 20 s and replaces the clipboard.
- After a lock (no passcode): `ghosthand wake`, then `key home` twice. `ghosthand lock` can
  report a failure although the phone did lock.
