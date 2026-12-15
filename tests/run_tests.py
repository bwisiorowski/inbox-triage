"""Testy E2E przepływów n8n. Każdy przypadek z tests/cases wysyła maila
albo żądanie do webhooka, czeka, aż w email_log pojawi się wpis, i porównuje go z tym,
czego oczekujemy. Wyniki trafiają do tests/results.md."""

import argparse
import email
import email.policy
import imaplib
import json
import re
import secrets
import smtplib
import sys
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
INBOX = "kontakt@halny.test"
SMTP_ADDR = ("localhost", 3025)
IMAP_ADDR = ("localhost", 3143)
WEBHOOK_URL = "http://localhost:5678/webhook/contact"
ROW_TIMEOUT = 60
IMAP_TIMEOUT = 15


def load_env(path):
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def fmt(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def max_log_id(db):
    return db.execute("SELECT coalesce(max(id), 0) AS id FROM email_log").fetchone()["id"]


def wait_for_row(db, token, sender, after_id):
    # pusty temat = brak tokenu, szukamy po nadawcy
    if token:
        query, params = "SELECT * FROM email_log WHERE strpos(subject, %s) > 0 ORDER BY id DESC LIMIT 1", (token,)
    else:
        query, params = "SELECT * FROM email_log WHERE sender = %s AND id > %s ORDER BY id LIMIT 1", (sender, after_id)
    deadline = time.monotonic() + ROW_TIMEOUT
    while time.monotonic() < deadline:
        row = db.execute(query, params).fetchone()
        if row:
            return row
        time.sleep(1)
    return None


def imap_login(address, password):
    imap = imaplib.IMAP4(*IMAP_ADDR)
    imap.login(address, password)
    imap.select("INBOX", readonly=True)
    return imap


def uid_next(address, password):
    imap = imap_login(address, password)
    try:
        _, data = imap.status("INBOX", "(UIDNEXT)")
        return int(re.search(rb"UIDNEXT (\d+)", data[0]).group(1))
    finally:
        imap.logout()


def mail_arrived(address, password, since_uid, token):
    """Sprawdza, czy po since_uid przyszedł mail z tokenem w temacie. Jeśli tokenu
    nie ma, wystarczy jakikolwiek nowy mail od kontakt@halny.test."""
    deadline = time.monotonic() + IMAP_TIMEOUT
    while time.monotonic() < deadline:
        imap = imap_login(address, password)
        try:
            _, data = imap.uid("FETCH", f"{since_uid}:*", "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM)])")
        finally:
            imap.logout()
        for part in data:
            if not isinstance(part, tuple):
                continue
            # Przy zakresie "n:*" IMAP i tak oddaje ostatnią wiadomość, nawet starszą niż since_uid.
            if int(re.search(rb"UID (\d+)", part[0]).group(1)) < since_uid:
                continue
            headers = email.message_from_bytes(part[1], policy=email.policy.default)
            text, needle = (headers["subject"], token) if token else (headers["from"], INBOX)
            if needle in str(text or ""):
                return True
        time.sleep(1)
    return False


def build_mail(msg_spec, subject):
    mail = EmailMessage()
    mail["From"] = msg_spec["from"]
    mail["To"] = INBOX
    mail["Subject"] = subject
    mail["Date"] = formatdate(localtime=True)
    mail["Message-ID"] = make_msgid(domain="klient.test")
    for name, value in msg_spec.get("headers", {}).items():
        mail[name] = value
    mail.set_content(msg_spec.get("body", ""), subtype="html" if msg_spec.get("html_only") else "plain")
    if msg_spec.get("attachment"):
        mail.add_attachment("Zamówienie nr 2024/1187\nKwota: 849,00 zł\n", filename="zamowienie.txt")
    return mail


def post_webhook(msg_spec, token, api_key):
    headers = {"Content-Type": "application/json"}
    key_mode = msg_spec.get("api_key", "valid")
    if key_mode == "valid":
        headers["X-API-Key"] = api_key
    elif key_mode == "invalid":
        headers["X-API-Key"] = "zly-klucz-" + secrets.token_hex(4)
    if "raw" in msg_spec:
        data = msg_spec["raw"].encode("utf-8")
    else:
        payload = dict(msg_spec.get("payload", {}))
        if isinstance(payload.get("subject"), str) and payload["subject"]:
            payload["subject"] += f" [{token}]"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(WEBHOOK_URL, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=ROW_TIMEOUT) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def run_message(channel, msg_spec, token, env, db, classifier=None):
    """Wysyła jedną wiadomość i sprawdza, co n8n z nią zrobił. Zwraca (ok, oczekiwane, otrzymane)."""
    expected = dict(msg_spec["expected"])
    exp_status = expected.pop("status", 200) if channel == "webhook" else None
    ticket_pattern = expected.pop("ticket_id_pattern", None)
    want = [f"{k}={fmt(v)}" for k, v in expected.items()]
    got, ok = [], True

    if channel == "imap":
        sender = msg_spec["from"]
        subject = msg_spec.get("subject", "")
        token = token if subject else None
        subject = f"{subject} [{token}]" if token else subject
    else:
        sender = msg_spec.get("payload", {}).get("from")
        want.insert(0, f"status={exp_status}")
        if ticket_pattern:
            want.append(f"ticket_id ~ {ticket_pattern}")
    if classifier and exp_status in (None, 200):
        want.append(f"classified_by={classifier}")

    mailboxes = []
    if expected.get("replied") is True:
        mailboxes.append(("odpowiedź", sender))
    if expected.get("forwarded_to"):
        mailboxes.append(("przekazanie", expected["forwarded_to"]))
    if exp_status not in (None, 200):
        mailboxes = []
    baselines = {addr: uid_next(addr, env["MAIL_PASSWORD"]) for _, addr in mailboxes}
    after_id = max_log_id(db)

    if channel == "imap":
        with smtplib.SMTP(*SMTP_ADDR, timeout=30) as smtp:
            smtp.send_message(build_mail(msg_spec, subject), from_addr=sender, to_addrs=[INBOX])
    else:
        status, body = post_webhook(msg_spec, token, env["WEBHOOK_API_KEY"])
        got.append(f"status={status}")
        if status != exp_status:
            return False, want, got + [f"odpowiedź: {body[:200].decode('utf-8', 'replace')}"]
        if exp_status != 200:
            return True, want, got
        if ticket_pattern:
            try:
                ticket_id = json.loads(body).get("ticket_id")
            except (ValueError, AttributeError):
                ticket_id = None
            got.append(f"ticket_id={fmt(ticket_id)}")
            ok &= isinstance(ticket_id, str) and re.search(ticket_pattern, ticket_id) is not None

    row = wait_for_row(db, token, sender, after_id)
    if row is None:
        return False, want, got + [f"brak wiersza w email_log po {ROW_TIMEOUT} s"]
    for key, value in expected.items():
        actual = row.get(key, "<brak kolumny>")
        got.append(f"{key}={fmt(actual)}")
        ok &= actual == value
    if classifier:
        got.append(f"classified_by={fmt(row['classified_by'])}")
        ok &= row["classified_by"] == classifier
    for label, addr in mailboxes:
        arrived = mail_arrived(addr, env["MAIL_PASSWORD"], baselines[addr], token)
        want.append(f"{label} w {addr}")
        got.append(f"{label} w {addr}: {'jest' if arrived else 'BRAK'}")
        ok &= arrived
    return ok, want, got


def cell(lines):
    return "<br>".join(lines).replace("|", "\\|")


def main():
    parser = argparse.ArgumentParser(description="Testy E2E przepływów n8n.")
    parser.add_argument("--classifier", choices=["llm", "rules"],
                        help="wymagaj tej wartości classified_by w każdym sprawdzanym wpisie email_log")
    args = parser.parse_args()
    # żeby print nie wywalał się na ą/ł w konsoli bez UTF-8
    sys.stdout.reconfigure(errors="replace")
    env = load_env(ROOT / ".env")
    run_id = "t" + secrets.token_hex(2)
    case_files = sorted((TESTS_DIR / "cases").glob("*.json"))
    rows, passed = [], 0

    with psycopg.connect(host="localhost", port=5433, dbname="halny", user=env["POSTGRES_USER"],
                         password=env["POSTGRES_PASSWORD"], autocommit=True, row_factory=dict_row) as db:
        for number, path in enumerate(case_files, 1):
            case = json.loads(path.read_text(encoding="utf-8"))
            messages = case["messages"]
            senders = [m["from"] if case["channel"] == "imap" else m.get("payload", {}).get("from")
                       for m in messages]
            # stare wpisy tych nadawców blokowałyby odpowiedzi przez limit 24 h
            db.execute("DELETE FROM email_log WHERE sender = ANY(%s)", ([s for s in senders if isinstance(s, str)],))

            case_ok, want, got = True, [], []
            for index, msg_spec in enumerate(messages, 1):
                token = f"{run_id}-{number:02d}" + (f"-{index}" if len(messages) > 1 else "")
                prefix = f"#{index}: " if len(messages) > 1 else ""
                try:
                    ok, w, g = run_message(case["channel"], msg_spec, token, env, db, args.classifier)
                except Exception as error:  # leci dalej, nawet jak jeden przypadek się wysypie
                    ok, w, g = False, [], [f"wyjątek: {type(error).__name__}: {error}"]
                case_ok &= ok
                want.append(prefix + ", ".join(w))
                got.append(prefix + ", ".join(g))

            passed += case_ok
            print(f"[{'OK' if case_ok else 'BŁĄD'}] {path.name}: {case['name']}", flush=True)
            rows.append(f"| {cell([path.stem, case['name']])} | {cell(want)} | {cell(got)} | "
                        f"{'zaliczony' if case_ok else '**niezaliczony**'} |")

    mode = f", klasyfikator: {args.classifier}" if args.classifier else ""
    summary = f"Zaliczone: {passed}/{len(case_files)} (przebieg {run_id}{mode})"
    report = ["# Wyniki testów przepływów n8n", "", summary, "",
              "| Przypadek | Oczekiwano | Otrzymano | Wynik |", "|---|---|---|---|", *rows, ""]
    (TESTS_DIR / "results.md").write_text("\n".join(report), encoding="utf-8")
    print(summary)
    return 0 if passed == len(case_files) else 1


if __name__ == "__main__":
    sys.exit(main())