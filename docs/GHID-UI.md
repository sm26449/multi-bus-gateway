# Ghid vizual al interfeței — Multi-Bus Gateway

> Ghid în română, pentru versiunea 3.120.0 (decembrie 2026). Același ghid în
> engleză: [UI-GUIDE.md](UI-GUIDE.md). Referința completă este [MANUAL.ro.md](MANUAL.ro.md) (română) /
> [MANUAL.md](MANUAL.md) (engleză).

Un tur cu imagini al paginilor din interfața web. Capturile sunt făcute pe un
**gateway demo** cu dispozitive simulate, pe o rețea de documentație
(`192.0.2.0/24`), fără nicio adresă, nume sau instalație reală. Amplasamentul
demo este pus la New York, ca invertoarele să aibă soare când se fac capturile. Demo-ul are:

- un contor de rețea **Janitza UMG 512-PRO** (Modbus TCP);
- o **Instalație** pe acoperiș („Roof PV”) cu trei invertoare Fronius și
  totalurile lor, citite prin Solar API (HTTP);
- încă un invertor („Inverter barn”, SunSpec prin Modbus TCP), care primește o
  limită de putere;
- un banc de baterii („Battery bank”) cu două pachete Seplos, doar ascultate
  (**listen-only**, `rtu_tap`);
- un UPS („Server room UPS”) fără conexiune proprie, măsurat de două contoare
  **Eastron SDM630**, unul pe intrare și unul pe ieșire;
- o pompă de piscină („Pool pump”) pe un variator **Delta VFD-EL**, cu comenzi,
  și două acțiuni rapide pentru ea;
- un bridge RS-485 („Workshop RS-485”) cu două contoare pe magistrala lui;
- un **Victron GX** citit prin MQTT, cu bateria și un senzor ca și componente;
- o placă cu patru intrări digitale („Operator contacts”), adică contactele unui
  distribuitor simulat, și **DRM** configurat pe ele;
- un **Contor virtual** EM24 servit din contorul de rețea;
- o regulă pentru pompă, în **probă**, și regula de export, **armată** pe
  invertorul simulat;
- un **Virtual BMS** peste cele două pachete Seplos, dezarmat;
- InfluxDB pentru istoric și un invertor SunSpec fictiv („Demo Solar
  DS-8000-3P”) pentru scanarea SunSpec.

Interfața din capturi este în română. Numele dispozitivelor demo și ale unor
măsurători din șabloane sunt în engleză.

Bara de sus e aceeași peste tot: **Tablou de bord** · **Acțiuni** ·
**Analiză ▾** (Energie, Istoric, Alarme) · **Active ▾** (Dispozitive, Contoare
virtuale, Virtual BMS *Experimental*, DRM, Lista de puncte, Verificarea instalării,
Șabloane) · **Automatizări** · **Sistem ▾** (Diagnostic, Setări) · **Status** ·
**?** (Ajutor). Un grup deschide un mic meniu. În dreapta sunt limba și tema
(clar / întunecat). Pe un ecran îngust rândul se strânge într-un singur buton, **Meniu de navigare**.
Pe telefon antetul are un singur rând: acest buton, cu numele paginii în care ești,
și semnul de stare. Meniul lui umple ecranul: întâi Tablou de bord, Acțiuni, Alarme,
Automatizări și Status, apoi celelalte pagini sub titlul grupului lor, apoi limba,
tema și, separat de ele, deconectarea.
Bara de jos arată dacă pagina e conectată la gateway, ritmurile de citire (Timp
real / Normal / Lent), ora ultimei actualizări și versiunea.

Intrarea **Status** poartă singurul semn de stare: nimic când totul e bine, un
număr galben sau roșu când ceva necesită atenție (același număr ca pe pagina
Status), o antenă tăiată când gateway-ul nu răspunde. Pe telefon semnul rămâne
lângă acel buton.

Semnul **?** de lângă titlul unei pagini deschide ajutorul ei alături (§28).

Adresa din browser spune ce este pe ecran: Dispozitivul din Tabloul de bord,
fila din Setări sau din Status. Înapoi, reîncărcarea și un link trimis altcuiva
deschid aceeași vedere. **Ctrl+K** deschide căutarea din orice pagină.

**Analiză → Alarme** arată ce nu e în regulă acum și ce a trecut fără să fie
văzut. Numele sursei duce la pagina ei (Dispozitiv, Bridge, Regulă, Contor
virtual, Setări), iar **Confirmă** spune că ai văzut. **Active → Lista de
puncte** pune într-un singur tabel valorile tuturor Dispozitivelor, cu adresa și
calitatea fiecăreia, și le exportă CSV sau ca raport de recepție.

Când distribuitorul cere o oprire (**Active → DRM**), un anunț rămâne sus pe
fiecare pagină până o încheie cineva.

---

## 1. Tablou de bord (Dashboard)

![Tablou de bord](img/guide/01-dashboard.png)

Sus, **panoul de energie**: Solar, Rețea, Baterie și Consum acum, energia de azi
unde există contoare pentru ea, apoi două benzi, **Vine din** și **Merge în**.
Butonul din colțul panoului alege din ce măsurători se calculează.

Sub el stau acțiunile rapide care au bifat **Arată și pe tabloul de bord** (§25).
Cât timp o acțiune este activă apare aici cu timpul rămas și **Oprește**, chiar
dacă nu are bifa.

