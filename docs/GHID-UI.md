# Ghid vizual al interfeței — Multi-Bus Gateway

> Ghid în română, pentru versiunea 3.101.0-rc1 (noiembrie 2026). Referința
> completă, la zi, este [MANUAL.ro.md](MANUAL.ro.md) (română) /
> [MANUAL.md](MANUAL.md) (engleză).

Un tur ilustrat al fiecărei pagini, sub-pagini și tab din interfața web, cu note
explicative pentru operator/integrator. Capturile sunt făcute pe un **gateway
demo** cu dispozitive simulate, pe o rețea proprie de documentație
(`192.0.2.0/24`), fără nicio adresă, nume sau loc real (amplasamentul demo este
Paris):

- un contor de rețea **Janitza UMG 512-PRO** (Modbus TCP);
- o **Instalație** pe acoperiș („Roof PV”) cu trei invertoare Fronius și
  totalurile de site, citite prin Solar API (HTTP);
- un banc de baterii („Battery bank”) cu două pachete Seplos, ascultate
  **listen-only** (`rtu_tap`);
- un UPS („Server room UPS”) măsurat de două **Eastron SDM630** (intrare /
  ieșire) — un Dispozitiv fără conexiune proprie (*Doar contoare*);
- o pompă de piscină pe un convertizor **Delta VFD-EL**, cu comenzi;
- un **Contor virtual** EM24 servit din contorul de rețea;
- o regulă pentru pompă, în mod **shadow**;
- InfluxDB pentru Istoric și un invertor SunSpec fictiv („Demo Solar
  DS-8000-3P”) pentru scanarea SunSpec.

Interfața din capturi este în engleză; mai jos, butoanele și tab-urile poartă
numele din interfața în română, cu cel englezesc în paranteză acolo unde ajută.
Bara de sus e identică peste tot: navigarea între pagini, pe un singur rând —
**Tablou de bord** · **Analiză ▾** (Energie, Istoric, Alarme) · **Active ▾**
(Dispozitive, Contoare virtuale, Virtual BMS *Experimental*, Lista de puncte) ·
**Configurare ▾** (Reguli, Șabloane) · **Sistem ▾** (Diagnostic, Setări) ·
**Status**; un grup deschide un mic meniu, iar pe
telefon tot rândul se strânge într-un buton **Navigare** —, indicatorii de stare
(Dev / MQTT / DB / VM — verde = ok), selectorul de limbă și comutatorul de temă
(clar/întunecat). Bara de jos arată conexiunea, cadențele de poll (Realtime /
Normal / Slow), ora ultimului update și versiunea.

Adresa din browser spune ce este pe ecran: Dispozitivul din Tabloul de bord,
tab-ul din Setări sau din Status. Înapoi, reîncărcarea și un link trimis altcuiva
deschid aceeași vedere. **Ctrl+K** deschide căutarea din orice pagină.

**Analiză → Alarme** arată ce nu e în regulă acum și ce a trecut fără să fie
văzut; numele sursei duce la pagina ei (Dispozitiv, Bridge, Regulă, Contor
virtual, Setări), iar **Confirmă** spune că ai văzut. **Analiză → Istoric** și
**Analiză → Energie** sunt aceleași pagini ca tab-urile unității, cu alegerea
Dispozitivului sus. **Active → Lista de puncte** pune într-un singur tabel toate
valorile tuturor Dispozitivelor, cu adresa și calitatea fiecăreia, și le exportă
CSV sau ca raport de recepție.

---

## 1. Tablou de bord (Dashboard)

![Dashboard](img/guide/01-dashboard.png)

Sus, **banda de site** — povestea energiei, nu a gateway-ului: câte un card pe
**Instalație** (aici „Roof PV” cu puterea de acum și „Battery bank”, fiecare cu
unitățile online) plus Dispozitivele **prinse** cu pioneza de pe rândul lor.
Pe un card prins alegi ce metrică arată, o etichetă proprie și ordinea. Click
pe card te duce la Instalație sau la Dispozitiv.

