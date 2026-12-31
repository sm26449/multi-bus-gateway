# Întrebările puse cel mai des

*[English](faq.md)*

## Chiar este gratuit?

Da. Gateway-ul este complet, gratuit și open source (AGPL-3.0): fiecare protocol, ieșire, șablon și regulă, inclusiv DRM, fără limită de timp și fără pagini blocate. Ce se plătește este separat: un al doilea gateway care preia (disponibilitate ridicată, în teste), un server MCP pentru asistenți AI (urmează), suport și instalare.

## Am deja Home Assistant, Node-RED, evcc sau dataloggerul producătorului. De ce încă unul?

Poate nu ai nevoie. Dacă ce ai citește echipamentele și face ce vrei, păstrează-l.

Gateway-ul stă între echipamente și programele acelea: un singur loc care vorbește cu toate magistralele, verifică dacă valorile au sens, dă fiecărei valori același nume indiferent de producător și ține regulile de protecție în funcțiune când programul de deasupra e oprit. Nu le înlocuiește. Home Assistant găsește singur dispozitivele prin MQTT, Node-RED și un EMS trimit comenzi prin aceleași verificări ca un om, iar dataloggerul producătorului poate merge mai departe alături.

## Ce invertoare, contoare și baterii poate citi?

Lista de dispozitive are câte un șablon pentru fiecare, cu harta lui de registre. Multe sunt marcate *preliminar, netestat*: sunt făcute din documentele producătorului și nimeni nu le-a confirmat încă pe un echipament. Caută modelul exact și compară primele valori cu afișajul dispozitivului. Pentru unul care nu e în listă poți face un șablon din tabelul lui de registre (CSV, YAML sau de mână).

## Poate strica ceva?

La început doar citește. Scrierile sunt blocate la fiecare dispozitiv până le deblochezi, iar o comandă rămâne în limitele din șablon. O regulă nouă pornește de probă: arată ce ar face și nu trimite nimic până nu o armezi. Citește documentul producătorului înainte să deblochezi ceva și nu lăsa niciodată gateway-ul să fie singura protecție a unui om sau a unui echipament.

## Pagina DRM îmi face centrala conformă?

Niciun program nu face asta singur. DRM citește contactele operatorului, coboară injecția întregii instalații și ține un jurnal cu fiecare ordin. A fost testat pe o instalație simulată, încă nu cu receptorul unui operator. Nu este oprire de urgență și nu este un controler de centrală certificat. Întreabă operatorul de rețea ce acceptă.

## Pe ce îl rulez?

Pe orice are Docker și Compose v2, amd64 sau arm64: Raspberry Pi 4 sau 5, un PC mic, o mașină virtuală, un server. Dispozitivele din rețea nu cer nimic în plus. Pentru RS-485 îți trebuie un adaptor USB sau un convertor serial-Ethernet lângă magistrală; pentru CAN, un adaptor pe care Linux îl vede ca SocketCAN; pentru contacte, o placă cu intrări izolate.

## Are nevoie de internet?

Nu. Rulează în rețeaua ta și nu trimite nimic afară dacă nu îi ceri. Tot manualul este în el, în română și engleză.

## Cum îl mut, îl copiez sau îl actualizez?

Setări → Copie de siguranță face un singur fișier cu dispozitivele, regulile și setările. O actualizare este o imagine nouă; citește întâi [ghidul de actualizare](upgrade-guide.md) și fă o copie. Comenzile sunt în [Instalare](install.md) și [Operare](operations.md).
