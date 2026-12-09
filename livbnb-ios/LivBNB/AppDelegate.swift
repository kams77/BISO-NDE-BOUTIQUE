import UIKit
import UserNotifications

/// Application iPhone des livreurs LivBNB : l'écran LivBNB du serveur BNB dans un WKWebView, avec la position GPS
/// envoyée en arrière-plan pendant que le livreur est en ligne (même service que l'application Android).
@main
final class AppDelegate: UIResponder, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        let w = UIWindow(frame: UIScreen.main.bounds)
        w.rootViewController = Settings.server == nil ? SetupViewController() : WebViewController()
        w.makeKeyAndVisible()
        window = w
        return true
    }

    /// Nouvelle mission : notification visible même quand l'application est ouverte.
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound, .list])
    }

    func show(_ vc: UIViewController) {
        window?.rootViewController = vc
    }
}

/// Réglages gardés sur le téléphone : adresse du serveur BNB (HTTPS obligatoire).
enum Settings {
    static var server: URL? {
        get {
            if let s = UserDefaults.standard.string(forKey: "server"), let u = URL(string: s) { return u }
            if let s = Bundle.main.object(forInfoDictionaryKey: "LivBNBServer") as? String, !s.isEmpty, let u = normalize(s) { return u }
            return nil
        }
        set { UserDefaults.standard.set(newValue?.absoluteString, forKey: "server") }
    }

    /// « bnb.example.cd » devient « https://bnb.example.cd/ » ; une adresse en http:// est refusée.
    static func normalize(_ raw: String) -> URL? {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if s.isEmpty { return nil }
        if !s.lowercased().hasPrefix("http://") && !s.lowercased().hasPrefix("https://") { s = "https://" + s }
        guard s.lowercased().hasPrefix("https://") else { return nil }
        if !s.hasSuffix("/") { s += "/" }
        return URL(string: s)
    }

    static var version: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "" }
    static var build: Int { Int(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "0") ?? 0 }
}

func L(_ key: String) -> String { NSLocalizedString(key, comment: "") }
