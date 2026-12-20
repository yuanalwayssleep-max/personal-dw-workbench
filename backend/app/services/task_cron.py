"""校验秒在前的六段cron，统一Spring星期编号到APScheduler编号。"""
from datetime import datetime
from zoneinfo import ZoneInfo
from apscheduler.triggers.cron import CronTrigger

WEEKDAYS = {'sun': 0, 'mon': 1, 'tue': 2, 'wed': 3, 'thu': 4, 'fri': 5, 'sat': 6}


def weekday_expression(expression):
    if expression in ('*', '?'):
        return '*'
    values = set()
    def number(value):
        return WEEKDAYS[value.lower()] if value.lower() in WEEKDAYS else int(value)
    for piece in expression.split(','):
        parts = piece.split('/')
        if len(parts) > 2:
            raise ValueError('cron 表达式格式不正确')
        step = int(parts[1]) if len(parts) == 2 else 1
        if step <= 0:
            raise ValueError('cron 表达式格式不正确')
        base = parts[0]
        if base == '*':
            start, end = 0, 7
        elif '-' in base:
            left, right = base.split('-')
            start, end = number(left), number(right)
        else:
            start = number(base)
            end = 7 if len(parts) == 2 else start
        if not 0 <= start <= end <= 7:
            raise ValueError('cron 表达式格式不正确')
        values.update((value + 6) % 7 for value in range(start, end + 1, step))
    return ','.join(str(value) for value in sorted(values))


def cron_trigger(expression: str, timezone='Asia/Shanghai'):
    try:
        fields = expression.split()
        if len(fields) != 6:
            raise ValueError()
        second, minute, hour, day, month, weekday = fields
        trigger = CronTrigger(second=second, minute=minute, hour=hour,
            day='*' if day == '?' else day, month=month,
            day_of_week=weekday_expression(weekday), timezone=ZoneInfo(timezone))
        if trigger.get_next_fire_time(None, datetime.now(ZoneInfo(timezone))) is None:
            raise ValueError()
        return trigger
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError('cron 表达式格式不正确') from exc
