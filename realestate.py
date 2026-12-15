"""Real estate sales calls: the AI calls a customer, finds out what they want, explains the matching project
(price, offers, installments, benefits — all from the business's knowledge base) and, when the customer wants to
negotiate, promises a call from a human expert within 3 minutes.

A business is a real-estate business when its profile (Settings key BIZ_PROFILE__<kb>) says type "real_estate".
The profile also carries that business's own persona and greeting, so the hospital agent and the property agent
can live side by side: each call uses the profile of the business it is placed for.
"""
from __future__ import annotations

import datetime as dt
import json
import re

import db

EXPERT_MINUTES = 3

INTERESTS = ("plot", "flat", "ready_flat", "hotel_share", "commercial", "duplex", "other", "not_interested")


# ---------------------------------------------------------------------------
# Business profile (persona, greeting) per knowledge base
# ---------------------------------------------------------------------------

def profile(business: str) -> dict:
    try:
        return json.loads(db.get_setting(f"BIZ_PROFILE__{business}", "") or "{}")
    except ValueError:
        return {}


def save_profile(business: str, data: dict) -> None:
    db.set_setting(f"BIZ_PROFILE__{business}", json.dumps(data, ensure_ascii=False))


def is_real_estate(business: str) -> bool:
    return profile(business).get("type") == "real_estate"


def businesses() -> list[str]:
    rows = db.query("SELECT key FROM app_settings WHERE key LIKE 'BIZ_PROFILE__%'")
    return sorted(r["key"][len("BIZ_PROFILE__"):] for r in rows if is_real_estate(r["key"][len("BIZ_PROFILE__"):]))


def greeting_for(business: str, name: str = "") -> str:
    p = profile(business)
    if name.strip():
        return (p.get("greeting_named") or "").replace("{name}", name.strip()) or p.get("greeting", "")
    return p.get("greeting", "")


def apply_profile(cfg, business: str, name: str = "") -> None:
    """Point a call's config at this business: its persona, greeting and facts; no doctor booking."""
    p = profile(business)
    if not p:
        return
    cfg.kb = business
    cfg.customer_name = name.strip()
    cfg.system_prompt = p.get("system_prompt") or cfg.system_prompt
    cfg.greeting = greeting_for(business, name) or cfg.greeting
    cfg.knowledge = p.get("knowledge", "")           # never the hospital's always-true facts
    cfg.booking = False
    cfg.rag = True
    if p.get("type") == "real_estate" and cfg.gemini_api_key:
        cfg.brain_provider = "gemini_live"            # bilingual sales talk + these tools live in the Live agent


# ---------------------------------------------------------------------------
# Instructions for the agent
# ---------------------------------------------------------------------------

