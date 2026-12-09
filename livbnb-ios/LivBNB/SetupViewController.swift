import UIKit

/// Premier lancement (ou « Changer de serveur ») : adresse du serveur BNB, vérifiée par /api/ping/ avant d'être gardée.
final class SetupViewController: UIViewController, UITextFieldDelegate {
    private let field = UITextField()
    private let status = UILabel()
    private let button = UIButton(type: .system)

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 0.14, green: 0.16, blue: 0.21, alpha: 1)
        let title = UILabel()
        title.text = "LivBNB Tracker"
        title.font = .systemFont(ofSize: 28, weight: .bold)
        title.textColor = .white
        let intro = UILabel()
        intro.text = L("setup_intro")
        intro.textColor = UIColor(white: 1, alpha: 0.8)
        intro.numberOfLines = 0
        field.placeholder = "https://bnb.example.cd/"
        field.text = Settings.server?.absoluteString
        field.borderStyle = .roundedRect
        field.keyboardType = .URL
        field.autocapitalizationType = .none
        field.autocorrectionType = .no
        field.returnKeyType = .go
        field.delegate = self
        button.setTitle(L("setup_ok"), for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 18, weight: .semibold)
        button.backgroundColor = UIColor(red: 0.12, green: 0.25, blue: 0.84, alpha: 1)
        button.setTitleColor(.white, for: .normal)
        button.layer.cornerRadius = 10
        button.addTarget(self, action: #selector(check), for: .touchUpInside)
        status.textColor = UIColor(red: 1, green: 0.8, blue: 0.4, alpha: 1)
        status.numberOfLines = 0
        let version = UILabel()
        version.text = String(format: L("setup_version"), Settings.version)
        version.textColor = UIColor(white: 1, alpha: 0.5)
        let stack = UIStackView(arrangedSubviews: [title, intro, field, button, status, version])
        stack.axis = .vertical
        stack.spacing = 16
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            button.heightAnchor.constraint(equalToConstant: 50),
        ])
    }

    func textFieldShouldReturn(_ textField: UITextField) -> Bool {
        check()
        return true
    }

    @objc private func check() {
        guard let url = Settings.normalize(field.text ?? "") else {
            status.text = L("setup_https")
            return
        }
        status.text = L("setup_checking")
        button.isEnabled = false
        let ping = url.appendingPathComponent("api/ping/")
        URLSession.shared.dataTask(with: ping) { data, _, error in
            let ok = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["bnb"] as? Bool == true
            DispatchQueue.main.async {
                self.button.isEnabled = true
                if ok {
                    Settings.server = url
                    (UIApplication.shared.delegate as? AppDelegate)?.show(WebViewController())
                } else {
                    self.status.text = String(format: L("setup_failed"), error?.localizedDescription ?? L("setup_not_bnb"))
                }
            }
        }.resume()
    }
}
