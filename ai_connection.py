"""User-selected AI endpoints. No default provider, shared credentials or automatic requests."""
import json
import os
import re
from difflib import get_close_matches
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from localization import language, translate
import block_contracts as bc
import project_store as ps

def config(root):
    try: return ps.ProjectStore(root).read('workspace/ai/connection.json')
    except bc.ContractError as e:
        if e.status == 404: return {'provider': 'none'}
        raise

def public(value):
    return {k: value.get(k, '') for k in ('provider', 'base_url', 'model')} | {'has_key': bool(value.get('api_key'))}

def save(root, body):
    provider = body.get('provider')
    if provider not in ('none', 'codex', 'compatible'): raise bc.ContractError('Выберите способ подключения AI.')
    value = {'provider': provider}
    if provider == 'compatible':
        base, model, key = body.get('base_url', ''), body.get('model', ''), body.get('api_key', '')
        if not all(isinstance(v, str) for v in (base, model, key)): raise bc.ContractError('Некорректные настройки модели.')
        base, model = base.strip().rstrip('/').removesuffix('/chat/completions').rstrip('/'), model.strip()
        u = urlsplit(base)
        if (not u.hostname or u.username or u.password or u.query or u.fragment or
            any(c.isspace() for c in base) or u.scheme not in ('http', 'https') or
            u.scheme == 'http' and u.hostname not in ('localhost', '127.0.0.1', '::1')):
            raise bc.ContractError('Укажите HTTPS-адрес API или HTTP-адрес локальной модели. Например: http://localhost:11434/v1')
        if not model or '\n' in key or '\r' in key: raise bc.ContractError('Проверьте название модели и ключ.')
        old = config(root)
        if body.get('keep_key') is True and old.get('base_url') == base and not key: key=old.get('api_key','')
        value.update(base_url=base, model=model, api_key=key)
    store=ps.ProjectStore(root)
    store.write('workspace/ai/connection.json',value)
    os.chmod(store.path('workspace/ai/connection.json'),0o600)
    return public(value)

def decode(reply):
    """Read JSON from a model reply, also in a code block, after reasoning or between sentences."""
    text = reply.strip()
    try: return json.loads(text)
    except ValueError: pass
    text = text.rpartition('</think>')[2]
    # Only the first JSON-like bracket counts: a cut reply must not yield one of its inner lists.
    start = re.search(r'\[\s*[\[{"\]]|\{\s*["}]', text)
    if not start: raise ValueError('no JSON')
    return json.JSONDecoder().raw_decode(text, start.start())[0]

def service_error(error, key):
    """Short explanation from an error response: services use error.message, error or detail."""
    try:
        value = json.loads(error.read(65536))
        if isinstance(value, list): value = value[0]
        text = value.get('error') or value.get('detail') or value.get('message')
        if isinstance(text, dict): text = text.get('message')
        if not isinstance(text, str): return ''
    except (ValueError, OSError, IndexError, AttributeError, RecursionError): return ''
    if key: text = text.replace(key, '***')
    text = ' '.join(text.split())
    if len(text) > 300: return text[:300] + '…'
    return text if not text or text[-1] in '.!?…' else text + '.'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None

class Compatible:
    def __init__(self, value): self.value=value
    def status(self):
        return {'available': True, 'connected': True, 'provider': 'compatible', 'label': self.value['model'], 'endpoint': self.value['base_url'], 'login': None}
    def models(self):
        return [{'id': self.value['model'], 'name': self.value['model'], 'default': True, 'efforts': [], 'default_effort': None}]
    def http(self, route, payload=None, timeout=90):
        # Groq blocks the default Python-urllib agent before it checks the key.
        headers={'Accept':'application/json','User-Agent':'architector-design'}
        if self.value.get('api_key'): headers['Authorization']='Bearer '+self.value['api_key']
        raw=None
        if payload is not None:
            raw=json.dumps(payload,ensure_ascii=False).encode(); headers['Content-Type']='application/json'
        try:
            with build_opener(NoRedirect()).open(Request(self.value['base_url']+'/'+route,data=raw,headers=headers),timeout=timeout) as r:
                data=r.read()
                result=json.loads(data)
                if not isinstance(result,dict): raise ValueError()
                return result
        except HTTPError as e:
            with e: detail=service_error(e,self.value.get('api_key'))
            if language.get() == 'en':
                raise bc.ContractError(f'The model API returned HTTP {e.code}' + (f': {detail}' if detail else '. Check the URL, model and key.') + ' The request was not retried.',502) from None
            raise bc.ContractError(f'API модели вернул HTTP {e.code}' + (f': {detail}' if detail else '. Проверьте адрес, модель и ключ.') + ' Автоматического повтора нет.',502) from None
        except TimeoutError: raise bc.ContractError('Модель не ответила вовремя. Если она запускается на вашем компьютере, дождитесь загрузки и повторите.',502) from None
        except (URLError,OSError):
            raise bc.ContractError('Не удалось связаться с API модели. Проверьте адрес и запущена ли локальная модель.',502) from None
        except (ValueError,UnicodeError): raise bc.ContractError('API вернул некорректный JSON.',502) from None
    def check(self):
        """Ask the model for a word: a model list alone does not prove that requests work."""
        try:
            return {'ok': True, 'reply': self.answer('Reply with one word: OK', 'This is a connection check.', timeout=90).strip()[:80]}
        except bc.ContractError as error:
            model, names = self.value['model'].removeprefix('models/'), self.listed()
            if not names or model in names: raise
            similar = ', '.join(get_close_matches(model, names, 5, 0.3) or names[:5])
            hint = (f'The service does not list “{model}”. Available, for example: {similar}.' if language.get() == 'en'
                    else f'Модели «{model}» нет в списке сервиса. Есть, например: {similar}.')
            raise bc.ContractError(translate(str(error)) + ' ' + hint, 502) from None
    def listed(self):
        try: data = self.http('models', timeout=15).get('data')
        except bc.ContractError: return []
        return [m['id'].removeprefix('models/') for m in data if isinstance(m, dict) and isinstance(m.get('id'), str)] if isinstance(data, list) else []
    def answer(self, prompt, instructions, timeout=None):
        result = self.http('chat/completions', {
            'model': self.value['model'], 'stream': False,
            'messages': [{'role': 'system', 'content': instructions}, {'role': 'user', 'content': prompt}],
        }, timeout=timeout)
        try:
            choice = result['choices'][0]
            if choice.get('finish_reason') == 'length':
                raise bc.ContractError('Ответ модели обрезан. Сократите запрос.', 502)
            text = choice['message']['content']
            if not isinstance(text, str) or not text.strip():
                raise ValueError()
            return text
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise bc.ContractError('API не вернуло текст ответа модели.', 502) from None
