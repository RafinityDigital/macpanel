"""Keys in .env that let an app send email, charge customers, reach cloud storage, or message people. The copy of a site must not carry them.

Only names leave this module, never a value. The list of services is GROUPS; everything that copies a site uses this one.
"""

import re
from typing import NamedTuple

# Per group: names that belong to one service, where everything goes except ordinary settings (IPAYMU_VA, TWILIO_SID); and words that are used for other
# things too, where only an account, a key or an address goes (WHATSAPP_NUMBER on the contact page and BCA_ACCOUNT on the invoice stay).
GROUPS = {
    "mail": (
        "MAILGUN SENDGRID POSTMARK MAILTRAP MAILCHIMP MANDRILL SPARKPOST SENDINBLUE BREVO MAILJET MAILERSEND MAILERLITE MAILKETING KIRIMEMAIL KIRIM_EMAIL",
        "MAIL MAILER SMTP EMAIL IMAP RESEND SES",
    ),
    "payment": (
        "MIDTRANS VERITRANS XENDIT DOKU TRIPAY IPAYMU DUITKU FASPAY FINPAY NICEPAY ESPAY WINPAY PAYLABS KREDIVO AKULAKU SHOPEEPAY GOPAY LINKAJA MOOTA DIGIFLAZZ OYID"
        " STRIPE PAYPAL BRAINTREE ADYEN RAZORPAY PADDLE LEMONSQUEEZY LEMON_SQUEEZY MOLLIE KLARNA PAYSTACK FLUTTERWAVE OMISE PAYMONGO BILLPLZ",
        "PAYMENT PAYMENTS PAY BILLING CHECKOUT SQUARE QRIS SNAP DANA OVO BCA BNI BRI MANDIRI",
    ),
    "storage": (
        "AWS S3 SQS MINIO WASABI BACKBLAZE B2 R2 SPACES GCS GOOGLE_CLOUD GOOGLE_DRIVE GOOGLE_APPLICATION AZURE_STORAGE CLOUDINARY IMAGEKIT UPLOADCARE DROPBOX BUNNY BUNNYCDN OSS ALIYUN",
        "STORAGE BUCKET FTP SFTP WEBDAV",
    ),
    "message": (
        "TWILIO VONAGE NEXMO MESSAGEBIRD PLIVO INFOBIP CLICKSEND FONNTE WABLAS WATZAP WOOWA WHACENTER QONTAK STARSENDER RUANGWA ZENZIVA NUSASMS RAJASMS ONESIGNAL PUSHER ABLY FCM VAPID APNS APN",
        "SMS WA WHATSAPP TELEGRAM SLACK DISCORD LINE FIREBASE PUSH WEBPUSH",
    ),
}

# A live key under a name that says nothing (SERVER_KEY in most Midtrans examples) is recognized by its form.
FORMS = {
    "mail": r"SG\.[\w-]{16,}|key-[0-9a-f]{32}$",
    "payment": r"(?:sk|rk|pk)_(?:live|test)_|whsec_|xnd_(?:public_)?(?:production|development)_|(?:SB-)?Mid-(?:server|client)-",
    "storage": r"(?:AKIA|ASIA)[0-9A-Z]{16}$",
    "message": r"xox[abprs]-|\d{8,10}:[\w-]{35}$|https://(?:hooks\.slack\.com|discord(?:app)?\.com/api/webhooks)/",
}

# Settings that choose how email leaves, and the choice that keeps it here.
SENDERS = {"MAIL_MAILER": "log", "MAIL_DRIVER": "log", "MAILER_DSN": "null://null", "MAILER_URL": "null://localhost"}
QUIET = re.compile(r"log$|array$|null\b", re.IGNORECASE)
HERE = re.compile(r"127(?:\.\d{1,3}){3}$|localhost$|::1$|mailpit$|mailhog$")  # the last two: the names in the .env of Laravel Sail


def _any(words):
    return re.compile(rf"(?:^|_)(?:{'|'.join(words.split())})(?=[_\d]|$)")


