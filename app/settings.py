"""Workspace preferences stored beside the local database."""
import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from pydantic import Field, SecretStr, field_validator

from app.connectors import chat_payload, credentials, model_configuration
from app.crossover.contracts import DiscoveryRequest, ExplorationDefaults
from app.schemas import StrictModel


class ModelSettings(StrictModel):
    id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    label: str = Field(default='', max_length=80)
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=160, pattern=r'^\S+$')
    api_key: SecretStr = SecretStr('')

    @field_validator('base_url')
    @classmethod
    def normalize_base_url(cls, value):
        url = urlsplit(value)
        if (not url.hostname or url.username is not None or url.password is not None or
                any(char.isspace() for char in value) or any(char in value for char in '\\?#')):
            raise ValueError('请输入不含凭据、查询参数或片段的 API 基础地址')
        if url.scheme != 'https' and (url.scheme != 'http' or url.hostname not in {'localhost','127.0.0.1','::1'}):
            raise ValueError('远程模型地址使用 HTTPS，本机回环地址可以使用 HTTP')
        _ = url.port  # Reject malformed ports before saving.
        return value.rstrip('/').removesuffix('/chat/completions').rstrip('/')

    @field_validator('api_key')
    @classmethod
    def validate_key(cls, value):
        key = value.get_secret_value().strip()
        if len(key) > 2048 or any(not 33 <= ord(char) <= 126 for char in key):
            raise ValueError('API 密钥格式无效')
        return SecretStr(key)


class ActiveModel(StrictModel):
    id: str | None = Field(pattern=r'^[a-f0-9]{32}$')


class _DataBlob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]


