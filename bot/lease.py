"""A lease in the repository, so two strategist sessions never trade at the same time.

git push is the compare-and-swap: if another session pushed first, ours is
rejected; we pull and look again. Acquire it FIRST, on a clean working tree.

  python3 -m bot.lease acquire --holder ID --minutes 55
  python3 -m bot.lease release --holder ID      # then commit and push with the rest
  python3 -m bot.lease show
"""
import argparse
import datetime as dt
import os
import subprocess
import sys

from bot import guard

LEASE = "state/lease.json"


def git(*args, check=True):
    return subprocess.run(["git", "-C", guard.ROOT] + list(args), capture_output=True, text=True, check=check)


def current():
    return guard.load(LEASE)


def held_until(holder):
    """The lease's expiry if `holder` holds it now, else None."""
    lease = current()
    if not lease or lease.get("holder") != holder or lease.get("released"):
        return None
    expires = guard.parse(lease["expires"])
    return expires if expires > guard.now_utc() else None


def on_main():
    """Sessions can start on a detached HEAD; put it on a main branch that tracks origin/main."""
    if git("symbolic-ref", "-q", "HEAD", check=False).returncode != 0:
        git("checkout", "-q", "-B", "main")
        git("branch", "-q", "--set-upstream-to=origin/main", "main", check=False)


def acquire(holder, minutes):
    push = None
    on_main()
    for _ in range(3):
        git("pull", "--rebase", "--autostash", "-q", check=False)
        now = guard.now_utc()
        lease = current()
        if (lease and lease.get("holder") != holder and not lease.get("released")
                and guard.parse(lease["expires"]) > now):
            print("BUSY: %s holds the lease until %s" % (lease["holder"], lease["expires"]))
            return 1
        new = {"holder": holder, "acquired": guard.iso(now),
               "expires": guard.iso(now + dt.timedelta(minutes=minutes))}
        tracked = git("ls-files", "--error-unmatch", guard.rel(LEASE), check=False).returncode == 0
        guard.save(LEASE, new)
        git("add", guard.rel(LEASE))
        git("commit", "-q", "-m", "lease%s: %s until %s" % (" " + guard.HOME if guard.HOME else "", holder, new["expires"]))
        push = git("push", "-q", "origin", "HEAD:refs/heads/main", check=False)
        if push.returncode == 0:
            print("ACQUIRED by %s until %s" % (holder, new["expires"]))
            return 0
        # Someone pushed first: drop our lease commit and look again.
        git("reset", "-q", "--mixed", "HEAD~1")
        if tracked:
            git("checkout", "--", guard.rel(LEASE))
        else:
            os.remove(guard.path(LEASE))
    print("Could not push the lease: %s" % (push.stderr.strip()[:300] if push else "?"))
    return 1


def release(holder):
    lease = current()
    if not lease or lease.get("holder") != holder:
        print("The lease is not held by %s" % holder)
        return 0
    lease["expires"] = guard.iso(guard.now_utc())
    lease["released"] = True
    guard.save(LEASE, lease)
    print("RELEASED. Commit and push it with the rest.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("acquire")
    a.add_argument("--holder", required=True)
    a.add_argument("--minutes", type=float, default=55)
    r = sub.add_parser("release")
    r.add_argument("--holder", required=True)
    sub.add_parser("show")
    args = ap.parse_args(argv)
    if args.cmd == "acquire":
        return acquire(args.holder, args.minutes)
    if args.cmd == "release":
        return release(args.holder)
    print(current())
    return 0


if __name__ == "__main__":
    sys.exit(main())
