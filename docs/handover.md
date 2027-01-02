# Handing over a site

*[Română](handover.ro.md)*

A checklist for the day an installation passes to its owner, or from one maintainer
to another.

## Before

- [ ] **Analysis → Alarms** is empty, or each line is explained.
- [ ] **Analysis → Point list** → **Acceptance report**: check the values against the
      devices, print, sign.
- [ ] Rules: which are armed, which are in shadow, and what each one does, in writing.
- [ ] The time zone is right (**System → Settings → General**): it decides where a day
      and a month end.
- [ ] Names, places and serial numbers are filled in (device ⋯ → **About (attributes)…**).

## Access

- [ ] **Logins** (**System → Settings → Security**): the new owner sets their own admin
      password. A change of any password logs out everybody else.
- [ ] Remove the passkeys of the people who leave.
- [ ] **Service tokens** (same page): revoke those nobody needs. Each program keeps its
      own.
- [ ] If `API_KEY` is set in `.env`, change it there and run
      `docker compose up -d multi-bus-gateway`.
- [ ] **The four passwords of the stack** are in `.env`. Hand the file over in a safe
      way. The broker's changes there, then
      `docker compose up -d mosquitto multi-bus-gateway`, and in every other program
      that uses the broker. InfluxDB and Grafana take theirs from `.env` **only at
      their first start**; later, change them in their own pages.
- [ ] Remote access of the old maintainer (VPN, router, SSH keys) is closed.

## Alerts

- [ ] Sending alerts is **off** on a fresh install. Decide who is told, set it up in
      **System → Settings → Alerts**, press **Test**, and see it arrive. The gateway
      sends to MQTT and to a web address; it sends no e-mail or SMS by itself.
- [ ] Show the owner the alarm list and [what an alarm means](alarms.md).

## Copies

- [ ] A backup **with secrets**, kept off the machine by the new owner, plus `.env`.
      What is not in it: [operations.md](operations.md#what-to-back-up).
- [ ] With the ESP nodes page: its own backup, which no backup of the gateway contains
      ([how](operations.md#what-to-back-up)). Without it the boards must be installed again over USB.
- [ ] The history, if they want it: the
      [commands](operations.md#the-history-and-the-other-volumes). Say how long
      it is kept: **Settings → InfluxDB → How long the history is kept**.
- [ ] The old maintainer deletes their copies: a backup with secrets opens the gateway.

## Leave behind

The address of the page, the version (bottom of the page), where the machine is and
what feeds it, [replacing a device](replace-device.md),
[the disk is full](disk-full.md), and a phone number.