def _dpapi(raw, *, decrypt=False):
    if os.name != 'nt':
        raise ValueError('当前系统请通过服务端环境变量配置模型密钥')
    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    transform = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    transform.argtypes = [ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    transform.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(raw)
    source = _DataBlob(len(raw), ctypes.cast(buffer, ctypes.c_void_p))
    destination = _DataBlob()
    if not transform(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(destination)):
        raise OSError('无法使用当前 Windows 账户保护或读取模型密钥')
    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        if decrypt:
            ctypes.memset(destination.data, 0, destination.size)
        kernel32.LocalFree(destination.data)


class WorkspaceSettings:
    def __init__(self, database):
        self.path = Path(database).with_suffix('.settings.json')
        self.lock = Lock()

    def _read(self):
        try:
            return json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {}

    def _write(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, prefix='.settings-', encoding='utf-8', mode='w', delete=False) as file:
                temp = Path(file.name)
                json.dump(state, file, ensure_ascii=False)
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    @staticmethod
    def _saved_connection(saved):
        try:
            key = _dpapi(base64.b64decode(saved['encrypted_key'], validate=True), decrypt=True).decode('ascii')
        except (OSError, ValueError, KeyError):
            key = ''
        return saved['base_url'], saved['model'], key

    @staticmethod
    def _fallback_connection():
        try:
            return credentials(), 'environment' if os.environ.get('HYPER_SCIENCE_MODEL_API_KEY') else 'legacy'
        except (OSError, ValueError, KeyError):
            return ('', '', ''), 'legacy'

    def _connection(self, state):
        saved = state.get('models', {}).get(state.get('active_model'))
        return (self._saved_connection(saved), 'workspace') if saved else self._fallback_connection()

    def connection(self):
        with self.lock:
            return self._connection(self._read())[0]

    @staticmethod
    def _defaults(state):
        return ExplorationDefaults.model_validate(state.get('discovery', {})).model_dump()

    def _preferences(self, state, connection, source):
        config = model_configuration(connection)
        return {
            'model': {**config, 'base_url': connection[0],
                      'source': source if config['configured'] or source == 'workspace' else 'none',
                      'editable': os.name == 'nt'},
            'discovery_defaults': self._defaults(state),
        }

    def session_preferences(self):
        with self.lock:
            state = self._read()
            return self._preferences(state, *self._connection(state))

    def public(self):
        with self.lock:
            state = self._read()
            connection, source = self._connection(state)
            fallback, fallback_source = self._fallback_connection() if source == 'workspace' else (connection, source)
            return {
                **self._preferences(state, connection, source),
                'models': [{'id': identifier, **{key:saved[key] for key in ('label','base_url','model')}}
                           for identifier,saved in state.get('models', {}).items()],
                'active_model': state.get('active_model'),
                'fallback': {**model_configuration(fallback), 'base_url': fallback[0], 'source': fallback_source},
                'factory_discovery_defaults': ExplorationDefaults().model_dump(),
            }

    def discovery_request(self, body: DiscoveryRequest):
        if not body.continue_from:
            with self.lock:
                defaults = self._defaults(self._read())
            body=DiscoveryRequest.model_validate({**defaults, **body.model_dump(exclude_unset=True)})
        config=body.model_dump(exclude={'revisit_task_id'})
        if not body.allow_arxiv_search:
            config.pop('allow_arxiv_search')
        return config

    def save_defaults(self, body: ExplorationDefaults):
        with self.lock:
            state = self._read()
            state['discovery'] = body.model_dump()
            self._write(state)

    def save_model(self, body: ModelSettings):
        with self.lock:
            state = self._read()
            models = state.setdefault('models', {})
            if body.id and body.id not in models:
                raise KeyError('模型连接不存在')
            saved = models.get(body.id, {})
            key = body.api_key.get_secret_value()
            if key:
                encrypted = base64.b64encode(_dpapi(key.encode('ascii'))).decode('ascii')
            elif saved.get('base_url') == body.base_url and self._saved_connection(saved)[2]:
                encrypted = saved['encrypted_key']
            else:
                raise ValueError('首次在工作台保存，或更改 API 地址时，请输入对应的密钥')
            identifier = body.id or uuid4().hex
            models[identifier] = {'label': body.label or body.model, 'base_url': body.base_url,
                                  'model': body.model, 'encrypted_key': encrypted}
            self._write(state)
            return identifier

    def activate_model(self, identifier):
        with self.lock:
            state = self._read()
            if identifier is not None:
                saved = state.get('models', {}).get(identifier)
                if not saved:
                    raise KeyError('模型连接不存在')
                if not self._saved_connection(saved)[2]:
                    raise ValueError('无法读取所选模型的密钥，请重新保存后再切换')
            state['active_model'] = identifier
            self._write(state)

    def remove_model(self, identifier):
        with self.lock:
            state = self._read()
            models = state.get('models', {})
            if identifier not in models:
                raise KeyError('模型连接不存在')
            del models[identifier]
            if state.get('active_model') == identifier:
                state['active_model'] = None
            self._write(state)

    def test_model(self, body: ModelSettings):
        with self.lock:
            saved = self._read().get('models', {}).get(body.id)
            if body.id and not saved:
                raise KeyError('模型连接不存在')
            base, _, current_key = self._saved_connection(saved) if saved else self._fallback_connection()[0]
        key = body.api_key.get_secret_value() or (current_key if base == body.base_url else '')
        if not key:
            raise ValueError('请输入此 API 地址对应的密钥')
        payload = {'model': body.model, 'messages': [{'role': 'user', 'content': 'Reply with OK.'}], 'max_tokens': 64}
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            response = client.post(body.base_url + '/chat/completions',
                                   headers={'Authorization': f'Bearer {key}'}, json=chat_payload(body.base_url,payload))
        if response.status_code in (401,403):
            raise ValueError('模型服务拒绝认证，请检查密钥及模型权限')
        if response.status_code == 404:
            raise ValueError('模型服务未找到，请检查 API 基础地址和模型名')
        if response.status_code == 429:
            raise ValueError('模型服务触发限流，请检查用量或稍后再试')
        response.raise_for_status()
        try:
            message = response.json()['choices'][0]['message']
            if not isinstance(message.get('content'), str):
                raise ValueError()
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as exc:
            raise ValueError('服务未返回兼容的聊天补全结果，请检查 API 地址和模型名') from exc
        return {'connected': True}
