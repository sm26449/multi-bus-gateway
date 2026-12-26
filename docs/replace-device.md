# Replacing a broken device

*[Română](replace-device.ro.md)*

Keep the device in the gateway and change what is different. **Do not delete it and
add a new one:** its id is what the MQTT topics, the Home Assistant entities, the
database, the rules and the virtual meters know it by.

Take a restore point first: **System → Settings → Backup & Restore → Snapshots &
Rollback → Create**. Work in the electrical panel is for a qualified person.

## Before you connect the new one

1. If rules write to the device, put them in shadow (**Configuration → Rules**).
   Lock its writes too: ⋯ → **Lock writes**.
2. Set the same communication settings on the new device: address (unit id), speed,
   parity and stop bits, or its IP address. They are on the device's **Setup** page.
   Two units with one address on a bus disturb each other, so set the address before
   both are connected.

## Same model, same address

Nothing to change. Reading starts again by itself; the alarm is over when it does.

## Same model, other address

⋯ → **Edit connection…**, set the new address, **Test connection**, **Save**. The
history goes on in the same place.

## Another model

1. ⋯ → **Edit device…** → *Model*, pick the new template. The page says how many
   values stay with your settings, which are new, which go away, and what uses the ones
   that go away.
2. Change *Connection* if needed, **Show changes**, then **Save & restart acquisition**.
3. Values with the same name go on in the same history. A value whose unit changed
   loses the limits set in the old unit.
4. Commands that the new model does not have are switched off. Check
   **Commands & bindings…** and what a virtual meter or a rule reads.

## Afterwards

- **Compare** two or three values with the display of the device, and the sign of the
  power with what really flows. A meter with current transformers needs its ratio set
  again.
- **Energy.** The new counter starts from another number. The Energy page sees a
  counter that started again, counts both sides and says so under the month.
- **Rules.** Read the preview of each rule that uses the device, then arm it again.
  Unlock the writes (⋯ → **Unlock writes…**) when the values are right.
- **Papers.** Write the new serial number in ⋯ → **About (attributes)…**.
- Acknowledge the old alarm in **Analysis → Alarms**.

See also: [what an alarm means](alarms.md) · [MANUAL.md §5](MANUAL.md#5-devices--device-templates-multi-device) ·
[rtu-serial.md](rtu-serial.md)
