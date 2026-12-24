"""The People API of the fake Google: the account's contacts, read whole or from a sync token."""

import httpx2

from tests.fake_google.accounts import Account
from tests.fake_google.answers import answer, refused
from tests.fake_google.synced import Item, TokenRefusedError

_PAGE = 100
CONTACTS_READ = "contacts.readonly"
_SEARCH = "/v1/people:searchContacts"


def answer_people(request: httpx2.Request, account: Account, granted: set[str]) -> httpx2.Response:
    if request.method != "GET" or request.url.path not in {"/v1/people/me/connections", _SEARCH}:
        return refused(404, "notFound", "Not Found")
    if CONTACTS_READ not in granted:
        return answer("permission_missing")
    if request.url.path == _SEARCH:
        return _search(request.url.params, account)
    asked, contacts = request.url.params, account.contacts
    if not asked.get("personFields"):
        return refused(400, "badRequest", "personFields mask is required.")
    try:
        if "syncToken" in asked:
            found = contacts.since(asked["syncToken"])
        else:
            found = [each for each in contacts.all() if not each.get("metadata", {}).get("deleted")]
        page = contacts.page(found, int(asked.get("pageSize", _PAGE)), asked.get("pageToken"))
    except TokenRefusedError:
        return _expired()
    body: dict[str, object] = {"connections": page.items, "totalItems": len(found)}
    if page.next_page:
        body["nextPageToken"] = page.next_page
    elif asked.get("requestSyncToken") == "true":
        body["nextSyncToken"] = page.next_sync
    return httpx2.Response(200, json=body)


def _search(asked: httpx2.QueryParams, account: Account) -> httpx2.Response:
    """By the beginning of a word of the name, and nothing until an empty query had the contacts loaded."""
    if not asked.get("readMask"):
        return refused(400, "badRequest", "readMask is required.")
    query = asked.get("query", "").lower()
    if not query:
        account.contacts_ready = True
        return httpx2.Response(200, json={})
    found = [each for each in account.contacts.all() if account.contacts_ready and _begins(each, query)]
    read = {"resourceName", *asked["readMask"].split(",")}
    people = [{name: value for name, value in each.items() if name in read} for each in found]
    results = [{"person": person} for person in people[: int(asked.get("pageSize", 10))]]
    return httpx2.Response(200, json={"results": results} if results else {})


def _begins(contact: Item, query: str) -> bool:
    names = [name.get("displayName", "").lower() for name in contact.get("names", [])]
    return any(f" {name}".find(f" {query}") >= 0 for name in names)


def _expired() -> httpx2.Response:
    """Unlike the Calendar API's 410."""
    info = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "EXPIRED_SYNC_TOKEN"}
    message = "Sync token is expired. Clear local cache and retry call without the sync token."
    error = {"code": 400, "message": message, "status": "FAILED_PRECONDITION", "details": [info]}
    return httpx2.Response(400, json={"error": error})
