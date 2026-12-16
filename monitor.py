import asyncio
import aiohttp
import logging
from synology_dsm import SynologyDSM

from file_stations import TITAN_CONFIG
from users import PETR_SHV

from alerts import (
    EnterProblem,
    OccupancyProblem, OccupancyInfo,
    DiskProblem, DiskInfo,
    FanProblem, FanInfo,
    clear_alert, clear_alerts_except,
)

STORAGE_THRESHOLD = 90
DISK_TEMP_THRESHOLD = 50


async def _connect_and_login(session, send_errors=True, target_chat_id=None):
    """Создаёт клиент и логинится. Возвращает api или None."""
    api = SynologyDSM(
        session,
        dsm_ip=TITAN_CONFIG.host,
        dsm_port=TITAN_CONFIG.port,
        username=PETR_SHV.username,
        password=PETR_SHV.password,
        use_https=True,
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
            problem = f"заполнен на {used_pct}%"
        if status and status.lower() != "normal":
            problem = f"статус: {status}"

        if problem:
            problems.append((f"occupancy:{vol_id}", f"Том <b>{vol_id}</b>: {problem}"))

        lines.append(
            f"Том <b>{vol_id}</b>: занято <b>{used_pct}%</b>, статус: {status}\n"
            + (f"<b>ПРОБЛЕМА</b> {problem}" if problem else "")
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
            + (f"<b>ПРОБЛЕМА</b> {problem}" if problem else "")
        )

    if send_errors:
        for fingerprint, text in problems:
            DiskProblem(text, fingerprint=fingerprint).send()
        clear_alerts_except("disk:", {fp for fp, _ in problems})
    elif target_chat_id and lines:
        DiskInfo("\n".join(lines)).send(target_chat_id=target_chat_id)


# ---------- Проверка вентиляторов ----------

async def _check_fans(api, target_chat_id=None, send_errors=True):
    fan_msg = "данные о вентиляторах недоступны через текущий API"
    problem = None
    try:
        data = await api._request("SYNO.Core.System", "get", version=1)
        sys_data = data.get("data", {}) if isinstance(data, dict) else {}
        fans = sys_data.get("fan_speed") or sys_data.get("fans")
        if fans:
            parts = []
            for i, f in enumerate(fans):
                speed = f.get("speed") if isinstance(f, dict) else f
                parts.append(f"Fan{i+1}: {speed}")
                if speed == 0:
                    problem = f"вентилятор остановлен: {f}"
            fan_msg = ", ".join(parts)
        else:
            fan_msg = "данные о вентиляторах не найдены в ответе API"
    except Exception as e:
        fan_msg = f"не удалось получить данные о вентиляторах: {e}"

    if send_errors:
        if problem:
            FanProblem(problem, fingerprint="fan:stopped").send()
        else:
            clear_alert("fan:stopped")
    elif target_chat_id:
        text = f"Вентиляторы: {fan_msg}"
        if problem:
            text += f"\n<b>ПРОБЛЕМА</b> {problem}"
        FanInfo(text).send(target_chat_id=target_chat_id)


# ---------- Публичные функции для кнопок бота ----------

async def _run(check_storage=False, check_disks=False, check_fans=False,
               target_chat_id=None, send_errors=True):
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(verify_ssl=False)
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
