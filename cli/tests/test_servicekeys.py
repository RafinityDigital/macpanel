"""Which keys of an .env file the copy of a site loses (servicekeys.py), on the text alone. That the copy really uses it is in test_installer_matrix.py."""

import pytest
from labcli import servicekeys as K


def after(text, laravel=False):
    r = K.empty(text, laravel)
    return {n: v for n, v, *_ in K.entries(r.text)}, r


SERVICES = """
MAIL_HOST=smtp.contoh.example
MAIL_USERNAME=toko@contoh.example
MAIL_PASSWORD=x
MAILGUN_SECRET=x
RESEND_API_KEY=x
SMTP_URL=smtps://u:p@smtp.contoh.example
email.SMTPPass = x
MIDTRANS_SERVER_KEY=x
MIDTRANS_CLIENT_KEY=x
XENDIT_SECRET_KEY=x
XENDIT_CALLBACK_TOKEN=x
DOKU_CLIENT_ID=x
DOKU_SECRET_KEY=x
TRIPAY_API_KEY=x
TRIPAY_PRIVATE_KEY=x
TRIPAY_MERCHANT_CODE=x
IPAYMU_VA=1179000899123456
IPAYMU_API_KEY=x
DUITKU_API_KEY=x
DUITKU_MERCHANT_KEY=x
STRIPE_KEY=x
STRIPE_SECRET=x
STRIPE_WEBHOOK_SECRET=x
STRIPE_KEY_PRODUCTION=x
PAYPAL_LIVE_CLIENT_SECRET=x
PAYMENT_API_KEY=x
AWS_ACCESS_KEY_ID=x
AWS_SECRET_ACCESS_KEY=x
AWS_BUCKET=toko-foto
CLOUDINARY_URL=cloudinary://a:b@toko
GOOGLE_APPLICATION_CREDENTIALS=/kunci.json
SFTP_PASSWORD=x
FONNTE_TOKEN=x
WABLAS_TOKEN=x
WA_GATEWAY_URL=http://192.0.2.7:3000/kirim
ZENZIVA_USERKEY=x
TWILIO_AUTH_TOKEN=x
TWILIO_SID=x
WHATSAPP_TOKEN=x
FCM_SERVER_KEY=x
ONESIGNAL_REST_API_KEY=x
PUSHER_APP_SECRET=x
VAPID_PRIVATE_KEY=x
TELEGRAM_BOT_TOKEN=x
LOG_SLACK_WEBHOOK_URL=https://hooks.slack.com/services/x
PROD_XENDIT_KEY=x
VITE_STRIPE_KEY=x
""".strip()

STAYS = """
APP_NAME=Toko
APP_ENV=production
APP_KEY=base64:YWJj
APP_PREVIOUS_KEYS=base64:YWJk
APP_SECRET=x
APP_URL=https://toko.lab
SECRET_KEY=x
JWT_SECRET=x
NEXTAUTH_SECRET=x
PASSPORT_PRIVATE_KEY=x
REVERB_APP_KEY=x
SESSION_DRIVER=database
encryption.key = x
DB_DATABASE=toko
DB_PASSWORD=x
DB_DOKU_PASSWORD=x
MAIL_DB_HOST=db.contoh.example
DATABASE_URL=mysql://toko:x@127.0.0.1/toko
REDIS_PASSWORD=x
QUEUE_CONNECTION=database
FILESYSTEM_DISK=s3
MAIL_FROM_ADDRESS=halo@contoh.example
MAIL_FROM_NAME="${APP_NAME}"
MAIL_PORT=587
MAIL_ENCRYPTION=tls
MIDTRANS_IS_PRODUCTION=true
STRIPE_WEBHOOK_TOLERANCE=300
XENDIT_FEE=4000
PAYMENT_GATEWAY=midtrans
AWS_DEFAULT_REGION=ap-southeast-1
AWS_USE_PATH_STYLE_ENDPOINT=false
AWS_URL=https://foto.contoh.example
WHATSAPP_NUMBER=6281200000000
WHATSAPP_URL=https://wa.me/6281200000000
BCA_ACCOUNT=1234567890
SMS_TOKEN_EXPIRE=5
B2B_MODE=1
GUDANG_NOMOR=7
""".strip()


@pytest.mark.parametrize("line", SERVICES.splitlines(), ids=lambda x: x.split("=")[0].strip())
def test_a_key_of_an_outside_service_is_emptied_and_named(line):
    name = line.split("=")[0].strip()
    env, r = after(f"APP_NAME=Toko\n{line}\nLAIN=1\n")
    assert env == {"APP_NAME": "Toko", name: "", "LAIN": "1"} and r.gone == [name] and not r.left


