import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from db_manager import get_all_users

# --- Настройки Telegram ---
with open(Path(__file__).with_name("gmlnetdrives_token.txt"), "r", encoding="utf-8") as f:
    TG_TOKEN = f.readline().strip()

STATE_PATH = Path(__file__).with_name("alert_state.json")
REMIND_HOURS = 6  # повторять тот же активный алерт не чаще раза в N часов


def _load_state():
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        logging.warning(f"Не удалось прочитать {STATE_PATH}: {e}")
        return {}


def _save_state(state):
    tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def _should_send(fingerprint):
    """True, если алерт новый или пора напомнить."""
    if not fingerprint:
        return True
    state = _load_state()
    entry = state.get(fingerprint)
    if not entry:
        return True
    last_sent = entry.get("last_sent_at")
    if not last_sent:
        return True
    try:
        last_dt = datetime.fromisoformat(last_sent)
    except ValueError:
        return True
    return datetime.now(timezone.utc) - last_dt >= timedelta(hours=REMIND_HOURS)


def _mark_sent(fingerprint, text):
    if not fingerprint:
        return
    state = _load_state()
    state[fingerprint] = {
        "last_sent_at": datetime.now(timezone.utc).isoformat(),
        "text": text,
    }
    _save_state(state)


def clear_alert(fingerprint):
    """Сбрасывает состояние алерта, когда проблема ушла."""
    if not fingerprint:
        return
    state = _load_state()
    if fingerprint in state:
        del state[fingerprint]
        _save_state(state)


def clear_alerts_except(prefix, active_fingerprints):
    """Удаляет сохранённые алерты с данным префиксом, которых больше нет."""
    state = _load_state()
    changed = False
    for key in list(state.keys()):
        if key.startswith(prefix) and key not in active_fingerprints:
            del state[key]
            changed = True
    if changed:
        _save_state(state)


def _send_telegram(chat_id, text):
    if isinstance(chat_id, tuple):
        chat_id = chat_id[0]
    proxies = {
        'http': 'socks5h://ABgkMr:HKnUEr@45.91.209.143:12064',
        'https': 'socks5h://ABgkMr:HKnUEr@45.91.209.143:12064'
    }
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
    }
    try:
        response = requests.post(url, json=payload, timeout=10, proxies=proxies)
        response.raise_for_status()
    except Exception as e:
        logging.error(f"Не удалось отправить сообщение в {chat_id}: {e}")


class Alert:
    def __init__(self, is_error=False, fingerprint=None):
        self.is_error = is_error
        self.fingerprint = fingerprint

    def send(self, target_chat_id=None):
        text = str(self)

        if self.is_error:
            text = f"🚨🚨🚨 <b>ПРОБЛЕМА</b> 🚨🚨🚨\n\n{text}"
            if target_chat_id:
                _send_telegram(target_chat_id, text)
            else:
                if not _should_send(self.fingerprint):
                    logging.info(f"Повторный алерт подавлен (fingerprint={self.fingerprint})")
                    return
                users = get_all_users()
                if not users:
                    logging.warning("Нет подписчиков для рассылки ошибки.")
                    return
                for chat_id in users:
                    _send_telegram(chat_id, text)
                _mark_sent(self.fingerprint, str(self))
        else:
            text = f"ℹ<b>Информация</b>\n\n{text}"
            if target_chat_id:
                _send_telegram(target_chat_id, text)
            else:
                print(text)


# ================= ОШИБКИ =================

class EnterProblem(Alert):
    def __init__(self, error):
        super().__init__(is_error=True, fingerprint="enter")
        self.error = error

    def __str__(self):
        return f"Не удалось подключиться к NAS.\nПричина: <code>{self.error}</code>"


class OccupancyProblem(Alert):
    def __init__(self, reason, fingerprint=None):
        super().__init__(is_error=True, fingerprint=fingerprint or "occupancy")
        self.reason = reason

    def __str__(self):
        return self.reason


class DiskProblem(Alert):
    def __init__(self, reason, fingerprint=None):
        super().__init__(is_error=True, fingerprint=fingerprint or "disk")
        self.reason = reason

    def __str__(self):
        return self.reason


class FanProblem(Alert):
    def __init__(self, msg, fingerprint=None):
        super().__init__(is_error=True, fingerprint=fingerprint or "fan")
        self.msg = msg

    def __str__(self):
        return self.msg


# ================= ИНФО =================

class OccupancyInfo(Alert):
    def __init__(self, text):
        super().__init__(is_error=False)
        self.text = text

    def __str__(self):
        return self.text


class DiskInfo(Alert):
    def __init__(self, text):
        super().__init__(is_error=False)
        self.text = text

    def __str__(self):
        return self.text


class FanInfo(Alert):
    def __init__(self, text):
        super().__init__(is_error=False)
        self.text = text

    def __str__(self):
        return self.text
