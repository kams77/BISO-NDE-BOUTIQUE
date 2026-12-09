import CoreLocation
import UIKit
import UserNotifications

/// Suivi GPS du livreur en ligne : position envoyée à BNB (/api/livbnb/position/, jeton « Bearer » de la page LivBNB)
/// au moins toutes les 20 secondes, écran éteint compris (mode arrière-plan « location »). La réponse signale les
/// nouvelles missions (notification) et renouvelle le jeton.
final class LocationTracker: NSObject, CLLocationManagerDelegate {
    static let shared = LocationTracker()

    private let manager = CLLocationManager()
    private var token = ""
    private var api: URL?
    private var last: CLLocation?
    private var lastPost = Date.distantPast
    private var notified = ""
    private var timer: Timer?
    private(set) var running = false
    private(set) var state = "off"
    private(set) var lastSentMs: Int64 = 0
    var onState: (() -> Void)?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
        manager.distanceFilter = 15
        manager.activityType = .automotiveNavigation
        manager.pausesLocationUpdatesAutomatically = false
    }

    func start(agent: String, token: String, api: URL) {
        self.token = token.isEmpty ? self.token : token
        self.api = api
        running = true
        if manager.authorizationStatus == .notDetermined { manager.requestWhenInUseAuthorization() }
        if manager.authorizationStatus == .authorizedWhenInUse { manager.requestAlwaysAuthorization() }
        manager.allowsBackgroundLocationUpdates = true
        manager.showsBackgroundLocationIndicator = true
        manager.startUpdatingLocation()
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { [weak self] _ in self?.send(force: true) }
        update()
    }

    func stop() {
        running = false
        timer?.invalidate()
        timer = nil
        manager.stopUpdatingLocation()
        manager.allowsBackgroundLocationUpdates = false
        state = "off"
        onState?()
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) { update() }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let l = locations.last, l.horizontalAccuracy >= 0 else { return }
        last = l
        state = "ok"
        send(force: false)
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        state = (error as? CLError)?.code == .denied ? "permission" : "error"
        onState?()
    }

    private func update() {
        switch manager.authorizationStatus {
        case .denied, .restricted: state = "permission"
        case .notDetermined: state = "waiting"
        default: state = running ? (last == nil ? "waiting" : "ok") : "off"
        }
        onState?()
    }

    private func send(force: Bool) {
        guard running, let api = api, let l = last, !token.isEmpty else { return }
        if !force && Date().timeIntervalSince(lastPost) < 8 { return }
        lastPost = Date()
        var req = URLRequest(url: api)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["lat": l.coordinate.latitude, "lng": l.coordinate.longitude,
                                                                  "acc": l.horizontalAccuracy])
        URLSession.shared.dataTask(with: req) { [weak self] data, resp, _ in
            guard let self = self, let data = data, (resp as? HTTPURLResponse)?.statusCode == 200,
                  let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
            DispatchQueue.main.async { self.handle(j) }
        }.resume()
    }

    private func handle(_ j: [String: Any]) {
        lastSentMs = Int64(Date().timeIntervalSince1970 * 1000)
        if let t = j["token"] as? String, !t.isEmpty { token = t }
        if let m = j["mission"] as? [String: Any], (m["state"] as? String) == "proposee", let id = m["id"] as? String, id != notified {
            notified = id
            let km = m["km"] as? Double ?? 0
            let body = String(format: L("mission_text"), m["num"] as? String ?? "", m["shop"] as? String ?? "", m["commune"] as? String ?? "", km)
            notify(title: L("mission_title"), text: body, id: id)
        }
        onState?()
    }

    func notify(title: String, text: String, id: String) {
        let c = UNMutableNotificationContent()
        c.title = title
        c.body = text
        c.sound = .default
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "mission-" + id, content: c, trigger: nil))
    }
}
