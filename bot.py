
import os
import re
import ipaddress
import socket
import tempfile
from urllib.parse import urlparse

import requests
from flask import Flask, request

TOKEN = os.environ["BOT_TOKEN"]
WEBHOOK_URL = os.environ["WEBHOOK_URL"].rstrip("/")
SECRET = os.environ["WEBHOOK_SECRET"]

API = f"https://api.telegram.org/bot{TOKEN}"
app = Flask(__name__)

MAX_SIZE = 48 * 1024 * 1024


def telegram(method, data=None, files=None):
    response = requests.post(
        f"{API}/{method}",
        data=data,
        files=files,
        timeout=120
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram error"))
    return result


def safe_url(url):
    parsed = urlparse(url)

    if parsed.scheme != "https" or not parsed.hostname:
        return False

    if parsed.username or parsed.password:
        return False

    try:
        addresses = socket.getaddrinfo(
            parsed.hostname, 443, type=socket.SOCK_STREAM
        )
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])
            if not ip.is_global:
                return False
        return bool(addresses)
    except Exception:
        return False


def send_text(chat_id, message):
    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": message
    })


def process_video(chat_id, url):
    if not safe_url(url):
        send_text(chat_id, "Please send a valid public HTTPS video link.")
        return

    try:
        with requests.get(
            url,
            stream=True,
            timeout=(15, 90),
            allow_redirects=False
        ) as response:

            response.raise_for_status()

            if not safe_url(response.url):
                send_text(chat_id, "This video link is not supported.")
                return

            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if not content_type.startswith("video/"):
                send_text(chat_id, "Direct video link mattum support pannum.")
                return

            length = int(response.headers.get("Content-Length", 0))
            if length > MAX_SIZE:
                send_text(chat_id, "Video exceeds the 48 MB limit.")
                return

            total = 0

            with tempfile.NamedTemporaryFile(
                suffix=".mp4"
            ) as video:

                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue

                    total += len(chunk)

                    if total > MAX_SIZE:
                        send_text(chat_id, "Video exceeds the 48 MB limit.")
                        return

                    video.write(chunk)

                video.flush()
                video.seek(0)

                telegram(
                    "sendVideo",
                    {"chat_id": chat_id},
                    files={
                        "video": ("video.mp4", video, "video/mp4")
                    }
                )

    except Exception:
        send_text(
            chat_id,
            "Unable to process this video. Please check the link."
        )


@app.route("/", methods=["GET"])
def home():
    return "Lintto File Bot is running!"


@app.route("/webhook", methods=["POST"])
def webhook():
    if request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    ) != SECRET:
        return "Unauthorized", 403

    update = request.get_json(silent=True) or {}
    message = update.get("message", {})
    chat = message.get("chat", {})
    chat_id = chat.get("id")
    text = message.get("text", "")

    if not chat_id:
        return "OK", 200

    if text.startswith("/start"):
        send_text(
            chat_id,
            "Welcome to Lintto File Bot! 🎬\n\n"
            "Send a direct public video URL to receive "
            "a playable Telegram video.\n\n"
            "Maximum size: 48 MB."
        )

    elif re.match(r"^https://", text.strip()):
        process_video(chat_id, text.strip())

    else:
        send_text(
            chat_id,
            "Please send a direct public HTTPS video link."
        )

    return "OK", 200


if __name__ == "__main__":
    telegram("setWebhook", {
        "url": WEBHOOK_URL + "/webhook",
        "secret_token": SECRET
    })

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
