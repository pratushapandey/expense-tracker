"""Security: two-step sign-in, passkeys, signed-in devices and account freeze."""

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import struct
import time
from urllib.parse import quote

from flask import abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)
from werkzeug.security import check_password_hash

import mailer
from app import (NO_PASSWORD, after_sign_in, allowed, app, count_attempt, device_hash, fingerprint, login_required, record,
                 sign_in_keeping_messages, wanted_feature)
from database.db import get_db


def code_at(secret, step):
    """The standard six-digit authenticator code (RFC 6238) for one 30-second step."""
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), "sha1").digest()
    place = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[place:place + 4])[0] & 0x7fffffff) % 1_000_000:06d}"


def matching_step(secret, code, after=0):
    """The time step a code belongs to, allowing 30 seconds either way, or None. Used steps don't count again."""
    code = "".join(code.split())
    now = int(time.time()) // 30
    return next((step for step in (now, now - 1, now + 1)
                 if step > after and hmac.compare_digest(code_at(secret, step).encode(), code.encode())), None)


def hash_code(code):
    return hashlib.sha256("".join(code.lower().replace("-", "").split()).encode()).hexdigest()


def confirmed():
    """Check the password again before a sensitive change. People without one type their email instead."""
    key = f"confirm:{g.user['id']}"
    if not allowed(key, 10, 15):
        flash("Too many tries. Wait 15 minutes.", "error")
        return False
    if g.user["password_hash"].startswith(NO_PASSWORD):
        right = request.form.get("confirm", "").strip().lower() == g.user["email"].lower()
    else:
        right = check_password_hash(g.user["password_hash"], request.form.get("confirm", ""))
    if not right:
        count_attempt(key)
        flash("That doesn't match, so nothing changed.", "error")
    return right


@app.route("/security")
@login_required
def security():
    db, mine = get_db(), (g.user["id"],)
    return render_template(
        "security.html", has_password=not g.user["password_hash"].startswith(NO_PASSWORD), codes=session.pop("codes", None),
        link=f"otpauth://totp/Cashlume:{quote(g.user['email'])}?secret={g.user['totp_next']}&issuer=Cashlume" if g.user["totp_next"] else None,
        email_pending=db.execute("SELECT 1 FROM email_codes WHERE user_id = ? AND purpose = 'setup' AND at > ?",
                                 (g.user["id"], int(time.time()) - CODE_MINUTES * 60)).fetchone() and not g.user["two_email"],
        ways=ways(g.user), can_email=can_email(), codes_left=db.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id = ?", mine).fetchone()[0],
        passkeys=db.execute("SELECT * FROM passkeys WHERE user_id = ? ORDER BY added", mine).fetchall(),
        devices=[{**dict(row), "here": row["token_hash"] == device_hash(session["device"])}
                 for row in db.execute("SELECT * FROM devices WHERE user_id = ? ORDER BY seen DESC", mine)],
        activity=db.execute("SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT 15", mine).fetchall())


# ---- Two-step sign-in ----
# After the password, one of: an authenticator app code, an emailed code, or a number tapped on a signed-in device.
# Tapping needs one of the other two as well, because there may be no other device to hand.

CODE_MINUTES, TAP_SECONDS = 10, 120


def email_ready():
    """Are the email settings complete and accepted? Wrong settings must not lock anybody out."""
    config = app.config
    return bool(config["SMTP_HOST"] and (not config["SMTP_USER"] or config["SMTP_PASSWORD"]) and not mailer.refused(config))


def ways(row):
    """This person's second steps. Once the site can send email, everyone without an authenticator app gets an emailed code, unless they turned that off."""
    email = not row["email_off"] and (row["two_email"] or (email_ready() and not row["totp"]))
    return [way for way, on in (("app", row["totp"]), ("email", email), ("tap", row["two_tap"])) if on]


def can_email():
    """In development, emails are printed in the terminal instead."""
    return email_ready() or (not app.config["SMTP_HOST"] and (app.debug or app.testing))


def email_code_hash(owner, purpose, browser, code):
    """Tied to the browser that asked, so a code passed to somebody else is no use to them."""
    text = f"{owner}:{purpose}:{browser}:{''.join(code.split())}"
    return hmac.new(app.config["SECRET_KEY"].encode(), text.encode(), "sha256").hexdigest()