Urmează câte un card pe **Instalație** (aici „Roof PV” și „Battery bank”, cu
puterea de acum și câte unități sunt online) și Dispozitivele **prinse** cu
pioneza de pe rândul lor. La un card prins alegi ce valoare arată, eticheta și
ordinea. Un clic pe card duce la Instalație sau la Dispozitiv.

Dedesubt, **Valori live**: un rând pe Dispozitiv, cu starea și primele lui
valori. Cele cu probleme stau sus, sub **Necesită atenție** (aici „Battery bank
unit 3”, cu un avertisment). Căutarea și filtrul **Doar probleme** scurtează lista;
în dreapta scrie câte Dispozitive sunt și câte cer atenție. Un clic pe rând
deschide valorile Dispozitivului.

---

## 2. Monitor live (Active → Dispozitive → unitate → Diagnostic → Monitor)

![Monitor](img/guide/02-monitor.png)

Monitorul desenează în timp real valorile alese din lista din stânga (cu
căutare, grupate pe Categorie). Aici sunt puterile active L1, L2 și L3 ale
contorului de la intrarea UPS-ului. Graficul are zoom, **Șterge** și **Pauză**;
sub el e tabelul valorilor urmărite.

Pagina unui Dispozitiv arată și operează; nu editează. Antetul îl spune într-o
linie tehnică (protocol · adresă · unitate · rol · ritm de citire), cu lacătul de
scriere și ieșirile pornite sau oprite. **Test** face o citire de probă, iar
**folosit de 1** arată ce depinde de el (aici UPS-ul pe care îl măsoară).

Filele sunt în patru grupuri: **Live** (Prezentare, Istoric, Energie, Calitatea
energiei), **Date** (Măsurători, Calculate, Comenzi), **Configurare** (ce i se
spune, doar în citire, pentru orice rol) și **Diagnostic** (Monitor, Jurnal).
Fiecare Dispozitiv arată doar filele care i se potrivesc.

Editarea se deschide din meniul **⋯** sau cu tasta **E**; vezi §20.

---

## 3. Istoric (Active → Dispozitive → unitate → Live → Istoric)

![Istoric](img/guide/03-history.png)

Grafice din datele păstrate în InfluxDB. Alegi măsurătorile din lista din stânga
(grupate pe Categorie, cu unitatea lor), intervalul (de la o oră la 3 ani) și
pasul. **CSV** salvează ce e pe grafic, **Șterge** golește selecția,
**Reîmprospătează** citește din nou. În captură istoricul e scurt, pentru că
demo-ul abia a fost pornit.

Aceeași pagină este în **Analiză → Istoric**, cu alegerea Dispozitivului sus.

---

## 4. Active → Dispozitive (Assets → Devices)

![Dispozitive](img/guide/04-devices.png)

Toate sursele, cu starea fiecăreia. Sus sunt căutarea și filtrele: **Tip**
(Contor, Invertor, Baterie / BMS, Sistem / GX, Variator (VFD), UPS, Senzor și
tipurile tale), **Etichetă**, **Stare** și **Protocol**. **Arbore / Listă**
schimbă felul în care sunt așezate. Fiecare rând arată protocolul, adresa,
unitatea, rolul, ritmul de citire, Șablonul și numărul de măsurători. Insigna
**folosit de N** spune câte lucruri depind de el (un Contor virtual, o regulă,
UPS-ul). Instalațiile („Roof PV”) își grupează unitățile dedesubt.

Butoanele de sus: **Descoperă dispozitive**, **Adaugă bridge**, **Adaugă
instalație** și **Adaugă dispozitiv** (dialogul din §18). Pe fiecare rând:
**Test**, **Deschide** (§19, §20) și meniul **⋯**, același ca în pagina
Dispozitivului. Ultimul lui rând, **Dispozitive șterse: restaurează…**, deschide
lista celor șterse. După o ștergere, un mesaj oferă **Anulează** timp de 10 s.

**Bridge-uri** sunt cutiile prin care se ajunge la o magistrală serială. Fiecare
are un card cu starea lui și cu magistralele: linia (aici `9600 8N1`), cât e
**ocupată** și Dispozitivele de pe ea. Pe magistrală sunt **Scanează**,
**+ Dispozitiv**, **Verifică modul** și **Monitor**. Deasupra: **Export**,
**Import** și **Caută în LAN**.

Un bridge care își numără erorile (bridge-ul serial al gateway-ului) are pe
fiecare magistrală și eticheta **Sănătatea liniei**. Ea deschide un verdict cu un
sfat (*linie sănătoasă*, *cablaj RS-485, terminație sau baud*, *un slave nu
răspunde*…), contoarele liniei și ce a văzut gateway-ul în ultimele 5 minute. La
o magistrală doar ascultată, secțiunea **Magistrala ascultată** are contoarele ei,
numărate o dată pentru toate Dispozitivele care ascultă. Bridge-ul din captură e
un convertor simplu și nu le are.

---

## 5. Active → Șabloane (Assets → Templates)

![Șabloane](img/guide/05-templates.png)

Un Șablon îi spune gateway-ului cum se citește și se comandă un model de aparat.
Patru file:

