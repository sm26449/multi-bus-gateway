# Înlocuirea unui dispozitiv defect

*[English](replace-device.md)*

Păstrează dispozitivul în gateway și schimbă doar ce diferă. **Nu îl șterge ca să
adaugi altul:** după id-ul lui îl cunosc topicurile MQTT, entitățile din Home
Assistant, baza de date, regulile și contoarele virtuale.

Fă întâi un punct de restaurare: **Sistem → Setări → Backup și restaurare →
Snapshot-uri și revenire**. Lucrul în tabloul electric e pentru un electrician
autorizat.

## Înainte să îl conectezi pe cel nou

1. Dacă există reguli care scriu în dispozitiv, trece-le în shadow (**Configurare →
   Reguli**). Blochează-i și scrierile: ⋯ → **Blochează scrierile**.
2. Pune pe dispozitivul nou aceleași setări de comunicație: adresa (unit id), viteza,
   paritatea și biții de stop, sau adresa IP. Le găsești în dispozitiv, la ⋯ →
   **Arată setările**. Două unități cu aceeași adresă pe o magistrală se încurcă una pe
   alta, deci pune adresa înainte să fie conectate amândouă.

## Același model, aceeași adresă

Nu ai nimic de schimbat. Citirea repornește singură, iar alarma se încheie atunci.

## Același model, altă adresă

⋯ → **Editează conexiunea…**, pune adresa nouă, testează conexiunea și salvează.
Istoricul continuă în același loc.

## Alt model

1. ⋯ → **Editează dispozitivul…** → *Model*, alege șablonul nou. Pagina spune câte
   valori rămân cu setările tale, care sunt noi, care dispar și ce folosește valorile
   care dispar.
2. Schimbă *Conexiunea* dacă e cazul, uită-te la lista schimbărilor, apoi salvează.
   Citirea repornește.
3. Valorile cu același nume continuă în același istoric. O valoare cu altă unitate de
   măsură își pierde limitele puse în unitatea veche.
4. Comenzile pe care modelul nou nu le are sunt oprite. Verifică **Comenzi și legări…**
   și ce citește un contor virtual sau o regulă.

## După aceea

- **Compară** două-trei valori cu ecranul dispozitivului, iar semnul puterii cu ce
  curge în realitate. Un contor cu transformatoare de curent are nevoie din nou de
  raportul lor.
- **Energia.** Contorul nou pornește de la alt număr. Pagina Energie vede că un contor
  a luat-o de la capăt, numără ambele părți și o spune sub lună.
- **Regulile.** Citește previzualizarea fiecărei reguli care folosește dispozitivul,
  apoi armeaz-o din nou. Deblochează scrierile (⋯ → **Deblochează scrierile…**) când
  valorile sunt corecte.
- **Actele.** Scrie numărul de serie nou în ⋯ → **Despre (atribute)…**.
- Confirmă alarma veche în **Analiză → Alarme**.

Vezi și: [ce înseamnă o alarmă](alarms.ro.md) · [MANUAL.ro.md](MANUAL.ro.md) ·
[rtu-serial.md](rtu-serial.md) (EN)