def send_email_code(row, purpose, browser):
    key = f"email-code:{row['id']}"
    if not allowed(key, 5, 15):
        flash("We've sent several codes already. Wait 15 minutes, or use another way.", "error")
        return False
    count_attempt(key)
    code = f"{secrets.randbelow(1_000_000):06d}"
    with get_db() as db:
        db.execute("INSERT OR REPLACE INTO email_codes VALUES (?, ?, ?, ?)",
                   (row["id"], purpose, email_code_hash(row["id"], purpose, browser, code), int(time.time())))
    sent = mailer.send(app, row["email"], "Your Cashlume code",
                f"Hi {row['name']},\n\nYour Cashlume code is {code}. It works once, for {CODE_MINUTES} minutes.\n\n"
                "Never share it. Nobody from Cashlume will ask for it. If you weren't signing in, someone may know your password, "
                f"so change it: {app.config['SITE_URL']}{url_for('forgot_password')}\n\nCashlume\n", wait=True)
    if not sent and app.config["SMTP_HOST"]:  # without settings, development prints it in the terminal instead
        flash("We couldn't send the email just now. Wait a minute, then ask for a new code.", "error")
        return False
    return True


def use_email_code(owner, purpose, browser, code):
    with get_db() as db:
        return db.execute("DELETE FROM email_codes WHERE user_id = ? AND purpose = ? AND hash = ? AND at > ?",
                          (owner, purpose, email_code_hash(owner, purpose, browser, code), int(time.time()) - CODE_MINUTES * 60)).rowcount


def give_recovery_codes():
    """Made with the first second step, and shown once on the next page."""
    db = get_db()
    if db.execute("SELECT 1 FROM recovery_codes WHERE user_id = ?", (g.user["id"],)).fetchone():
        return False
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(8)]
    with db:
        db.executemany("INSERT INTO recovery_codes VALUES (?, ?)", [(g.user["id"], hash_code(code)) for code in codes])
    session["codes"] = codes
    return True


def turned_on(what, message):
    new = give_recovery_codes()
    record(g.user["id"], f"Turned on {what}")
    flash(f"{message} Save your recovery codes now." if new else message)


def turn_off(user, way, chosen=False):
    """chosen: the person asked for it. Without that, as when their email address changes, emailed codes can still start by themselves."""
    with get_db() as db:
        if way == "email" and chosen:
            db.execute("UPDATE users SET email_off = 1 WHERE id = ?", (user["id"],))
        if way == "app":
            db.execute("UPDATE users SET totp = NULL, totp_next = NULL WHERE id = ?", (user["id"],))
        else:
            db.execute(f"UPDATE users SET {'two_email' if way == 'email' else 'two_tap'} = 0 WHERE id = ?", (user["id"],))
        if not set(ways(db.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())) & {"app", "email"}:
            db.execute("UPDATE users SET two_tap = 0 WHERE id = ?", (user["id"],))
            db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user["id"],))


@app.route("/security/codes/start", methods=["POST"])
@login_required
def start_two_step():
    if not g.user["totp"] and confirmed():
        with get_db() as db:
            db.execute("UPDATE users SET totp_next = ? WHERE id = ?", (base64.b32encode(secrets.token_bytes(20)).decode(), g.user["id"]))
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/codes/on", methods=["POST"])
@login_required
def turn_on_two_step():
    step = g.user["totp_next"] and matching_step(g.user["totp_next"], request.form.get("code", ""))
    if not step:
        flash("That code isn't right. Check your phone's clock is set automatically, then try the newest code.", "error")
    else:
        with get_db() as db:
            db.execute("UPDATE users SET totp = totp_next, totp_next = NULL, totp_step = ? WHERE id = ?", (step, g.user["id"]))
        turned_on("authenticator app codes", "Authenticator app codes are on.")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/email/start", methods=["POST"])
@login_required
def start_email_codes():
    """No password is asked for, because the code itself proves the inbox is theirs."""
    if not can_email():
        flash("No code was sent: the mail server refused the address or app password in .env." if app.debug and app.config["SMTP_PASSWORD"]
              else "This site can't send email yet, so email codes aren't available.", "error")
    elif not g.user["two_email"] and send_email_code(g.user, "setup", session["device"]):
        flash("We've emailed you a code. Enter it below.")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/email/on", methods=["POST"])
