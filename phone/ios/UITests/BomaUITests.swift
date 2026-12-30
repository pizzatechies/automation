import XCTest

/// Uses the app the way a person would. BOMA_HOME is a real Boma, STRANGER is some other web server.
final class BomaUITests: XCTestCase {
    private let app = XCUIApplication()

    private func see(_ words: String, _ seconds: TimeInterval = 20, line: UInt = #line) {
        let found = app.webViews.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS %@ OR value CONTAINS %@", words, words)).firstMatch
        let start = Date()
        XCTAssertTrue(found.waitForExistence(timeout: seconds), "Never saw “\(words)”", line: line)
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
        type("127.0.0.1:9", into: address)
        press("Connect")
        see("Can’t reach Boma there")
        type(stranger, into: address)
        press("Connect")
        see("isn’t Boma")
        type(home, into: address)
        press("Connect")
        type("mango-tree-roof", into: app.webViews.secureTextFields.firstMatch)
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
}
