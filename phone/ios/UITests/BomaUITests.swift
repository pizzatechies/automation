import XCTest

/// Uses the app the way a person would. BOMA_HOME is a real Boma, STRANGER is some other web server.
/// Starts from a phone that never had Boma: Boma stays signed in, so a second round would find no sign-in page.
final class BomaUITests: XCTestCase {
    private let app = XCUIApplication()

    private func words(_ words: String) -> XCUIElement {
        app.webViews.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS %@ OR value CONTAINS %@", words, words)).firstMatch
    }

    private func see(_ words: String, _ seconds: TimeInterval = 20, line: UInt = #line) {
        let start = Date()
        XCTAssertTrue(self.words(words).waitForExistence(timeout: seconds), "Never saw “\(words)”", line: line)
        let took = Int(Date().timeIntervalSince(start))
        if took > 3 { print("BOMA NOTE: \(took) seconds until “\(words)”, line \(line)") }
    }

    private func photo(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func press(_ name: String, line: UInt = #line) {
        let button = app.webViews.buttons[name].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: 20), "No button “\(name)”", line: line)
        button.tap()
    }

    /// Types, and checks that the words arrived. On an overloaded Mac the keyboard can close again before the first
    /// letter, so this taps and types again, as a person would, but it says so in the log and keeps a photo.
    private func type(_ words: String, into field: XCUIElement, line: UInt = #line) {
        XCTAssertTrue(field.waitForExistence(timeout: 20), "No field to type in", line: line)
        for turn in 1...3 {
            field.coordinate(withNormalizedOffset: CGVector(dx: 0.96, dy: 0.5)).tap() // after the last letter
            _ = app.keyboards.firstMatch.waitForExistence(timeout: 30)
            if let old = field.value as? String, !old.isEmpty {
                field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: old.count))
            }
            field.typeText(words)
            for _ in 1...10 {
                let now = field.value as? String ?? ""
                // A password shows only as dots.
                if field.elementType == .secureTextField ? now.count == words.count : now.contains(words) { return }
                sleep(1)
            }
            print("BOMA NOTE: the words didn't arrive, turn \(turn), line \(line)")
            photo("typed-nothing-\(turn)")
        }
        XCTFail("“\(words)” never arrived in the field", line: line)
    }

    /// How many different colours a screenshot has below the clock. A page has plenty, an empty screen has one or two.
    private func colours() -> Int {
        guard let image = XCUIScreen.main.screenshot().image.cgImage else { return 0 }
        let wide = 60, high = 130
        var dots = [UInt8](repeating: 0, count: wide * high * 4)
        let drawn = dots.withUnsafeMutableBytes { room -> Bool in
            guard let paper = CGContext(data: room.baseAddress, width: wide, height: high, bitsPerComponent: 8,
                                        bytesPerRow: wide * 4, space: CGColorSpaceCreateDeviceRGB(),
                                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            paper.draw(image, in: CGRect(x: 0, y: 0, width: wide, height: high))
            return true
        }
        guard drawn else { return 0 }
        var seen = Set<Int>()
        for row in high / 8 ..< high * 9 / 10 {
            for column in 0 ..< wide {
                let at = (row * wide + column) * 4
                seen.insert(Int(dots[at] / 16) << 8 | Int(dots[at + 1] / 16) << 4 | Int(dots[at + 2] / 16))
            }
        }
        return seen.count
    }

    /// Watches the screen while the app is connecting. It must never be empty.
    private func watch(_ what: String, until answer: XCUIElement, line: UInt = #line) {
        let start = Date()
        var empty = 0, looks = 0, there = false
        while !there, Date().timeIntervalSince(start) < 30 {
            looks += 1
            if colours() < 6 {
                empty += 1
                if empty == 1 { photo("empty-" + what) }
            }
            there = answer.exists
        }
        // Once more, now that the answer is there: the screen has to show it too.
        if colours() < 6 { empty += 1; photo("empty-at-the-end-" + what) }
        print("BOMA NOTE: \(what): \(Int(Date().timeIntervalSince(start))) seconds, empty in \(empty) of \(looks + 1) looks")
        XCTAssertTrue(there, "Never got an answer (\(what))", line: line)
        XCTAssertEqual(empty, 0, "The screen was empty while connecting (\(what))", line: line)
    }

    /// Leaves the app the way people do, then starts it from nothing.
    private func reopen() {
        XCUIDevice.shared.press(.home)
        sleep(3)
        app.terminate()
        app.launch()
    }

    func test1PracticeHouse() {
        app.launch()
        see("Don’t have Boma at home yet?")
        photo("1-start")
        press("Try the practice house")
        press("Unlock the front door") // fills in the message
        press("Send")
        see("Asking because it unlocks a door")
        photo("2-practice-ask")
        press("Approve")
        type("turn off the TV", into: app.webViews.textViews.firstMatch)
        photo("3-practice-keyboard")
        press("Send")
        see("Turn off TV (Lounge)")
        press("House")
        see("Upstairs")
        photo("4-practice-house")
        press("Connect a system")
        see("Brand or system")
        photo("7-systems")
        press("Philips Hue")
        press("Connect")
        see("Philips Hue is connected")
        photo("8-connected")
        press("Done")
        see("Upstairs")
        reopen()
        see("Nothing here is real")
        app.webViews.links["Connect your home"].firstMatch.tap()
        see("Don’t have Boma at home yet?")
    }

    func test2RealHome() throws {
        let env = ProcessInfo.processInfo.environment
        let home = try XCTUnwrap(env["BOMA_HOME"]), stranger = try XCTUnwrap(env["STRANGER"])
        app.launch()
        let address = app.webViews.textFields.firstMatch
        type("http://boma.example.com", into: address)
        press("Connect")
        see("has to start with https")
        type(stranger, into: address)
        press("Connect")
        watch("not Boma", until: words("isn’t Boma"))
        type(home, into: address)
        address.typeText("\n") // the keyboard's own Go
        let password = app.webViews.secureTextFields.firstMatch
        watch("home", until: password)
        XCTAssertFalse(app.keyboards.firstMatch.exists, "The keyboard stayed open over the home")
        type("mango-tree-roof", into: password)
        photo("5-sign-in")
        press("Sign in")
        press("House")
        see("Upstairs")
        photo("6-home")
        reopen()
        press("House")
        see("Open a different home")
        app.webViews.links["Open a different home"].firstMatch.tap()
        see("Don’t have Boma at home yet?")
    }

    /// Boma is switched off, or the phone isn't at home. The app has to say so, and never show an empty screen.
    func test3NobodyHome() throws {
        let home = try XCTUnwrap(ProcessInfo.processInfo.environment["BOMA_HOME"])
        let mac = try XCTUnwrap(home.components(separatedBy: ":").first)
        let elsewhere = mac.components(separatedBy: ".").dropLast().joined(separator: ".") + ".251:8800"
        app.launch()
        see("Don’t have Boma at home yet?")
        for (what, there) in [("nothing listens", mac + ":8899"), ("the same again", mac + ":8899"),
                              ("no such machine", elsewhere), ("a refused number", mac + ":9")] {
            let address = app.webViews.textFields.firstMatch
            // Another message first, so that the last one can't be taken for the answer to this address.
            type("http://boma.example.com", into: address)
            press("Connect")
            see("has to start with https")
            type(there, into: address)
            press("Connect")
            watch(what, until: words("Can’t reach Boma there"))
        }
    }
}