@login_required
def turn_on_email_codes():
    key = f"code:{g.user['id']}"
    if not allowed(key, 10, 15):
        flash("Too many tries. Wait 15 minutes.", "error")
    elif use_email_code(g.user["id"], "setup", session["device"], request.form.get("code", "")):
        with get_db() as db:
            db.execute("UPDATE users SET two_email = 1, email_off = 0 WHERE id = ?", (g.user["id"],))
        turned_on("email codes", "Email codes are on.")
    else:
        count_attempt(key)
        flash("That code isn't right, or has expired.", "error")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/tap/on", methods=["POST"])
@login_required
def turn_on_tap():
    if not ways(g.user):
        flash("Turn on email codes or an authenticator app first, for when no other device is signed in.", "error")
    elif not g.user["two_tap"] and confirmed():
        with get_db() as db:
            db.execute("UPDATE users SET two_tap = 1 WHERE id = ?", (g.user["id"],))
        turned_on("tap the number", "Tap the number is on.")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/codes/off", methods=["POST"])
@login_required
def turn_off_two_step():
    way = request.form.get("way", "app")
    if way in ways(g.user) and confirmed():
        turn_off(g.user, way, chosen=True)
        record(g.user["id"], "Turned off " + {"app": "authenticator app codes", "email": "email codes", "tap": "tap the number"}[way])
        left = ways(get_db().execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone())
        flash("That step is off. Your other steps still work." if left else "Two-step sign-in is off.")
        if way == "email":  # so they notice if it wasn't them
            mailer.send(app, g.user["email"], "Email codes are off", f"Hi {g.user['name']},\n\nSign-in codes by email were just turned off for your Cashlume account. "
                        f"You can turn them on again here: {app.config['SITE_URL']}{url_for('security')}\n\nIf this wasn't you, reset your password now: {app.config['SITE_URL']}{url_for('forgot_password')}\n\nCashlume\n")
    return redirect(url_for("security", _anchor="two-step"))


def other_device(row, minutes):
    return get_db().execute("SELECT 1 FROM devices WHERE user_id = ? AND seen > ?", (row["id"], int(time.time()) - minutes * 60)).fetchone()


def ways_now(row):
    """Tapping only helps when a device is signed in and allowed to answer."""
    return [way for way in ways(row) if way != "tap" or (other_device(row, 30 * 24 * 60) and not row["frozen"])]


def begin_second_step(row):
    """Start with the easiest step: a tap if another device is in use now, then the app, then email."""
    waiting = {"id": row["id"], "at": int(time.time()), "mark": fingerprint(row), "key": secrets.token_urlsafe(12)}
    can = ways_now(row)
    start_way(row, waiting, "tap" if "tap" in can and other_device(row, 15) else "app" if "app" in can else "email")


def start_way(row, waiting, way):
    if way == "email":
        waiting["sent"] = send_email_code(row, "sign-in", waiting["key"]) or waiting.get("sent", False)
    if way == "tap":
        key = f"tap:{row['id']}"
        if not allowed(key, 5, 15):
            flash("We've asked your other devices several times already. Use another way.", "error")
            way = next(other for other in ways(row) if other != "tap")
            return start_way(row, waiting, way)
        count_attempt(key)
        choices = secrets.SystemRandom().sample(range(10, 100), 3)
        waiting["tap"] = secrets.token_urlsafe(24)
        with get_db() as db:
            db.execute("DELETE FROM sign_in_requests WHERE user_id = ? OR at < ?", (row["id"], int(time.time()) - 3600))
            db.execute("INSERT INTO sign_in_requests (id, user_id, device, number, choices, at) VALUES (?, ?, ?, ?, ?, ?)",
                       (waiting["tap"], row["id"], device_name(), secrets.choice(choices), json.dumps(sorted(choices)), int(time.time())))
    waiting["way"] = way
    session["second"] = waiting


