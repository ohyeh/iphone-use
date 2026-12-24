import Foundation

/// Turns taps, swipes and text into HID reports for one phone. Each phone has its own
/// serial queue, so gestures never interleave and phones work in parallel.
final class Input {
    let host: UUID

    private let queue: DispatchQueue
    private let hid = HIDPeripheral.shared
    private var buttons: UInt8 = 0

    init(host: UUID) {
        self.host = host
        queue = DispatchQueue(label: "iphone-use.input.\(host)")
    }

    /// Seconds between reports. BLE connection intervals are ~15-30 ms.
    var step: TimeInterval = 0.03

    /// Coordinates are fractions of the screen, 0...1 from the top-left corner.
    /// iOS 16 ignores the absolute pointer, so position comes from relative steps.
    func tap(x: Double, y: Double, hold: TimeInterval = 0.08, screen: Screen) throws {
        try queue.sync {
            try approach(x, y, screen: screen)
            button(down: true)
            pause(hold)
            button(down: false)
            pause(step)
        }
    }

    func swipe(from: (Double, Double), to: (Double, Double), duration: TimeInterval, screen: Screen) throws {
        try queue.sync {
            try approach(from.0, from.1, screen: screen)
            button(down: true)
            defer {
                button(down: false)
                pause(step)
            }
            pause(step)
            let steps = max(2, Int(duration / step))
            for i in 1...steps {
                let t = Double(i) / Double(steps)
                try approach(from.0 + (to.0 - from.0) * t, from.1 + (to.1 - from.1) * t, screen: screen)
            }
        }
    }

    func move(x: Double, y: Double, screen: Screen) throws {
        try queue.sync {
            try approach(x, y, screen: screen)
        }
    }

    /// Absolute jump. The phone-matching probe still uses this. Taps do not.
    func moveAbsolute(x: Double, y: Double) {
        queue.sync {
            pointer(x, y)
            pause(step)
        }
    }

    /// Relative mouse, for testing hosts that ignore the absolute pointer.
    func nudge(dx: Int, dy: Int, click: Bool) {
        queue.sync {
            var remainingX = dx
            var remainingY = dy
            while remainingX != 0 || remainingY != 0 {
                let sx = max(-127, min(127, remainingX))
                let sy = max(-127, min(127, remainingY))
                hid.send(.relativeMouse, [0, UInt8(bitPattern: Int8(sx)), UInt8(bitPattern: Int8(sy)), 0], to: host)
                remainingX -= sx
                remainingY -= sy
                pause(step)
            }
            if click {
                hid.send(.relativeMouse, [1, 0, 0, 0], to: host)
                pause(0.08)
                hid.send(.relativeMouse, [0, 0, 0, 0], to: host)
                pause(step)
            }
        }
    }

    func type(_ text: String) throws {
        let strokes = try text.map { character -> Keymap.Stroke in
            guard let stroke = Keymap.stroke(for: character) else { throw InputError.untypeable(character) }
            return stroke
        }
        queue.sync {
            for stroke in strokes {
                press(stroke)
            }
        }
    }

    /// A named key with optional modifiers, e.g. key("h", modifiers: ["cmd"]).
    func key(_ name: String, modifiers: [String]) throws {
        guard let code = Keymap.named[name.lowercased()] ?? Keymap.stroke(for: Character(name))?.code
        else { throw InputError.unknownKey(name) }
        var mask: UInt8 = 0
        for modifier in modifiers {
            guard let bit = Keymap.modifiers[modifier.lowercased()] else { throw InputError.unknownKey(modifier) }
            mask |= bit
        }
        queue.sync { press(Keymap.Stroke(code: code, modifiers: mask)) }
    }

    func consumer(_ usage: UInt16) {
        queue.sync {
            hid.send(.consumer, [UInt8(usage & 0xFF), UInt8(usage >> 8)], to: host)
            pause(0.08)
            hid.send(.consumer, [0, 0], to: host)
            pause(step)
        }
    }

    private func press(_ stroke: Keymap.Stroke) {
        if stroke.modifiers != 0 {
            hid.send(.keyboard, [stroke.modifiers, 0, 0, 0, 0, 0, 0, 0], to: host)
            pause(step)
        }
        hid.send(.keyboard, [stroke.modifiers, 0, stroke.code, 0, 0, 0, 0, 0], to: host)
        pause(step)
        hid.send(.keyboard, [stroke.modifiers, 0, 0, 0, 0, 0, 0, 0], to: host)
        pause(step)
        if stroke.modifiers != 0 {
            hid.send(.keyboard, [0, 0, 0, 0, 0, 0, 0, 0], to: host)
            pause(step)
        }
    }

