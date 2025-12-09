import asyncio
import psutil
import subprocess
import requests
import datetime
import json
import os

from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,   
)

from dotenv import load_dotenv

# تحميل متغيرات البيئة من ملف .env
load_dotenv()

# ===================== الإعدادات =====================


CHAT_ID = int(os.getenv("CHAT_ID", 0))  # معرف المحادثة من التلقرام
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")  # حط توكن البوت هنا
ALLOWED_USERNAME = os.getenv("ALLOWED_USERNAME", "")  # بدون @ – مثال: "Ousen"
LOG_FILE = "server_status.log" 

# ===================== أدوات مساعدة =====================

def run_cmd(cmd: str) -> str:
    """تشغيل أمر شيل وإرجاع المخرج كنص."""
    return subprocess.getoutput(cmd)


def is_allowed(update) -> bool:
    """التحقق أن المستخدم المرسل هو المستخدم المسموح فقط."""
    return update.effective_user.username == ALLOWED_USERNAME


async def deny(update, context):
    """رد منع الوصول."""
    await update.message.reply_text("Access Denied ❌")


# ===================== معلومات النظام =====================

def get_battery():
    try:
        b = psutil.sensors_battery()
        if b:
            return f"{b.percent}% | Charging: {b.power_plugged}"
        return "No Battery Info"
    except Exception:
        return "No Battery Info"


def get_cpu():
    try:
        return f"{psutil.cpu_percent(interval=1)}%"
    except Exception:
        return "Unknown"


def get_ram():
    try:
        ram = psutil.virtual_memory()
        return f"{ram.percent}% used"
    except Exception:
        return "Unknown"


def get_disk():
    try:
        d = psutil.disk_usage("/")
        return f"{d.percent}% used"
    except Exception:
        return "Unknown"


def get_network():
    try:
        r = requests.get("https://google.com", timeout=3)
        if r.status_code == 200:
            return "Online"
        return f"HTTP {r.status_code}"
    except Exception:
        return "Offline"


def get_cloudflare():
    return run_cmd("systemctl is-active cloudflared").strip() or "Unknown"


def get_docker():
    out = run_cmd("docker ps --format '{{.Names}}'")
    return out.strip() if out.strip() else "No running containers"


# ===================== الخدمات (عند الطلب فقط) =====================

def get_active_services():
    """
    جلب الخدمات الفعّالة حالياً + وصفها من systemd نفسه.
    """
    raw = run_cmd(
        "systemctl list-units --type=service --state=running --no-pager --no-legend | awk '{print $1}'"
    )

    if not raw.strip():
        return "No active services found."

    services = raw.strip().split("\n")

    output = "🛠️ Active Services (with system descriptions):\n\n"

    for s in services:
        # الوصف الرسمي من النظام
        desc_raw = run_cmd(f"systemctl show {s} --property=Description")
        desc = desc_raw.replace("Description=", "").strip()
        if not desc:
            desc = "No description available."

        output += f"• {s}\n  ↳ {desc}\n\n"

    return output


# ===================== LOG =====================

def save_log(data: dict):
    """حفظ تقرير واحد كسطر JSON داخل ملف log."""
    try:
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(data) + "\n")
    except Exception as e:
        print(f"Failed to write log: {e}")


def load_logs():
    """قراءة كل التقارير من ملف log."""
    try:
        with open(LOG_FILE, "r") as f:
            return [json.loads(line) for line in f.readlines()]
    except FileNotFoundError:
        return []
    except Exception as e:
        print(f"Failed to read logs: {e}")
        return []


# ===================== التقارير =====================

def make_report():
    """إنشاء تقرير حالة السيرفر كـ dict."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    return {
        "timestamp": now,
        "battery": get_battery(),
        "cpu": get_cpu(),
        "ram": get_ram(),
        "disk": get_disk(),
        "network": get_network(),
        "cloudflare": get_cloudflare(),
        "docker": get_docker(),
    }


def fmt(r: dict) -> str:
    """تنسيق التقرير كنص يرسل لتليجرام."""
    return (
        f"🖥️ Server Report\n"
        f"📅 {r.get('timestamp', '-')}\n\n"
        f"🔋 Battery: {r.get('battery', '-')}\n"
        f"🧠 CPU: {r.get('cpu', '-')}\n"
        f"💾 RAM: {r.get('ram', '-')}\n"
        f"💽 Disk: {r.get('disk', '-')}\n"
        f"🌐 Network: {r.get('network', '-')}\n"
        f"🌀 Cloudflare: {r.get('cloudflare', '-')}\n"
        f"🐳 Docker:\n{r.get('docker', '-')}\n"
    )


# ===================== LOGIN LOGS =====================

def get_last_logins():
    """آخر 10 تسجيلات دخول."""
    return run_cmd("last -n 10 -a")


def get_failed_attempts():
    """محاولات الدخول الفاشلة خلال آخر يوم."""
    out = run_cmd(
        "journalctl -u ssh.service --since '1 day ago' | grep 'Failed' | tail -n 20"
    )
    return out.strip() if out.strip() else "No failed attempts."


def get_who_now():
    """المستخدمون المتصلون حالياً."""
    out = run_cmd("who")
    return out.strip() if out.strip() else "No active sessions."


# ===================== HANDLERS =====================

async def start(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    msg = (
        "👋 Stats Bot Online\n\n"
        "/status – Live server report\n"
        "/lastlog – Last saved report\n"
        "/alllogs – Summary of saved logs\n"
        "/logins – Last login sessions\n"
        "/failed – Recent failed login attempts\n"
        "/whonow – Users currently logged in\n"
        "/services – Active services with system descriptions\n"
    )
    await update.message.reply_text(msg)


async def status(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    r = make_report()
    save_log(r)
    await update.message.reply_text(fmt(r))


async def lastlog(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    logs = load_logs()
    if not logs:
        return await update.message.reply_text("No logs yet. Use /status to create one.")

    await update.message.reply_text(fmt(logs[-1]))


async def alllogs(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    logs = load_logs()
    if not logs:
        return await update.message.reply_text("No logs available.")

    msg = "📚 Logs Summary (last 20):\n\n"
    for l in logs[-20:]:
        msg += f"{l.get('timestamp', '-')}: CPU {l.get('cpu', '-')}, RAM {l.get('ram', '-')}, NET {l.get('network', '-')}\n"
    await update.message.reply_text(msg)


async def logins(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    await update.message.reply_text(get_last_logins())


async def failed(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    await update.message.reply_text(get_failed_attempts())


async def whonow(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    await update.message.reply_text(get_who_now())


async def services(update, context):
    if not is_allowed(update):
        return await deny(update, context)

    await update.message.reply_text(get_active_services())


# ===================== DAILY REPORT =====================

async def daily_report(context: ContextTypes.DEFAULT_TYPE):
    """تقرير يومي تلقائي."""
    r = make_report()
    save_log(r)
    await context.bot.send_message(
        chat_id=CHAT_ID,
        text="📅 Daily Server Report:\n\n" + fmt(r)
    )


# ===================== MAIN =====================

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    # أوامر البوت
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("lastlog", lastlog))
    app.add_handler(CommandHandler("alllogs", alllogs))
    app.add_handler(CommandHandler("logins", logins))
    app.add_handler(CommandHandler("failed", failed))
    app.add_handler(CommandHandler("whonow", whonow))
    app.add_handler(CommandHandler("services", services))

    # تقرير يومي الساعة 10 صباحاً
    app.job_queue.run_daily(
        daily_report,
        time=datetime.time(hour=10, minute=0)
    )

    app.run_polling()


if __name__ == "__main__":
    main()