def waiting_person():
    """(the sign-in waiting for its second step in this browser, the person), or (None, None)."""
    waiting = session.get("second")
    row = waiting and get_db().execute("SELECT * FROM users WHERE id = ?", (waiting["id"],)).fetchone()
    if not row or "way" not in waiting or time.time() - waiting["at"] > 900 or fingerprint(row) != waiting["mark"] or not ways(row):
        session.pop("second", None)
        return None, None
    return waiting, row


def tap_request(waiting):
    """This browser's request to the other devices, with its state: waiting, yes, no or late."""
    row = waiting.get("tap") and get_db().execute("SELECT * FROM sign_in_requests WHERE id = ? AND user_id = ?", (waiting["tap"], waiting["id"])).fetchone()
    if not row:
        return None
    late = row["state"] != "no" and time.time() - row["at"] > TAP_SECONDS + 30 * (row["state"] == "yes")
    return {**dict(row), "state": "late" if late else row["state"]}


def wrong_code(row, purpose, browser):
    """Use up the code in the form: from the app, an email or the recovery list. Returns what's wrong, or None."""
    key, code = f"code:{row['id']}", request.form.get("code", "")
    if not allowed(key, 10, 15):
        return "Too many tries. Wait 15 minutes."
    step = row["totp"] and matching_step(row["totp"], code, row["totp_step"])
    with get_db() as db:
        if step:
            right = db.execute("UPDATE users SET totp_step = ? WHERE id = ? AND totp_step < ?", (step, row["id"], step)).rowcount
        else:
            right = "email" in ways(row) and use_email_code(row["id"], purpose, browser, code)
    if not right and not step:
        with get_db() as db:
            right = db.execute("DELETE FROM recovery_codes WHERE user_id = ? AND hash = ?", (row["id"], hash_code(code))).rowcount
        if right:
            record(row["id"], "Used a recovery code")
    if right:
        return None
    count_attempt(key)
    return "That code isn't right, or was already used."


@app.route("/login/code", methods=["GET", "POST"])
def second_step():
    """The second step, after a correct password or password reset."""
    waiting, row = waiting_person()
    if not waiting:
        return redirect(url_for("login", feature=wanted_feature()))
    error = None
    if request.method == "POST" and request.form.get("way") == "tap":
        asked = tap_request(waiting)
        if asked and asked["state"] == "yes":
            with get_db() as db:
                right = db.execute("DELETE FROM sign_in_requests WHERE id = ? AND state = 'yes'", (asked["id"],)).rowcount
            if right:
                return finish_second_step(row)
        error = "Nobody has tapped the right number yet."
    elif request.method == "POST":
        error = wrong_code(row, "sign-in", waiting["key"])
        if not error:
            return finish_second_step(row)
    asked = tap_request(waiting) if waiting["way"] == "tap" else None
    name, _, place = row["email"].partition("@")
    return render_template("code.html", error=error, wanted=wanted_feature(), way=waiting["way"], asked=asked, sent=waiting.get("sent"),
                           others=[way for way in ways_now(row) + ["recovery"] if way != waiting["way"]],
                           hidden_email=f"{name[0]}•••@{place}"), 400 if error else 200


def finish_second_step(row):
    session.pop("second", None)
    with get_db() as db:
        db.execute("DELETE FROM email_codes WHERE user_id = ? AND purpose = 'sign-in'", (row["id"],))
        db.execute("DELETE FROM sign_in_requests WHERE user_id = ?", (row["id"],))
    sign_in_keeping_messages(row["id"])
    return after_sign_in()


@app.route("/login/code/way", methods=["POST"])
def change_way():
    """Try another way, or send the code or the question again."""
    waiting, row = waiting_person()
    way = request.form.get("way")
    if waiting and way in ways_now(row) + ["recovery"]:
        start_way(row, waiting, way)
    return redirect(url_for("second_step", feature=wanted_feature()))


@app.route("/login/code/tapped")
def tap_state():
    """Polled by the browser that is signing in."""
    waiting, _ = waiting_person()
    asked = waiting and tap_request(waiting)
    return jsonify(state=asked["state"] if asked else "late")


@app.route("/sign-in/waiting")
@login_required
def waiting_sign_in():
    """Polled by signed-in devices. The right number is never sent here."""
    row = get_db().execute("SELECT * FROM sign_in_requests WHERE user_id = ? AND state = 'waiting' AND at > ?",
                           (g.user["id"], int(time.time()) - TAP_SECONDS)).fetchone()
    return jsonify({"id": row["id"], "device": row["device"], "choices": json.loads(row["choices"])} if row else {})


