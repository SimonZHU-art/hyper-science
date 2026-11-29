"""Freeze the fields actually used by an exploration, with a local fallback."""
import json
from pathlib import Path

import httpx

from app.literature_http import InvalidProviderReply, LiteratureRequest, ProviderRateLimited, json_object
from app.serialization import digest


URL='https://api.openalex.org/fields'
FIELD_IDS=tuple(range(11,37))
DOMAIN_IDS={f'https://openalex.org/domains/{index}' for index in range(1,5)}
SNAPSHOT=Path(__file__).with_name('openalex_fields.json')


def checked_fields(fields):
    rows=sorted(fields,key=lambda row:row['field_id'])
    if tuple(row['field_id'] for row in rows)!=FIELD_IDS:
        raise ValueError('学科目录缺少受支持的字段或包含重复学科')
    for row in rows:
        domain=row['domain']
        if domain['id'] not in DOMAIN_IDS or any(
            not isinstance(name,str) or not name.strip() or len(name)>120 or not name.isprintable()
            for name in (row['name'],domain['display_name'])
        ):
            raise ValueError('学科目录格式不正确')
    return rows


def live_fields(data):
    try:
        rows=[{'field_id':int(row['id'].removeprefix('https://openalex.org/fields/')),
               'name':row['display_name'],'domain':{key:row['domain'][key] for key in ('id','display_name')}}
              for row in data['results']]
        return checked_fields(rows)
    except (AttributeError,KeyError,TypeError,ValueError) as exc:
        raise InvalidProviderReply('OpenAlex 未返回完整学科目录') from exc


def field_catalog(*,backoff=None):
    retrieval=LiteratureRequest(backoff)
    try:
        with httpx.Client(timeout=10,follow_redirects=False) as client:
            with retrieval.get(client,'OpenAlex','discipline_catalog',URL,params={'per-page':100}) as response:
                response.raise_for_status()
                fields=live_fields(json_object(response))
    except (httpx.HTTPError,InvalidProviderReply,ProviderRateLimited):
        snapshot=json.loads(SNAPSHOT.read_text(encoding='utf-8'))
        fields=checked_fields(snapshot['fields'])
        if digest(fields)!=snapshot['fields_sha256']:
            raise ValueError('本机学科目录指纹异常')
        receipt={key:snapshot[key] for key in ('provider','source_url','license','version','fields_sha256')}
        return fields,{**receipt,'mode':'snapshot','attempts':retrieval.attempts}
    return fields,{'provider':'OpenAlex','source_url':URL,'license':'CC0-1.0','mode':'live',
                   'fields_sha256':digest(fields),'attempts':retrieval.attempts}