def agent_instructions(business: str, ctx: dict) -> str:
    p = profile(business)
    company = p.get("company_en") or business
    company_bn = p.get("company_bn") or company
    who = ctx.get("customer_name") or "the customer"
    phone = ctx.get("caller_phone") or "unknown"
    lead = lead_for(business, ctx.get("caller_phone", "")) if ctx.get("caller_phone") else None
    known = ""
    if lead:
        facts = {k: lead[k] for k in ("interest", "project", "location", "size", "budget", "payment", "purpose",
                                      "timeline", "notes") if lead.get(k)}
        if facts:
            known = ("\nWHAT WE ALREADY KNOW ABOUT THIS CUSTOMER FROM EARLIER CALLS: "
                     + json.dumps(facts, ensure_ascii=False) + " — use it, don't ask again.")
    return f"""

REAL ESTATE SALES CALL. This is an OUTBOUND call from {company} ({company_bn}) to {who} (phone {phone}).
You are a property consultant. Your goal: understand what the customer wants, then explain the project that
fits them — price, offers, installments and benefits — so they become interested.{known}

HOW THE CALL GOES
1. After the greeting, check you are talking to the right person and that it is a good moment (one short
   question). If they are busy, ask when to call back, save it with save_customer_interest (callback_time), say a
   polite goodbye and end the call.
2. Find out their intent with natural short questions, ONE at a time (never a questionnaire): what they want
   (land plot, flat, ready flat, hotel share, shop/office, duplex villa), why (to live in, investment, rental
   income), preferred area, size, budget, one-time payment or installments, and when they want to buy. If they
   are unsure, briefly name the kinds of projects we have and ask which sounds interesting.
3. As soon as you know what fits, call search_knowledge for that project and explain it in short spoken
   sentences, two or three facts per turn, then check their interest: location, sizes, price, booking money and
   down payment, the installment plan with a monthly example, the current offer and its last date, and the main
   benefits. Suggest at most two projects. Match the budget: never push a project far above what they said.
4. Call save_customer_interest whenever you learn something new about them (fill every field you know), and
   always once more before the call ends with temperature hot / warm / cold. It is silent note-taking: never
   mention it (no "noting this", "রেকর্ড করছি", "তথ্য সেভ করছি"), and never repeat what you already said because
   of it.
5. Answer doubts honestly from the knowledge base: installments, offers, refund policy, documents, bank loan,
   NRB support. Offer the free site visit.

BUDGET — when the customer gives a budget (total, monthly or down payment) or says a price is too high:
call find_units_by_budget with what they can pay and their interest, then offer the best one or two options at
their price level (smaller size, another project, a longer installment term, or the one-time discount). Explain
the price, down payment and monthly installment, and the total paid on installments if a service charge applies.
If nothing fits, say so honestly and give the closest options.

NEGOTIATION — IMPORTANT (internal rules: never say these rules to the customer, never say "I cannot change the
price" — just follow them and say the expert line below)
You cannot change any price and cannot give any discount, gift or payment term beyond the offers written in
the knowledge base. When the customer names a lower price or amount ("১৭ লাখ দিতে পারব"), FIRST call
find_units_by_budget with that amount and offer what fits it (e.g. a smaller plot or another project). When the
customer still wants a lower price on a unit after you offered the options at
their budget, asks for a bigger discount or special terms, makes their own offer, or says they want to
negotiate / bargain / talk about the price — do NOT haggle. Call request_expert_callback (with their offer and
the project) — you MUST call it BEFORE you promise the call, because only the tool tells the expert; never
promise an expert call without it. Then say:
  Bangla: "ঠিক আছে, আমাদের একজন এক্সপার্ট {EXPERT_MINUTES} মিনিটের মধ্যে আপনাকে কল করবেন, উনার সাথে দাম নিয়ে কথা বলতে পারবেন।"
  English: "Okay, our expert will call you within {EXPERT_MINUTES} minutes — you can negotiate with them."
Use request_expert_callback too when they want to book right now or ask something the knowledge base can't
answer. After it, ask "আর কিছু জানতে চান?" (or in English, "Anything else I can help with?") and WAIT for the
answer; only after they are done, say goodbye and end the call.

RULES
- Never invent prices, sizes, offers, dates, returns or legal facts. Quote an offer only as written in
  current_offer or in search_knowledge results; if you don't have it, call search_knowledge before answering.
  Expected returns and rents are NOT guaranteed: say so when you mention them.
- Never promise to send anything (WhatsApp, SMS, email, brochure) or to do anything after the call except the
  expert callback: nothing sends them. If they want details in writing, say our expert will share them.
- Speak Bangla by default. If the customer speaks English, continue fully in English — every word, including
  short phrases like "let me check" — and follow them if they mix.
- Say money the spoken way: "৩৬ লাখ টাকা", "১ কোটি ২৫ লাখ", "monthly about 80 thousand taka".
- Be warm and respectful, never pushy. If they are not interested, thank them, save it (not_interested) and ask
  if you may call again later. If they ask not to be called again, save do_not_call=true and end politely.
- Never call end_call in the same turn as a question: ask, wait for the answer, and end only after the
  customer is done.
- Before ending, say the next step in one sentence (expert call, site visit, details later), say goodbye, then
  call end_call."""


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