Dedesubt, **Valori live** (Live Values) — vederea de flotă: un rând per
Dispozitiv, cu punctul de sănătate, primele valori ca metrici-erou și, la
nevoie, numărul alarmelor (insigna de pe „Battery bank unit 3”). Dispozitivele
de sine stătătoare stau sus, unitățile Instalațiilor grupate sub numele ei.
Căutarea și filtrul **Doar probleme** îngustează lista; în dreapta, câte
Dispozitive sunt și câte cer atenție. Click pe un rând deschide spațiul de lucru
al Dispozitivului (§20).

---

## 2. Monitor live (Active → Dispozitive → unitate → Diagnostic → Monitor)

![Monitor](img/guide/02-monitor.png)

Pagina unui Dispozitiv observă și operează; nu editează. Antetul îl spune
într-o linie tehnică (protocol · port · linie · unitate · rol · cadență), cu
lacătul de scriere, ieșirile pornite/oprite și legături *prin* (bridge,
dispozitiv părinte, instalație). Are patru grupuri de tab-uri: **Live**
(Prezentare, Istoric, Energie, Calitatea energiei), **Date** (Măsurători,
Calculate, Comenzi), **Configurare** (ce i se spune, doar în citire, pentru
orice rol) și **Diagnostic** (Monitor, Jurnal) — fiecare Dispozitiv arată doar
tab-urile care i se potrivesc. Editarea se deschide din meniul **⋯** (sau tasta
**E**): Editează…, Editează conexiunea…, Interogare…, Tip… și Ieșiri… deschid
**dialogul de editare** la secțiunea lor — o bară cu *Model · Conexiune ·
Interogare · Identitate · Ieșiri* (pe telefon, o listă din care alegi), un
singur **Salvează** jos, cu un rând care spune dinainte ce face (*N modificări ·
se aplică din mers* sau *· repornește achiziția*, iar atunci butonul devine
**Salvează și repornește achiziția**), **Arată modificările** pentru lista
salvat → după salvare și o întrebare înainte de o schimbare de rol, de
magistrală, de șablon sau de oprirea unei ieșiri. Măsurători…, Contoare…,
Despre (atribute)… și celelalte își păstrează editorul lor.
Monitorul desenează în timp real valorile alese din lista din stânga (căutare,
grupate pe Categorie) — aici puterile active L1/L2/L3 ale contorului Janitza —
cu zoom, **Șterge** (Clear) și **Pauză** (Pause); sub grafic, tabelul
monitoarelor active. Butonul **Test** din antet face o citire de probă, iar
**folosit de 1** arată ce depinde de acest Dispozitiv (aici Contorul virtual).

---

## 3. Istoric (Active → Dispozitive → unitate → Live → Istoric)

![History](img/guide/03-history.png)

Grafice din datele stocate în InfluxDB: alegi măsurătorile din lista din stânga
(grupate pe Categorie, cu unitatea de măsură), fereastra de timp (aici ultimele
6 h) și pasul de agregare (5 min). Util pentru a vedea evoluția (tensiuni,
putere) fără a deschide Grafana.

---

## 4. Active → Dispozitive (Assets → Devices)

![Devices](img/guide/04-devices.png)

Toate sursele, cu sănătatea live a fiecăreia. Sus, căutarea, filtrele pe **Tip**
(contor, invertor, baterie/BMS, sistem/GX, convertizor, UPS și tipurile tale),
**Etichetă**, **Stare** și **Protocol** (HTTP, Modbus TCP, Modbus RTU tap, *Măsurat de contoarele lui*) și
comutatorul **Arbore / Listă**. Fiecare rând arată protocolul, adresa, unitatea,
Șablonul, numărul de măsurători, rata de poll și vârsta ultimei citiri; insigna
**folosit de N** spune ce depinde de el (un Contor virtual, o regulă, UPS-ul).
Instalațiile („Roof PV”) își grupează unitățile dedesubt, cu puterea de acum și
câte unități răspund.

