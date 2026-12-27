import AuthenticationServices
import CryptoKit
import UIKit

// Sign in with Apple (Bridge "apple"): Apple's own sheet, no name or email asked (the policy keeps only Apple's ID for
// this app). The request carries SHA-256 of the web's one-time nonce; the server checks the token's nonce against it.
// The answer: { token, code }, the code for ending Sign in with Apple when the account is deleted (logic/apple.py revoke).
final class AppleSignIn: NSObject, ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding {
    private var done: (([String: String]?) -> Void)?
    private weak var window: UIWindow?

    func start(nonce: String, window: UIWindow?, done: @escaping ([String: String]?) -> Void) {
        self.done = done
        self.window = window
        let request = ASAuthorizationAppleIDProvider().createRequest()
        request.requestedScopes = []
        request.nonce = SHA256.hash(data: Data(nonce.utf8)).map { String(format: "%02x", $0) }.joined()
        let controller = ASAuthorizationController(authorizationRequests: [request])
        controller.delegate = self
        controller.presentationContextProvider = self
        controller.performRequests()
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithAuthorization authorization: ASAuthorization) {
        let id = authorization.credential as? ASAuthorizationAppleIDCredential
        let text = { (d: Data?) in d.flatMap { String(data: $0, encoding: .utf8) } }
        guard let token = text(id?.identityToken) else { return finish(nil) }
        finish(["token": token, "code": text(id?.authorizationCode) ?? ""])
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        finish(nil)  // closed, or no Apple ID on the phone: the web says nothing
    }

    func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        window ?? ASPresentationAnchor()
    }

    private func finish(_ got: [String: String]?) {
        done?(got)
        done = nil
    }
}
