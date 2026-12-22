"""
Partner Profile — the signed-in consultant's Channel Partner profile, kept in the KCGlobed CRM.

The portal frontend only talks to this app (JWT login). This module calls the CRM's external profile API server to
server with the X-API-Key, so the CRM's address and key never reach the browser:

  GET  {CRM_API_URL}/api/v1/consultants/external/profile?email=<user's email>
  POST {CRM_API_URL}/api/v1/consultants/external/profile         (multipart: fields + files, email added here)
  GET  <document url from the CRM's detail>                      (15-minute signed link, fetched here)

The email always comes from request.user, never from the request body, so a consultant sees and changes only
their own profile. Document links in the detail are rewritten to this app's download URL.

Env: CRM_API_URL (shared with crm_sync), CONSULTANT_API_KEY (the same key the CRM sends to create_consultant;
the CRM keeps it as GCC_CONSULTANT_API_KEY and accepts it back on this API).
"""
import logging
import os

import requests

log = logging.getLogger('crm_sync')

TIMEOUT = 30


class CrmError(Exception):
    """A CRM answer that is not a success: status, message and field errors to pass on to the frontend."""

    def __init__(self, status, message, errors=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.errors = errors or {}


def _url(path=''):
    base = (os.getenv('CRM_API_URL', '') or 'https://crm-backend.kcglobed.com').rstrip('/')
    return f'{base}/api/v1/consultants/external/profile{path}'


def _headers():
    key = os.getenv('CONSULTANT_API_KEY', '').strip()
    if not key:
        raise CrmError(503, 'Partner profile is not configured')
    return {'X-API-Key': key}


def _answer(response):
    """The CRM's {success, message, status, data|errors} -> data, or CrmError with the CRM's status and errors."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.ok and body.get('success', True):
        return body.get('data') or {}
    if response.status_code == 401:
        # a wrong key is our configuration, not the user's login
        log.error('partner profile: CRM refused the API key')
        raise CrmError(503, 'Partner profile is not available right now')
    if response.status_code >= 500:
        log.error('partner profile: CRM %s %s', response.status_code, response.text[:300])
        raise CrmError(503, 'Partner profile is not available right now')
    raise CrmError(response.status_code, body.get('message') or 'Request failed', body.get('errors'))


def _call(method, url, **kwargs):
    try:
        return requests.request(method, url, headers=_headers(), timeout=TIMEOUT, **kwargs)
    except requests.RequestException as err:
        log.error('partner profile: CRM not reachable: %s', err)
        raise CrmError(503, 'CRM not reachable, please try again')


def _email(user):
    email = (user.email or '').strip()
    if not email:
        raise CrmError(400, 'Your account has no email address')
    return email


def _documents(section, link):
    docs = section.get('documents') or {}
    for doc in docs.values():
        if doc:
            doc['url'] = link(doc['id'])
            doc.pop('urlExpiresAt', None)  # our link needs the login, not a time limit
    return section


def detail(user, link):
    """The profile as the CRM returns it; `link(document_id)` builds this app's download URL for each file."""
    data = _answer(_call('GET', _url(), params={'email': _email(user)}))
    for key in ('authorisedPerson', 'organization'):
        if isinstance(data.get(key), dict):
            _documents(data[key], link)
    return data


def save(user, data, files, link):
    """Sends the filled fields and files to the CRM; returns the saved profile (same shape as detail)."""
    email = _email(user)
    parts = []
    for key in data.keys():
        if key == 'email' or key in files:
            continue
        value = data.get(key)
        if value is None:
            continue
        parts.append((key, (None, str(value))))
    for key in files.keys():
        for f in files.getlist(key) if hasattr(files, 'getlist') else [files[key]]:
            parts.append((key, (f.name, f, getattr(f, 'content_type', None) or 'application/octet-stream')))
    parts.append(('email', (None, email)))  # multipart always, so files and plain fields go the same way
    _answer(_call('POST', _url(), files=parts))
    return detail(user, link)


def document(user, document_id):
    """(content, content_type, file name) of one of the user's own files; 404 if the file is not theirs."""
    data = _answer(_call('GET', _url(), params={'email': _email(user)}))
    for key in ('authorisedPerson', 'organization'):
        for doc in ((data.get(key) or {}).get('documents') or {}).values():
            if doc and doc.get('id') == document_id:
                try:
                    response = requests.get(doc['url'], timeout=TIMEOUT)
                except requests.RequestException as err:
                    log.error('partner profile: CRM file not reachable: %s', err)
                    raise CrmError(503, 'CRM not reachable, please try again')
                if not response.ok:
                    raise CrmError(503 if response.status_code >= 500 else 404, 'File not available')
                return (response.content,
                        doc.get('contentType') or response.headers.get('Content-Type') or 'application/octet-stream',
                        doc.get('fileName') or 'document')
    raise CrmError(404, 'Document not found')
