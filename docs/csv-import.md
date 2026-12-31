# Importing a register map from CSV

Any Modbus (or HTTP/JSON) device becomes usable by importing its **register map**
as a CSV — the format vendors and communities already publish. No code, no
hand-written JSON. A device's Measurements view → **Import CSV** turns the CSV
into a device template and assigns it to that device.

## Format

The first row is the header. Column names are matched **loosely** (case-
insensitive, common aliases, `,` `;` or tab delimiter). Only two columns are
required:

| Field | Required | Aliases accepted | Notes |
|-------|----------|------------------|-------|
| `address` | yes* | `addr`, `reg`, `register`, `offset` | decimal or `0x` hex, 0–65535 |
| `name` | yes | `key`, `tag`, `signal`, `point`, `variable` | the canonical register name |
| `label` | no | `description`, `desc`, `parameter`, `measurement`, `title`, `quantity` | human label |
| `unit` | no | `units`, `uom` | `V`, `A`, `W`, `Hz`, … A canonical energy name promises **Wh** (varh/VAh) — a native-kWh map must fold ×1000 in (`scale` 0.001, or `multiplier` 1000), else the save logs a unit-contract warning |
| `data_type` | no | `type`, `format`, `dtype` | see types below (default: float) |
| `scale` | no | `divisor`, `divider`, `divide_by` | a divisor: value = raw ÷ scale |
| `multiplier` | no | `multiply_by`, `mult`, `factor`, `gain` | value = raw × multiplier |
| `category` | no | `group`, `cat` | grouping for the UI |
| `poll_group` | no | `poll`, `rate` | `realtime` / `normal` / `slow` |
| `access` | no | `rw`, `mode` | `RW`/`WR` → marks writable (informative) |
| `register_type` | no | `regtype`, `rtype`, `fc`, `table`, `block` | `holding` (FC3, default), `input` (`ir`, `fc4`, `4`), `coil` (`fc1`, `do`), `discrete` (`di`, `fc2`) |
| `json_path` | yes* | `path`, `json` | for HTTP/JSON devices (no Modbus address) |

**Template-wide settings, in the import form:** *Read over* (Modbus, HTTP/JSON
or MQTT) and *Word order* of 32/64-bit values (ABCD / CDAB / BADC / DCBA).
They become the template's `protocol` — a map imported with the wrong word
order reads floats as nonsense; see
[device-templates.md §2.2](device-templates.md#22-word-order-the-most-common-reason-for-nonsense-values).
**Addresses** are protocol addresses (0-based): if every address sits in
40001… or 30001…, the import warns that the manual probably uses the 1-based
register-number notation ([§2.1](device-templates.md#21-addresses-protocol-address-not-register-number)).

**Scale or multiplier.** The two are opposite operations, told apart by the
column's name: a raw 830 with `scale` 10 is 83, and so is a raw 830 with
`multiplier` 0.1. The template stores the divisor (`multiplier` 0.1 becomes
`scale` 10). The preview says which operation each column stands for and works
it out on a row of your file: compare that line with the manual, since some
vendors print a divisor under the name *gain* (then rename the column to
`scale`). `0.1` and `0,1` are the same number; an empty cell, `-` or `n/a` means
no factor. A row is **refused by name**, never guessed, when its factor is zero,
is not a number, can be read two ways (`1,000`), comes from a column that does
not say the operation (`scale factor`, `ratio`, `coefficient`), or when two
columns both give one (a `1` beside another factor does not count). Up to
3.104.0 `multiplier`, `gain` and `factor` were taken as the divisor; a template
imported then keeps its stored `scale`: check it against the device, or import
the file again.

\* Provide **`address`** for Modbus devices, or **`json_path`** for HTTP/JSON
devices (then a synthetic address is assigned automatically).

**Data types:** `float`/`float32`, `double`, `int16`/`s16`, `uint16`/`u16`/`word`,
`int32`/`s32`/`dint`, `uint32`/`u32`/`dword`, `int64`, `uint64`, `string`, and
signed-magnitude `sm16`/`sm32` (aliases `signmagnitude16`/`signmagnitude32`).
Unknown types fall back to the chosen default with a warning.

## Example

```csv
address,name,label,unit,type,scale,category,json_path
0x0000,voltage_l1_n,Voltage L1-N,V,float,1,voltage,
0x0002,voltage_l2_n,Voltage L2-N,V,float,1,voltage,
40,power_active_total,Total active power,W,int32,10,power,
19000,frequency,Frequency,Hz,uint16,100,frequency,
```

The **Import CSV** dialog has a *download example* link with this content
(canonical names — see [canonical-fields.md](canonical-fields.md)).

> A `format` column beside a type column gives the row's display format
> (`hhmm`: 555 is shown as 05:55); alone it is read as the type.
>
> Other decode options (`nan`, `monotonic`, `enum`/`bits`, `offset`)
> have no CSV column — use the richer **YAML import**
> ([yaml-import.md](yaml-import.md)) or set them in the template editor
> after import.

## How it behaves

- **Preview first** — it reports how many measurements parsed, which columns were
  recognized, and any **warnings** (rows skipped for a bad/missing address,
  duplicate address+name, a factor that cannot be used, unknown type coerced to
  the default), and a worked example for each factor column. Warnings never
  abort the import; only a broken header (no `address`/`name`) is fatal.
- **Validation** — the resulting template is validated exactly like an uploaded
  JSON template; blocking problems (bad id, duplicate address+name, unsupported
  type, zero scale) must be fixed before Import is enabled.
- **Assign** — on import the template is saved to the library and assigned to the
  current device (name conflicts prompt before overwriting), then its pollers
  reload. You can further edit it in the Measurements register editor.

## Where to get vendor maps

Manufacturer Modbus manuals almost always include a register table (copy it into
a CSV), and communities publish maps for common meters/inverters (Eastron SDM,
Carlo Gavazzi, Schneider, ABB, SolarEdge/Huawei SunSpec, …). For SunSpec
int+scale-factor models, bake the fixed scale into the `scale` column.

> Note: the reader issues **FC3 (holding registers)** by default. For devices
> whose measurements live in **input registers (FC4)** — e.g. the bundled
> Eastron SDM120/SDM630 maps — set `register_type` to `input` (or `fc4`) on
> those rows and the poller reads them with FC4. Coil/discrete reads (FC1/FC2)
> exist in the Modbus driver but aren't selectable from this CSV column.