@app.route("/sign-in/answer", methods=["POST"])
@login_required
def answer_sign_in():
    db, number = get_db(), request.form.get("number", type=int)
    row = db.execute("SELECT * FROM sign_in_requests WHERE id = ? AND user_id = ? AND state = 'waiting' AND at > ?",
                     (request.form.get("id", ""), g.user["id"], int(time.time()) - TAP_SECONDS)).fetchone()
    if not row:
        return jsonify(message="That sign-in has already ended.")
    right = number == row["number"]
    with db:  # one answer only, so nobody can try all three numbers
        changed = db.execute("UPDATE sign_in_requests SET state = ? WHERE id = ? AND state = 'waiting'", ("yes" if right else "no", row["id"])).rowcount
    if not changed:
        return jsonify(message="That sign-in has already ended.")
    record(g.user["id"], f"{'Approved' if right else 'Blocked'} a sign-in on {row['device']}")
    return jsonify(message="Approved. You can go back to your other device." if right
                   else "That wasn't the number, so we blocked the sign-in. Try again from the other device." if number
                   else "Blocked. Whoever tried knows your password, so change it now.")


# ---- Passkeys: fingerprint, face or device PIN ----

def site():
    """(name, origin) that passkeys belong to. Browsers don't allow them on bare IP addresses."""
    host = request.host.rsplit(":", 1)[0]
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return host, request.host_url.rstrip("/")
    abort(400, "Passkeys need a web address, not an IP number. On this computer, open http://localhost:5001 instead.")


def new_challenge():
    challenge = secrets.token_bytes(32)
    session["challenge"] = [bytes_to_base64url(challenge), int(time.time())]
    return challenge


def used_challenge():
    text, at = session.pop("challenge", ["", 0])
    return base64url_to_bytes(text) if time.time() - at < 300 else None


@app.route("/security/passkey/options", methods=["POST"])
@login_required
def passkey_options():
    if not confirmed():
        session.pop("_flashes", None)
        return jsonify(error="That password doesn't match." if not g.user["password_hash"].startswith(NO_PASSWORD) else "That email doesn't match."), 400
    have = get_db().execute("SELECT id FROM passkeys WHERE user_id = ?", (g.user["id"],)).fetchall()
    return options_to_json(generate_registration_options(
        rp_id=site()[0], rp_name="Cashlume", user_name=g.user["email"], user_display_name=g.user["name"],
        user_id=hashlib.sha256(f"cashlume:{g.user['id']}".encode()).digest(), challenge=new_challenge(),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(row["id"])) for row in have],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
    )), 200, {"Content-Type": "application/json"}


@app.route("/security/passkey/add", methods=["POST"])
@login_required
def add_passkey():
    name, origin = site()
    challenge = used_challenge()
    try:
        result = verify_registration_response(credential=request.form.get("credential", ""), expected_challenge=challenge or b"",
                                              expected_rp_id=name, expected_origin=origin, require_user_verification=True)
    except (WebAuthnException, ValueError, TypeError, KeyError):
        result = None
    if not challenge or not result:
        return jsonify(error="That didn't work. Please try again."), 400
    with get_db() as db:
        db.execute("INSERT INTO passkeys (id, user_id, public_key, uses, name, added) VALUES (?, ?, ?, ?, ?, ?)",
                   (bytes_to_base64url(result.credential_id), g.user["id"], result.credential_public_key, result.sign_count,
                    device_name(), int(time.time())))
    record(g.user["id"], "Added a passkey")
    flash("Passkey added. Next time, choose Use a passkey to sign in.")
    return jsonify(next=url_for("security", _anchor="passkeys"))


@app.route("/security/passkey/delete", methods=["POST"])
@login_required
def delete_passkey():
    if confirmed():
        with get_db() as db:
            if db.execute("DELETE FROM passkeys WHERE id = ? AND user_id = ?", (request.form.get("id", ""), g.user["id"])).rowcount:
                flash("Passkey removed from Cashlume. You can also delete it in your device's password settings.")
        record(g.user["id"], "Removed a passkey")
    return redirect(url_for("security", _anchor="passkeys"))


