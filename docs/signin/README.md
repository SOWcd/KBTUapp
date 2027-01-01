# Sign in with KBTU App

OpenID Connect for sites we add ourselves (`server/kbtu/logic/oidc.py`, `APPS`). The site gets a number made for it
alone (`sub`) and, with the `profile` scope, the name as "First L."; never an e-mail, student ID, school, phone or
Telegram. Authorization code flow only.

| | |
|---|---|
| Issuer | `https://kbtu.sow.kz` (discovery: `/.well-known/openid-configuration`) |
| Authorize | `https://kbtu.sow.kz/oauth/authorize` |
| Token | `https://kbtu.sow.kz/oauth/token` (form-encoded; `client_secret_basic` or `_post`) |
| Keys | `https://kbtu.sow.kz/oauth/jwks` (RS256) |
| Userinfo | `https://kbtu.sow.kz/oauth/userinfo` (`sub`, `name`) |
| Scopes | `openid` (required), `profile` |

Rules a site must follow: its return address is registered exactly (https, whole string); a site without a secret
sends PKCE S256; a site with a secret and no PKCE sends a `nonce`. No `prompt=none`, no refresh tokens. Answers carry
`iss`: check it. Our page refuses third-party in-app web views: open it in the system browser.

## Adding a site (us)

1. Add an `App(...)` to `APPS` with its exact return addresses; `everyone=False` keeps it for `SIGNIN_TESTERS`.
2. A site with a server: make a secret and keep only its hash in the environment as `SIGNIN_SECRET_<ID>`:
   `python3 -c 'import secrets,hashlib; s=secrets.token_urlsafe(32); print(s); print(hashlib.sha256(s.encode()).hexdigest())'`
   Give the first line to the site once, put the second in Coolify.
3. Once: `ENABLE_SIGNIN=1` and `SIGNIN_KEY` (an RSA PEM, `openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072`).
   Changing the key: the old one goes to `SIGNIN_KEY_OLD` for a day (its ID tokens live 5 minutes, caches 5 minutes).

## Firebase Authentication (Identity Platform)

Needs the project upgraded to Identity Platform (OIDC providers are Identity Platform only). Console → Authentication
→ Sign-in method → Add new provider → OpenID Connect: Grant type **Code flow**, Name `kbtu`, Client ID = the app's id,
Issuer `https://kbtu.sow.kz`, Client secret = the secret we gave. Our registered return address is
`https://<project-id>.firebaseapp.com/__/auth/handler` (or the handler on your custom auth domain, if you tell us).

```js
import { getAuth, OAuthProvider, signInWithPopup } from 'firebase/auth';
const provider = new OAuthProvider('oidc.kbtu');
provider.addScope('profile');
document.querySelector('.kbtu-signin').onclick = () => signInWithPopup(getAuth(), provider);
```

## The button

Copy [button.html](button.html): no script of ours, black on a light page, white on a dark one, at least 44 px tall
with 8 px free around it, as large as any other way in. The mark alone: [mark.svg](mark.svg) (takes the text colour).
Words: en "Sign in with KBTU App", ru "Войти через KBTU App", kk "KBTU App арқылы кіру". Never redraw the mark or
change the words.