    /// Walk with relative reports. Click only after the pointer is within 3 px of this gray frame.
    private func approach(_ x: Double, _ y: Double, screen: Screen) throws {
        guard let frame = screen.gray() else { throw InputError.noPointer }
        let target = CGPoint(x: x * Double(frame.w), y: y * Double(frame.h))
        var pos = try locate(screen)
        for _ in 0..<24 {
            let ex = target.x - pos.x
            let ey = target.y - pos.y
            if hypot(ex, ey) <= 3 { return }
            let len = max(hypot(ex, ey), 1)
            let hid = min(12, max(1, Int(len / 4)))
            let sx = Int((ex / len * Double(hid)).rounded())
            let sy = Int((ey / len * Double(hid)).rounded())
            pos = try hop(sx == 0 && sy == 0 ? (ex > 0 ? 1 : -1, 0) : (sx, sy), screen: screen)
        }
        throw InputError.missed
    }

    /// One relative step, then the pointer's new position from the frame difference.
    private func locate(_ screen: Screen) throws -> CGPoint {
        try hop((12, 0), screen: screen)
    }

    private func hop(_ delta: (Int, Int), screen: Screen) throws -> CGPoint {
        guard let before = screen.gray() else { throw InputError.noPointer }
        sendRelative(delta.0, delta.1)
        pause(0.09)
        guard let after = screen.gray(), before.w == after.w, before.h == after.h else { throw InputError.noPointer }
        guard let point = leading(before, after, toward: delta) else { throw InputError.noPointer }
        return point
    }

    private func sendRelative(_ dx: Int, _ dy: Int) {
        var leftX = dx
        var leftY = dy
        repeat {
            let sx = max(-127, min(127, leftX))
            let sy = max(-127, min(127, leftY))
            hid.send(.relativeMouse, [buttons, UInt8(bitPattern: Int8(sx)), UInt8(bitPattern: Int8(sy)), 0], to: host)
            leftX -= sx
            leftY -= sy
            pause(step)
        } while leftX != 0 || leftY != 0
    }

    /// Centroid of the changed pixels farthest along the step. That is the pointer's new spot.
    private func leading(
        _ before: (w: Int, h: Int, px: [UInt8]), _ after: (w: Int, h: Int, px: [UInt8]), toward: (Int, Int)
    ) -> CGPoint? {
        let vlen = max(hypot(Double(toward.0), Double(toward.1)), 1)
        let ux = Double(toward.0) / vlen
        let uy = Double(toward.1) / vlen
        var changed: [(proj: Double, x: Int, y: Int)] = []
        for y in 0..<before.h {
            for x in 0..<before.w {
                let i = y * before.w + x
                if abs(Int(before.px[i]) - Int(after.px[i])) <= 28 { continue }
                changed.append((Double(x) * ux + Double(y) * uy, x, y))
            }
        }
        guard changed.count >= 12 else { return nil }
        changed.sort { $0.proj > $1.proj }
        let take = max(8, changed.count / 3)
        var sx = 0.0, sy = 0.0
        for i in 0..<take {
            sx += Double(changed[i].x)
            sy += Double(changed[i].y)
        }
        return CGPoint(x: sx / Double(take), y: sy / Double(take))
    }

    /// Kept so a host that does honor absolute reports can still be probed. Taps do not use it.
    private func pointer(_ x: Double, _ y: Double) {
        let max = Double(HIDReportMap.absoluteMax)
        let px = UInt16(Swift.max(0, Swift.min(max, (x * max).rounded())))
        let py = UInt16(Swift.max(0, Swift.min(max, (y * max).rounded())))
        let report = [buttons, UInt8(px & 0xFF), UInt8(px >> 8), UInt8(py & 0xFF), UInt8(py >> 8)]
        hid.send(.absolutePointer, report, to: host)
    }

    private func button(down: Bool) {
        buttons = down ? 1 : 0
        hid.send(.relativeMouse, [buttons, 0, 0, 0], to: host)
    }

    private func pause(_ seconds: TimeInterval) {
        Thread.sleep(forTimeInterval: seconds)
    }

    enum InputError: Error, CustomStringConvertible {
        case untypeable(Character)
        case unknownKey(String)
        case noPointer
        case missed

        var description: String {
            switch self {
            case .untypeable(let c): "cannot type \(String(reflecting: c)) with a US keyboard"
            case .unknownKey(let k): "unknown key \(k)"
            case .noPointer: "pointer not visible in the USB frame"
            case .missed: "pointer stayed more than 3 px from the target"
            }
        }
    }
}
