from dataclasses import dataclass
from zoneinfo import ZoneInfo

@dataclass(frozen=True)
class AppConfig:
    tz: ZoneInfo = ZoneInfo("Europe/Moscow")

    # Времена (можно менять)
    dev_time: tuple[int, int] = (19, 37)          # Пн/Ср/Пт — Вайбкодинг
    sat_light_time: tuple[int, int] = (19, 37)    # Сб — Лёгкий блок
    sun_reflection_time: tuple[int, int] = (19, 37)  # Вс — Рефлексия
    sun_planning_time: tuple[int, int] = (19, 37)   # Вс — План

CONFIG = AppConfig()