@app.route("/login/passkey/options", methods=["POST"])
def passkey_login_options():
    return options_to_json(generate_authentication_options(
        rp_id=site()[0], challenge=new_challenge(), user_verification=UserVerificationRequirement.REQUIRED,
    )), 200, {"Content-Type": "application/json"}


@app.route("/login/passkey", methods=["POST"])
def passkey_login():
    """A passkey is something you have plus your finger, face or PIN, so no second step is asked for."""
    name, origin = site()
    challenge = used_challenge()
    try:
        credential = json.loads(request.form.get("credential", ""))
        row = get_db().execute("SELECT * FROM passkeys WHERE id = ?", (str(credential["id"]),)).fetchone()
        result = verify_authentication_response(
            credential=credential, expected_challenge=challenge or b"", expected_rp_id=name, expected_origin=origin,
            credential_public_key=row["public_key"], credential_current_sign_count=row["uses"], require_user_verification=True)
    except (WebAuthnException, ValueError, TypeError, KeyError):
        result = None
    if not challenge or not result:
        return jsonify(error="That passkey isn't connected to a Cashlume account."), 400
    with get_db() as db:
        db.execute("UPDATE passkeys SET uses = ? WHERE id = ?", (result.new_sign_count, row["id"]))
    sign_in_keeping_messages(row["user_id"])
    return jsonify(next=after_sign_in().location)


# ---- Devices and freeze ----

def device_name():
    from app import device_label
    return device_label(request.user_agent.string)


@app.route("/security/device", methods=["POST"])
@login_required
def sign_out_device():
    here, chosen = device_hash(session["device"]), request.form.get("id", type=int)
    with get_db() as db:
        if chosen:
            db.execute("DELETE FROM devices WHERE id = ? AND user_id = ? AND token_hash != ?", (chosen, g.user["id"], here))
        else:
            db.execute("DELETE FROM devices WHERE user_id = ? AND token_hash != ?", (g.user["id"], here))
    record(g.user["id"], "Signed out a device" if chosen else "Signed out every other device")
    flash("Done. They'll need to sign in again.")
    return redirect(url_for("security", _anchor="devices"))


@app.route("/security/freeze", methods=["POST"])
@login_required
def freeze():
    """Freezing and unfreezing both need the password, then a code if two-step sign-in is on."""
    if not confirmed():
        return redirect(url_for("security"))
    if not ways(g.user):
        return switch_freeze()
    # The page says which way it was going, so a second tab can't turn a freeze into an unfreeze.
    session["freeze"] = {"at": int(time.time()), "to": not g.user["frozen"]}
    if "email" in ways(g.user):
        send_email_code(g.user, "freeze", session["device"])
    return redirect(url_for("freeze_code"))


@app.route("/security/freeze/code", methods=["GET", "POST"])
@login_required
def freeze_code():
    asked = session.get("freeze")
    if not asked or time.time() - asked["at"] > 900 or asked["to"] == bool(g.user["frozen"]):
        session.pop("freeze", None)
        return redirect(url_for("security"))
    error = None
    if request.method == "POST" and request.form.get("again"):
        if "email" in ways(g.user) and send_email_code(g.user, "freeze", session["device"]):
            flash("We've emailed you a new code.")
        return redirect(url_for("freeze_code"))
    if request.method == "POST":
        error = wrong_code(g.user, "freeze", session["device"])
        if not error:
            session.pop("freeze")
            return switch_freeze()
    return render_template("freeze_code.html", error=error, ways=ways(g.user)), 400 if error else 200


def switch_freeze():
    frozen = bool(g.user["frozen"])
    with get_db() as db:
        db.execute("UPDATE users SET frozen = ? WHERE id = ?", (not frozen, g.user["id"]))
        if not frozen:
            db.execute("DELETE FROM devices WHERE user_id = ? AND token_hash != ?", (g.user["id"], device_hash(session["device"])))
    record(g.user["id"], "Unfroze the account" if frozen else "Froze the account")
    flash("Your account is back to normal." if frozen else "Your account is frozen. Every other device is signed out, and nothing can be changed or downloaded.")
    return redirect(url_for("security"))
