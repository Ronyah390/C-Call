"""Appointment booking: doctors, weekly schedules, time slots, holds and bookings.

Design for a phone agent:
  * Slots are computed from each doctor's weekly schedule (e.g. "sun-thu 10:00-14:00"), minus leave
    days, past times and slots already taken. Nothing has to be pre-generated.
  * The moment a caller picks a slot it is HELD for a few minutes (hold_slot), so nobody else can
    take it while the agent asks for the patient's name. book_appointment then confirms it.
  * A partial UNIQUE index (doctor, date, time) WHERE status IN ('held','booked') makes double
    booking impossible at the database level, even with two calls at the same moment.
  * Every function here is a fast local DB operation (milliseconds), so tools add no real delay.

Times are Bangladesh local time (UTC+6, no daylight saving), configurable with BUSINESS_UTC_OFFSET.
"""
from __future__ import annotations

import datetime as dt
import re
import secrets

import db

HOLD_MINUTES = 5            # a held slot is released if the booking is not confirmed in time
LEAD_MINUTES = 15           # today's slots must start at least this far in the future
SEARCH_DAYS = 21            # how far ahead availability is searched

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")          # Python weekday() order
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAY_BN = ("সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার")
_DAY_ALIASES = {
    "mon": 0, "monday": 0, "সোম": 0, "সোমবার": 0,
    "tue": 1, "tues": 1, "tuesday": 1, "মঙ্গল": 1, "মঙ্গলবার": 1,
    "wed": 2, "wednesday": 2, "বুধ": 2, "বুধবার": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "বৃহস্পতি": 3, "বৃহস্পতিবার": 3,
    "fri": 4, "friday": 4, "শুক্র": 4, "শুক্রবার": 4,
    "sat": 5, "saturday": 5, "শনি": 5, "শনিবার": 5,
    "sun": 6, "sunday": 6, "রবি": 6, "রবিবার": 6,
}


class BookingError(Exception):
    pass


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------

def _tz() -> dt.timezone:
    try:
        hours = float(db.get_setting("BUSINESS_UTC_OFFSET", "6") or 6)
    except ValueError:
        hours = 6.0
    return dt.timezone(dt.timedelta(hours=hours))


def now_local() -> dt.datetime:
    return dt.datetime.now(_tz()).replace(tzinfo=None)


def _utc_iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        raise BookingError(f"Bad date '{value}': use YYYY-MM-DD.")


def _parse_hhmm(value: str) -> str:
    """'9', '9:30', '09:30', '4pm', '4:30 PM' -> 'HH:MM' (24 h)."""
    s = str(value).strip().lower().replace(".", ":")
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if not m:
        raise BookingError(f"Bad time '{value}': use HH:MM (24 h).")
    h, mins, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if not (0 <= h < 24 and 0 <= mins < 60):
        raise BookingError(f"Bad time '{value}'.")
    return f"{h:02d}:{mins:02d}"


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
MONTHS_BN = ("জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
             "নভেম্বর", "ডিসেম্বর")
_PART_BN = {"morning": "সকাল", "noon": "দুপুর", "afternoon": "বিকেল", "evening": "সন্ধ্যা"}


def bn_num(value) -> str:
    return str(value).translate(_BN_DIGITS)


def spoken_time_bn(hhmm: str, with_part: bool = True) -> str:
    """'বিকেল ৪টা ২০' (or '৪টা ২০')."""
    h, m = (int(x) for x in hhmm.split(":"))
    part = "রাত" if h >= 21 or h < 4 else _PART_BN[part_of_day(hhmm)]
    clock = f"{bn_num(h % 12 or 12)}টা" + (f" {bn_num(m)}" if m else "")
    return f"{part} {clock}" if with_part else clock


def spoken_day_bn(day: str) -> str:
    d = dt.date.fromisoformat(day)
    today = now_local().date()
    prefix = "আজ " if d == today else "কাল " if d == today + dt.timedelta(days=1) else ""
    return f"{prefix}{WEEKDAY_BN[d.weekday()]}, {bn_num(d.day)} {MONTHS_BN[d.month - 1]}"


def spoken_when_bn(day: str, hhmm: str) -> str:
    """'শনিবার, ১২ ডিসেম্বর, বিকেল ৪টা ২০' — said aloud by the local voice."""
    return f"{spoken_day_bn(day)}, {spoken_time_bn(hhmm)}"


def spoken_schedule_bn(text: str) -> str:
    """'শনিবার থেকে বৃহস্পতিবার, সকাল ১০টা থেকে দুপুর ১টা' — a doctor's sitting days, said aloud."""
    try:
        rows = parse_schedule(text)
    except BookingError:
        return ""
    by_hours: dict[tuple[str, str], list[int]] = {}
    for d, s, e in rows:
        by_hours.setdefault((s, e), []).append(d)
    parts = []
    for (s, e), days in by_hours.items():
        order = sorted(set(days), key=lambda d: (d - 5) % 7)          # week starts on Saturday
        keys = [(d - 5) % 7 for d in order]
        if len(order) >= 3 and keys == list(range(keys[0], keys[0] + len(keys))):
            names = f"{WEEKDAY_BN[order[0]]} থেকে {WEEKDAY_BN[order[-1]]}"
        else:
            names = ", ".join(WEEKDAY_BN[d] for d in order[:-1]) + (" আর " if len(order) > 1 else "") \
                + WEEKDAY_BN[order[-1]]
        parts.append(f"{names}, {spoken_time_bn(s)} থেকে {spoken_time_bn(e)}")
    return "; ".join(parts)


