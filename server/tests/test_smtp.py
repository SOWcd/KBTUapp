"""Mail over real loopback sockets: MIME, STARTTLS/implicit TLS, AUTH and the postman's failure outcomes."""
from __future__ import annotations

import asyncio
import base64
import datetime
import ipaddress
import logging
import re
import socket
import socketserver
import ssl
import threading
from contextlib import contextmanager
from dataclasses import replace
from email import policy
from email.parser import BytesParser

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from helpers import env, tma  # noqa: F401 (env is a fixture)
from kbtu import akosend, app, texts
from kbtu.config import Config

USER, PASSWORD = "test-user", "test-password"
GREETING = "\u0417\u0434\u0440\u0430\u0432\u0441\u0442\u0432\u0443\u0439\u0442\u0435!"
REMINDER = {"kind": "booked", "lang": "ru", "program": "EMBA", "at": 1800000000, "teams": "https://teams.microsoft.com/test",
            "to": "applicant@example.org", "org": "Test organiser", "ics": "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "app": 1}


class _Session(socketserver.BaseRequestHandler):
    def handle(self):
        self.server.receive(self.request)


class _Mailbox(socketserver.TCPServer):
    """Only the SMTP commands these sends need; every listener binds an OS-assigned loopback port."""

    def __init__(self, context, mode, failure, auth):
        super().__init__(("127.0.0.1", 0), _Session)
        self.context, self.mode, self.failure, self.auth = context, mode, failure, auth
        self.messages, self.commands, self.logins, self.errors, self.timeouts = [], [], [], [], []
        self.stop = threading.Event()

    def handle_error(self, request, client_address):
        # A server-thread failure must fail the test, not just print a traceback.
        import sys
        self.errors.append(sys.exception())

    def receive(self, connection):
        connection.settimeout(3)
        stream = None
        secure, greeted, authenticated = False, False, False
        sender, recipients = "", []
        try:
            if self.mode == "ssl":
                connection = self.context.wrap_socket(connection, server_side=True)
                secure = True
            if self.failure == "stall":
                self.stop.wait(3)
                return
            connection.sendall(b"220 localhost test SMTP\r\n")
            stream = connection.makefile("rb")
            while line := stream.readline():
                verb, _, argument = line.decode("ascii").rstrip("\r\n").partition(" ")
                verb = verb.upper()
                self.commands.append((verb, secure))
                if verb == "EHLO":
                    greeted = True
                    reply = b"250-localhost\r\n"
                    if self.mode == "starttls" and not secure:
                        reply += b"250-STARTTLS\r\n"
                    reply += b"250-AUTH PLAIN\r\n250 SIZE 1000000\r\n"
                elif verb == "STARTTLS":
                    connection.sendall(b"220 Begin TLS\r\n")
                    stream.close()
                    connection = self.context.wrap_socket(connection, server_side=True)
                    stream = connection.makefile("rb")
                    secure, greeted, authenticated = True, False, False
                    continue
                elif verb == "AUTH" and greeted:
                    mechanism, credentials = argument.split()
                    login = base64.b64decode(credentials)
                    self.logins.append((login, secure))
                    authenticated = mechanism == "PLAIN" and login == f"\0{USER}\0{PASSWORD}".encode()
                    reply = b"235 Authenticated\r\n" if authenticated else b"535 Bad credentials\r\n"
                elif verb == "MAIL" and greeted:
                    sender = argument.split("<", 1)[1].split(">", 1)[0]
                    reply = b"530 Authenticate first\r\n" if self.auth and not authenticated else b"250 Sender OK\r\n"
                elif verb == "RCPT":
                    recipient = argument.split("<", 1)[1].split(">", 1)[0]
                    if self.failure == "drop":
                        return
                    if self.failure == "refuse":
                        reply = f"550 No mailbox: {recipient}\r\n".encode()
                    else:
                        recipients.append(recipient)
                        reply = b"250 Recipient OK\r\n"
                elif verb == "DATA" and recipients:
                    connection.sendall(b"354 End with a dot\r\n")
                    data = []
                    while (part := stream.readline()) not in (b".\r\n", b""):
                        data.append(part[1:] if part.startswith(b"..") else part)
                    assert part == b".\r\n", "SMTP DATA ended before its terminator"
                    self.messages.append((sender, recipients[:], BytesParser(policy=policy.default).parsebytes(b"".join(data))))
                    reply = b"250 Delivered\r\n"
                elif verb == "RSET":
                    sender, recipients = "", []
                    reply = b"250 Reset\r\n"
                elif verb == "QUIT":
                    connection.sendall(b"221 Bye\r\n")
                    return
                else:
                    reply = b"503 Unexpected command\r\n"
                connection.sendall(reply)
        except ssl.SSLError:
            if self.failure != "untrusted":
                raise
        finally:
            if stream is not None:
                stream.close()
            connection.close()


@pytest.fixture(scope="module")
def tls(tmp_path_factory):
    """Throwaway localhost identity; verification stays on and only this test certificate is trusted."""
    directory = tmp_path_factory.mktemp("smtp-tls")
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(minutes=1)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = directory / "cert.pem", directory / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert_path, key_path)
    client = ssl.create_default_context(cafile=str(cert_path))
    return server, client