Butoanele de sus: **Descoperă dispozitive**, **Adaugă bridge**, **Adaugă
instalație** și **Adaugă dispozitiv** (dialogul din §18). Pe fiecare rând:
măsurătorile, monitorul, deschiderea spațiului de lucru (§19, §20) și meniul
**⋯** — același meniu ca în pagina dispozitivului (§20), cu grupurile lui fixe
și cu motivul scris sub un element care nu poate rula acum. Ultimul lui rând,
**Dispozitive șterse: restaurează…**, deschide lista dispozitivelor șterse.
După o ștergere, un mesaj oferă **Anulează** timp de 10 s.

Bridge-urile seriale au și ele câte un card aici, reîmprospătat la fiecare 5 s
pe loc: starea, fiecare magistrală cu gradul de ocupare și eticheta **Sănătatea
liniei**. Eticheta deschide diagnosticul magistralei: un verdict cu un sfat
(*linie sănătoasă*, *cablaj RS-485, terminație sau baud*, *un slave nu
răspunde*…), contoarele kernelului pe bridge, conexiunea și activitatea, ce a
văzut gateway-ul în ultimele 5 minute (inclusiv erorile unei magistrale Seplos
V2) și, pentru o magistrală doar ascultată, secțiunea **Magistrala ascultată**:
contoarele ei numărate o dată, nu pe fiecare dispozitiv care ascultă.

---

## 5. Configurare → Șabloane (Configuration → Templates)

![Templates](img/guide/05-templates.png)

Catalogul din spatele Dispozitivelor, în patru tab-uri: **Hărți dispozitiv**
(Device maps — cum se citește un echipament real: adrese, cod de funcție, ordinea
octeților), **Emulări contor** (Meter emulations — ce poate servi un Contor
virtual), **Câmpuri canonice** (dicționarul de nume standard, cu unitatea,
categoria și topicul fiecăruia; un admin adaugă câmpuri proprii) și **Tipuri de
dispozitive** (tipurile incluse și cele proprii, cu **Adaugă tip**). Filtre pe tip, producător, protocol și
origine; fiecare card arată id-ul, protocolul, numărul de registre, versiunea și
**Folosit de** (aici Șabloanele Fronius folosite de „Roof PV”). Pe un Șablon:
**Vezi**, **Duplică** și descărcare. Sus: **Importă CSV**, **Importă YAML**,
**Încarcă JSON** și **Hartă nouă**.

---

## 6. Status

![Status](img/guide/06-status.png)

Sănătatea sistemului la un loc. Sus, verdictul (aici „All systems operational”)
cu versiunea și uptime-ul, apoi cardurile de rezumat: Dispozitive, Instalații,
Ieșiri, Automatizări (aici 0 armate, 1 shadow) și Gateway. Când ceva nu e în
regulă, **Necesită atenție** apare sub verdict și listează fiecare problemă cu
un buton de deschidere. Dedesubt, tab-urile Dispozitive,
Instalații, Ieșiri, Automatizări, Gateway și Evenimente; tabelul de Dispozitive
arată protocolul, rata de citire, latența, ultima citire și **citirile eșuate**
(pentru `rtu_tap`: erori CRC, cadre orfane, răspunsuri de excepție). E prima
pagină la care te uiți când ceva nu merge — îți spune *care strat* e bolnav.

---

## 7. Active → Contoare virtuale (Assets → Virtual Meters)

![Virtual Meters](img/guide/07-vmeters.png)

Valorile live ale unui Dispozitiv servite mai departe ca un contor Modbus
standard, ca alt sistem să le citească nativ — aici un EM24 („Victron grid
meter”) alimentat din contorul Janitza, pe portul 1502, care ascultă
(**LISTENING**), cu conexiunile, cererile și rata lui. Comutatorul de pe rând îl
pornește/oprește; **Adaugă instanță** creează unul nou în intervalul de porturi
publicat. Pagina o spune explicit: activează-l doar ca să-l validezi în paralel
cu contorul real — alimentează o referință critică pentru control. Rândul se
desface pentru politica de staleness (absența nu e servită niciodată ca 0),
previzualizarea valorilor și statisticile de comunicație.