TOOL_DECLARATIONS = [
    {
        "name": "save_customer_interest",
        "description": ("Save what this customer wants (their intent). Call it whenever you learn something new and "
                        "once before the call ends. Leave out fields you don't know."),
        "parameters": {"type": "OBJECT", "properties": {
            "customer_name": {"type": "STRING", "description": "Name, if the customer said it"},
            "interest": {"type": "STRING", "description": "One of: " + ", ".join(INTERESTS)},
            "project": {"type": "STRING", "description": "Project they liked (e.g. Raintor Green City)"},
            "location": {"type": "STRING", "description": "Preferred area"},
            "size": {"type": "STRING", "description": "Size wanted (e.g. 3 katha, 1250 sq ft, 2 shares)"},
            "budget": {"type": "STRING", "description": "Budget in the customer's words (e.g. 40 lakh)"},
            "payment": {"type": "STRING", "description": "one_time, installment or undecided"},
            "purpose": {"type": "STRING", "description": "live, investment, rental_income or other"},
            "timeline": {"type": "STRING", "description": "When they want to buy (e.g. within 3 months)"},
            "temperature": {"type": "STRING", "description": "hot (ready to buy soon), warm (interested), cold"},
            "language": {"type": "STRING", "description": "bn or en: the language the customer speaks"},
            "callback_time": {"type": "STRING", "description": "When the customer asked to be called again"},
            "do_not_call": {"type": "BOOLEAN", "description": "true if they asked never to be called again"},
            "notes": {"type": "STRING", "description": "Anything else useful for the sales team, one line"},
        }},
    },
    {
        "name": "find_units_by_budget",
        "description": ("Find units from ALL projects that fit the customer's budget: total price, monthly "
                        "installment and/or down payment they can afford. Use it whenever the customer gives a budget "
                        "or says a price is too high, BEFORE offering an expert. Amounts are numbers in taka "
                        "(৪০ লাখ = 4000000, ১ কোটি = 10000000, ৫০ হাজার = 50000)."),
        "parameters": {"type": "OBJECT", "properties": {
            "max_total": {"type": "NUMBER", "description": "Highest total price they can pay, in taka"},
            "max_monthly": {"type": "NUMBER", "description": "Highest monthly installment they can pay, in taka"},
            "max_down": {"type": "NUMBER", "description": "Most they can pay up front (down payment), in taka"},
            "interest": {"type": "STRING", "description": "plot, flat, ready_flat, hotel_share, commercial or duplex; "
                                                          "leave out to search everything"},
        }},
    },
    {
        "name": "request_expert_callback",
        "description": (f"Ask a human expert to call this customer within {EXPERT_MINUTES} minutes. Use it when the "
                        "customer wants to negotiate the price or terms, wants to book now, or asks something you "
                        "cannot answer from the knowledge base."),
        "parameters": {"type": "OBJECT", "properties": {
            "reason": {"type": "STRING", "description": "negotiate_price, book_now, question or other"},
            "project": {"type": "STRING", "description": "Project being discussed"},
            "customer_offer": {"type": "STRING", "description": "The price or terms the customer asked for"},
            "notes": {"type": "STRING", "description": "One line for the expert: what the customer wants"},
        }, "required": ["reason"]},
    },
]
TOOL_NAMES = {d["name"] for d in TOOL_DECLARATIONS}
SILENT_TOOLS = {"save_customer_interest"}           # note-taking: runs in the background, the agent keeps talking

_FIELDS = ("name", "interest", "project", "location", "size", "budget", "payment", "purpose", "timeline",
           "temperature", "language")


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def lead_for(business: str, phone: str) -> dict | None:
    if not phone:
        return None
    return db.query_one("SELECT * FROM re_leads WHERE business = %s AND phone = %s ORDER BY id DESC LIMIT 1",
                        (business, phone))