def spoken_slots_bn(slots: list[dict], limit: int = 3) -> str:
    """'খালি সময় আছে — শনিবার, ১২ ডিসেম্বর, বিকেল ৪টা ২০, ৪টা ৪০ আর ৫টা। কোন সময়টা নেবেন?'"""
    day = slots[0]["date"]
    same = [s for s in slots if s["date"] == day][:limit]
    times, last_part = [], None
    for s in same:
        part = spoken_time_bn(s["time"]).split()[0]
        times.append(spoken_time_bn(s["time"], with_part=part != last_part))
        last_part = part
    joined = times[0] if len(times) == 1 else ", ".join(times[:-1]) + " আর " + times[-1]
    return f"খালি সময় আছে — {spoken_day_bn(day)}, {joined}। কোন সময়টা নেবেন?"


def time_label(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    part = "AM" if h < 12 else "PM"
    return f"{(h % 12) or 12}:{m:02d} {part}"


def date_label(d: dt.date) -> str:
    today = now_local().date()
    rel = {0: " (today)", 1: " (tomorrow)"}.get((d - today).days, "")
    return f"{WEEKDAY_NAMES[d.weekday()]} {d.day} {d.strftime('%b')}{rel}"


def part_of_day(hhmm: str) -> str:
    """How a Bangladeshi caller names the time: সকাল < 12:00 ≤ দুপুর < 15:00 ≤ বিকেল < 18:00 ≤ সন্ধ্যা."""
    m = _minutes(hhmm)
    return ("morning" if m < 12 * 60 else "noon" if m < 15 * 60 else "afternoon" if m < 18 * 60 else "evening")


_PART_ALIASES = {
    "morning": "morning", "সকাল": "morning", "সকালে": "morning",
    "noon": "noon", "midday": "noon", "দুপুর": "noon", "দুপুরে": "noon",
    "afternoon": "afternoon", "বিকেল": "afternoon", "বিকেলে": "afternoon", "বিকাল": "afternoon", "বিকালে": "afternoon",
    "evening": "evening", "night": "evening", "সন্ধ্যা": "evening", "সন্ধ্যায়": "evening", "রাত": "evening", "রাতে": "evening",
}


_DAY_WORDS = (("পরশু", 2), ("আজকে", 0), ("আজ", 0), ("আগামীকাল", 1), ("কালকে", 1), ("কাল", 1),
              ("day after tomorrow", 2), ("tomorrow", 1), ("today", 0))
_WEEKDAY_WORDS = {**{w: i for i, w in enumerate(WEEKDAY_BN)},
                  "বিষ্যুদবার": 3, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
                  "saturday": 5, "sunday": 6}


def when_from_text(text: str) -> tuple[str | None, str | None]:
    """The day (YYYY-MM-DD) and part of day a caller mentioned, e.g. 'শনিবার বিকেলে' (None when not said)."""
    t = (text or "").lower()
    today = now_local().date()
    day = None
    for word, i in sorted(_WEEKDAY_WORDS.items(), key=lambda kv: -len(kv[0])):
        if word in t:
            day = today + dt.timedelta(days=(i - today.weekday()) % 7)
            break
    if day is None:
        for word, add in _DAY_WORDS:
            if re.search(r"(^|[\s,।?])" + re.escape(word), t):
                day = today + dt.timedelta(days=add)
                break
    part = None
    for word in sorted(_PART_ALIASES, key=len, reverse=True):
        if re.search(r"(^|[\s,।?])" + re.escape(word), t):
            part = _PART_ALIASES[word]
            break
    return (day.isoformat() if day else None), part


def _part(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    if not value:
        return None
    if value not in _PART_ALIASES:
        raise BookingError("part_of_day must be morning, noon, afternoon or evening.")
    return _PART_ALIASES[value]


# ---------------------------------------------------------------------------
# Weekly schedule text:  "sun-thu 10:00-14:00"   "sat, mon, wed 16:00-20:00"   "daily 9-13, 17-20"
# ---------------------------------------------------------------------------

def _days(spec: str) -> list[int]:
    spec = spec.strip().lower()
    if spec in ("daily", "everyday", "every day", "all", "প্রতিদিন"):
        return list(range(7))
    out: list[int] = []
    for part in re.split(r"\s*,\s*|\s+and\s+|\s+", spec):
        if not part:
            continue
        if "-" in part or "–" in part:
            a, b = re.split(r"[-–]", part, maxsplit=1)
            if a not in _DAY_ALIASES or b not in _DAY_ALIASES:
                raise BookingError(f"Unknown day range '{part}'.")
            i, j = _DAY_ALIASES[a], _DAY_ALIASES[b]
            while True:                       # cyclic, so "sat-thu" and "sun-thu" both work
                out.append(i)
                if i == j:
                    break
                i = (i + 1) % 7
        elif part in _DAY_ALIASES:
            out.append(_DAY_ALIASES[part])
        else:
            raise BookingError(f"Unknown day '{part}'.")
    return sorted(set(out))


_TIME_RANGE = re.compile(r"(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)\s*(?:-|–|to)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)", re.I)


def parse_schedule(text: str) -> list[tuple[int, str, str]]:
    """Lines of '<days> <start>-<end>[, <start>-<end>]' -> [(weekday, 'HH:MM', 'HH:MM'), ...]."""
    out = []
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        first = _TIME_RANGE.search(line)
        if not first:
            raise BookingError(f"Schedule line {n} has no time range: '{raw}'.")
        days = _days(line[: first.start()].strip(" :,"))
        if not days:
            raise BookingError(f"Schedule line {n} has no days: '{raw}'.")
        for m in _TIME_RANGE.finditer(line[first.start():]):
            start, end = _parse_hhmm(m.group(1)), _parse_hhmm(m.group(2))
            if _minutes(end) <= _minutes(start):
                raise BookingError(f"Schedule line {n}: end {end} is not after start {start}.")
            out.extend((d, start, end) for d in days)
    return out


def schedule_summary(text: str) -> str:
    """Compact human summary, grouped by identical hours: 'Sun–Thu 10:00 AM–2:00 PM; Sat 4:00 PM–8:00 PM'."""
    try:
        rows = parse_schedule(text)
    except BookingError:
        return text
    by_hours: dict[tuple[str, str], list[int]] = {}
    for d, s, e in rows:
        by_hours.setdefault((s, e), []).append(d)
    parts = []
    for (s, e), days in by_hours.items():
        names = ", ".join(WEEKDAY_NAMES[d][:3] for d in sorted(set(days), key=lambda d: (d - 5) % 7))
        parts.append(f"{names} {time_label(s)}–{time_label(e)}")
    return "; ".join(parts)


def _leave_dates(text: str) -> set[str]:
    return {m for m in re.findall(r"\d{4}-\d{2}-\d{2}", text or "")}


# ---------------------------------------------------------------------------
# Doctors
# ---------------------------------------------------------------------------

DOCTOR_FIELDS = ("name", "department", "expertise", "qualification", "fee", "slot_minutes",
                 "schedule", "leave_dates", "active")


def _clean_doctor(data: dict) -> dict:
    d = {k: data.get(k) for k in DOCTOR_FIELDS}
    d["name"] = (d["name"] or "").strip()
    if not d["name"]:
        raise BookingError("Doctor name is required.")
    for k in ("department", "expertise", "qualification", "schedule", "leave_dates"):
        d[k] = (d[k] or "").strip()
    try:
        d["fee"] = int(d["fee"] or 0)
        d["slot_minutes"] = int(d["slot_minutes"] or 15)
    except (TypeError, ValueError):
        raise BookingError("Fee and slot length must be numbers.")
    if not 5 <= d["slot_minutes"] <= 240:
        raise BookingError("Slot length must be between 5 and 240 minutes.")
    parse_schedule(d["schedule"])                      # validate now, not during a call
    d["active"] = 1 if d["active"] in (1, "1", True, "on", "true") else 0
    return d


def save_doctor(data: dict, business: str, doctor_id: int | None = None) -> int:
    d = _clean_doctor(data)
    if doctor_id:
        db.execute(
            "UPDATE doctors SET name=?, department=?, expertise=?, qualification=?, fee=?, slot_minutes=?, "
            "schedule=?, leave_dates=?, active=? WHERE id=?",
            (d["name"], d["department"], d["expertise"], d["qualification"], d["fee"], d["slot_minutes"],
             d["schedule"], d["leave_dates"], d["active"], doctor_id))
        return doctor_id
    return db.insert_returning_id(
        "INSERT INTO doctors (business, name, department, expertise, qualification, fee, slot_minutes, schedule, "
        "leave_dates, active) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (business, d["name"], d["department"], d["expertise"], d["qualification"], d["fee"], d["slot_minutes"],
         d["schedule"], d["leave_dates"], d["active"]))


def delete_doctor(doctor_id: int) -> None:
    db.execute("DELETE FROM appointments WHERE doctor_id = ?", (doctor_id,))
    db.execute("DELETE FROM doctors WHERE id = ?", (doctor_id,))


def doctors(business: str, active_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM doctors WHERE business = ?" + (" AND active = 1" if active_only else "")
    return db.query(sql + " ORDER BY department, name", (business,))


def doctor(doctor_id: int) -> dict | None:
    return db.query_one("SELECT * FROM doctors WHERE id = ?", (doctor_id,))


def departments(business: str) -> list[str]:
    return [r["department"] for r in db.query(
        "SELECT DISTINCT department FROM doctors WHERE business = ? AND department <> '' ORDER BY department",
        (business,))]


def doctor_directory(business: str) -> str:
    """One line per active doctor, for the agent's instructions (saves a lookup round trip)."""
    lines = []
    for d in doctors(business, active_only=True):
        lines.append(f"- [doctor_id {d['id']}] {d['name']} — {d['department'] or 'General'}"
                     + (f" ({d['qualification']})" if d["qualification"] else "")
                     + (f"; treats: {d['expertise']}" if d["expertise"] else "")
                     + f"; fee {d['fee']} Taka; sits: {schedule_summary(d['schedule'])}")
    return "\n".join(lines)


_FIND_STOPWORDS = {
    "আমার", "আমি", "আমাকে", "আমাদের", "আপনার", "আপনি", "হচ্ছে", "হয়", "হয়", "হয়েছে", "হয়েছে", "হলে", "থেকে",
    "অনেক", "খুব", "একটু", "কয়েকদিন", "কয়েকদিন", "দিন", "দিনে", "সমস্যা", "ডাক্তার", "ডাক্তারের", "দেখাতে", "দেখাবো",
    "চাই", "চাচ্ছি", "করে", "করতে", "করব", "আছে", "এবং", "কি", "কী", "না", "জন্য", "আর", "একটা", "এই", "সেই",
    "লাগছে", "লাগে", "যাবে", "হবে", "নিতে", "নেওয়া", "অ্যাপয়েন্টমেন্ট", "সিরিয়াল", "my", "the", "a",
    "doctor", "want", "have", "problem", "and", "for", "to", "i",
    "দেখা", "দেখি", "দেখবো", "দেখব", "দেখান", "পাচ্ছি", "হ্যাঁ", "জি", "হ্যালো", "ভাই", "আপা", "তো", "এটা", "ওটা",
    "দিচ্ছেন", "বলছি", "বলেন", "শুনছেন", "ঠিক", "আছেন", "ভালো", "আচ্ছা", "hello", "yes", "ok", "okay",
}


_FIND_SYNONYMS = {
    "কার্ডিও": "হৃদরোগ", "ডেন্টাল": "দন্ত", "ডার্মা": "চর্ম", "চর্ম": "চর্ম", "পেডিয়া": "শিশু", "গাইনো": "গাইনি",
    "অর্থো": "হাড়", "ইউরো": "মূত্ররোগ", "নেফ্রো": "কিডনি", "পালমো": "বক্ষব্যাধি", "সাইকি": "মানসিক",
    "গ্যাস্ট্রো": "পরিপাকতন্ত্র", "অনকো": "ক্যান্সার", "সার্জ": "সার্জারি", "সার্জন": "সার্জারি",
    "ঠান্ডা": "সর্দি-কাশি জ্বর","ঠাণ্ডা": "সর্দি-কাশি জ্বর", "সর্দি": "সর্দি-কাশি", "বাচ্চা": "শিশু শিশুর শিশুদের",
    "ছেলে": "শিশু", "মেয়ের": "শিশু", "হার্ট": "হৃদরোগ হার্টের", "প্রেশার": "রক্তচাপ", "সুগার": "ডায়াবেটিস",
    "পেট": "পেট গ্যাস্ট্রিক", "চোখ": "চক্ষু", "কান": "কানে", "গলা": "গলা টনসিল", "দাঁত": "দন্ত",
    "চামড়া": "চর্ম", "চুলকানি": "চর্ম", "হাঁটু": "জোড়া হাড়", "কোমর": "কোমর", "প্রেগন্যান্ট": "গাইনি গর্ভকালীন",
    "fever": "জ্বর", "cold": "সর্দি-কাশি", "child": "শিশু", "heart": "হৃদরোগ", "tooth": "দন্ত", "eye": "চক্ষু",
}


def find_doctors(business: str, query: str, limit: int = 3) -> dict:
    """Best-matching active doctors for a problem, department or name (for agents that cannot hold the whole
    directory in their context, like the local model). Bangla-aware: 'মাথা' matches 'মাথাব্যথা'."""
    import rag
    q = (query or "").strip().lower()
    words = {w for w in rag.tokens(q) if len(w) >= 2} | {w for w in re.split(r"[\s,।?!.]+", q) if len(w) >= 2}
    words -= _FIND_STOPWORDS
    for w in list(words):                    # everyday words → the words doctors' lists use
        for key, extra in _FIND_SYNONYMS.items():
            if w.startswith(key):
                words |= set(extra.split())
    scored = []
    for d in doctors(business, active_only=True):
        dept, exp, name = (d["department"] or "").lower(), (d["expertise"] or "").lower(), (d["name"] or "").lower()
        exp_words = set(re.split(r"[\s,।/()\-]+", exp))
        dept_words = [x for x in re.split(r"[\s,()/\-]+", dept) if len(x) >= 3]
        score = (sum(2 for w in words if len(w) >= 3 and any(x.startswith(w) or w.startswith(x) for x in dept_words))
                 + sum(2 if w in exp_words else 1 for w in words if len(w) >= 3 and w in exp)
                 + sum(3 for w in words if len(w) >= 3 and w in name.replace("ডা.", "")))
        if score:
            scored.append((score, d))
    scored.sort(key=lambda x: -x[0])
    found = [{"doctor_id": d["id"], "name": d["name"], "department": d["department"], "treats": d["expertise"],
              "fee": d["fee"], "sits": schedule_summary(d["schedule"])} for _, d in scored[:limit]]
    out: dict = {"doctors": found}
    if not found:
        out["note"] = "No doctor matched. Departments: " + ", ".join(departments(business))
    return out


FIND_DOCTORS_DECL = {
    "name": "find_doctors",
    "description": ("Find doctors for the caller's problem, a department or a doctor's name. Returns doctor_id, "
                    "department, what they treat, fee and the days/hours they sit. Call it before "
                    "check_availability whenever you do not know the doctor_id."),
    "parameters": {"type": "OBJECT", "properties": {
        "query": {"type": "STRING", "description": "The problem in the caller's words (e.g. 'মাথা ব্যথা'), "
                                                   "a department (e.g. 'Cardiology') or a doctor's name"}},
        "required": ["query"]},
}


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

def _purge_expired_holds() -> None:
    db.execute("DELETE FROM appointments WHERE status = 'held' AND hold_expires < ?",
               (_utc_iso(dt.datetime.now(dt.timezone.utc)),))


def _taken(doctor_id: int, day: dt.date) -> set[str]:
    rows = db.query("SELECT start_time FROM appointments WHERE doctor_id = ? AND appt_date = ? "
                    "AND status IN ('held', 'booked')", (doctor_id, day.isoformat()))
    return {r["start_time"] for r in rows}


def slots_for_day(doc: dict, day: dt.date, now: dt.datetime | None = None) -> list[str]:
    """Free 'HH:MM' start times for one doctor on one day."""
    now = now or now_local()
    if day < now.date() or day.isoformat() in _leave_dates(doc["leave_dates"]):
        return []
    step = int(doc["slot_minutes"] or 15)
    taken = _taken(doc["id"], day)
    earliest = (now.hour * 60 + now.minute + LEAD_MINUTES) if day == now.date() else -1
    free = []
    for weekday, start, end in parse_schedule(doc["schedule"]):
        if weekday != day.weekday():
            continue
        t = _minutes(start)
        while t + step <= _minutes(end):
            hhmm = _hhmm(t)
            if t >= earliest and hhmm not in taken:
                free.append(hhmm)
            t += step
    return sorted(set(free))


def availability(doctor_id: int, date: str | None = None, part: str | None = None, limit: int = 4) -> dict:
    """Next free slots. With `date`: that day first; if it is full, the next days are offered."""
    doc = doctor(int(doctor_id))
    if not doc or not doc["active"]:
        raise BookingError("Unknown doctor.")
    _purge_expired_holds()
    now = now_local()
    wanted = _parse_date(date)
    part = _part(part)
    start = max(wanted or now.date(), now.date())
    result, note = [], ""
    for offset in range(SEARCH_DAYS):
        day = start + dt.timedelta(days=offset)
        all_free = slots_for_day(doc, day, now)
        free = [t for t in all_free if not part or part_of_day(t) == part]
        if offset == 0 and part and not free and all_free:
            # The asked day has time, just not in that part of the day: tell the agent, it can offer both.
            note = (f"No {part} slot on {date_label(day)}; other free times that day: "
                    + ", ".join(time_label(t) for t in all_free[:limit]) + ".")
        if free:
            if wanted and day != wanted and not note:
                note = f"No free slot on {date_label(wanted)}; the next free day is {date_label(day)}."
            result += [{"date": day.isoformat(), "time": t, "label": f"{date_label(day)}, {time_label(t)}"}
                       for t in free[:limit]]
            break
    if not result and part:
        # This doctor never sits at that part of the day (or it is full): offer the nearest other times instead.
        other = availability(doctor_id, date, None, limit)
        other["note"] = (f"{doc['name']} has no free {part} slot in the next {SEARCH_DAYS} days; "
                         "the nearest free times at another part of the day are listed.")
        return other
    if not result:
        note = f"No free slot in the next {SEARCH_DAYS} days."
    return {"doctor_id": doc["id"], "doctor": doc["name"], "department": doc["department"], "fee": doc["fee"],
            "slot_minutes": doc["slot_minutes"], "slots": result, "note": note}


# ---------------------------------------------------------------------------
# Holds and bookings
# ---------------------------------------------------------------------------

def clean_phone(raw: str) -> str:
    """Normalised mobile number, or BookingError. Bangladesh: +8801[3-9]XXXXXXXX; others: 8-15 digits."""
    from audio import normalize_phone_number
    bn = str(raw or "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    try:
        phone = normalize_phone_number(bn)
    except ValueError:
        raise BookingError("A valid mobile number is needed to book.")
    digits = phone.lstrip("+")
    if phone.startswith("+880"):
        if not re.fullmatch(r"\+8801[3-9]\d{8}", phone):
            raise BookingError("That is not a valid Bangladeshi mobile number (01XXXXXXXXX).")
    elif not 8 <= len(digits) <= 15:
        raise BookingError("A valid mobile number is needed to book.")
    return phone


def _is_unique_violation(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return "unique" in text or "duplicate" in text or "integrity" in text


def _check_slot(doc: dict, day: dt.date, hhmm: str) -> None:
    if hhmm not in slots_for_day(doc, day):
        raise BookingError(f"{date_label(day)} {time_label(hhmm)} is not a free slot for {doc['name']}.")


def hold_slot(doctor_id: int, date: str, time: str, hold_ref: str, business: str) -> dict:
    """Reserve a slot for HOLD_MINUTES while the patient's details are collected."""
    doc = doctor(int(doctor_id))
    if not doc or not doc["active"]:
        raise BookingError("Unknown doctor.")
    day, hhmm = _parse_date(date), _parse_hhmm(time)
    _purge_expired_holds()
    existing = db.query_one("SELECT id FROM appointments WHERE doctor_id = ? AND appt_date = ? AND start_time = ? "
                            "AND status = 'held' AND hold_ref = ?", (doc["id"], day.isoformat(), hhmm, hold_ref))
    if existing:
        return {"status": "held", "hold_id": existing["id"], "minutes": HOLD_MINUTES}
    _check_slot(doc, day, hhmm)
    expires = _utc_iso(dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=HOLD_MINUTES))
    try:
        hold_id = db.insert_returning_id(
            "INSERT INTO appointments (business, doctor_id, appt_date, start_time, status, hold_expires, hold_ref, "
            "source) VALUES (?, ?, ?, ?, 'held', ?, ?, 'call')",
            (business, doc["id"], day.isoformat(), hhmm, expires, hold_ref))
    except Exception as exc:
        if _is_unique_violation(exc):
            raise BookingError("That slot was just taken by someone else.")
        raise
    return {"status": "held", "hold_id": hold_id, "minutes": HOLD_MINUTES,
            "slot": f"{date_label(day)}, {time_label(hhmm)}", "doctor": doc["name"]}


def release_holds(hold_ref: str) -> None:
    db.execute("DELETE FROM appointments WHERE status = 'held' AND hold_ref = ?", (hold_ref,))


def _serial(doctor_id: int, day: str, hhmm: str) -> int:
    row = db.query_one("SELECT COUNT(*) AS n FROM appointments WHERE doctor_id = ? AND appt_date = ? "
                       "AND status = 'booked' AND start_time <= ?", (doctor_id, day, hhmm))
    return int((row or {}).get("n") or 0)


def book(doctor_id: int, date: str, time: str, patient_name: str, patient_phone: str, *, business: str,
         hold_ref: str = "", source: str = "call", call_id: int | None = None, notes: str = "") -> dict:
    """Confirm a booking: turns this caller's hold into a booking, or books a free slot directly."""
    doc = doctor(int(doctor_id))
    if not doc or not doc["active"]:
        raise BookingError("Unknown doctor.")
    name = (patient_name or "").strip()
    if len(name) < 2:
        raise BookingError("The patient's name is needed to book.")
    phone = clean_phone(patient_phone)
    day, hhmm = _parse_date(date), _parse_hhmm(time)
    _purge_expired_holds()
    # One booking per patient per doctor per day. Families often share one phone, so the name must match too.
    same_patient = " ".join(name.lower().split())
    for other in db.query("SELECT id, start_time, patient_name FROM appointments WHERE doctor_id = ? AND "
                          "appt_date = ? AND patient_phone = ? AND status = 'booked'",
                          (doc["id"], day.isoformat(), phone)):
        if " ".join((other["patient_name"] or "").lower().split()) == same_patient:
            raise BookingError(
                f"{other['patient_name']} already has a booking with {doc['name']} on {date_label(day)} at "
                f"{time_label(other['start_time'])} (serial {_serial(doc['id'], day.isoformat(), other['start_time'])}). "
                "Ask whether to keep that one; to change the time, cancel it first.")
    held = db.query_one("SELECT id FROM appointments WHERE doctor_id = ? AND appt_date = ? AND start_time = ? "
                        "AND status = 'held' AND hold_ref = ?", (doc["id"], day.isoformat(), hhmm, hold_ref)) \
        if hold_ref else None
    if held:
        db.execute("UPDATE appointments SET status = 'booked', patient_name = ?, patient_phone = ?, hold_expires = NULL, "
                   "source = ?, call_id = ?, notes = ? WHERE id = ? AND status = 'held'",
                   (name, phone, source, call_id, notes, held["id"]))
        appt_id = held["id"]
    else:
        _check_slot(doc, day, hhmm)
        try:
            appt_id = db.insert_returning_id(
                "INSERT INTO appointments (business, doctor_id, appt_date, start_time, patient_name, patient_phone, "
                "status, source, call_id, notes) VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?)",
                (business, doc["id"], day.isoformat(), hhmm, name, phone, source, call_id, notes))
        except Exception as exc:
            if _is_unique_violation(exc):
                raise BookingError("That slot was just taken by someone else.")
            raise
    row = db.query_one("SELECT status FROM appointments WHERE id = ?", (appt_id,))
    if not row or row["status"] != "booked":
        raise BookingError("The booking could not be saved. Please choose the slot again.")
    if hold_ref:
        release_holds(hold_ref)                         # free any other slot this caller was holding
    return {"status": "booked", "appointment_id": appt_id, "serial": _serial(doc["id"], day.isoformat(), hhmm),
            "doctor": doc["name"], "department": doc["department"], "fee": doc["fee"],
            "date": day.isoformat(), "time": hhmm, "when": f"{date_label(day)}, {time_label(hhmm)}",
            "patient_name": name, "patient_phone": phone}


def find_appointments(phone: str, business: str | None = None) -> list[dict]:
    try:
        phone = clean_phone(phone)
    except BookingError:
        return []
    today = now_local().date().isoformat()
    sql = ("SELECT a.*, d.name AS doctor, d.department FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
           "WHERE a.patient_phone = ? AND a.status = 'booked' AND a.appt_date >= ?")
    params: tuple = (phone, today)
    if business:
        sql += " AND a.business = ?"
        params += (business,)
    return db.query(sql + " ORDER BY a.appt_date, a.start_time", params)


def cancel(appointment_id: int, phone: str | None = None) -> dict:
    row = db.query_one("SELECT * FROM appointments WHERE id = ?", (int(appointment_id),))
    if not row or row["status"] != "booked":
        raise BookingError("No active appointment with that number.")
    if phone and clean_phone(phone) != row["patient_phone"]:
        raise BookingError("That appointment belongs to another phone number.")
    db.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ?", (row["id"],))
    return {"status": "cancelled", "appointment_id": row["id"]}


def set_status(appointment_id: int, status: str) -> None:
    if status not in ("booked", "cancelled", "completed", "no_show"):
        raise BookingError("Bad status.")
    db.execute("UPDATE appointments SET status = ? WHERE id = ?", (status, int(appointment_id)))


def appointments(business: str, date_from: str, date_to: str | None = None, doctor_id: int | None = None,
                 include_cancelled: bool = True) -> list[dict]:
    sql = ("SELECT a.*, d.name AS doctor, d.department FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
           "WHERE a.business = ? AND a.appt_date >= ? AND a.status <> 'held'")
    params: tuple = (business, date_from)
    if date_to:
        sql += " AND a.appt_date <= ?"
        params += (date_to,)
    if doctor_id:
        sql += " AND a.doctor_id = ?"
        params += (int(doctor_id),)
    if not include_cancelled:
        sql += " AND a.status <> 'cancelled'"
    rows = db.query(sql + " ORDER BY a.appt_date, a.start_time, d.name", params)
    for r in rows:
        r["when"] = f"{date_label(dt.date.fromisoformat(r['appt_date']))}, {time_label(r['start_time'])}"
    return rows


def booking_problem(doc: dict, appt_date: str, start_time: str) -> str:
    """Why an existing booking no longer fits the doctor's current hours ('' if it still fits)."""
    if not doc["active"]:
        return "Doctor is switched off"
    if appt_date in _leave_dates(doc["leave_dates"]):
        return "Doctor is on leave that day"
    try:
        rows = parse_schedule(doc["schedule"])
    except BookingError:
        return ""
    weekday, t = dt.date.fromisoformat(appt_date).weekday(), _minutes(start_time)
    if not any(w == weekday and _minutes(a) <= t < _minutes(b) for w, a, b in rows):
        return "Outside the doctor's hours"
    return ""


def schedule_conflicts(doctor_id: int) -> list[dict]:
    """Upcoming bookings of one doctor that a leave day or an hours change has made invalid."""
    doc = doctor(int(doctor_id))
    if not doc:
        return []
    out = []
    for r in appointments(doc["business"], now_local().date().isoformat(), doctor_id=doc["id"],
                          include_cancelled=False):
        if r["status"] == "booked":
            problem = booking_problem(doc, r["appt_date"], r["start_time"])
            if problem:
                out.append({**r, "problem": problem})
    return out


# ---------------------------------------------------------------------------
# Agent tools (Gemini Live function calling)
# ---------------------------------------------------------------------------

TOOL_DECLARATIONS = [
    {"name": "check_availability",
     "description": "Free appointment slots of one doctor. Call it as soon as the doctor is known.",
     "parameters": {"type": "OBJECT", "properties": {
         "doctor_id": {"type": "INTEGER", "description": "doctor_id from the DOCTORS list"},
         "date": {"type": "STRING", "description": "Wanted day as YYYY-MM-DD; omit for the earliest free day"},
         "part_of_day": {"type": "STRING", "description": (
             "morning (সকাল, before 12), noon (দুপুর, 12-3 PM), afternoon (বিকেল, 3-6 PM) or evening "
             "(সন্ধ্যা/রাত, after 6 PM); omit for any time")}},
         "required": ["doctor_id"]}},
    {"name": "hold_slot",
     "description": "Reserve the slot the caller just chose, for a few minutes, while you ask the patient's name.",
     "parameters": {"type": "OBJECT", "properties": {
         "doctor_id": {"type": "INTEGER"}, "date": {"type": "STRING", "description": "YYYY-MM-DD"},
         "time": {"type": "STRING", "description": "HH:MM, 24 hour"}},
         "required": ["doctor_id", "date", "time"]}},
    {"name": "book_appointment",
     "description": "Confirm and save the appointment. Only after the caller has agreed to the doctor, day, time "
                    "and given the patient's name.",
     "parameters": {"type": "OBJECT", "properties": {
         "doctor_id": {"type": "INTEGER"}, "date": {"type": "STRING", "description": "YYYY-MM-DD"},
         "time": {"type": "STRING", "description": "HH:MM, 24 hour"},
         "patient_name": {"type": "STRING"},
         "patient_phone": {"type": "STRING", "description": "Mobile number; omit to use the caller's number"}},
         "required": ["doctor_id", "date", "time", "patient_name"]}},
    {"name": "find_my_appointments",
     "description": "Upcoming appointments of a phone number (the caller's number if omitted).",
     "parameters": {"type": "OBJECT", "properties": {"phone": {"type": "STRING"}}}},
    {"name": "cancel_appointment",
     "description": "Cancel one of the caller's appointments (appointment_id from find_my_appointments), "
                    "only after the caller confirms.",
     "parameters": {"type": "OBJECT", "properties": {"appointment_id": {"type": "INTEGER"}},
                    "required": ["appointment_id"]}},
]
TOOL_NAMES = {t["name"] for t in TOOL_DECLARATIONS}
SLOW_TOOLS = {"check_availability"}        # get an instant "checking" filler (searches are slow-ish too)


def new_hold_ref() -> str:
    return secrets.token_hex(8)


def run_tool(name: str, args: dict, ctx: dict) -> dict:
    """ctx: {"business", "caller_phone", "call_id", "hold_ref"}. Always returns a JSON-able dict."""
    args = args or {}
    business = ctx.get("business") or "default"
    try:
        if name == "find_doctors":
            return find_doctors(business, args.get("query", ""))
        if name == "check_availability":
            return availability(args.get("doctor_id"), args.get("date"), args.get("part_of_day"))
        if name == "hold_slot":
            return hold_slot(args.get("doctor_id"), args.get("date"), args.get("time"), ctx["hold_ref"], business)
        if name == "book_appointment":
            phone = args.get("patient_phone") or ctx.get("caller_phone") or ""
            return book(args.get("doctor_id"), args.get("date"), args.get("time"), args.get("patient_name"), phone,
                        business=business, hold_ref=ctx.get("hold_ref", ""), call_id=ctx.get("call_id"))
        if name == "find_my_appointments":
            rows = find_appointments(args.get("phone") or ctx.get("caller_phone") or "", business)
            return {"appointments": [{"appointment_id": r["id"], "doctor": r["doctor"],
                                      "when": f"{date_label(dt.date.fromisoformat(r['appt_date']))}, "
                                              f"{time_label(r['start_time'])}"} for r in rows]}
        if name == "cancel_appointment":
            return cancel(args.get("appointment_id"), ctx.get("caller_phone") or None)
        return {"error": f"unknown tool {name}"}
    except BookingError as exc:
        return {"status": "failed", "error": str(exc)}
    except (TypeError, ValueError) as exc:
        return {"status": "failed", "error": f"bad arguments: {exc}"}


def call_facts(caller_phone: str = "") -> str:
    """What changes during a day: the clock and the caller (sent with each turn when the prompt is cached)."""
    return (f"Time now: {now_local().strftime('%H:%M')} Bangladesh time."
            + (f" The caller's phone number is {caller_phone}." if caller_phone else ""))


def agent_instructions(business: str, caller_phone: str = "", compact: bool = False, stable: bool = False) -> str:
    """The booking part of the agent's instructions: today, the caller, the doctors and the rules.
    compact=True (small local models): departments only — the agent looks doctors up with find_doctors.
    stable=True: leave out the clock and the caller (see call_facts), so the text is the same all day
    and a local model can reuse its cached prompt across turns and calls."""
    directory = doctor_directory(business)
    if not directory:
        return ""
    now = now_local()
    if compact:
        doctors_part = ("\n\nDEPARTMENTS: " + ", ".join(departments(business))
                        + "\nYou do NOT have the doctor list in memory: call find_doctors with the caller's problem "
                          "(or a department / doctor name) to get doctor_id, days and fee. Never guess a doctor_id, "
                          "a doctor's name or their days.")
    else:
        doctors_part = "\n\nDOCTORS (use doctor_id in the booking tools):\n" + directory
    return (
        f"\n\nTODAY is {WEEKDAY_NAMES[now.weekday()]} {now.date().isoformat()} ({WEEKDAY_BN[now.weekday()]})"
        + ("" if stable else f", time {now.strftime('%H:%M')} Bangladesh time")
        + ". Work out dates like 'কাল', 'পরশু' or 'রবিবার' from this."
        + "\nNEXT DAYS: " + ", ".join(
            f"{'কাল ' if i == 1 else 'পরশু ' if i == 2 else ''}{WEEKDAY_BN[d.weekday()]} = {d.isoformat()}"
            for i, d in ((i, now.date() + dt.timedelta(days=i)) for i in range(1, 8)))
        + (f"\nThe caller's phone number is {caller_phone}." if caller_phone and not stable else "")
        + doctors_part
        + "\n\nAPPOINTMENT BOOKING — follow these steps, keep the conversation moving, never leave silence:\n"
        + ("1. Find the right doctor: call find_doctors with the caller's problem, then suggest the best match "
           "(never diagnose). If unclear, ask one short question.\n" if compact else
           "1. Find the right doctor. From symptoms suggest a department/doctor from the list (never diagnose). "
           "If unclear, ask one short question.\n")
        + ("2. As soon as the doctor is known, call check_availability right away (say nothing before it) "
           if compact else
           "2. As soon as the doctor is known, say a short 'জি, দেখছি কখন খালি আছে…' and call check_availability ")
        + "— if the caller named a day (আজ, কাল, রবিবার…) ALWAYS pass it as date (YYYY-MM-DD). Offer at most two "
          "or three slots in one sentence, using the day the tool returned.\n"
          "3. When the caller picks a slot, IMMEDIATELY call hold_slot WITHOUT saying anything first (it takes a few "
          "milliseconds). Only after it returns 'held', say this ONCE — never repeat it in the same turn — asking "
          "BOTH questions together so the caller can answer at once:'সময়টা আপনার জন্য ধরে রাখছি। অ্যাপয়েন্টমেন্টটা কার নামে হবে? "
          "আর যোগাযোগের জন্য এই নম্বরটাই রাখবো, নাকি অন্য কোনো নম্বর দেবেন?' (if no caller number is known, ask "
          "for the patient's mobile number instead). A held slot is NOT booked yet: never say বুক হয়ে গেছে / বুক "
          "করে রাখলাম / কনফার্ম at this point.\n"
          "4. Collect the name and the number. The caller may say both in one sentence — take both. If they give "
          "only one, ask only for the missing one. 'এই নম্বরেই' / 'হ্যাঁ, এটাই' means keep the caller's number. A new "
          "number must be a Bangladeshi mobile number: 11 digits starting with 01. If digits are missing or unclear, "
          "ask them to say it again slowly.\n"
          "5. CONFIRM: read everything back in ONE question and wait — doctor, day, time, patient name and the phone "
          "number. Read a NEW number digit by digit in Bangla in groups (e.g. 'শূন্য এক সাত, এক এক, দুই দুই তিন, তিন "
          "চার চার'); for the caller's own number just say 'এই নম্বরে'. Example: 'তাহলে নিশ্চিত করছি — ডা. রহমান, "
          "রবিবার সকাল ১০টা ১৫, রোগী আব্দুল করিম, নম্বর এই নম্বরেই। ঠিক আছে?'. Do NOT call book_appointment before "
          "the caller says yes. If they correct the name, number or time, fix it and read it back again.\n"
          "6. The moment the caller says yes (হ্যাঁ / ঠিক আছে / জি / করে দিন), call book_appointment right away "
          "with no extra words first; pass patient_phone ONLY if they gave a different number.\n"
          "7. Say the appointment is booked ONLY after book_appointment returns status 'booked'. Then, in this order: "
          "thank them ('ধন্যবাদ, আপনার অ্যাপয়েন্টমেন্ট কনফার্ম হয়েছে'), give the serial number, day, time and fee, "
          "and ask them to please come on time — about 15 minutes early ('দয়া করে সময়মতো, ১৫ মিনিট আগে চলে "
          "আসবেন'). Then ask if they need anything else. If a tool returns 'failed', explain briefly and offer the "
          "next free slot — never pretend it worked.\n"
          "8. Existing appointments: find_my_appointments; cancel only after the caller confirms.\n"
        + ("DOCTOR DAYS AND TIMES: find_doctors returns each doctor's days ('sits') — answer 'কবে বসেন?' from it, "
           "and use check_availability for free times. If the asked day has no doctor, say who sits on the "
           "nearest day.\n" if compact else
           "DOCTOR DAYS AND TIMES: the DOCTORS list above has every doctor's days ('sits:') — answer 'কবে বসেন?' "
           "from it directly, and use check_availability for free times. Never use search_knowledge for a doctor's "
           "schedule, and never say a schedule is unknown when it is in the list. If the asked day has no doctor, "
           "say who sits on the nearest day.\n")
        + "EMERGENCY: if the caller describes severe chest pain happening now, breathing difficulty, "
          "unconsciousness, heavy bleeding or stroke signs, say ONCE that they should go to the emergency "
          "department or call 999 now. If they then say it is not an emergency or still want an appointment, "
          "book it normally with the right specialist — do not repeat the warning."
    )
