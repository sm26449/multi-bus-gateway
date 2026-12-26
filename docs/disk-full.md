# The disk is full

*[Română](disk-full.ro.md)*

## What you see

- **Status** shows *the disk is almost full* (under 100 MB **and** under 10 % free) or
  *the disk is full, nothing can be saved*. **Analysis → Alarms** has the same line.
- A save answers *the disk is full* (HTTP 507). Nothing is half written: the old
  configuration stays.

Reading the devices, MQTT and the virtual meters go on. What cannot be written is lost
or waits in memory: new events, the alarm list, the audit trail, and measurements, if
InfluxDB is on the same disk.

*… cannot be written* is another matter: the directory belongs to another user, or the
disk was mounted read-only, which is often a dying SD card.

## Find what fills it

In the directory of `docker-compose.yml`:

```bash
df -h .
sudo du -xsh config
docker system df -v
```

The gateway's own files are limited: 50 restore points, two audit trails of about 12 MB
each, the last 300 events, 500 past alarms, and 30 MB of log per container. What grows is usually
the **history in InfluxDB**, old Docker images, or something else on the machine.

## Make room

```bash
docker image prune -a          # images no container uses (it asks first); they can be pulled again
sudo journalctl --vacuum-size=100M
ls -lh *.tgz                   # old backup archives: move them to another machine
```

For the history, keep fewer days in a bucket. **This deletes the older points:**

```bash
docker compose exec influxdb influx bucket list
docker compose exec influxdb influx bucket update --id <ID> --retention 30d
```

InfluxDB frees the space at its next clean-up, not at once.

**Do not delete** `config.yaml`, the files ending in `.good`, `devices/` or the
InfluxDB volume. `docker compose down -v` deletes the history.

## Afterwards

Nothing to restart. The gateway tries the disk again by itself; the line leaves Status
and the alarm ends. Then make the save that was refused once more. If the machine lost power
while the disk was full, look at **Status** for a configuration that was not loaded.

See also: [what an alarm means](alarms.md) · [operations.md](operations.md)