- **Șabloane de dispozitive**: cum se citește un echipament real (adrese, cod de
  funcție, ordinea octeților);
- **Emulări contor**: ce poate servi un Contor virtual;
- **Câmpuri canonice**: numele standard, cu unitatea, categoria și topicul
  fiecăruia; un administrator poate adăuga câmpuri proprii;
- **Tipuri de dispozitive**: tipurile incluse și cele proprii, cu **Adaugă tip**.

Căutarea merge după nume, producător, măsurătoare și adresă. Filtrele sunt Tip,
Producător, Protocol și **Încercat pe un dispozitiv**: *previzualizare, netestat*
înseamnă că șablonul e făcut după documentație și nu a fost încă probat pe un
aparat. **Carduri / Listă** schimbă felul în care sunt arătate.

Fiecare card arată id-ul, producătorul, protocolul, câte măsurători are, versiunea
și **Folosit de** (aici „Roof PV”), cu **Vezi**, **Duplică** și descărcare. Sus
sunt **Șablon nou** și **Importă**, cu trei feluri: CSV, YAML și JSON.

---

## 6. Status

![Status](img/guide/06-status.png)

Starea sistemului la un loc. Sus e verdictul (aici un avertisment; când nu e
nimic, *Toate sistemele funcționează*), versiunea și de cât timp merge
gateway-ul. Cardurile rezumă Dispozitivele, Instalațiile, Ieșirile, Automatizările
(aici 1 armată, 1 în probă) și Gateway-ul. **Necesită atenție** listează fiecare
problemă, cu un buton **Deschide**.

Dedesubt sunt filele Dispozitive, Instalații, Ieșiri, Automatizări, Gateway și
Evenimente. Tabelul de Dispozitive arată starea, protocolul, citirile, latența,
ultima citire și erorile de citire (la `rtu_tap`: erori CRC, cadre fără pereche,
răspunsuri de excepție). Filtrul are **Toate**, **Probleme** și **Dezactivate**.
Când ceva nu merge, începe de aici: vezi care parte e de vină.

---

## 7. Active → Contoare virtuale (Assets → Virtual Meters)

![Contoare virtuale](img/guide/07-vmeters.png)

Valorile unui Dispozitiv date mai departe ca un contor Modbus standard, ca alt
sistem să le citească direct. Aici e un EM24 alimentat din contorul Janitza, pe
portul 1502. Insigna **SERVEȘTE** spune că răspunde, iar rândul arată conexiunile,
cererile și rata lui. Comutatorul îl pornește sau îl oprește. **Adaugă instanță**
creează unul nou, iar fila **Șabloane** are contoarele care pot fi imitate.

Un sistem de reglaj se bazează pe aceste valori. Pornește întâi contorul virtual
în paralel cu cel real și compară-le.

Rândul se desface: **Prezentare** (de unde vin valorile și ce face când sursa
tace; o valoare lipsă nu e trimisă niciodată ca 0), **Valori live**, **Loguri**
și **Statistici și Debug**, plus **Editează** și **Șterge**.

---

## 8. Sistem → Diagnostic — Monitor magistrală

![Monitor magistrală](img/guide/08-diagnostics-busmonitor.png)

Ce trece pe fir, un rând pe tranzacție, cu fiecare reîncercare: ora,
Dispozitivul, unitatea, codul de funcție, adresa × numărul de registre, rezultatul
(OK, excepție, fără răspuns, CRC), latența și protocolul. **Pornește captura** /
**Oprește captura**, **Pauză afișare** și **Golește** sunt sus, cu filtre pe
Dispozitiv și pe magistrală. Un clic pe rând arată octeții.

Captura stă doar în memorie și se oprește la repornirea gateway-ului. E primul
lucru de deschis când pui în funcțiune o magistrală nouă.

---

## 9. Sistem → Diagnostic — Sondă registru (endianness)

![Sondă registru](img/guide/09-diagnostics-probe.png)

O singură citire de pe un Dispozitiv Modbus (aici Janitza, registrul 19000, FC3,
2 cuvinte), cu **toate interpretările una lângă alta**: tipul de date × ordinea
octeților (ABCD / CDAB / BADC / DCBA), plus hex și ASCII. Coloana care dă o
valoare firească e cea bună: aici `float` ABCD arată o tensiune în jur de 230 V.
Butoanele de dedesubt pun ordinea aleasă în Șablonul Dispozitivului. Sonda doar
citește; cu captura pornită, cadrele ei apar în monitorul de deasupra.

---

## 10. Sistem → Diagnostic — Scanare SunSpec

![Scanare SunSpec](img/guide/10-diagnostics-sunspec.png)

Caută modelele SunSpec ale unui aparat: întâi marcajul SunS (la 40000, 50000 sau
0), apoi fiecare model declarat. Aici, la `192.0.2.10`, portul 1502, unitatea 20,
răspunde invertorul fictiv „Demo Solar DS-8000-3P”, cu firmware, serie și modelele
1 (identitate), 103 (invertor trifazat), 120 (date nominale) și 123 (comenzi
imediate), fiecare cu adresa și lungimea lui. Doar citește. Adresele găsite se
folosesc la un Șablon nou.

---

## 11. Sistem → Setări — MQTT

![Setări MQTT](img/guide/11-settings-mqtt.png)