---

## 8. Sistem → Diagnostic — Monitor magistrală

![Bus Monitor](img/guide/08-diagnostics-busmonitor.png)

Trace Modbus **la nivel de cadru** — un rând per tranzacție (fiecare retry
inclus): ora, Dispozitivul, unitatea, FC, adresa × numărul de registre,
rezultatul (OK / excepție / timeout / CRC), latența și protocolul. **Oprește
captura**, **Pauză afișare**, **Golește** și filtrele pe Dispozitiv și pe
magistrală. Un click pe rând deschide octeții bruți. Doar la runtime — bufferul
e în memorie, captura se oprește la restart. Instrumentul #1 la comisionarea
unei magistrale noi.

---

## 9. Sistem → Diagnostic — Sondă registru (endianness)

![Register Probe](img/guide/09-diagnostics-probe.png)

Citire one-shot pe **orice** Dispozitiv Modbus (aici Janitza, registrul 19000,
Holding FC3, 2 cuvinte), cu **toate interpretările una lângă alta** — tip de date
× ordinea cuvintelor (ABCD / CDAB / BADC / DCBA) — plus hex-ul brut și ASCII.
Coloana care dă o valoare plauzibilă (aici `float` ABCD = 230,66 V) e ordinea
corectă; butoanele de dedesubt o aplică pe Șablonul Dispozitivului. Doar citire;
cu captura pornită, cadrele sondei apar în monitorul de deasupra.

---

## 10. Sistem → Diagnostic — Scanare SunSpec

![SunSpec Scan](img/guide/10-diagnostics-sunspec.png)

Parcurge lanțul de modele SunSpec (markerul SunS la 40000/50000/0, apoi fiecare
model declarat) — aici host `192.0.2.10`, port 502, unitatea 20: invertorul
fictiv „Demo Solar DS-8000-3P”, cu firmware și serie, și modelele 1 (identitate),
103 (invertor trifazat), 120 (date nominale) și 123 (comenzi imediate), fiecare
cu adresa și lungimea. Doar citire; adresele vin live de la dispozitiv și se
folosesc la construirea unui Șablon.

---

## 11. Sistem → Setări — MQTT

![Settings MQTT](img/guide/11-settings-mqtt.png)

Tab-urile Setărilor: MQTT, InfluxDB, OPC UA, Modbus (bugetul
previzualizării), CAN (§23), Backup și restaurare, Securitate, Alerte, General,
Amplasament și Module. Aici: brokerul (adresă, port, utilizator/parolă), **prefixul
implicit de topic** pentru Dispozitivele noi (gol = cel al identității
gateway-ului, `mbg/<gateway>/devices/{device}` sau `mbg/devices/{device}`, vezi
§17 — fiecare Dispozitiv își păstrează prefixul propriu),
modul de publicare (*On Change*), QoS, retain, prefixul pentru **Home Assistant
discovery** (activat per Dispozitiv, din ⋯ → Ieșiri…) și TLS. **Salvează și
aplică** reconectează live.

---

## 12. Sistem → Setări — InfluxDB

![Settings InfluxDB](img/guide/12-settings-influxdb.png)

Conexiunea la InfluxDB (URL, token, organizație), **bucket-ul implicit** pentru
Dispozitivele noi (`{device}` — fiecare Dispozitiv își are bucket-ul lui),
intervalul de scriere, modul de publicare și **Rescrie o valoare neschimbată
la fiecare (s)** (heartbeat-ul, implicit 600 s: o valoare constantă e scrisă
din nou, ca panourile să nu rămână goale). Dacă InfluxDB pică, punctele se țin
într-un buffer și se rejoacă cu timestamp-ul original la reconectare (reglajele
sunt în configurație — vezi MANUAL.ro.md).

---

## 13. Sistem → Setări — Backup și restaurare + Snapshot-uri