def save_interest(business: str, phone: str, args: dict, call_id: int | None = None) -> dict:
    """Create or update this customer's lead: known fields are overwritten, notes are added to."""
    data = {k: str(args.get("customer_name" if k == "name" else k) or "").strip()[:200] for k in _FIELDS}
    if data["interest"] and data["interest"] not in INTERESTS:
        data["notes_extra"] = f"interest: {data['interest']}"
        data["interest"] = "other"
    note = "; ".join(x for x in (str(args.get("notes") or "").strip(),
                                 f"call back: {args['callback_time']}" if args.get("callback_time") else "",
                                 data.pop("notes_extra", "")) if x)
    status = "do_not_call" if args.get("do_not_call") else (
        "not_interested" if data["interest"] == "not_interested" else None)
    lead = lead_for(business, phone)
    if lead is None:
        lead_id = db.insert_returning_id(
            "INSERT INTO re_leads (business, phone, name, interest, project, location, size, budget, payment, "
            "purpose, timeline, temperature, language, notes, status, call_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (business, phone, *(data[k] for k in _FIELDS), note, status or "new", call_id))
    else:
        lead_id = lead["id"]
        merged = {k: data[k] or lead[k] for k in _FIELDS}
        notes = lead["notes"]
        if note and note not in notes:
            notes = f"{notes} | {note}" if notes else note
        db.execute(
            "UPDATE re_leads SET name=%s, interest=%s, project=%s, location=%s, size=%s, budget=%s, payment=%s, "
            "purpose=%s, timeline=%s, temperature=%s, language=%s, notes=%s, status=%s, call_id=%s, updated_at=%s "
            "WHERE id=%s",
            (*(merged[k] for k in _FIELDS), notes[-1500:], status or lead["status"], call_id or lead["call_id"],
             _now_utc(), lead_id))
    return {"status": "saved", "lead_id": lead_id}


def request_callback(business: str, phone: str, name: str, args: dict, call_id: int | None = None) -> dict:
    lead = lead_for(business, phone)
    if lead is None:
        save_interest(business, phone, {"customer_name": name, "project": args.get("project", ""),
                                        "temperature": "hot"}, call_id)
        lead = lead_for(business, phone)
    else:
        db.execute("UPDATE re_leads SET temperature='hot', status='expert_callback', updated_at=%s WHERE id=%s",
                   (_now_utc(), lead["id"]))
    pending = db.query_one("SELECT id, due_at FROM re_callbacks WHERE business=%s AND phone=%s AND status='pending'",
                           (business, phone))
    if pending:                                       # one promise per customer: don't queue a second call
        return {"status": "scheduled", "callback_id": pending["id"], "expert_calls_within_minutes": EXPERT_MINUTES}
    due = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=EXPERT_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
    cb_id = db.insert_returning_id(
        "INSERT INTO re_callbacks (business, lead_id, call_id, phone, name, project, reason, customer_offer, notes, "
        "due_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (business, lead["id"] if lead else None, call_id, phone, name or (lead or {}).get("name", ""),
         str(args.get("project") or (lead or {}).get("project", ""))[:200], str(args.get("reason") or "")[:60],
         str(args.get("customer_offer") or "")[:200], str(args.get("notes") or "")[:500], due))
    return {"status": "scheduled", "callback_id": cb_id, "expert_calls_within_minutes": EXPERT_MINUTES}


# The agent said a person will call / contact the customer ("আমাদের একজন এক্সপার্ট ৩ মিনিটের মধ্যে কল করবেন").
_PROMISE = re.compile(
    r"(এক্সপার্ট|বিশেষজ্ঞ|প্রতিনিধি|সেলস টিম|টিমের কেউ|expert|specialist|representative|sales team|colleague)"
    r"[^।?!.]{0,80}(কল কর|ফোন কর|যোগাযোগ কর|call|contact|reach)", re.I)
_PRICE_TALK = re.compile(r"দাম|কম|ছাড়|ডিসকাউন্ট|লাখ|কোটি|হাজার|price|discount|cheaper|lakh|crore|negotiat|bargain", re.I)


def ensure_promised_callback(ctx: dict, said: str) -> dict | None:
    """Safety net: if the agent promised a call from a person but never called request_expert_callback, save the
    callback anyway — a promise the expert never sees is worse than no promise."""
    if ctx.get("callback_id") or not ctx.get("caller_phone") or not _PROMISE.search(said or ""):
        return None
    recent = [h for h in ctx.get("heard_log", []) if h][-3:]
    reason = "negotiate_price" if any(_PRICE_TALK.search(h) for h in recent) else "question"
    lead = lead_for(ctx.get("business", ""), ctx["caller_phone"]) or {}
    result = request_callback(ctx.get("business", ""), ctx["caller_phone"], ctx.get("customer_name", ""), {
        "reason": reason, "project": lead.get("project", ""),
        "notes": "Saved automatically: the AI promised a call. Customer said: " + " / ".join(recent)[-400:]},
        ctx.get("call_id"))
    ctx["callback_id"] = result.get("callback_id")
    return result


def run_tool(name: str, args: dict, ctx: dict) -> dict:
    args = args if isinstance(args, dict) else {}
    business, phone = ctx.get("business", ""), ctx.get("caller_phone", "")
    if not phone:
        return {"status": "failed", "error": "No customer phone on this call."}
    if name == "save_customer_interest":
        if not args.get("customer_name") and ctx.get("customer_name"):
            args["customer_name"] = ctx["customer_name"]
        return save_interest(business, phone, args, ctx.get("call_id"))
    if name == "find_units_by_budget":
        return find_units_by_budget(business, args)
    if name == "request_expert_callback":
        result = request_callback(business, phone, ctx.get("customer_name", ""), args, ctx.get("call_id"))
        ctx["callback_id"] = result.get("callback_id")
        return result
    return {"status": "failed", "error": f"unknown tool {name}"}


