import asyncio
import aiohttp
import logging
import subprocess
from synology_dsm import SynologyDSM
from synology_dsm.api.core.hardware import FanSpeed

from file_stations import TITAN_CONFIG
from users import PETR_SHV

from alerts import (
    EnterProblem,
    OccupancyProblem, OccupancyInfo,
    DiskProblem, DiskInfo,
    FanProblem, FanInfo,
    clear_alert, clear_alerts_except,
)

log = logging.getLogger(__name__)

STORAGE_THRESHOLD = 90
DISK_TEMP_THRESHOLD = 50

# SNMP OID статуса вентиляторов Synology
OID_SYSTEM_FAN = "1.3.6.1.4.1.6574.1.4.1.0"
OID_CPU_FAN = "1.3.6.1.4.1.6574.1.4.2.0"
SNMP_COMMUNITY = "public"   # поменяйте, если на NAS другой community


async def _connect_and_login(session, send_errors=True, target_chat_id=None):
    """Создаёт клиент и логинится. Возвращает api или None."""
    api = SynologyDSM(
        session,
        dsm_ip=TITAN_CONFIG.host,
        dsm_port=TITAN_CONFIG.port,
        username=PETR_SHV.username,
        password=PETR_SHV.password,
        use_https=True,
        timeout=30
    )
    try:
        await api.login()
        if send_errors:
            clear_alert("enter")
        return api
    except Exception as e:
        alert = EnterProblem(str(e))
        if send_errors:
            alert.send()
        elif target_chat_id:
            alert.send(target_chat_id=target_chat_id)
        return None


# ---------- Проверка свободного места ----------

async def _check_storage(api, target_chat_id=None, send_errors=True):
    await api.storage.update()
    lines = []
    problems = []

    for vol_id in api.storage.volumes_ids:
        used_pct = api.storage.volume_percentage_used(vol_id)
        status = api.storage.volume_status(vol_id)

        problem = None
        if used_pct is not None and used_pct > STORAGE_THRESHOLD:
            problem = f"Том <b>{vol_id}</b> заполнен на {used_pct}%"
        if status and status.lower() != "normal":
            problem = f"статус: {status}"

        if problem:
            problems.append((f"occupancy:{vol_id}", f"{problem}"))

        lines.append(
            f"Том <b>{vol_id}</b>: занято <b>{used_pct}%</b>, статус: {status}\n\n"
            + (f"🚨🚨🚨 <b>ПРОБЛЕМА</b> 🚨🚨🚨\n\n{problem}" if problem else "")
        )

    if send_errors:
        for fingerprint, text in problems:
            OccupancyProblem(text, fingerprint=fingerprint).send()
        clear_alerts_except("occupancy:", {fp for fp, _ in problems})
    elif target_chat_id and lines:
        OccupancyInfo("\n".join(lines)).send(target_chat_id=target_chat_id)


# ---------- Проверка дисков ----------

async def _check_disks(api, target_chat_id=None, send_errors=True):
    await api.storage.update()
    lines = []
    problems = []

    for disk_id in api.storage.disks_ids:
        name = api.storage.disk_name(disk_id)
        smart = api.storage.disk_smart_status(disk_id)
        status = api.storage.disk_status(disk_id)
        temp = api.storage.disk_temp(disk_id)

        problem = None
        if smart and smart.lower() != "normal":
            problem = f"S.M.A.R.T.: {smart}"
        elif status and status.lower() != "normal":
            problem = f"Статус: {status}"
        elif temp is not None and temp > DISK_TEMP_THRESHOLD:
            problem = f"Перегрев: {temp}°C"

        if problem:
            problems.append((f"disk:{disk_id}", f"Диск <b>{name}</b>: {problem}"))

        lines.append(
            f"Диск <b>{name}</b>: S.M.A.R.T. {smart}, статус {status}, темп {temp}°C\n"
            + (f"🚨🚨🚨 <b>ПРОБЛЕМА</b> 🚨🚨🚨\n\n{problem}" if problem else "")
        )

    if send_errors:
        for fingerprint, text in problems:
            DiskProblem(text, fingerprint=fingerprint).send()
        clear_alerts_except("disk:", {fp for fp, _ in problems})
    elif target_chat_id and lines:
        DiskInfo("\n".join(lines)).send(target_chat_id=target_chat_id)


# ---------- Проверка вентиляторов (SNMP + журналы) ----------

def _snmp_get(host, oid, community=SNMP_COMMUNITY, timeout=5):
    """Выполняет snmpget, возвращает строковое значение или None."""
    try:
        out = subprocess.check_output(
            ["snmpget", "-v2c", "-c", community, "-Oqv", host, oid],
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        ).decode().strip()
        return out
    except Exception as e:
        log.debug("SNMP get %s failed: %s", oid, e)
        return None


def _check_fan_status_snmp(host):
    """
    Возвращает (system_failed, cpu_failed, reachable).
    system_failed/cpu_failed: True если значение == "2".
    reachable: False если SNMP недоступен.
    """
    sys_val = _snmp_get(host, OID_SYSTEM_FAN)
    cpu_val = _snmp_get(host, OID_CPU_FAN)

    if sys_val is None and cpu_val is None:
        return False, False, False

    system_failed = (sys_val == "2")
    cpu_failed = (cpu_val == "2")
    return system_failed, cpu_failed, True


