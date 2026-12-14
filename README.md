# EnergoMonitor — Monitorizare energetică cu Modbus TCP și RTU

Proiect complet pentru VS Code: interfață Flask, SQLite, configurare conexiuni, colectare periodică reală și simulator TCP separat. Nu necesită imagini generate, CDN sau fonturi externe pentru interfață.

## Pornire pe Mac

Deschide în VS Code folderul descărcat care conține `app.py`. În Terminal → New Terminal:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Folosește Python 3.10 sau mai nou. Deschide http://127.0.0.1:5000.
Dacă portul este ocupat: `PORT=5001 python app.py`, apoi http://127.0.0.1:5001.
Nu folosi `flask run`: colectorul pornește împreună cu `python app.py`.
Pe Windows creezi mediul cu `py -m venv .venv`, apoi `.venv\Scripts\activate` și aceleași comenzi pip/python.

## Prima pornire pe alt calculator

Aplicația copiază automat `profiles/initial.db` în `database.db` dacă baza locală lipsește. Copia include istoricul din noiembrie și decembrie 2026, alarmele și trei conexiuni cu colectarea oprită. Pentru grafice istorice, alege perioada măsurătorilor. Valorile Eaton din această copie au fost citite pe banc și sunt zero. Datele noi rămân pe calculatorul tău.

1. Conectează adaptorul USB–RS485 și rulează `python -m serial.tools.list_ports -v` în mediul virtual.
2. În **Conexiuni → Eaton PXR25 → Editează**, selectează portul local introducând numele afișat (de exemplu `COM3` pe Windows). Profilul salvat folosește adresa 1, 19200 baud, 8 biți de date, paritate Even, 1 bit de stop și 15 parametri. Verifică setările pentru echipamentul conectat, confirmă harta și salvează.
3. Apasă **Testează citirea**, compară cu ecranul echipamentului, apoi apasă **Pornește colectarea**. Selectează **Eaton PXR25 → Contor real** în Dashboard.

Pentru simulare, conexiunile **Simulator local** (1504) și **sim** (1505) sunt deja salvate. Pornește simulatoarele și activează colectarea pe rândurile lor.

## Fără echipamente, acum

1. Lasă aplicația pornită.
2. În VS Code deschide **Terminal → Run Task… → SDI: Pornește ambele simulatoare**. Se deschid două terminale separate, pe porturile 1504 și 1505. Păstrează-le pornite. Alternativ: `python simulator.py --port 1504 --resume` și, în alt terminal, `python simulator.py --port 1505 --resume`.
3. În site: Conexiuni → Creează conexiune simulator, folosind portul 1504 sau 1505 al terminalului corespunzător → Pornește colectarea. Pentru conexiunile existente este suficient să pornești colectarea.
4. Așteaptă aproximativ 10 secunde.
5. Dashboard → Simulator local → Simulator Modbus → Actualizează.

Sunt testate efectiv cereri Modbus TCP, salvarea și graficele. Datele sunt sintetice și etichetate separat.

Simulatoarele trebuie să ruleze în terminale proprii VS Code, nu într-o sesiune temporară de asistență. Oprirea terminalelor sau a VS Code întrerupe comunicația; aplicația reîncearcă automat după repornirea lor. Opțiunea `--resume` citește doar istoricul sursei simulator pentru portul ales și continuă indexul de energie, fără modificarea datelor vechi. Fără această opțiune, simulatorul pornește din nou de la 1000 kWh și poate apărea avertizarea de index descrescător.

## Pentru echipamentele reale

- **Contor Modbus RTU prin USB–RS485.** În Conexiuni → ＋ Conexiune alege **Modbus RTU (USB–RS485)**. Completează portul serial, setările și harta nativă a contorului. Vezi pașii din **GHID_CONECTARE.md**.
- **easyE4 prin Ethernet.** Alege **Modbus TCP (Ethernet / rețea)** și introdu IP-ul easyE4. Legătura directă prin cablu folosește IP pe Ethernet și funcționează fără Wi-Fi. Programul easyE4 trebuie să citească NZM prin RTU și să publice valorile și starea lor în registrele configurate. Profilul `profiles/easye4_plan.json` descrie registrele propuse în memoria easyE4.

Nu sunt incluse un proiect easySoft executabil, adrese native NZM neconfirmate sau cablare de putere. Ghidul explică ce trebuie configurat și verificat pe hardware. Temperatura/umiditatea rămân indisponibile dacă nu sunt configurate surse reale.

## Fișiere

- app.py: interfață, date, configurare și pornirea colectorului.
- config.py: locații și praguri.
- database.db: copia locală de lucru, exclusă din Git.
- modbus/reader.py: validare și citire TCP sau RTU prin FC3/FC4 cu decodare.
- modbus/collector.py: eșantionare, reconectare, diagnostic și prospețime.
- modbus/alarms.py: alarme pe parametrii disponibili.
- templates/: dashboard, formular manual, alarme, conexiuni, structură comună.
- static/css/style.css și static/js/: stil și comportament.
- profiles/easye4_plan.json: propunere configurabilă de registre publicate.
- simulator.py: server local cu semnale sintetice și teste de defect.
- GHID_CONECTARE.md: configurare easyE4/RTU/TCP și punere în funcțiune.
- requirements.txt: dependențe Python.
- tests/test_integration.py: teste automate, inclusiv comunicație TCP locală.

Datele manuale/demo/simulator/real nu sunt amestecate în rapoarte. Butonul „Testează citirea” afișează valorile fără a le salva. Colectorul RTU salvează fiecare citire completă. Colectorul TCP verifică și validitatea și secvența publicate de easyE4. Aplicația trimite numai cereri de citire.

## Păstrarea datelor la actualizare

Dacă ai o versiune veche cu măsurători, păstrează o copie de siguranță a database.db înainte de înlocuirea fișierelor și pune baza veche în folderul noii versiuni, cu serverul oprit. Aplicația migrează schema veche și păstrează măsurătorile/alarmele. O bază existentă nu este înlocuită la pornire.

Pentru teste automate: `python -m unittest discover -s tests -v`.
