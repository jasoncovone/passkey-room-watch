#!/usr/bin/env python3
"""Check a Passkey group-booking page for room availability.

Settings come from environment variables (kept out of the code):
  PK_BASE        e.g. https://book.passkey.com/event/<event>/owner/<owner>
  PK_HOTEL_ID    hotel id     PK_GROUP_TYPE  attendee type id (from the start page)
  PK_CHECKIN / PK_CHECKOUT   YYYY-MM-DD (or pass them as two arguments)
Exit codes: 0 = sold out, 10 = whole stay available, 11 = some nights available,
            2 = error (site changed / blocked / network).
"""
import datetime as dt
import http.cookiejar
import json
import re
import sys
import urllib.parse
import urllib.request

import os
BASE = os.environ.get("PK_BASE", "").rstrip("/")
HOTEL_ID = int(os.environ.get("PK_HOTEL_ID") or 0)
ATTENDEE_GROUP_TYPE = os.environ.get("PK_GROUP_TYPE", "")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def search(check_in: dt.date, check_out: dt.date):
    """Return list of room labels fully available for [check_in, check_out)."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", UA), ("Accept-Language", "en-US,en;q=0.9")]

    def get(url):
        with opener.open(url, timeout=30) as r:
            return r.read().decode("utf-8", "replace")

    def csrf_of(html):
        m = re.search(r'name="_csrf" value="([^"]+)"', html)
        if not m:
            raise RuntimeError("no CSRF token found")
        return m.group(1)

    # 1. Start page -> pick "Attendee"
    home = get(BASE + "/home")
    data = urllib.parse.urlencode({"groupTypeId": ATTENDEE_GROUP_TYPE, "accessCode": "",
                                   "_csrf": csrf_of(home)}).encode()
    with opener.open(urllib.request.Request(BASE + "/home/group", data=data), timeout=30) as r:
        token = csrf_of(r.read().decode("utf-8", "replace"))

    # 2. Set search dates (same JSON call the site's own search makes)
    body = {"hotelId": HOTEL_ID, "blockMap": {"blocks": [{
        "hotelId": 0, "blockId": 0, "checkIn": check_in.isoformat(),
        "checkOut": check_out.isoformat(), "numberOfGuests": 1, "numberOfRooms": 1,
        "numberOfChildren": 0}], "totalRooms": 1, "totalGuests": 1}}
    req = urllib.request.Request(
        BASE + "/rooms/select/update?updateTotals=true", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                 "X-XSRF-TOKEN": token, "X-Requested-With": "XMLHttpRequest"})
    opener.open(req, timeout=30).read()

    # 3. Room list page embeds `var hotels = [...]`
    page = get(BASE + "/rooms/list?sort=default")
    m = re.search(r"var hotels = (\[.*?\]);\s*\n", page, re.S)
    if not m:
        raise RuntimeError("room data not found on page (site layout changed?)")
    expected = f"new Date({check_in.year}, {check_in.month - 1}, {check_in.day})"
    if not re.search(r"checkIn = \s*" + re.escape(expected), page):
        raise RuntimeError("page does not show the requested check-in date")

    nights = [check_in + dt.timedelta(days=i) for i in range((check_out - check_in).days)]
    rooms = []
    for h in json.loads(m.group(1)):
        for b in h.get("blocks") or []:
            if b.get("closedForWeb") or b.get("available") is False:
                continue
            open_nights = {dt.date(*n["date"]) for n in b.get("inventory") or []
                           if (n.get("available") or 0) > 0 and n.get("date")}
            if all(n in open_nights for n in nights):
                rooms.append(f"{b.get('name', 'Room')} ${b.get('averageRate', '?'):g}/night")
    return rooms


def main():
    if not (BASE and HOTEL_ID and ATTENDEE_GROUP_TYPE):
        raise RuntimeError("PK_BASE, PK_HOTEL_ID and PK_GROUP_TYPE must be set")
    ci = dt.date.fromisoformat(sys.argv[1] if len(sys.argv) > 2 else os.environ["PK_CHECKIN"])
    co = dt.date.fromisoformat(sys.argv[2] if len(sys.argv) > 2 else os.environ["PK_CHECKOUT"])

    full = search(ci, co)
    if full:
        print(f"AVAILABLE {ci:%b %d}-{co:%b %d}: " + "; ".join(full))
        return 10

    partial = []
    n = ci
    while n < co and (co - ci).days > 1:
        rooms = search(n, n + dt.timedelta(days=1))
        if rooms:
            partial.append(f"night of {n:%b %d}: {rooms[0]}")
        n += dt.timedelta(days=1)
    if partial:
        print("PARTIAL: " + "; ".join(partial))
        return 11

    print(f"Sold out {ci:%b %d}-{co:%b %d} (each night checked)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {type(e).__name__}: {e}")
        sys.exit(2)
