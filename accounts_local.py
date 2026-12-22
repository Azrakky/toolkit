import os, sqlite3, hashlib, secrets, hmac, re
from pathlib import Path
from contextlib import closing

def db():
    root=Path(os.getenv('ACCOUNT_DATA_DIR') or ('/data' if os.getenv('RAILWAY_ENVIRONMENT') else str(Path(__file__).parent/'private_data')))
    root.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(root/'accounts.sqlite3',timeout=15)
    c.execute('CREATE TABLE IF NOT EXISTS accounts(role TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE, salt TEXT NOT NULL, digest TEXT NOT NULL)')
    return c

def hashpw(p,s): return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),600000).hex()
def exists(role):
    with closing(db()) as c: return c.execute('SELECT 1 FROM accounts WHERE role=?',(role,)).fetchone() is not None

def verify(role,u,p):
    if len(p)>256 or len(u)>80:return False
    with closing(db()) as c: row=c.execute('SELECT username,salt,digest FROM accounts WHERE role=?',(role,)).fetchone()
    if row:return hmac.compare_digest(row[0].casefold().encode(),u.casefold().encode()) and hmac.compare_digest(row[2],hashpw(p,row[1]))
    prefix='UTILITYHUB_' if role=='admin' else 'UTILITYHUB_ASSISTANT_'
    a,b=os.getenv(prefix+'USERNAME',''),os.getenv(prefix+'PASSWORD','')
    return bool(a and len(b)>=16 and hmac.compare_digest(a.encode(),u.encode()) and hmac.compare_digest(b.encode(),p.encode()))

def create(role,u,p,code=''):
    if not re.fullmatch(r'[A-Za-z0-9_.@-]{3,80}',u) or not 16<=len(p)<=256:raise ValueError('Username must be 3–80 characters; password 16–256 characters.')
    if role=='admin':
        key = os.getenv('UTILITYHUB_SETUP_CODE', '').strip()
        if not key:
            raise ValueError('Setup code missing from environment variables.')
        if len(key) < 24:
            raise ValueError('Setup code must contain at least 24 characters.')
        if not hmac.compare_digest(key.encode(), code.strip().encode()):
            raise ValueError('Setup code does not match.')
    salt=secrets.token_hex(16); digest=hashpw(p,salt)
    with closing(db()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM accounts WHERE role=?',(role,)).fetchone():raise ValueError('Account already exists.')
        other='assistant' if role=='admin' else 'admin'
        prefix='UTILITYHUB_' if other=='admin' else 'UTILITYHUB_ASSISTANT_'
        if u.casefold()==os.getenv(prefix+'USERNAME','').casefold():raise ValueError('Username already in use.')
        try:c.execute('INSERT INTO accounts VALUES(?,?,?,?)',(role,u,salt,digest))
        except sqlite3.IntegrityError:raise ValueError('Username already in use.')

def verify_password(role,p):
    with closing(db()) as c: row=c.execute('SELECT username FROM accounts WHERE role=?',(role,)).fetchone()
    prefix='UTILITYHUB_' if role=='admin' else 'UTILITYHUB_ASSISTANT_'
    return verify(role,row[0] if row else os.getenv(prefix+'USERNAME',''),p)
