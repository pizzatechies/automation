import UIKit
import WebKit

/// Boma's page in an app. It opens the Boma in your home, or the practice house that comes with the app.
final class HomeViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private static let practice = "practice"
    private static let patience: TimeInterval = 8
    private static let isBoma = "!!document.querySelector('meta[name=\"apple-mobile-web-app-title\"][content=\"Boma\"]')"

    private let saved = UserDefaults.standard
    private var web: WKWebView!
    /// The home being opened, until its page has arrived.
    private var opening: String?
    private var giveUp: Timer?

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        let dusk = UIColor(named: "Dusk")
        view.backgroundColor = dusk

        let settings = WKWebViewConfiguration()
        settings.setURLSchemeHandler(BundledFiles(), forURLScheme: BundledFiles.scheme)
        settings.applicationNameForUserAgent = "BomaApp/1.0"
        web = WKWebView(frame: .zero, configuration: settings)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isOpaque = false
        web.backgroundColor = dusk
        web.scrollView.backgroundColor = dusk
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        // The keyboard guide sits at the bottom of the safe area until the keyboard opens.
        NSLayoutConstraint.activate([
            web.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            web.leadingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.leadingAnchor),
            web.trailingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.trailingAnchor),
            web.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor),
        ])

        let home = saved.string(forKey: "home")
        if home == Self.practice { openPractice() } else { start(home == nil ? "" : "open") }
    }

    /// Shows the first screen. "open" makes it go straight on to the saved home.
    private func start(_ state: String) {
        opening = nil
        giveUp?.invalidate()
        var parts = URLComponents(string: BundledFiles.root + "index.html")!
        var said = URLComponents()
        said.queryItems = [URLQueryItem(name: "to", value: saved.string(forKey: "last") ?? ""),
                           URLQueryItem(name: "state", value: state)]
        parts.percentEncodedFragment = said.percentEncodedQuery
        web.load(URLRequest(url: parts.url!))
    }

    private func openPractice() {
        saved.set(Self.practice, forKey: "home")
        web.load(URLRequest(url: URL(string: BundledFiles.root + "practice/index.html")!))
    }

    private func connect(_ home: String) {
        guard let page = URL(string: home + "/") else { return }
        saved.set(home, forKey: "home")
        saved.set(home, forKey: "last")
        opening = home
        giveUp?.invalidate()
        giveUp = Timer.scheduledTimer(withTimeInterval: Self.patience, repeats: false) { [weak self] _ in
            self?.web.stopLoading()
            self?.start("lost")
        }
        web.load(URLRequest(url: page))
    }

    /// What the pages ask the app to do. Only the app's own first screen may choose which home to open.
    private func obey(_ order: URL) {
        guard let parts = URLComponents(url: order, resolvingAgainstBaseURL: false) else { return }
        let onFirstScreen = web.url?.absoluteString.hasPrefix(BundledFiles.root + "index.html") == true
        switch parts.path {
        case "home":
            saved.removeObject(forKey: "home")
            start("")
        case "practice" where onFirstScreen:
            openPractice()
        case "connect" where onFirstScreen:
            if let home = parts.queryItems?.first(where: { $0.name == "to" })?.value { connect(home) }
        default:
            break
        }
    }

    // MARK: Moving between pages

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let to = action.request.url else { return decisionHandler(.cancel) }
        if to.scheme == "boma-app" {
            decisionHandler(.cancel)
            return obey(to)
        }
        let address = to.absoluteString, home = saved.string(forKey: "home") ?? Self.practice
        if action.targetFrame != nil, address.hasPrefix(BundledFiles.root) || address.hasPrefix(home + "/") {
            return decisionHandler(.allow)
        }
        decisionHandler(.cancel)
        openOutside(to)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let to = action.request.url { openOutside(to) }
        return nil
    }

    /// Anything else is a website, and those belong in the browser.
    private func openOutside(_ to: URL) {
        if to.scheme == "https" || to.scheme == "http" { UIApplication.shared.open(to) }
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        if arrived(webView) { giveUp?.invalidate() }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard arrived(webView) else { return }
        opening = nil
        webView.evaluateJavaScript(Self.isBoma) { [weak self] answer, _ in
            if answer as? Bool == true { return }
            self?.saved.removeObject(forKey: "home")
            self?.start("stranger")
        }
    }

    private func arrived(_ webView: WKWebView) -> Bool {
        guard let opening, let address = webView.url?.absoluteString else { return false }
        return address.hasPrefix(opening + "/")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let code = (error as NSError).code
        // Cancelled, or handed over to `obey`.
        if opening == nil || code == NSURLErrorCancelled || code == 102 { return }
        let certificate = [NSURLErrorServerCertificateUntrusted, NSURLErrorServerCertificateHasBadDate,
                           NSURLErrorServerCertificateHasUnknownRoot, NSURLErrorServerCertificateNotYetValid,
                           NSURLErrorSecureConnectionFailed]
        start(certificate.contains(code) ? "unsafe" : "lost")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }
}

/// Serves the pages that come with the app.
private final class BundledFiles: NSObject, WKURLSchemeHandler {
    static let scheme = "boma-files"
    static let root = "boma-files://app/"
    private static let types = ["html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8",
                                "css": "text/css; charset=utf-8", "png": "image/png", "woff2": "font/woff2",
                                "webmanifest": "application/manifest+json"]

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, let folder = Bundle.main.resourceURL?.appendingPathComponent("web") else { return }
        let file = folder.appendingPathComponent(url.path).standardizedFileURL
        guard file.path.hasPrefix(folder.standardizedFileURL.path + "/"), let data = try? Data(contentsOf: file) else {
            return task.didFailWithError(URLError(.fileDoesNotExist))
        }
        let headers = ["Content-Type": Self.types[file.pathExtension] ?? "text/plain", "Content-Length": "\(data.count)"]
        task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: headers)!)
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