@pytest.mark.parametrize("line", STAYS.splitlines(), ids=lambda x: x.split("=")[0].strip())
def test_the_apps_own_secrets_the_database_and_ordinary_values_do_not_change(line):
    r = K.empty(line + "\n")
    assert r == (line + "\n", [], [], [])


@pytest.mark.parametrize(
    "line",
    [
        "GOOGLE_CLIENT_SECRET=x",
        "RAJAONGKIR_API_KEY=x",
        "ADMIN_PASSWORD=x",
        "SENTRY_DSN=x",
        "ERP_URL=https://a:b@erp.contoh.example",
        "EMAIL_ENCRYPTION_KEY=x",
        "LOG_DB_PASSWORD=x",
        "PAYMENT_DB_PASSWORD=x",
        "GITHUB_TOKEN=x",
    ],
)
def test_a_secret_of_an_unknown_kind_stays_and_is_named(line):
    r = K.empty(line + "\n")
    assert r == (line + "\n", [], [], [line.split("=")[0]])


@pytest.mark.parametrize("value", ["sk_live_abc", "whsec_abc", "Mid-server-abc", "SB-Mid-client-abc", "xnd_production_abc", "AKIA" + "A" * 16, "xoxb-1"])
def test_a_live_key_under_a_name_that_says_nothing_is_recognized(value):
    for name in ("SERVER_KEY", "SECRET_KEY"):
        assert K.empty(f"{name}={value}\n").gone == [name]


def test_a_default_laravel_example_does_not_change_at_all():
    text = (
        "APP_NAME=Laravel\nAPP_KEY=\nDB_CONNECTION=sqlite\nREDIS_PASSWORD=null\nMAIL_MAILER=log\nMAIL_SCHEME=null\nMAIL_HOST=127.0.0.1\nMAIL_PORT=2525\nMAIL_USERNAME=null\n"
        'MAIL_PASSWORD=null\nMAIL_FROM_ADDRESS="hello@example.com"\nAWS_ACCESS_KEY_ID=\nAWS_SECRET_ACCESS_KEY=\nAWS_DEFAULT_REGION=us-east-1\nAWS_BUCKET=\nPUSHER_APP_KEY=\n'
        'VITE_PUSHER_APP_KEY="${PUSHER_APP_KEY}"\n'
    )
    assert K.empty(text, laravel=True) == (text, [], [], [])


# ---------------------------------------------------------------- email


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "mailpit", "LOCALHOST", '"127.0.0.1"', "127.0.0.1:1025", "::1"])
def test_email_that_already_stays_on_this_mac_is_left_alone(host):
    text = f"MAIL_MAILER=smtp\nMAIL_HOST={host}\nMAIL_PORT=1025\nMAIL_USERNAME=mailpit\nMAIL_PASSWORD=rahasia\n"
    assert K.empty(text, laravel=True) == (text, [], [], [])


@pytest.mark.parametrize("host", ["localhost.contoh.example", "127.0.0.1.contoh.example", "smtp.contoh.example", "mailpit.contoh.example", "${MAIL_SERVER}", ""])
def test_a_server_elsewhere_is_never_taken_for_this_mac(host):
    env, r = after(f"MAIL_MAILER=smtp\nMAIL_HOST={host}\nMAIL_PASSWORD=rahasia\n", laravel=True)
    assert env == {"MAIL_MAILER": "log", "MAIL_HOST": "", "MAIL_PASSWORD": ""} and r.muted == ["MAIL_MAILER"]


@pytest.mark.parametrize("mailer", ["ses", "mailgun", "postmark", "sendmail", "failover", "${MAILER}"])
def test_a_mailer_that_does_not_use_the_local_server_is_turned_to_the_log(mailer):
    """MAIL_HOST=127.0.0.1 is the default of Laravel and says nothing about a mailer that never reads it."""
    env, r = after(f"MAIL_MAILER={mailer}\nMAIL_HOST=127.0.0.1\n", laravel=True)
    assert env == {"MAIL_MAILER": "log", "MAIL_HOST": "127.0.0.1"} and r.muted == ["MAIL_MAILER"]


def test_a_second_mail_server_is_judged_by_its_own_address():
    env, _ = after("MAIL_MAILER=smtp\nMAIL_HOST=127.0.0.1\nMAIL_PASSWORD=a\nMAIL_PROMO_HOST=smtp.contoh.example\nMAIL_PROMO_PASSWORD=b\nMAIL_URL=smtp://localhost:1025\n", laravel=True)
    assert env == {"MAIL_MAILER": "smtp", "MAIL_HOST": "127.0.0.1", "MAIL_PASSWORD": "a", "MAIL_PROMO_HOST": "", "MAIL_PROMO_PASSWORD": "", "MAIL_URL": "smtp://localhost:1025"}