OWNED = {g: _any(own) for g, (own, _) in GROUPS.items()}
COMMON = {g: _any(shared) for g, (_, shared) in GROUPS.items()}
FORM = {g: re.compile(rx) for g, rx in FORMS.items()}

STRONG = re.compile(r"(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PASSPHRASE|CREDENTIAL)S?(?=[_\d]|$)|(?:^|_)(?:PASS|PWD|PIN|SID|DSN|WEBHOOK|PRIVATE)(?=[_\d]|$)")
ACCESS = re.compile(r"(?:^|_)(?:USER|USERNAME|LOGIN|CERT|CERTIFICATE|URL|URI|HOST|SERVER|ENDPOINT|API|BUCKET)(?=[_\d]|$)")
ADDRESS = re.compile(r"_(?:URL|URI|HOST|ENDPOINT|SERVER)$")
SETTING = re.compile(
    r"_(?:REGION|PORT|SCHEME|PROTOCOL|ENCRYPTION|FROM|SENDER|FROM_NAME|FROM_ADDRESS|SENDER_NAME|CURRENCY|LOCALE|LANG|LANGUAGE|VERSION|ENV|ENVIRONMENT|MODE|DEBUG|ENABLED?|ACTIVE"
    r"|SANDBOX|PRODUCTION|DRIVER|DISK|QUEUE|CHANNEL|CLUSTER|DIR|DIRECTORY|FOLDER|LEVEL|SUBJECT|FEE|TAX|RATE)$"
)
DETAIL = re.compile(r"_(?:EXPIR\w*|TTL|LIFETIME|LENGTH|MIN|MAX|LIMIT|TOLERANCE|TIMEOUT|ALGO\w*|TYPE|PREFIX|DAYS|HOURS|MINUTES|SECONDS)$")  # about a key, not the key

# The app's own secrets: without them it cannot read what it encrypted, and every login ends.
OWN = re.compile(r"APP_(?:KEYS?|SECRET|PREVIOUS_KEYS)|SECRET_KEY(?:_BASE)?|(?:SECURE_)?AUTH_(?:KEY|SALT|SECRET)|(?:LOGGED_IN|NONCE)_(?:KEY|SALT)|WP_CACHE_KEY_SALT")
OWN_WORD = re.compile(r"(?:^|_)(?:JWT|PASSPORT|REVERB|SESSION|COOKIE|CSRF|NEXTAUTH|HASHIDS?|PEPPER|CIPHERSWEET|ENCRYPT\w*)(?:_|$)")
DB = re.compile(r"(?:DB|DATABASE|REDIS)(?:_|$)|WP_REDIS_")  # pointed to the copy by whoever copies the database
OTHER_DB = re.compile(r"_(?:DB|DATABASE|REDIS)(?:_|$)")

PLAIN = re.compile(r"(?:true|false|on|off|yes|no|null|none|\((?:true|false|null|empty)\))?$", re.IGNORECASE)
CONTACT = re.compile(r"https?://(?:wa\.me|(?:api|chat)\.whatsapp\.com|t\.me|line\.me|m\.me|discord\.gg)/")
LOGIN = re.compile(r"[a-z][a-z0-9+.-]*://[^/\s@]*:[^/\s@]+@", re.IGNORECASE)
REF = re.compile(r"\$\{?(\w+)\}?$")

ENTRY = re.compile(r"^(\ufeff?[ \t]*(?:export[ \t]+)?)([A-Za-z_][A-Za-z0-9_.]*)[ \t]*=[ \t]*", re.MULTILINE)
NEXT = re.compile(r"^[ \t]*(?:export[ \t]+)?[A-Z][A-Z0-9_]*[ \t]*=(?![=\s])", re.MULTILINE)
SAYABLE = re.compile(r"[A-Z][A-Z0-9_]{0,79}|[a-z][a-z0-9_]{0,79}|[a-z]\w{0,39}(?:\.\w{1,40}){1,3}")  # a line of a pasted key ("MIIEv...=") is not a name