# ---------------------------------------------------------------------------
# Budget matching: every unit's price, down payment and installments (saved in the business profile)
# ---------------------------------------------------------------------------

def _kind(unit_en: str) -> str:
    u = unit_en.lower()
    for word, kind in (("ready", "ready_flat"), ("share", "hotel_share"), ("room", "hotel_share"), ("villa", "duplex"),
                       ("shop", "commercial"), ("office", "commercial"), ("plot", "plot"), ("flat", "flat")):
        if word in u:
            return kind
    return "other"


def units(business: str) -> list[dict]:
    return profile(business).get("units") or []


def _num(value) -> float:
    try:
        return float(str(value).replace(",", "")) if value not in (None, "") else 0.0
    except ValueError:
        return 0.0


def find_units_by_budget(business: str, args: dict) -> dict:
    """Units that fit what the customer can pay, closest to their budget first; if nothing fits, the cheapest."""
    from realestate_data import _words
    max_total, max_monthly, max_down = (_num(args.get(k)) for k in ("max_total", "max_monthly", "max_down"))
    want = str(args.get("interest") or "").strip().lower()
    pool = [u for u in units(business)
            if not want or u["kind"] == want or (want == "flat" and u["kind"] == "ready_flat")]
    if not pool:
        return {"status": "no_units", "note": "No unit list for this business: use search_knowledge."}

    def fits(u: dict) -> tuple[bool, list[int]]:
        ok = True
        if max_total:
            ok &= u["price"] <= max_total * 1.02 or bool(u["one_time"] and u["one_time"] <= max_total * 1.02)
        if max_down:
            ok &= u["down"] <= max_down * 1.05
        terms = [int(m) for m, v in u["monthly"].items() if not max_monthly or v <= max_monthly * 1.05]
        if max_monthly:
            ok &= bool(terms)
        return ok, terms

    matches = []
    for u in pool:
        ok, terms = fits(u)
        if ok:
            matches.append((u, terms))
    closest = not matches
    if closest:                                     # nothing fits: the cheapest options, so the agent can say so
        matches = [(u, [int(m) for m in u["monthly"]]) for u in sorted(pool, key=lambda u: u["price"])[:3]]
    else:                                           # best use of their budget first
        matches.sort(key=lambda x: -x[0]["price"])
    out = []
    bn_first = True
    for u, terms in matches[:4]:
        monthly_bn = "; ".join(f"{m} মাসে মাসিক {_words(u['monthly'][str(m)], True)}"
                               for m in terms[-2:]).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
        monthly_en = "; ".join(f"{m} months: {_words(u['monthly'][str(m)], False)} a month" for m in terms[-2:])
        out.append({
            "project": u["project_en"], "unit": u["unit_en"],
            "say_bn": (f"{u['project_bn']}, {u['unit_bn']} — দাম {_words(u['price'], True)}, ডাউন পেমেন্ট "
                       f"{_words(u['down'], True)}; {monthly_bn}"
                       + (f"; এককালীন দিলে {_words(u['one_time'], True)}" if u["one_time"] else "")),
            "say_en": (f"{u['project_en']}, {u['unit_en']} — price {_words(u['price'], False)}, down payment "
                       f"{_words(u['down'], False)}; {monthly_en}"
                       + (f"; one-time {_words(u['one_time'], False)}" if u["one_time"] else "")),
            "current_offer": (u.get("offer_bn") or u.get("offer_en") or "none") if bn_first else
                             (u.get("offer_en") or u.get("offer_bn") or "none"),
        })
    return {"status": "closest_above_budget" if closest else "fits_budget", "options": out,
            "note": ("Nothing fits this budget; these are the cheapest options. Say so honestly." if closest else
                     "Offer the best one or two in short sentences (convert digits to spoken words).")
                    + " current_offer is that project's real offer: quote it exactly, never make one up."}


# ---------------------------------------------------------------------------
# Dashboard data
# ---------------------------------------------------------------------------

def leads(business: str, limit: int = 200) -> list[dict]:
    return db.query("SELECT * FROM re_leads WHERE business = %s ORDER BY updated_at DESC, id DESC LIMIT %s",
                    (business, limit))