Filele Setărilor: MQTT, InfluxDB, OPC UA, Modbus, CAN (§23), Backup și restaurare,
Securitate, Alerte, General și Amplasament (§29). Fila Module apare numai când e
configurat un serviciu alături.

Aici se setează brokerul (adresă, port, utilizator, parolă), **Prefix topic
implicit pentru dispozitive noi** (gol = cel dat de identitatea gateway-ului,
`mbg/<gateway>/devices/{device}` sau `mbg/devices/{device}`, vezi §17; un
Dispozitiv existent își păstrează prefixul), **Mod publicare** (*La schimbare* sau
la fiecare citire), QoS, **Reține mesajele**, **Descoperire Home Assistant** (se
pornește pe fiecare Dispozitiv, din ⋯ → Ieșiri…) și TLS. **Salvează și aplică**
reconectează pe loc, fără repornire.

---

## 12. Sistem → Setări — InfluxDB

![Setări InfluxDB](img/guide/12-settings-influxdb.png)

Conexiunea la InfluxDB (URL, token, organizație), **Bucket implicit pentru
dispozitive noi**, intervalul de scriere, modul de publicare și **Rescrie o valoare
neschimbată la fiecare (s)**: o valoare constantă e scrisă din nou, ca graficele să
nu rămână goale.

**Păstrează toate punctele (zile)** spune cât se țin toate citirile (implicit 365
de zile), iar **Păstrează istoricul mai vechi la 5 minute** ține apoi câte un rând
la 5 minute, fără expirare. Cardul **Cât se păstrează istoricul** arată fiecare
bucket existent.

Dacă InfluxDB nu răspunde, punctele așteaptă în gateway și se scriu cu ora lor când
revine.

---

## 13. Sistem → Setări — Backup și restaurare + Snapshot-uri

![Backup și restaurare](img/guide/13-settings-backup-snapshots.png)

Sus: **Exportă backup** / **Restaurează backup**. Fișierul ZIP are Dispozitivele,
măsurătorile, Șabloanele, Contoarele virtuale, regulile, secvențele și setările.
Nu are niciodată adresa și portul gateway-ului, coordonatele, certificatele,
tokenurile altor programe și jurnalele. Parola MQTT și tokenul InfluxDB intră doar
cu bifa **Include secretele**.

Dedesubt, **Snapshot-uri și revenire**: o copie a configurației se face singură la
fiecare schimbare (coloana **Declanșator** spune care), iar **Snapshot acum** face
una la cerere. Pe fiecare rând: ce s-a schimbat de atunci, **Restaurează**,
descărcare și ștergere. Revenirea salvează întâi starea de acum, deci te poți
întoarce.

Înainte de o restaurare, dialogul spune ce ar porni din nou (scrieri deblocate,
comenzi activate, reguli) și propune **Blochează toate scrierile (recomandat)**.
Regulile din fișier intră în probă, iar una armată nu e înlocuită niciodată.

**LKG** este ultima configurație cu care gateway-ul a pornit bine. E pusă la loc
singură dacă cea curentă nu se mai poate încărca.

---

## 14. Sistem → Setări — Securitate

![Setări Securitate](img/guide/14-settings-security.png)

Sus, verdictul și cinci carduri: **Autentificare**, **HTTPS**, **Rețea**,
**Scrieri** și **Passkeys și tokenuri**. Pe demo autentificarea e oprită, HTTPS la
fel și orice IP are acces, deci pagina avertizează că oricine ajunge la gateway îi
poate schimba configurația. Scrierile Modbus sunt pornite
(**armat**), pentru că o regulă comandă invertorul simulat; la un gateway nou sunt
oprite.

Filele:

- **Rețea**: **Listă IP permise**, cine poate citi `/metrics`, HTTPS și **Adresă
  canonică** (cu `?local` rămâi pe adresa locală);
- **Conturi**: autentificarea și rolurile *admin*, *operator* și *viewer*;
- **Passkeys și tokenuri**;
- **Scrieri**: **Permite scrieri Modbus**, comutatorul general, și **Permite
  scrieri prin MQTT**;
- **Jurnal de audit** (§15).

Pornește autentificarea înainte ca gateway-ul să fie accesibil din afara unei
rețele de încredere.

---

## 15. Sistem → Setări — Securitate: Jurnal de audit

![Jurnal de audit](img/guide/15-settings-security-audit.png)

Fiecare schimbare de configurație, autentificare, scriere pe un dispozitiv și
export de secrete: cine, de la ce IP, când și ce, cu secretele ascunse. Filtrele
sunt un text, utilizatorul, sursa (**Oameni și configurație**, **Comenzi și
scrieri** sau tot) și rezultatul (Toate / OK / Eșuate / Refuzate; în captură e
ales **OK**). Lista se poate salva ca CSV. Cu autentificarea pornită, doar un administrator citește jurnalul.

---

## 16. Sistem → Setări — Alerte

![Setări Alerte](img/guide/16-settings-alerts.png)

Ce anunță gateway-ul singur și unde ajunge anunțul. **Activează alertele** e bifa
generală.

**Semnale**: un Dispozitiv pică sau revine, o ieșire se deconectează sau revine,
latență mare de citire, puncte care se adună pentru InfluxDB, alarmele
Dispozitivelor (cele din Șablon), pragurile de valori și **Sănătatea magistralelor
seriale**. Tot aici sunt intervalul minim între mesaje și limitele.

