# Predarea unei instalații

*[English](handover.md)*

O listă de verificare pentru ziua în care o instalație trece la proprietar sau de la
un om de întreținere la altul.

## Înainte

- [ ] **Analiză → Alarme** e goală, sau fiecare rând are o explicație.
- [ ] **Analiză → Lista de puncte** → **Raport de recepție**: verifică valorile față de
      dispozitive, tipărește, semnează.
- [ ] Regulile: care sunt armate, care sunt în shadow și ce face fiecare, în scris.
- [ ] Fusul orar e corect (**Sistem → Setări → General**): el hotărăște unde se
      termină o zi și o lună.
- [ ] Numele, locurile și numerele de serie sunt completate (dispozitiv ⋯ →
      **Despre (atribute)…**).

## Accesul

- [ ] **Conturile** (**Sistem → Setări → Securitate**): noul proprietar își pune
      propria parolă de administrator. Schimbarea oricărei parole îi deconectează pe
      toți ceilalți.
- [ ] Șterge passkey-urile celor care pleacă.
- [ ] **Tokenurile de serviciu** (aceeași pagină): revocă-le pe cele de care nu mai are
      nimeni nevoie. Fiecare program are tokenul lui.
- [ ] Dacă `API_KEY` e pus în `.env`, schimbă-l acolo și rulează
      `docker compose up -d multi-bus-gateway`.
- [ ] **Cele patru parole ale stivei** sunt în `.env`. Predă fișierul pe o cale sigură.
      Parola brokerului se schimbă acolo, apoi
      `docker compose up -d mosquitto multi-bus-gateway`, și în fiecare alt program
      care folosește brokerul. InfluxDB și Grafana le iau din `.env` **doar la prima
      pornire**; mai târziu se schimbă în paginile lor.
- [ ] Accesul de la distanță al celui care pleacă (VPN, router, chei SSH) e închis.

## Alertele

- [ ] La o instalare nouă, trimiterea alertelor e **oprită**. Hotărâți cine e anunțat,
      configurați în **Sistem → Setări → Alerte**, apăsați **Test** și vedeți că
      ajunge. Gateway-ul trimite în MQTT și la o adresă web; nu trimite singur e-mail
      sau SMS.
- [ ] Arată-i proprietarului lista de alarme și [ce înseamnă o alarmă](alarms.ro.md).

## Copiile

- [ ] Un backup **cu secrete**, păstrat de noul proprietar în afara mașinii, plus
      `.env`. Ce nu conține: [operations.md](operations.md#what-to-back-up) (EN).
- [ ] Dacă există pagina de noduri ESP: backupul ei separat, pe care niciun backup al
      gateway-ului nu îl conține ([cum](operations.md#what-to-back-up), EN). Fără el,
      plăcile trebuie instalate din nou prin USB.
- [ ] Istoricul, dacă îl vrea:
      [comenzile](operations.md#the-history-and-the-other-volumes) (EN). Spune-i
      cât se păstrează: **Setări → InfluxDB → Cât se păstrează istoricul**.
- [ ] Cel care pleacă își șterge copiile: un backup cu secrete deschide gateway-ul.

## Ce lași la fața locului

Adresa paginii, versiunea (în josul paginii), unde e mașina și din ce e alimentată,
[înlocuirea unui dispozitiv](replace-device.ro.md), [discul e plin](disk-full.ro.md)
și un număr de telefon.
