# Conectarea unui contor la EnergoMonitor

## Conectare directă prin USB–RS485 (Modbus RTU)

1. Verifică modelul complet și dacă echipamentul are interfață de date RS485 cu Modbus RTU. La un Eaton NZM cu unitate PXR, verifică dacă modulul Modbus RTU este instalat. Portul USB de service PXR este destinat configurării și testării în Power Xpert Protection Manager. [7]
2. Conectează adaptorul USB–RS485 la laptop și la interfața RS485 a contorului conform manualului echipamentului. Folosește laptopul ca unic client Modbus RTU pe acea magistrală. Dacă easyE4 interoghează deja același contor pe acel cablu, folosește ruta Ethernet de mai jos.
3. În terminalul VS Code, din folderul proiectului și cu mediul virtual activ, rulează:

   ```bash
   python -m pip install -r requirements.txt
   python -m serial.tools.list_ports -v
   python app.py
   ```

   Portul afișat poate arăta ca `/dev/cu.usbserial-XXX` pe macOS, `COM3` pe Windows sau `/dev/ttyUSB0` pe Linux. Folosește portul afișat pentru adaptorul tău.
4. În **Conexiuni → ＋ Conexiune** alege **Contor real** și **Modbus RTU (USB–RS485)**. Completează portul serial, adresa Modbus a contorului, viteza, paritatea și biții de stop. Valorile trebuie să coincidă cu setările echipamentului. Aplicația folosește 8 biți de date.
5. Activează parametrii de citit și completează adresa PDU, funcția FC3/FC4, tipul, scalarea și ordinea cuvintelor/octetului conform hărții native a contorului. Poți începe cu un singur parametru documentat și compara valoarea cu afișajul. Registrele DATA_VALID și SAMPLE_SEQ sunt specifice rutei prin easyE4.
6. Salvează și apasă **Testează citirea**. După ce verifici valorile, editează conexiunea, bifează confirmarea, salvează și apasă **Pornește colectarea**. În Dashboard alege numele contorului și sursa **Contor real**. Prima citire RTU completă este salvată automat.

## Conectare prin Ethernet (Eaton NZM → easyE4 → EnergoMonitor)

Poți lega laptopul și easyE4 cu un cablu Ethernet. Configurează ambele interfețe în aceeași subrețea (de exemplu, dacă easyE4 are IP-ul `192.168.1.50/24`, poți folosi `192.168.1.10/24` pe Ethernet-ul laptopului, dacă adresa este liberă). În **Conexiuni** alege **Modbus TCP (Ethernet / rețea)** și introdu IP-ul easyE4. Serverul Modbus TCP și publicarea registrelor trebuie configurate în easyE4 după pașii de mai jos. [3][8]

## Ce este pregătit și ce rămâne de făcut pe echipamente

Ruta easyE4 include configurare Modbus TCP, colectare periodică, salvare SQLite, diagnostic, export și simulator local. Planul de mai jos descrie registrele pe care trebuie să le publice programul easyE4 configurat în easySoft.

La punerea în funcțiune trebuie confirmate codul complet al întreruptorului, modulul său Modbus montat și harta registrelor aferentă exact acelei variante/versiuni. Denumirea prescurtată NZMN-PX160 nu este suficientă pentru adresele native. Aceste adrese nu sunt inventate în proiect.

## Rolurile echipamentelor

| Echipament | Rol |
|---|---|
| NZM cu unitate de măsurare și interfață compatibilă | Sursa valorilor electrice |
| EASY-COM-RTU-M1 | Comunicație RTU pentru easyE4, configurată ca master în acest proiect |
| EASY-E4-UC-12RC1 | Citește RTU și publică valorile pentru aplicație prin server Modbus TCP |
| EASY200-POW | Alimentare, nu interfață de date |
| Calculatorul cu EnergoMonitor | Client TCP: solicită citiri, păstrează istoricul și servește pagina web |

În această configurație calculatorul comunică prin Ethernet cu easyE4, iar easyE4 comunică prin RTU cu NZM. Montajul electric și alimentarea se execută de personal calificat conform manualelor, cu instalația pusă în siguranță.

## 1. Pregătirea configurației de comunicație

Înainte de montaj completează următoarele informații; pentru un sistem nou, adresele și parametrii sunt alegeri de proiect, apoi trebuie configurate identic la capetele comunicației:

