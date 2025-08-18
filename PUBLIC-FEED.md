# Checking the Bay Area airport connection

The original station lookup produced an empty board at Embarcadero. The schedule stores its train calls under two **platforms**, M16-1 and M16-2. The parent station EMBR has no calls of its own. Searching EMBR now joins both platforms.

A second issue appears at Coliseum. A transfer between the main line and the airport connector crosses platform IDs. The source gives this change an explicit minimum time. The planner now checks the directed transfer before offering the connection.

## Reproduce the check

Get the schedule ZIP from the [Bay Area Rapid Transit schedule publisher](https://www.bart.gov/schedules/developers/gtfs). Review its [developer license](https://www.bart.gov/schedules/developers/developer-license-agreement). Keep the ZIP outside the checkout. The tool reads it in place.

```sh
feed=../google_transit.zip
python3 junction.py "$feed" --describe
python3 junction.py "$feed" --find Embarcadero
python3 junction.py "$feed" EMBR 2027-01-12T00:00-08:00 --minutes 60
python3 junction.py "$feed" EMBR 2027-01-12T08:00-08:00 --to OAKL
python3 check_coast.py "$feed" 2027-01-12
```

[check_coast.py](check_coast.py) independently reads the calendar, overrides, platform membership, trips, calls and transfers from the archive. It checks every midnight departure against those rows. Then it enumerates all feasible pairs of rides through Coliseum between 08:00 and 09:30 and checks the chosen rides against the earliest arrival.

The cross-check uses simple local service seconds and intentionally skips dates next to clock changes. The main planner uses elapsed time from the agency's service-day origin. The checker is specific to the station IDs and unqualified connector rules in this example. Its checks say nothing about other routes.

## Results on one snapshot

The archive retrieved on 27 December 2026 from the publisher's [permalink](https://www.bart.gov/dev/schedules/google_transit.zip) contained 2,689 trips and 37,825 stop calls. Its SHA-256 was `6f254a5d3d4c728f0b96241cbc5cf87017cca1d9b290c17fda97d179c04a213f`. The archive itself is not included here.

**The metadata disagreed with the calendar.** The range in feed_info.txt was January 12 through August 30, 2026. The actual service rows spanned January 11 through August 8, 2027. The CLI warns about this mismatch. The examples below exercise the dates encoded in the service rows. They are schedule checks only.

| Local query date | Departures between midnight and 01:00 | From prior service day | Feasible morning pairs | Selected trip IDs |
|---|---:|---:|---:|---|
| 12 Jan 2027 | 9 | 9 | 26 | 2106188 → 2049369 |
| 18 Jan 2027 | 9 | 9 | 26 | 2061654 → 2049026 |
| 16 Mar 2027 | 9 | 9 | 26 | 2106188 → 2049369 |

On January 12 the selected first ride departed M16-2 at 08:06 and reached A30-1 at 08:26. The transfer to H10 required 240 seconds. The next feasible connector departed at 08:36, allowing 600 seconds, and reached H40 at 08:45. On January 18 an exception substituted Saturday service for the usual weekday timetable, changing both trip IDs.

The publisher updates the ZIP. A different digest can mean new dates, stations or rules. Check the calendar range before rerunning, choose dates covered by that file and record its digest alongside any new results.

Schedule data belongs to the San Francisco Bay Area Rapid Transit District. This independent example uses no official maps or logos. Confirm travel details with the [operator](https://www.bart.gov/).
