# The 25:10 train

Service days sometimes continue past midnight. Sorting clock strings can put the last train ahead of the first one.

```sh
printf 'trip,departure\nA,23:58:00\nB,25:10:00\n' | python3 board.py 23:55:00 90
```

The board prints minutes to departure and the trip identifier. The example yields 3 and 75 minutes. Use the same service-day origin for the query and all rows. Both ends of the requested window are included. Seconds round up for display.

This small CSV format mirrors extended-hour schedules but does not resolve service calendars or time zones. Test it with `python3 -m unittest`.
