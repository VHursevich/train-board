import argparse, csv, re, sys


def seconds(t):
    if not isinstance(t, str) or not re.fullmatch(
        r"[0-9]{1,3}:[0-5][0-9]:[0-5][0-9]", t
    ):
        raise ValueError("expected H:MM:SS")
    h, m, s = map(int, t.split(":"))
    return h * 3600 + m * 60 + s


def upcoming(stream, start, horizon):
    if horizon < 0:
        raise ValueError("negative window")
    now = seconds(start)
    rows = csv.DictReader(stream)
    if not {"trip", "departure"}.issubset(rows.fieldnames or []):
        raise ValueError("missing columns")
    found = []
    for row in rows:
        delta = seconds(row["departure"]) - now
        if not row["trip"]:
            raise ValueError("missing trip")
        if 0 <= delta <= horizon * 60:
            found.append((delta, row["trip"]))
    return [((d + 59) // 60, trip) for d, trip in sorted(found)]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("start")
    p.add_argument("minutes", type=int)
    a = p.parse_args()
    try:
        for m, trip in upcoming(sys.stdin, a.start, a.minutes):
            print(m, trip, sep="\t")
    except (ValueError, csv.Error) as e:
        p.error(str(e))
