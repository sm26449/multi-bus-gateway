# Discul e plin

*[English](disk-full.md)*

## Ce vezi

- **Status** arată *discul e aproape plin* (sub 100 MB **și** sub 10 % liberi) sau
  *discul e plin, nu se poate salva nimic*. **Analiză → Alarme** are același rând.
- O salvare răspunde *discul e plin* (HTTP 507). Nimic nu rămâne scris pe jumătate:
  configurația veche rămâne.

Citirea dispozitivelor, MQTT și contoarele virtuale merg mai departe. Ce nu se poate
scrie se pierde sau așteaptă în memorie: evenimentele noi, lista de alarme, auditul și
măsurătorile, dacă InfluxDB e pe același disc.

*… nu poate fi scris* e altceva: directorul e al altui utilizator sau discul a fost
montat doar pentru citire, adesea un card SD pe moarte.

## Află ce îl umple

În directorul cu `docker-compose.yml`:

```bash
df -h .
sudo du -xsh config
docker system df -v
```

Fișierele gateway-ului au limite: 50 de puncte de restaurare, două jurnale de audit de
circa 12 MB fiecare, ultimele 300 de evenimente, 500 de alarme trecute și 30 MB de jurnal pe
container. Ce crește e de obicei **istoricul din InfluxDB**, imaginile Docker vechi sau
altceva de pe mașină.

## Fă loc

```bash
docker image prune -a          # imaginile pe care nu le folosește niciun container (întreabă întâi); se pot descărca din nou
sudo journalctl --vacuum-size=100M
ls -lh *.tgz                   # arhive vechi de backup: mută-le pe altă mașină
```

Pentru istoric, păstrează mai puține zile într-un bucket. **Asta șterge punctele mai
vechi:**

```bash
docker compose exec influxdb influx bucket list
docker compose exec influxdb influx bucket update --id <ID> --retention 30d
```

InfluxDB eliberează spațiul la următoarea curățare, nu imediat.

**Nu șterge** `config.yaml`, fișierele terminate în `.good`, `devices/` sau volumul
InfluxDB. `docker compose down -v` șterge istoricul.

## După aceea

Nu ai nimic de repornit. Gateway-ul încearcă singur discul din nou; rândul dispare din
Status și alarma se încheie. Repetă apoi salvarea refuzată. Dacă mașina a rămas fără
curent cât discul era plin, uită-te în **Status** după o configurație care nu s-a
încărcat.

Vezi și: [ce înseamnă o alarmă](alarms.ro.md) · [operations.md](operations.md) (EN)
