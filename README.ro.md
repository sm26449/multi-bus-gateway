# Multi-Bus Gateway

[🇬🇧 English](README.md) | 🇷🇴 **Română**

[![Release](https://img.shields.io/github/v/release/sm26449/multi-bus-gateway?sort=semver)](https://github.com/sm26449/multi-bus-gateway/releases)
[![Container](https://img.shields.io/badge/container-ghcr.io-2496ED?logo=docker&logoColor=white)](https://github.com/sm26449/multi-bus-gateway/releases/latest)
![Modbus → MQTT](https://img.shields.io/badge/Modbus-MQTT-6f42c1)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-autodiscovery-41BDF5?logo=homeassistant&logoColor=white)
[![Licenta: AGPL v3](https://img.shields.io/badge/licen%C8%9B%C4%83-AGPL%20v3-blue.svg)](LICENSE)

> **Gateway de protocol software — achiziție, verificare, monitorizare și
> rutare de date. Retrofit, nu înlocuire.**

Multi-Bus Gateway citește echipamentele pe care le ai deja — contoare de
energie, invertoare PV, baterii, senzori — prin **Modbus TCP**, **Modbus
RTU**, **HTTP/JSON** (Fronius Solar API, Shelly, Tasmota…), **MQTT**, **CAN**
(doar ascultare) sau protocolul BMS **Seplos V2** și rutează
datele către **MQTT, InfluxDB/Grafana, Home Assistant și feed-uri
REST/JSON**. Poate re-servi orice sursă ca **meter Modbus virtual** (Carlo
Gavazzi EM24, Fronius Smart Meter, SunSpec), astfel încât un Victron GX, un
invertor Fronius sau un PLC vede meterul pe care îl așteaptă. Un container,
hardware-ul tău.

**Unde rulează.** Este gateway-ul din spatele instalației fotovoltaice a
autorului, în funcțiune continuă de la versiunea 3.0.0 din iulie 2026 — și,
ca monitor Janitza din care a crescut, din martie 2026: un Janitza UMG
512-PRO citit la 250 ms, patru invertoare Fronius citite prin Solar API și
SunSpec, cu comenzi de limitare a puterii și reguli, un Fronius Smart Meter
pe RTU și un EM24 virtual pe care un Victron Ekrano GX îl folosește drept
contor de rețea. Circa 280 MB RAM cu 26 de dispozitive. Mai puțin exersate până acum: puntea
serială pentru RS-485 la distanță și înregistratorul PQ, care are un singur contor în spate. Vezi [Istoric](#istoric).

- 🔌 **Retrofit în loc de înlocuire** — digitalizezi echipamente deja
  instalate; **zero hardware nou**.
- 🧩 **Multi-sursă, multi-sink** — fiecare dispozitiv cu rutarea lui proprie
  (topic MQTT, bucket InfluxDB, ieșiri opt-in), pipeline-uri independente.
- 🪞 **Un meter, mai mulți consumatori** — metere virtuale emulate, cu
  politici explicite de staleness și bloc de calitate in-band.
- 🛠️ **UI de operator** — Adaugă dispozitiv cu o verificare prin citire
  înainte de salvare, scanarea magistralei, diagnostice la nivel de cadru,
  snapshot-uri de configurație cu rollback, roluri și audit.
- ⚡ **Recorder de evenimente PQ (Janitza)** — arhivează permanent ring-ul
  de evenimente de calitate a energiei al aparatului (dip/întrerupere/RVC
  + forme de undă RMS), cu tab dedicat, alerte și istoric interogabil —
  [manual §11c](docs/MANUAL.ro.md#11c-calitatea-energiei--înregistratorul-de-evenimente-pq-janitza).

> **Scop asumat:** e un **gateway de protocol**, nu o aplicație de
> energie/raportare — costuri, tarife, facturare și analize rămân treaba
> sistemelor din aval.

📖 **[Manual de utilizare](docs/MANUAL.ro.md)** ·
🏗️ **[Arhitectură (diagrame)](docs/architecture.md)** ·
🔌 **[Referință API](docs/API.md)** ·
📡 **[Spec meter virtual](docs/virtual-meter-spec.md)** ·
🗂️ **[Catalog de dispozitive](docs/device-catalog.md)** ·
🧩 **[Cum scrii un template de dispozitiv](docs/device-templates.md)** (EN) ·
🧮 **[Template-uri, avansat: câmpuri calculate, comenzi, afișare, recunoaștere la scanare](docs/templates-advanced.md)** (EN) ·
🔌 **[RS-485 prin rețea (bridge-uri)](docs/rtu-over-network.md)** (EN) ·
🧠 **[Reguli: ghid și rețete](docs/rules.md)** (EN) ·
🖼️ **[Ghid vizual UI](docs/GHID-UI.md)** ([in English](docs/UI-GUIDE.md)) ·
🛡️ **[Fiabilitate & fail-safety](docs/reliability.md)** ·
⚙️ **[Referință configurare](docs/config-reference.md)** ·
⬆️ **[Ghid de upgrade](docs/upgrade-guide.md)** ·
📥 **[Import YAML](docs/yaml-import.md)** ·
🚀 **[Instalare](docs/install.md)** ·
🔧 **[Operare (upgrade, backup, dezinstalare)](docs/operations.md)** ·
🩺 **[Depanare](docs/troubleshooting.md)** ·
📨 **[Contract MQTT](docs/mqtt-contract.md)** ·
🗄️ **[Schema InfluxDB](docs/influxdb-schema.md)** ·
🔒 **[Hardening](docs/security-hardening.md)** ·
🏷️ **[Cum se face un release](docs/releasing.md)**

## De ce software, nu o cutie?

Un aparat Modbus-to-MQTT dedicat e o variantă. Asta e cealaltă: aceeași
treabă în software pe care îl deții și îl poți extinde — pe hardware pe care
îl ai deja, sau pe un Raspberry Pi de ~50€ cu un adaptor USB/HAT RS-485,
montabil pe șină DIN la fel de bine. Fără lock-in, fără cost per cutie.

- ⚡ **Polling sub-secundă configurabil** — per poll-group, de la 50 ms în sus
  (rulăm 250 ms pe grupul realtime). Cât dă de fapt un dispozitiv depinde de
  linie și de hartă; pagina lui arată cât durează o citire completă.
- ♾️ **Fără limite de dispozitive / valori** — mărginit doar de host.
- 🪞 **Metere virtuale** — un gateway read-only nu poate re-servi datele ca
  device-uri emulate; acesta poate.
- 🔓 **Sursă deschisă, hardware de comodă** — îl inspectezi, îl forkezi, îi
  adaugi un protocol.
- 🍓 **Frugal, măsurat pe hardware limitat** — ~90 MB RAM și câteva procente
  CPU la o instalare tipică, fără scurgeri. Un **RPi 3 rulează confortabil
  ~4–5 dispozitive + ~3 metere virtuale** (realtime ≥ 1 s), un Pi 4/5 mult mai
  mult. Plicul de capacitate complet + profilul recomandat: [MANUAL §18b](docs/MANUAL.ro.md#18b-rularea-pe-echipamente-modeste-raspberry-pi).

## Caracteristici

**Southbound (achiziție)**
- **Modbus TCP** și **Modbus RTU master** (serial RS-485), cu citiri batch,
  retry-uri și taxonomie de erori (`timeout` / `exception_N` / `connection`).
- **Modbus RTU tap (doar ascultare)** — observă un bus care are deja un master
  (pachetul master al unui BMS, un datalogger de vendor) fără să transmită
  vreodată: framing pe CRC, împerechere cerere/răspuns, decodare FC01/03/04,
  scrierile se văd; configurabil din Adaugă dispozitiv
  ([rtu-serial.md §7](docs/rtu-serial.md)).
- **CAN, doar ascultare** — SocketCAN (un adaptor USB, un HAT), semnale
  decodate din șablon cu semantica DBC (id de cadru, bit de start, lungime,
  ordinea octeților); un dispozitiv CAN nu are cale de transmisie, iar
  indicatorul listen-only al interfeței e verificat și afișat. Prima hartă:
  legătura BMS → invertor pe protocolul Pylontech. **Setări → CAN** arată
  modul fiecărei interfețe și îl poate comuta (`CAP_NET_ADMIN` opțional,
  [manual §5.5](docs/MANUAL.ro.md#55-can)).
- **BMS Seplos V2** — protocolul ASCII RS485 al pachetelor, doar citire prin
  construcție: interoghează un pachet sau ascultă pe o magistrală pe care o
  interoghează deja un pachet master (rezumatul inter-pachet al unei bănci
  în paralel), pe un port local sau printr-un bridge serial.
- **HTTP/JSON** — orice endpoint JSON, cu `json_path` per registru și gardă
  SSRF (doar LAN privat, implicit).
- **MQTT-in** — abonare la un broker; valoare din payload JSON (`json_path`)
  sau payload brut; topic per registru cu wildcard-uri `+`/`#`.
- **Șabloane de dispozitiv** — harta de registre ca fișier JSON portabil;
  35 de hărți incluse, cu proveniență documentată
  ([catalog](docs/device-catalog.md)): Janitza UMG 512-PRO (4.126 registre),
  ABB B21/B23, Carlo Gavazzi EM24, Eastron SDM120/SDM630, Schneider iEM3000,
  Fronius Smart Meter 65A-3, invertor și contor Fronius SunSpec, trei hărți
  Fronius Solar API (invertor, invertor pe faze, amplasament, contor),
  Huawei SUN2000 cu contorul DTSU666 și bateria LUNA2000, un invertor hibrid
  monofazat Deye, Seplos BMS V2 (un pachet și tap-ul inter-pachet al unei
  bănci în paralel) și V3 (tap RTU per pachet, MQTT pachet și bancă), o
  legătură CAN BMS → invertor pe protocolul Pylontech, un Victron GX prin
  MQTT, o pompă de căldură Samsung, un variator Delta VFD-EL, stațiile de
  încărcare ABB Terra AC și go-e, plăcile Waveshare cu 8 relee și hărți MQTT
  (Zigbee2MQTT, Theengs BLE, Tasmota, JSON generic). Proveniența și gradul de
  încredere sunt scrise în catalog, la fiecare hartă. Editor + upload + export + **import CSV**
  ([ghid](docs/csv-import.md)).
- **Nume canonice de câmpuri** — nume uniforme de registre pe orice dispozitiv
  (`voltage_l1_n` peste tot), deci topicele MQTT și field-urile InfluxDB sunt
  predictibile. **Auto-canonicalize** dintr-un click le deduce pentru o hartă
  criptică importată, conservator ([dicționar](docs/canonical-fields.md)).
- **Adaugă dispozitiv** — alegi modelul (căutare, filtre pe tip) sau pornești
  de la conexiune; conexiunea e întrebată în ordine (port, unde e magistrala,
  **Master / Listen-only**, protocol, linie, adresă), porturile seriale se
  aleg din lista host-ului, interfețele CAN la fel; o **verificare prin
  citire** înainte de salvare (valorile cu calitatea lor, identitatea pe care
  o raportează dispozitivul, componentele găsite, încărcarea adăugată — doar
  citiri, niciodată o scriere); apoi nume, tip, atribute și ieșiri pe o
  singură pagină. Un dispozitiv nou pornește **blocat la scriere**.
- **Mai multe la fel pe o magistrală** — scanezi o linie serială, un port de
  bridge sau un gateway TCP după unitățile care răspund (sau le *asculți* pe
  o magistrală interogată de alt master), bifezi ce adaugi și le creezi
  dintr-o dată.
- **Discovery** — scanare CIDR pe portul Modbus, sweep de unit-ID (TCP și
  RTU), **SunSpec model walk**, răsfoire de topicuri MQTT cu preview, Fronius
  Solar API discover, **scanare noduri ESPHome** (API nativ 6053, merge din
  Docker fără mDNS); „Use" deschide Adaugă dispozitiv cu datele completate.
- **Tipuri de dispozitiv și identitate** — un catalog de tipuri (contor,
  invertor, baterie, pompă de căldură, variator, convertor… și tipurile tale)
  și atribute de identitate per dispozitiv: descriere, unde e montat,
  etichete, plăcuța (producător, model, număr de serie — publicat doar dacă
  permiți —, firmware, data instalării).
- **Pagina dispozitivului** — o linie tehnică ce spune cum e accesat, un
  singur meniu ⋯ pe orice suprafață (fiecare acțiune indisponibilă spune de
  ce), taburile Live / Date / Configurare / Diagnostic și **un singur dialog de
  editare** cu un singur Salvează (un dry run spune ce va face, o modificare
  făcută între timp în altă parte e îmbinată, nu suprascrisă); măsurătorile
  și comenzile se editează pe tot ecranul.
- **Anulare și restaurare** — o ștergere se încheie cu **Anulează** timp de
  10 s; dispozitivele șterse își păstrează definiția și revin dintr-un
  dialog **Restaurare** (blocate la scriere, legăturile oprite) sau sunt
  uitate definitiv.

**Măsurători**
- Registre selectate per dispozitiv, **grupuri de poll**
  (realtime/normal/slow, intervale 0,05 s–24 h, hot-reload).
- **Registre calculate** — motor de expresii sigur (AST whitelist) cu
  `prev()` și `dt` pentru rate (`(E - prev(E)) / dt * 3600`), referințe între
  dispozitive, preview live, preset-uri reutilizabile; curg către toate
  ieșirile.
- **Praguri** de colorare per registru (warning/danger) pe dashboard.

**Control și integrare**
- **Instalații** — un datalogger, mai multe unități: grupuri de invertoare,
  un contor de rețea și totaluri de amplasament, fiecare unitate un
  dispozitiv obișnuit, citit prin mai multe surse în ordinea priorității
  (Solar API și Modbus), cu totaluri pe grup și un singur lacăt de scriere
  ([manual §5b](docs/MANUAL.ro.md#5b-instalații--un-datalogger-mai-multe-unități)).
- **Comenzi** — scrieri cu nume, păzite, declarate de șablon
  (`power_limit = 60 %`): citiri de protecție, un singur cadru, verificare
  prin citire înapoi, un test care nu scrie nimic și aceleași porți din
  interfață, API, MQTT și Home Assistant. Orice scriere trece printr-o
  **bandă per fir**: un dispozitiv lent întârzie doar magistrala lui, o
  valoare nouă o înlocuiește pe cea care încă așteaptă, nimic nu se scrie
  târziu, iar fiecare rezultat MQTT / HA e publicat pe `cmd/result`. Ritmul
  unui canal (interval minim, timpi pornit/oprit, porniri pe oră) se poate
  seta per dispozitiv.
- **Reguli** — un controler declarativ: trepte, condiții, ajustări și
  programări cu temporizări, mai multe reguli pe o țintă ca straturi,
  secvențe de comenzi; regulile noi rulează în **shadow** (decid și scriu în
  jurnal, nu scriu în echipament) până le armezi; scrierea unei reguli e
  verificată încă o dată chiar înainte să ajungă pe magistrală, iar
  corecțiile ei respectă ritmul canalului ([ghidul regulilor](docs/rules.md)).
- **Server OPC UA** — fiecare dispozitiv și fiecare valoare pentru SCADA și
  panouri HMI, cu calitatea și momentul citirii ([ghid](docs/opcua.md)).
- **Componente** — bateriile și senzorii pe care îi ține un Victron GX,
  fiecare dispozitiv de sine stătător pe singura conexiune a GX-ului.
- **Contoare cu roluri** — un dispozitiv măsurat de alte contoare (consum,
  sau intrare și ieșire): putere, energie, pierdere, randament și încărcare,
  publicate doar când citirile sunt de încredere.
- **Bridge-uri** — magistrale seriale accesate prin rețea (bridge-ul nostru
  serial sau un convertor RS-485–Ethernet), mai mulți slave pe o
  magistrală și cât de ocupat e de fapt fiecare fir.
- **Atributele echipamentului** — ce este echipamentul (locația, limitele
  racordului la rețea, intrările PV, puterile nominale) pentru un EMS sau
  un SCADA ([ghid](docs/attributes.md)).
- **Virtual BMS (experimental)** — mai multe pack-uri de baterii agregate
  într-un BMS servit unui invertor prin CAN (Pylontech LV), comandabil de un
  EMS în limitele configurate, cu armare ghidată, revenire lentă a
  pack-urilor și creștere de la 0. Încă nevalidat pe hardware: nu-l arma pe
  un invertor în funcțiune
  ([manual §11e](docs/MANUAL.ro.md#11e-virtual-bms--experimental)).
- **Nimic nu se șterge cât timp ceva îl folosește** — un dispozitiv, o
  instalație sau un șablon folosit spune ce îl folosește și oferă în loc
  Dezactivează.

**Northbound (sink-uri) — toate opt-in, per dispozitiv**
- **MQTT** — moduri `changed`/`all`, retain/QoS, TLS/mTLS, Last-Will +
  availability retained per device, heartbeat opțional,
  **Home Assistant autodiscovery** (device-uri separate per sursă,
  `unique_id` stabil `mbg_dev_*`, senzor de conectivitate, iar registrele
  scriabile devin entități **`number`/`select`** cu limite din template).
- **InfluxDB** — bucket per dispozitiv (auto-creat), timestamp = ora citirii,
  **buffer store-and-forward persistat pe disc** (zero pierderi la pană,
  replay idempotent cu timestamp-urile originale); o valoare neschimbată e
  rescrisă la fiecare 10 minute (`heartbeat_interval`), ca o stare constantă
  să nu arate ca o gaură. Tag-uri statice per
  dispozitiv/unitate (`battery_id = ${unit_id}`), iar totalurile unei instalații
  se pot scrie și sub o măsurare și nume de câmpuri alese de tine — așa
  supraviețuiește schimbării sursei un dashboard care își citește propria schemă.
- **Identitatea gateway-ului** — o instalare nouă numește dispozitivele noi
  sub id-ul propriu al gateway-ului (`mbg/<gateway>/devices/<id>`, bucket
  `<gateway>-<id>`), ca mai multe gateway-uri să împartă un broker și un
  InfluxDB; o instalare existentă își păstrează toate numele.
- **REST push** — POST periodic de telemetrie JSON către un URL/webhook,
  format `native`/`flat`, headere de auth mascate, fără redirecturi.
- **HTTP/JSON output** — valorile live ca feed read-only la
  `GET /api/meters/<id>` (stil Solar API).

**Metere virtuale**
- Emulări: **Carlo Gavazzi EM24** (Victron), **Fronius Smart Meter TS**,
  **SunSpec 213** — plus orice template YAML propriu.
- **Compozite multi-sursă**: rânduri din mai multe dispozitive
  (`dispozitiv.registru`), sume, constante; prag de prospețime per rând.
- **Politici de staleness** (`legacy`/`fail`/`sentinel`/`hold`) — absența nu
  se servește niciodată ca 0/false; sumele preiau calitatea celui mai slab
  membru.
- **Bloc de calitate in-band la 61440** (convenția v1) — starea datelor pe
  aceeași conexiune Modbus ([spec](docs/virtual-meter-spec.md)).
- Observabilitate completă: jurnal cu ultimele 1024 de query-uri, statistici,
  decode pe interval de adrese, watchdog de prospețime (sursă stale → serverul
  tace, fail-safe-ul consumatorului preia).

**Noduri ESP** — scrierea plăcilor ESP32/ESP8266 din browser și lista de
noduri sunt un proiect separat, open source, [multi-bus-gateway-esphome](https://github.com/sm26449/multi-bus-gateway-esphome),
în spatele login-ului gateway-ului
(`/api/auth/forward`), cu link din Devices (`ui.nodes_url`). Un nod care
publică prin MQTT e aici un dispozitiv MQTT obișnuit.

**Diagnostice (punere în funcțiune)**
- **Bus monitor** la nivel de cadru — hex TX/RX, decodare, latență,
  **fiecare retry ca intrare separată**; ring RAM-only, oprit implicit.
- **Register probe** — matrice tip de date × ordine de cuvinte
  (ABCD/CDAB/BADC/DCBA), hex + ASCII: bancul de lucru pentru endianness.
- **Payload sample** pentru picker-ul `json_path`; **scanare SunSpec**.

**Siguranța configurației**
- **Snapshot-uri automate** la fiecare modificare (50 păstrate) + manuale,
  **diff semantic** între snapshot-uri, **rollback** reversibil,
  **last-known-good boot seatbelt** (un config.yaml stricat e restaurat
  automat la boot).
- **Backup export/import ZIP** — secretele eliminate implicit (inclusiv
  token-urile din webhook); include registre per dispozitiv,
  template-uri, metere virtuale și presetări calculate;
  passkeys doar în backup-ul cu secrete. Import cu merge (secretele
  supraviețuiesc). Fișierele de identitate (`passkeys.json`, `audit.jsonl`)
  sunt create `0600`.

**Securitate (totul opt-in, implicit LAN de încredere)**
- **Login** cu sesiuni + lockout per IP; **roluri admin / operator / viewer**
  (operator = acțiuni live, fără modificări de configurație).
- **Passkeys (WebAuthn)** — cer context securizat (localhost sau hostname
  peste HTTPS).
- **Audit trail** JSONL rotit (login-uri, scrieri, exporturi; payload-uri
  redactate), **cheie API** (`X-API-Key`), **allowlist de IP-uri**,
  `ui.trusted_proxies` pentru reverse proxy (Traefik), HTTPS încorporat,
  **redirect spre adresa canonică** (`ui.canonical_url`, portiță `?local`).
- **Scrieri Modbus gated** — oprite implicit, allowlist din template cu
  `write_min`/`write_max`, **lease-uri dead-man crash-safe** (revert automat
  la `write_safe`), dispozitivul primar blocat implicit; orice dispozitiv nou
  pornește blocat la scriere, o scriere cere o autentificare sau o cheie API,
  iar pe o magistrală pe care un dispozitiv doar ascultă nu se transmite
  niciodată.
- **Două taburi nu se mai suprascriu** — orice scriere pe un dispozitiv
  poartă `ETag`-ul lui (`If-Match`); o modificare făcută între timp în altă
  parte e refuzată (412) și arătată, nu pierdută în tăcere.

**Observabilitate & UX**
- **`/metrics` Prometheus** (serii device/sink/vmeter/bus; loopback sau
  `security.metrics_allowlist`), pagina **Status** cu
  taxonomia erorilor, **jurnal de evenimente persistat**, `/health` corect
  pentru probe de container.
- **Alerte** — evenimente de dispozitiv, de ieșire, alarme de șablon,
  sănătatea magistralelor, contoare virtuale și praguri. Pentru notificări
  pe SMS, Telegram, e-mail sau orice alt canal ajung la
  **[Klopot](https://klopot.dev)** ca evenimente structurate, cu un pachet
  de configurare descărcabil; MQTT și un webhook pentru automatizările tale
  ([ghid](docs/alerts-webhooks.md)).
- **i18n EN+RO** — toată interfața în ambele limbi, cu pluralul și formatul
  de dată ale limbii (limbile = fișiere `ui/languages/*.json`, fără rebuild),
  **fus orar configurabil** pentru rapoartele lunare, WebSocket real-time,
  hot-reload aproape peste tot.

## 🔌 Metere virtuale

Un singur meter la punctul de racord măsoară tot. Dar Victron vrea un
*Carlo Gavazzi EM24*, Fronius vrea un *Fronius Smart Meter*, altul vrea
SunSpec. În loc să cumperi trei metere, le **definești ca template-uri** și
le servești pe toate din sursele pe care le ai deja — fiecare ca server
Modbus-TCP izolat, alimentat din valorile live.

```mermaid
flowchart LR
    SRC["Surse: Modbus · HTTP/JSON · MQTT"] --> ENG["Virtual Meter Engine"]
    ENG -->|"hartă EM24 :1502"| V["Victron ESS"]
    ENG -->|"Fronius SM :502"| F["Fronius DataManager"]
    ENG -->|"SunSpec 213"| X["orice client SunSpec"]
```

**Două moduri:** ① rulezi *în paralel* cu meterul real ca să validezi fără
risc, apoi ② *consolidezi* — meterul virtual îl înlocuiește pe cel fizic. Cu
observabilitate completă (query log) tot drumul — exact instrumentul cu care
am făcut reverse-engineering la protocolul Fronius Smart Meter.

### Metere compozite (agregator multi-sursă)

Un meter virtual poate aduna registre din **mai multe surse deodată** —
meter Modbus + invertor HTTP + senzori MQTT — într-o singură hartă Modbus
TCP și într-un feed JSON (`/api/virtual-meters/<id>/values`): un PLC/SCADA
citește totul dintr-un singur poll.

**Convenția de staleness** (absența nu se servește NICIODATĂ ca 0/false —
o valoare înghețată poate conduce greșit o buclă de control):

| Politică (`on_stale`) | Registru stale/lipsă | Folosire |
|---|---|---|
| `legacy` (implicit) | comportamentul clasic single-source: un singur watchdog pe instanță | meterele existente — neatinse |
| `fail` | citirea care îl atinge → **excepție Modbus**; blocurile peste el sunt refuzate (fără adevăr parțial) | consumatori de control (Victron, PLC) |
| `sentinel` | **N/A SunSpec**: float→NaN, int16→0x8000, uint16→0xFFFF… | consumatori care înțeleg santinelele |
| `hold` | ultima valoare, plafonat la `max_hold_s`, apoi ca `fail` | display-uri tolerante |

O excepție: un **contor de energie cumulativ** al unui metru redundant rămâne la
ultima valoare cât timp sursa lui lipsește, la orice politică și fără limita
`max_hold_s`. Este în continuare adevărat („livrat până acum") și nu sare la
totalul altui contor, dar nu se mișcă: nu factura după el cât timp sursa e căzută.

Sumele preiau calitatea **celui mai slab** membru — niciodată sume parțiale.
Opțional, **blocul de calitate in-band la 61440** pune starea datelor chiar
pe conexiunea Modbus ([spec](docs/virtual-meter-spec.md)).

![Virtual Meters — Logs](docs/img/vm-logs.png)

## Instalare rapidă

```bash
git clone https://github.com/sm26449/multi-bus-gateway.git
cd multi-bus-gateway
cp .env.example .env
# cele patru secrete OBLIGATORII (MQTT, InfluxDB ×2, Grafana), la întâmplare; păstrează o copie a lui .env
for v in MQTT_PASSWORD DOCKER_INFLUXDB_INIT_PASSWORD DOCKER_INFLUXDB_INIT_ADMIN_TOKEN GF_SECURITY_ADMIN_PASSWORD; do
  sed -i "s|^# *$v=.*|$v=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')|" .env
done
docker compose pull           # imaginile publicate
docker compose up -d          # stack COMPLET: gateway + MQTT (mosquitto) + InfluxDB + Grafana
# Parola de admin generată la primul boot (afișată o singură dată):
docker compose logs multi-bus-gateway | grep -A3 'FIRST RUN'
# UI: http://localhost:8080 · Grafana: :3000 · (MQTT Explorer: --profile debug, 127.0.0.1:4000)
```

Nimic extern de instalat: broker-ul e inclus și gateway-ul publică în el
din prima (host implicit `mosquitto`), Explorer-ul (la cerere, `--profile debug`) arată topicele curgând,
iar InfluxDB se auto-configurează la primul boot. Vrei minimal?
`docker compose up -d multi-bus-gateway mosquitto`. Broker/Influx propriu?
Le schimbi din UI când vrei — cele incluse sunt containere obișnuite.
Câte o pagină pentru: [ce înseamnă o alarmă](docs/alarms.ro.md) ·
[discul e plin](docs/disk-full.ro.md) · [înlocuirea unui dispozitiv defect](docs/replace-device.ro.md) ·
[predarea unei instalații](docs/handover.ro.md).

Rulezi deja un stack pe rețeaua partajată (broker + Influx existente)?
Folosește overlay-ul și pornește doar gateway-ul — rețeaua e cea existentă
(implicit `pv-stack-network`, configurabil prin `PV_STACK_NETWORK`):

```bash
docker compose -f docker-compose.yml -f docker-compose.external-network.yml \
  up -d multi-bus-gateway
```

### Imaginea prebuilt (fără build local)

O imagine multi-arch (amd64 + arm64, inclusiv Raspberry Pi) este publicată în
GitHub Container Registry la fiecare release:

```bash
docker run -d --name multi-bus-gateway --restart unless-stopped \
  -p 8080:8080 -p 1502-1512:1502-1512 -p 502:502 \
  --sysctl net.ipv4.ip_unprivileged_port_start=0 \
  --env-file .env -v "$PWD/config:/app/config" \
  ghcr.io/sm26449/multi-bus-gateway:latest
```

> **Notă:** `docker run` pornește DOAR gateway-ul — fără broker-ul MQTT
> inclus, deci setează `MQTT_BROKER` spre un broker existent (sau folosește
> compose-ul, care aduce tot stack-ul).

Cu compose aceeași imagine e implicită: `docker-compose.yml` numește
`ghcr.io/sm26449/multi-bus-gateway:${MBG_VERSION:-latest}`, deci

```bash
sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION=3.120.1' >> .env
docker compose pull && docker compose up -d
```

rulează un release fără niciun build (`docker compose build` construiește
în continuare din sursă când vrei). Bridge-ul serial RTU e publicat la fel,
ca `ghcr.io/sm26449/multi-bus-gateway-serial-bridge`. Upgrade și rollback
pe tag: [docs/upgrade-guide.md](docs/upgrade-guide.md); cum se face un
release: [docs/releasing.md](docs/releasing.md).

> **Porturi:** `8080` = Web UI · `1502-1512` = metere virtuale (extinde cu
> `VMETER_PORT_START/END`) · `502` = portul Modbus standard pe care unii
> consumatori îl interoghează (scoate-l dacă e ocupat pe host; fiind port
> privilegiat iar aplicația rulând non-root din 3.24.1, cere sysctl-ul
> `net.ipv4.ip_unprivileged_port_start=0` de mai sus — scoate-le împreună). Pentru RTU
> pornește bridge-ul serial inclus — `docker compose --profile rtu-bridge up -d`
> (recomandat) — sau treci adaptorul în container (`devices:` în compose).
> Ghid complet: [docs/MANUAL.ro.md](docs/MANUAL.ro.md).

### InfluxDB și Grafana

Sunt **incluse în stack-ul implicit** — nimic de pornit separat. La primul
boot InfluxDB se auto-configurează (org/bucket `multibus`; schimbă
parola/token-ul din `.env`), apoi activezi sink-ul din UI (Sistem →
Setări → InfluxDB) și lipești token-ul. Grafana: `http://localhost:3000`. Nu le
vrei? `docker compose up -d multi-bus-gateway mosquitto` pornește doar
nucleul.

## Configurare

> **Poți configura tot din UI.** Conexiunile dispozitivelor, MQTT și InfluxDB
> sunt editabile live — salvate în `config/config.yaml` (volum montat) și
> aplicate **fără restart**. Variabilele `.env` sunt **opționale**: doar
> pre-populează un deploy nou sau fixează valori într-un setup imutabil. O
> setare dată prin env are întâietate și apare **blocată** în UI. Atenție:
> în `docker-compose.yml` liniile de pass-through `environment:` pentru
> Modbus/MQTT/InfluxDB vin **comentate** — decomentează-le pe cele dorite,
> altfel o valoare din `.env` nu ajunge niciodată în container (cu `docker
> run` simplu, `--env-file .env` le transmite direct pe toate).

Esențialul din `.env` (lista completă în [manual](docs/MANUAL.ro.md#3-prima-configurare)):

```bash
MODBUS_HOST=192.168.1.100     # dispozitivul primar
MQTT_BROKER=mosquitto
INFLUXDB_ENABLED=false
UI_PORT=8080
API_KEY=                      # opțional: cere X-API-Key la modificări
```

Fișiere sub `config/` (volum): `config.yaml` (tot ce e global + devices),
`selected_registers.json` + `devices/<id>/selected_registers.json` (selecțiile
de registre), `templates/` (template-uri vmeter), `virtual_meters.yaml`
(instanțe), `snapshots/` (snapshot-uri automate), `audit.jsonl`,
`events.jsonl`, `passkeys.json`.

## Interfața web

Un singur rând de navigare — **Tablou de bord** · **Active** (Dispozitive,
Contoare virtuale, Virtual BMS) · **Configurare** (Reguli, Șabloane) ·
**Sistem** (Diagnostic, Setări) · **Status**. Pagina unui dispozitiv își
grupează filele în Live, Date, Configurare și Diagnostic; tot ce îl schimbă e
în meniul lui ⋯. Tot ce ține de un singur dispozitiv stă la dispozitiv, nu
într-un meniu global. Tur complet, tab cu tab: [manual §4](docs/MANUAL.ro.md#4-interfața-web-filă-cu-filă).

## API

Peste 140 de endpoint-uri REST + WebSocket, grupate pe domenii (dispozitive,
registre, metere virtuale, diagnostice, configurație, snapshot-uri, audit,
metrics), fiecare cu rolul minim necesar — referința completă, întreținută manual
și verificată față de rutele din cod: **[docs/API.md](docs/API.md)**.

```bash
curl -s http://localhost:8080/api/status | jq .devices
curl -s http://localhost:8080/metrics | grep gateway_device_up
```

## Securitate

Implicit, appliance-ul e gândit pentru un **LAN de încredere** — totul e
deschis local și fiecare strat de apărare e opt-in:

> **🔐 Prima pornire generează un login.** O instalare proaspătă (fără
> `config.yaml`) pornește cu autentificarea **activată**: e generată o parolă
> de admin, stocată hash-uit și tipărită **o singură dată** în log —
> `docker compose logs multi-bus-gateway | grep -A3 'FIRST RUN'`. Schimb-o
> după primul login (Settings → Security). Pe bare-metal UI-ul ascultă
> implicit doar pe `127.0.0.1`; imaginea de container setează explicit
> `UI_HOST=0.0.0.0` (expunerea o controlează maparea de porturi din compose).
> Oricine ajunge la port ajunge și la scrierile Modbus și la serverele de
> metere virtuale — tratează accesul în consecință.

- **Login + roluri** (admin/operator/viewer), lockout per IP, **passkeys
  WebAuthn**, sesiuni HttpOnly glisante 7 zile.
- **Cheie API** (`API_KEY` → `X-API-Key` pe modificări), **allowlist de
  IP-uri**, **HTTPS** încorporat sau prin reverse proxy cu
  `ui.trusted_proxies` (Traefik), **adresă canonică** (`ui.canonical_url`)
  cu portița `?local`.
- **Scrieri Modbus** oprite implicit și, chiar activate, permise doar pe
  registre declarate writable în template, cu limite și lease-uri dead-man;
  **audit trail** pentru tot.
- Gărzi SSRF pe fetch-urile server-side, redirecturi refuzate, CSRF pe
  origin, secrete redactate din loguri și backup-uri.

Detalii și pași concreți: [manual §16](docs/MANUAL.ro.md#16-securitate).

## Structura proiectului

```
multi-bus-gateway/
├── main.py                    # Punctul de pornire
├── config/                    # Volumul de configurație (exemple, șabloane de contoare virtuale)
├── docs/                      # Manual EN/RO, API, ghiduri
├── multibus/                  # Pachetul Python (motorul gateway-ului)
│   ├── api/                   # Aplicația FastAPI, WebSocket, pornire și oprire
│   ├── routes/                # Rutele REST, pe domenii
│   ├── lifecycle/             # Snapshot-uri, restaurare, conținutul unui backup
│   ├── commissioning/         # Descoperire, scanare, verificare la adăugare
│   ├── control/               # Reguli, secvențe, comenzi, lease-uri de scriere
│   ├── devices/               # Dispozitive, instalații, registre calculate
│   ├── outputs/               # MQTT, InfluxDB, REST push, OPC UA, contoare virtuale, alerte
│   ├── vbms/                  # Virtual BMS (experimental)
│   ├── vendors/               # Ce ține de un singur producător
│   ├── transports/            # Modbus TCP/RTU, HTTP, MQTT, CAN
│   ├── catalog/ · codec/      # Șabloane, nume standard · decodarea registrelor
│   ├── core/                  # Configurație, audit, jurnal de evenimente
│   └── device_templates/      # Hărțile de registre incluse
├── ui/                        # Interfața, JavaScript simplu (textele în ui/languages/)
├── tests/                     # Suita de teste (pytest)
├── mosquitto/config/          # Configurația brokerului inclus
├── serial-bridge/             # Bridge-ul serial (profilul rtu-bridge)
├── scripts/                   # Accesul la porturile seriale
├── Dockerfile · docker-compose.yml · docker-compose.external-network.yml
└── CHANGELOG.md
```

## Folosirea unui stack MQTT / InfluxDB existent

Ca să conectezi gateway-ul la brokere/baze pe care le rulezi deja (în locul
celor incluse), setează detaliile de conexiune din UI (Sistem → Setări → MQTT / InfluxDB) —
se salvează în `config/config.yaml` și se aplică live, fără restart — și
pornește doar serviciul gateway:

```bash
docker compose up -d multi-bus-gateway
```

Preferi pre-popularea din environment? Liniile `environment:` aferente din
`docker-compose.yml` vin **comentate**, deci întâi decomentează-le acolo pe
cele necesare, apoi setează-le în `.env` — de ex. `MQTT_BROKER`, `MQTT_PORT`,
`INFLUXDB_URL`, `INFLUXDB_TOKEN` (vezi `.env.example` pentru lista completă).
Variabilele sunt **fără prefix** (aplicația citește `MODBUS_HOST`); o valoare
din env are întâietate față de UI/yaml la fiecare pornire și apare **blocată**
în UI. `API_KEY` e acceptat și ca `JANITZA_API_KEY` (compatibilitate
istorică).

## Dezvoltare

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python main.py --debug

# teste (imaginea de test are pytest; cea de runtime NU)
docker build -f Dockerfile.test -t multi-bus-gateway:test .
docker run --rm -v "$(pwd)":/app -w /app --entrypoint sh \
  multi-bus-gateway:test -c "python -m pytest -q"
```

## Contributing

Ai găsit un bug sau vrei o funcționalitate? Deschide un issue pe
[GitHub Issues](https://github.com/sm26449/multi-bus-gateway/issues).
Hărțile de registre contribuite (template-uri, CSV) sunt binevenite — cu
proveniență verificabilă, vezi [docs/device-catalog.md](docs/device-catalog.md).

## Istoric

Multi-Bus Gateway 3.0.0 (iulie 2026) este succesorul direct al proiectului
[Janitza UMG 512 Modbus/MQTT monitor](https://github.com/sm26449/janitza-monitor)
(martie 2026): același motor de citire, verificat în teren, generalizat
într-un gateway de protocol — surse multiple, catalog de template-uri,
metere virtuale compozite cu bloc de calitate in-band și o interfață de
operator cu diagnostice de punere în funcțiune. Janitza UMG 512-PRO rămâne
un dispozitiv de primă clasă (template inclus, hartă de registre
verificată). Fiecare versiune de atunci este în [changelog](CHANGELOG.md).

## Autori

Construit de **Stefan Maldaianu** ([stefan@multibus.dev](mailto:stefan@multibus.dev)),
cu asistență la dezvoltare din partea Claude (Anthropic). Codul, logica de control și
interfața au fost auditate și de Codex (OpenAI) și DeepSeek; ce au găsit și am putut
confirma este corectat în versiunile publicate.

## License

**GNU Affero General Public License v3.0 sau ulterioară (AGPL-3.0-or-later)**
— software liber și open source.

Copyright (c) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>

Poți folosi, studia, modifica și distribui acest software, **inclusiv
comercial**. Condiția AGPL: dacă distribui versiuni modificate — sau le
oferi ca **serviciu în rețea** (SaaS) — trebuie să pui la dispoziția
utilizatorilor **codul sursă complet**, sub aceeași licență. Termeni
compleți în [LICENSE](LICENSE) ·
<https://www.gnu.org/licenses/agpl-3.0.html>

Hărțile de registre incluse sunt date factuale de interoperabilitate,
transcrise din documentația Modbus publică a producătorilor sau, unde nu
există, din implementări ale comunității; fiecare hartă își spune sursele —
proveniența și poziția de licențiere în
[docs/VENDOR-DATA.md](docs/VENDOR-DATA.md).

---

**Disclaimer**: Acest software este furnizat „ca atare", fără nicio
garanție. Folosește-l pe propriul risc când monitorizezi sisteme energetice
critice.
