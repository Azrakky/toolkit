"""Create public redirects through is.gd; never fetch the destination ourselves."""
import json, re
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

def shorten(url, alias=''):
    if not isinstance(url,str) or not isinstance(alias,str): raise ValueError('Invalid input.')
    url, alias = url.strip(), alias.strip()
    p = urlsplit(url)
    if len(url)>5000 or p.scheme not in ('http','https') or not p.hostname or p.username or p.password or any(c.isspace() for c in url):
        raise ValueError('Enter a valid public HTTP or HTTPS URL.')
    if alias and not re.fullmatch(r'[A-Za-z0-9_]{5,30}',alias): raise ValueError('Alias must be 5–30 letters, numbers or underscores.')
    params={'format':'json','url':url}
    if alias: params['shorturl']=alias
    req=Request('https://is.gd/create.php?'+urlencode(params),headers={'User-Agent':'UtilityHub/1.0','Accept':'application/json'})
    try:
        with urlopen(req,timeout=12) as response: data=json.loads(response.read(16384))
    except HTTPError as e:
        try: data=json.loads(e.read(16384))
        except Exception: raise RuntimeError('Shortening service unavailable. Try again later.') from None
    except (URLError, TimeoutError, ValueError): raise RuntimeError('Shortening service unavailable. Try again later.') from None
    if data.get('errorcode'): raise ValueError(str(data.get('errormessage','Alias unavailable or URL rejected.'))[:300])
    short=data.get('shorturl','')
    if not re.fullmatch(r'https://is\.gd/[A-Za-z0-9_]+',short): raise RuntimeError('Unexpected response from shortening service.')
    return {'short_url':short}
