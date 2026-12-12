"""Revive dead bots the day after they die (owner, 12 Dec 2026: "oživiš sutradan kad umru
da probaju ponovno i da ispravljaju greške").

  python3 -m bot.revive            # revive every bot that qualifies
  python3 -m bot.revive --dry-run  # only say what would happen

A bot qualifies when it is dead, its obituary (journal/obituary.md) is written, and it
died on an earlier UTC day. Its life is archived the same way as before:
journal/obituary.md -> journal/obituary-zivot-N.md, state/genesis.json, memory.json and
status.json -> state/lives/N-*.json. Then memory is cleared and status says life N+1.
The executor writes the new genesis (a fresh $100 against the account's equity) the next
time it runs on a flat account.
"""
import argparse
import json
import os
import shutil

from bot import guard
from bot.overview import BOTS


def p(folder, *rel):
    return os.path.join(guard.ROOT, folder, *rel)


def read(path, default=None):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def qualifies(folder, today):
    status = read(p(folder, "state", "status.json"), {})
    if status.get("alive", True):
        return None, "alive"
    if not os.path.exists(p(folder, "journal", "obituary.md")):
        return None, "dead, obituary not written yet"
    died = status.get("died_at") or (status.get("last_check") or {}).get("at")
    if died and guard.parse(died).date() >= today:
        return None, "died today (%s UTC), revive tomorrow" % guard.parse(died).strftime("%H:%M")
    return status, "died %s" % (died or "?")


def revive(folder, status, today):
    n = int(status.get("life") or 1)
    lives = p(folder, "state", "lives")
    os.makedirs(lives, exist_ok=True)
    obit = p(folder, "journal", "obituary-zivot-%d.md" % n)
    if os.path.exists(obit):
        raise SystemExit("%s already exists; archive by hand" % obit)
    shutil.move(p(folder, "journal", "obituary.md"), obit)
    if os.path.exists(p(folder, "state", "genesis.json")):
        shutil.move(p(folder, "state", "genesis.json"), os.path.join(lives, "%d-genesis.json" % n))
    write(os.path.join(lives, "%d-memory.json" % n), read(p(folder, "state", "memory.json"), {}))
    write(os.path.join(lives, "%d-status.json" % n), status)
    write(p(folder, "state", "memory.json"), {})
    rel = os.path.relpath(obit, guard.ROOT)
    write(p(folder, "state", "status.json"), {
        "alive": True, "life": n + 1, "milestones_passed": 0,
        "note": "oživljen %s (vlasnik 12. 12.: oživi sutradan, ispravi greške). Prvo pročitaj %s "
                "i LESSONS.md. Genesis piše izvršitelj pri prvom pokretanju." % (today.isoformat(), rel),
    })
    return n + 1, rel


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    today = guard.now_utc().date()
    revived = []
    for name, folder, *_ in BOTS:
        status, why = qualifies(folder, today)
        if status is None:
            print("%s: %s" % (name, why))
            continue
        if args.dry_run:
            print("%s: would revive (%s) as life %d" % (name, why, int(status.get("life") or 1) + 1))
            continue
        life, obit = revive(folder, status, today)
        revived.append(name)
        print("%s: REVIVED as life %d (%s; obituary kept in %s)" % (name, life, why, obit))
    print(json.dumps({"revived": revived}))


if __name__ == "__main__":
    main()