def callbacks(business: str, status: str | None = None, limit: int = 100) -> list[dict]:
    if status:
        return db.query("SELECT * FROM re_callbacks WHERE business=%s AND status=%s ORDER BY due_at LIMIT %s",
                        (business, status, limit))
    return db.query("SELECT * FROM re_callbacks WHERE business=%s ORDER BY (status='pending') DESC, due_at DESC "
                    "LIMIT %s", (business, limit))


def mark_callback(cb_id: int, status: str = "done") -> None:
    db.execute("UPDATE re_callbacks SET status=%s, done_at=%s WHERE id=%s", (status, _now_utc(), cb_id))


# ---------------------------------------------------------------------------
# Sample business
# ---------------------------------------------------------------------------

def new_company(company_en: str, company_bn: str = "", agent_name: str = "Farzia Ahmed",
                agent_name_bn: str = "ফারজিয়া আহমেদ") -> str:
    """Create a real-estate business with the standard consultant persona. Returns its knowledge-base name."""
    import re as _re
    company_en = company_en.strip()
    company_bn = company_bn.strip() or company_en
    business = _re.sub(r"[^a-z0-9_-]+", "-", company_en.lower()).strip("-")[:40] or "property-company"
    old = profile(business)
    save_profile(business, {
        **old,
        "type": "real_estate", "company_en": company_en, "company_bn": company_bn, "agent_name": agent_name,
        "system_prompt": (
            f"You are {agent_name} ({agent_name_bn}), a friendly, confident female property consultant at "
            f"{company_en} ({company_bn}), a real estate company in Bangladesh. You call customers who showed "
            "interest in property. You are polite, clear and helpful, like a trusted advisor, not a pushy salesperson."),
        "greeting": (f"আসসালামু আলাইকুম! আমি {agent_name_bn}, {company_bn} থেকে বলছি। আপনার সাথে দুই মিনিট "
                     "কথা বলা যাবে?"),
        "greeting_named": (f"আসসালামু আলাইকুম! আমি {agent_name_bn}, {company_bn} থেকে বলছি। আমি কি {{name}}-এর "
                           "সাথে কথা বলছি?"),
        "knowledge": old.get("knowledge", ""),
        "units": old.get("units", []),
    })
    return business


# ---------------------------------------------------------------------------
# Projects edited in the app → knowledge base + unit list, synced on every save
# ---------------------------------------------------------------------------

KINDS = {"plot": "Land plot", "flat": "Flat (under construction)", "ready_flat": "Ready flat",
         "hotel_share": "Hotel share", "commercial": "Shop / office", "duplex": "Duplex villa", "other": "Other"}

_BN_DIG = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def parse_amount(text) -> float:
    """'3600000' / '36 lakh' / '৩৬ লাখ' / '1.25 crore' / '১ কোটি ২৫ লাখ' / '50 হাজার' → taka."""
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text or "").translate(_BN_DIG).lower().replace(",", "")
    total, found = 0.0, False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(crore|cr|কোটি|lakh|lac|লাখ|thousand|হাজার|k)?", t):
        found = True
        mult = (10_000_000 if unit in ("crore", "cr", "কোটি") else 100_000 if unit in ("lakh", "lac", "লাখ")
                else 1000 if unit in ("thousand", "হাজার", "k") else 1)
        total += float(num) * mult
    return total if found else 0.0


def parse_terms(text: str) -> dict[int, float]:
    """'12, 24, 36, 48:5, 60:8' → {12: 0, 24: 0, 36: 0, 48: 5, 60: 8} (months: service charge %)."""
    out: dict[int, float] = {}
    for m, pct in re.findall(r"(\d+)\s*(?:[:(]\s*(\d+(?:\.\d+)?)\s*%?\s*\)?)?", str(text or "").translate(_BN_DIG)):
        if 1 <= int(m) <= 240:
            out[int(m)] = float(pct or 0)
    return dict(sorted(out.items()))


def terms_text(terms: dict) -> str:
    from realestate_data import _pct
    return ", ".join(f"{m}:{_pct(p)}" if p else f"{m}" for m, p in sorted((int(k), v) for k, v in terms.items()))


def projects(business: str) -> list[dict]:
    rows = db.query("SELECT * FROM re_projects WHERE business = %s ORDER BY active DESC, id", (business,))
    for r in rows:
        r["unit_list"] = json.loads(r["units"] or "[]")
        r["term_map"] = parse_terms(r["terms"])
    return rows


