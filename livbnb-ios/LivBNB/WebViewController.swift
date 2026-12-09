import UIKit
import UserNotifications
import WebKit

/// Écran LivBNB du serveur BNB. Le pont window.LivBNBNative (le même que sur Android) permet à la page de démarrer
/// le suivi GPS, d'afficher une notification de mission, de lancer la navigation et de garder l'écran allumé.
final class WebViewController: UIViewController, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate {
    private var web: WKWebView!
    private let tracker = LocationTracker.shared

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 0.14, green: 0.16, blue: 0.21, alpha: 1)
        let conf = WKWebViewConfiguration()
        let ctl = WKUserContentController()
        ctl.add(self, name: "livbnb")
        ctl.addUserScript(WKUserScript(source: Self.bridge(), injectionTime: .atDocumentStart, forMainFrameOnly: true))
        conf.userContentController = ctl
        conf.allowsInlineMediaPlayback = true
        web = WKWebView(frame: .zero, configuration: conf)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.customUserAgent = nil
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        NSLayoutConstraint.activate([
            web.leadingAnchor.constraint(equalTo: view.leadingAnchor), web.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            web.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor), web.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])
        tracker.onState = { [weak self] in self?.pushState() }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
        if let server = Settings.server { web.load(URLRequest(url: server.appendingPathComponent("livbnb/"))) }
    }

    /// Le pont JavaScript : appels synchrones pour la page (état tenu à jour par l'application), actions envoyées à Swift.
    private static func bridge() -> String {
        """
        (function(){
          var st = {tracking:false, gps:'off', last:0};
          function post(a, d){ try{ window.webkit.messageHandlers.livbnb.postMessage(Object.assign({a:a}, d||{})); }catch(e){} }
          window.__livbnbState = function(s){ st = s; };
          window.LivBNBNative = {
            isNative: function(){ return true; }, version: function(){ return '\(Settings.version)'; },
            versionCode: function(){ return \(Settings.build); }, server: function(){ return location.origin + '/'; },
            isTracking: function(){ return st.tracking; }, gpsState: function(){ return st.gps; }, lastSent: function(){ return st.last; },
            startTracking: function(agent, token, api){ st.tracking = true; post('start', {agent:agent||'', token:token||'', api:api||''}); },
            stopTracking: function(){ st.tracking = false; post('stop'); },
            notify: function(t, x){ post('notify', {title:t||'LivBNB', text:x||''}); },
            navigate: function(lat, lng, mode, label){ post('navigate', {lat:lat, lng:lng, mode:mode||'d', label:label||''}); },
            keepScreenOn: function(on){ post('screen', {on:!!on}); },
            batteryOk: function(){ return true; }, selfUpdate: function(){ return false; },
            openSetup: function(){ post('setup'); }, openBatterySettings: function(){}
          };
        })();
        """
    }

    private func pushState() {
        let s: [String: Any] = ["tracking": tracker.running, "gps": tracker.state, "last": tracker.lastSentMs]
        guard let d = try? JSONSerialization.data(withJSONObject: s), let j = String(data: d, encoding: .utf8) else { return }
        web.evaluateJavaScript("window.__livbnbState && window.__livbnbState(\(j))", completionHandler: nil)
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let d = message.body as? [String: Any], let a = d["a"] as? String else { return }
        switch a {
        case "start":
            let api = d["api"] as? String ?? ""
            let url = URL(string: api, relativeTo: Settings.server)?.absoluteURL
            if let url = url { tracker.start(agent: d["agent"] as? String ?? "", token: d["token"] as? String ?? "", api: url) }
        case "stop":
            tracker.stop()
        case "notify":
            tracker.notify(title: d["title"] as? String ?? "LivBNB", text: d["text"] as? String ?? "", id: "page")
        case "navigate":
            navigate(lat: d["lat"] as? Double ?? 0, lng: d["lng"] as? Double ?? 0, mode: d["mode"] as? String ?? "d")
        case "screen":
            UIApplication.shared.isIdleTimerDisabled = d["on"] as? Bool ?? false
        case "setup":
            (UIApplication.shared.delegate as? AppDelegate)?.show(SetupViewController())
        default:
            break
        }
        pushState()
    }

    /// Navigation guidée : Google Maps s'il est installé, sinon Plans (Apple).
    private func navigate(lat: Double, lng: Double, mode: String) {
        let gmode = ["l": "two-wheeler", "b": "bicycling", "w": "walking"][mode] ?? "driving"
        if let g = URL(string: "comgooglemaps://?daddr=\(lat),\(lng)&directionsmode=\(gmode)"), UIApplication.shared.canOpenURL(g) {
            UIApplication.shared.open(g)
            return
        }
        let amode = mode == "w" ? "w" : "d"
        if let m = URL(string: "maps://?daddr=\(lat),\(lng)&dirflg=\(amode)") { UIApplication.shared.open(m) }
    }

    /// Liens geo:, tel:, whatsapp: → applications du téléphone ; toute autre adresse hors du serveur BNB est refusée.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { return decisionHandler(.cancel) }
        let scheme = url.scheme?.lowercased() ?? ""
        if scheme == "geo" {
            let q = url.absoluteString.dropFirst(4).split(separator: "?").first.map(String.init) ?? ""
            let p = q.split(separator: ",").compactMap { Double($0) }
            if p.count == 2 { navigate(lat: p[0], lng: p[1], mode: "d") }
            return decisionHandler(.cancel)
        }
        if ["tel", "whatsapp", "sms", "mailto"].contains(scheme) {
            UIApplication.shared.open(url)
            return decisionHandler(.cancel)
        }
        if scheme == "https", url.host == Settings.server?.host { return decisionHandler(.allow) }
        if scheme == "about" || scheme == "blob" || scheme == "data" { return decisionHandler(.allow) }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { showOffline() }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { showOffline() }

    private func showOffline() {
        let html = "<meta name='viewport' content='width=device-width'><body style='font-family:-apple-system;background:#232a36;color:#fff;padding:32px'>"
            + "<h2>LivBNB</h2><p>\(L("offline"))</p><p><a style='color:#ffc21a' href='\(Settings.server?.appendingPathComponent("livbnb/").absoluteString ?? "")'>\(L("retry"))</a></p></body>"
        web.loadHTMLString(html, baseURL: Settings.server)
    }

    /// Fenêtres de confirmation de la page (« Annuler la commande ? ») : affichées comme des alertes iOS.
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let a = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: L("cancel"), style: .cancel) { _ in completionHandler(false) })
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler(true) })
        present(a, animated: true)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let a = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler() })
        present(a, animated: true)
    }
}