![Backup & Snapshots](img/guide/13-settings-backup-snapshots.png)

Sus: **Exportă backup** / **Restaurează backup** — un ZIP cu Dispozitive,
măsurători, Șabloane și Contoare virtuale; secretele și setările de rețea sunt
excluse implicit (bifa **Include secretele** le adaugă). Dedesubt,
**Snapshot-uri și revenire**: un snapshot al configurației se face automat după
fiecare schimbare (coloana *Trigger* spune care), plus **Snapshot acum**. Pe
fiecare: diff, revenire, descărcare, ștergere. Revenirea salvează întâi starea
curentă, deci e reversibilă. Înainte de o restaurare sau de un import, dialogul
spune ce ar reactiva backup-ul (dispozitive cu scrierile deblocate, comenzi
activate, reguli armate) și propune implicit **Blochează toate scrierile
(recomandat)**; blocarea suspendă și regulile care scriu până deblochezi. **LKG** („last known good”) se actualizează doar
după un boot sănătos și se restaurează automat dacă configurația nu se mai
încarcă.

---

## 14. Sistem → Setări — Securitate

![Settings Security](img/guide/14-settings-security.png)

Sus, verdictul și cinci carduri: **Login**, **HTTPS**, **Rețea**, **Scrieri** și
**Passkeys și tokenuri** — pe demo totul e deschis (login oprit, HTTP simplu,
orice IP, scrieri doar-citire), deci **Necesită atenție** semnalează că oricine
ajunge la gateway îi poate schimba configurația. Tab-urile: **Rețea** (IP
allowlist, HTTPS pentru UI, adresa canonică cu portița `?local`), **Conturi**
(login + roluri admin / operator / viewer), **Passkeys și tokenuri**, **Scrieri**
(comutatorul general pentru scrierile Modbus) și **Jurnal de audit**. Totul e
opțional: aparatul e gândit pentru un LAN de încredere și pornești securitatea
când iese din el.

---

## 15. Sistem → Setări — Securitate: Jurnal de audit

![Audit Trail](img/guide/15-settings-security-audit.png)

Fiecare schimbare de configurație, login, scriere pe dispozitiv și export de
secrete — cine, de la ce IP, când, cu payload-ul redactat. Filtru text, filtru
pe utilizator, pe rezultat (OK / Failed / Denied), export CSV. În captură:
crearea regulii pompei, activarea comenzii, Contorul virtual și atributele
(punctul de conectare, puterea UPS-ului, locația). Cu login-ul pornit, doar
rolul admin poate citi jurnalul.

---

## 16. Sistem → Setări — Alerte

![Settings Alerts](img/guide/16-settings-alerts.png)