| Informație | Unde se configurează |
|---|---|
| Modelul complet NZM și modulul RTU montat | Verificare etichetă și manual |
| Adresa slave RTU a fiecărui NZM | Întreruptor și proiect easySoft; unică pe magistrală |
| Baud rate, paritate, stop bits | NZM și EASY-COM-RTU-M1, aceleași valori |
| Adrese, FC, tip, ordinea cuvintelor și factorii NZM | Proiect easySoft, din harta oficială a modelului |
| IP și mască easyE4 | Setările Ethernet easyE4 |
| IP-ul calculatorului / rutare | Calculator și rețea; easyE4 trebuie să fie accesibil |
| Port și Unit ID TCP acceptat | easyE4 și pagina Conexiuni; nu confunda Unit ID TCP cu adresa RTU a NZM |
| Maparea valorilor în memoria easyE4 | Program easySoft și pagina Conexiuni |

Portul standard TCP este 502. IP-ul 192.168.1.50 din fișierul de profil este doar exemplu; interfața cere completarea IP-ului real. Modulul EASY-COM-RTU-M1 este documentat pentru easyE4 generația 05 sau ulterioară, cu firmware compatibil, minimum 1.40. Verifică eticheta/versiunea înainte de programare. [1][2]

## 2. Pregătirea proiectului easySoft

Aplicația EnergoMonitor rulează pe Mac, însă easySoft este documentat de Eaton pentru Windows 10/11. Pentru programarea PLC-ului planifică accesul la un PC Windows compatibil; nu presupune compatibilitatea cu Windows ARM pe Mac M2. Notele easySoft 8.40 consultate specifică x86/x64 și exclud ARM64. [6]


1. Creează proiectul în easySoft 8 sau versiunea compatibilă cu echipamentul. Adaugă modelul de bază exact și EASY-COM-RTU-M1.
2. Configurează EASY-COM-RTU-M1 ca master RTU. Adaugă fiecare slave cu adresa și parametrii seriali corecți.
3. Configurează citirile ciclice sau logica de citire MU, conform manualului, numai pentru registrele necesare. Utilizează adresele native NZM din documentația variantei instalate.
4. Verifică în monitorizarea online că valorile brute și cele convertite corespund indicațiilor dispozitivului. Datele pot fi întregi scalate, float sau pe mai multe cuvinte; nu aplica de două ori factorul de conversie.
5. Copiază valorile convertite în zona de memorie aleasă pentru publicare. Poți implementa planul de mai jos sau o hartă proprie; aplicația permite ambele variante.
6. Implementează DATA_VALID și SAMPLE_SEQ conform secțiunii următoare, pentru fiecare contor separat.
7. Activează serverul Modbus TCP și permite accesul la registrele necesare în setările proiectului. Aplicația folosește numai citire FC3/FC4. Încarcă proiectul în easyE4 și verifică funcționarea comunicației. [2][3]

Nu este suficient să activezi Ethernet: programul easyE4 trebuie să aducă valorile RTU în zona accesată prin TCP. Dacă sunt mai multe NZM pe același easyE4, folosește zone neintersectate și câte o pereche de registre de stare pentru fiecare. În aplicație creezi câte o conexiune logică pentru fiecare NZM, cu același IP easyE4 dar hărți distincte.

## 3. Contractul propus pentru memoria easyE4

În harta Eaton consultată, MW1 corespunde registrului documentat 1001. Cererile Modbus folosesc adresare de la zero, deci adresa PDU este 1000. Același principiu dă MW101 → PDU 1100. Nu scădea încă o dată 1 în interfață: toate adresele introduse acolo sunt deja PDU. [3][4]

Rezervă zona propusă pentru publicare și nu o suprapune cu alte variabile ale programului easySoft. Toate rândurile propuse folosesc FC3, octeți big-endian și cuvinte high-word-first (big). Pentru valorile pe mai multe cuvinte, programul PLC trebuie să le împartă explicit în ordinea din contract; nu presupune că ordinea internă a unui MD coincide. „Factor” înseamnă `valoare afișată = valoare brută × factor + offset`. Offsetul propus este 0.

| Parametru | Memorie easyE4 propusă | Adresă PDU | Tip | Factor |
|---|---|---|---|---|
| power | MW1–MW2 | 1000 | int32 | 0.001 |
| energy | MW3–MW6 | 1002 | uint64 | 0.001 |
| exported | MW7–MW10 | 1006 | uint64 | 0.001 |
| pf | MW11 | 1010 | int16 | 0.001 |
| frequency | MW12 | 1011 | uint16 | 0.01 |
| current_r | MW13–MW14 | 1012 | uint32 | 0.001 |
| current_s | MW15–MW16 | 1014 | uint32 | 0.001 |
| current_t | MW17–MW18 | 1016 | uint32 | 0.001 |
| voltage_r | MW19 | 1018 | uint16 | 0.1 |
| voltage_s | MW20 | 1019 | uint16 | 0.1 |
| voltage_t | MW21 | 1020 | uint16 | 0.1 |
| line_r | MW22 | 1021 | uint16 | 0.1 |
| line_s | MW23 | 1022 | uint16 | 0.1 |
| line_t | MW24 | 1023 | uint16 | 0.1 |
| apparent | MW25–MW26 | 1024 | uint32 | 1 |
| reactive | MW27–MW28 | 1026 | int32 | 1 |
| DATA_VALID | MW101 | 1100 | uint16 | 1 |
| SAMPLE_SEQ | MW102 | 1101 | uint16 | 1 |