**Canale**:

- **Publică pe MQTT** (`<prefix>/alert`);
- un webhook, cu URL, headere și corpul mesajului, unde pui câmpuri ca
  `{severity}`, `{source}` și `{message}`;
- **[Klopot](https://klopot.dev)**, un serviciu separat care trimite mai departe pe
  SMS, Telegram sau e-mail: URL-ul, cheia API, sursa și **Descarcă pachetul de
  configurare Klopot**, care se importă o dată în Klopot. Latența, bufferul
  InfluxDB și pragurile de valori nu ajung la Klopot.

**Test** trimite o alertă de probă pe fiecare canal activ.

---

## 17. Sistem → Setări — General

![Setări General](img/guide/17-settings-general.png)

**Fus orar rapoarte** (aici `America/New_York`) hotărăște când începe o zi și o
lună în pagina Energie. Se aplică fără repornire. Alături sunt serverul NTP cu care
se verifică ceasul și **Anunță când apare o versiune nouă**.

**Culori implicite pentru widgeturi**: culorile fazelor L1, L2, L3 și ale
categoriilor (temperatură, umiditate, putere, energie). Se aplică doar widgeturilor
noi.

**Identitatea gateway-ului**: id-ul lui și cum se denumesc dispozitivele noi. *Per
gateway* înseamnă `mbg/<gateway>/devices/<dispozitiv>`, *Ca până acum* înseamnă
`mbg/devices/<dispozitiv>`. O schimbare atinge doar dispozitivele create după ea.

---

## 18. Adaugă dispozitiv — Ce este? · Conexiune · Verificare · Nume și salvare

![Adaugă dispozitiv: Ce este?](img/guide/18-wizard-step1-connection.png)

Un singur dialog, la care duc toate căile: butonul **Adaugă dispozitiv**, **+
Dispozitiv** pe magistrala unui bridge, **Folosește** din descoperire și din
**Găsite (n)**, ⋯ → **Duplică**.

**Ce este?** Cauți modelul (marcă, model sau tip) și îl alegi. Un model marcat
*previzualizare, netestat* nu a fost încă probat pe un aparat. Sunt și alte trei
căi: *Nu știu modelul — pornesc de la conexiune*, *Nu comunică — îl măsoară alte
contoare* și *Mai multe la fel pe aceeași magistrală* (scanezi magistrala, bifezi
unitățile și le adaugi deodată). Cât timp cauți, modelele găsite stau imediat sub
câmp, iar tipurile fără niciun model sunt ascunse.

![Conexiune: portul, protocolul, rolul, linia](img/guide/23-add-device-connection.png)

**Conexiune.** Portul sau adresa, **rolul: Master / Listen-only**, protocolul,
linia și unitatea (e propusă următoarea liberă). Pe o magistrală care are deja
dispozitive linia e moștenită și blocată; o schimbi pentru toate cu **Linia
magistralei…**. O opțiune care nu se poate alege rămâne pe ecran, cu motivul.

![Verificare: citirea de probă](img/guide/24-add-device-check.png)

**Verificare.** O citire de probă: valorile cu calitatea lor, ce spune aparatul
despre el și cât încarcă magistrala. Nu scrie nimic și nu te oprește: poți merge
mai departe cu *Înainte — fără verificare*.

![Nume și salvare: identitatea, ieșirile, scrierile blocate](img/guide/25-add-device-save.png)

**Nume și salvare.** Numele, id-ul (nu se mai schimbă după creare), tipul, plăcuța,
ieșirile și **Scrieri**: dispozitivul nou e creat cu scrierile blocate. **Ce se va
crea** arată dinainte topicul și bucket-ul. După **Creează dispozitivul** ai
**Deschide-l** și **Adaugă încă unul la fel (unitatea N)**.

---

## 19. Pagina Instalației

![Pagina Instalației](img/guide/19-installation.png)

O **Instalație** este o sursă cu mai multe unități. Aici „Roof PV”: trei
invertoare și totalurile lor. Cardul de sus arată câte unități răspund, producția
de acum, energia de azi, autonomia și autoconsumul. **Citită prin** listează
fiecare cale (aici `solar_api`, prin HTTP), cu ritmul, latența și citirile eșuate
din ultimele 5 minute. **Publică pe** spune unde ajung datele.

Sub **Ce conține**, fiecare grup are tabelul unităților, **Totalul grupului**
(publicat pe `mbg/endpoints/roof/…`) și **Cum e citit**. Sus sunt **Testează
unitățile**, **Editează** și **Șterge**. Când ceva o folosește apare și
**Dezactivează în schimb**. **Adaugă grup** face un grup nou.

---

## 20. Spațiul de lucru al unei unități

![Pagina unei unități](img/guide/20-unit-overview.png)

Fiecare unitate are pagina ei (aici „Inverter east”, `roof-u1`). Fila
**Prezentare** arată starea, valorile principale, **Citită prin** (sursa, ritmul,
latența), unde publică (topicul MQTT și bucket-ul InfluxDB), apoi **Valori live**
pe categorii, fiecare cu numele ei canonic. Filele sunt cele din §2.

În antet sunt doar butoane de operare: **Test**, **Previzualizare** și, unde
există, **Rulează comanda…** și **Scrie…**. Tot ce schimbă dispozitivul e în meniul
**⋯**, pe grupuri care nu își schimbă locul: Operare, Editare, Date, Dispozitiv,
Siguranță, Pericol. Un element care nu poate rula acum rămâne în meniu și spune de
ce. Tasta **E** deschide editorul a ce e pe ecran.

![Meniul ⋯: elementele care nu pot rula spun de ce](img/guide/26-device-menu.png)

**Editează dispozitivul…** deschide un singur dialog, cu secțiunile *Model*,
*Conexiune*, *Interogare*, *Identitate* și *Ieșiri*. Jos, un rând spune dinainte ce
face salvarea: *se aplică din mers* sau *repornește achiziția*; atunci butonul
devine **Salvează și repornește achiziția**. **Arată modificările** listează ce
era și ce va fi. O schimbare de rol, de magistrală sau de șablon și o ieșire oprită
cer confirmare.

![Editează dispozitivul: Conexiune](img/guide/27-device-edit.png)

**Măsurători…** și **Comenzi și legări…** se deschid pe tot ecranul și întreabă
înainte să pierzi ce n-ai salvat.

![Măsurători pe tot ecranul, cu un singur Salvează](img/guide/28-measurements-editor.png)

**Dispozitive șterse: restaurează…** aduce înapoi un dispozitiv șters.
Detaliile sunt în MANUAL.ro.md §4.

![Dispozitive șterse, care pot fi restaurate](img/guide/29-restore-dialog.png)

---

## 21. Comenzi (Date → Comenzi)

![Comenzi](img/guide/21-unit-outputs-commands.png)

Comenzile pompei de piscină (Delta VFD-EL). Rândul de sus deschide notele
Șablonului; citește-le înainte de prima comandă.

**Scrierile** pot fi blocate pe fiecare dispozitiv: aici sunt blocate, ca la orice
dispozitiv nou. ⋯ → **Deblochează scrierile…** întreabă întâi, ⋯ → **Blochează
scrierile** le oprește imediat. Mai trebuie pornit și comutatorul general din
Setări → Securitate → Scrieri.

**Cine o comandă** arată, pentru fiecare lucru care se poate comanda, cine îl are
acum: o regulă sau comenzile de aici, din API ori din MQTT. Fiecare comandă are
cardul ei: ce scrie, ce verifică după aceea, parametrii și topicul MQTT. Una
**neactivată pe această unitate** nu poate fi rulată până nu bifezi **Activată pe
acest dispozitiv** în ⋯ → **Comenzi și legări…**; până atunci **Test** arată doar
ce ar scrie.

Aceleași comenzi merg și din MQTT și din Home Assistant. Fiecare rulare intră în
jurnalul de audit.

---

## 22. Automatizări

![Automatizări: Reguli](img/guide/22-rules.png)

O regulă urmărește valori live și cere unui Dispozitiv ce vrea. Aici „Pool pump on
the solar surplus” ar porni pompa la 42 Hz când se exportă în rețea mai mult de
1500 W și ar opri-o altfel. O regulă nouă pornește în **probă**: decide și spune ce
ar face, dar nu scrie nimic până nu o **armezi**. Cealaltă regulă, „Export limit, with the grid operator's order”, este
armată: ține limita din pagina DRM (§30).

Lista are un rând pe regulă, grupate după dispozitiv și comandă: **Mod**, **Cere**,
**Dispozitivul are** și **De ce**. Regulile de probă și cele oprite stau pliate sub
grupul lor; în captură grupul e deschis. Deasupra sunt căutarea și filtrele
(Toate, Armate, În probă, De verificat). O regulă care citește un câmp pe care
Dispozitivul nu îl are e marcată, iar pagina ei propune numele corect. **Regulă
nouă** e sus; importul și exportul sunt în **⋯**.

![Pagina unei reguli](img/guide/37-rule-page.png)

Un clic deschide pagina regulii:

- **Acum**: ce cere, ce are dispozitivul, valoarea urmărită față de prag, fiecare
  condiție cu valoarea ei, ultimele decizii și cine mai comandă același lucru;
- **Istoric**: graficul valorilor și deciziile, pe 6 ore, 24 de ore sau 7 zile;
- **Logică**: regula în cuvinte și în YAML;
- **Versiuni**: ce s-a schimbat, când și de către cine; **Revino la asta** arată
  diferențele și cere confirmare.

Sus sunt **Editează** și, după starea regulii, **Armează…** (în probă) sau
**Pauză…** (armată). Cât timp regula e forțată sau în pauză, primul buton este
**Încheie forțarea** sau **Încheie pauza**, și în listă. **Forțează…**, **Plafon…**, dezactivarea, copierea, exportul și
ștergerea sunt în **⋯**. O regulă în trepte are în editor și secțiunea **Avansat /
reglaj**, cu timpii de pornire și de coborâre.

A doua filă, **Secvențe**: comenzi în ordine, cu așteptări și verificări, anulate în
ordine inversă dacă un pas eșuează.

---

## 23. Sistem → Setări — CAN

![Setări CAN](img/guide/30-settings-can.png)

Fiecare interfață CAN a gazdei: dacă e pornită, modul (**Transmite** sau doar
ascultare), bitrate-ul și **Citește aici**, adică dispozitivele care citesc
magistrala. **Comută pe Listen-only** și **Comută pe Transmite** cer confirmare și
intră în jurnalul de audit. Trecerea pe Transmite cere scrierile permise. Un port cu
un Virtual BMS armat nu poate fi schimbat, iar un bitrate nou pe o magistrală citită
cere confirmare.

Comutarea are nevoie de dreptul `CAP_NET_ADMIN` dat containerului (`--cap-add
NET_ADMIN` și `MBG_CAN_NET_ADMIN=1`, vezi MANUAL.ro.md §5.5). Fără el, interfața se
setează pe gazdă.

---

## 24. Active → Virtual BMS (experimental)

![Virtual BMS](img/guide/31-vbms.png)

Un Virtual BMS adună unul sau mai multe pachete de baterii într-un singur BMS și îl
arată unui invertor prin CAN. **Experimental:** nu e încă validat pe echipament
real. Nu îl arma pe un invertor în funcțiune: o limită greșită poate opri sau afecta
o baterie.

Cardul arată starea (**Dezarmat** = nu transmite, invertorul nu vede niciun BMS),
interfața CAN și pachetele sursă. **Arată agregarea** deschide tabelul: fiecare
câmp, valoarea din fiecare pachet și, în coloana **Ar transmite**, ce ar ajunge la
invertor (capacitatea și curentul se adună, limitele de curent sunt cele setate în el, sau mai mici dacă un pachet cere mai puțin). Un
pachet care nu dă o valoare de care invertorul are nevoie, de exemplu temperatura,
este lăsat deoparte, iar pagina spune de ce.

**Armează…** verifică întâi condițiile (scrieri permise, portul pe Transmite,
bitrate-ul) și spune ce lipsește, cu **Activează acum**. **Editează** și **Șterge**
merg doar când e dezarmat. Când lipsesc pachete, limitele scad la ce pot duce cele
rămase. Un pachet revine abia după 60 s, iar după fiecare pornire limitele cresc
treptat de la 0 (detalii: MANUAL.ro.md §11e).

---

## 25. Acțiuni

![Acțiuni](img/guide/32-actions.png)

Ce îi ceri cel mai des instalației, la o singură apăsare. Sunt două feluri:

- un **buton**: rulează o comandă sau o secvență. Cu o durată, se încheie singur cu
  valoarea sigură a comenzii. Aici „Run the pool filter” pornește pompa la 35 Hz
  timp de 2 ore;
- un **comutator pornit / oprit**: arată starea citită din dispozitiv și o schimbă.
  Aici „Pool pump”.

La apăsare, un mesaj spune ce se scrie, unde, cât timp și ce urmează; **Trimite
acum** confirmă. Cât timp e activă, acțiunea arată timpul rămas, ce are dispozitivul
și **Oprește**. Zece minute după aceea, spune cum s-a încheiat: „Oprită la 21:32,
dispozitivul are 0 Hz” sau că dispozitivul nu a confirmat. Dacă o regulă ține
dispozitivul și acțiunea nu o pune în pauză, mesajul o spune, iar **Trimite acum**
este inactiv.

Un administrator le creează cu **Adaugă acțiune** (doar din comenzi activate, vezi
§21) și le schimbă ordinea, le editează sau le șterge din **Administrează**. **Arată
și pe tabloul de bord** pune acțiunea și acolo. Un operator le poate apăsa, un
viewer doar le vede. Pe telefon poți pune pagina `#/actions` pe ecranul
principal.

---

## 26. Analiză → Energie

![Energie](img/guide/33-energy.png)

Energia unui Dispozitiv pe o lună. Sus alegi Dispozitivul și luna. Cardurile arată
totalul lunii pentru fiecare contor de energie, graficul arată fiecare zi, iar sub
el e tabelul **Zi cu zi, în cifre**. **Câmpuri** alege contoarele, **CSV** salvează
cifrele.

Totalurile se calculează din InfluxDB, după fusul orar din Setări → General. Când
istoricul începe la mijlocul lunii, cardul spune de când: *înregistrat din…*. Totalul
este atunci doar pentru zilele înregistrate. Aceeași pagină e în fila **Energie** a
unui Dispozitiv.

---

## 27. Active → Verificarea instalării

![Verificarea instalării](img/guide/34-check.png)

Spune dacă valorile citite se potrivesc între ele. Găsește cleme de curent puse pe
altă fază sau invers, tensiuni legate greșit, scări și semne greșite și contoare de
energie care nu urmează puterea. Folosește valorile pe care gateway-ul le are deja:
nu întreabă niciun dispozitiv și nu schimbă nimic.

**Instalația în ansamblu** compară solarul, rețeaua și bateria. Dedesubt e câte un
rând pe Dispozitiv, care se desface:

- **ceva e greșit**: nu se poate întâmpla la o legătură corectă;
- **de văzut**: poate fi corect, iar rândul spune când;
- **se potrivește**: în ordine acum, nu pentru totdeauna;
- **nejudecat**: nu sunt destule valori de comparat.

Deschide-o după montarea unui contor, cu consum pornit, o dată la prânz și o dată
seara. **Verifică din nou** reia calculul. Contoarele de energie au nevoie de trei
ore de istoric. Ce nu poate găsi e scris în MANUAL.ro.md §5.7.

---

## 28. Ajutor

![Ajutor](img/guide/35-help.png)

Manualul, în gateway. Merge și fără internet. Scrii ce vrei să faci sau mesajul de pe
ecran. **Pas cu pas** are ghiduri cu pași pe care îi bifezi, iar **Arată-mi unde**
deschide pagina și încercuiește butonul. **Ceva nu merge** adună problemele și
alarmele cunoscute, cu ce ai de făcut. În stânga e tot manualul, pe domenii; ultimul
este ghidul acesta, **Paginile interfeței**.

![Ajutorul unei pagini, deschis alături](img/guide/38-help-panel.png)

Semnul **?** de lângă titlul unei pagini deschide alături doar ajutorul ei: pe scurt
ce face, ghidurile și problemele care țin de ea. Pagina rămâne unde era.

---

## 29. Sistem → Setări — Amplasament

![Setări Amplasament](img/guide/36-settings-plant.png)

Unde este instalația. **Locație** are latitudinea, longitudinea și altitudinea, cu
**Editează**. De aici se calculează soarele din formule și noaptea invertoarelor:
fără locație gateway-ul nu știe că e noapte, iar invertoarele oprite apar offline.

**Confidențialitate** hotărăște cum văd viewerii coordonatele și cum
sunt publicate: **Rotunjite** (cam 1 km), **Exacte** sau **Deloc**. **Publică numerele
de serie** e oprit la început: atunci numărul de serie nu pleacă pe MQTT sau OPC UA.
Un admin vede mereu coordonatele exacte.

---

## 30. Active → DRM

![DRM](img/guide/39-drm.png)

Distribuitorul poate cere unei instalații să trimită mai puțin în rețea.
Echipamentul lui închide contacte; o placă cu intrări izolate le aduce în
gateway, iar pagina aceasta spune ce înseamnă fiecare. Gateway-ul face din ele **o
singură** limită de export, pentru toată instalația.

> ⚠️ **Încercat doar pe o instalație simulată**, cea din captură, încă nu pe una
> reală. **Nu este o oprire de urgență**: aceea este un buton cablat, fără niciun
> program la mijloc. **Nu este un controler de centrală certificat**: unde regulile
> sau contractul de racordare cer unul, ai nevoie de acela.

Sus este ce e valabil acum: **Export permis acum**, **Limita de branșament**,
**Exportat acum** și **Ordin**. Limita de branșament este cea pusă de **tine**, în
atributele contorului de la branșament (*Racord la rețea*, exportul maxim permis).
Kilowații din captură sunt ai instalației demo.

**Ce cere fiecare intrare** are un rând pe contact: placa, intrarea, un nume, dacă
cere când e închis sau deschis, și ce cere:

- **Redu exportul cu** un procent sau **Exportă cel mult** un procent, mereu din
  limita de branșament; alături scrie cât înseamnă în kW;
- **Oprește instalația** sau **Deconectează de la rețea**: rămân până când un om
  apasă **Încheie oprirea** pe pagina aceasta, și după ce contactul e eliberat.

Cercul din față arată contactul de acum și e plin cât timp cere. **Adaugă intrare**
mai pune una, până la 256, de pe o placă sau de pe mai multe. Dacă sunt active mai
multe, rămâne limita cea mai mică.

Pagina nu scrie în niciun dispozitiv. **Regulile care îl aplică** numește regulile
care o fac și spune dacă sunt armate. Cât timp nu e niciuna, butonul **Creează
regula de export, în probă** o face; urmărește-o, apoi
armeaz-o de pe pagina ei (§22). Cât timp nu e niciuna armată, pagina spune sus că
nimic nu ține limita. Cele două opriri au nevoie de câte o regulă
(MANUAL.ro.md §5.8).

**Ce s-a cerut** este jurnalul: când, ce, limita, cât se exporta atunci și, la **Sub
limită după**, câte secunde a durat. În captură contactul 3 cere cel mult 50 %, iar
exportul a coborât în 152 s. Regula coboară în trepte, deci socotește câteva
minute, nu o clipă. Timpul este al primei citiri făcute după ordin care a fost la
limită sau sub ea, fără nicio toleranță. *nevăzut* înseamnă că încă nu a fost una.

Fără o placă cu intrări digitale, pagina spune doar ce placă să adaugi.

---

## Note

- **Roluri**: un *viewer* vede paginile, fără să schimbe ceva. Un *operator*
  poate și să testeze, să ruleze comenzi și să scrie pe dispozitive, dar nu schimbă
  configurația. Un *admin* poate tot, inclusiv jurnalul de audit și
  securitatea.
- **Temă**: butonul soare / lună din dreapta sus (pe telefon: în meniu). La prima deschidere se ia tema
  sistemului.
- **Limbă**: română și engleză, în dreapta sus (pe telefon: în meniu). Alta se adaugă copiind un fișier din
  `ui/languages/`.
- **Mai departe**: [MANUAL.ro.md](MANUAL.ro.md), [API.md](API.md),
  [rules.md](rules.md), [opcua.md](opcua.md) și ghidul acesta în engleză,
  [UI-GUIDE.md](UI-GUIDE.md).

*Capturi făcute pe versiunea 3.120.0, pe un gateway demo cu dispozitive simulate și
adrese de documentație (1440 de pixeli lățime, temă clară, interfața în română).*
