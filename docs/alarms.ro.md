# Ce înseamnă fiecare alarmă și ce faci

*[English](alarms.md)*

**Analiză → Alarme** arată ce nu e în regulă acum și ce s-a întâmplat fără ca cineva
să confirme. *Confirmă* spune că ai văzut: nu repară și nu oprește nimic. O alarmă
încheiată pleacă din listă după ce e confirmată; ultimele 500 rămân dedesubt.

Lista merge singură. **Anunțul pe telefon nu:** la o instalare nouă, trimiterea
alertelor e oprită. Pornește-o în **Sistem → Setări → Alerte** și dă-le unde să
ajungă: un topic MQTT sau o adresă web.

Sunt două niveluri, eroare și avertisment. În tabele, … ține locul unui nume sau al unui
număr. Textele alarmelor sunt în engleză în ambele limbi ale interfeței, în afară de cele despre ordinul distribuitorului.

## Dispozitive

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `down — …` | gateway-ul nu a mai citit nimic din dispozitiv de 45 s (120 s după o pornire). Motivul urmează | Alimentare, cablu, adresă. Motivul spune unde să cauți: *nu răspunde* = alimentare sau adresă; *conexiune refuzată* = portul; *nu răspunde pe Modbus* = unit id, firele A/B, viteza și paritatea. Un dispozitiv care doarme cu soarele nu dă alarmă noaptea. Dispozitiv nou? [replace-device.ro.md](replace-device.ro.md) |
| `read latency … ms exceeds … ms` | dispozitivul răspunde încet (limita implicită 1000 ms) | Magistrală aglomerată sau logger lent: intervale mai lungi în ⋯ → **Interogare…**, mai puține măsurători, sau o limită mai mare în Setări → Alerte |
| numele unui defect sau al unei alarme a dispozitivului | îl raportează chiar dispozitivul, printr-un câmp pe care șablonul îl marchează ca alarmă | Caută codul în manualul dispozitivului. Gateway-ul doar îl transmite |
| `above danger limit …`, `above warning limit …`, `below danger limit …`, `below warning limit …` | o valoare a trecut de o limită pusă de tine. Oprit până pornești *Praguri de valori* în Setări → Alerte | Verifică valoarea la fața locului. O limită greșită se schimbă în ⋯ → **Măsurători…** |
| `PQ event …` | un contor a înregistrat o cădere, o creștere sau o întrerupere de tensiune. S-a încheiat deja când apare | Uită-te la eveniment în Analiză → Calitatea energiei, apoi confirmă |

## Magistrale seriale

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `line errors …/min (frame, parity, overrun, break) over …/min` | ce vine pe fire e stricat | Viteză și paritate egale la toate unitățile, terminator doar la cele două capete, ecranul, distanța față de cablurile de forță. O fac și două unități cu aceeași adresă |
| `bus silent for … s while asked (limit … s)` | gateway-ul întreabă și nu răspunde nimeni de pe magistrală | Firul e întrerupt, A și B sunt inversate, sau totul de pe ea e fără curent |
| `… TCP reconnects in … s (limit … per 10 min)` | conexiunea cu bridge-ul serial cade mereu | Rețeaua sau Wi-Fi-ul până la bridge; alt program conectat la același port |

## Contoare virtuale

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `not serving — its consumers get no live answer for … s (source stale beyond the hold)` | cine citește contorul (un invertor, de exemplu) nu primește nimic și trece în starea lui de siguranță | Repară dispozitivul sursă: are alarma lui |
| `serving HELD values for … s (its source is stale)` | se dau ultimele valori bune, pentru scurt timp | La fel ca mai sus, mai devreme |
| `no request from its consumer for … s — the consumer stopped polling (lost its meter?)` | nu mai cere nimeni valorile | Consumatorul: e pornit, are adresa și portul corecte. O face și unul care doarme noaptea |

