# Operations

## Every day

Nothing to do. The dot beside **System** turns pink when a source needs a look.

```bash
sudo systemctl status aheadline        # does it run?
sudo systemctl restart aheadline
sudo journalctl -u aheadline -f        # live log; also on the System page
```

## Backup

Once a week, at night, the database and `config.yaml` are copied to `data/backup`. The same now: `.venv/bin/python -m aheadline backup`.

The copy lies on the same disk. For a broken disk, copy the folder somewhere else now and then, for example from another computer:

```bash
rsync -a pi@raspberrypi.local:aheadline/data/backup/ ~/aheadline-backup/
```

**Restore:** stop the service, copy the database from `data/backup` to `data/` and `config.yaml` to the main folder, delete the files ending in `-wal` and `-shm`, start again.

**Move to another computer:** install there, stop both, copy `config.yaml` and the folder `data`, run `bash setup.sh`.

After a power cut the database is checked at the start. If it is damaged, the damaged file is kept, the last copy takes its place, and the page says so.

## Space

One to two GB a year. Settings, Storage limits how long stories are kept. With less than 1.5 GB free, stories older than 30 days go by themselves.

## Speed

A Pi 4 opens pages from the shelf in well under a second. If it is slower:

1. **System** shows how long answers take. The report says which page was slowest, in Aheadline and in your browser.
2. Look at the processor there. Above 80 °C or with too little voltage a Pi slows itself down: a cooler or a better power supply helps.
3. An SD card is the slowest part. A USB SSD changes most.
4. Switch off sources you do not need, first `bluesky` and `gdelt_other_languages`.

After a restart the last picture of every page is there at once, marked with its time. A new one takes one to two minutes on a Pi.

## When something does not work

| What you see | Reason and remedy |
|---|---|
| The page does not open | `sudo systemctl status aheadline`. Is the port right? `grep port ~/aheadline/config.yaml` |
| "This page stays locked" | No password yet: `cd ~/aheadline && .venv/bin/python -m aheadline password` |
| Password forgotten | The same command sets a new one |
| "Too many attempts" | Wait as long as it says. A restart also ends it |
| The browser warns about the certificate | It is your own. Compare the fingerprint under Settings, Password and access, then accept it |
| The page looks odd after an update | Reload once with Ctrl+F5 |
| A feed is "Failing" | System, "Fix" looks for a new address, tests or removes it |
| A feed is "Silent" | It answers but writes nothing new. Often normal at night or on weekends |
| Many sources fail at once | Internet or DNS of the Pi; with WireGuard, the tunnel (Settings, Connection) |
| "already running" on the command line | The service runs. Stop it first, or use the page |
| Setup stops | The last lines of `data/install.log` say why. Running it again is always safe |
| Setup says "Strict limits: this system cannot do that" | Old systems cannot lock the service in. It runs without |

**Report:** System, "Download report", or `.venv/bin/python -m aheadline report`. One text file with all states, the errors of seven days and the last lines of the log. It contains nothing personal, but look at it before you send it.

Questions: [aheadline@nr-network.com](mailto:aheadline@nr-network.com)