Exemplu: 5,250 kW se publică drept întregul 5250 pe două cuvinte int32. Dacă harta ta conține deja 5,250 ca float32 în kW, configurează float32 și factor 1 în aplicație, nu planul int32 de mai sus. Indicii de energie propuși folosesc 64 biți pentru spațiu suficient. Alegerea este a acestui proiect, nu o afirmație despre formatul nativ NZM.

Temperatura și umiditatea sunt dezactivate în plan: activează-le doar dacă există senzori, valori citite și registre publicate. În lipsa lor se afișează „—”, fără valori fabricate.

Fișierul `profiles/easye4_plan.json` păstrează exact aceste setări. Butonul „Aplică planul propus easyE4” completează tabelul din interfață; nu introduce automat un IP și nu confirmă programarea PLC-ului.

## 4. Detectarea datelor vechi și a citirilor incomplete

Implementare cerută în programul easyE4, per contor:

- La pornire: DATA_VALID=0. Nu marca datele retentive ca fiind proaspete.
- Înainte de a modifica valorile publicate: DATA_VALID=0.
- Efectuează setul de citiri RTU și verifică toate rezultatele necesare.
- Dacă apare eroare/timeout: lasă DATA_VALID=0 și nu incrementa SAMPLE_SEQ.
- După un set complet reușit, publică toate valorile; incrementează SAMPLE_SEQ modulo 65536; apoi pune DATA_VALID=1.
- Repetă cu un interval RTU mai mic decât intervalul aplicației (de exemplu 2 s RTU și 5 s aplicație, numai dacă durata reală a citirilor permite).

Acesta este un contract propus care trebuie implementat în easySoft, nu o funcție automată existentă în aceste registre. Folosește diagnosticele/rezultatele citirilor RTU, nu doar starea RUN a PLC-ului. Eaton documentează că o eroare către un slave RTU nu oprește neapărat easyE4. [2]

Aplicația verifică validitatea înainte și după măsurători și compară secvența la început/sfârșit. Dacă snapshotul se schimbă în timpul citirii, îl respinge și încearcă la ciclul următor. Prima citire după pornire stabilește o bază; abia o secvență diferită permite salvarea. Dacă secvența nu avansează, starea devine `stale` și valorile nu sunt salvate din nou. După timeout, se încearcă din nou la următorul interval, fără înlocuire cu date demo.

Perechea validitate/secvență trebuie să acopere numai semnalele configurate pentru acel contor. Intervalele exacte și timpul de păstrare a snapshotului se stabilesc după testarea PLC-ului. În cazul în care citirea aplicației se suprapune frecvent cu publicarea, mărește timpul în care snapshotul valid rămâne stabil sau compactează harta/citirile. Secvența uint16 poate reveni la aceeași valoare după un număr întreg de 65536 actualizări; evită perioade de interogare atât de mari.

## 5. Configurarea în EnergoMonitor

1. Pornește cu `python app.py`. Intră la Conexiuni.
2. Completează denumirea, IP-ul easyE4, portul TCP, Unit ID, intervalul și timeoutul.
3. Aplică planul propus doar dacă îl vei implementa; alternativ, completează harta proprie. Bifează doar parametrii disponibili. Verifică adresele PDU, FC3/FC4, tipurile, ordinea și factorii.
4. Completează adresele celor două registre de stare.
5. Poți salva setările înainte să ai hardware, fără bifarea confirmării. Conexiunea rămâne oprită.
6. După programarea/verificarea PLC-ului, bifează confirmarea și salvează. Apasă Testează citirea: sunt afișate atât valorile decodate cât și registrele brute; testul nu salvează măsurători.
7. Compară mai multe valori cu afișajul/dispozitivul de referință. Apoi Pornește colectarea. Așteaptă minimum două cicluri.
8. În dashboard alege contorul și sursa Contor real. Dashboardul fără interval final fix se actualizează la 5 secunde. Începerea editării unui filtru suspendă reîncărcarea.
9. Oprirea colectării se face din Conexiuni. Setarea activată se păstrează și colectarea reîncepe la următoarea pornire a aplicației. Modificarea setărilor oprește conexiunea; este necesară repornirea explicită.

