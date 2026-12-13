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
        codes_left=db.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id = ?", mine).fetchone()[0],
        passkeys=db.execute("SELECT * FROM passkeys WHERE user_id = ? ORDER BY added", mine).fetchall(),
        devices=[{**dict(row), "here": row["token_hash"] == device_hash(session["device"])}
                 for row in db.execute("SELECT * FROM devices WHERE user_id = ? ORDER BY seen DESC", mine)],
        activity=db.execute("SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT 15", mine).fetchall())


# ---- Two-step sign-in ----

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
        codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(8)]
        with get_db() as db:
            db.execute("UPDATE users SET totp = totp_next, totp_next = NULL, totp_step = ? WHERE id = ?", (step, g.user["id"]))
            db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (g.user["id"],))
            db.executemany("INSERT INTO recovery_codes VALUES (?, ?)", [(g.user["id"], hash_code(code)) for code in codes])
        record(g.user["id"], "Turned on two-step sign-in")
        session["codes"] = codes  # shown once, on the next page
        flash("Two-step sign-in is on. Save your recovery codes now.")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/security/codes/off", methods=["POST"])
@login_required
def turn_off_two_step():
    if confirmed():
        with get_db() as db:
            db.execute("UPDATE users SET totp = NULL, totp_next = NULL WHERE id = ?", (g.user["id"],))
            db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (g.user["id"],))
        record(g.user["id"], "Turned off two-step sign-in")
        flash("Two-step sign-in is off.")
    return redirect(url_for("security", _anchor="two-step"))


@app.route("/login/code", methods=["GET", "POST"])
def second_step():
    """The second step, after a correct password, Google sign-in or password reset."""
    waiting = session.get("second")
    row = waiting and get_db().execute("SELECT * FROM users WHERE id = ?", (waiting["id"],)).fetchone()
    if not row or time.time() - waiting["at"] > 600 or fingerprint(row) != waiting["mark"] or not row["totp"]:
        session.pop("second", None)
        return redirect(url_for("login", feature=wanted_feature()))
    error = None
    if request.method == "POST":
        key, code = f"code:{row['id']}", request.form.get("code", "")
        if not allowed(key, 10, 15):
            error = "Too many tries. Wait 15 minutes."
        else:
            with get_db() as db:
                step = matching_step(row["totp"], code, row["totp_step"])
                if step:
                    right = db.execute("UPDATE users SET totp_step = ? WHERE id = ? AND totp_step < ?", (step, row["id"], step)).rowcount
                else:
                    right = db.execute("DELETE FROM recovery_codes WHERE user_id = ? AND hash = ?", (row["id"], hash_code(code))).rowcount
            if right:
                session.pop("second")
                if not step:
                    record(row["id"], "Used a recovery code")
                sign_in_keeping_messages(row["id"])
                return after_sign_in()
            count_attempt(key)
            error = "That code isn't right, or was already used."
    return render_template("code.html", error=error, wanted=wanted_feature()), 400 if error else 200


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
    """Freezing is instant. Unfreezing needs the password."""
    frozen = bool(g.user["frozen"])
    if frozen and not confirmed():
        return redirect(url_for("security"))
    with get_db() as db:
        db.execute("UPDATE users SET frozen = ? WHERE id = ?", (not frozen, g.user["id"]))
        if not frozen:
            db.execute("DELETE FROM devices WHERE user_id = ? AND token_hash != ?", (g.user["id"], device_hash(session["device"])))
    record(g.user["id"], "Unfroze the account" if frozen else "Froze the account")
    flash("Your account is back to normal." if frozen else "Your account is frozen. Every other device is signed out, and nothing can be changed or downloaded.")
    return redirect(url_for("security"))