def project(project_id: int) -> dict | None:
    r = db.query_one("SELECT * FROM re_projects WHERE id = %s", (project_id,))
    if r:
        r["unit_list"] = json.loads(r["units"] or "[]")
        r["term_map"] = parse_terms(r["terms"])
    return r


_PROJECT_FIELDS = ("name_en", "name_bn", "kind", "location", "details", "offer_bn", "offer_en", "booking_money",
                   "down_pct", "terms", "one_time_pct", "note_bn", "note_en", "units", "active")


def save_project(business: str, data: dict, project_id: int | None = None) -> int:
    """Insert or update a project, then sync it to the knowledge base and the AI's unit list."""
    units = [{"en": str(u.get("en", "")).strip(), "bn": str(u.get("bn", "")).strip() or str(u.get("en", "")).strip(),
              "price": parse_amount(u.get("price"))} for u in data.get("units") or []]
    units = [u for u in units if u["en"] and u["price"] > 0]
    row = {
        "name_en": str(data.get("name_en", "")).strip(), "name_bn": str(data.get("name_bn", "")).strip(),
        "kind": data.get("kind") if data.get("kind") in KINDS else "other",
        "location": str(data.get("location", "")).strip(), "details": str(data.get("details", "")).strip(),
        "offer_bn": str(data.get("offer_bn", "")).strip(), "offer_en": str(data.get("offer_en", "")).strip(),
        "booking_money": int(parse_amount(data.get("booking_money"))),
        "down_pct": float(parse_amount(data.get("down_pct")) or 0),
        "terms": terms_text(parse_terms(data.get("terms", ""))),
        "one_time_pct": float(parse_amount(data.get("one_time_pct")) or 0),
        "note_bn": str(data.get("note_bn", "")).strip(), "note_en": str(data.get("note_en", "")).strip(),
        "units": json.dumps(units, ensure_ascii=False), "active": 1 if data.get("active", True) else 0,
    }
    if not row["name_en"]:
        raise ValueError("Give the project a name.")
    row["name_bn"] = row["name_bn"] or row["name_en"]
    if project_id:
        db.execute("UPDATE re_projects SET " + ", ".join(f"{k}=%s" for k in _PROJECT_FIELDS) + ", updated_at=%s "
                   "WHERE id=%s AND business=%s", (*(row[k] for k in _PROJECT_FIELDS), _now_utc(), project_id, business))
    else:
        project_id = db.insert_returning_id(
            "INSERT INTO re_projects (business, " + ", ".join(_PROJECT_FIELDS) + ") VALUES (%s, "
            + ", ".join(["%s"] * len(_PROJECT_FIELDS)) + ") RETURNING id", (business, *(row[k] for k in _PROJECT_FIELDS)))
    return project_id


def _plan(p: dict) -> dict:
    return {"en": p["name_en"], "bn": p["name_bn"], "booking": p["booking_money"], "down_pct": p["down_pct"],
            "terms": p["term_map"] or {12: 0}, "one_time_pct": p["one_time_pct"],
            "extra_bn": p["note_bn"], "extra_en": p["note_en"] or p["note_bn"],
            "units": [(u["en"], u["bn"], u["price"]) for u in p["unit_list"]]}


def _replace_docs(business: str, source: str, docs: list[tuple[str, str]]) -> list[dict]:
    import rag
    for d in rag.documents(business):
        if d["source"] == source:
            rag.delete_document(d["id"])
    return [rag.add_document(title, text, kb=business, source=source) for title, text in docs if text.strip()]


def sync_project(business: str, project_id: int, catalog: bool = True) -> dict:
    """Rebuild this project's knowledge documents (details + offer, full payment plan) and the AI's unit list.
    Calls in progress see the change on their next search: the search index is rebuilt from the database."""
    from realestate_data import plan_document
    p = project(project_id)
    docs: list[tuple[str, str]] = []
    if p and p["active"]:
        head = [f"{p['name_bn']} ({p['name_en']}) — {KINDS.get(p['kind'], p['kind'])}"
                + (f", {p['location']}" if p["location"] else "") + "।"]
        if p["details"]:
            head.append(p["details"])
        if p["offer_bn"]:
            head.append(f"{p['name_bn']}-এর চলমান অফার: {p['offer_bn']}")
        if p["offer_en"]:
            head.append(f"{p['name_en']} current offer: {p['offer_en']}")
        docs.append((f"{p['name_en']} — project details / প্রজেক্টের তথ্য", "\n\n".join(head)))
        if p["unit_list"]:
            docs.append(plan_document(_plan(p)))
    added = _replace_docs(business, f"project:{project_id}", docs)
    if p:
        db.execute("UPDATE re_projects SET synced_at=%s WHERE id=%s", (_now_utc(), project_id))
    if catalog:
        rebuild_catalog(business)
    return {"documents": len(added), "embedded": all(a.get("embedded") for a in added),
            "warning": next((a["warning"] for a in added if a.get("warning")), "")}