Calculatorul și aplicația trebuie să rămână pornite pentru a acumula istoric; închiderea paginii web nu oprește serverul. Fără calculator/serviciu pornit nu se recuperează retroactiv eșantioanele pierdute.

## 6. Testarea completă acum, fără echipamente

În primul terminal, din folderul proiectului:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

În al doilea terminal, tot în folderul proiectului:

```bash
source .venv/bin/activate
python simulator.py
```

În Conexiuni apasă „Creează conexiune simulator”, apoi „Pornește colectarea” pe acel rând. Selectează „Simulator local” și „Simulator Modbus” în dashboard. După două cicluri vei vedea valori sosite printr-o conexiune Modbus TCP reală către un server local cu date sintetice. Acest test verifică traseul software, nu compatibilitatea fizică NZM/easyE4.

Teste de defect, cu simulatorul oprit între variante:

```bash
python simulator.py --freeze-after 10
python simulator.py --invalid-after 10
```

Prima variantă îngheață secvența, a doua pune DATA_VALID=0. În ambele cazuri, aplicația trebuie să oprească salvarea citirilor. Ctrl+C în simulator testează pierderea TCP. Repornește simulatorul pentru a verifica revenirea. Nu există trecere automată la demo.

## 7. Parametri de adaptat și limite

- Pragurile din config.py sunt demonstrative. 32 kW este scala/pragul configurat al aplicației și nu este derivat din curentul nominal de 160 A. Ajustează pragurile după proiectul instalației.
- Alarmele software sunt pentru monitorizare; nu înlocuiesc protecțiile întreruptorului.
- Energia importată și exportată sunt indici cumulativi. Dacă indexul scade, citirea reală se păstrează, însă raportul nu calculează costul peste discontinuitate. Selectează o perioadă după reset/schimbarea contorului.
- Seriile real/manual/demo/simulator sunt filtrate separat. Nu folosi o conexiune „real” pentru simulator.
- Colectorul este secvențial: intervalul este pauza minimă după o citire, nu o garanție de timp real pentru multe dispozitive lente. Rulează o singură instanță a aplicației asupra aceleiași baze de date. Nu folosi reloader ori mai mulți workers.
- Interfața este locală, fără autentificare. Nu publica serverul web sau portul Modbus pe internet. Este necesară o configurație separată pentru exploatare ca serviciu de producție.
- Stocarea numerelor în SQLite REAL și timestampurile locale sunt potrivite acestui proiect de laborator, nu facturării certificate. Ora repetată la trecerea la ora de iarnă nu este diferențiată.
- Nu se execută comenzi de pornire/oprirе a întreruptorului, reset al indexului, scriere de registre sau scanare a rețelei.

## Documentație oficială consultată

[1] Eaton: module easy, compatibilitate și firmware:
https://documents.eaton.com/en-us/products/industrial-controls-drives-sensors/plcs-io/easye4-programmable-relays/v900/Content/21_easyCOM/00_easyCOM.htm

[2] Eaton: comunicație și diagnostic RTU:
https://documents.eaton.com/en-us/products/industrial-controls-drives-sensors/plcs-io/easye4-programmable-relays/v900/Content/10_es/view_comm_RTU.htm

[3] Eaton: server Modbus TCP, port, adresare:
https://documents.eaton.com/en-us/products/industrial-controls-drives-sensors/plcs-io/easye4-programmable-relays/v900/Content/22_feldbus/ModbusTCP/ModbusTCPServer.htm

[4] Eaton: harta Modbus TCP easyE4:
https://documents.eaton.com/en-us/products/industrial-controls-drives-sensors/plcs-io/easye4-programmable-relays/v900/Content/22_feldbus/ModbusTCP/ModbusTCPMap.htm

[5] PyModbus: API client 3.11, acces serializat:
https://pymodbus.readthedocs.io/en/v3.11.1/source/client.html

[6] Eaton: cerințe easySoft 8.40:
https://es-assets.eaton.com/AUTOMATION/DOWNLOAD/DOWNLOADCENTER/EASY/easyE-series/easyE4/ReleaseNotes/easySoft_V840_MZ049002EN.pdf

[7] [Eaton — manualul unităților PXR10, PXR20 și PXR25](https://www.eaton.com/content/dam/eaton/products/electrical-circuit-protection/molded-case-circuit-breakers/emea---nzm-moulded-case-circuit-braker/eaton-nzm-pxr-handbook-mn012005en-en-us.pdf)

[8] [Eaton — conectarea directă prin Ethernet la easyE4](https://documents.eaton.com/en-us/products/industrial-controls-drives-sensors/plcs-io/easye4-programmable-relays/v900/Content/10_es/communicating_easyE4.htm)
