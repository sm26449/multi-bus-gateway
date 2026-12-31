# Questions people ask first

*[Română](faq.ro.md)*

## Is it really free?

Yes. The gateway is complete, free and open source (AGPL-3.0): every protocol, output, template and rule, DRM included, with no time limit and no locked page. What is paid is separate: a second gateway that takes over (high availability, in testing), an MCP server for AI assistants (coming), support and installation.

## I already have Home Assistant, Node-RED, evcc or the maker's datalogger. Why another one?

Maybe you do not need it. If what you have reads your equipment and does what you want, keep it.

The gateway is for what sits between the equipment and those programs: one place that talks to every bus, checks that the values make sense, gives each value the same name whatever the maker, and keeps the protective rules running when the program above it is stopped. It does not replace them. Home Assistant finds the devices over MQTT by itself, Node-RED and an EMS send commands through the same checks as a person, and a maker's datalogger can go on working beside it.

## Which inverters, meters and batteries can it read?

The device list has a template for each of them, with its register map. Many are marked *preview, untested*: they are made from the maker's documents and nobody has yet confirmed them on a device. Look for your exact model, and compare the first values with the device's own display. For a device that is not in the list you can make a template from its register table (CSV, YAML or by hand).

## Can it damage something?

It starts by reading only. Writes are locked for every device until you unlock them, and a command keeps to the limits in its template. A new rule starts in shadow: it shows what it would do and sends nothing until you arm it. Read the maker's document before you unlock anything, and never let the gateway be the only protection of a person or of equipment.

## Does the DRM page make my plant compliant?

No program does that by itself. DRM reads the operator's contacts and lowers the export of the whole plant, and it keeps a log of every order. It has been tested on a simulated plant, not yet with an operator's receiver. It is not an emergency stop and it is not a certified plant controller. Ask your grid operator what they accept.

## What do I run it on?

Anything with Docker and Compose v2, amd64 or arm64: a Raspberry Pi 4 or 5, a small PC, a virtual machine, a server. Devices on the network need nothing more. For RS-485 you need a USB adapter or a serial to Ethernet converter near the bus; for CAN, an adapter that Linux sees as SocketCAN; for contacts, a board with isolated inputs.

## Does it need the internet?

No. It runs on your network and sends nothing out unless you tell it to. The whole manual is inside it, in English and Romanian.

## How do I move, copy or update it?

Settings → Backup makes one file with the devices, the rules and the settings. An update is a new image; read [the upgrade guide](upgrade-guide.md) first, and take a backup. [Install](install.md) and [Operations](operations.md) have the commands.