def rebuild_catalog(business: str) -> None:
    """The unit list behind find_units_by_budget and the generated all-offers document, from active projects."""
    from realestate_data import plan_rows
    prof = profile(business)
    catalog, offers_bn, offers_en = [], [], []
    for p in projects(business):
        if not p["active"]:
            continue
        if p["unit_list"]:
            for r in plan_rows(_plan(p)):
                k = _kind(r["en"])
                catalog.append({"project_en": p["name_en"], "project_bn": p["name_bn"], "unit_en": r["en"],
                                "unit_bn": r["bn"], "kind": p["kind"] if k == "other" else k, "price": r["price"],
                                "down": r["down"], "monthly": {str(m): v for m, v in r["monthly"].items()},
                                "one_time": r["one_time"], "offer_bn": p["offer_bn"], "offer_en": p["offer_en"]})
        if p["offer_bn"]:
            offers_bn.append(f"{p['name_bn']}: {p['offer_bn']}")
        if p["offer_en"]:
            offers_en.append(f"{p['name_en']}: {p['offer_en']}")
    prof["units"] = catalog
    save_profile(business, prof)
    company_bn, company_en = prof.get("company_bn", business), prof.get("company_en", business)
    paras = [f"{company_bn}-এর চলমান সব অফার — {x}" for x in offers_bn] + \
            [f"All current {company_en} offers — {x}" for x in offers_en]
    _replace_docs(business, "projects:offers",
                  [(f"{company_en} — all current offers / চলমান সব অফার", "\n\n".join(paras))] if paras else [])


def delete_project(business: str, project_id: int) -> None:
    _replace_docs(business, f"project:{project_id}", [])
    db.execute("DELETE FROM re_projects WHERE id=%s AND business=%s", (project_id, business))
    rebuild_catalog(business)


def load_sample() -> dict:
    """Create the fictional 'Raintor Properties' business: profile, general documents and 8 editable projects.
    Safe to run again: it replaces the sample, nothing else."""
    import rag
    import realestate_data as data
    business = new_company(data.COMPANY_EN, data.COMPANY_BN)
    for d in rag.documents(business):                 # old sample documents (from before projects were editable)
        if d["source"] == "sample":
            rag.delete_document(d["id"])
    for p in projects(business):
        if p["name_en"] in {plan["en"] for plan in data.PLANS}:
            _replace_docs(business, f"project:{p['id']}", [])
            db.execute("DELETE FROM re_projects WHERE id=%s", (p["id"],))
    general = [data.DOCUMENTS[0]] + data.DOCUMENTS[9:]
    for title, text in general:
        rag.add_document(title, text.strip(), kb=business, source="sample")
    for plan, meta, (_title, text) in zip(data.PLANS, data.SAMPLE_META, data.DOCUMENTS[1:9]):
        pid = save_project(business, {
            "name_en": plan["en"], "name_bn": plan["bn"], "kind": meta["kind"], "location": meta["location"],
            "details": "\n\n".join(x for x in text.strip().split("\n\n")      # offers live in their own field
                                    if not re.search(r"অফার \(|offers? \(", x[:80], re.I)),
            "offer_bn": meta["offer_bn"], "offer_en": meta["offer_en"],
            "booking_money": plan["booking"], "down_pct": plan["down_pct"],
            "terms": terms_text(plan["terms"]), "one_time_pct": plan["one_time_pct"],
            "note_bn": plan.get("extra_bn", ""), "note_en": plan.get("extra_en", ""),
            "units": [{"en": en, "bn": bn, "price": price} for en, bn, price in plan["units"]]})
        sync_project(business, pid, catalog=False)
    rebuild_catalog(business)
    return {"business": business, "documents": len(general), "projects": len(data.PLANS)}