## Reguli și scrieri

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `rule '…' cannot apply … on …: … failures in a row (…)` | dispozitivul nu primește ce trimite regula; protecția poate să nu funcționeze | Motivul e în paranteză: scrieri oprite, dispozitiv blocat, fără răspuns. Încearcă de mână comanda, din dispozitiv |
| `evaluation failed: …`, `rule '…' could not be loaded and is inactive: …` | regula nu mai hotărăște nimic | Deschide-o în Automatizări, corecteaz-o, salvează |
| `rules.yaml could not be loaded — ALL rules are inactive until it is repaired: …` | **nu merge nicio regulă** | Restaurează ultimul punct de restaurare sau repară fișierul |
| `armed rule(s) … stopped (…) — nothing was released: their targets hold their last values.` | au dispărut reguli din fișier; dispozitivele țin ultima valoare primită | Adu regulile înapoi sau pune valoarea sigură din pagina dispozitivului |
| `no rule is deciding` | motorul de reguli s-a oprit | Repornește gateway-ul și păstrează jurnalul pentru un raport |
| `rule … left armed: …`, `rule … left armed and … did not take the safe values (…)` | o regulă a fost oprită, dar dispozitivul nu a revenit la valoarea sigură | **Verifică dispozitivul** și trimite de mână valoarea sigură |
| `…: the safe value after its write lease (… …) has not been confirmed for … s (… attempts): …` | o scriere temporară s-a încheiat și dispozitivul nu a confirmat revenirea | **Verifică dispozitivul.** Se reîncearcă până răspunde |
| `sequence …: …` | o secvență a fost întreruptă, de o repornire de exemplu | Uită-te în ce stare e instalația înainte să o pornești din nou |

## MQTT și InfluxDB

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `MQTT` `down — not responding` | fără conexiune la broker: Home Assistant și alte programe văd valori vechi. Alarma nu spune de ce | Sistem → Setări → MQTT: adresa, utilizatorul, parola. Jurnalul numește cauza; `docker compose ps mosquitto` |
| `InfluxDB` `down — not responding` | istoricul nu se scrie; punctele așteaptă cel mult 120 de minute | `docker compose ps influxdb`, și [e discul plin](disk-full.ro.md)? |
| `InfluxDB rejects writes (auth/bucket) — token rotated or bucket missing; points are buffering until fixed` | tokenul sau bucket-ul e greșit | Sistem → Setări → InfluxDB: lipește tokenul corect |
| `store-and-forward buffer … points exceeds …` | așteaptă multe puncte | InfluxDB lipsește sau e lent: vezi cele două rânduri de mai sus |
| `… point(s) dropped (store-and-forward buffer full or too old) — raise the buffer size/retention` | partea aceea de istoric e pierdută | Repornește InfluxDB; golul rămâne |
| `… point(s) rejected by InfluxDB (field-type/schema conflict) — check the field types, not the buffer` | o valoare și-a schimbat tipul (număr, text) după o schimbare de model | Dă măsurătorii alt nume sau folosește un bucket nou |

## Gateway-ul

| Alarma | Ce înseamnă | Ce faci |
|---|---|---|
| `the disk is almost full: … MB left for …`, `the disk is full, nothing can be saved in …: make room, then save again` | în curând, sau deja, nu se mai poate salva nimic | [disk-full.ro.md](disk-full.ro.md) |
| `config.yaml failed to load — running on last-known-good/defaults; saves disabled until repaired`, `config.yaml could not be reloaded — the running configuration was kept; saves disabled until repaired` | fișierul e stricat, de o editare de mână de exemplu; gateway-ul merge pe ultima copie bună | Restaurează un punct de restaurare ([troubleshooting.md](troubleshooting.md#container-restarts-or-will-not-start), EN) |
| `config.yaml written by … but … is running — saving from this version drops newer settings` | o versiune mai veche rulează pe o configurație mai nouă | Revino la versiunea nouă înainte să salvezi ceva |

Nu e aici? Jurnalul de evenimente (**Sistem → Status → Evenimente**) are rândurile de
dinainte; [troubleshooting.md](troubleshooting.md) (EN) merge după simptom. Pentru
programe: [alerts-webhooks.md](alerts-webhooks.md) (EN).