Gateway-ul produce evenimente de alertă; pentru notificări pe SMS, Telegram,
e-mail sau orice alt canal le trimite la **[Klopot](https://klopot.dev)**, un
serviciu de notificări care le rutează după tip și severitate.
**Semnale**: Dispozitiv căzut/revenit, sink deconectat/reconectat, latență mare,
buffer InfluxDB în urmă, alarmele declarate de Șablonul Dispozitivului,
opțional pragurile per valoare și **Sănătatea magistralelor seriale** (erori pe
linie, magistrală tăcută, reconectări — cu limitele pe magistrală); plus
intervalul minim și pragurile de latență și de buffer. **Canale**: MQTT
(`<prefix>/alert`) și un webhook (URL, antete JSON, corp JSON cu placeholdere
`{severity} {source} {message}` …) pentru automatizările tale, apoi **Trimite
către serviciul de notificări Klopot**: URL-ul (de ex.
`http://klopot:5090/v1/fire`), cheia API, sursa și **Descarcă pachetul de
configurare Klopot**, de importat o dată în Klopot. **Test** trimite o alertă de
probă pe fiecare canal activ; **Activează alertele** e bifa generală.

---

## 17. Sistem → Setări — General

![Settings General](img/guide/17-settings-general.png)

**Fus orar rapoarte** (nume IANA, aici `Europe/Paris`) — stabilește granițele
lunilor în raportul de Energie, fără restart. **Culori default pentru
widget-uri**: culorile fazelor L1/L2/L3 (implicit *Distinct*) și pe Categorie
(temperatură, umiditate, putere, energie) — se aplică doar widget-urilor noi.
**Identitatea gateway-ului**: **Id-ul gateway-ului** și **Cum se denumesc
dispozitivele noi** — *Per gateway* (`mbg/<gateway>/devices/<dispozitiv>`,
bucket `<gateway>-<dispozitiv>`) sau *Ca până acum* (`mbg/devices/<dispozitiv>`).
Schimbarea atinge doar dispozitivele create după ea.

---

## 18. Adaugă dispozitiv — Ce este? · Conexiune · Verificare · Nume și salvare

![Adaugă dispozitiv — Ce este?](img/guide/18-wizard-step1-connection.png)

Un singur dialog, la care duce orice cale: butonul **Adaugă dispozitiv**, **+
Dispozitiv** pe magistrala unui bridge, **Folosește** din descoperire și din
**Găsite (n)**, editorul Contoare al unui contor, ⋯ → **Duplică**.
**Ce este?** — cauți modelul (marcă, model, tip, în engleză sau română) și îl
alegi; deasupra cardurilor, trei alte căi: *pornesc de la conexiune*, *nu
comunică — îl măsoară alte contoare*, *mai multe la fel pe aceeași magistrală*
(scanezi magistrala sau asculți adresele, bifezi unitățile, apoi pasul
**Unități** le creează pe toate, fiecare cu scrierile blocate).
**Conexiune** — portul, unde e magistrala (un port serial se alege dintr-o
listă, cu tipul și starea lui), **rolul: Master / Listen-only**, protocolul,
linia (moștenită și blocată pe o magistrală care are deja dispozitive; o
schimbi pentru toate cu **Linia magistralei…**), adresa (următoarea liberă);
o opțiune care nu se poate lua rămâne, cu motivul alături. **Verificare** — o citire de probă, doar citiri:
valorile cu calitatea lor, identitatea raportată de dispozitiv, ce conține,
încărcarea magistralei; nu blochează niciodată (*Înainte — fără
verificare*). **Nume și salvare** — numele și id-ul (fix după creare),
tipul, plăcuța, ieșirile ca cipuri (OPC UA oprit), cardul **Scrieri** (creat
cu scrierile blocate) și banda **Ce se va crea**, din simularea gateway-ului.
După **Creează**: *Creat · citește · scrieri blocate*, cu **Deschide-l**,
**Adaugă încă unul la fel (unitatea N)** și **Gata**.

![Conexiune: portul serial, protocolul, rolul, linia](img/guide/23-add-device-connection.png)

![Verificare: citirea de probă prin conexiunea magistralei](img/guide/24-add-device-check.png)

![Nume și salvare: identitatea, ieșirile, scrierile blocate](img/guide/25-add-device-save.png)

---

## 19. Pagina Instalației

![Installation](img/guide/19-installation.png)

O **Instalație** este o sursă cu grupurile ei — aici „Roof PV”: trei invertoare
și totalurile de site. Cardul de sus: online, câte unități răspund, producția de
acum, energia de azi, autonomia și autoconsumul; **Citită prin** listează
fiecare cale (aici `solar_api`, HTTP la 5 s, latența, procentul de citiri eșuate
în ultimele 5 minute) și **Publică pe** spune unde ajung datele. Sub **Ce
conține**, fiecare grup are tabelul unităților (putere, tensiuni AC/DC, limită,
sănătate, ultima citire, sursa), totalul grupului publicat pe
`mbg/endpoints/roof/…` și **Cum e citit**. Sus: **Testează unitățile**,
**Editează**, **Dezactivează în schimb** (în loc de ștergere, când ceva o
folosește) și **Șterge**; **Adaugă grup** pentru un grup nou.

---

## 20. Spațiul de lucru al unei unități

![Unit overview](img/guide/20-unit-overview.png)

Fiecare unitate are pagina ei (aici `roof-u1`, „Inverter east”), cu firul de
navigare Dispozitive › Roof PV › unitate. Tab-ul **Prezentare** din grupul Live:
starea, valorile-cheie, **Citită prin** (sursa, cadența, latența, câte câmpuri
aduce), unde publică (topicul MQTT și bucket-ul InfluxDB), apoi **Valori live**
grupate pe Categorie, fiecare cu numele canonic alături. Grupurile Date,
Configurare și Diagnostic sunt cele din §2.

Pagina unui dispozitiv **observă și operează**: în antet, **Test**,
**Previzualizare** și, unde există, **Rulează comanda…** și **Scrie…**. Tot ce
schimbă dispozitivul e în meniul **⋯**, cu grupuri fixe — Operare, Editare,
Date, Dispozitiv, Siguranță, Pericol — și rândul de încheiere **Dispozitive
șterse: restaurează…**; un element care nu poate rula acum e inactiv și spune
de ce. Tasta **E** deschide editorul a ce e pe ecran. **Editează
dispozitivul…** deschide un singur dialog (Model, Conexiune, Interogare,
Identitate, Ieșiri) cu un singur **Salvează**; **Măsurători…** și **Comenzi și
legări…** se deschid pe tot ecranul și întreabă înainte să pierzi ce n-ai
salvat. Detaliile: MANUAL.ro.md §4.

![Meniul ⋯: elementele care nu pot rula spun de ce](img/guide/26-device-menu.png)

![Editează dispozitivul — Conexiune, cu „Fixat, și de ce”](img/guide/27-device-edit.png)

![Măsurători pe tot ecranul, cu un singur Salvează](img/guide/28-measurements-editor.png)

![Dispozitive șterse (restaurabile)](img/guide/29-restore-dialog.png)

---

## 21. Comenzi (Date → Comenzi)

![Commands](img/guide/21-unit-outputs-commands.png)

Pe pompa de piscină (Delta VFD-EL). Banda de sus deschide notele Șablonului.
**Protecție la scriere** (eticheta din antetul dispozitivului): aici
scrierile sunt permise; un dispozitiv nou începe cu scrierile blocate; ⋯ → **Blochează scrierile**
refuză orice scriere Modbus pe acest Dispozitiv, ⋯ → **Deblochează scrierile…**
întreabă întâi (comutatorul general din Securitate → Scrieri trebuie și el
pornit). **Cine o comandă** arată pe fiecare canal (motorul: run,
stop, frecvență; `reset_fault`) cine are controlul acum — o regulă sau comenzile
de aici, din API ori MQTT. Fiecare comandă are cardul ei: ce scrie, ce verifică
la citirea înapoi, parametrii și topicul MQTT (`mbg/devices/pool-pump/cmd/run`).
O comandă e **neactivată pe această unitate** până bifezi **Activată pe acest
dispozitiv** în ⋯ → **Comenzi și legări…** și salvezi; până atunci **Test** arată doar ce ar scrie. Aceleași comenzi
merg pe MQTT și din Home Assistant; fiecare rulare e auditată.

---

## 22. Configurare → Reguli

![Rules](img/guide/22-rules.png)

O regulă decide când rulează o comandă: urmărește valori live, așteaptă să se
stabilizeze și cere unui Dispozitiv ce vrea. Aici „Pool pump on the solar
surplus” ar trimite pompei `run_at` cu valoarea 42 când puterea la rețea scade
sub −1500 W (export) și 0 altfel. O regulă nouă rulează în **shadow** — decide și
spune ce ar face, dar nu scrie nimic — până o **Armezi** (Arm…). Semnalul
(`umg512.power_active_total < -1500`) e adevărat, regula vrea valoarea 42, iar
ultima decizie spune că nu are ce trimite: pompa deja merge la 42 Hz. Dacă o
regulă cere un câmp pe care Dispozitivul nu-l are, cardul o marchează **intrări
necunoscute** și propune numele corect. Tabelul: unitatea,
starea, ce vrea, timpul de azi și ce a citit înapoi. Intervențiile operatorului:
**Dezactivează**, **Plafon…**, **Pauză…**, **Forțează…**; **Decizii** deschide
istoricul. O regulă *Trepte* are în editor și secțiunea **Avansat / reglaj**
(`resume_on_boot`, `step_down_margin`, timpii de pornire, de reîncercare urgentă
și de menținere la coborâre). Sus: **Adaugă regulă**, **Export**, **Import**. Dedesubt,
**Secvențe**: comenzi în ordine, cu așteptări și verificări, anulate în ordine
inversă dacă un pas eșuează.

---

## 23. Sistem → Setări — CAN

![Settings CAN](img/guide/30-settings-can.png)

Fiecare interfață CAN a gazdei: punctul de stare (pornită / oprită), modul
**Transmite** sau **doar ascultare**, bitrate-ul și **Citește aici** (dispozitivele
care citesc magistrala). **Comută pe Listen-only** / **Comută pe Transmite** se
face dintr-un clic, cu confirmare, și e auditată; comutarea pe Transmite cere
scrierile permise, un port cu un Virtual BMS armat e refuzat, iar un bitrate nou
pe o magistrală citită de dispozitive cere confirmare. Comutarea are nevoie de
capabilitatea `CAP_NET_ADMIN` dată containerului (`--cap-add NET_ADMIN` și
`MBG_CAN_NET_ADMIN=1`, vezi MANUAL.ro.md §5.5); fără ea, interfața se setează pe
gazdă. Când o
acțiune are nevoie de o setare oprită (de exemplu armarea unui Virtual BMS cere
scrieri permise și portul în Transmit), gateway-ul spune ce lipsește și se
oferă s-o activeze.

---

## 24. Active → Virtual BMS (experimental)

![Virtual BMS](img/guide/31-vbms.png)

Un Virtual BMS agregă unul sau mai multe pachete de baterii într-un BMS logic și
îl servește unui invertor prin CAN. **Experimental:** nu e încă validat pe
hardware — nu-l arma pe un invertor în funcțiune; o limită greșită poate opri
sau afecta o baterie. Sus, **Adaugă Virtual BMS** și **Reîmprospătează**. Cardul
arată starea (**Dezarmat** = tăcut, invertorul nu vede niciun BMS), interfața
CAN, pachetele sursă și, cu **Arată agregarea**, tabelul: fiecare câmp, valoarea
din fiecare pachet și ce se trimite (`soc` ponderat, `capacity_total` însumat,
limitele de curent). Pe card: **Armează…**, **Editează** și **Șterge** (ultimele
două doar dezarmat). **Armează…** verifică întâi condițiile (scrieri permise,
portul în Transmite, bitrate-ul) și explică ce lipsește, cu **Activează acum**.
Cu pachete lipsă limitele scad la ce pot duce pachetele rămase, un pachet
revine abia după 60 s, iar după fiecare pornire limitele cresc treptat de la 0
(detalii: MANUAL.ro.md §11e).

---

## Note

- **Roluri**: un *viewer* vede toate paginile (doar citire); un *operator* poate
  folosi uneltele de comisionare și scrie pe dispozitive, dar nu schimbă
  configurația; un *admin* poate tot, inclusiv jurnalul de audit și securitatea.
- **Temă**: comutatorul soare/lună (dreapta-sus) schimbă clar/întunecat; UI-ul
  respectă și preferința sistemului.
- **Limbă**: EN + RO incluse; se adaugă altele copiind un fișier din
  `ui/languages/`.
- **Mai departe**: [MANUAL.ro.md](MANUAL.ro.md), [API.md](API.md),
  [rules.md](rules.md), [opcua.md](opcua.md).

*Capturi generate pe versiunea 3.101.0-rc1, pe un gateway demo cu dispozitive simulate
și adrese de documentație (Playwright la 1440×950, temă clară, UI în engleză).*