def test_laravel_without_a_chosen_mailer_gets_one_that_does_not_send():
    env, r = after("APP_NAME=Toko\nMAIL_HOST=smtp.contoh.example\nMAIL_PASSWORD=x", laravel=True)
    assert env["MAIL_MAILER"] == "log" and r.muted == ["MAIL_MAILER"]
    assert "MAIL_MAILER" not in after("MAIL_HOST=smtp.contoh.example\n")[0], "it means nothing to another framework"
    assert "MAIL_MAILER" not in after("STRIPE_KEY=x\n", laravel=True)[0]


@pytest.mark.parametrize(
    ("line", "want"),
    [
        ("MAIL_DRIVER=smtp", "log"),
        ("MAILER_DSN=smtp://u:p@smtp.contoh.example:587", "null://null"),
        ("MAILER_DSN=sendmail://default", "null://null"),
        ("MAILER_URL=gmail://u:p@localhost.contoh.example", "null://localhost"),
    ],
)
def test_other_frameworks_get_their_own_way_not_to_send(line, want):
    env, r = after(line + "\n")
    assert list(env.values()) == [want] and r.muted == [line.split("=")[0]]


@pytest.mark.parametrize("line", ["MAILER_DSN=null://null", "MAILER_DSN=smtp://localhost:1025", "MAILER_DSN=smtp://a:b@127.0.0.1:1025", "MAIL_MAILER=array", "MAIL_MAILER=log"])
def test_a_choice_that_sends_nothing_stays(line):
    assert K.empty(line + "\n", laravel=True).text == line + "\n"


# ---------------------------------------------------------------- the ways to write a line

PEM = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\nQUJD=\n-----END PRIVATE KEY-----"


@pytest.mark.parametrize(
    "line",
    [
        "STRIPE_SECRET = rhs",
        "export STRIPE_SECRET=rhs",
        "  STRIPE_SECRET=rhs",
        'STRIPE_SECRET="rhs" # rhs',
        "STRIPE_SECRET='rhs'",
        "STRIPE_SECRET=rhs # rhs",
        f'STRIPE_SECRET="{PEM}"',
        f"STRIPE_SECRET={PEM}",
        "\ufeffSTRIPE_SECRET=rhs",
        'STRIPE_SECRET="a\\"rhs"',
    ],
)
def test_nothing_of_the_value_is_left_however_it_is_written(line):
    r = K.empty(f"A=1\n{line}\nB=2\n" if not line.startswith("\ufeff") else f"{line}\nA=1\nB=2\n")
    assert r.gone == ["STRIPE_SECRET"] and not any(x in r.text for x in ("rhs", "MIIE", "QUJD", "BEGIN", "END"))
    assert "A=1\n" in r.text and r.text.endswith("\nB=2\n")


def test_a_name_that_occurs_twice_is_emptied_twice_and_named_once():
    r = K.empty("STRIPE_SECRET=satu\nSTRIPE_SECRET=dua\n")
    assert r.text == "STRIPE_SECRET=\nSTRIPE_SECRET=\n" and r.gone == ["STRIPE_SECRET"]


def test_a_quote_that_was_never_closed_hides_no_key_and_takes_none_away():
    r = K.empty('APP_NAME="Toko\nSTRIPE_SECRET=satu\nMIDTRANS_SERVER_KEY="dua\nJUDUL="Toko"\n')
    assert r.text == 'APP_NAME="Toko\nSTRIPE_SECRET=\nMIDTRANS_SERVER_KEY=\nJUDUL="Toko"\n'


def test_a_reference_follows_the_key_it_names():
    text = 'PUSHER_APP_KEY=satu\nVITE_PUSHER_APP_KEY="${PUSHER_APP_KEY}"\nBERSAMA=dua\nMAIL_PASSWORD=${BERSAMA}\nGOOGLE_KEY=${LAIN_KEY}\n'
    env, r = after(text)
    assert r.gone == ["PUSHER_APP_KEY", "MAIL_PASSWORD"] and env["VITE_PUSHER_APP_KEY"] == "${PUSHER_APP_KEY}" and r.left == []


def test_comments_stay_and_lines_of_a_pasted_key_are_never_named():
    text = "# STRIPE_SECRET=contoh\nKUNCI=1\nMIIEvKEY=abc\nQiBKEY=\n"
    assert K.empty(text) == (text, [], [], [])