@pytest.fixture
def smtp(monkeypatch, tls):
    @contextmanager
    def start(*, mode="plain", port=2525, auth=False, failure=""):
        with _Mailbox(tls[0], mode, failure, auth) as mailbox, monkeypatch.context() as patch:
            connect = socket.create_connection

            def loopback(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
                # Keep the production 465/587 branch selection; remap only the TCP destination, never smtplib.
                assert address == ("127.0.0.1", port)
                mailbox.timeouts.append(timeout)
                return connect(mailbox.server_address, timeout, source_address)

            patch.setattr(socket, "create_connection", loopback)
            if failure != "untrusted":
                patch.setattr(ssl, "create_default_context", lambda: tls[1])
            worker = threading.Thread(target=mailbox.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            worker.start()
            cfg = Config(bot_token="test", token_key=b"t" * 32, db_path="unused", web_dist="unused", domain="unorta.example.org",
                         smtp_host="127.0.0.1", smtp_port=port, smtp_user=USER if auth else "", smtp_password=PASSWORD,
                         members_mail_from="Unorta <signin@example.org>", ako_mail_from="Admissions <ako@example.org>")
            try:
                yield mailbox, cfg
            finally:
                mailbox.stop.set()
                mailbox.shutdown()
                worker.join(timeout=5)
                assert not worker.is_alive()
                assert not mailbox.errors
    return start


def _body(message, subject):
    assert message["Subject"] == subject
    body = message.get_body(preferencelist=("plain",))
    assert body.get_content_charset() == "utf-8"
    decoded = body.get_content().replace("\r\n", "\n")
    assert decoded.startswith(GREETING + "\n")
    assert "\ufffd" not in decoded
    return decoded


@pytest.mark.parametrize(("mode", "port", "auth"), [
    ("plain", 2525, False), ("starttls", 2525, False), ("starttls", 587, True), ("ssl", 465, True),
])
def test_member_code_and_ako_mail_arrive(env, smtp, mode, port, auth):
    with smtp(mode=mode, port=port, auth=auth) as (mailbox, cfg):
        cfg = replace(cfg, bot_token=env[1].bot_token, token_key=env[1].token_key, db_path=env[1].db_path,
                      web_dist=env[1].web_dist, admins=frozenset({1}), background=False, seed=False, enable_kbtu_signin=False)
        client = TestClient(app.create(cfg))
        assert client.post("/api/admin/members", headers=tma(1), json={"rows": [["Testov Member", "M-1", "member@example.org"]]}).status_code == 200
        assert client.post("/api/members/code", headers=tma(5), json={"email": "member@example.org"}).status_code == 204
        assert len(mailbox.messages) == 1
        sender, recipients, message = mailbox.messages[0]
        assert (sender, recipients) == ("signin@example.org", ["member@example.org"])
        assert (message["From"], message["To"]) == (cfg.members_mail_from, "member@example.org")
        words = texts.MEMBER_MAIL["ru"]
        body = _body(message, words["subject"].format(site=cfg.domain))
        code = re.search(r"\b\d{6}\b", body).group()
        assert body == words["body"].format(site=cfg.domain, code=code) + "\n"
        assert code not in message["Subject"]
        consent = client.get("/api/me", headers=tma(5)).json()["consentNow"]
        assert client.post("/api/members/confirm", headers=tma(5), json={"code": code, "consentVersion": consent}).status_code == 204

        assert asyncio.run(akosend._email(cfg, None, REMINDER)) is None
        assert len(mailbox.messages) == 2
        sender, recipients, message = mailbox.messages[1]
        assert (sender, recipients) == ("ako@example.org", [REMINDER["to"]])
        assert (message["From"], message["To"]) == (cfg.ako_mail_from, REMINDER["to"])
        words = texts.AKO_MAIL["ru"]
        body = _body(message, words["booked"].format(program="EMBA"))
        assert body == words["body"].format(program="EMBA", when=texts.when(REMINDER["at"], "ru"), teams=REMINDER["teams"],
                                           ics=words["ics"], org=REMINDER["org"]) + "\n"
        attachment, = message.iter_attachments()
        assert attachment.get_filename() == "interview.ics"
        assert attachment.get_payload(decode=True) == REMINDER["ics"].encode()
        assert mailbox.logins == ([(f"\0{USER}\0{PASSWORD}".encode(), True)] * 2 if auth else [])
        assert mailbox.commands.count(("STARTTLS", False)) == (2 if mode == "starttls" else 0)
        assert mailbox.timeouts == [akosend.SMTP_WAIT] * 2


@pytest.mark.parametrize(("failure", "outcome"), [("refuse", "SMTPRecipientsRefused"), ("drop", "retry"), ("stall", "retry")])
def test_email_failure_outcomes(smtp, monkeypatch, caplog, failure, outcome):
    if failure == "stall":
        monkeypatch.setattr(akosend, "SMTP_WAIT", 0.1)
    with smtp(failure=failure) as (mailbox, cfg), caplog.at_level(logging.INFO, logger="kbtu.bot"):
        assert asyncio.run(akosend._email(cfg, None, REMINDER)) == outcome
        assert mailbox.messages == []
        assert mailbox.timeouts == [akosend.SMTP_WAIT]
        assert REMINDER["to"] not in caplog.text
        assert PASSWORD not in caplog.text


@pytest.mark.parametrize(("port", "auth"), [(587, False), (587, True), (2525, True)])
def test_submission_and_credentials_never_fall_back_to_plaintext(smtp, port, auth):
    with smtp(port=port, auth=auth) as (mailbox, cfg):
        assert asyncio.run(akosend._email(cfg, None, REMINDER)) == "SMTPNotSupportedError"
        assert mailbox.logins == mailbox.messages == []
        assert not any(verb in {"AUTH", "MAIL", "RCPT", "DATA"} for verb, _ in mailbox.commands)


@pytest.mark.parametrize(("mode", "port"), [("starttls", 587), ("ssl", 465)])
def test_untrusted_certificate_sends_no_credentials_or_mail(smtp, mode, port):
    with smtp(mode=mode, port=port, auth=True, failure="untrusted") as (mailbox, cfg):
        assert asyncio.run(akosend._email(cfg, None, REMINDER)) == "retry"
        assert mailbox.logins == mailbox.messages == []