async def _search_fan_logs(api):
    """Ищет в журналах DSM записи о неисправности вентиляторов."""
    try:
        await api.log.update()
        logs = api.log.logs or []
    except Exception as e:
        log.debug("Не удалось получить журнал DSM: %s", e)
        return []

    keywords_fan = ["fan", "вентилятор"]
    keywords_err = ["fail", "stop", "error", "останов", "сбой", "неисправ"]

    found = []
    for entry in logs:
        msg = str(entry.get("msg", "")).lower()
        if any(k in msg for k in keywords_fan) and any(k in msg for k in keywords_err):
            found.append(f"[{entry.get('time', '?')}] {entry.get('msg', '')}")
    return found


async def _check_fans(api, target_chat_id=None, send_errors=True):
    """
    SNMP определяет наличие неисправности.
    Если неисправность есть — пытаемся найти подробности в журналах.
    Режим работы вентиляторов по-прежнему берём из api.hardware.
    """
    fan_msg = "статус вентиляторов: норма"
    problems = []

    # 1. Режим работы вентиляторов через API (сохраняем существующую логику)
    try:
        hardware = api.hardware
        await hardware.update()
        data = hardware.data
        fan_data = data.get("fan_speed", {}) if isinstance(data, dict) else {}
        if fan_data:
            mode = fan_data.get("dual_fan_speed") or fan_data.get("fan_speed")
            fan_msg = f"режим вентиляторов: {mode}"
            if fan_data.get("all_disk_temp_fail"):
                problems.append("температура дисков ненормальная, вентиляторы не справляются")
    except Exception as e:
        log.debug("Не удалось получить режим вентиляторов через API: %s", e)

    # 2. SNMP: надёжное определение неисправности
    sys_failed, cpu_failed, snmp_reachable = _check_fan_status_snmp(TITAN_CONFIG.host)

    if not snmp_reachable:
        fan_msg += "; SNMP недоступен, статус вентиляторов не проверен"
    else:
        if sys_failed:
            problems.append("системный вентилятор неисправен")
        if cpu_failed:
            problems.append("вентилятор CPU неисправен")
        if not sys_failed and not cpu_failed:
            fan_msg += "; SNMP: все вентиляторы в норме"

    # 3. Если SNMP обнаружил неисправность — ищем подробности в журналах
    log_details = []
    if sys_failed or cpu_failed:
        log_details = await _search_fan_logs(api)
        if log_details:
            fan_msg += "; журнал: " + " | ".join(log_details[:3])
        else:
            fan_msg += "; в журнале подробностей нет"

    problem_text = "; ".join(problems) if problems else None

    if send_errors:
        if problem_text:
            detail = problem_text
            if log_details:
                detail += "\n" + "\n".join(log_details[:5])
            FanProblem(detail, fingerprint="fan:failed").send()
        else:
            clear_alert("fan:failed")
    elif target_chat_id:
        text = f"Вентиляторы: {fan_msg}"
        if problem_text:
            text += f"\n🚨🚨🚨 <b>ПРОБЛЕМА</b> 🚨🚨🚨\n\n{problem_text}"
        FanInfo(text).send(target_chat_id=target_chat_id)


# ---------- Публичные функции для кнопок бота ----------

async def _run(check_storage=False, check_disks=False, check_fans=False,
               target_chat_id=None, send_errors=True):
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=False)
    ) as session:
        api = await _connect_and_login(
            session,
            send_errors=send_errors,
            target_chat_id=target_chat_id,
        )
        if api is None:
            return

        try:
            if check_storage:
                await _check_storage(api, target_chat_id, send_errors)
            if check_disks:
                await _check_disks(api, target_chat_id, send_errors)
            if check_fans:
                await _check_fans(api, target_chat_id, send_errors)
        finally:
            try:
                await api.logout()
            except Exception:
                pass


# --- Синхронные обёртки для bot.py ---

def check_space_only(chat_id):
    """Кнопка «Проверить свободное место» — только инфо этому пользователю."""
    asyncio.run(_run(check_storage=True, target_chat_id=chat_id, send_errors=False))


def check_disks_only(chat_id):
    """Кнопка «Проверить состояние дисков» — только инфо этому пользователю."""
    asyncio.run(_run(check_disks=True, target_chat_id=chat_id, send_errors=False))


def check_fans_only(chat_id):
    """Кнопка «Проверить состояние вентиляторов» — только инфо этому пользователю."""
    asyncio.run(_run(check_fans=True, target_chat_id=chat_id, send_errors=False))


def check_all_info(chat_id):
    """Кнопка «Проверить всё» — инфо только этому пользователю."""
    asyncio.run(_run(check_storage=True, check_disks=True, check_fans=True,
                     target_chat_id=chat_id, send_errors=False))


def run_background_check():
    """Фоновая проверка по расписанию — ошибки рассылаются всем."""
    asyncio.run(_run(check_storage=True, check_disks=True, check_fans=True,
                     target_chat_id=None, send_errors=True))


if __name__ == "__main__":
    # Ручной запуск фоновой проверки (например, из cron)
    run_background_check()