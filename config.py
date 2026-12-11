from pathlib import Path
import os
import secrets

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / 'database.db'
SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
LOCATION = 'UTCN - Centrul Universitar Nord Baia Mare'
METERS = ['Aula', 'Corp A', 'Corp E', 'Facultatea de Litere', 'AC exterior Aula', 'Corp B', 'Corp C - UAC', 'Sala de sport', 'Atelier tâmplărie']
MAX_POWER = 32
TEMP_MAX = 40
HUMIDITY_MAX = 80
POWER_FACTOR_MIN = 0.85
# Conexiunile Modbus se configurează în interfața /devices și se păstrează în SQLite.
# MAX_POWER este prag demonstrativ/scala graficului, nu curentul nominal de 160 A.
# Ajustați pragurile la instalația reală înainte de utilizare.