class Emptied(NamedTuple):
    text: str
    gone: list  # names of keys that are empty now
    muted: list  # names of settings that now keep email here
    left: list  # names that look secret, but of which it is unknown what they are for


def words(name):
    """The name in capitals with `_` between the words: email.SMTPPass becomes EMAIL_SMTP_PASS."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).replace(".", "_").upper()


def _address(group, n, value):
    """An address that opens nothing by itself. A WhatsApp or SMS gateway in the own network often asks for no key at all, so there the address goes too."""
    if STRONG.search(n):
        return False
    if group == "message" or "@" in value or "?" in value:
        return bool(CONTACT.match(value))
    return value.startswith(("http://", "https://")) or (group != "mail" and bool(ADDRESS.search(n)))


def _ordinary(group, n, value):
    if PLAIN.match(value) or _address(group, n, value):
        return True
    if DETAIL.search(n):
        return len(value) <= 12
    return not STRONG.search(n) and bool(SETTING.search(n) or re.fullmatch(r"\d{1,5}", value))


def kind(name, value):
    """What a key is for: a group of GROUPS, "secret" when it looks like a secret of an unknown kind, or "" for the app's own secrets, the database, and
    ordinary settings."""
    n = words(name)
    if PLAIN.match(value) or DB.match(n):
        return ""
    form = next((g for g, rx in FORM.items() if rx.match(value)), "")
    if form or OWN.fullmatch(n):
        return form
    secret = "secret" if (STRONG.search(n) and not (DETAIL.search(n) and len(value) <= 12)) or LOGIN.match(value) or "-----BEGIN" in value else ""
    if OTHER_DB.search(n):
        return secret
    for g, rx in OWNED.items():
        if rx.search(n):
            return "" if _ordinary(g, n, value) else g
    for g, rx in COMMON.items():
        if rx.search(n) and (STRONG.search(n) or ACCESS.search(n) or "://" in value) and not _ordinary(g, n, value):
            return secret if "ENCRYPT" in n else g  # EMAIL_ENCRYPTION_KEY may be what the addresses in the database are encrypted with
    return "" if OWN_WORD.search(n) else secret


# ---------------------------------------------------------------- the text of an .env file


def _end(text, at):
    """Where the value that starts at `at` ends. A value in quotes, and a key in PEM form, can go on for several lines."""
    stop = text.find("\n", at)
    stop = len(text) if stop < 0 else stop
    q = text[at : at + 1]
    if q in ("'", '"', "`"):
        m = re.compile(rf"(?:\\.|[^\\{q}])*{q}", re.DOTALL).match(text, at + 1)
    else:
        m = re.compile(r"-----BEGIN.*?-----END[^\n]*", re.DOTALL).match(text, at)
    if m and m.end() > stop and not NEXT.search(text, stop + 1, m.end()):  # a quote that was never closed must not swallow the keys below it
        stop = text.find("\n", m.end())
        stop = len(text) if stop < 0 else stop
    return stop


def _value(raw):
    if raw[:1] in ("'", '"', "`"):
        return raw[1:].split(raw[0], 1)[0]
    return re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].strip()


def entries(text):
    """[(name, value, start of the value, its end)] of every active line, also of a name that occurs twice."""
    out = []
    for m in ENTRY.finditer(text):
        end = _end(text, m.end())
        out.append((m.group(2), _value(text[m.end() : end]), m.end(), end))
    return out


def _here(value):
    """Whether a mail server, as a name or as an address, is on this Mac."""
    m = re.match(r"[a-z][a-z0-9+.-]*://(?:[^/@]*@)?(\[[^\]]+\]|[^/:?#]*)", value, re.IGNORECASE)
    return HERE.match((m.group(1) if m else re.sub(r"^([^:]+):\d+$", r"\1", value)).strip("[]").lower()) is not None


def _servers(rows):
    """{prefix: whether the mail server is on this Mac}: MAIL_ for MAIL_HOST=127.0.0.1. Email that goes to Mailpit reaches nobody."""
    out = {}
    for name, value, *_ in rows:
        n = words(name)
        if value and COMMON["mail"].search(n) and (m := re.fullmatch(r"(.+_)(?:HOST|SERVER|URL|URI|DSN)", n)):
            out[m.group(1)] = out.get(m.group(1), True) and _here(value)
    return out


def _stays(name, value, servers):
    """Whether this mail setting belongs to a server on this Mac."""
    n = words(name)
    if re.search(r"_(?:URL|URI|DSN)$", n):
        return _here(value)
    prefix = max((p for p in servers if n.startswith(p)), key=len, default="")
    return servers.get(prefix, False) and re.fullmatch(r"(?:HOST_)?(?:HOST|SERVER|USER|USERNAME|USER_NAME|LOGIN|PASS|PASSWORD)", n[len(prefix) :]) is not None


def _quiet(name, value, servers):
    """Whether this choice of how email leaves already keeps it here."""
    if QUIET.match(value):
        return True
    return _here(value) if name in ("MAILER_DSN", "MAILER_URL") else value.lower() == "smtp" and servers.get("MAIL_", False)


def outside(name, value, local=()):
    """Whether the value is the address of something on another machine: https://api.contoh.com, or an address with a login in it. local: ends of host names that
    belong to this Mac. A link that people click, such as one to WhatsApp, opens nothing by itself."""
    m = re.match(r"[a-z][a-z0-9+.-]*://(?:[^/@]*@)?(\[[^\]]+\]|[^/:?#]*)", value, re.IGNORECASE)
    host = (m.group(1) if m else value if ADDRESS.search(words(name)) else "").strip("[]").lower()
    return "." in host and " " not in host and not HERE.match(host) and not host.endswith(tuple(local)) and not CONTACT.match(value)


def empty(text, laravel=False, strict=False, local=()):
    """Empty the keys of outside services in the text of an .env file, and make sure that email stays here. strict: also every secret of an unknown kind and the
    address of every other machine, for a copy that is only there to try something."""
    rows = entries(text)
    servers, named = _servers(rows), {name: value for name, value, *_ in rows}
    out, at, gone, muted, left, mail = [], 0, [], [], [], False

    def hollow(ref):
        """`${PUSHER_APP_KEY}` follows a key that is empty, or will be."""
        return ref is not None and ref[1] in named and (PLAIN.match(named[ref[1]]) is not None or kind(ref[1], named[ref[1]]) in GROUPS)

    for name, value, start, end in rows:
        if start < at:  # inside a value of several lines that is gone already
            continue
        ref, group = REF.match(value), kind(name, value)
        if strict and not ref and (group == "secret" or (not group and not DB.match(words(name)) and not OWN.fullmatch(words(name)) and outside(name, value, local))):
            out.append(text[at:start])
            at = end
            if SAYABLE.fullmatch(name):
                gone.append(name)
            continue
        if name in SENDERS:
            if not value or _quiet(name, value, servers):
                continue
            new, said = SENDERS[name], muted
        elif group in GROUPS:
            if hollow(ref) or (group == "mail" and _stays(name, value, servers)):
                continue
            new, said, mail = "", gone, mail or group == "mail"
        else:
            if group and not ref and SAYABLE.fullmatch(name):
                left.append(name)
            continue
        out.append(text[at:start] + new)
        at = end
        said.append(name)
    new = "".join([*out, text[at:]])
    if laravel and mail and not (named.get("MAIL_MAILER") or named.get("MAIL_DRIVER")):
        new = new.rstrip("\n") + "\nMAIL_MAILER=log\n"  # older versions of Laravel send through SMTP when nothing is chosen
        muted.append("MAIL_MAILER")
    return Emptied(new, *(list(dict.fromkeys(x)) for x in (gone, muted, left)))
